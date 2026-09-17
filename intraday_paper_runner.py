"""
intraday_paper_runner.py — INTRADAY paper-trading runner (separate ₹2L pool).

A standalone intraday sibling of vivek_paper_runner.py. It drives the *existing*
intraday signal engine (intraday_entry.get_intraday_signals) — it does NOT invent
any new trading logic. Entries fire only when a candidate clears the engine's
own "BUY NOW" decision AND the runner's ICS_ENTRY gate (ICS ≥ 70), whether the
candidate comes from today's top-N swing
snapshot OR from the intraday volume-spike alert scanner (intraday_alert.py):
alert symbols are re-analysed through the SAME ICS engine and are bought only if
they independently clear BUY NOW. All book-keeping lives in the isolated
intraday_paper_engine (~/intraday_paper_trading.db), so the swing paper
portfolio is never touched.

Intraday mandate: positions never carry overnight. Every open position is
squared off at / after SQUAREOFF_TIME (15:15 IST). Any stale position left from
a previous day is force-closed at the next run.

CLI
    python3 intraday_paper_runner.py scan       # manage + look for BUY NOW entries
    python3 intraday_paper_runner.py monitor    # manage stops/targets only
    python3 intraday_paper_runner.py squareoff  # close everything (EOD)
    python3 intraday_paper_runner.py status     # print portfolio + open positions
    python3 intraday_paper_runner.py reset       # wipe + restore ₹2L pool
    (append --dry to scan/monitor/squareoff for a no-write dry run)
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from datetime import date, datetime, time
from typing import Any, Dict, List, Optional

# Force UTF-8 stdout/stderr on Windows so the ₹/arrow characters this runner
# prints never crash under a cp1252 console or redirected/scheduled-task log.
if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

import intraday_paper_engine as engine
from market_data import get_ltp

_DIR = os.path.dirname(os.path.abspath(__file__))

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [INTRADAY_PAPER] %(levelname)s %(message)s",
)
logger = logging.getLogger("intraday_paper_runner")

# ── Tunables ────────────────────────────────────────────────────────────────
TOP_N            = 20          # how many top candidates to score for intraday
ICS_ENTRY        = 70          # "BUY NOW" gate. Evidence-based: ICS is quantized
                               # to multiples of 5, and ICS=70 was the ONLY
                               # net-profitable bucket in the trade history
                               # (ICS=75 actually lost money). A gate of 70
                               # captures it; a 72-75 gate would exclude it.
                               # Frequency/charge drag is controlled by
                               # MAX_TRADES_PER_DAY, not by a high ICS bar.
                              # entries (gross edge was only +₹6/trade vs ₹27 charges)
MAX_CONCURRENT   = 3           # max simultaneous intraday positions
MAX_TRADES_PER_DAY = 4         # hard cap on NEW entries per day — kills the overtrading
                              # that turned +₹405 gross into −₹1,360 net via charges
RISK_PCT         = 0.01        # 1% of the intraday pool risked per trade
MAX_POSITION_PCT = 0.33        # max fraction of the pool in a single position
STOP_PCT         = 0.013       # base intraday hard-stop distance 1.3% (was 1.0% →
                              # whipsawed: 42% of trades hit stop for −₹10,290)
MIN_STOP_PCT     = 0.006       # never place the stop tighter than 0.6% (avoid noise)
MAX_STOP_PCT     = 0.018       # never risk more than 1.8% on a structure stop
TARGET_RR        = 2.2         # 1.5→2.2: a 32% win rate needs ≥2.1 RR to break even gross
DAILY_LOSS_LIMIT_PCT = 0.02   # halt new entries if TODAY's realized P&L < -2% of capital

# ── Volume-alert entry path (secondary candidate source) ────────────────────
# intraday_alert.py scans ~3-5K NSE+BSE stocks for volume-spike/price-surge and
# writes today's hits to intraday_log_<date>.json. We treat those alerts ONLY as
# extra candidates: each is re-analysed through the EXISTING intraday ICS engine
# and is bought only if it independently clears the SAME "BUY NOW"
# (ICS >= ICS_ENTRY) gate. No new scoring is invented — alerts merely widen the
# hunting ground beyond the top-N swing snapshot.
USE_VOLUME_ALERTS = True
ALERT_TIERS       = ("CRITICAL", "HIGH", "MEDIUM")  # alert severities to analyse
ALERT_MAX_AGE_MIN = 40         # ignore alerts older than this (stale for intraday)
MAX_ALERT_SCAN    = 30         # cap alert symbols ICS-scored per run (API budget)
ALERT_ICS_ENTRY   = ICS_ENTRY  # alerts must clear the identical BUY NOW threshold

# ── Session windows (IST) ───────────────────────────────────────────────────
MARKET_OPEN   = time(9, 15)
ENTRY_CUTOFF  = time(15, 15)   # entries allowed right up to square-off (user pref)
SQUAREOFF_TIME = time(15, 15)  # force-close all open positions at/after this
MARKET_CLOSE  = time(15, 30)

# Continuous entry window (user preference): NEW entries may fire ANY time from
# the open to square-off. Charge drag is now controlled by the daily trade cap
# (MAX_TRADES_PER_DAY), not by time-of-day gating. NOTE: a trade opened moments
# before 15:15 gets squared off almost immediately — tighten ENTRY_CUTOFF if that
# late-session churn is unwanted.
ENTRY_WINDOWS = ((MARKET_OPEN, SQUAREOFF_TIME),)

CRONTAB_BLOCK = (
    "# Intraday paper trading — scan+manage every 5 min, square off at 15:15\n"
    "*/5 9-14 * * 1-5 {py} {script} scan >> {log} 2>&1  # swing-screener-intraday-paper\n"
    "0,5,10 15 * * 1-5 {py} {script} scan >> {log} 2>&1  # swing-screener-intraday-paper\n"
    "15 15 * * 1-5 {py} {script} squareoff >> {log} 2>&1  # swing-screener-intraday-paper\n"
)


def _now() -> datetime:
    return datetime.now()


def _is_market_open(now: Optional[datetime] = None) -> bool:
    now = now or _now()
    if now.weekday() >= 5:
        return False
    return MARKET_OPEN <= now.time() <= MARKET_CLOSE


def _entries_allowed(now: Optional[datetime] = None) -> bool:
    now = now or _now()
    if not _is_market_open(now) or now.time() >= ENTRY_CUTOFF:
        return False
    t = now.time()
    return any(lo <= t <= hi for lo, hi in ENTRY_WINDOWS)


def _is_squareoff_time(now: Optional[datetime] = None) -> bool:
    now = now or _now()
    return now.weekday() < 5 and now.time() >= SQUAREOFF_TIME


def _ltp(symbol: str, fallback: Optional[float] = None) -> Optional[float]:
    try:
        px = get_ltp(symbol)
        if px is not None:
            return float(px)
    except Exception as exc:
        logger.debug("LTP fetch failed for %s: %s", symbol, exc)
    return fallback


def _build_plan(entry_price: float, signal_stop: Optional[float],
                vwap_level: Optional[float] = None) -> Optional[Dict[str, float]]:
    """
    Intraday position plan. Prefers a *structure* stop just under VWAP (a valid
    breakout holds above VWAP) over a blind fixed %, clamped to
    [MIN_STOP_PCT, MAX_STOP_PCT] so risk stays bounded. Sizing = 1% risk, capped
    by the per-position value ceiling and available cash.
    """
    if entry_price <= 0:
        return None

    stop_loss = round(entry_price * (1 - STOP_PCT), 2)

    # Structure stop: sit just below VWAP when VWAP is under price, clamped so the
    # risk never tightens past MIN_STOP_PCT nor widens past MAX_STOP_PCT. This cuts
    # the noise stop-outs a fixed 1% suffered (42% of trades were stopped).
    if vwap_level:
        try:
            v = float(vwap_level)
            if 0 < v < entry_price:
                struct   = round(v * 0.999, 2)
                tightest = round(entry_price * (1 - MIN_STOP_PCT), 2)
                widest   = round(entry_price * (1 - MAX_STOP_PCT), 2)
                stop_loss = min(tightest, max(widest, struct))
        except (TypeError, ValueError):
            pass

    # If the signal carries a *tighter* stop that is still within the risk cap, respect it.
    if signal_stop is not None:
        try:
            s = float(signal_stop)
            if entry_price * (1 - MAX_STOP_PCT) <= s < entry_price:
                stop_loss = round(max(stop_loss, s), 2)
        except (TypeError, ValueError):
            pass

    risk_per_share = round(entry_price - stop_loss, 2)
    if risk_per_share <= 0:
        return None

    state = engine.get_portfolio_state()
    cash = state["cash"]
    initial_capital = state["initial_capital"]

    risk_shares  = int((initial_capital * RISK_PCT) / risk_per_share)
    value_shares = int((initial_capital * MAX_POSITION_PCT) / entry_price)
    cash_shares  = int(cash / entry_price)
    shares = max(0, min(risk_shares, value_shares, cash_shares))
    if shares < 1:
        return None

    target = round(entry_price + TARGET_RR * risk_per_share, 2)
    return {
        "stop_loss": stop_loss,
        "risk_per_share": risk_per_share,
        "shares": shares,
        "target": target,
    }


def _force_close_stale(dry_run: bool, summary: Dict[str, Any]) -> None:
    """Close any position accidentally carried over from a previous day."""
    today = date.today().isoformat()
    for pos in engine.get_open_positions():
        if str(pos.get("entry_date") or "") >= today:
            continue
        symbol = pos["symbol"]
        px = _ltp(symbol, fallback=pos.get("entry_price"))
        if not dry_run:
            engine.close_position(pos["id"], float(px), "stale_prev_day_squareoff")
        summary["squared_off"].append({"symbol": symbol, "reason": "stale_prev_day",
                                       "exit_price": round(float(px), 2)})
        logger.info("STALE SQUAREOFF %s @ %.2f (entry_date %s)", symbol, float(px), pos.get("entry_date"))


def _apply_trailing_stop(pos: Dict[str, Any], px: float, dry_run: bool,
                         summary: Dict[str, Any]) -> Optional[float]:
    """
    Two-step profit ratchet (previously the stop was static until target/square-off,
    so winners round-tripped: 22 trades expired flat and 27 gave back a full stop):
      • at +1.0R → move stop to breakeven (trade becomes risk-free)
      • at +1.6R → lock in +0.8R
    R is derived from the target (R = (target-entry)/TARGET_RR) so it survives a
    stop that has already been moved. Returns the effective stop for this tick.
    """
    entry  = float(pos.get("entry_price") or 0)
    target = pos.get("target")
    stop   = pos.get("stop_loss")
    stop_f = float(stop) if stop is not None else None
    if entry <= 0 or target is None:
        return stop_f
    try:
        R = (float(target) - entry) / TARGET_RR
    except (TypeError, ValueError, ZeroDivisionError):
        return stop_f
    if R <= 0:
        return stop_f

    desired = stop_f
    if px >= entry + 1.6 * R:
        cand = round(entry + 0.8 * R, 2)
        desired = cand if desired is None else max(desired, cand)
    elif px >= entry + 1.0 * R:
        desired = round(entry, 2) if desired is None else max(desired, round(entry, 2))

    if desired is not None and (stop_f is None or desired > stop_f + 0.001):
        if not dry_run:
            engine.update_stop(pos["id"], desired)
        summary.setdefault("trailed", []).append(
            {"symbol": pos["symbol"], "new_stop": desired, "px": round(px, 2)})
        logger.info("TRAIL %s stop → %.2f (px %.2f, entry %.2f)",
                    pos["symbol"], desired, px, entry)
        return desired
    return stop_f


def _todays_entry_count() -> int:
    """Count NEW positions opened today (open + already-closed) for the daily cap."""
    today = date.today().isoformat()
    n = 0
    for p in engine.get_open_positions():
        if str(p.get("entry_date") or "") == today:
            n += 1
    for t in engine.get_closed_trades(limit=200):
        if str(t.get("entry_date") or "") == today:
            n += 1
    return n


def _manage_open_positions(dry_run: bool, summary: Dict[str, Any]) -> None:
    """Trailing ratchet + hard-stop / target check on every open intraday position."""
    for pos in engine.get_open_positions():
        symbol = pos["symbol"]
        px = _ltp(symbol)
        if px is None:
            summary["skipped"].append({"symbol": symbol, "reason": "manage_ltp_unavailable"})
            logger.info("MANAGE %s: LTP unavailable", symbol)
            continue
        # Ratchet the stop up first, then use the (possibly raised) stop for the check.
        stop_loss = _apply_trailing_stop(pos, px, dry_run, summary)
        target = pos.get("target")

        if stop_loss is not None and px <= float(stop_loss):
            if not dry_run:
                engine.close_position(pos["id"], px, "stop_hit")
            summary["exited"].append({"symbol": symbol, "reason": "stop_hit",
                                      "exit_price": round(px, 2), "stop": round(float(stop_loss), 2)})
            logger.info("STOP %s @ %.2f (stop %.2f)", symbol, px, float(stop_loss))
            continue

        if target is not None and px >= float(target):
            if not dry_run:
                engine.close_position(pos["id"], px, "target_hit")
            summary["exited"].append({"symbol": symbol, "reason": "target_hit",
                                      "exit_price": round(px, 2), "target": round(float(target), 2)})
            logger.info("TARGET %s @ %.2f (target %.2f)", symbol, px, float(target))
            continue


def _load_todays_alerts() -> List[Dict[str, Any]]:
    """
    Read today's persisted volume-spike alerts (written by intraday_alert.py to
    intraday_log_<date>.json). Returns fresh NSE alerts of the configured tiers,
    de-staled to ALERT_MAX_AGE_MIN. Never raises — a missing/broken file yields [].
    """
    path = os.path.join(_DIR, "intraday_log_%s.json" % date.today().isoformat())
    if not os.path.exists(path):
        return []
    try:
        with open(path) as f:
            data = json.load(f)
    except Exception as exc:
        logger.debug("Could not read alert log %s: %s", path, exc)
        return []
    if not isinstance(data, list):
        return []

    now = _now()
    fresh: List[Dict[str, Any]] = []
    for a in data:
        try:
            if str(a.get("exchange")) != "NSE":       # _fetch_5m only handles .NS
                continue
            if a.get("tier") not in ALERT_TIERS:
                continue
            logged = a.get("logged_at")
            if logged:
                age_min = (now - datetime.fromisoformat(logged)).total_seconds() / 60.0
                if age_min > ALERT_MAX_AGE_MIN:
                    continue
            fresh.append(a)
        except Exception:
            continue
    return fresh


def _alert_candidates(exclude_symbols: set) -> List[Dict[str, Any]]:
    """
    Analyse today's volume-spike alerts through the EXISTING intraday ICS engine
    and return signal-like dicts for those that independently qualify as BUY NOW.

    This does NOT invent scoring: it reuses intraday_entry._fetch_5m /
    _compute_signals / _ics / _decision — the very same functions the top-N path
    uses — so an alert is bought only if it clears the identical ICS gate.
    """
    if not USE_VOLUME_ALERTS:
        return []
    alerts = _load_todays_alerts()
    if not alerts:
        return []

    # Strongest tier first, then biggest move; de-dup symbols; drop excluded/open.
    tier_rank = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2}
    alerts.sort(key=lambda a: (tier_rank.get(a.get("tier"), 9),
                               -abs(a.get("price_chg", 0) or 0)))
    seen: set = set()
    picked: List[Dict[str, Any]] = []
    for a in alerts:
        sym = str(a.get("symbol") or "").upper()
        if not sym or sym in seen or sym in exclude_symbols:
            continue
        if engine.get_position_by_symbol(sym):
            continue
        seen.add(sym)
        picked.append(a)
        if len(picked) >= MAX_ALERT_SCAN:
            break
    if not picked:
        return []

    try:
        from intraday_entry import (_fetch_5m, _compute_signals, _ics,
                                     _decision, SIGNAL_POINTS)
    except Exception as exc:
        logger.warning("Cannot import intraday_entry internals for alert scoring: %s", exc)
        return []

    symbols = [str(a["symbol"]).upper() for a in picked]
    try:
        bars = _fetch_5m(symbols)
    except Exception as exc:
        logger.warning("Alert 5m fetch failed: %s", exc)
        return []

    out: List[Dict[str, Any]] = []
    for a in picked:
        sym = str(a["symbol"]).upper()
        signals = _compute_signals(bars.get(sym))
        ics = _ics(signals)
        if _decision(ics) != "BUY NOW" or ics < ALERT_ICS_ENTRY:
            continue
        out.append({
            "symbol":     sym,
            "ics":        ics,
            "decision":   "BUY NOW",
            "signals":    {k: signals.get(k) for k in SIGNAL_POINTS},
            "price":      signals.get("_price") or a.get("price"),
            "stop":       None,   # alerts carry no swing stop → use intraday % stop
            "target_1":   None,
            "setup_type": "INTRADAY_ALERT",
            "sector":     None,
            "source":     "alert",
            "alert_tier": a.get("tier"),
            "vol_ratio":  a.get("vol_ratio"),
            "price_chg":  a.get("price_chg"),
        })
    if out:
        logger.info("Volume-alert candidates confirmed BUY NOW: %s",
                    ", ".join("%s(ICS%s,%s)" % (o["symbol"], o["ics"], o["alert_tier"])
                              for o in out))
    return out


def run_scan(dry_run: bool = False) -> Dict[str, Any]:
    engine.ensure_db()
    summary: Dict[str, Any] = {"entered": [], "exited": [], "squared_off": [],
                               "skipped": [], "errors": [], "signals_seen": 0}

    # 0) Housekeeping: force-close anything left overnight, then protect open positions.
    _force_close_stale(dry_run, summary)
    _manage_open_positions(dry_run, summary)

    # If it's square-off time, close everything and don't open anything new.
    if _is_squareoff_time():
        run_squareoff(dry_run=dry_run, summary=summary)
        _log_summary("scan(squareoff)", summary)
        return summary

    if not _entries_allowed():
        logger.info("Entries not allowed now (market closed or past entry cutoff %s)", ENTRY_CUTOFF)
        _log_summary("scan(no-entry-window)", summary)
        return summary

    # Daily loss-limit guard — halt new entries if TODAY's realized P&L hits the floor.
    _state = engine.get_portfolio_state()
    _loss_limit = _state["initial_capital"] * DAILY_LOSS_LIMIT_PCT
    _today_realized = float(_state.get("today_pnl", 0.0) or 0.0)
    if _today_realized < -_loss_limit:
        logger.warning(
            "Daily loss limit hit: today's realized P&L %.2f < -%.2f (%.1f%% of capital). "
            "No new entries today.",
            _today_realized, _loss_limit, DAILY_LOSS_LIMIT_PCT * 100,
        )
        summary["skipped"].append({"symbol": "*", "reason": "daily_loss_limit"})
        _log_summary("scan(loss-limit)", summary)
        return summary

    # Daily trade cap — the single biggest fix for the charge drag (was 13-15/day).
    _slots = MAX_TRADES_PER_DAY - _todays_entry_count()
    if _slots <= 0:
        logger.info("Daily trade cap reached (%d) — no new entries.", MAX_TRADES_PER_DAY)
        summary["skipped"].append({"symbol": "*", "reason": "daily_trade_cap"})
        _log_summary("scan(trade-cap)", summary)
        return summary

    try:
        from intraday_entry import get_intraday_signals
        signals = get_intraday_signals(top_n=TOP_N) or []
    except Exception as exc:
        summary["errors"].append({"symbol": "*", "error": "get_intraday_signals: %s" % exc})
        logger.exception("Could not fetch intraday signals")
        _log_summary("scan", summary)
        return summary

    summary["signals_seen"] = len(signals)
    buy_now = [s for s in signals
               if str(s.get("decision")).upper() == "BUY NOW"
               and (s.get("ics") or 0) >= ICS_ENTRY]
    for s in buy_now:
        s.setdefault("source", "ics_top")
    logger.info("Intraday signals: %d scored, %d BUY NOW", len(signals), len(buy_now))

    # Secondary path: re-analyse today's volume-spike alerts through the SAME ICS
    # engine and add any that independently clear BUY NOW. Alerts only widen the
    # candidate universe — the identical quality gate still decides.
    considered = {str(s.get("symbol") or "").upper() for s in signals}
    try:
        alert_buys = _alert_candidates(exclude_symbols=considered)
    except Exception as exc:
        alert_buys = []
        summary["errors"].append({"symbol": "*", "error": "alert_candidates: %s" % exc})
        logger.exception("Alert candidate scoring failed")
    summary["alert_buy_now"] = len(alert_buys)
    if alert_buys:
        buy_now.extend(alert_buys)
        logger.info("Added %d volume-alert BUY NOW candidate(s)", len(alert_buys))

    # Prioritise by ICS (desc); on ties prefer curated top-N over alert-sourced.
    buy_now.sort(key=lambda s: (-(s.get("ics") or 0), 1 if s.get("source") == "alert" else 0))

    _entered_this_run = 0
    for sig in buy_now:
        symbol = sig.get("symbol")
        try:
            open_now = engine.get_open_positions()
            if len(open_now) >= MAX_CONCURRENT:
                summary["skipped"].append({"symbol": symbol, "reason": "max_concurrent"})
                logger.info("SKIP %s: max concurrent (%d)", symbol, MAX_CONCURRENT)
                break
            if _entered_this_run >= _slots:
                summary["skipped"].append({"symbol": symbol, "reason": "daily_trade_cap"})
                logger.info("SKIP %s: daily trade cap (%d)", symbol, MAX_TRADES_PER_DAY)
                break
            if engine.get_position_by_symbol(symbol):
                summary["skipped"].append({"symbol": symbol, "reason": "already_open"})
                logger.info("SKIP %s: already open", symbol)
                continue

            entry_price = _ltp(symbol, fallback=sig.get("price"))
            if entry_price is None or entry_price <= 0:
                summary["skipped"].append({"symbol": symbol, "reason": "no_price"})
                logger.info("SKIP %s: no price", symbol)
                continue

            plan = _build_plan(float(entry_price), sig.get("stop"), sig.get("vwap_level"))
            if not plan:
                summary["skipped"].append({"symbol": symbol, "reason": "invalid_plan_or_no_cash"})
                logger.info("SKIP %s: invalid plan / insufficient cash", symbol)
                continue

            source = sig.get("source", "ics_top")
            if source == "alert":
                entry_reason = "Volume alert %s + ICS %s BUY NOW" % (
                    sig.get("alert_tier"), sig.get("ics"))
                setup_type = sig.get("setup_type") or "INTRADAY_ALERT"
            else:
                entry_reason = "ICS %s BUY NOW" % sig.get("ics")
                setup_type = sig.get("setup_type") or "INTRADAY"

            if not dry_run:
                pid = engine.open_position(
                    symbol=symbol,
                    entry_price=float(entry_price),
                    shares=plan["shares"],
                    stop_loss=plan["stop_loss"],
                    target=plan["target"],
                    ics=sig.get("ics"),
                    decision="BUY NOW",
                    setup_type=setup_type,
                    sector=sig.get("sector"),
                    entry_reason=entry_reason,
                )
                if pid is None:
                    summary["skipped"].append({"symbol": symbol, "reason": "open_rejected"})
                    logger.info("SKIP %s: open rejected (cash)", symbol)
                    continue

            summary["entered"].append({
                "symbol": symbol, "ics": sig.get("ics"), "source": source,
                "entry_price": round(float(entry_price), 2),
                "shares": plan["shares"], "stop_loss": plan["stop_loss"],
                "target": plan["target"], "dry_run": dry_run,
            })
            logger.info("ENTER %s x%d @ %.2f (ICS %s, %s, stop %.2f, target %.2f)%s",
                        symbol, plan["shares"], float(entry_price), sig.get("ics"),
                        source, plan["stop_loss"], plan["target"], " [DRY]" if dry_run else "")
            _entered_this_run += 1
        except Exception as exc:
            summary["errors"].append({"symbol": symbol, "error": str(exc)})
            logger.exception("Error entering %s", symbol)

    _log_summary("scan", summary)
    return summary


def run_squareoff(dry_run: bool = False, summary: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    engine.ensure_db()
    if summary is None:
        summary = {"entered": [], "exited": [], "squared_off": [],
                   "skipped": [], "errors": [], "signals_seen": 0}
    for pos in engine.get_open_positions():
        symbol = pos["symbol"]
        px = _ltp(symbol, fallback=pos.get("entry_price"))
        try:
            if not dry_run:
                engine.close_position(pos["id"], float(px), "squareoff_eod")
            summary["squared_off"].append({"symbol": symbol, "exit_price": round(float(px), 2),
                                           "dry_run": dry_run})
            logger.info("SQUAREOFF %s @ %.2f%s", symbol, float(px), " [DRY]" if dry_run else "")
        except Exception as exc:
            summary["errors"].append({"symbol": symbol, "error": str(exc)})
            logger.exception("Error squaring off %s", symbol)
    _log_summary("squareoff", summary)
    return summary


def run_monitor(dry_run: bool = False) -> Dict[str, Any]:
    engine.ensure_db()
    summary: Dict[str, Any] = {"entered": [], "exited": [], "squared_off": [],
                               "skipped": [], "errors": [], "signals_seen": 0}
    _force_close_stale(dry_run, summary)
    if _is_squareoff_time():
        run_squareoff(dry_run=dry_run, summary=summary)
    else:
        _manage_open_positions(dry_run, summary)
    _log_summary("monitor", summary)
    return summary


def _log_summary(label: str, summary: Dict[str, Any]) -> None:
    logger.info(
        "Intraday %s complete: %d entered, %d exited, %d squared_off, %d skipped, %d errors",
        label, len(summary["entered"]), len(summary["exited"]),
        len(summary["squared_off"]), len(summary["skipped"]), len(summary["errors"]),
    )


def print_status() -> None:
    engine.ensure_db()
    state = engine.get_portfolio_state()
    print("\n=== INTRADAY PAPER PORTFOLIO (separate pool) ===")
    print(json.dumps(state, indent=2))
    open_positions = engine.get_open_positions()
    print(f"\nOpen intraday positions ({len(open_positions)}):")
    for p in open_positions:
        ltp = _ltp(p["symbol"], fallback=p["entry_price"])
        upnl = (ltp - p["entry_price"]) * p["shares"]
        print(f"  {p['symbol']:<12} x{p['shares']:<4} entry {p['entry_price']:.2f} "
              f"ltp {ltp:.2f}  stop {p.get('stop_loss')}  tgt {p.get('target')}  uPnL {upnl:+.2f}")
    closed = engine.get_closed_trades(limit=10)
    if closed:
        print(f"\nLast {len(closed)} closed intraday trades:")
        for t in closed:
            print(f"  {t['symbol']:<12} {t['pnl']:+.2f} ({t['pnl_pct']:+.2f}%)  {t['exit_reason']}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Intraday paper trading runner")
    parser.add_argument("command", nargs="?", default="scan",
                        choices=["scan", "monitor", "squareoff", "status", "reset", "cron"])
    parser.add_argument("--dry", action="store_true", help="dry run (no DB writes)")
    args = parser.parse_args()

    if args.command == "status":
        print_status()
    elif args.command == "reset":
        engine.reset(confirm=True)
        print("Intraday paper portfolio reset to ₹%.0f." % engine.INTRADAY_CAPITAL)
    elif args.command == "cron":
        import os, sys
        script = os.path.abspath(__file__)
        log = os.path.join(os.path.dirname(script), "intraday_paper_runner.log")
        print(CRONTAB_BLOCK.format(py=sys.executable, script=script, log=log))
    elif args.command == "monitor":
        run_monitor(dry_run=args.dry)
    elif args.command == "squareoff":
        run_squareoff(dry_run=args.dry)
    else:
        run_scan(dry_run=args.dry)


if __name__ == "__main__":
    main()
