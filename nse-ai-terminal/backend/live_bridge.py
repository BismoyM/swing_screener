"""
live_bridge.py — pulls REAL, dynamic data from the local `swing_screener`
Streamlit platform (the source of truth) so the terminal always reflects the
latest morning scan and journal state instead of a baked snapshot.

How it works
------------
The swing_screener modules (opportunity_finder, snapshot, journal, config) read
relative paths and carry heavy imports. To avoid chdir races and import side
effects inside the FastAPI process, we execute a tiny collector script in an
isolated subprocess, cwd'd into the swing_screener directory and using that
project's own virtualenv. The subprocess prints one JSON blob after a sentinel;
we parse it and transform it into the exact shapes the React pages expect.

Everything is best-effort: on ANY failure (screener not found, stale snapshot,
subprocess error, bad JSON, timeout) the public functions raise, and callers in
server.py fall back to the deterministic demo_data snapshot. So the app never
breaks — worst case it serves the last-known real snapshot that ships baked in.

Toggle with env NSE_LIVE=0 to force baked data. Point at a custom platform dir
with SWING_SCREENER_DIR=/path/to/swing_screener.
"""
from __future__ import annotations

import json
import logging
import os
import random
import re
import subprocess
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

# ── Locate the swing_screener platform + its python ─────────────────
_ENV_DIR = os.environ.get("SWING_SCREENER_DIR")
_HERE = Path(__file__).resolve()
_CANDIDATES = [
    Path(_ENV_DIR) if _ENV_DIR else None,
    _HERE.parent.parent.parent,                      # nested layout: swing_screener/nse-ai-terminal/backend -> swing_screener
    _HERE.parent.parent.parent / "swing_screener",   # legacy sibling layout: Personal/nse-ai-terminal/backend
    Path.home() / "Documents" / "Personal" / "swing_screener",
]


def _resolve_dir() -> Optional[Path]:
    for c in _CANDIDATES:
        if c and (c / "opportunity_finder.py").exists():
            return c
    return None


SS_DIR = _resolve_dir()


def _resolve_python(ss_dir: Path) -> str:
    for rel in (
        "venv/bin/python3", "venv/bin/python", ".venv/bin/python3",
        "venv/Scripts/python.exe", ".venv/Scripts/python.exe",
    ):
        p = ss_dir / rel
        if p.exists():
            return str(p)
    return "python3"


LIVE_ENABLED = (
    os.environ.get("NSE_LIVE", "1").lower() in ("1", "true", "yes")
    and SS_DIR is not None
)

_TTL_SECONDS = int(os.environ.get("NSE_LIVE_TTL", "300"))
_SUBPROCESS_TIMEOUT = int(os.environ.get("NSE_LIVE_TIMEOUT", "45"))
_SENTINEL = "<<<NSE_JSON>>>"

# ── Market-Intel disk cache (sector rotation + PEAD + re-entry) ──────
# PEAD and re-entry are too heavy to compute per-request (multi-second, many
# yfinance calls), so a background subprocess precomputes them into a disk cache
# that get_intel_live() serves instantly with an honest as_of/stale flag.
_INTEL_CACHE_PATH = str(Path(__file__).resolve().parent / ".intel_cache.json")
_INTEL_TTL = int(os.environ.get("NSE_INTEL_TTL", "1800"))  # 30 min freshness
_INTEL_REFRESH_TIMEOUT = int(os.environ.get("NSE_INTEL_REFRESH_TIMEOUT", "240"))
_intel_refresh = {"running": False, "started": 0.0}

# ── IPO disk cache (GMP + listings; slow yfinance sweep) ────────────
_IPO_CACHE_PATH = str(Path(__file__).resolve().parent / ".ipo_cache.json")
_IPO_TTL = int(os.environ.get("NSE_IPO_TTL", "900"))  # 15 min — GMP/window data moves slowly,
# but "Recent Listings" live prices (yfinance/Angel LTP) are intraday and were going
# stale for hours under the old 6h TTL with no page auto-refetch to compensate.
_IPO_REFRESH_TIMEOUT = int(os.environ.get("NSE_IPO_REFRESH_TIMEOUT", "180"))
_ipo_refresh = {"running": False, "started": 0.0}

# ── Strategy Decision disk cache (VIVEK primary + confluence + OUR shadow +
#    Kronos short-horizon discoveries). The Kronos layer runs a ~nifty100
#    forecast in a SEPARATE torch venv, so it is minutes-slow: a background
#    subprocess precomputes the whole panel into an atomic JSON cache and
#    get_strategy_live() serves it fast with an honest as_of/stale. ─────────
_STRAT_CACHE_PATH = str(Path(__file__).resolve().parent / ".strategy_cache.json")
_STRAT_TTL = int(os.environ.get("NSE_STRAT_TTL", "10800"))  # 3 h — a morning panel
_STRAT_REFRESH_TIMEOUT = int(os.environ.get("NSE_STRAT_REFRESH_TIMEOUT", "900"))  # kronos is slow
_strat_refresh = {"running": False, "started": 0.0}

# ── Entry disk cache (entry_report — live prices vs entry zones) ─────
# get_entry_confirmation() fetches a live price per opportunity to classify
# IN-ZONE / CHASING / NOT-YET, so it is multi-second — a background subprocess
# precomputes it into a disk cache that get_entry_live() serves instantly.
_ENTRY_CACHE_PATH = str(Path(__file__).resolve().parent / ".entry_cache.json")
_ENTRY_TTL = int(os.environ.get("NSE_ENTRY_TTL", "300"))  # 5 min freshness
_ENTRY_REFRESH_TIMEOUT = int(os.environ.get("NSE_ENTRY_REFRESH_TIMEOUT", "240"))
_entry_refresh = {"running": False, "started": 0.0}

# ── Live price overlay (short-TTL screener/market live LTP) ──────────
_PRICES_CACHE_PATH = str(Path(__file__).resolve().parent / ".prices_cache.json")
_PRICES_TTL = int(os.environ.get("NSE_PRICES_TTL", "20"))                 # 20s freshness
_PRICES_REFRESH_TIMEOUT = int(os.environ.get("NSE_PRICES_REFRESH_TIMEOUT", "90"))
_PRICES_MAX_SYMBOLS = int(os.environ.get("NSE_PRICES_MAX", "120"))
_prices_refresh = {"running": False, "started": 0.0}

# ── Today's Movers disk cache (NSE discovery → existing OUR/VIVEK analysis) ──
# todays_movers.discover() pulls several NSE structured lists then runs OUR +
# VIVEK on ~60 discovered symbols (a bulk OHLCV fetch + per-symbol compute), so
# it is multi-second — far too slow to block a page load. A background
# subprocess precomputes the whole discovery panel into an atomic JSON cache and
# get_movers_live() serves it instantly with an honest as_of/stale. READ-ONLY:
# nothing here mutates a gate, model, position or schedule.
_MOVERS_CACHE_PATH = str(Path(__file__).resolve().parent / ".movers_cache.json")
_MOVERS_TTL = int(os.environ.get("NSE_MOVERS_TTL", "300"))  # 5 min freshness
_MOVERS_REFRESH_TIMEOUT = int(os.environ.get("NSE_MOVERS_REFRESH_TIMEOUT", "180"))
_MOVERS_LIMIT = int(os.environ.get("NSE_MOVERS_LIMIT", "30"))
_movers_refresh = {"running": False, "started": 0.0}

# ── tiny cache ──────────────────────────────────────────────────────
_cache: Dict[str, Any] = {}
_cache_locks: Dict[str, threading.Lock] = {}
_cache_locks_guard = threading.Lock()
_cache_gen = [0]                                   # bumped by clear_cache(); stale refreshes must not write back
_revalidate_slots = threading.BoundedSemaphore(2)  # at most 2 background refreshes at once (review fix #9)


def _cached(key: str, producer, ttl: Optional[int] = None, swr: bool = False):
    """TTL cache with per-key coalescing: on a cold/expired entry, concurrent
    callers block on ONE producer() call instead of each spawning their own
    subprocess collector. Without this, a burst of requests right after a
    backend restart (cache empty) fans out N duplicate heavy subprocesses that
    starve each other's CPU and time out — the whole app looks "blank" even
    though each individual request would have been fast against a warm cache.

    swr=True (opt-in, only for the slow "_raw" collector): once a value exists,
    an expired value is served immediately and the producer re-runs on a
    background thread. The full _collect() legitimately takes ~3.5 min, so
    blocking a request on that refresh made every tab hang. Every other key
    (per-symbol LTP/stock, P5, options) blocks for a fresh value, so a page
    never shows an hours-old price as current (2026-11-10 review fix #6)."""
    now = time.time()
    ttl = _TTL_SECONDS if ttl is None else ttl
    hit = _cache.get(key)
    if hit and (now - hit[0] < ttl):
        return hit[1]

    with _cache_locks_guard:
        lock = _cache_locks.setdefault(key, threading.Lock())

    if hit and swr:
        if lock.acquire(blocking=False):
            if not _revalidate_slots.acquire(blocking=False):
                lock.release()          # too many refreshes in flight: serve stale, retry on a later request
                return hit[1]
            gen = _cache_gen[0]

            def _revalidate() -> None:
                try:
                    value = producer()
                    if _cache_gen[0] == gen:        # clear_cache() ran meanwhile -> drop the old result
                        _cache[key] = (time.time(), value)
                except Exception as exc:  # noqa: BLE001
                    logger.info("background refresh failed for %r (%s)", key, exc)
                finally:
                    _revalidate_slots.release()
                    lock.release()

            threading.Thread(
                target=_revalidate, name=f"revalidate-{key}", daemon=True
            ).start()
        return hit[1]

    with lock:
        # Re-check: another thread may have refreshed it while we waited.
        hit = _cache.get(key)
        now = time.time()
        if hit and (now - hit[0] < ttl):
            return hit[1]
        value = producer()
        _cache[key] = (time.time(), value)
        return value


def clear_cache() -> None:
    _cache_gen[0] += 1
    _cache.clear()


# ── subprocess collector ────────────────────────────────────────────
_COLLECTOR = r"""
import json, sys
out = {"ok": True}

def _safe(fn):
    try:
        return fn(), None
    except Exception as e:
        return None, f"{type(e).__name__}: {e}"

# ---- screener opportunities + scan meta ----
def _opps():
    from opportunity_finder import get_top_opportunities_from_snapshot as g
    import snapshot
    keep = ["symbol", "company_name", "sector", "snapshot_close", "score",
            "setup_type", "confidence_pct", "rr_ratio", "adx", "rsi",
            "risk_level", "vol_ratio", "target_1", "stop",
            # extended (real per-stock workspace fields — all already computed
            # by the finder; serialized read-only for the Stock detail view)
            "entry_zone_low", "entry_zone_high", "target_2", "target_3",
            "score_adx", "score_ema", "score_rs", "score_rsi", "score_vol",
            "position_size", "position_value", "risk_per_unit",
            "expected_holding_days", "ret_1m", "ipo_age_days",
            "why_narrative", "why_fail",
            "candlestick_patterns", "patterns",
            "close_30d", "close_30d_dates"]
    rows = []
    for o in (g() or []):
        r = {k: o.get(k) for k in keep}
        # latest-session real OHLC (snapshot has per-symbol open/high/low/close
        # for the last scanned day — offline, no network). Used by the Stock
        # workspace "Today" row so open & close are both real, not close-only.
        try:
            snap = snapshot.get_latest(r.get("symbol")) or {}
            r["day_open"] = snap.get("open")
            r["day_high"] = snap.get("high")
            r["day_low"] = snap.get("low")
            r["day_close"] = snap.get("close")
        except Exception:
            pass
        rows.append(r)
    return rows

def _meta():
    import snapshot
    return snapshot.get_latest_scan()

def _sectors():
    # canonical sector universe (config.SECTOR_MAP keys) so the Screener sector
    # filter offers exactly the same options the platform does.
    from config import SECTOR_MAP
    return sorted(SECTOR_MAP.keys())

# ---- portfolio (journal open trades + stats + offline closes) ----
def _open():
    from journal import get_open_trades
    return get_open_trades() or []

def _stats():
    from journal import get_stats
    return get_stats() or {}

def _alltrades():
    from journal import get_all_trades
    return get_all_trades(50) or []

_OHLCV = {}

def _cache_close(sym):
    # newest daily close for sym across the ohlcv caches (the screener snapshot only covers scanned names,
    # so a held stock that drops out of the scan keeps a weeks-old price -- 2026-11-13 TDPOWERSYS fix)
    import glob, os, pickle
    if not _OHLCV:
        files = sorted(glob.glob("ohlcv_cache/ohlcv_*_1d_*.pkl"), key=os.path.getmtime)[-4:]
        _OHLCV["files"] = []
        for f in reversed(files):
            try:
                with open(f, "rb") as fh:
                    _OHLCV["files"].append(pickle.load(fh))
            except Exception:
                pass
    best = None
    for data in _OHLCV["files"]:
        df = data.get(sym) if isinstance(data, dict) else None
        if df is None:
            continue
        try:
            c = df["Close"].dropna()
            if not len(c):
                continue
            idx = c.index
            if getattr(idx, "tz", None) is not None:
                idx = idx.tz_convert("Asia/Kolkata")
            d = str(idx[-1].date())
            if best is None or d > best[0]:
                best = (d, float(c.iloc[-1]))
        except Exception:
            continue
    return best

def _fresh_close(sym):
    # the newer of the screener snapshot close and the ohlcv-cache close
    import snapshot
    snap_px, snap_d = None, ""
    try:
        row = snapshot.get_latest(sym) or {}
        snap_px = row.get("close") or row.get("snapshot_close") or row.get("price")
        snap_d = str(row.get("data_timestamp") or "")[:10]
    except Exception:
        pass
    cc = _cache_close(sym)
    if cc and (snap_px is None or cc[0] > snap_d):
        return cc[1]
    return snap_px

def _closes(symbols):
    res = {}
    for s in symbols:
        try:
            res[s] = _fresh_close(s)
        except Exception:
            res[s] = None
    return res

def _meta_for(symbols):
    # sector (from config.SECTOR_MAP) + company name (from EQUITY_L.csv)
    sec, nm = {}, {}
    try:
        import config
        s2s = {s: k for k, syms in config.SECTOR_MAP.items() for s in syms}
        for s in symbols:
            sec[s] = s2s.get(s)
    except Exception:
        pass
    try:
        import csv
        want = set(symbols)
        with open("EQUITY_L.csv") as f:
            for r in csv.DictReader(f):
                sym = (r.get("SYMBOL") or "").strip()
                if sym in want:
                    nm[sym] = (r.get("NAME OF COMPANY") or "").strip()
    except Exception:
        pass
    return {"sectors": sec, "names": nm}

def _ltholdings():
    # long-term broker holdings (notify.HOLDINGS_META) + offline snapshot close.
    # current price = latest snapshot close (EOD, offline-safe). NO network / no
    # holdings_advisor (that fetches live yfinance/Angel One prices — not collector-safe).
    from notify import HOLDINGS_META
    import snapshot
    syms = list(HOLDINGS_META.keys())
    sec, nm = {}, {}
    try:
        import config
        s2s = {s: k for k, ss in config.SECTOR_MAP.items() for s in ss}
        for s in syms:
            sec[s] = s2s.get(s)
    except Exception:
        pass
    try:
        import csv
        want = set(syms)
        with open("EQUITY_L.csv") as f:
            for r in csv.DictReader(f):
                sym = (r.get("SYMBOL") or "").strip()
                if sym in want:
                    nm[sym] = (r.get("NAME OF COMPANY") or "").strip()
    except Exception:
        pass
    rows = []
    for sym, m in HOLDINGS_META.items():
        try:
            cur = _fresh_close(sym)
        except Exception:
            cur = None
        rows.append({
            "symbol": sym,
            "name": nm.get(sym),
            "sector": sec.get(sym),
            "shares": m.get("shares"),
            "entry_price": m.get("entry_price"),
            "allocated": m.get("allocated"),
            "entry_date": m.get("entry_date"),
            "current": cur,
        })
    return rows

# ---- platform state (all offline-safe: market session, kill switch,
#      capital allocation, portfolio health, paper analytics) ----
def _mstatus():
    import market_status
    return market_status.get_market_status()

def _killsw():
    from broker_safety import KillSwitch
    return KillSwitch.get_status()

def _capital_and_health():
    import decision_engine as de, journal
    from notify import HOLDINGS_META
    ot = journal.get_open_trades() or []
    hdep = sum((v.get("allocated") or 0)
               for v in HOLDINGS_META.values() if isinstance(v, dict))
    holdings_actions = [{"symbol": k} for k in HOLDINGS_META.keys()]
    # deploy_pct=50 mirrors the live SIDEWAYS regime; drawdown_stats={} ->
    # effective_risk falls back to BASE_RISK (both match the platform panel).
    md = {"capital_deploy_pct": 50}
    alloc = de.get_capital_allocation(md, {}, ot, hdep)
    try:
        health = de.get_portfolio_health(holdings_actions, ot, {}, hdep)
    except Exception as e:
        health = {"__error__": "%s: %s" % (type(e).__name__, e)}
    return {
        "alloc": alloc, "health": health,
        "capital": getattr(de, "CAPITAL", 300000),
        "max_pos": getattr(de, "MAX_POS", 5),
        "open_count": len(ot),
        "holdings_deployed": hdep,
        "holdings_count": len(HOLDINGS_META),
    }

def _paperstats():
    import paper_analytics
    return paper_analytics.get_performance_stats() or {}

def _paperpos():
    import paper_engine
    return paper_engine.get_open_positions() or []

def _paperport():
    # direct read-only SELECT (get_portfolio_state() recomputes+commits, so avoid it)
    import sqlite3
    from paper_engine import DB_PATH, PAPER_CAPITAL
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        row = conn.execute("SELECT * FROM portfolio WHERE id=1").fetchone()
        st = dict(row) if row else {}
    finally:
        conn.close()
    st["starting_capital"] = PAPER_CAPITAL
    return st

def _paperequity():
    from paper_engine import get_daily_snapshots
    rows = get_daily_snapshots(90) or []
    return [{"date": r.get("snapshot_date"), "value": r.get("total_value")}
            for r in rows if r.get("total_value") is not None]

def _papersignals():
    # direct read-only SELECT of the real signals log (last 15, newest first)
    import sqlite3
    from paper_engine import DB_PATH
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            "SELECT symbol, signal_date, score, confidence, action, skip_reason, "
            "position_id, setup_type, market_regime, created_at "
            "FROM signals ORDER BY signal_date DESC, id DESC LIMIT 15"
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()

def _paperextra():
    # offline-safe deep analytics for the paper sub-tabs (all read-only DB/snapshot)
    import paper_analytics as pa
    out = {
        "monthly":         pa.get_monthly_returns() or {},
        "sectors":         pa.get_sector_performance() or [],
        "setups":          pa.get_setup_performance() or [],
        "learning":        pa.get_learning_insights() or [],
        "exits_by_reason": pa.get_exit_reason_stats() or [],
        "signal_acc":      pa.get_signal_accuracy() or {},
    }
    try:
        import paper_risk
        out["risk"] = paper_risk.get_portfolio_risk_summary() or {}
    except Exception:
        out["risk"] = {}
    try:
        from paper_engine import get_recent_exits
        out["closed"] = get_recent_exits(20) or []
    except Exception:
        out["closed"] = []
    try:
        from paper_engine import get_open_positions
        from opportunity_finder import get_top_opportunities_from_snapshot
        from rotation_advisor import rank_portfolio, get_rotation_recommendations
        _pos = get_open_positions() or []
        _opps = get_top_opportunities_from_snapshot() or []
        out["rotation_ranked"] = rank_portfolio(_pos) if _pos else []
        out["rotation_recs"] = get_rotation_recommendations(_pos, _opps) if _pos else []
    except Exception:
        out["rotation_ranked"] = []
        out["rotation_recs"] = []
    return out

def _intradaypaper():
    # Separate INTRADAY paper pool (own DB ~/intraday_paper_trading.db, own capital).
    # Read-only: get_portfolio_state()/get_open_positions()/get_closed_trades() never
    # write, so this cannot disturb the swing paper portfolio.
    import intraday_paper_engine as ipe
    ipe.ensure_db()
    return {
        "state": ipe.get_portfolio_state() or {},
        "positions": ipe.get_open_positions() or [],
        "closed": ipe.get_closed_trades(20) or [],
    }

def _daymtm():
    # Authoritative "Today MTM" = true day's mark-to-market on open journal
    # positions (close vs previous close; close vs entry for positions opened
    # today). Reuses the SAME source-of-truth helper the Streamlit hero uses,
    # so both dashboards show an identical figure.
    import eod_report as er
    return er.open_positions_mtm() or {}

def _research():
    # real transformation-thesis profiles (offline JSON: data/research_profiles/*.json)
    import tab_research_agent as tra
    profs = tra.load_profiles() or []
    try:
        summ = tra.summarize_profiles(profs)
    except Exception:
        summ = {}
    return {"profiles": profs, "summary": summ}

def _health():
    # real, offline-safe system health (snapshot/cron/paper/db/disk/replay/holiday checks)
    import daily_health
    return daily_health.get_health_report()

def _readiness():
    # The screener's System tab headline + check list = readiness.get_readiness_report()
    # (Market Hours / Kill Switch / Execution Mode / Daily Risk Limits / Snapshot /
    # Capital / Universe / Open Positions). Offline-safe. This is the source of truth
    # the JS "System Health" page must mirror, so we surface it alongside daily_health.
    import readiness as _rd
    return _rd.get_readiness_report()

def _ouredge():
    # real OUR EDGE count = phase9 OUR-shadow crossup signals (our_crossup=1),
    # the platform's genuine "our edge" concept (Entry tab). Offline SQLite read.
    from vivek_entry_section import get_vivek_entry_data
    d = get_vivek_entry_data() or {}
    shadow = d.get("our_shadow") or []
    syms = [r.get("symbol") for r in shadow if isinstance(r, dict) and r.get("symbol")]
    return {"our_edge_today": len(shadow),
            "our_symbols": syms,
            "has_our": bool(d.get("has_our"))}

# ---- volume-spike intraday alerts (tab_alerts.py is the source of truth) ----
def _alerts():
    # The platform Alerts tab reads intraday_log_YYYY-MM-DD.json (offline JSON,
    # written by intraday_alert.py). We load the LATEST available log so the
    # terminal stays consistent with the snapshot date the rest of the app shows,
    # and reproduce tab_alerts.py's exact age/score/lifetime maths. Real data only.
    import glob, math, datetime as _dt
    files = sorted(glob.glob("intraday_log_*.json"))
    if not files:
        return {"alerts": [], "log_date": None, "log_mtime": None}
    path = files[-1]
    log_date = path.replace("intraday_log_", "").replace(".json", "")
    try:
        log_mtime = _dt.datetime.fromtimestamp(__import__("os").path.getmtime(path)).isoformat()
    except Exception:
        log_mtime = None
    with open(path) as f:
        data = json.load(f)
    if not isinstance(data, list):
        data = []
    W = {"volume": 35, "price": 30, "freshness": 20, "liquidity": 15}
    NEW_MIN, EXPIRED_MIN = 15, 90
    MARKET_CLOSE = _dt.time(15, 20)
    now = _dt.datetime.now()
    after_close = now.time() > MARKET_CLOSE

    def _age(logged_at):
        if not logged_at:
            return 999
        try:
            return max(0, int((now - _dt.datetime.fromisoformat(logged_at)).total_seconds() / 60))
        except Exception:
            return 999

    def _score(a, age):
        vr = float(a.get("vol_ratio", 0) or 0)
        pc = abs(float(a.get("price_chg", 0) or 0))
        vol = float(a.get("volume", 0) or 0)
        vs = min(W["volume"], int(vr / 10 * W["volume"]))
        ms = min(W["price"], int(pc / 15 * W["price"]))
        fs = max(0, W["freshness"] - int(age / (NEW_MIN * 3) * W["freshness"]))
        ls = min(W["liquidity"], int(math.log10(max(vol, 1)) / math.log10(10_000_000) * W["liquidity"]))
        return min(100, vs + ms + fs + ls)

    rows = []
    for a in data:
        age = _age(a.get("logged_at", ""))
        if after_close and age > EXPIRED_MIN:
            life = "EXPIRED"
        elif age <= NEW_MIN:
            life = "NEW"
        else:
            life = "ACTIVE"
        rows.append({
            "symbol": a.get("symbol"), "ticker": a.get("ticker"),
            "exchange": a.get("exchange"), "price": a.get("price"),
            "price_chg": a.get("price_chg"), "prev_close": a.get("prev_close"),
            "vol_ratio": a.get("vol_ratio"),
            "volume": a.get("volume"), "avg_vol": a.get("avg_vol"),
            "tier": a.get("tier"), "logged_at": a.get("logged_at"),
            "age_min": age, "score": _score(a, age), "lifetime": life,
        })

    # Refresh price and % move with live LTP — only during market hours.
    # After close, prices are frozen and the API call hangs (Angel One DNS
    # resolution stalls), consuming the full 45-second subprocess budget.
    # A signal.alarm() guard is NOT reliable here: the broker SDK swallows
    # per-ticker network errors in its own try/except loop, so a raised
    # TimeoutError can get caught internally and processing just continues to
    # the next ticker instead of aborting — a real thread + join(timeout) is
    # a hard wall that cannot be defeated by code we don't control.
    if not after_close:
        try:
            import threading as _th
            _live_box = {}
            def _fetch():
                try:
                    from market_data import get_ltp_by_ticker as _glbt
                    _alert_tickers = [r["ticker"] for r in rows if r.get("ticker")]
                    _live_box["v"] = _glbt(_alert_tickers) if _alert_tickers else {}
                except Exception:
                    pass
            _t = _th.Thread(target=_fetch, daemon=True)
            _t.start()
            _t.join(timeout=8)
            _live = _live_box.get("v") or {}
            for r in rows:
                ltp = _live.get(r.get("ticker", ""))
                pc  = r.get("prev_close")
                if ltp and pc and float(pc) > 0:
                    r["price"]     = ltp
                    r["price_chg"] = round((ltp - float(pc)) / float(pc) * 100, 1)
        except Exception:
            pass  # keep stale values on any error

    return {"alerts": rows, "log_date": log_date, "log_mtime": log_mtime}

opps, e1 = _safe(_opps)
meta, e2 = _safe(_meta)
opens, e3 = _safe(_open)
stats, e4 = _safe(_stats)
alltrades, e7 = _safe(_alltrades)
open_syms = [t.get("symbol") for t in (opens or []) if t.get("symbol")]
all_syms = sorted(
    {t.get("symbol") for t in (alltrades or []) if t.get("symbol")} | set(open_syms)
)
closes, e5 = _safe(lambda: _closes(open_syms))
holdmeta, e6 = _safe(lambda: _meta_for(all_syms))
mstatus, e8 = _safe(_mstatus)
killsw, e9 = _safe(_killsw)
caphealth, e10 = _safe(_capital_and_health)
paperstats, e11 = _safe(_paperstats)
paperpos, e12 = _safe(_paperpos)
paperport, e13 = _safe(_paperport)
paperequity, e14 = _safe(_paperequity)
paperextra, e17b = _safe(_paperextra)
papersignals, e17c = _safe(_papersignals)
intradaypaper, e_ip = _safe(_intradaypaper)
daymtm, e_dm = _safe(_daymtm)
research, e15 = _safe(_research)
health, e16 = _safe(_health)
readiness, e_ready = _safe(_readiness)
ouredge, e18 = _safe(_ouredge)
ltholdings, e19 = _safe(_ltholdings)
alerts, e20 = _safe(_alerts)
sectors, e21 = _safe(_sectors)

out.update(opps=opps, meta=meta, opens=opens, stats=stats, alltrades=alltrades,
           closes=closes, holdmeta=holdmeta,
           mstatus=mstatus, killsw=killsw, caphealth=caphealth,
           paperstats=paperstats, paperpos=paperpos,
           paperport=paperport, paperequity=paperequity, paperextra=paperextra,
           papersignals=papersignals,
           intradaypaper=intradaypaper,
           daymtm=daymtm,
           research=research,
           health=health,
           readiness=readiness,
           ouredge=ouredge,
           ltholdings=ltholdings,
           alerts=alerts,
           sectors=sectors,
           errors={"opps": e1, "meta": e2, "opens": e3, "stats": e4,
                   "closes": e5, "holdmeta": e6, "alltrades": e7,
                   "mstatus": e8, "killsw": e9, "caphealth": e10,
                   "paperstats": e11, "paperpos": e12,
                   "paperport": e13, "paperequity": e14, "paperextra": e17b,
                   "papersignals": e17c,
                   "intradaypaper": e_ip,
                   "daymtm": e_dm,
                   "research": e15,
                   "health": e16,
                   "readiness": e_ready,
                   "ouredge": e18,
                   "ltholdings": e19,
                   "alerts": e20,
                   "sectors": e21})
sys.stdout.write("%s" % ("<<<NSE_JSON>>>" + json.dumps(out, default=str)))
"""


def _collect() -> Dict[str, Any]:
    if not SS_DIR:
        raise RuntimeError("swing_screener directory not found")
    py = _resolve_python(SS_DIR)
    proc = subprocess.run(
        [py, "-c", _COLLECTOR],
        cwd=str(SS_DIR),
        capture_output=True,
        text=True,
        timeout=_SUBPROCESS_TIMEOUT,
    )
    out = proc.stdout or ""
    idx = out.find(_SENTINEL)
    if idx == -1:
        raise RuntimeError(
            f"collector produced no JSON (rc={proc.returncode}): "
            f"{(proc.stderr or out)[-300:]}"
        )
    return json.loads(out[idx + len(_SENTINEL):])


# ── options paper book collector ────────────────────────────────────
# The options paper ledger (options_paper_engine) is a self-contained, stdlib-
# only module backed by its OWN SQLite DB (~/options_paper_trading.db, absolute
# path) and its OWN ₹2,00,000 capital pool. We read it strictly read-only in the
# screener venv via the SAME subprocess pattern as _collect — carrying NO broker
# / option-quote calls, so it stays fast and offline-safe even when the market
# is shut or the Angel session is throttled/expired (positions are then shown at
# cost basis, never a fabricated live value).
_OPTIONS_COLLECTOR = r"""
import json, sys, os

# Ensure a valid CA bundle so the live quote call works even when the parent
# shell exported a broken SSL_CERT_FILE (interactive profiles do this). Cron
# already runs clean; this makes the backend-spawned collector match it.
try:
    _cur = os.environ.get("SSL_CERT_FILE")
    if not _cur or not os.path.exists(_cur):
        import certifi
        os.environ["SSL_CERT_FILE"] = certifi.where()
        os.environ.setdefault("REQUESTS_CA_BUNDLE", certifi.where())
except Exception:
    pass

out = {"ok": False}
try:
    from options_paper_engine import (
        get_portfolio_state, get_open_positions, get_closed_trades,
    )
    positions = get_open_positions()

    # LIVE mark-to-market: one batched quote call for every distinct leg token.
    # Any failure (no broker session, market shut, TLS) degrades silently to the
    # cost-basis view so the tab is always truthful and never blank.
    price_map = {}
    try:
        if positions:
            import options_chain as oc
            contracts, seen = [], set()
            for pos in positions:
                for leg in pos.get("legs", []):
                    tok = str(leg.get("token") or "")
                    if tok and tok not in seen:
                        seen.add(tok)
                        contracts.append({"token": tok,
                                          "tradingsymbol": leg.get("tradingsymbol")})
            if contracts:
                quotes = oc.get_quotes(contracts) or {}
                for tok, q in quotes.items():
                    ltp = q.get("ltp")
                    if ltp is not None:
                        price_map[str(tok)] = float(ltp)
    except Exception as qe:  # noqa: BLE001 — degrade to cost basis, keep the tab live
        out["quote_error"] = "%s: %s" % (type(qe).__name__, qe)

    out["state"] = get_portfolio_state(price_map or None)
    out["positions"] = positions
    out["closed"] = get_closed_trades(limit=50)
    out["priced_legs"] = len(price_map)
    out["ok"] = True
except Exception as e:  # noqa: BLE001 — degrade to the baked fallback on any failure
    out["error"] = "%s: %s" % (type(e).__name__, e)
sys.stdout.write("<<<NSE_JSON>>>" + json.dumps(out, default=str))
"""


def _collect_options() -> Dict[str, Any]:
    if not SS_DIR:
        raise RuntimeError("swing_screener directory not found")
    py = _resolve_python(SS_DIR)
    proc = subprocess.run(
        [py, "-c", _OPTIONS_COLLECTOR],
        cwd=str(SS_DIR),
        capture_output=True,
        text=True,
        timeout=_SUBPROCESS_TIMEOUT,
    )
    out = proc.stdout or ""
    idx = out.find(_SENTINEL)
    if idx == -1:
        raise RuntimeError(
            f"options collector produced no JSON (rc={proc.returncode}): "
            f"{(proc.stderr or out)[-300:]}"
        )
    data = json.loads(out[idx + len(_SENTINEL):])
    if not data.get("ok"):
        raise RuntimeError(data.get("error") or "options collector failed")
    return data


# ── Multi-agent self-learning digest (options + intraday) ────────────
# Runs self_learning_agents.Coordinator in the screener venv and returns its
# recommend-only digest: per-agent status + ranked cross-domain proposals +
# reflection. refresh=True re-derives the shadow proposals (fast SQLite reads);
# record=False so a page load never appends to the human-facing ledger. NOTHING
# here mutates a gate, model or position — the firewall is preserved end to end.
_SELFLEARN_COLLECTOR = r"""
import json, sys, os
try:
    _cur = os.environ.get("SSL_CERT_FILE")
    if not _cur or not os.path.exists(_cur):
        import certifi
        os.environ["SSL_CERT_FILE"] = certifi.where()
except Exception:
    pass
out = {"ok": False}
try:
    import self_learning_agents as sla
    out["digest"] = sla.Coordinator().run(refresh=True, record=False)
    out["ok"] = True
except Exception as e:  # noqa: BLE001 — degrade to the baked fallback on failure
    out["error"] = "%s: %s" % (type(e).__name__, e)
sys.stdout.write("<<<NSE_JSON>>>" + json.dumps(out, default=str))
"""


def _collect_selflearn() -> Dict[str, Any]:
    if not SS_DIR:
        raise RuntimeError("swing_screener directory not found")
    py = _resolve_python(SS_DIR)
    proc = subprocess.run(
        [py, "-c", _SELFLEARN_COLLECTOR],
        cwd=str(SS_DIR),
        capture_output=True,
        text=True,
        timeout=_SUBPROCESS_TIMEOUT,
    )
    out = proc.stdout or ""
    idx = out.find(_SENTINEL)
    if idx == -1:
        raise RuntimeError(
            f"self-learning collector produced no JSON (rc={proc.returncode}): "
            f"{(proc.stderr or out)[-300:]}"
        )
    data = json.loads(out[idx + len(_SENTINEL):])
    if not data.get("ok"):
        raise RuntimeError(data.get("error") or "self-learning collector failed")
    return data


# ── on-demand single-symbol analyzer ────────────────────────────────
# Lets the Stock Workspace / global search resolve ANY symbol — not only the
# ~592 that qualified (score >= MIN_SCORE) in today's morning scan. It reuses
# the platform's OWN authoritative scorer (opportunity_finder.score_single) and
# helper functions via a subprocess in the swing_screener venv (identical
# pattern to _collect), so no score/level/risk value is recomputed here. Live
# compute is primary; the last stored snapshot row is an offline fallback.
_ANALYZE_ONE = r"""
import json, sys
sym = (sys.argv[1] if len(sys.argv) > 1 else "").upper().strip()
out = {"ok": False, "symbol": sym}

def _nifty_ret():
    try:
        from market_data import get_candles as _mdc
        ndf = _mdc('^NSEI', interval='1d', days=60)
        if ndf is None or len(ndf) < 21:
            import yfinance as yf
            ndf = yf.Ticker('^NSEI').history(period='90d')
        c = ndf['Close']
        return float(c.iloc[-1] / c.iloc[-21] - 1) * 100 if len(c) >= 21 else 0.0
    except Exception:
        return 0.0

def _company(sym):
    try:
        import opportunity_finder as of
        return (of.SYMBOL_NAMES or {}).get(sym, "") or ""
    except Exception:
        return ""

def _from_live(sym):
    import opportunity_finder as of
    import fetch
    dfs = fetch.get_ohlcv([sym], days=450) or {}
    df = dfs.get(sym)
    if df is None or len(df) < 30:
        # single-ticker retry — often succeeds when the bulk download throttles
        try:
            import yfinance as yf
            y = yf.Ticker(sym + ".NS").history(period="400d")
            if y is not None and len(y) >= 30:
                df = y
        except Exception:
            pass
    if df is None or len(df) < 30:
        return None
    res = of.score_single(df, _nifty_ret())
    if not res:
        return None
    score, ind, levels, setup = res
    def _try(fn, d=None):
        try:
            return fn()
        except Exception:
            return d
    conf = _try(lambda: of._confidence_pct(ind, levels), 0)
    risk = _try(lambda: of._risk_level(ind, levels))
    why = _try(lambda: of._why_narrative(sym, score, ind, levels, setup).split("  "), [])
    fails = _try(lambda: of._why_fail(ind, levels), [])
    sector = _try(lambda: of._get_sector(sym))
    rpu = levels.get('risk_per_unit')
    entry_low = levels.get('entry_low') or 0
    shares = max(1, int(3000 / rpu)) if rpu else 1
    shares = min(shares, max(1, int(120000 / max(entry_low, 0.01))))
    opp = {
        "symbol": sym, "company_name": _company(sym), "sector": sector,
        "score": int(score), "setup_type": setup, "confidence_pct": conf,
        "risk_level": risk, "entry_zone_low": entry_low,
        "entry_zone_high": levels.get('entry_high'), "stop": levels.get('stop'),
        "risk_per_unit": rpu, "target_1": levels.get('target_1'),
        "target_2": levels.get('target_2'), "target_3": levels.get('target_3'),
        "rr_ratio": levels.get('rr_ratio'), "rr_t1": levels.get('rr_t1'),
        "rr_t2": levels.get('rr_t2'),
        "expected_holding_days": levels.get('expected_holding'),
        "why_narrative": why, "why_fail": fails, "position_size": shares,
        "position_value": round(shares * entry_low),
        "rsi": ind.get('rsi'), "adx": ind.get('adx'),
        "vol_ratio": ind.get('vol_ratio'), "ret_1m": ind.get('ret_1m'),
        "score_ema": ind.get('score_ema', 0), "score_rsi": ind.get('score_rsi', 0),
        "score_vol": ind.get('score_vol', 0), "score_adx": ind.get('score_adx', 0),
        "score_rs": ind.get('score_rs', 0), "ipo_age_days": ind.get('ipo_age_days'),
        "snapshot_close": ind.get('price'), "day_open": ind.get('open'),
        "day_high": ind.get('high'), "day_low": ind.get('low'),
        "day_close": ind.get('price'), "close_30d": ind.get('close_30d', []),
        "close_30d_dates": ind.get('close_30d_dates', []),
        "patterns": ind.get('patterns', []),
        "candlestick_patterns": ind.get('candlestick_patterns', []),
    }
    return opp, "live_compute", ind.get('data_timestamp')

def _from_snapshot(sym):
    import snapshot, json as _json
    row = snapshot.get_latest(sym)
    if not row:
        return None
    details = {}
    if row.get("details_json"):
        try:
            details = _json.loads(row["details_json"])
        except Exception:
            details = {}
    opp = {
        "symbol": sym, "company_name": _company(sym), "sector": row.get("sector"),
        "score": row.get("score", 0), "setup_type": row.get("setup_type"),
        "confidence_pct": row.get("confidence"), "risk_level": row.get("risk_level"),
        "entry_zone_low": row.get("entry_zone_low"),
        "entry_zone_high": row.get("entry_zone_high"), "stop": row.get("stop"),
        "risk_per_unit": row.get("risk_per_unit"), "target_1": row.get("target_1"),
        "target_2": row.get("target_2"), "target_3": row.get("target_3"),
        "rr_ratio": row.get("rr_ratio"), "rr_t1": row.get("rr_t1"),
        "rr_t2": row.get("rr_t2"),
        "expected_holding_days": row.get("expected_holding"),
        "why_narrative": details.get("why_narrative") or [],
        "why_fail": details.get("why_fail") or [],
        "position_size": details.get("position_size"),
        "position_value": details.get("position_value"),
        "rsi": row.get("rsi"), "adx": row.get("adx"),
        "vol_ratio": row.get("volume_ratio"), "ret_1m": row.get("ret_1m"),
        "score_ema": row.get("score_ema", 0), "score_rsi": row.get("score_rsi", 0),
        "score_vol": row.get("score_vol", 0), "score_adx": row.get("score_adx", 0),
        "score_rs": row.get("score_rs", 0), "ipo_age_days": row.get("ipo_age_days"),
        "snapshot_close": row.get("close"), "day_open": row.get("open"),
        "day_high": row.get("high"), "day_low": row.get("low"),
        "day_close": row.get("close"), "close_30d": details.get("close_30d", []),
        "close_30d_dates": details.get("close_30d_dates", []),
        "patterns": details.get("patterns", []),
        "candlestick_patterns": details.get("candlestick_patterns", []),
    }
    return opp, "snapshot_stale", row.get("scan_time")

try:
    r = None
    try:
        r = _from_live(sym)
    except Exception as e:
        out["live_error"] = "%s: %s" % (type(e).__name__, e)
    if r is None:
        try:
            r = _from_snapshot(sym)
        except Exception as e:
            out["snap_error"] = "%s: %s" % (type(e).__name__, e)
    if r is not None:
        opp, src, ts = r
        out.update(ok=True, opp=opp, data_source=src, as_of=ts)
except Exception as e:
    out["error"] = "%s: %s" % (type(e).__name__, e)

sys.stdout.write("<<<NSE_JSON>>>" + json.dumps(out, default=str))
"""


def _analyze_symbol(symbol: str) -> Optional[Dict[str, Any]]:
    """On-demand Stock Workspace for ANY symbol outside today's top scan.
    Returns the same payload shape as in-snapshot stocks (via _stock_from_opp)
    plus provenance flags, or None if the symbol has no obtainable data."""
    if not SS_DIR:
        return None
    sym = (symbol or "").upper().strip()
    if not sym:
        return None

    def _run():
        py = _resolve_python(SS_DIR)
        proc = subprocess.run(
            [py, "-c", _ANALYZE_ONE, sym],
            cwd=str(SS_DIR), capture_output=True, text=True,
            timeout=_SUBPROCESS_TIMEOUT,
        )
        out = proc.stdout or ""
        idx = out.find(_SENTINEL)
        if idx == -1:
            raise RuntimeError((proc.stderr or out)[-300:])
        return json.loads(out[idx + len(_SENTINEL):])

    try:
        data = _cached("stock::" + sym, _run)
    except Exception as exc:
        logger.info("on-demand analyze failed for %s (%s)", sym, exc)
        return None
    if not data or not data.get("ok") or not data.get("opp"):
        return None
    ws = _stock_from_opp(data["opp"])
    ws["workspace_source"] = data.get("data_source")  # live_compute | snapshot_stale
    ws["as_of"] = data.get("as_of")
    ws["on_demand"] = True
    return ws


# Tiny single-symbol real-time LTP fetch (swing venv). Lets _overlay_stock_price
# make ANY Stock Workspace price live — including in-snapshot symbols that fall
# outside the shared holdings/opps price cache (capped at NSE_PRICES_MAX).
_LTP_ONE = r"""
import json, sys
sym = (sys.argv[1] if len(sys.argv) > 1 else "").upper().strip()
out = {"sym": sym, "ltp": None}
tk = sym if sym.endswith((".NS", ".BO")) else sym + ".NS"
lt = None
try:
    import yfinance as yf
    try:
        fi = yf.Ticker(tk).fast_info
        lt = None
        for k in ("last_price", "lastPrice"):
            try:
                lt = fi[k] if hasattr(fi, "__getitem__") else getattr(fi, k, None)
            except Exception:
                lt = None
            if lt:
                break
    except Exception:
        lt = None
    if lt is None:
        h = yf.Ticker(tk).history(period="1d")
        if h is not None and len(h):
            lt = float(h["Close"].iloc[-1])
    if lt is not None:
        out["ltp"] = round(float(lt), 2)
except Exception as e:
    out["err"] = "%s: %s" % (type(e).__name__, e)
sys.stdout.write("<<<NSE_JSON>>>" + json.dumps(out))
"""


def _ondemand_ltp(sym: str) -> Optional[float]:
    """Real-time LTP for a single symbol via the swing venv, short-TTL cached
    (_PRICES_TTL). Returns None if unavailable (offline-safe)."""
    sym = (sym or "").upper().strip()
    if not sym or not SS_DIR:
        return None

    def _run():
        py = _resolve_python(SS_DIR)
        proc = subprocess.run(
            [py, "-c", _LTP_ONE, sym],
            cwd=str(SS_DIR), capture_output=True, text=True,
            timeout=_SUBPROCESS_TIMEOUT,
        )
        o = proc.stdout or ""
        i = o.find(_SENTINEL)
        if i == -1:
            raise RuntimeError((proc.stderr or o)[-200:])
        return json.loads(o[i + len(_SENTINEL):])

    try:
        data = _cached("ltp::" + sym, _run, ttl=_PRICES_TTL)
    except Exception as exc:  # noqa: BLE001
        logger.info("on-demand LTP failed for %s (%s)", sym, exc)
        return None
    v = (data or {}).get("ltp")
    try:
        return float(v) if v is not None else None
    except (TypeError, ValueError):
        return None
_SETUP_MAP = {
    "Momentum Swing": "MOMENTUM",
    "First Pullback to EMA21": "PULLBACK",
    "Breakout Watch (near resistance)": "BREAKOUT",
    "Trend Continuation (strong ADX)": "TREND_CONT",
}


def _seed(symbol: str) -> random.Random:
    return random.Random(sum(ord(c) * (i + 7) for i, c in enumerate(symbol)))


def _clean_name(n: str) -> str:
    n = re.sub(r"\s+(LIMITED|Limited|LTD|Ltd)\b.*$", "", n or "").strip()
    letters = [c for c in n if c.isalpha()]
    if letters and sum(c.isupper() for c in letters) / len(letters) > 0.7:
        n = n.title()
    return n or "—"


def _short_setup(setup_type: Optional[str]) -> str:
    """Fallback short-code for any setup_type not in _SETUP_MAP (real string only)."""
    s = (setup_type or "").strip()
    if not s:
        return "—"
    return re.sub(r"[^A-Z]", "", s.upper())[:8] or s.upper()[:8]


def _change_from_closes(closes) -> Optional[float]:
    """Real last-session % move from the finder's close history (no fabrication)."""
    try:
        if closes and len(closes) >= 2 and closes[-2]:
            return round((float(closes[-1]) - float(closes[-2])) / float(closes[-2]) * 100, 2)
    except (TypeError, ValueError, ZeroDivisionError):
        pass
    return None


def _screener_from(raw: Dict[str, Any]) -> Dict[str, Any]:
    opps = raw.get("opps")
    if not opps:
        raise RuntimeError("no opportunities in live snapshot")
    results: List[Dict[str, Any]] = []
    for o in opps:
        try:
            score = int(o["score"])
            price = round(float(o["snapshot_close"]), 2)
        except (TypeError, ValueError, KeyError):
            continue
        results.append({
            "symbol": o["symbol"],
            # verbatim backend company_name — the platform Screener renders
            # opp["company_name"] as-is (source of truth), so no cleaning here.
            "name": (o.get("company_name") or o["symbol"]).strip(),
            "sector": o.get("sector") or "Other",
            "price": price,
            # real fields straight from the opportunity_finder (no fabrication):
            "score": score,
            "confidence": int(round(float(o.get("confidence_pct") or 0))),
            "rr": round(float(o.get("rr_ratio") or 0), 1),
            "risk": o.get("risk_level") or "—",
            "setup": _SETUP_MAP.get(o.get("setup_type"), _short_setup(o.get("setup_type"))),
            "setup_type": o.get("setup_type"),
            "adx": round(float(o.get("adx") or 0), 1),
            "rsi": round(float(o.get("rsi") or 0), 1),
            # extra real fields powering the platform's Screener filter bar:
            "vol_ratio": round(float(o["vol_ratio"]), 2) if o.get("vol_ratio") is not None else None,
            "ipo_age_days": o.get("ipo_age_days"),
            "candlestick_patterns": o.get("candlestick_patterns") or [],
            "patterns": o.get("patterns") or [],
        })
    if not results:
        raise RuntimeError("live opportunities had no usable rows")
    results.sort(key=lambda r: r["score"], reverse=True)
    meta = raw.get("meta") or {}
    n = len(results)
    setup_types = sorted({r["setup_type"] for r in results if r.get("setup_type")})
    all_sectors = raw.get("sectors") or sorted({r["sector"] for r in results if r.get("sector")})
    return {
        "universe_size": meta.get("symbol_count") or n,
        "min_score": 40,
        "scan_time": meta.get("scan_time"),
        "avg_score": round(sum(r["score"] for r in results) / n, 0) if n else 0,
        "avg_rr": round(sum(r["rr"] for r in results) / n, 1) if n else 0,
        "avg_conf": round(sum(r["confidence"] for r in results) / n, 0) if n else 0,
        "top_score": meta.get("top_score") or max(r["score"] for r in results),
        "results": results,
        "filtered_count": n,
        "setup_types": setup_types,
        "all_sectors": all_sectors,
        "source": "live",
    }


# regime score-component labels (map real finder components → UI breakdown)
def _stock_from_opp(o: Dict[str, Any]) -> Dict[str, Any]:
    """Build the Stock Workspace payload from a REAL opportunity_finder row.
    Every trade level, score component and narrative is the finder's own output —
    the frontend must display, never recompute, these values."""
    def _rnd(v, n=2):
        return round(float(v), n) if v is not None else None
    price = round(float(o.get("snapshot_close") or 0), 2)
    score = int(o.get("score") or 0)
    entry_low = float(o.get("entry_zone_low") or 0)
    entry_high = float(o.get("entry_zone_high") or entry_low)
    stop = float(o.get("stop") or 0)
    pos_size = int(o.get("position_size") or 0)
    rpu = o.get("risk_per_unit")
    risk_amount = round(float(rpu) * pos_size) if rpu else round(max(entry_low - stop, 0) * pos_size)
    closes = o.get("close_30d") or []
    dates = o.get("close_30d_dates") or []
    candles = [{"date": (d or "")[5:], "close": round(float(c), 2)}
               for d, c in zip(dates, closes) if c is not None] or None
    # real 5-component score breakdown (sums to score) straight from the finder
    breakdown = {
        "trend": int(o.get("score_ema") or 0),
        "adx": int(o.get("score_adx") or 0),
        "rel_strength": int(o.get("score_rs") or 0),
        "momentum": int(o.get("score_rsi") or 0),
        "volume": int(o.get("score_vol") or 0),
    }
    narrative = o.get("why_narrative")
    if isinstance(narrative, str):
        narrative = [narrative]
    fails = o.get("why_fail")
    if isinstance(fails, str):
        fails = [fails]
    return {
        "symbol": o.get("symbol"),
        "name": _clean_name(o.get("company_name") or o.get("symbol")),
        "sector": o.get("sector") or "Other",
        "price": price,
        "change_pct": _change_from_closes(closes),
        "score": score,
        "confidence": int(round(float(o.get("confidence_pct") or 0))),
        "risk_level": o.get("risk_level") or "—",
        "setup": _SETUP_MAP.get(o.get("setup_type"), _short_setup(o.get("setup_type"))),
        "setup_full": o.get("setup_type") or "—",
        "adx": round(float(o.get("adx") or 0), 1),
        "rsi": round(float(o.get("rsi") or 0), 1),
        "vol_ratio": _rnd(o.get("vol_ratio"), 2),
        "ret_1m": _rnd(o.get("ret_1m"), 2),
        "ipo_age_days": o.get("ipo_age_days"),
        "expected_holding_days": o.get("expected_holding_days"),
        "candles": candles,
        "ohlc": {
            "open": _rnd(o.get("day_open")),
            "high": _rnd(o.get("day_high")),
            "low": _rnd(o.get("day_low")),
            "close": _rnd(o.get("day_close")) if o.get("day_close") is not None else price,
        },
        "score_breakdown": breakdown,
        "trade_plan": {
            "entry_low": round(entry_low, 2),
            "entry_high": round(entry_high, 2),
            "stop": round(stop, 2),
            "target1": _rnd(o.get("target_1")),
            "target2": _rnd(o.get("target_2")),
            "target3": _rnd(o.get("target_3")),
            "qty": pos_size,
            "capital_deployed": round(float(o.get("position_value") or 0)),
            "risk_amount": risk_amount,
            "rr_ratio": round(float(o.get("rr_ratio") or 0), 1),
        },
        "thesis": narrative or [],
        "risks": fails or [],
        "source": "live",
    }


def _portfolio_from(raw: Dict[str, Any]) -> Dict[str, Any]:
    opens = raw.get("opens")
    if not opens:
        raise RuntimeError("no open trades in live journal")
    closes = raw.get("closes") or {}
    lp = get_live_prices()
    live_px = (lp or {}).get("prices") or {}
    live_open_n = 0
    live_lt_n = 0
    holdmeta = raw.get("holdmeta") or {}
    hm_sectors = holdmeta.get("sectors") or {}
    hm_names = holdmeta.get("names") or {}
    holdings: List[Dict[str, Any]] = []
    invested_total = 0.0
    value_total = 0.0
    for t in opens:
        sym = t.get("symbol")
        qty = t.get("shares") or 0
        entry = t.get("entry_price")
        if not sym or not qty or not entry:
            continue
        snap = closes.get(sym)
        livep = live_px.get(sym)
        current = livep or snap or entry
        try:
            entry = float(entry)
            current = float(current)
            qty = int(qty)
        except (TypeError, ValueError):
            continue
        invested = entry * qty
        cur_val = current * qty
        pnl = cur_val - invested
        invested_total += invested
        value_total += cur_val
        is_live = livep is not None
        if is_live:
            live_open_n += 1
        holdings.append({
            "symbol": sym,
            "name": _clean_name(hm_names.get(sym) or sym),
            "sector": t.get("sector") or hm_sectors.get(sym) or "Diversified",
            "qty": qty,
            "entry": round(entry, 2),
            "current": round(current, 2),
            "snapshot_close": round(float(snap), 2) if snap else None,
            "live_price": round(float(livep), 2) if livep else None,
            "price_live": is_live,
            "current_value": round(cur_val, 2),
            "pnl": round(pnl, 2),
            "pnl_pct": round(pnl / invested * 100, 2) if invested else 0,
            "days_held": _days_held(t.get("entry_date")),
        })
    if not holdings:
        raise RuntimeError("live journal had no usable holdings")
    holdings.sort(key=lambda h: h["current_value"], reverse=True)

    sector_val: Dict[str, float] = {}
    for h in holdings:
        sector_val[h["sector"]] = sector_val.get(h["sector"], 0) + h["current_value"]
    sector_exposure = [
        {"sector": s, "value": round(v, 2), "pct": round(v / value_total * 100, 1)}
        for s, v in sorted(sector_val.items(), key=lambda x: -x[1])
    ] if value_total else []

    stats = raw.get("stats") or {}
    unrealized = value_total - invested_total
    # True day's mark-to-market ("Today MTM") from the shared source-of-truth
    # helper (eod_report.open_positions_mtm). Falls back to cumulative unrealised
    # only if the helper was unavailable in the collector.
    _dm = raw.get("daymtm") or {}
    day_mtm = _dm.get("total_day_mtm")
    if day_mtm is None:
        day_mtm = unrealized
    risk = {"low": 0, "medium": 0, "high": 0}
    for h in holdings:
        gap = abs(h["pnl_pct"])
        risk["low" if gap < 4 else "medium" if gap < 9 else "high"] += 1

    ch = raw.get("caphealth") or {}
    health = ch.get("health") or {}
    alloc = ch.get("alloc") or {}
    total_capital = ch.get("capital") or 300000
    # Deployed = long-term broker holdings (HOLDINGS_META) + open journal trades.
    # This mirrors the platform Portfolio "Command Center" hero exactly.
    h_dep = ch.get("holdings_deployed") or 0
    j_dep = invested_total  # sum(entry*qty) of the open journal trades
    total_dep = h_dep + j_dep
    cash = max(0, total_capital - total_dep)
    dep_pct = int(total_dep / total_capital * 100) if total_capital else 0
    cash_pct = 100 - dep_pct
    heat_deploy = "COOL" if dep_pct < 60 else ("WARM" if dep_pct < 80 else "HOT")

    # ── Long-term Holdings (broker HOLDINGS_META + offline snapshot close) ──
    lt_rows: List[Dict[str, Any]] = []
    lt_inv = 0.0
    lt_val = 0.0
    for r in (raw.get("ltholdings") or []):
        sym = r.get("symbol")
        sh = r.get("shares") or 0
        entry = r.get("entry_price")
        invested = r.get("allocated")
        if invested is None and entry:
            try:
                invested = float(entry) * int(sh)
            except (TypeError, ValueError):
                invested = None
        cur = live_px.get(sym) if live_px.get(sym) is not None else r.get("current")
        _snap_lt = r.get("current")
        _live_lt = live_px.get(sym)
        if _live_lt is not None:
            live_lt_n += 1
        try:
            cur_f = float(cur) if cur is not None else None
        except (TypeError, ValueError):
            cur_f = None
        cur_val = round(cur_f * sh, 2) if (cur_f is not None and sh) else None
        pnl = round(cur_val - invested, 2) if (cur_val is not None and invested is not None) else None
        pnl_pct = round(pnl / invested * 100, 2) if (pnl is not None and invested) else None
        if invested is not None:
            lt_inv += invested
        if cur_val is not None:
            lt_val += cur_val
        lt_rows.append({
            "symbol": sym,
            "name": _clean_name(r.get("name") or sym),
            "sector": r.get("sector") or "Diversified",
            "shares": sh,
            "entry": round(float(entry), 2) if entry is not None else None,
            "current": round(cur_f, 2) if cur_f is not None else None,
            "snapshot_close": round(float(_snap_lt), 2) if _snap_lt else None,
            "live_price": round(float(_live_lt), 2) if _live_lt is not None else None,
            "price_live": _live_lt is not None,
            "invested": round(invested, 2) if invested is not None else None,
            "current_value": cur_val,
            "pnl": pnl,
            "pnl_pct": pnl_pct,
            "days_held": _days_held(r.get("entry_date")),
        })
    lt_rows.sort(key=lambda h: h.get("current_value") or h.get("invested") or 0, reverse=True)
    lt_pnl = round(lt_val - lt_inv, 2) if lt_rows else 0
    lt_totals = {
        "count": len(lt_rows),
        "invested": round(lt_inv, 2),
        "current_value": round(lt_val, 2),
        "pnl": lt_pnl,
        "pnl_pct": round(lt_pnl / lt_inv * 100, 2) if lt_inv else 0,
        "price_source": "live" if live_lt_n else "snapshot",
    }

    return {
        "totals": {
            # full-portfolio capital (long-term holdings + open journal trades)
            "deployed": round(total_dep, 0),
            "deployed_pct": dep_pct,
            "cash": round(cash, 0),
            "cash_pct": cash_pct,
            "total_capital": total_capital,
            "positions_open": len(holdings),
            "max_positions": ch.get("max_pos") or 5,
            "holdings_count": ch.get("holdings_count") or 0,
            "portfolio_heat": heat_deploy,
            # open-position MTM (snapshot close vs entry — proxy for EOD MTM)
            "open_value": round(value_total, 2),
            "open_invested": round(invested_total, 2),
            "open_mtm": round(unrealized, 2),
            "open_mtm_pct": round(unrealized / invested_total * 100, 2) if invested_total else 0,
            # "Today MTM" headline = true day's mark-to-market (day change), the
            # figure the Portfolio hero shows; open_mtm above is lifetime unrealised.
            "open_day_mtm": round(day_mtm, 2),
            "open_day_mtm_pct": round(day_mtm / total_capital * 100, 2) if total_capital else 0,
            "mtm_source": "live" if live_open_n else "snapshot",
            # realized all-time performance (journal)
            "realized_pnl": round(float(stats.get("total_pnl") or 0), 2),
            "closed_trades": stats.get("total_trades") or 0,
            "win_rate_pct": stats.get("win_rate_pct") or stats.get("win_rate") or 0,
            "avg_r": stats.get("avg_r"),
            "profit_factor": round(min(float(stats.get("profit_factor") or 0), 9.99), 2),
            # health context (get_portfolio_health — same as Home Portfolio Pulse)
            "open_risk_pct": alloc.get("open_risk_pct"),
            "diversification_score": health.get("diversification_score"),
            "concentration": health.get("sector_concentration"),
            "health_heat": health.get("portfolio_heat"),
        },
        "holdings": holdings,
        "long_term_holdings": lt_rows,
        "lt_totals": lt_totals,
        "sector_exposure": sector_exposure,
        "risk_map": risk,
        "prices_live": bool(live_open_n or live_lt_n),
        "prices_count": live_open_n + live_lt_n,
        "prices_as_of": (lp or {}).get("as_of"),
        "prices_source": (lp or {}).get("source"),
        "prices_stale": bool((lp or {}).get("stale", True)),
        "source": "live",
    }


def _days_held(entry_date: Optional[str]) -> int:
    if not entry_date:
        return 0
    try:
        from datetime import date, datetime
        d = datetime.fromisoformat(str(entry_date)[:10]).date()
        return max(0, (date.today() - d).days)
    except Exception:
        return 0

def _f(v):
    try:
        return round(float(v), 2)
    except (TypeError, ValueError):
        return None


def _date_gap(a, b) -> int:
    try:
        from datetime import datetime
        da = datetime.fromisoformat(str(a)[:10])
        db = datetime.fromisoformat(str(b)[:10])
        return max(0, (db - da).days)
    except Exception:
        return 0


def _journal_summary(stats: Dict[str, Any], open_count: int) -> Dict[str, Any]:
    pf = float(stats.get("profit_factor") or 0)
    return {
        "realized_pnl": round(float(stats.get("total_pnl") or 0), 2),
        "closed_trades": stats.get("total_trades") or 0,
        "open_trades": open_count,
        "winners": stats.get("winners") or 0,
        "losers": stats.get("losers") or 0,
        "win_rate_pct": stats.get("win_rate_pct") or stats.get("win_rate") or 0,
        "avg_win": round(float(stats.get("avg_win") or 0), 2),
        "avg_loss": round(float(stats.get("avg_loss") or 0), 2),
        "profit_factor": round(min(pf, 999.99), 2),
        "avg_r": stats.get("avg_r"),
        "expectancy_r": stats.get("expectancy_r"),
        "max_win_streak": stats.get("max_win_streak") or 0,
        "max_loss_streak": stats.get("max_loss_streak") or 0,
        "current_streak": stats.get("current_streak") or 0,
        "best_trade": stats.get("best_trade"),
        "worst_trade": stats.get("worst_trade"),
        "max_drawdown_pct": stats.get("max_drawdown_pct") or 0,
    }


def _journal_from(raw: Dict[str, Any]) -> Dict[str, Any]:
    alltrades = raw.get("alltrades")
    if not alltrades:
        raise RuntimeError("no trades in live journal")
    holdmeta = raw.get("holdmeta") or {}
    hm_sectors = holdmeta.get("sectors") or {}
    hm_names = holdmeta.get("names") or {}
    stats = raw.get("stats") or {}

    open_rows: List[Dict[str, Any]] = []
    closed_rows: List[Dict[str, Any]] = []
    for t in alltrades:
        sym = t.get("symbol")
        if not sym:
            continue
        sector = t.get("sector") or hm_sectors.get(sym) or "—"
        name = _clean_name(hm_names.get(sym) or sym)
        setup = t.get("setup_type") or "—"
        if str(t.get("status")).upper() == "OPEN":
            open_rows.append({
                "symbol": sym, "name": name, "sector": sector, "setup": setup,
                "entry": _f(t.get("entry_price")), "stop": _f(t.get("stop_loss")),
                "target": _f(t.get("target_1")), "qty": t.get("shares") or 0,
                "entry_date": str(t.get("entry_date") or "")[:10],
                "days_held": _days_held(t.get("entry_date")),
                "risk": _f(t.get("risk_taken")), "score": t.get("score"),
            })
        else:
            pnl = _f(t.get("pnl")) or 0
            closed_rows.append({
                "symbol": sym, "name": name, "sector": sector, "setup": setup,
                "entry": _f(t.get("entry_price")), "exit": _f(t.get("exit_price")),
                "qty": t.get("shares") or 0, "pnl": pnl,
                "pnl_pct": _f(t.get("pnl_pct")), "r_multiple": _f(t.get("r_multiple")),
                "entry_date": str(t.get("entry_date") or "")[:10],
                "exit_date": str(t.get("exit_date") or "")[:10],
                "held_days": _date_gap(t.get("entry_date"), t.get("exit_date")),
                "exit_reason": t.get("exit_reason") or "—",
                "result": "WIN" if pnl > 0 else "LOSS",
            })
    closed_rows.sort(key=lambda r: r["exit_date"], reverse=True)
    open_rows.sort(key=lambda r: r["entry_date"], reverse=True)

    monthly = [
        {"month": m, "pnl": round(float(v), 2)}
        for m, v in sorted((stats.get("monthly_pnl") or {}).items())
    ]
    setup_bd = [
        {"setup": k, "trades": v.get("trades"), "wins": v.get("wins"),
         "win_rate": v.get("win_rate"), "expectancy_r": v.get("expectancy_r")}
        for k, v in (stats.get("setup_breakdown") or {}).items()
    ]
    return {
        "summary": _journal_summary(stats, len(open_rows)),
        "open": open_rows,
        "closed": closed_rows,
        "monthly_pnl": monthly,
        "setup_breakdown": setup_bd,
        "source": "live",
    }


# ── platform-state transforms (market / home / paper / kill switch) ──
def _age_label(minutes) -> str:
    """Humanise an age in minutes (mirrors tab_alerts._age_label, extended to
    days so multi-day-old logs read honestly instead of '48h 0m')."""
    try:
        m = int(minutes)
    except (TypeError, ValueError):
        return "—"
    if m < 60:
        return f"{m}m"
    if m < 1440:
        return f"{m // 60}h {m % 60}m"
    return f"{m // 1440}d {(m % 1440) // 60}h"


def _alerts_from(raw: Dict[str, Any]) -> Dict[str, Any]:
    """Real volume-spike alerts from today's intraday_log (source of truth =
    tab_alerts.py). Sorted like the platform's default 'Score ↓' (tier order,
    then score desc). KPI strip + data-date freshness surfaced honestly."""
    block = raw.get("alerts")
    if not block or block.get("alerts") is None:
        raise RuntimeError("no alerts in live snapshot")
    rows = block.get("alerts") or []
    _order = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2}
    rows = sorted(rows, key=lambda r: (_order.get(r.get("tier"), 3), -(r.get("score") or 0)))

    # Live-price overlay (exchange-aware, keyed by full .NS/.BO ticker) so the
    # Alerts tab Move %/Price are live, not frozen at scan time. ticker_prices
    # is refreshed on a 20s TTL; safe no-op until the cache warms.
    try:
        _lp = get_live_prices()
    except Exception:
        _lp = None
    _tprices = (_lp or {}).get("ticker_prices") or {}

    out = []
    for i, r in enumerate(rows):
        price = r.get("price")
        price_chg = r.get("price_chg")
        snap = price
        _tkr = r.get("ticker")
        _pc = r.get("prev_close")
        _live_px = _tprices.get(_tkr) if _tkr else None
        _is_live = False
        if _live_px and _pc:
            try:
                price = round(float(_live_px), 2)
                price_chg = round((float(_live_px) - float(_pc)) / float(_pc) * 100, 1)
                _is_live = True
            except Exception:
                price, price_chg = snap, r.get("price_chg")
        out.append({
            "id": i + 1,
            "symbol": r.get("symbol"),
            "exchange": r.get("exchange"),
            "price": price,
            "price_chg": price_chg,
            "snapshot_price": snap,
            "live": _is_live,
            "vol_ratio": r.get("vol_ratio"),
            "volume": r.get("volume"),
            "avg_vol": r.get("avg_vol"),
            "tier": r.get("tier"),
            "logged_at": r.get("logged_at"),
            "age_min": r.get("age_min"),
            "age_label": _age_label(r.get("age_min")),
            "score": r.get("score"),
            "lifetime": r.get("lifetime"),
        })
    kpis = {
        "critical": sum(1 for r in out if r.get("tier") == "CRITICAL"),
        "high": sum(1 for r in out if r.get("tier") == "HIGH"),
        "medium": sum(1 for r in out if r.get("tier") == "MEDIUM"),
        "new": sum(1 for r in out if r.get("lifetime") == "NEW"),
        "total": len(out),
    }
    return {
        "alerts": out,
        "kpis": kpis,
        "log_date": block.get("log_date"),
        "log_mtime": block.get("log_mtime"),
        "source": "live",
    }


def _market_from(raw: Dict[str, Any]) -> Dict[str, Any]:
    """Augment the baked market/regime shape with the REAL session status and
    data-freshness. Indices/breadth/sectors stay from the last morning snapshot
    (network-refreshed intraday only) — which is truthful while the market is
    closed. The frozen bits are flagged via `snapshot_source`."""
    import demo_data
    ms = raw.get("mstatus") or {}
    if not ms:
        raise RuntimeError("no market status in live snapshot")
    base = demo_data.get_market()
    status = (ms.get("status") or "").upper()
    base["market_status"] = status or base.get("market_status")
    base["session"] = {
        "status": status,
        "label": ms.get("label"),
        "is_live": bool(ms.get("is_live")),
        "is_trading_day": bool(ms.get("is_trading_day")),
        "session_open": ms.get("session_open"),
        "session_close": ms.get("session_close"),
        "last_update": ms.get("last_update"),
        "data_age_str": ms.get("data_age_str"),
        "next_open": ms.get("next_open"),
        "source": ms.get("source"),
    }
    base["data_age_str"] = ms.get("data_age_str")
    base["last_update"] = ms.get("last_update")
    base["snapshot_source"] = "morning_snapshot"  # breadth/sectors/flows frozen
    base["source"] = "live"
    return base


def _home_from(raw: Dict[str, Any]) -> Dict[str, Any]:
    """Real capital allocation + portfolio health on top of the baked directive
    narrative (regime/brief text is snapshot; the numbers are live-truthful)."""
    import demo_data
    ch = raw.get("caphealth") or {}
    alloc = ch.get("alloc") or {}
    if not alloc or alloc.get("cash_available") is None:
        raise RuntimeError("no capital allocation in live snapshot")
    base = demo_data.get_home()
    health = ch.get("health") or {}
    cap_total = ch.get("capital") or 300000
    deployed = alloc.get("deployed_approx") or 0
    base["capital"] = {
        "available_cash": alloc.get("cash_available"),
        "risk_per_trade_pct": round((alloc.get("max_risk_per_trade") or 0) / cap_total * 100, 1)
        if cap_total else 0,
        "max_risk_per_trade": alloc.get("max_risk_per_trade"),
        "deployed_pct": round(deployed / cap_total * 100, 1) if cap_total else 0,
        "deployed": deployed,
        "max_deployable": alloc.get("max_capital_to_deploy"),
        "cash_pct": alloc.get("cash_pct"),
        "open_risk": alloc.get("open_risk"),
        "open_risk_pct": alloc.get("open_risk_pct"),
        "slots_available": alloc.get("slots_available"),
        "max_new_trades": alloc.get("max_new_trades"),
        "total_capital": cap_total,
        "notes": alloc.get("notes") or [],
    }
    if health and not health.get("__error__"):
        base["portfolio_heat"] = health.get("portfolio_heat") or base.get("portfolio_heat")
        base["portfolio_pulse"] = {
            "heat": health.get("portfolio_heat"),
            "diversification_score": health.get("diversification_score"),
            "concentration": health.get("sector_concentration"),
            "cash_pct": health.get("cash_pct"),
            "open_risk_pct": health.get("open_risk_pct"),
            "open_position_count": health.get("open_position_count"),
            "total_holdings": health.get("total_holdings"),
        }
    # real OUR EDGE count (phase9 crossup) — overrides the demo baseline so the
    # live Home never shows a fabricated edge count.
    oe = raw.get("ouredge") or {}
    edge_ct = oe.get("our_edge_today")
    if edge_ct is not None:
        base["our_edge_today"] = edge_ct

    # real top opportunity + factual morning brief (drops the demo baseline's
    # fabricated "OUR EDGE" signal/count — the brief numbers must match the scan).
    opps = raw.get("opps") or []
    if opps:
        top = opps[0]
        edge_syms = set()
        if isinstance(oe.get("our_symbols"), list):
            edge_syms = {s for s in oe["our_symbols"]}
        top_sym = top.get("symbol")
        in_edge = top_sym in edge_syms
        base["top_opportunity"] = {
            "symbol": top_sym,
            "score": int(top.get("score") or 0),
            # honest signal: only "OUR_EDGE" when the symbol is a real crossup,
            # otherwise the real setup label (never a fabricated edge tag).
            "signal": "OUR_EDGE" if in_edge else _SETUP_MAP.get(
                top.get("setup_type"), _short_setup(top.get("setup_type"))),
        }
        meta = raw.get("meta") or {}
        scanned = meta.get("symbol_count")
        avg_all = meta.get("avg_score")
        n = len(opps)
        e = edge_ct if edge_ct is not None else 0
        lead = ", ".join(
            f"{_clean_name(o.get('company_name') or o.get('symbol'))} ({int(o.get('score') or 0)})"
            for o in opps[:3])
        parts = []
        if scanned:
            parts.append(f"Today's scan covered {scanned} symbols"
                         + (f" (avg score {avg_all})" if avg_all is not None else "")
                         + f" and surfaced {n} qualifying setups")
        else:
            parts.append(f"Today's scan surfaced {n} qualifying setups")
        parts.append(f"{e} of them OUR EDGE crossup{'s' if e != 1 else ''}"
                     + (f" — led by {lead}" if lead else ""))
        brief = ". ".join(parts) + "."
        if e == 0:
            brief += " No fresh OUR EDGE crossups today — only the highest-conviction breakouts and pullbacks qualify."
        base["ai_morning_brief"] = brief

    base["source"] = "live"
    return base


def _killswitch_status(raw: Dict[str, Any]) -> Dict[str, Any]:
    ks = raw.get("killsw") or {}
    return {
        "active": bool(ks.get("active")),
        "reason": ks.get("reason") or "",
        "timestamp": ks.get("timestamp"),
        "source": "live",
    }


def _intraday_paper_from(raw: Dict[str, Any]) -> Dict[str, Any]:
    """Normalize the separate INTRADAY paper pool for the UI. Offline-safe: if the
    collector could not read the intraday DB, returns a zeroed ₹1L structure."""
    def _f(v, nd=2):
        try:
            return round(float(v), nd)
        except (TypeError, ValueError):
            return None

    ip = raw.get("intradaypaper") or {}
    st = ip.get("state") or {}
    cap = st.get("initial_capital") or 100000

    def _src(setup_type):
        # Distinguish volume-alert-sourced entries from top-N ICS entries.
        return "alert" if str(setup_type or "").upper() == "INTRADAY_ALERT" else "topN"

    positions = []
    for p in (ip.get("positions") or []):
        positions.append({
            "symbol": p.get("symbol"),
            "qty": p.get("shares"),
            "entry": _f(p.get("entry_price")),
            "stop": _f(p.get("stop_loss")),
            "target": _f(p.get("target")),
            "ics": p.get("ics"),
            "entry_time": p.get("entry_time"),
            "src": _src(p.get("setup_type")),
            "reason": p.get("entry_reason"),
        })
    closed = []
    for c in (ip.get("closed") or []):
        closed.append({
            "symbol": c.get("symbol"),
            "qty": c.get("shares"),
            "entry": _f(c.get("entry_price")),
            "exit": _f(c.get("exit_price")),
            "pnl": _f(c.get("pnl")),
            "pnl_pct": _f(c.get("pnl_pct")),
            "exit_reason": c.get("exit_reason") or "—",
            "exit_time": c.get("exit_time"),
            "src": _src(c.get("setup_type")),
        })
    return {
        "starting_capital": _f(cap, 0),
        "cash": _f(st.get("cash"), 0),
        "current_value": _f(st.get("total_value"), 0),
        "positions_value": _f(st.get("positions_value"), 0),
        "realized_pnl": _f(st.get("realized_pnl")),
        "unrealized_pnl": _f(st.get("unrealized_pnl")),
        "total_pnl": _f(st.get("total_pnl")),
        "return_pct": _f(st.get("total_pnl_pct")),
        "open_count": st.get("open_positions") or len(positions),
        "today_pnl": _f(st.get("today_pnl")),
        "today_trades": st.get("today_trades") or 0,
        "prev_day_pnl": _f(st.get("prev_day_pnl")),
        "prev_day_trades": st.get("prev_day_trades") or 0,
        "prev_day_date": st.get("prev_day_date"),
        "open_positions": positions,
        "closed_trades": closed,
    }


def _paper_from(raw: Dict[str, Any]) -> Dict[str, Any]:
    """Real paper-trading analytics from the paper engine/DB. Equity + return come
    from the portfolio/daily_snapshots tables; trade analytics from
    paper_analytics.get_performance_stats(); kill switch from broker_safety."""
    ps = raw.get("paperstats") or {}
    port = raw.get("paperport") or {}
    if ps.get("total_trades") is None and not port:
        raise RuntimeError("no paper analytics in live snapshot")
    equity = raw.get("paperequity") or []
    start = port.get("starting_capital") or 1000000
    total_value = port.get("total_value")
    if total_value is None and equity:
        total_value = equity[-1].get("value")
    if total_value is None:
        total_value = start + (ps.get("total_pnl") or 0)
    equity_return_pct = port.get("total_pnl_pct")
    if equity_return_pct is None and start:
        equity_return_pct = round((total_value - start) / start * 100, 2)

    curve = [{"date": _fmt_day(e.get("date")), "value": round(float(e.get("value") or 0), 0)}
             for e in equity] or None

    ks = raw.get("killsw") or {}
    extra = raw.get("paperextra") or {}
    ms = raw.get("mstatus") or {}
    is_live = bool(ms.get("is_live"))
    realized_pnl = ps.get("total_pnl")
    return {
        "starting_capital": round(float(start), 0),
        "current_value": round(float(total_value), 0),
        "return_pct": round(float(equity_return_pct or 0), 2),
        "cash": round(float(port.get("cash") or 0), 0) if port.get("cash") is not None else None,
        "equity_value": round(float(port.get("equity_value") or 0), 0)
        if port.get("equity_value") is not None else None,
        "realized_pnl": round(float(realized_pnl), 2) if realized_pnl is not None else None,
        "total_pnl": round(float(total_value - start), 2),
        "max_drawdown_pct": -abs(round(float(ps.get("max_drawdown_pct") or 0), 2)),
        "win_rate_pct": round(float(ps.get("win_rate") or 0), 1),
        "total_trades": ps.get("total_trades") or 0,
        "wins": ps.get("wins") or 0,
        "losses": ps.get("losses") or 0,
        "profit_factor": round(float(ps.get("profit_factor") or 0), 2),
        "avg_r": ps.get("avg_r"),
        "expectancy_r": ps.get("expectancy_r"),
        "expectancy_inr": ps.get("expectancy_inr"),
        "avg_hold_days": ps.get("avg_hold_days"),
        "sharpe": ps.get("sharpe"),
        "sortino": ps.get("sortino"),
        "gross_profit": ps.get("gross_profit"),
        "gross_loss": ps.get("gross_loss"),
        "consecutive_losses": ps.get("consecutive_losses"),
        "consecutive_wins": ps.get("consecutive_wins"),
        "best_trade": ps.get("best_trade"),
        "worst_trade": ps.get("worst_trade"),
        "kill_switch": bool(ks.get("active")),
        "kill_switch_reason": ks.get("reason") or "",
        "benchmark_return_pct": None,
        "alpha_pct": None,
        "equity_curve": curve,
        "open_positions": _paper_positions_from(raw),
        # ── deep analytics for sub-tabs (all real, offline-safe) ──
        "monthly": extra.get("monthly") or {},
        "analytics": {
            "sectors": extra.get("sectors") or [],
            "setups": extra.get("setups") or [],
            "exits_by_reason": extra.get("exits_by_reason") or [],
            "signal_acc": extra.get("signal_acc") or {},
        },
        "risk": extra.get("risk") or {},
        "learning": extra.get("learning") or [],
        "closed_trades": [_paper_closed_row(c) for c in (extra.get("closed") or [])],
        "rotation": {
            "ranked": extra.get("rotation_ranked") or [],
            "recommendations": extra.get("rotation_recs") or [],
        },
        "price_source": "Live · Angel One / Yahoo" if is_live else "EOD Snapshot · last close",
        "is_live": is_live,
        "data_age_str": ms.get("data_age_str"),
        "intraday": _intraday_paper_from(raw),
        "source": "live",
    }


def _paper_closed_row(c: Dict[str, Any]) -> Dict[str, Any]:
    """Normalize a closed-trade row from paper_engine.get_recent_exits (read-only)."""
    def _f2(v):
        try:
            return round(float(v), 2)
        except (TypeError, ValueError):
            return None
    return {
        "symbol": c.get("symbol"),
        "exit_date": _fmt_day(c.get("exit_date")),
        "entry": _f2(c.get("entry_price")),
        "exit": _f2(c.get("exit_price")),
        "qty": c.get("shares_exited"),
        "pnl": _f2(c.get("net_pnl")),
        "pnl_pct": _f2(c.get("pnl_pct")),
        "r_multiple": _f2(c.get("r_multiple")),
        "hold_days": c.get("hold_days"),
        "exit_reason": c.get("exit_reason") or "—",
        "regime": c.get("market_regime") or "—",
    }


def _paper_signal_row(s: Dict[str, Any]) -> Dict[str, Any]:
    """Normalize a signals-log row into the UI feed shape. Status is derived from
    the real `action`/`position_id` (BUY+position→EXECUTED, BUY→ENTERED, else SKIPPED)."""
    action = (s.get("action") or "SKIP").upper()
    if action == "BUY" and s.get("position_id"):
        status = "EXECUTED"
    elif action == "BUY":
        status = "ENTERED"
    else:
        status = "SKIPPED"
    ts = s.get("created_at") or s.get("signal_date")
    return {
        "symbol": s.get("symbol"),
        "score": s.get("score"),
        "confidence": s.get("confidence"),
        "setup": s.get("setup_type") or "—",
        "regime": s.get("market_regime") or "—",
        "status": status,
        "reason": s.get("skip_reason") or "",
        "date": _fmt_day(s.get("signal_date")),
        "timestamp": str(ts).replace(" ", "T") if ts else None,
    }


def _paper_positions_from(raw: Dict[str, Any]) -> List[Dict[str, Any]]:
    pos = raw.get("paperpos") or []
    out: List[Dict[str, Any]] = []
    for p in pos:
        entry = p.get("entry_price")
        last = p.get("last_price") or entry
        shares = p.get("shares_open") or p.get("shares") or 0
        try:
            entry_f = float(entry); last_f = float(last); shares_i = int(shares)
        except (TypeError, ValueError):
            continue
        pnl = (last_f - entry_f) * shares_i
        invested = entry_f * shares_i
        out.append({
            "symbol": p.get("symbol"),
            "sector": p.get("sector") or "—",
            "setup": p.get("setup_type") or "—",
            "qty": shares_i,
            "entry": round(entry_f, 2),
            "current": round(last_f, 2),
            "stop": _f(p.get("stop_loss")),
            "target": _f(p.get("target_1")),
            "value": round(p.get("position_value") or last_f * shares_i, 2),
            "pnl": round(pnl, 2),
            "pnl_pct": round(pnl / invested * 100, 2) if invested else 0,
            "days_held": _days_held(p.get("entry_date")),
            "score": p.get("score"),
            "regime": p.get("market_regime") or "—",
        })
    out.sort(key=lambda r: r["value"], reverse=True)
    return out


def _fmt_day(d: Optional[str]) -> str:
    if not d:
        return "—"
    try:
        from datetime import datetime
        return datetime.fromisoformat(str(d)[:10]).strftime("%d %b")
    except Exception:
        return str(d)[:10]


# ── AI research (real transformation-thesis profiles) ────────────────
def _conclusion_for(ts_score: Optional[float], ready: bool) -> str:
    ts = ts_score or 0
    if ready or ts >= 80:
        return "STRONG"
    if ts >= 60:
        return "MODERATE"
    return "WEAK"


def _honest_citation_line(ts_answers: List[Dict[str, Any]]) -> str:
    """Truthful citation sentence: only claim sources that actually back a
    VALIDATED YES answer. Never states 'every claim is cited to filing sources'
    when no such evidence survived validation (fixes the prior overclaim)."""
    try:
        import research_evidence_validator as _rev
        return _rev.citation_summary(ts_answers)
    except Exception:
        yes = [a for a in (ts_answers or []) if str(a.get("answer", "")).upper() == "YES"]
        srcs, seen = [], set()
        for a in yes:
            s = str(a.get("source") or "").strip()
            if s and s not in seen:
                seen.add(s)
                srcs.append(s)
        if not srcs:
            return "No transformation-story claim met the evidence bar; all answers are UNKNOWN/NO."
        return "Validated YES answers are cited to: " + "; ".join(srcs[:4]) + "."


def _ai_research_from(raw: Dict[str, Any], symbol: str) -> Dict[str, Any]:
    research = raw.get("research") or {}
    profiles = research.get("profiles") or []
    symbol = (symbol or "").upper().strip()
    prof = next((p for p in profiles if (p.get("symbol") or "").upper() == symbol), None)
    available = sorted((p.get("symbol") or "").upper() for p in profiles if p.get("symbol"))
    if not prof:
        return {
            "available": False,
            "symbol": symbol,
            "researched_symbols": available,
            "message": (f"No research profile for {symbol}. The transformation-thesis agent "
                        f"has only analysed {len(available)} symbols so far."),
            "source": "live",
        }

    ts_answers = prof.get("ts_answers") or []
    ts_score = prof.get("ts_score")
    ready = bool(prof.get("ready_for_conviction_v2"))
    unknown = prof.get("unknown_count")
    n_yes = sum(1 for a in ts_answers if str(a.get("answer")).upper() == "YES")
    # Honest 0-5 headline: evidence-validated YES answers (falls back to counting
    # surviving YES for older profiles written before ts_validated_yes existed).
    ts_validated_yes = prof.get("ts_validated_yes")
    if ts_validated_yes is None:
        ts_validated_yes = n_yes
    verdicts = [{
        "key": f"TS{i + 1}",
        "question_id": a.get("question_id"),
        "question": a.get("question"),
        "verdict": str(a.get("answer") or "UNKNOWN").upper(),
        "evidence": a.get("evidence") or "",
        "source": a.get("source") or "",
        "source_page": a.get("source_page"),
        "confidence": a.get("confidence") or "",
        "evidence_quality": a.get("evidence_quality") or "",
        "reasoning": a.get("reasoning") or "",
        "publication_date": a.get("publication_date") or "",
    } for i, a in enumerate(ts_answers)]

    # Honest citation line: only claim sources that actually back a validated YES.
    citation_line = _honest_citation_line(ts_answers)

    coverage = prof.get("coverage") or {}
    provenance = prof.get("provenance") or {}
    conclusion = _conclusion_for(ts_score, ready)
    company = prof.get("company") or symbol

    # honest risks: unresolved (UNKNOWN) checks + any coverage gaps
    risks = []
    for v in verdicts:
        if v["verdict"] == "UNKNOWN":
            risks.append(f"Unresolved: {v['question']} (no evidence found — needs human review).")
        elif v["verdict"] == "NO":
            risks.append(f"Fails check: {v['question']}.")
    missing_cov = [k for k, ok in coverage.items() if not ok]
    if missing_cov:
        risks.append("Evidence gaps in: " + ", ".join(missing_cov) + ".")
    if not risks:
        risks.append("All transformation checks answered from primary evidence — verify before sizing.")

    return {
        "available": True,
        "symbol": symbol,
        "name": company,
        "stages": ["Planning", "Gathering evidence", "Assessing", "Synthesizing", "Finalizing"],
        "transformation_score": ts_score,
        "ts_validated_yes": ts_validated_yes,
        "ts_total_questions": len(ts_answers),
        "conclusion": conclusion,
        "ready_for_conviction": ready,
        "needs_human_review": bool(prof.get("needs_human_review")),
        "unknown_count": unknown,
        "yes_count": n_yes,
        "total_checks": len(ts_answers),
        "ai_used": bool(prof.get("ai_used")),
        "generated_at": prof.get("generated_at"),
        "coverage": coverage,
        "provenance": provenance,
        "verdicts": verdicts,
        "verdict_summary": (
            f"{company}: {ts_validated_yes}/{len(ts_answers)} transformation-story checks are "
            f"evidence-validated YES"
            + (f" ({unknown} unresolved/UNKNOWN)" if unknown else "")
            + f". TS component for Conviction V2 = {ts_score}/100. "
            + citation_line
            + " Decision-support only — a human must sign off before any capital is committed."
        ),
        "risks": risks,
        "researched_symbols": available,
        "source": "live",
    }


def _research_agent_from(raw: Dict[str, Any]) -> Dict[str, Any]:
    research = raw.get("research") or {}
    profiles = research.get("profiles") or []
    if not profiles:
        raise RuntimeError("no research profiles on disk")
    # Human sign-off decisions (the review-queue state) — read the SAME sidecar
    # the Streamlit dashboard writes so both frontends stay in lock-step.
    try:
        import tab_research_agent as _tra
        signoffs = _tra.load_signoffs()
        signoff_ts = int(getattr(_tra, "HUMAN_SIGNOFF_TS_SCORE", 60))
    except Exception:
        signoffs, signoff_ts = {}, 60
    summ = research.get("summary") or {}
    out_profiles: List[Dict[str, Any]] = []
    for p in profiles:
        ts_answers = p.get("ts_answers") or []
        sym = (p.get("symbol") or "").upper()
        so = signoffs.get(sym, {}) or {}
        out_profiles.append({
            "symbol": sym,
            "company": p.get("company") or p.get("symbol"),
            "ts_score": p.get("ts_score"),
            "ts_validated_yes": p.get("ts_validated_yes",
                                      sum(1 for a in ts_answers
                                          if str(a.get("answer") or "").upper() == "YES")),
            "ts_total": len(ts_answers),
            "ready": bool(p.get("ready_for_conviction_v2")),
            "ai_used": bool(p.get("ai_used")),
            "unknown_count": p.get("unknown_count"),
            "needs_human_review": bool(p.get("needs_human_review")),
            "generated_at": p.get("generated_at"),
            "coverage": p.get("coverage") or {},
            "decision": so.get("decision", "pending"),
            "signoff_note": so.get("note", ""),
            "answers": [{
                "question": a.get("question"),
                "answer": str(a.get("answer") or "UNKNOWN").upper(),
                "confidence": a.get("confidence") or "",
                "evidence": a.get("evidence") or "",
                "source": a.get("source") or "",
                "evidence_quality": a.get("evidence_quality") or "",
                "reasoning": a.get("reasoning") or "",
                "publication_date": a.get("publication_date") or "",
            } for a in ts_answers],
        })
    out_profiles.sort(key=lambda x: (x["ts_score"] or 0), reverse=True)
    signed = sum(1 for p in out_profiles if p["decision"] in ("approved", "rejected"))
    n = len(out_profiles)
    avg = summ.get("avg_ts_score")
    if avg is None and n:
        avg = round(sum(int(p["ts_score"] or 0) for p in out_profiles) / n, 1)
    summary = {
        "total": summ.get("total") or n,
        "ready": summ.get("ready") or sum(1 for p in out_profiles if p["ready"]),
        "avg_ts_score": avg,
        "ai_used": summ.get("ai_used") or sum(1 for p in out_profiles if p["ai_used"]),
        "needs_review": summ.get("needs_review")
            if summ.get("needs_review") is not None
            else sum(1 for p in out_profiles if p["needs_human_review"]),
        "signed_off": signed,
    }
    return {"summary": summary, "profiles": out_profiles,
            "signoff_threshold": signoff_ts, "source": "live"}


_HEALTH_LABELS = {
    "snapshot_freshness": "Snapshot Freshness",
    "cron_status": "Cron Scheduler",
    "paper_engine": "Paper Engine",
    "broker_status": "Broker Connection",
    "db_size": "Database",
    "disk_space": "Disk Space",
    "replay_status": "Replay Engine",
    "holiday_status": "Market Calendar",
    "automation_status": "Automation",
}
_HEALTH_DOT = {"PASS": "green", "WARN": "amber", "FAIL": "red"}


def _system_health_from(raw: Dict[str, Any]) -> Dict[str, Any]:
    # Source of truth = the screener's "System" tab, whose headline status and
    # detailed check list come from readiness.get_readiness_report()
    # (PASS/WARN/FAIL). daily_health's infra checks are NOT rendered anywhere in
    # the screener, so we mirror readiness here and only fall back to daily_health
    # if a readiness report cannot be built.
    ready = raw.get("readiness") or {}
    r_checks = ready.get("checks") or []
    if r_checks:
        overall = (ready.get("overall") or "").upper()
        checks = r_checks
        generated_at = ready.get("timestamp")
        services = [{
            "name": c.get("label") or (c.get("check") or "").replace("_", " ").title(),
            "key": (c.get("label") or c.get("check") or "").strip().lower()
                    .replace(" ", "_").replace("&", "and"),
            "status": _HEALTH_DOT.get((c.get("status") or "").upper(), "amber"),
            "status_label": (c.get("status") or "").upper(),
            "detail": c.get("detail") or "",
        } for c in checks]
    else:
        # Fallback — daily_health infra checks (keeps the page alive if readiness
        # is unavailable). Not normally reached.
        report = raw.get("health") or {}
        checks = report.get("checks") or []
        if not checks:
            raise RuntimeError("no health report")
        overall = (report.get("overall") or "WARN").upper()
        generated_at = report.get("generated_at")
        services = [{
            "name": _HEALTH_LABELS.get(c.get("check"), (c.get("check") or "").replace("_", " ").title()),
            "key": c.get("check"),
            "status": _HEALTH_DOT.get((c.get("status") or "").upper(), "amber"),
            "status_label": (c.get("status") or "").upper(),
            "detail": c.get("detail") or "",
        } for c in checks]
    n_pass = sum(1 for c in checks if (c.get("status") or "").upper() == "PASS")
    n_warn = sum(1 for c in checks if (c.get("status") or "").upper() == "WARN")
    n_fail = sum(1 for c in checks if (c.get("status") or "").upper() == "FAIL")
    if overall not in ("PASS", "WARN", "FAIL"):
        overall = "FAIL" if n_fail else ("WARN" if n_warn else "PASS")
    mstatus = raw.get("mstatus") or {}
    return {
        "overall": overall,
        "summary": "%d checks: %d PASS, %d WARN, %d FAIL" % (len(checks), n_pass, n_warn, n_fail),
        "generated_at": generated_at,
        "checks_total": len(checks),
        "checks_pass": n_pass,
        "checks_warn": n_warn,
        "checks_fail": n_fail,
        "services": services,
        "market_status": mstatus.get("status"),
        "data_age_str": mstatus.get("data_age_str"),
        "source": "live",
    }


# ── public API ──────────────────────────────────────────────────────
# ── Live price overlay (Angel One → yfinance, short-TTL) ────────────
_PRICES_PRECOMPUTE = r"""
import json, sys, os, time, datetime

outpath = sys.argv[1]

from opportunity_finder import get_top_opportunities_from_snapshot
import market_data


def _sc(o):
    try:
        return int(o.get("score") or 0)
    except Exception:
        return 0


syms, seen = [], set()


def _add(s):
    if s and s not in seen:
        seen.add(s)
        syms.append(s)


# 1) Portfolio symbols FIRST so the cap never truncates a held name: long-term
#    broker holdings (notify.HOLDINGS_META) + open journal trades. The Portfolio
#    tab needs a live LTP for every holding, not only today's opportunities.
try:
    from notify import HOLDINGS_META
    for s in HOLDINGS_META.keys():
        _add(s)
except Exception:
    pass
try:
    import journal
    for t in (journal.get_open_trades() or []):
        _add(t.get("symbol"))
except Exception:
    pass
# P5 momentum paper holdings (2026-12-02, owner: "holdings not showing realtime updates"). ai_assisted: true
try:
    import sqlite3 as _sq
    _mc = _sq.connect("file:%s?mode=ro" % os.path.expanduser("~/momentum_paper_trading.db"), uri=True)
    for (_s,) in _mc.execute("SELECT symbol FROM mom_holdings WHERE shares > 0"):
        _add(_s)
    _mc.close()
except Exception:
    pass

# 2) then today's opportunities (Screener / Stock Workspace), highest score first
try:
    opps = sorted(get_top_opportunities_from_snapshot() or [], key=_sc, reverse=True)
except Exception:
    opps = []
for o in opps:
    _add(o.get("symbol"))

maxn = int(os.environ.get("NSE_PRICES_MAX", "120"))
syms = syms[:maxn]

try:
    prices = market_data.get_ltp_bulk(syms) or {}
except Exception:
    prices = {}

# Alert tickers (exchange-aware, incl. BSE) so the Alerts tab shows a LIVE
# Move %/price instead of the frozen scan-time value. Keyed by full .NS/.BO
# ticker via get_ltp_by_ticker (Angel for NSE, yfinance fallback for BSE).
ticker_prices = {}
try:
    import glob as _glob
    _afiles = sorted(_glob.glob("intraday_log_*.json"))
    if _afiles:
        with open(_afiles[-1]) as _af:
            _adata = json.load(_af)
        _atks, _aseen = [], set()
        for _a in (_adata if isinstance(_adata, list) else []):
            _t = _a.get("ticker")
            if _t and _t not in _aseen:
                _aseen.add(_t)
                _atks.append(_t)
        if _atks:
            ticker_prices = market_data.get_ltp_by_ticker(_atks) or {}
except Exception:
    ticker_prices = {}
try:
    source = market_data.get_data_source()
except Exception:
    source = "unknown"

# live index quotes for the Market tab (Nifty + India VIX; both fall back safely)
indices = {}
try:
    nf = market_data.get_nifty() or {}
    # ensure a real intraday %-change: Angel LTP index quotes sometimes lack a
    # pct, which would render a misleading flat 0.00% — fall back to the
    # yfinance index quote (the same source the LTP fallback already uses).
    if nf.get("pct") is None:
        try:
            yf = market_data._YFinanceProvider.get_nifty() or {}
            if yf.get("price"):
                nf = yf
        except Exception:
            pass
    if nf.get("price"):
        indices["nifty50"] = {
            "value": round(float(nf["price"]), 2),
            "change_pct": round(float(nf["pct"]), 2) if nf.get("pct") is not None else None,
            "source": nf.get("source"),
        }
except Exception:
    pass
try:
    vx = market_data.get_vix()
    if vx:
        vix_entry = {"value": round(float(vx), 2)}
        # add a live intraday %-change from the same Yahoo chart meta so the VIX
        # card is fully live (get_vix returns only the spot value).
        try:
            _vurl = ("https://query2.finance.yahoo.com/v8/finance/chart/%5EINDIAVIX"
                     "?interval=1d&range=5d")
            _vd = market_data._YFinanceProvider._fetch_json(_vurl)
            _vm = _vd["chart"]["result"][0]["meta"]
            _vp = float(_vm["regularMarketPrice"])
            _vpv = float(_vm.get("previousClose", _vp))
            vix_entry["value"] = round(_vp, 2)
            if _vpv:
                vix_entry["change_pct"] = round((_vp - _vpv) / _vpv * 100, 2)
        except Exception:
            pass
        indices["vix"] = vix_entry
except Exception:
    pass
try:
    _bnurl = ("https://query2.finance.yahoo.com/v8/finance/chart/%5ENSEBANK"
              "?interval=1m&range=1d")
    _bd = market_data._YFinanceProvider._fetch_json(_bnurl)
    _bm = _bd["chart"]["result"][0]["meta"]
    _bp = float(_bm["regularMarketPrice"])
    _bpv = float(_bm.get("previousClose", _bp))
    indices["banknifty"] = {
        "value": round(_bp, 2),
        "change_pct": round((_bp - _bpv) / _bpv * 100, 2) if _bpv else None,
        "source": "yfinance",
    }
except Exception:
    pass

out = {
    "as_of": datetime.datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
    "ts": time.time(),
    "source": source,
    "requested": len(syms),
    "count": len(prices),
    "prices": {k: round(float(v), 2) for k, v in prices.items() if v},
    "ticker_prices": {k: round(float(v), 2) for k, v in ticker_prices.items() if v},
    "indices": indices,
}
tmp = outpath + ".tmp"
with open(tmp, "w") as f:
    json.dump(out, f, default=str)
os.replace(tmp, outpath)
print("OK", len(prices))
"""


def _spawn_prices_refresh() -> None:
    """Non-blocking background refresh of the short-TTL live-price cache.
    Guards against stacking; self-heals a wedged prior spawn."""
    if not SS_DIR:
        return
    now = time.time()
    if _prices_refresh["running"] and (now - _prices_refresh["started"]) < _PRICES_REFRESH_TIMEOUT:
        return
    try:
        py = _resolve_python(SS_DIR)
        _prices_refresh["running"] = True
        _prices_refresh["started"] = now
        env = dict(os.environ)
        env["NSE_PRICES_MAX"] = str(_PRICES_MAX_SYMBOLS)
        proc = subprocess.Popen(
            [py, "-c", _PRICES_PRECOMPUTE, _PRICES_CACHE_PATH],
            cwd=str(SS_DIR),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
            env=env,
        )

        def _reap():
            try:
                proc.wait(timeout=_PRICES_REFRESH_TIMEOUT)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
            finally:
                _prices_refresh["running"] = False

        threading.Thread(target=_reap, daemon=True).start()
    except Exception as exc:  # noqa: BLE001
        _prices_refresh["running"] = False
        logger.info("prices refresh spawn failed (%s)", exc)


def get_live_prices() -> Dict[str, Any]:
    """Read the short-TTL live-price cache ({symbol: ltp}) produced in the
    swing_screener venv via market_data.get_ltp_bulk (Angel One → yfinance —
    the same canonical price source the Streamlit app uses). Triggers a
    background refresh when stale; returns {} when no cache exists yet."""
    if not LIVE_ENABLED or not SS_DIR:
        return {}
    data = None
    if os.path.exists(_PRICES_CACHE_PATH):
        try:
            with open(_PRICES_CACHE_PATH) as f:
                data = json.load(f)
        except Exception:
            data = None
    stale = True
    if data:
        age = time.time() - float(data.get("ts") or 0)
        stale = age > _PRICES_TTL
    if stale:
        _spawn_prices_refresh()
    if not data:
        return {}
    data["stale"] = stale
    return data


def _overlay_live_prices(out: Dict[str, Any]) -> None:
    """Overlay live LTP onto the snapshot screener rows — PRICE and its derived
    %-change only. Score / R:R / targets / setup remain the scan's own output
    (never recomputed live). Safe no-op until the first price cache is ready."""
    try:
        lp = get_live_prices()
    except Exception:
        lp = None
    prices = (lp or {}).get("prices") or {}
    live_n = 0
    for r in out.get("results", []):
        sym = r.get("symbol")
        px = prices.get(sym) if prices else None
        if not px:
            continue
        snap = r.get("price")
        r["snapshot_close"] = snap
        r["live_price"] = round(float(px), 2)
        r["price"] = round(float(px), 2)
        if snap:
            try:
                r["chg_pct"] = round((float(px) / float(snap) - 1) * 100, 2)
            except Exception:
                r["chg_pct"] = None
        live_n += 1
    out["prices_live"] = bool(live_n)
    out["prices_count"] = live_n
    out["prices_as_of"] = (lp or {}).get("as_of")
    out["prices_source"] = (lp or {}).get("source")
    out["prices_stale"] = bool((lp or {}).get("stale", True))


def _overlay_stock_price(ws: Dict[str, Any]) -> None:
    """Overlay live LTP onto a Stock Workspace payload — PRICE and its %-move
    only (identical convention to the screener overlay, so the same symbol shows
    the same price on both screens). Score / targets / setup stay the scan's."""
    try:
        lp = get_live_prices()
    except Exception:
        lp = None
    prices = (lp or {}).get("prices") or {}
    sym = (ws.get("symbol") or "").upper()
    px = prices.get(sym) if prices else None
    as_of = (lp or {}).get("as_of")
    source = (lp or {}).get("source")
    stale = bool((lp or {}).get("stale", True))
    if not px:
        # The shared cache only holds holdings/opps/alerts; for ANY other opened
        # symbol (a searched deep-dive, or an in-snapshot name outside the price
        # cap) fetch a single real-time LTP so the price is live, not a stale close.
        lt = _ondemand_ltp(sym)
        if lt:
            px = lt
            source = "ondemand"
            stale = False
            try:
                from datetime import datetime as _dtn
                as_of = _dtn.now().isoformat(timespec="seconds")
            except Exception:
                pass
    if not px:
        ws["price_live"] = False
        return
    snap = ws.get("price")
    ws["snapshot_close"] = snap
    ws["live_price"] = round(float(px), 2)
    ws["price"] = round(float(px), 2)
    if snap:
        try:
            ws["change_pct"] = round((float(px) / float(snap) - 1) * 100, 2)
        except Exception:
            pass
    ws["price_live"] = True
    ws["prices_as_of"] = as_of
    ws["prices_source"] = source
    ws["prices_stale"] = stale


def _overlay_market_indices(out: Dict[str, Any]) -> None:
    """Overlay live Nifty + India VIX quotes onto the Market indices cards.
    Breadth / sectors / flows stay from the morning snapshot (not prices). The
    values come from the same short-TTL cache the screener/portfolio use."""
    try:
        lp = get_live_prices()
    except Exception:
        lp = None
    live_idx = (lp or {}).get("indices") or {}
    idx = out.get("indices") or {}
    n = 0
    nf = live_idx.get("nifty50")
    if nf and nf.get("value"):
        cur = dict(idx.get("nifty50") or {})
        cur["value"] = nf["value"]
        if nf.get("change_pct") is not None:
            cur["change_pct"] = nf["change_pct"]
        cur["live"] = True
        idx["nifty50"] = cur
        n += 1
    vx = live_idx.get("vix")
    if vx and vx.get("value"):
        cur = dict(idx.get("vix") or {})
        cur["value"] = vx["value"]
        if vx.get("change_pct") is not None:
            cur["change_pct"] = vx["change_pct"]
        cur["live"] = True
        idx["vix"] = cur
        n += 1
    bn = live_idx.get("banknifty")
    if bn and bn.get("value"):
        cur = dict(idx.get("banknifty") or {})
        cur["value"] = bn["value"]
        if bn.get("change_pct") is not None:
            cur["change_pct"] = bn["change_pct"]
        cur["live"] = True
        idx["banknifty"] = cur
        n += 1
    out["indices"] = idx
    out["indices_live"] = bool(n)
    out["indices_as_of"] = (lp or {}).get("as_of")
    out["indices_source"] = (lp or {}).get("source")
    out["indices_stale"] = bool((lp or {}).get("stale", True))


def get_screener() -> Dict[str, Any]:
    """Real, current screener snapshot with a live LTP overlay on the price
    column (scores / R:R / targets stay from the scan). Raises on any failure."""
    if not LIVE_ENABLED:
        raise RuntimeError("live disabled")
    raw = _cached("_raw", _collect, swr=True)
    out = _screener_from(raw)
    try:
        _overlay_live_prices(out)
    except Exception as exc:  # noqa: BLE001
        logger.info("live price overlay skipped (%s)", exc)
    return out


def get_stock(symbol: str) -> Dict[str, Any]:
    """Real per-stock workspace. Prefers today's opportunity snapshot; for any
    symbol NOT in today's top scan, computes an on-demand workspace from the
    platform's authoritative single-symbol scorer (so global search resolves
    ANY liquid NSE name, not only the ~592 qualifying opportunities). Raises
    RuntimeError if the live bridge is unavailable; raises LookupError only when
    the symbol genuinely has no obtainable data (invalid/delisted/no history)."""
    if not LIVE_ENABLED:
        raise RuntimeError("live disabled")
    raw = _cached("_raw", _collect, swr=True)
    opps = raw.get("opps") or []
    sym = (symbol or "").upper()
    match = next((o for o in opps if (o.get("symbol") or "").upper() == sym), None)
    if match is not None:
        ws = _stock_from_opp(match)
        try:
            _overlay_stock_price(ws)
        except Exception as exc:  # noqa: BLE001
            logger.info("live stock price overlay skipped (%s)", exc)
        return ws
    # on-demand: score ANY symbol via the platform's own engine (live + fallback)
    ws = _analyze_symbol(sym)
    if ws is not None:
        try:
            _overlay_stock_price(ws)
        except Exception as exc:  # noqa: BLE001
            logger.info("live stock price overlay skipped (%s)", exc)
        return ws
    raise LookupError(sym)


def get_portfolio() -> Dict[str, Any]:
    """Real, current portfolio from the journal. Raises on any failure."""
    if not LIVE_ENABLED:
        raise RuntimeError("live disabled")
    raw = _cached("_raw", _collect, swr=True)
    return _portfolio_from(raw)


def get_journal() -> Dict[str, Any]:
    """Real trade journal (open + closed + stats) from the platform journal."""
    if not LIVE_ENABLED:
        raise RuntimeError("live disabled")
    raw = _cached("_raw", _collect, swr=True)
    return _journal_from(raw)


def get_tax() -> Dict[str, Any]:
    """Real STCG estimate + advance-tax ladder from the equity journal.
    Deliberately raises rather than caching stale tax figures across sessions."""
    if not LIVE_ENABLED:
        raise RuntimeError("live disabled")
    import weekly_review
    return weekly_review.get_tax_summary()


def get_market() -> Dict[str, Any]:
    """Real market session status + freshness (indices/breadth from snapshot)."""
    if not LIVE_ENABLED:
        raise RuntimeError("live disabled")
    raw = _cached("_raw", _collect, swr=True)
    out = _market_from(raw)
    try:
        _overlay_market_indices(out)
    except Exception as exc:  # noqa: BLE001
        logger.info("live indices overlay skipped (%s)", exc)
    return out


def get_home() -> Dict[str, Any]:
    """Real capital allocation + portfolio health for the Home directive."""
    if not LIVE_ENABLED:
        raise RuntimeError("live disabled")
    raw = _cached("_raw", _collect, swr=True)
    return _home_from(raw)


def get_alerts() -> Dict[str, Any]:
    """Real volume-spike intraday alerts (from the platform's intraday_log)."""
    if not LIVE_ENABLED:
        raise RuntimeError("live disabled")
    raw = _cached("_raw", _collect, swr=True)
    return _alerts_from(raw)


def get_paper() -> Dict[str, Any]:
    """Real paper-trading equity, analytics, positions + kill-switch state."""
    if not LIVE_ENABLED:
        raise RuntimeError("live disabled")
    raw = _cached("_raw", _collect, swr=True)
    return _paper_from(raw)


def get_paper_signals() -> List[Dict[str, Any]]:
    """Real recent signals from the paper engine's signals log (read-only)."""
    if not LIVE_ENABLED:
        raise RuntimeError("live disabled")
    raw = _cached("_raw", _collect, swr=True)
    rows = raw.get("papersignals")
    if rows is None:
        raise RuntimeError("no paper signals in live snapshot")
    return [_paper_signal_row(r) for r in rows]


def _opt_num(v: Any, nd: int = 2) -> Optional[float]:
    try:
        return round(float(v), nd)
    except (TypeError, ValueError):
        return None


def _opt_leg_row(leg: Dict[str, Any]) -> Dict[str, Any]:
    strike = leg.get("strike")
    try:
        strike = int(float(strike)) if strike is not None else None
    except (TypeError, ValueError):
        pass
    return {
        "tradingsymbol": leg.get("tradingsymbol"),
        "side": str(leg.get("side") or "").upper(),
        "strike": strike,
        "option_type": str(leg.get("option_type") or "").upper(),
        "qty": int(leg.get("qty") or 0),
        "entry_premium": _opt_num(leg.get("entry_premium")),
        "exit_premium": _opt_num(leg.get("exit_premium")),
    }


def _opt_legs_label(legs: List[Dict[str, Any]]) -> str:
    """Compact multi-leg summary, e.g. 'B 25000CE ×75  S 25200CE ×75'."""
    parts = []
    for lg in legs:
        side = "B" if lg.get("side") == "BUY" else "S"
        strike = lg.get("strike")
        strike_s = str(int(strike)) if isinstance(strike, (int, float)) else str(strike or "")
        parts.append(f"{side} {strike_s}{lg.get('option_type') or ''} ×{lg.get('qty') or 0}")
    return "  ".join(parts)


def _opt_position_row(p: Dict[str, Any]) -> Dict[str, Any]:
    legs = [_opt_leg_row(l) for l in (p.get("legs") or [])]
    return {
        "id": p.get("id"),
        "strategy": p.get("strategy"),
        "underlying": p.get("underlying"),
        "expiry": p.get("expiry"),
        "direction": p.get("direction"),
        "lots": p.get("lots"),
        "lot_size": p.get("lot_size"),
        "net_debit_total": _opt_num(p.get("net_debit_total")),
        "max_loss": _opt_num(p.get("max_loss")),
        "max_profit": _opt_num(p.get("max_profit")),
        "breakeven": _opt_num(p.get("breakeven")),
        "entry_date": p.get("entry_date") or _fmt_day(p.get("entry_time")),
        "entry_reason": p.get("entry_reason"),
        "signal_source": p.get("signal_source"),
        "score": p.get("score"),
        "legs": legs,
        "legs_label": _opt_legs_label(legs),
    }


def _opt_closed_row(c: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "id": c.get("id"),
        "strategy": c.get("strategy"),
        "underlying": c.get("underlying"),
        "expiry": c.get("expiry"),
        "direction": c.get("direction"),
        "entry_date": c.get("entry_date") or _fmt_day(c.get("entry_time")),
        "exit_date": c.get("exit_date") or _fmt_day(c.get("exit_time")),
        "gross_pnl": _opt_num(c.get("gross_pnl")),
        "charges_total": _opt_num(c.get("charges_total")),
        "net_pnl": _opt_num(c.get("net_pnl")),
        "pnl_pct": _opt_num(c.get("pnl_pct")),
        "exit_reason": c.get("exit_reason"),
    }


def _paper_options_from(raw: Dict[str, Any]) -> Dict[str, Any]:
    """Shape the isolated OPTIONS paper book (state + open/closed) for the React
    Paper → Options sub-tab. All values come straight from options_paper_engine;
    nothing here is recomputed. Positions are marked to market when live option
    quotes are available (marked_to_market=True), else carried at cost basis."""
    state = raw.get("state") or {}
    positions = raw.get("positions") or []
    closed = raw.get("closed") or []

    initial = _opt_num(state.get("initial_capital")) or 200000.0
    cash = _opt_num(state.get("cash")) or 0.0
    positions_value = _opt_num(state.get("positions_value")) or 0.0
    total_value = _opt_num(state.get("total_value"))
    if total_value is None:
        total_value = cash + positions_value
    ret = state.get("total_return_pct")
    if ret is None and initial:
        ret = (total_value - initial) / initial * 100.0

    return {
        "initial_capital": round(initial, 0),
        "cash": round(cash, 0),
        "open_positions": int(state.get("open_positions") or len(positions)),
        "cost_basis": _opt_num(state.get("cost_basis")) or 0.0,
        "positions_value": round(positions_value, 0),
        "unrealized_pnl": _opt_num(state.get("unrealized_pnl")) or 0.0,
        "realized_pnl": _opt_num(state.get("realized_pnl")) or 0.0,
        "total_value": round(total_value, 0),
        "return_pct": round(float(ret or 0.0), 2),
        "marked_to_market": bool(state.get("marked_to_market")),
        "positions": [_opt_position_row(p) for p in positions],
        "closed_trades": [_opt_closed_row(c) for c in closed],
        "price_source": "Live · Angel One" if state.get("marked_to_market") else "Book · cost basis",
        "is_live": bool(state.get("marked_to_market")),
        "source": "live",
    }


def get_paper_options() -> Dict[str, Any]:
    """Real OPTIONS paper book — isolated ₹2,00,000 ledger, read-only + offline-safe."""
    if not LIVE_ENABLED:
        raise RuntimeError("live disabled")
    raw = _cached("_options", _collect_options, ttl=30)
    return _paper_options_from(raw)


def _selflearn_from(raw: Dict[str, Any]) -> Dict[str, Any]:
    """Shape the multi-agent self-learning digest for the React terminal.

    Read-only mirror: every field comes straight from self_learning_agents; the
    proposals are recommend-only suggestions (nothing is applied). Proposals are
    capped for the UI but kept in the coordinator's cross-domain rank order."""
    digest = raw.get("digest") or {}
    agents = []
    for a in digest.get("agents") or []:
        st = a.get("status") or {}
        agents.append({
            "agent": a.get("agent"),
            "domain": a.get("domain"),
            "ok": bool(a.get("ok")),
            "source": st.get("source"),
            "sample": st.get("sample"),
            "sample_label": st.get("sample_label"),
            "open_proposals": st.get("open_proposals") or 0,
            "tiers": st.get("tiers") or {},
            "forward_observations": st.get("forward_observations"),
            "robust": st.get("robust") or [],
            "errors": a.get("errors"),
        })

    def _prop(p: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "domain": p.get("domain"),
            "key": p.get("key"),
            "title": p.get("title"),
            "param": p.get("param"),
            "current": p.get("current"),
            "suggested": p.get("suggested"),
            "evidence_tier": p.get("evidence_tier"),
            "severity": p.get("severity"),
            "confidence": p.get("confidence"),
            "sample_size": p.get("sample_size"),
            "forward": bool(p.get("forward")),
            "in_sample_capped": bool(p.get("in_sample_capped")),
            "detail": p.get("detail"),
            "rank_score": p.get("rank_score"),
        }

    proposals = [_prop(p) for p in (digest.get("proposals") or [])[:20]]
    return {
        "as_of": digest.get("at"),
        "verdict": digest.get("verdict"),
        "totals": digest.get("totals") or {},
        "agents": agents,
        "proposals": proposals,
        "meta": digest.get("meta") or [],
        "recommendations": digest.get("recommendations") or [],
        "firewall": digest.get("firewall"),
        "source": "live",
    }


def get_selflearn_agents() -> Dict[str, Any]:
    """Multi-agent self-learning digest (options + intraday) — recommend-only,
    read-only mirror of self_learning_agents.Coordinator."""
    if not LIVE_ENABLED:
        raise RuntimeError("live disabled")
    raw = _cached("_selflearn", _collect_selflearn, ttl=300)
    return _selflearn_from(raw)


# ── Research audit: specialist agents + reconciliation + robust gate ──
# Runs the discipline-split research engine (research_agents) and the
# recommend-only rotation layer (strategy_rotation) in the screener venv.
# Both are strictly read-only: they analyse an immutable snapshot and return
# an evidence tier plus the explicit reasons that block promotion. Nothing
# here can change a gate, a score, a threshold or a position.
_RESEARCH_COLLECTOR = r"""
import json, sys
out = {"ok": False}
try:
    import research_agents as ra
    import strategy_rotation as sr
    snap = ra.load_snapshot()
    report = ra.ResearchOrchestrator().run(snap=snap)
    out["report"] = report
    try:
        out["rotation"] = sr.RotationCoordinator().run(snap=snap, report=report)
    except Exception as e:
        out["rotation_error"] = "%s: %s" % (type(e).__name__, e)
    out["ok"] = True
except Exception as e:
    out["error"] = "%s: %s" % (type(e).__name__, e)
sys.stdout.write("<<<NSE_JSON>>>" + json.dumps(out, default=str))
"""


def _collect_research() -> Dict[str, Any]:
    if not SS_DIR:
        raise RuntimeError("swing_screener directory not found")
    py = _resolve_python(SS_DIR)
    proc = subprocess.run(
        [py, "-c", _RESEARCH_COLLECTOR],
        cwd=str(SS_DIR),
        capture_output=True,
        text=True,
        timeout=_SUBPROCESS_TIMEOUT,
    )
    out = proc.stdout or ""
    idx = out.find(_SENTINEL)
    if idx == -1:
        raise RuntimeError(
            f"research collector produced no JSON (rc={proc.returncode}): "
            f"{(proc.stderr or out)[-300:]}"
        )
    data = json.loads(out[idx + len(_SENTINEL):])
    if not data.get("ok"):
        raise RuntimeError(data.get("error") or "research collector failed")
    return data


def _research_from(raw: Dict[str, Any]) -> Dict[str, Any]:
    """Shape the research audit for the terminal.

    Deliberately surfaces the BLOCKING reasons alongside the tier: a tier is
    never shown without the evidence that produced it, and an agent that did
    not run is reported as UNAVAILABLE rather than being counted as agreement.
    """
    report = raw.get("report") or {}
    recon = report.get("reconciliation") or {}
    gate = report.get("gate") or {}
    rotation = raw.get("rotation") or {}

    agents = []
    for a in report.get("agents") or []:
        agents.append({
            "name": a.get("name"),
            "title": a.get("title"),
            "verdict": a.get("verdict"),
            "tier_cap": a.get("tier_cap"),
            "headline": a.get("headline"),
            "findings": [
                {"severity": f.get("severity"), "code": f.get("code"),
                 "text": f.get("text")}
                for f in (a.get("findings") or [])
            ],
            "error": a.get("error"),
            "ms": (report.get("agent_ms") or {}).get(a.get("name")),
        })

    rot = []
    for r in (rotation.get("recommendations") or []):
        rot.append({
            "strategy": r.get("strategy"),
            "current_status": r.get("current_status"),
            "recommended_status": r.get("recommended_status"),
            "changed": bool(r.get("changed")),
            "evidence_tier": r.get("evidence_tier"),
            "permission": r.get("permission"),
            "production_effect": r.get("production_effect") or "NONE",
            "criteria": r.get("criteria") or [],
            "confidence": r.get("confidence"),
            "sample_size": r.get("sample_size"),
            "net_pnl": r.get("net_pnl"),
            "regime": r.get("regime"),
            "reason": r.get("reason"),
            "blocking_caveats": r.get("blocking_caveats") or [],
        })

    return {
        "run_id": report.get("run_id"),
        "as_of": report.get("created_at"),
        "snapshot_id": report.get("snapshot_id"),
        "code_version": report.get("code_version"),
        "wall_ms": report.get("wall_ms"),
        "snapshot_intact": report.get("snapshot_intact"),
        "agents": agents,
        "conflicts": recon.get("conflicts") or [],
        "failed_agents": recon.get("failed_agents") or [],
        "unavailable_agents": recon.get("unavailable_agents") or [],
        "claimed_tier": gate.get("claimed_tier"),
        "final_tier": gate.get("final_tier"),
        "robust_allowed": bool(gate.get("robust_allowed")),
        "blocking_reasons": gate.get("blocking_reasons") or [],
        "new_trades": gate.get("new_trades"),
        "new_days": gate.get("new_days"),
        "reaudit_progress": gate.get("reaudit_progress"),
        "min_trl_note": gate.get("min_trl_note"),
        "family": gate.get("family_size"),
        "regime_coverage": report.get("regime_coverage") or {},
        "production_state": report.get("production_state") or "UNCHANGED",
        "lifecycle": report.get("lifecycle") or {},
        "rotation": {
            "frozen": bool(rotation.get("frozen")),
            "best_tier": rotation.get("best_tier"),
            "permission": rotation.get("permission"),
            "production_effect": rotation.get("production_effect") or "NONE",
            "any_change_recommended": bool(
                rotation.get("any_change_recommended")),
            "global_caveats": rotation.get("global_caveats") or [],
            "recommendations": rot,
            "error": raw.get("rotation_error"),
        },
        "firewall": report.get("firewall"),
        "source": "live",
    }


def get_research_audit() -> Dict[str, Any]:
    """Discipline-split research audit + recommend-only rotation view."""
    if not LIVE_ENABLED:
        raise RuntimeError("live disabled")
    raw = _cached("_research", _collect_research, ttl=300)
    return _research_from(raw)


def get_killswitch() -> Dict[str, Any]:
    """Real broker kill-switch status (read-only, from the platform DB)."""
    if not LIVE_ENABLED:
        raise RuntimeError("live disabled")
    raw = _cached("_raw", _collect, swr=True)
    return _killswitch_status(raw)



def get_research_agent() -> Dict[str, Any]:
    """Real research-agent profiles (thesis scores + citations) + summary."""
    if not LIVE_ENABLED:
        raise RuntimeError("live disabled")
    raw = _cached("_raw", _collect, swr=True)
    return _research_agent_from(raw)


def get_system_health() -> Dict[str, Any]:
    """Real, offline-safe system health (daily_health checks) + market freshness."""
    if not LIVE_ENABLED:
        raise RuntimeError("live disabled")
    raw = _cached("_raw", _collect, swr=True)
    return _system_health_from(raw)


# ── Market Intelligence (sector rotation + PEAD + re-entry) ─────────
# Mirrors the swing_screener Streamlit "Market Intel" tab's three sub-panels:
#   1) Sector Rotation  (sector_engine disk cache + money-flow summary)
#   2) PEAD + Momentum  (pead_screener.get_pead_summary)
#   3) Re-entry         (reentry_signals.get_reentry_candidates)
# Runs entirely inside the swing_screener venv via a subprocess that writes an
# atomic JSON cache; get_intel_live() serves it fast with an honest as_of/stale.
_INTEL_PRECOMPUTE = r"""
import json, sys, os, time, datetime
from dataclasses import asdict, is_dataclass

outpath = sys.argv[1]
ssdir = sys.argv[2]
out = {
    "as_of": datetime.datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
    "ts": time.time(),
    "source": "live",
    "errors": {},
}


def safe(name, fn, default):
    try:
        return fn()
    except Exception as e:
        out["errors"][name] = "%s: %s" % (type(e).__name__, e)
        return default


# 1) Sectors — read the platform's disk cache directly (robust against an
#    in-process mid-refresh window that would otherwise return []). Trim heavy
#    diagnostic fields; keep the per-sector leaders the expand row renders.
def _load_sectors():
    rows = []
    p = os.path.join(ssdir, "sector_cache.json")
    try:
        with open(p) as f:
            rows = (json.load(f) or {}).get("results") or []
    except Exception:
        rows = []
    if not rows:
        import sector_engine as se
        raw = se.get_cached_results() or []
        rows = [asdict(x) if is_dataclass(x) else x for x in raw]
    keep = ("rank", "name", "score", "trend_label", "trend_icon", "return_1d",
            "return_5d", "return_1m", "breadth_pct", "breadth_above",
            "breadth_total", "vol_expansion")
    trimmed = []
    for s in rows:
        t = dict((k, s.get(k)) for k in keep)
        leaders = []
        for l in (s.get("leaders") or [])[:8]:
            leaders.append({
                "symbol": l.get("symbol"),
                "rs_score": l.get("rs_score"),
                "momentum_score": l.get("momentum_score"),
                "rsi": l.get("rsi"),
                "status": l.get("status"),
            })
        t["leaders"] = leaders
        trimmed.append(t)
    return trimmed


sectors = safe("sectors", _load_sectors, [])
out["sectors"] = sectors


# 2) Money flow — engine summary if warm; else derive honestly from the sector
#    trend labels/scores (top = inflow, bottom = outflow), flagged derived.
def _load_money_flow():
    import sector_rotation as sr
    mf = sr.get_money_flow_summary() or {}
    if mf.get("strong") or mf.get("weak"):
        return {"strong": mf.get("strong") or [], "weak": mf.get("weak") or []}
    up = ("leading", "strengthening", "improving")
    down = ("lagging", "weakening", "deteriorating")
    strong = [s["name"] for s in sectors if str(s.get("trend_label", "")).lower() in up][:6]
    weak = [s["name"] for s in sectors if str(s.get("trend_label", "")).lower() in down][:6]
    if not strong and sectors:
        strong = [s["name"] for s in sectors[:5]]
    if not weak and sectors:
        weak = [s["name"] for s in sectors[-5:]]
    return {"strong": strong, "weak": weak, "derived": True}


out["money_flow"] = safe("money_flow", _load_money_flow, {"strong": [], "weak": []})


# 3) PEAD + Momentum
def _load_pead():
    import pead_screener as ps
    return ps.get_pead_summary() or {}


out["pead"] = safe("pead", _load_pead, {})


# 4) Re-entry candidates
def _load_reentry():
    import reentry_signals as rs
    return rs.get_reentry_candidates(lookback_days=30) or []


out["reentry"] = safe("reentry", _load_reentry, [])

tmp = outpath + ".tmp"
with open(tmp, "w") as f:
    json.dump(out, f, default=str)
os.replace(tmp, outpath)
print("OK")
"""


def _spawn_intel_refresh() -> None:
    """Kick off a non-blocking background precompute of the intel cache. Guards
    against stacking refreshes; self-heals if a prior spawn wedged."""
    if not SS_DIR:
        return
    now = time.time()
    if _intel_refresh["running"] and (now - _intel_refresh["started"]) < _INTEL_REFRESH_TIMEOUT:
        return
    try:
        py = _resolve_python(SS_DIR)
        _intel_refresh["running"] = True
        _intel_refresh["started"] = now
        proc = subprocess.Popen(
            [py, "-c", _INTEL_PRECOMPUTE, _INTEL_CACHE_PATH, str(SS_DIR)],
            cwd=str(SS_DIR),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )

        def _reap():
            try:
                proc.wait(timeout=_INTEL_REFRESH_TIMEOUT)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
            finally:
                _intel_refresh["running"] = False

        threading.Thread(target=_reap, daemon=True).start()
    except Exception as exc:  # noqa: BLE001
        _intel_refresh["running"] = False
        logger.info("intel refresh spawn failed (%s)", exc)


def get_intel_live() -> Dict[str, Any]:
    """Serve the precomputed Market-Intel cache (sectors + money flow + PEAD +
    re-entry). Triggers a background refresh when stale, but always returns the
    last good cache instantly. Raises when no usable cache exists yet so the
    caller falls back to the baked demo intel."""
    if not LIVE_ENABLED:
        raise RuntimeError("live disabled")
    data = None
    if os.path.exists(_INTEL_CACHE_PATH):
        try:
            with open(_INTEL_CACHE_PATH) as f:
                data = json.load(f)
        except Exception:
            data = None
    stale = True
    if data:
        age = time.time() - float(data.get("ts") or 0)
        stale = age > _INTEL_TTL
    if stale:
        _spawn_intel_refresh()
    if not data or not (data.get("sectors") or (data.get("pead") or {}).get("rows")):
        raise RuntimeError("intel cache not ready")
    data["stale"] = stale
    data.setdefault("source", "live")
    return data


# ── Intraday: intraday_v2 "selective strength" (the intraday paper book's strategy) ──
_V2_TOP_K = 2
_V2_RULES = ("10:30 decision · only if NIFTY is up since its prior close · RS vs NIFTY ≥ 4% · "
             "RVOL ≥ 3× (09:15–10:25 volume vs 10-session average) · top 2 by RS · "
             "stop 3× ATR (≤ 5%) · no target · exit 15:15")


def _v2_positions(day: str) -> List[Dict[str, Any]]:
    """Today's V2 rows from the intraday paper book, opened read-only (the runner owns it)."""
    import sqlite3
    path = os.path.expanduser("~/intraday_paper_trading.db")
    if not os.path.exists(path):
        return []
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    try:
        rows = con.execute(
            "SELECT symbol, status, entry_price, shares, stop_loss, entry_time, exit_price, exit_reason, "
            "net_pnl FROM id_positions WHERE setup_type LIKE 'V2%' AND entry_date = ? ORDER BY id",
            (day,)).fetchall()
    finally:
        con.close()
    return [dict(r) for r in rows]


def _v2_entries_enabled() -> Optional[bool]:
    """intraday_paper_runner.ENTRIES_ENABLED, read from the source (the backend does not import
    the runner). None if it cannot be read."""
    try:
        txt = (Path(str(SS_DIR)) / "intraday_paper_runner.py").read_text()
    except OSError:
        return None
    m = re.search(r"^ENTRIES_ENABLED\s*=\s*(True|False)", txt, re.M)
    return None if not m else m.group(1) == "True"


def get_intraday_live() -> Dict[str, Any]:
    """The Intraday page shows intraday_v2 ("selective strength"), the strategy the intraday
    paper book trades since 2026-11-03 (the ICS / VIVEK intraday_signals_*.json feed it used to
    show was retired with that strategy). Everything comes from files the platform writes:
    ~/intraday_v2_decisions.jsonl (one record per 10:30 decision, including the would-have
    picks on NIFTY-down days), ~/intraday_v2_universe.json (the pre-market universe build) and
    today's V2 rows in ~/intraday_paper_trading.db. Before the day's decision it reports the
    status and shows the previous decision's names flagged stale -- nothing is invented."""
    if not LIVE_ENABLED or not SS_DIR:
        raise RuntimeError("live disabled")
    import datetime as _dt
    now = _dt.datetime.now()
    today = now.date().isoformat()

    last: Optional[Dict[str, Any]] = None
    try:
        with open(os.path.expanduser("~/intraday_v2_decisions.jsonl")) as f:
            for line in f:
                try:
                    last = json.loads(line) if line.strip() else last
                except ValueError:
                    continue
    except OSError:
        pass
    try:
        with open(os.path.expanduser("~/intraday_v2_universe.json")) as f:
            u = json.load(f)
        universe = {"date": u.get("date"), "size": len(u.get("symbols") or []),
                    "ready": u.get("date") == today and bool(u.get("rvol_base"))}
    except (OSError, ValueError):
        universe = {"date": None, "size": 0, "ready": False}

    decided = bool(last) and last.get("date") == today
    nifty = last.get("nifty_ret") if decided else None
    if decided and last.get("gate_ok"):
        status, message = "decided", "NIFTY %+.2f%% at 10:30 — gate open" % (100 * (nifty or 0.0))
    elif decided:
        status, message = "gate_closed", ("NIFTY %+.2f%% at 10:30 — gate closed, no trade today "
                                          "(the names that would have qualified are shown)" % (100 * (nifty or 0.0)))
    elif _v2_entries_enabled() is False:
        status, message = "paused", ("Intraday paper trading is paused: no intraday strategy passed the 4-year test "
                                     "(2022-26). Running instead in paper: monthly momentum + BANKNIFTY condor")
    elif now.weekday() >= 5:
        status, message = "market_closed", "Market closed — next decision at 10:30 on the next trading day"
    elif not universe["ready"] and now.time() >= _dt.time(9, 50):
        status, message = "no_universe", "Today's pre-market universe build did not complete — no trade today"
    elif now.time() < _dt.time(10, 35):
        status, message = "pending", ("Decision at 10:30 · universe of %d names ready" % universe["size"]
                                      if universe["ready"] else "Decision at 10:30 · pre-market universe build pending")
    else:
        status, message = "no_decision", "No 10:30 decision was recorded today"

    # positions of the decision being shown (today's, or the last one's when the page is stale or
    # paused), so a past fill shows as BOUGHT with its P&L instead of as a fresh-looking pick
    positions = {p["symbol"]: p for p in _v2_positions((last or {}).get("date") or today)}
    cands: List[Dict[str, Any]] = []
    for i, q in enumerate((last or {}).get("qualifying") or []):
        sym = q.get("symbol")
        pos = positions.pop(sym, None)
        if pos:
            decision = "BOUGHT"
        elif not (last or {}).get("gate_ok"):
            decision = "GATE CLOSED"
        elif i < _V2_TOP_K:
            decision = "PICK — NOT FILLED" if decided else "OLD PICK"
        else:
            decision = "QUALIFIED"
        cands.append({"symbol": sym, "decision": decision, "rank": i + 1, "rs": q.get("rs"), "ret": q.get("ret"),
                      "rvol": q.get("rvol"), "close_1025": q.get("close"),
                      "setup": "RS %+.1f%% · RVOL %.1f×" % (100 * (q.get("rs") or 0.0), q.get("rvol") or 0.0),
                      "position": pos})
    for sym, pos in positions.items():            # bought but missing from the logged list
        cands.append({"symbol": sym, "decision": "BOUGHT", "rank": None, "setup": "V2", "position": pos})

    return {
        "strategy": "intraday_v2 · selective strength",
        "as_of": (last or {}).get("at") if decided else now.isoformat(timespec="seconds"),
        "market_date": (last or {}).get("date") if last else today,
        "decision_date": (last or {}).get("date"),
        "status": status,
        "message": message,
        "nifty_ret": nifty,
        "gate_ok": (last or {}).get("gate_ok") if decided else None,
        "universe": universe,
        "rules": _V2_RULES,
        "changed_count": 0,
        "candidates": cands,
        "source": "live",
        "stale": not decided and bool(last),
    }


# ── Entry confirmation (real entry_report — matches Streamlit TAB 4 "Entry") ──
# get_entry_confirmation() fetches a live price per opportunity to classify each
# into IN-ZONE (entry_ready) / CHASING (wait) / NOT-YET (watch), so it is slow.
# A background subprocess precomputes it into a disk cache, remapped into the
# exact shape the React Entry page expects. The screener's Entry tab renders the
# SAME get_entry_confirmation output, so the terminal matches it by construction.
_ENTRY_PRECOMPUTE = r"""
import json, sys, os, time, datetime

outpath = sys.argv[1]
ssdir = sys.argv[2]

from journal import get_open_trades
from opportunity_finder import get_top_opportunities_from_snapshot
from entry_report import get_entry_confirmation

opps = get_top_opportunities_from_snapshot() or []
try:
    trades = get_open_trades() or []
except Exception:
    trades = []

by_sym = {}
for o in opps:
    s = o.get("symbol")
    if s and s not in by_sym:
        by_sym[s] = o

d = get_entry_confirmation(open_trades=trades, opportunities=opps) or {}
groups = d.get("groups") or {}
stats = d.get("stats") or {}
nifty = d.get("nifty_now") or {}


def _card(it):
    sym = it.get("symbol")
    src = by_sym.get(sym) or {}
    return {
        "symbol": sym,
        "name": src.get("name") or src.get("company") or sym,
        "sector": src.get("sector") or "Other",
        "score": it.get("score"),
        "confidence_pct": it.get("confidence_pct"),
        "price": it.get("current_price"),
        "zone_low": it.get("zone_low"),
        "zone_high": it.get("zone_high"),
        "stop": it.get("stop"),
        "target_1": it.get("target_1"),
        "target_2": it.get("target_2"),
        "rr_ratio": it.get("rr_ratio"),
        "adx": it.get("adx"),
        "rsi": src.get("rsi"),
        "vol_ratio": it.get("vol_ratio"),
        "ret_1m": it.get("ret_1m"),
        "setup": it.get("setup_type") or src.get("setup_type") or src.get("setup"),
        "risk_level": src.get("risk_level") or src.get("risk"),
        "expected_holding_days": it.get("expected_holding_days"),
        "verdict": it.get("verdict"),
        "why": it.get("why_narrative") or src.get("why"),
    }


def _cards(items):
    return [_card(x) for x in (items or [])]


out = {
    "generated_at": d.get("generated_at"),
    "as_of": datetime.datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
    "ts": time.time(),
    "source": "live",
    "signal": d.get("overall_signal"),
    "sizing_pct": d.get("sizing_pct"),
    "reason": d.get("verdict_sentence"),
    "nifty": {"price": nifty.get("price"), "chg_pct": nifty.get("chg_from_prev_close")},
    "counts": {
        "ready": stats.get("entry_ready", len(groups.get("entry_ready") or [])),
        "wait": stats.get("wait", len(groups.get("wait") or [])),
        "watch": stats.get("watch", len(groups.get("watch") or [])),
    },
    "entry_ready": _cards(groups.get("entry_ready")),
    "wait": _cards(groups.get("wait")),
    "watch": _cards(groups.get("watch")),
}

tmp = outpath + ".tmp"
with open(tmp, "w") as f:
    json.dump(out, f, default=str)
os.replace(tmp, outpath)
print("OK")
"""


def _spawn_entry_refresh() -> None:
    """Kick off a non-blocking background precompute of the entry cache. Guards
    against stacking refreshes; self-heals if a prior spawn wedged."""
    if not SS_DIR:
        return
    now = time.time()
    if _entry_refresh["running"] and (now - _entry_refresh["started"]) < _ENTRY_REFRESH_TIMEOUT:
        return
    try:
        py = _resolve_python(SS_DIR)
        _entry_refresh["running"] = True
        _entry_refresh["started"] = now
        proc = subprocess.Popen(
            [py, "-c", _ENTRY_PRECOMPUTE, _ENTRY_CACHE_PATH, str(SS_DIR)],
            cwd=str(SS_DIR),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )

        def _reap():
            try:
                proc.wait(timeout=_ENTRY_REFRESH_TIMEOUT)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
            finally:
                _entry_refresh["running"] = False

        threading.Thread(target=_reap, daemon=True).start()
    except Exception as exc:  # noqa: BLE001
        _entry_refresh["running"] = False
        logger.info("entry refresh spawn failed (%s)", exc)


def get_entry_live() -> Dict[str, Any]:
    """Serve the precomputed Entry-confirmation cache (the same
    entry_report.get_entry_confirmation() output the Streamlit 'Entry' tab
    renders): market signal + sizing + NIFTY + entry_ready/wait/watch groups.
    Triggers a background refresh when stale but always returns the last good
    cache instantly. Raises when no usable cache exists yet so the caller falls
    back to the baked demo entry data."""
    if not LIVE_ENABLED or not SS_DIR:
        raise RuntimeError("live disabled")
    data = None
    if os.path.exists(_ENTRY_CACHE_PATH):
        try:
            with open(_ENTRY_CACHE_PATH) as f:
                data = json.load(f)
        except Exception:
            data = None
    stale = True
    if data:
        age = time.time() - float(data.get("ts") or 0)
        stale = age > _ENTRY_TTL
    if stale:
        _spawn_entry_refresh()
    if not data or not (
        data.get("entry_ready") or data.get("wait") or data.get("watch")
        or data.get("signal")
    ):
        raise RuntimeError("entry cache not ready")
    data["stale"] = stale
    data.setdefault("source", "live")
    return data


# ── Today's Movers (NSE discovery → existing OUR/VIVEK analysis) ─────
# todays_movers.discover() identifies stocks moving strongly TODAY from official
# NSE structured lists (top gainers, most-active by volume, near-52W-high) and
# runs the EXISTING swing analysis (OUR + VIVEK) on them. "Moving up today" is a
# DISCOVERY signal only — the per-row verdict (INVESTIGATE/WATCH/REJECT/UNKNOWN)
# is a LABEL over existing engine outputs, never a new composite score. The call
# is multi-second, so a background subprocess precomputes it into a disk cache
# that get_movers_live() serves instantly with an honest as_of/freshness.
_MOVERS_PRECOMPUTE = r"""
import json, sys, os, time, datetime

outpath = sys.argv[1]
limit = int(sys.argv[2]) if len(sys.argv) > 2 else 30

# Repair a broken SSL bundle inherited from an interactive shell (mirrors the
# other collectors) so the NSE fetch + yfinance OHLCV pull work.
try:
    _cur = os.environ.get("SSL_CERT_FILE")
    if not _cur or not os.path.exists(_cur):
        import certifi
        os.environ["SSL_CERT_FILE"] = certifi.where()
        os.environ.setdefault("REQUESTS_CA_BUNDLE", certifi.where())
except Exception:
    pass

import todays_movers
res = todays_movers.discover(limit=limit)
res["as_of"] = datetime.datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
res["ts"] = time.time()

tmp = outpath + ".tmp"
with open(tmp, "w") as f:
    json.dump(res, f, default=str)
os.replace(tmp, outpath)
print("OK")
"""


def _spawn_movers_refresh() -> None:
    """Kick off a non-blocking background precompute of the movers cache. Guards
    against stacking refreshes; self-heals if a prior spawn wedged."""
    if not SS_DIR:
        return
    now = time.time()
    if _movers_refresh["running"] and (now - _movers_refresh["started"]) < _MOVERS_REFRESH_TIMEOUT:
        return
    try:
        py = _resolve_python(SS_DIR)
        _movers_refresh["running"] = True
        _movers_refresh["started"] = now
        proc = subprocess.Popen(
            [py, "-c", _MOVERS_PRECOMPUTE, _MOVERS_CACHE_PATH, str(_MOVERS_LIMIT)],
            cwd=str(SS_DIR),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )

        def _reap():
            try:
                proc.wait(timeout=_MOVERS_REFRESH_TIMEOUT)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
            finally:
                _movers_refresh["running"] = False

        threading.Thread(target=_reap, daemon=True).start()
    except Exception as exc:  # noqa: BLE001
        _movers_refresh["running"] = False
        logger.info("movers refresh spawn failed (%s)", exc)


def get_movers_live() -> Dict[str, Any]:
    """Serve the precomputed Today's Movers cache (NSE discovery + existing
    OUR/VIVEK assessment). Triggers a background refresh when stale but always
    returns the last good cache instantly with an honest freshness flag. Raises
    when no usable cache exists yet so the caller falls back to the baked demo."""
    if not LIVE_ENABLED or not SS_DIR:
        raise RuntimeError("live disabled")
    data = None
    if os.path.exists(_MOVERS_CACHE_PATH):
        try:
            with open(_MOVERS_CACHE_PATH) as f:
                data = json.load(f)
        except Exception:
            data = None
    stale = True
    if data:
        age = time.time() - float(data.get("ts") or 0)
        stale = age > _MOVERS_TTL
    if stale:
        _spawn_movers_refresh()
    if not data or data.get("movers") is None:
        raise RuntimeError("movers cache not ready")
    # `stale` = our cache age; `freshness` = the NSE data's own timestamp age,
    # already set by todays_movers. Surface both so the UI can be honest.
    data["stale"] = stale
    data.setdefault("source", "live")
    return data


# ── IPO tracker (GMP + listings) ───────────────────────────────────
# ipo.get_ipo_data() scrapes GMP (IPO Watch) and prices (yfinance) — a slow,
# network-heavy call — so a background subprocess precomputes it into a disk
# cache, transformed into the exact shape the React IPO page expects.
_IPO_PRECOMPUTE = r"""
import json, sys, os, time, datetime, re

outpath = sys.argv[1]
import ipo as ipomod
raw = ipomod.get_ipo_data() or {}


def _est_num(v, pb):
    # "₹166 (20.28%)" -> 166.0 ; fall back to the (numeric) price band
    if isinstance(v, (int, float)):
        return float(v)
    m = re.search(r"([0-9][0-9,]*(?:\.[0-9]+)?)", str(v or ""))
    if m:
        try:
            return float(m.group(1).replace(",", ""))
        except Exception:
            pass
    return pb if isinstance(pb, (int, float)) else None


def _band_str(pb):
    if isinstance(pb, (int, float)):
        return "\u20b9%g" % pb
    return str(pb) if pb else "\u2014"


_MONTHS = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3,
    "apr": 4, "april": 4, "may": 5, "jun": 6, "june": 6, "jul": 7, "july": 7,
    "aug": 8, "august": 8, "sep": 9, "sept": 9, "september": 9, "oct": 10,
    "october": 10, "nov": 11, "november": 11, "dec": 12, "december": 12,
}


def _parse_ipo_window(s):
    # Parse a subscription-window string ('12-14 August', '28 August - 1
    # September', '14 August') into (open_date, close_date). Returns
    # (None, None) when it can't be parsed confidently.
    if not s:
        return None, None
    txt = str(s)
    months = []
    for m in re.finditer(r"[A-Za-z]+", txt):
        w = m.group(0).lower()
        if w in _MONTHS:
            months.append((m.start(), _MONTHS[w]))
    days = [(m.start(), int(m.group(0))) for m in re.finditer(r"\d{1,2}", txt)]
    if not months or not days:
        return None, None

    def _month_for(pos):
        after = [mn for (mp, mn) in months if mp >= pos]
        return after[0] if after else months[-1][1]

    o_day, o_mon = days[0][1], _month_for(days[0][0])
    c_day, c_mon = days[-1][1], _month_for(days[-1][0])
    yr = datetime.date.today().year
    try:
        od = datetime.date(yr, o_mon, o_day)
        cd = datetime.date(yr, c_mon, c_day)
    except ValueError:
        return None, None
    if cd < od:                                    # wraps a year boundary
        cd = datetime.date(yr + 1, c_mon, c_day)
    if (datetime.date.today() - cd).days > 180:    # data is next year's cycle
        od = od.replace(year=od.year + 1)
        cd = cd.replace(year=cd.year + 1)
    return od, cd


def _derive_status(dates_str, scraped):
    # Reconcile the scraped IPO status with its own subscription dates — the
    # IPO Watch 'status' column is often stale ('Open' days after the window
    # closed). Falls back to the scraped label when dates can't be parsed.
    od, cd = _parse_ipo_window(dates_str)
    if not cd:
        return scraped
    today = datetime.date.today()
    if today > cd:
        return "Closed"
    if od and today < od:
        return "Upcoming"
    return "Open"


def _open_only(items):
    # mirror the Streamlit IPO tab (hide closed), but derive the status from the
    # subscription dates so stale 'Open' rows past their window are dropped too.
    out = []
    for i in items or []:
        st = _derive_status(i.get("dates"), i.get("status"))
        if (st or "").strip().lower() == "closed":
            continue
        it = dict(i)
        it["status"] = st
        out.append(it)
    return out


def _conv(items):
    out = []
    for it in items or []:
        pb = it.get("price_band")
        out.append({
            "name": it.get("name"),
            "type": it.get("type"),
            "status": it.get("status"),
            "rec": it.get("rec"),
            "rec_reason": it.get("rec_reason"),
            "price_band": _band_str(pb),
            "dates": it.get("dates"),
            "gmp": it.get("gmp"),
            "gmp_pct": it.get("gmp_pct"),
            "est_listing": _est_num(it.get("est_listing"), pb),
            "trend": it.get("trend"),
        })
    return out


mainboard = _conv(_open_only(raw.get("mainboard")))
sme = _conv(_open_only(raw.get("sme")))
recent = []
for r in (raw.get("recent") or [])[:30]:
    recent.append({
        "name": r.get("name"),
        "ipo_price": r.get("ipo_price"),
        "listing_price": r.get("listing_price"),
        "live_price": r.get("live_price"),
        "listing_gain": r.get("listing_gain"),
        "verdict": r.get("verdict"),
        # Current (not listing-day) performance — already fetched upstream via
        # yfinance. live_gain_from_ipo = LTP vs IPO price; live_chg_today = today's
        # move; live_ticker = the resolved NSE symbol (None when unresolvable).
        "live_gain_from_ipo": r.get("live_gain_from_ipo"),
        "live_chg_today": r.get("live_chg_today"),
        "live_ticker": r.get("live_ticker"),
        "live_source": ("yfinance" if r.get("live_price") is not None else None),
    })


def _angel_backfill(rows):
    # yfinance can't resolve every freshly-listed ticker (new listings, InvIT/REIT
    # symbol suffixes). Angel One's NSE scrip master usually has them, so for rows
    # still missing a live price we resolve the symbol against the scrip master
    # (scored, high-confidence only) and fetch the LTP via Angel — then sanity-check
    # it against the listing price so a wrong match can never surface a wrong number.
    missing = [x for x in rows if x.get("live_price") is None]
    if not missing:
        return
    try:
        import angel_instruments as _ai
        import market_data as _md
        _ai._ensure_loaded()
        master = _ai._symbol_map
        if not master:
            return
    except Exception:
        return
    GENERIC = set("LTD LIMITED PVT PRIVATE INDIA INDIAN THE OF AND CO COMPANY ENTERPRISES "
                  "ENTERPRISE INDUSTRIES INDUSTRY CORP CORPORATION GROUP TRUST INVIT INVITS "
                  "REIT FUND FUNDS MANAGEMENT TECHNOLOGIES TECHNOLOGY SOLUTIONS SERVICES "
                  "LEISURE TOURISM PROJECTS GREEN ENERGY HEALTH HEALTHCARE".split())
    INVIT_HINT = ("INVIT", "INVT", "REIT")

    def _norm(s):
        return re.sub(r"[^A-Z0-9]", "", (s or "").upper())

    def _sig_words(name):
        ws = re.sub(r"[^A-Za-z0-9 ]", " ", (name or "").upper()).split()
        return [w for w in ws if w not in GENERIC and len(w) > 1]

    roots = [(k, _norm(k.split("-")[0])) for k in master.keys()]

    def _resolve(name):
        ipo_key = _norm(name)
        words = _sig_words(name)
        fw = words[0] if words else ""
        has_invit = bool(re.search(r"INVIT|REIT|TRUST", (name or "").upper()))
        scored = []
        for key, root in roots:
            s = 0
            if root and ipo_key.startswith(root) and len(root) >= 6:
                s = max(s, 85)
            if fw and root.startswith(fw) and len(fw) >= 6:
                s = max(s, 82)
            if fw and root.startswith(fw) and len(fw) >= 4:
                s = max(s, 62)
            if s > 0 and has_invit and any(h in root for h in INVIT_HINT):
                s += 20
            if s > 0:
                scored.append((s, key))
        if not scored:
            return None
        scored.sort(reverse=True)
        if scored[0][0] < 80:
            return None
        if len(scored) > 1 and scored[1][0] == scored[0][0] and scored[1][1] != scored[0][1]:
            return None  # ambiguous tie — do not guess
        return scored[0][1]

    want = {}
    for x in missing:
        k = _resolve(x.get("name"))
        if k:
            want[x["name"]] = k
    if not want:
        return
    try:
        prices = _md.get_ltp_bulk(list(set(want.values()))) or {}
    except Exception:
        prices = {}
    for x in missing:
        k = want.get(x["name"])
        if not k:
            continue
        ltp = prices.get(k)
        if ltp is None:
            continue
        ref = x.get("listing_price") or x.get("ipo_price")
        if ref and not (0.2 * ref <= ltp <= 5 * ref):
            continue  # gross mismatch — leave an honest "—"
        x["live_price"] = round(float(ltp), 2)
        x["live_ticker"] = k.split("-")[0]
        x["live_source"] = "angel"
        ipo_p = x.get("ipo_price")
        if ipo_p:
            x["live_gain_from_ipo"] = round((ltp - ipo_p) / ipo_p * 100, 1)


try:
    _angel_backfill(recent)
except Exception:
    pass

# Synthesize a watchlist the page can render: open/upcoming names worth applying.
watch = [m["name"] for m in mainboard if str(m.get("rec", "")).upper().startswith("APPLY")][:10]
if not watch:
    watch = [m["name"] for m in mainboard[:6]]

# Never overwrite a good cache with an empty one when the GMP source times out.
if not (mainboard or sme):
    print("EMPTY")
    sys.exit(0)

out = {
    "as_of": datetime.datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
    "ts": time.time(),
    "source": "live",
    "mainboard": mainboard,
    "sme": sme,
    "recent": recent,
    "watchlist": watch,
    "note": "Live IPO data \u00b7 GMP via IPO Watch, prices via yfinance. GMP is an unofficial grey-market indicator, not investment advice.",
    "error": raw.get("error"),
}
tmp = outpath + ".tmp"
with open(tmp, "w") as f:
    json.dump(out, f, default=str)
os.replace(tmp, outpath)
print("OK")
"""


def _spawn_ipo_refresh() -> None:
    """Non-blocking background refresh of the IPO cache; guarded/self-healing."""
    if not SS_DIR:
        return
    now = time.time()
    if _ipo_refresh["running"] and (now - _ipo_refresh["started"]) < _IPO_REFRESH_TIMEOUT:
        return
    try:
        py = _resolve_python(SS_DIR)
        _ipo_refresh["running"] = True
        _ipo_refresh["started"] = now
        proc = subprocess.Popen(
            [py, "-c", _IPO_PRECOMPUTE, _IPO_CACHE_PATH],
            cwd=str(SS_DIR),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )

        def _reap():
            try:
                proc.wait(timeout=_IPO_REFRESH_TIMEOUT)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
            finally:
                _ipo_refresh["running"] = False

        threading.Thread(target=_reap, daemon=True).start()
    except Exception as exc:  # noqa: BLE001
        _ipo_refresh["running"] = False
        logger.info("ipo refresh spawn failed (%s)", exc)


def get_ipo_live() -> Dict[str, Any]:
    """Serve the precomputed live IPO cache (mainboard/SME/recent/watchlist);
    refresh in the background when stale. Raises when no cache exists yet so the
    caller falls back to the baked demo IPO seed."""
    if not LIVE_ENABLED:
        raise RuntimeError("live disabled")
    data = None
    if os.path.exists(_IPO_CACHE_PATH):
        try:
            with open(_IPO_CACHE_PATH) as f:
                data = json.load(f)
        except Exception:
            data = None
    stale = True
    if data:
        age = time.time() - float(data.get("ts") or 0)
        stale = age > _IPO_TTL
    # An empty/errored cache (GMP source was down) must keep trying to refresh.
    if data and not (data.get("mainboard") or data.get("sme")):
        stale = True
    if stale:
        _spawn_ipo_refresh()
    if not data or not (data.get("mainboard") or data.get("sme")):
        raise RuntimeError("ipo cache not ready")
    data["stale"] = stale
    data.setdefault("source", "live")
    return data


# ── Strategy Decision (VIVEK primary + CONFLUENCE + OUR shadow + Kronos) ──
# Mirrors the swing_screener morning brief's "📋 Strategy Decision" panel:
#   • VIVEK PRIMARY / CONFLUENCE / OUR RESEARCH-SHADOW — phase9.db (cheap)
#   • 🤖 KRONOS DISCOVERIES — daily_engine.pipeline(run_kronos=True) over ~nifty100,
#     which forecasts in a SEPARATE torch venv (minutes-slow), so we precompute the
#     whole panel in a background subprocess and serve the atomic JSON cache fast.
# Kronos stays research/discovery only — it never creates a BUY and never affects
# any score, exactly like the source panel's footer states.
_STRATEGY_PRECOMPUTE = r"""
import json, sys, os, time, datetime

outpath = sys.argv[1]
out = {
    "as_of": datetime.datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
    "ts": time.time(),
    "source": "live",
    "errors": {},
}


def safe(name, fn, default):
    try:
        return fn()
    except Exception as e:
        out["errors"][name] = "%s: %s" % (type(e).__name__, e)
        return default


# 1) Phase 9 — VIVEK primary action + CONFLUENCE + OUR shadow (read-only sqlite).
def _load_phase9():
    from phase9_morning_section import (
        get_phase9_morning_data, get_vivek_primary_action, _format_time_ist,
    )
    p9 = get_phase9_morning_data() or {}
    va = get_vivek_primary_action(p9) or {}
    run_log = p9.get("run_log") or {}

    def _sig(row):
        pnl = row.get("unrealized_pnl")
        if pnl is None:
            pnl = row.get("net_pnl")
        return {
            "symbol": row.get("symbol"),
            "signal_time": _format_time_ist(row.get("signal_timestamp")),
            "pnl": pnl,
        }

    action = va.get("action", "WAIT")
    reason = va.get("reason", "no_confirmed_buy")
    if action == "TRADE":
        label, sub = "CONFIRMED_BUY", "Paper position created"
    elif reason == "stale_data":
        label, sub = "STALE DATA", "Cannot confirm entries"
    else:
        label, sub = "WAIT", "No CONFIRMED_BUY today"

    conf = sorted({str(s).upper() for s in (p9.get("confluence") or []) if s})
    conf_set = set(conf)
    our_rows = []
    for r in (p9.get("our_crossups") or []):
        if str(r.get("symbol", "")).upper() in conf_set:
            continue
        our_rows.append({
            "symbol": r.get("symbol"),
            "our_score": r.get("our_score"),
            "vivek_state": r.get("vivek_state") or "HOLD",
        })

    return {
        "run": {
            "run_timestamp": run_log.get("run_timestamp"),
            "data_source": run_log.get("data_source") or "—",
            "symbols_processed": run_log.get("symbols_processed") or 0,
            "data_fresh": bool(run_log.get("data_fresh")),
            "status": run_log.get("status"),
            "market_reason": run_log.get("market_reason"),
        },
        "stale_data": bool(va.get("stale")),
        "vivek_primary": {
            "action": action, "reason": reason, "label": label, "sub": sub,
            "signals": [_sig(r) for r in (va.get("signals") or [])],
            "open_positions": [_sig(r) for r in (va.get("open_positions") or [])],
        },
        "confluence": conf,
        "our_shadow": our_rows,
    }


p9payload = safe("phase9", _load_phase9, {
    "run": {}, "stale_data": False,
    "vivek_primary": {"action": "WAIT", "reason": "no_data", "label": "WAIT",
                      "sub": "No morning run yet", "signals": [], "open_positions": []},
    "confluence": [], "our_shadow": [],
})
out.update(p9payload)


# 2) Kronos short-horizon (5-20D) discoveries — heavy torch-venv subprocess.
def _load_kronos():
    from daily_engine import pipeline as _pipeline
    from daily_engine import settings as _settings
    idx = os.environ.get("MORNING_KRONOS_INDEX", _settings.KRONOS_DISCOVERY_INDEX)
    try:
        max_u = int(os.environ.get("MORNING_KRONOS_MAX_UNIVERSE", "250"))
    except ValueError:
        max_u = 250
    ctx = _pipeline.run(index=idx, run_kronos=True, run_pretrade=False,
                        persist=False, top_n=_settings.TOP_N_WATCHLIST, max_universe=max_u)
    ranked = ctx.get("ranked") or []
    krecs = [r for r in ranked if r.get("in_kronos")]
    krecs = sorted(krecs, key=lambda r: -(float((r.get("kronos") or {}).get("score") or 0)))

    def _disc(rec):
        k = rec.get("kronos") or {}
        by_h_in = k.get("by_h") or {}
        by_h = {}
        for h in (5, 10, 20):
            cell = by_h_in.get(h) or by_h_in.get(str(h))
            if cell:
                by_h[str(h)] = {
                    "prob_up": cell.get("prob_up"),
                    "exp_move_pct": cell.get("exp_move_pct"),
                }
        our = rec.get("our") or None
        if our:
            our = {"score": our.get("score"), "state": our.get("state")}
        return {
            "symbol": rec.get("symbol"),
            "category": rec.get("category") or "—",
            "state": k.get("state") or "—",
            "score": k.get("score"),
            "our": our,
            "vivek": rec.get("vivek") or "—",
            "by_h": by_h,
        }

    regime = ctx.get("regime") or {}
    return {
        "available": bool(ctx.get("kronos_available", True)),
        "count": len(krecs),
        "discoveries": [_disc(r) for r in krecs],
        "regime": {
            "label": regime.get("label"), "score": regime.get("score"),
            "description": regime.get("description"),
            "emoji": regime.get("emoji"), "color": regime.get("color"),
        },
        "universe_size": ctx.get("universe_size"),
    }


kpayload = safe("kronos", _load_kronos, {"available": False, "count": 0,
                                         "discoveries": [], "regime": {},
                                         "universe_size": None})
out["kronos"] = {
    "available": kpayload.get("available", False),
    "count": kpayload.get("count", 0),
    "discoveries": kpayload.get("discoveries") or [],
}
out["regime"] = kpayload.get("regime") or {}
out["universe_size"] = kpayload.get("universe_size")

tmp = outpath + ".tmp"
with open(tmp, "w") as f:
    json.dump(out, f, default=str)
os.replace(tmp, outpath)
print("OK")
"""


def _spawn_strategy_refresh() -> None:
    """Kick off a non-blocking background precompute of the strategy cache.
    Guards against stacking refreshes; self-heals if a prior spawn wedged."""
    if not SS_DIR:
        return
    now = time.time()
    if _strat_refresh["running"] and (now - _strat_refresh["started"]) < _STRAT_REFRESH_TIMEOUT:
        return
    try:
        py = _resolve_python(SS_DIR)
        _strat_refresh["running"] = True
        _strat_refresh["started"] = now
        proc = subprocess.Popen(
            [py, "-c", _STRATEGY_PRECOMPUTE, _STRAT_CACHE_PATH],
            cwd=str(SS_DIR),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )

        def _reap():
            try:
                proc.wait(timeout=_STRAT_REFRESH_TIMEOUT)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
            finally:
                _strat_refresh["running"] = False

        threading.Thread(target=_reap, daemon=True).start()
    except Exception as exc:  # noqa: BLE001
        _strat_refresh["running"] = False
        logger.info("strategy refresh spawn failed (%s)", exc)


def get_strategy_live() -> Dict[str, Any]:
    """Serve the precomputed "Strategy Decision" cache (VIVEK primary + CONFLUENCE
    + OUR shadow + Kronos discoveries). Triggers a background refresh when stale but
    always returns the last good cache instantly. Raises when no usable cache exists
    yet so the caller falls back to the baked demo strategy."""
    if not LIVE_ENABLED:
        raise RuntimeError("live disabled")
    data = None
    if os.path.exists(_STRAT_CACHE_PATH):
        try:
            with open(_STRAT_CACHE_PATH) as f:
                data = json.load(f)
        except Exception:
            data = None
    stale = True
    if data:
        age = time.time() - float(data.get("ts") or 0)
        stale = age > _STRAT_TTL
    if stale:
        _spawn_strategy_refresh()
    # The phase9 half (vivek_primary) is the cheap, always-present backbone; serve
    # the cache even if Kronos came back empty (shown honestly as "unavailable").
    if not data or "vivek_primary" not in data:
        raise RuntimeError("strategy cache not ready")
    data["stale"] = stale
    data.setdefault("source", "live")
    return data


def status() -> Dict[str, Any]:
    return {
        "live_enabled": LIVE_ENABLED,
        "swing_screener_dir": str(SS_DIR) if SS_DIR else None,
        "ttl_seconds": _TTL_SECONDS,
    }


# ── P5 portfolio (2026-11-05): monthly momentum book + BANKNIFTY VRP condor ─────────────
# Read-only mirror of momentum_lab/momentum_paper.py and vrp_lab/vrp_paper.py ledgers.
# ai_assisted: true
P5_RETIRED = [
    {"name": "Vivek swing", "since": "2026-10-28", "why": "paper PF 0.69, -Rs16k / 25 trades"},
    {"name": "Swing screener entries", "since": "2026-10-28", "why": "losing in paper; exits still managed"},
    {"name": "Intraday (v2 / v3 / ICS)", "since": "2026-11-04", "why": "failed the 4-year 5-min test"},
    {"name": "Phase-9 shadow + volume alerts", "since": "2026-11-05", "why": "owner: remove old strategies"},
]


def _ro(path: str):
    import sqlite3
    if not os.path.exists(path):
        return None
    c = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5)
    c.row_factory = sqlite3.Row
    return c


def _source_constant(rel_path: str, name: str) -> Optional[float]:
    """Read a numeric module constant (e.g. CONDOR_CAPITAL = 200_000.0) from a paper engine's source, so the
    terminal never carries its own stale copy (review fix #7). The backend does not import the engines."""
    try:
        txt = (Path(str(SS_DIR)) / rel_path).read_text()
    except OSError:
        return None
    m = re.search(rf"^{name}\s*=\s*([0-9_]+(?:\.[0-9]*)?)", txt, re.M)
    return float(m.group(1).replace("_", "")) if m else None


_CLOSES_SCRIPT = r"""
import json, pickle, sys
f, syms = sys.argv[1], sys.argv[2:]
with open(f, "rb") as fh:
    data = pickle.load(fh)
out = {}
for s in syms:
    df = data.get(s)
    try:
        c = df["Close"].dropna()
        if len(c):
            out[s] = float(c.iloc[-1])
    except Exception:
        pass
print("@@CLOSES@@" + json.dumps(out))
"""


def _last_closes(symbols: List[str]) -> Dict[str, float]:
    """Last cached daily close per symbol from the newest ohlcv_90d cache file, read through the swing
    venv (the backend venv has no pandas) -- marks momentum holdings to market (review fix #5).
    Cached per (file, symbols); {} if unavailable."""
    import glob
    if not symbols or not SS_DIR:
        return {}
    files = sorted(glob.glob(str(Path(str(SS_DIR)) / "ohlcv_cache" / "ohlcv_90d_1d_*.pkl")))
    if not files:
        return {}
    key = "closes::" + files[-1] + "::" + ",".join(sorted(symbols))

    def _run():
        proc = subprocess.run([_resolve_python(SS_DIR), "-c", _CLOSES_SCRIPT, files[-1], *sorted(symbols)],
                              cwd=str(SS_DIR), capture_output=True, text=True, timeout=_SUBPROCESS_TIMEOUT)
        o = proc.stdout or ""
        i = o.find("@@CLOSES@@")
        if i == -1:
            raise RuntimeError((proc.stderr or o)[-200:])
        return json.loads(o[i + len("@@CLOSES@@"):])

    try:
        return _cached(key, _run, ttl=6 * 3600)
    except Exception as exc:  # noqa: BLE001
        logger.info("last-close lookup failed (%s)", exc)
        return {}


def _collect_p5() -> Dict[str, Any]:
    home = os.path.expanduser("~")
    mom: Dict[str, Any] = {"capital": 200000.0, "cash": None, "holdings": [], "fills": [], "rebalances": []}
    c = _ro(os.path.join(home, "momentum_paper_trading.db"))
    if c is not None:
        try:
            st = {r["key"]: r["value"] for r in c.execute("SELECT key, value FROM mom_settings")}
            mom["cash"] = float(st.get("cash") or 0)
            mom["capital"] = float(st.get("capital") or mom["capital"])
            mom["rebased"] = st.get("rebased")
            mom["holdings"] = [dict(r) for r in c.execute(
                "SELECT symbol, shares, entry_price, entry_date, frozen FROM mom_holdings WHERE shares > 0 ORDER BY symbol")]
            mom["fills"] = [dict(r) for r in c.execute(
                "SELECT fill_date, symbol, side, shares, price, pnl, note FROM mom_fills ORDER BY id DESC LIMIT 40")]
            mom["rebalances"] = [dict(r) for r in c.execute(
                "SELECT month, run_at, regime, nifty, nifty_ma, equity FROM mom_rebalances ORDER BY month DESC LIMIT 24")]
        finally:
            c.close()
    at_cost = sum((h["shares"] or 0) * (h["entry_price"] or 0) for h in mom["holdings"])
    mom["equity_at_cost"] = (mom["cash"] or 0) + at_cost
    syms = [h["symbol"] for h in mom["holdings"]]
    closes = _last_closes(syms)
    # live LTP (20s price cache, Angel One -> yfinance) first, last cached close as fallback. ai_assisted: true
    try:
        lp = get_live_prices() or {}
    except Exception:
        lp = {}
    live = {k: float(v) for k, v in (lp.get("prices") or {}).items() if k in syms and v}
    marks = {s: live.get(s) or closes.get(s) for s in syms if live.get(s) or closes.get(s)}
    for h in mom["holdings"]:
        h["last_close"] = closes.get(h["symbol"])
        h["ltp"] = marks.get(h["symbol"])
        h["live"] = h["symbol"] in live
        h["pnl"] = round(((h["ltp"] or 0) - (h["entry_price"] or 0)) * (h["shares"] or 0), 2) if h["ltp"] else None
    mom["prices_as_of"] = lp.get("as_of") if live else None
    mom["prices_live"] = bool(live)
    marked = sum((h["shares"] or 0) * (marks.get(h["symbol"]) or h["entry_price"] or 0) for h in mom["holdings"])
    mom["unmarked"] = [h["symbol"] for h in mom["holdings"] if h["symbol"] not in marks]
    mom["equity"] = (mom["cash"] or 0) + marked
    mom["regime"] = mom["rebalances"][0]["regime"] if mom["rebalances"] else "not run yet"

    con: Dict[str, Any] = {"capital": _source_constant("vrp_lab/vrp_paper.py", "CONDOR_CAPITAL") or 200000.0, "open": [], "closed": [], "signals": []}
    c = _ro(os.path.join(home, "vrp_paper_trading.db"))
    if c is not None:
        try:
            cols = "id, underlying, expiry, status, lots, units, net_credit, max_loss, vrp, spot_entry, entry_time, exit_time, exit_reason, net"
            con["open"] = [dict(r) for r in c.execute(f"SELECT {cols} FROM vrp_positions WHERE status='OPEN' ORDER BY id DESC")]
            con["closed"] = [dict(r) for r in c.execute(f"SELECT {cols} FROM vrp_positions WHERE status='CLOSED' ORDER BY id DESC LIMIT 40")]
            con["signals"] = [dict(r) for r in c.execute(
                "SELECT ts, phase, underlying, expiry, dte, spot, iv, rv, vrp, decision FROM vrp_signals ORDER BY id DESC LIMIT 15")]
            tot = c.execute("SELECT COUNT(*), COALESCE(SUM(net),0), COALESCE(SUM(net>0),0) FROM vrp_positions WHERE status='CLOSED'").fetchone()
            con["trades"], con["net"], con["wins"] = int(tot[0]), float(tot[1]), int(tot[2])
        finally:
            c.close()
    con.setdefault("trades", 0); con.setdefault("net", 0.0); con.setdefault("wins", 0)
    con["sleeve"] = con["capital"] + con["net"]

    dip: Dict[str, Any] = {"capital": _source_constant("index_dip/index_dip_paper.py", "CAPITAL") or 200000.0, "open": [], "closed": [], "signals": [], "net": 0.0}
    c = _ro(os.path.join(home, "index_dip_paper.db"))
    if c is not None:
        try:
            dip["open"] = [dict(r) for r in c.execute("SELECT * FROM dip_positions WHERE status='OPEN'")]
            dip["closed"] = [dict(r) for r in c.execute("SELECT * FROM dip_positions WHERE status='CLOSED' ORDER BY id DESC LIMIT 20")]
            dip["signals"] = [dict(r) for r in c.execute("SELECT * FROM dip_signals ORDER BY day DESC LIMIT 10")]
            dip["net"] = float(c.execute("SELECT COALESCE(SUM(net),0) FROM dip_positions WHERE status='CLOSED'").fetchone()[0])
        finally:
            c.close()
    dip["value"] = dip["capital"] + dip["net"]

    next_steps = _p5_next_steps(home, mom, con, dip)

    total_cap = mom["capital"] + con["capital"]
    total_val = mom["equity"] + con["sleeve"]          # momentum at last close; open condor not marked
    con["open_unmarked"] = bool(con["open"])
    return {
        "name": "P5 - monthly momentum + BANKNIFTY condor",
        "capital": total_cap, "value": total_val, "pnl": total_val - total_cap,
        "valuation": (("momentum holdings at live LTP" if mom.get("prices_live") else "momentum holdings at last cached close") + (f" (no price: {', '.join(mom['unmarked'])} -> at cost)" if mom["unmarked"] else "")) + ("; open condor shown at 0 until it closes (not marked to market)" if con["open"] else ""),
        "momentum": mom, "condor": con, "index_dip": dip, "next_steps": next_steps, "retired": P5_RETIRED,
        "backtest": {"window": "Nov-2023 to Sep-2026", "start": 400000, "end": 701558, "cagr_pct": 21.2,
                     "win_pct": 64, "losing_months": "6 of 35", "max_dd_pct": -9.4,
                     "expected_forward": "about 10-13%/yr (backtest window is partly in-sample)"},
        "source": "live",
    }


def _p5_next_steps(home: str, mom: Dict[str, Any], con: Dict[str, Any], dip: Dict[str, Any]) -> List[Dict[str, str]]:
    """Plain-language 'what happens next' for each P5 sleeve (read-only). ai_assisted: true"""
    from datetime import date, timedelta
    today = date.today()
    nxt_month = (today.replace(day=1) + timedelta(days=32)).replace(day=1)
    sig = (dip.get("signals") or [{}])[0]
    close, ma200 = sig.get("close"), sig.get("ma200")
    steps: List[Dict[str, str]] = []

    # momentum
    if mom.get("holdings"):
        m_now = f"Invested in {len(mom['holdings'])} stocks."
    else:
        m_now = "In cash (earning ~6%/yr) — NIFTY was below its 200-day average at the last monthly check."
    if close and ma200:
        side = "above" if close > ma200 else "below"
        likely = "likely to BUY 10 stocks" if close > ma200 else "likely to stay in cash"
        m_next = (f"Next check {nxt_month:%d %b}. NIFTY {close:,.0f} is {side} its 200-day average {ma200:,.0f} "
                  f"right now, so {likely} (decided on that day's price).")
    else:
        m_next = f"Next check {nxt_month:%d %b}."
    steps.append({"book": "Momentum", "now": m_now, "next": m_next})

    # condor: next BANKNIFTY expiry from the options runner's own snapshots
    exp = None
    c = _ro(os.path.join(home, "options_oi_history.db"))
    if c is not None:
        try:
            row = c.execute("SELECT MIN(expiry) FROM oi_snapshots WHERE underlying='BANKNIFTY' AND expiry >= ?",
                            (today.isoformat(),)).fetchone()
            exp = row[0] if row else None
        finally:
            c.close()
    if con.get("open"):
        p = con["open"][0]
        c_now, c_next = f"Condor OPEN on {p.get('underlying')} {p.get('expiry')}.", "Managed every 15 min until expiry."
    else:
        c_now = "No condor open."
        if exp:
            e = date.fromisoformat(exp)
            w0, w1 = e - timedelta(days=8), e - timedelta(days=2)
            if today < w0:
                c_next = (f"Next BANKNIFTY expiry {e:%d %b}. Entry window {w0:%d %b}–{w1:%d %b} (checked 2:45 pm daily); "
                          "trades only if options are expensive (IV − realised vol ≥ 5 pts).")
            elif today <= w1:
                c_next = f"In the entry window now (expiry {e:%d %b}) — checked 2:45 pm daily, trades only if IV − realised vol ≥ 5 pts."
            else:
                c_next = f"Too close to the {e:%d %b} expiry; next window opens before the following monthly expiry."
        else:
            c_next = "Waits for the next monthly BANKNIFTY expiry (2–8 days out)."
    steps.append({"book": "BANKNIFTY condor", "now": c_now, "next": c_next})

    # dip
    if dip.get("open"):
        d_now, d_next = "Holding NIFTY.", "Sells on a close above the 5-day average or after 10 days (checked 9:40 am)."
    else:
        r = sig.get("rsi2")
        d_now = "Waiting for a dip." + (f" RSI(2) is {r:.0f}; needs < 5." if r is not None else "")
        d_next = ("Buys when NIFTY drops sharply 2–3 days while staying above its 200-day average (checked 9:40 am)."
                  if not (close and ma200 and close <= ma200) else "NIFTY is below its 200-day average — no dip buys until it recovers.")
    steps.append({"book": "NIFTY dip-buying", "now": d_now, "next": d_next})
    return steps


def get_p5() -> Dict[str, Any]:
    return _cached("_p5", _collect_p5, ttl=30)
