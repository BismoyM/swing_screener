"""
todays_movers.py — READ-ONLY "Today's Movers" discovery layer.

Purpose
-------
A DISCOVERY layer, not a new strategy. It does NOT start from the existing
screener candidates. Instead:

    NSE current-market discovery (official structured endpoints)
            ↓
    identify stocks moving strongly TODAY
            ↓
    feed those symbols into the EXISTING swing analysis (OUR + VIVEK)
            ↓
    return the stocks actually worth investigating

"Moving up today" is a DISCOVERY signal only — it never becomes an entry signal.
The per-row verdict (INVESTIGATE / WATCH / REJECT / UNKNOWN) is a *label* over the
EXISTING engine outputs (opportunity_finder score bands + VIVEK state). No new
composite trading score is invented here.

What it does NOT touch: VIVEK, OUR, Conviction V2, ICS, the entry engine, strategy
rotation, or any production gate/automation. Pure read.

Data source
-----------
Official NSE structured market-data endpoints (JSON), reusing the already-primed,
cookie-warmed session in nse_data.py. No screenshot/heatmap image scraping.
Each discovery source degrades independently; if a source is unavailable it is
reported as such and its absence is NEVER treated as a negative signal.

Assessment
----------
Reuses the canonical engines on daily OHLCV fetched ONCE via fetch.get_ohlcv
(shares the same-day disk cache in ohlcv_cache.py — no duplicate price download):
  • OUR   = opportunity_finder.score_single, banded by daily_engine.our_adapter
  • VIVEK = daily_engine.vivek_adapter.vivek_state

Conviction V2 (needs a fundamentals research profile) and ICS (needs intraday
signals) require different inputs/cadence and are intentionally out of scope for
this daily discovery pass.

CLI
---
    python3 todays_movers.py --limit 20     # dry-run: print discovered movers + assessment

Architecture tier: DISCOVERY (read-only)
"""
from __future__ import annotations

import argparse
import datetime as _dt
import logging
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

# ── Config ──────────────────────────────────────────────────────────────────
_NSE_BASE = "https://www.nseindia.com/api"

# Discovery source endpoints (official NSE structured JSON).
_SOURCES = {
    "TOP_GAINER":     f"{_NSE_BASE}/live-analysis-variations?index=gainers",
    "MOST_ACTIVE":    f"{_NSE_BASE}/live-analysis-most-active-securities?index=volume",
    "NEAR_52W_HIGH":  f"{_NSE_BASE}/live-analysis-data-52weekhighstock",
}

# Bound the expensive analysis pass regardless of how many symbols are discovered.
ANALYZE_CAP = 60
# Green-sector names carry no per-stock % move (by design), so pure %-move
# salience would always bury them below the cap on a broad-breadth day. Reserve a
# slice of the analysis budget for them, ranked by their sector's strength, so the
# SECTOR_LEADER bucket actually reaches assessment instead of being dead weight.
_SECTOR_LEADER_RESERVE = 20
# History window for OUR/VIVEK — matches _ANALYZE_ONE (450d) so the disk OHLCV
# cache key is shared with the Stock Workspace on-demand analysis.
_OHLCV_DAYS = 450
# Volume-surge flag threshold (× 20-bar average) — reuses the intraday convention.
_VOL_SURGE_MULT = 1.5
# "Strong mover / activity" discovery gate thresholds. These describe what it
# means to be genuinely moving/active TODAY (the discovery angle) — they are NOT
# a trading score, just a reuse of the raw discovery signals already fetched.
_STRONG_MOVE_PCT = 3.0     # a notable single-day % move
_NEAR_52W_PCT = 3.0        # within this % of the 52-week high = structural strength

# Verdict labels (over EXISTING engine outputs — not a new score).
INVESTIGATE = "INVESTIGATE"
WATCH = "WATCH"
REJECT = "REJECT"
UNKNOWN = "UNKNOWN"

_VIVEK_BULLISH = {"CONFIRMED_BUY", "BUY"}
_VIVEK_NEUTRAL = {"HOLD"}
_VIVEK_BEARISH = {"SELL", "CLOSE", "EXIT_CONSERVATIVE", "EXIT_AGGRESSIVE"}

# SECTOR_LEADER discovery ("NSE heatmap green sectors"):
#   green sectors  = official NSE structured data (/api/allIndices, the same feed
#                    that backs the heatmap) — NO image/heatmap scraping.
#   constituents   = the curated local SECTOR_MAP (canonical membership the user
#                    maintains). The per-index constituents endpoint
#                    (/api/equity-stockIndices) sits behind Akamai bot protection
#                    and is deliberately avoided.
# A green sector is DISCOVERY CONTEXT ONLY. It says nothing about whether the
# individual stock moved, so NO per-stock % move is fabricated for these names —
# their strong-mover gate is decided by their own OHLCV (volume surge / 52W
# proximity) during assessment, exactly like every other candidate.
_ALL_INDICES_URL = f"{_NSE_BASE}/allIndices"
_SECTOR_GREEN_MIN_PCT = 0.0   # percentChange strictly above this = "green"
_SECTOR_LEADER_CAP = 40       # cap on constituents pulled from green sectors

# NSE sectoral index name → local SECTOR_MAP keys whose members form that
# sector's investable universe here. Only clean, unambiguous mappings are listed;
# an unmapped green sector is still reported but contributes no constituents.
_NSE_SECTOR_TO_MAP = {
    "NIFTY AUTO":              ["Auto", "Auto-Ancillary"],
    "NIFTY FMCG":             ["FMCG"],
    "NIFTY IT":               ["IT"],
    "NIFTY MEDIA":            ["Media"],
    "NIFTY METAL":            ["Metals"],
    "NIFTY PHARMA":           ["Pharma", "Biotech"],
    "NIFTY HEALTHCARE INDEX": ["Pharma", "Hospital", "Diagnostics"],
    "NIFTY PSU BANK":         ["Banking"],
    "NIFTY PRIVATE BANK":     ["Banking"],
    "NIFTY REALTY":           ["Realty"],
    "NIFTY CONSUMER DURABLES": ["Consumer-Durables"],
    "NIFTY OIL & GAS":        ["Oil-Gas"],
    "NIFTY CHEMICALS":        ["Chemicals"],
    "NIFTY CEMENT":           ["Infra-Cement"],
}


# ── NSE discovery ───────────────────────────────────────────────────────────

def _nse_json(url: str) -> Any:
    """Fetch one NSE endpoint through the shared primed session, retrying once on
    a 401/403 by resetting the session (the established nse_data pattern)."""
    import nse_data

    sess = nse_data._get_session()
    resp = sess.get(url, timeout=12)
    if resp.status_code in (401, 403):
        nse_data._reset_session()
        sess = nse_data._get_session()
        resp = sess.get(url, timeout=12)
    resp.raise_for_status()
    return resp.json()


def _num(v: Any) -> Optional[float]:
    try:
        if v is None or v == "-" or v == "":
            return None
        return float(v)
    except (TypeError, ValueError):
        return None


def _normalise_row(source: str, row: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Map a raw NSE discovery row into a normalised candidate dict.

    Different endpoints use different field names; this is the single place that
    reconciles them. Returns None for rows we can't key on a symbol."""
    sym = (row.get("symbol") or "").strip().upper()
    if not sym:
        return None

    series = (row.get("series") or "").strip().upper()
    # Keep cash-market equity only (EQ / blank). Skip anything explicitly non-EQ.
    if series and series not in ("EQ", "BE", "BZ"):
        return None

    if source == "TOP_GAINER":
        return {
            "symbol": sym, "series": series or "EQ",
            "ltp": _num(row.get("ltp")),
            "pct_change": _num(row.get("perChange")),
            "prev_close": _num(row.get("prev_price")),
            "volume": _num(row.get("trade_quantity")),
            "year_high": None, "year_low": None,
        }
    if source == "MOST_ACTIVE":
        return {
            "symbol": sym, "series": series or "EQ",
            "ltp": _num(row.get("lastPrice")),
            "pct_change": _num(row.get("pChange")),
            "prev_close": _num(row.get("previousClose")),
            "volume": _num(row.get("totalTradedVolume")),
            "year_high": _num(row.get("yearHigh")),
            "year_low": _num(row.get("yearLow")),
        }
    if source == "NEAR_52W_HIGH":
        return {
            "symbol": sym, "series": series or "EQ",
            "ltp": _num(row.get("ltp")),
            "pct_change": _num(row.get("pChange")),
            "prev_close": _num(row.get("prevClose")),
            "volume": None,
            "year_high": _num(row.get("new52WHL")),
            "year_low": None,
        }
    return None


def _extract_rows(source: str, payload: Any) -> List[Dict[str, Any]]:
    """Pull the row list out of a source payload (shapes differ per endpoint)."""
    if source == "TOP_GAINER":
        # Nested by index bucket; allSec is the market-wide list.
        block = (payload or {}).get("allSec") or {}
        return block.get("data") or []
    # MOST_ACTIVE / NEAR_52W_HIGH: flat {"data": [...], "timestamp": ...}
    return (payload or {}).get("data") or []


def _source_timestamp(source: str, payload: Any) -> Optional[str]:
    if source == "TOP_GAINER":
        return ((payload or {}).get("allSec") or {}).get("timestamp")
    return (payload or {}).get("timestamp")


def _merge_candidate(candidates: Dict[str, Dict[str, Any]], norm: Dict[str, Any],
                     source: str) -> None:
    """Merge one normalised row into the candidate map: keep the first non-null
    value for each field, and union the source tags."""
    sym = norm["symbol"]
    if sym in candidates:
        existing = candidates[sym]
        if source not in existing["sources"]:
            existing["sources"].append(source)
        for k, v in norm.items():
            if k not in ("symbol", "sources") and existing.get(k) is None and v is not None:
                existing[k] = v
    else:
        norm["sources"] = [source]
        candidates[sym] = norm


def _discover_sector_leaders() -> Dict[str, Any]:
    """Discover constituents of TODAY's green NSE sectors.

    Green sectors come from the official /api/allIndices feed (the structured data
    behind the sector heatmap); membership comes from the curated local
    SECTOR_MAP. Returns normalised candidate rows + a source-status dict. Never
    fatal — a failure degrades to an empty, reported source."""
    import config

    payload = _nse_json(_ALL_INDICES_URL)
    ts = (payload or {}).get("timestamp")
    green: List[Dict[str, Any]] = []
    for row in (payload or {}).get("data") or []:
        if (row.get("key") or "").upper() != "SECTORAL INDICES":
            continue
        pct = _num(row.get("percentChange"))
        name = (row.get("index") or "").strip().upper()
        if pct is not None and pct > _SECTOR_GREEN_MIN_PCT and name:
            green.append({"index": name, "pct": pct})
    # Strongest sectors first so, under the constituent cap, the greenest win.
    green.sort(key=lambda g: g["pct"], reverse=True)

    rows: List[Dict[str, Any]] = []
    seen: set = set()
    for g in green:
        for map_key in _NSE_SECTOR_TO_MAP.get(g["index"], []):
            for sym in config.SECTOR_MAP.get(map_key, []):
                sym = (sym or "").strip().upper()
                if not sym or sym in seen:
                    continue
                seen.add(sym)
                rows.append({
                    "symbol": sym, "series": "EQ",
                    "ltp": None, "pct_change": None, "prev_close": None,
                    "volume": None, "year_high": None, "year_low": None,
                    "sector_index": g["index"], "sector_pct_change": g["pct"],
                })
                if len(rows) >= _SECTOR_LEADER_CAP:
                    break
            if len(rows) >= _SECTOR_LEADER_CAP:
                break
        if len(rows) >= _SECTOR_LEADER_CAP:
            break

    return {
        "rows": rows,
        "green_sectors": [f"{g['index']} (+{g['pct']:.2f}%)" for g in green],
        "timestamp": ts,
    }


def _discover() -> Dict[str, Any]:
    """Fetch every discovery source independently. Returns merged candidates +
    per-source health. A failed source is reported, never fatal, never negative."""
    candidates: Dict[str, Dict[str, Any]] = {}
    source_status: Dict[str, Dict[str, Any]] = {}

    for source, url in _SOURCES.items():
        try:
            payload = _nse_json(url)
            rows = _extract_rows(source, payload)
            ts = _source_timestamp(source, payload)
            n = 0
            for raw in rows:
                norm = _normalise_row(source, raw)
                if not norm:
                    continue
                n += 1
                _merge_candidate(candidates, norm, source)
            source_status[source] = {"ok": True, "count": n, "timestamp": ts}
        except Exception as e:  # noqa: BLE001 — one dead source must not kill discovery
            source_status[source] = {"ok": False, "error": f"{type(e).__name__}: {e}",
                                     "count": 0, "timestamp": None}
            logger.warning("discovery source %s failed: %s", source, e)

    # SECTOR_LEADER: green NSE sectors → their curated constituents. Handled
    # separately because it is a two-step (allIndices → local SECTOR_MAP), not a
    # single row-list endpoint.
    try:
        sl = _discover_sector_leaders()
        for norm in sl["rows"]:
            _merge_candidate(candidates, norm, "SECTOR_LEADER")
        source_status["SECTOR_LEADER"] = {
            "ok": True, "count": len(sl["rows"]), "timestamp": sl["timestamp"],
            "green_sectors": sl["green_sectors"],
        }
    except Exception as e:  # noqa: BLE001
        source_status["SECTOR_LEADER"] = {"ok": False, "error": f"{type(e).__name__}: {e}",
                                          "count": 0, "timestamp": None}
        logger.warning("discovery source SECTOR_LEADER failed: %s", e)

    return {"candidates": list(candidates.values()), "source_status": source_status}


# ── Freshness ───────────────────────────────────────────────────────────────

def _parse_nse_ts(ts: Optional[str]) -> Optional[_dt.datetime]:
    """Parse NSE timestamps like '11-Sep-2026 11:13:18'."""
    if not ts:
        return None
    for fmt in ("%d-%b-%Y %H:%M:%S", "%d-%b-%Y %H:%M"):
        try:
            return _dt.datetime.strptime(ts.strip(), fmt)
        except ValueError:
            continue
    return None


def _freshness(source_status: Dict[str, Dict[str, Any]]) -> str:
    """Overall freshness from the newest successful source timestamp.
    fresh  = a source reported within the last 15 minutes
    stale  = every successful source is older than that
    unknown = no source succeeded / no parseable timestamp."""
    newest: Optional[_dt.datetime] = None
    for st in source_status.values():
        if not st.get("ok"):
            continue
        parsed = _parse_nse_ts(st.get("timestamp"))
        if parsed and (newest is None or parsed > newest):
            newest = parsed
    if newest is None:
        return UNKNOWN
    age_min = (_dt.datetime.now() - newest).total_seconds() / 60.0
    return "fresh" if age_min <= 15 else "stale"


# ── Assessment (reuses existing engines) ────────────────────────────────────

def _nifty_ret_1m() -> float:
    """1-month Nifty return for relative-strength scoring (mirrors _ANALYZE_ONE)."""
    try:
        from market_data import get_candles
        ndf = get_candles("^NSEI", interval="1d", days=60)
        if ndf is None or len(ndf) < 21:
            import yfinance as yf
            ndf = yf.Ticker("^NSEI").history(period="90d")
        c = ndf["Close"]
        return float(c.iloc[-1] / c.iloc[-21] - 1) * 100 if len(c) >= 21 else 0.0
    except Exception:
        return 0.0


def _52w_position(df, ltp: Optional[float]) -> Dict[str, Optional[float]]:
    """52-week high/low + position, computed from the OHLCV already fetched."""
    try:
        window = df.tail(252)
        hi = float(window["High"].max())
        lo = float(window["Low"].min())
        px = float(ltp) if ltp is not None else float(df["Close"].iloc[-1])
        if hi <= lo:
            return {"year_high": hi, "year_low": lo, "pos_pct": None, "dist_from_high_pct": None}
        return {
            "year_high": round(hi, 2),
            "year_low": round(lo, 2),
            "pos_pct": round((px - lo) / (hi - lo) * 100.0, 1),
            "dist_from_high_pct": round((hi - px) / hi * 100.0, 2),
        }
    except Exception:
        return {"year_high": None, "year_low": None, "pos_pct": None, "dist_from_high_pct": None}


def _is_strong_mover(pct_change: Optional[float], vol_surge: Optional[float],
                     dist_from_high: Optional[float]) -> bool:
    """Is this stock genuinely moving/active TODAY? A reuse of the raw discovery
    signals (today's % move, volume surge, proximity to the 52-week high) — the
    discovery angle. Not a score, just a gate. Missing signals never count against
    a name (absence is not a negative)."""
    if pct_change is not None and abs(pct_change) >= _STRONG_MOVE_PCT:
        return True
    if vol_surge is not None and vol_surge >= _VOL_SURGE_MULT:
        return True
    if dist_from_high is not None and dist_from_high <= _NEAR_52W_PCT:
        return True
    return False


def _verdict(our_state: Optional[str], vivek: Optional[str], has_data: bool,
             is_strong_mover: bool = True) -> str:
    """Label the candidate from the EXISTING engine outputs only (no new score).

    INVESTIGATE — a genuine mover/activity today AND at least one engine is
                  constructive: OUR STRONG *or* VIVEK BUY/CONFIRMED_BUY. VIVEK
                  HOLD is treated as valid investigation context (an intact/
                  established trend), NOT an automatic rejection — so an
                  OUR-STRONG name that is holding still qualifies.
    WATCH       — partial interest (medium/strong OUR, or a constructive/neutral
                  VIVEK) that doesn't clear the INVESTIGATE bar.
    REJECT      — weak OUR and non-bullish, non-neutral VIVEK.
    UNKNOWN     — assessment data unavailable (NEVER treated as negative).
    """
    if not has_data:
        return UNKNOWN
    vivek = (vivek or "").upper()
    our_state = (our_state or "NONE").upper()

    our_strong = our_state == "STRONG"
    vivek_bullish = vivek in _VIVEK_BULLISH

    if is_strong_mover and (our_strong or vivek_bullish):
        return INVESTIGATE
    if our_state in ("STRONG", "MEDIUM") or vivek in (_VIVEK_BULLISH | _VIVEK_NEUTRAL):
        return WATCH
    return REJECT


def _reasons_and_risks(cand, ov, our, vivek, pos52) -> Dict[str, List[str]]:
    """Human-readable 'why investigate' / 'risks' — sourced from existing signals."""
    reasons: List[str] = []
    risks: List[str] = []

    pc = cand.get("pct_change")
    if pc is not None and pc > 0:
        reasons.append(f"Strong move today (+{pc:.1f}%)")
    vr = (ov or {}).get("vol_ratio")
    if vr is not None and vr >= _VOL_SURGE_MULT:
        reasons.append(f"Abnormal volume ({vr:.1f}x avg)")
    dist = (pos52 or {}).get("dist_from_high_pct")
    if dist is not None and dist <= 5:
        reasons.append(f"Near 52W high ({dist:.1f}% away)")
    sidx = cand.get("sector_index")
    spct = cand.get("sector_pct_change")
    if sidx and spct is not None:
        reasons.append(f"Green sector today: {sidx} (+{spct:.1f}%)")
    if (our or {}).get("state") in ("STRONG", "MEDIUM"):
        reasons.append(f"OUR {our['state'].title()} (score {our.get('score')})")
    if (vivek or "").upper() in _VIVEK_BULLISH:
        reasons.append(f"VIVEK {vivek}")

    # Risks — reuse the screener's own why_fail plus discovery-specific cautions.
    for wf in ((ov or {}).get("why_fail") or [])[:3]:
        risks.append(str(wf))
    if pc is not None and pc >= 8:
        risks.append("Extended intraday — possible one-off/event move")
    if (vivek or "").upper() in _VIVEK_BEARISH:
        risks.append(f"VIVEK {vivek} (trend not confirmed)")
    if dist is not None and dist <= 1:
        risks.append("At 52W high — limited overhead room / chase risk")

    return {"reasons": reasons, "risks": risks}


def _select_for_analysis(candidates: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Choose which discovered candidates get the expensive OUR/VIVEK pass.

    Ranks by discovery salience (today's % move, then number of sources), but
    reserves up to _SECTOR_LEADER_RESERVE slots for green-sector-only names — which
    carry no per-stock % move by design and would otherwise never clear the cap on
    a broad day. This is a selection heuristic only; it does NOT affect any
    verdict, score, or the final output ranking."""
    def _salience(c):
        pc = c.get("pct_change")
        return (pc if pc is not None else -999.0, len(c.get("sources", [])))

    ranked = sorted(candidates, key=_salience, reverse=True)
    if len(ranked) <= ANALYZE_CAP:
        return ranked

    base_cap = max(0, ANALYZE_CAP - _SECTOR_LEADER_RESERVE)
    selected = list(ranked[:base_cap])
    have = {c["symbol"] for c in selected}

    # Fill the reserved slice with the strongest-sector green names not yet chosen.
    leaders = sorted(
        (c for c in ranked
         if "SECTOR_LEADER" in c.get("sources", []) and c["symbol"] not in have),
        key=lambda c: (c.get("sector_pct_change") or 0.0), reverse=True)
    for c in leaders:
        if len(selected) >= ANALYZE_CAP:
            break
        selected.append(c)
        have.add(c["symbol"])

    # Any slots still free (few/no sector leaders) → next best by salience.
    for c in ranked:
        if len(selected) >= ANALYZE_CAP:
            break
        if c["symbol"] not in have:
            selected.append(c)
            have.add(c["symbol"])
    return selected


def _assess(candidates: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Run OUR + VIVEK on the discovered symbols (one bulk OHLCV fetch)."""
    if not candidates:
        return []

    # Rank discovery salience first, then cap the expensive analysis pass —
    # guaranteeing green-sector names a reserved slice (see _select_for_analysis).
    candidates = _select_for_analysis(candidates)
    symbols = [c["symbol"] for c in candidates]

    import fetch
    import opportunity_finder as of
    from daily_engine import our_adapter, vivek_adapter

    try:
        dfs = fetch.get_ohlcv(symbols, days=_OHLCV_DAYS) or {}
    except Exception as e:  # noqa: BLE001
        logger.warning("bulk OHLCV fetch failed: %s", e)
        dfs = {}

    nifty_ret = _nifty_ret_1m()
    out: List[Dict[str, Any]] = []

    for cand in candidates:
        sym = cand["symbol"]
        df = dfs.get(sym)
        row: Dict[str, Any] = {
            "symbol": sym,
            "sources": cand.get("sources", []),
            "ltp": cand.get("ltp"),
            "pct_change": cand.get("pct_change"),
            "volume": cand.get("volume"),
            "sector_index": cand.get("sector_index"),
            "sector_pct_change": cand.get("sector_pct_change"),
        }

        has_data = df is not None and len(df) >= 50
        if not has_data:
            # NEVER treat missing analysis data as a negative signal.
            row.update({
                "verdict": UNKNOWN, "analysis_source": "unavailable",
                "our_score": None, "our_state": None, "vivek_state": None,
                "vol_surge": None, "strong_mover": None, "rs_1m": None, "setup_type": None,
                "sector": None, "company_name": _company(sym),
                "pos_52w_pct": None, "dist_from_52w_high_pct": None,
                "reasons": [], "risks": [],
                "analysis_note": "no daily OHLCV (illiquid/new listing/fetch miss)",
            })
            out.append(row)
            continue

        try:
            our = our_adapter.our_eval(df, nifty_ret)
        except Exception as e:  # noqa: BLE001
            our = None
            row["analysis_note"] = f"OUR error: {type(e).__name__}"
        try:
            vivek = vivek_adapter.vivek_state(df)
        except Exception:  # noqa: BLE001
            vivek = None

        ind = (our or {}).get("ind") or {}
        levels = (our or {}).get("levels") or {}
        setup = (our or {}).get("setup_type")
        pos52 = _52w_position(df, cand.get("ltp"))

        # Build the existing screener 'ov' fields for reasons/risks reuse.
        ov = {
            "vol_ratio": ind.get("vol_ratio"),
            "why_fail": _try(lambda: of._why_fail(ind, levels), []),
        }
        rr = _reasons_and_risks(cand, ov, our, vivek, pos52)

        our_score = (our or {}).get("score")
        our_state = (our or {}).get("state")
        vr = ind.get("vol_ratio")
        vol_surge = round(vr, 2) if vr is not None else None
        is_mover = _is_strong_mover(cand.get("pct_change"), vol_surge,
                                    pos52.get("dist_from_high_pct"))

        row.update({
            "company_name": _company(sym),
            "sector": _try(lambda: of._get_sector(sym)),
            "our_score": int(our_score) if our_score is not None else None,
            "our_state": our_state,
            "vivek_state": vivek,
            "vol_surge": vol_surge,
            "strong_mover": is_mover,
            "rs_1m": ind.get("ret_1m"),
            "setup_type": setup,
            "trend": _trend_from_ind(ind),
            "pos_52w_pct": pos52.get("pos_pct"),
            "dist_from_52w_high_pct": pos52.get("dist_from_high_pct"),
            "verdict": _verdict(our_state, vivek, has_data=(our is not None),
                                is_strong_mover=is_mover),
            "analysis_source": "live_compute",
            "reasons": rr["reasons"],
            "risks": rr["risks"],
        })
        out.append(row)

    return out


def _trend_from_ind(ind: Dict[str, Any]) -> Optional[str]:
    """Simple trend label from EMA stack already computed by the screener."""
    px = ind.get("price")
    e50 = ind.get("ema50")
    e200 = ind.get("ema200")
    if px is None or e50 is None or e200 is None:
        return None
    if px > e50 > e200:
        return "UP"
    if px < e50 < e200:
        return "DOWN"
    return "SIDEWAYS"


def _company(sym: str) -> str:
    try:
        import opportunity_finder as of
        return (of.SYMBOL_NAMES or {}).get(sym, "") or ""
    except Exception:
        return ""


def _try(fn, default=None):
    try:
        return fn()
    except Exception:
        return default


# ── Public API ──────────────────────────────────────────────────────────────

_VERDICT_RANK = {INVESTIGATE: 0, WATCH: 1, REJECT: 2, UNKNOWN: 3}


def discover(limit: int = 20) -> Dict[str, Any]:
    """Discover today's strong movers from NSE and run the existing analysis.

    Returns a JSON-safe dict:
        discovered_at, data_source, freshness, source_status, sources_used,
        count, movers[], errors[]
    Read-only. Never raises for a partial/empty market — degrades to UNKNOWN.
    """
    now_iso = _dt.datetime.now().isoformat(timespec="seconds")
    disc = _discover()
    source_status = disc["source_status"]
    freshness = _freshness(source_status)
    errors = [f"{s}: {st['error']}" for s, st in source_status.items() if not st.get("ok")]

    movers = _assess(disc["candidates"])

    # Rank: verdict priority, then OUR score, then today's % move.
    movers.sort(key=lambda m: (
        _VERDICT_RANK.get(m.get("verdict"), 9),
        -(m.get("our_score") or -1),
        -(m.get("pct_change") or -999),
    ))
    limited = movers[: max(1, int(limit))] if limit else movers

    return {
        "discovered_at": now_iso,
        "data_source": "NSE structured (live-analysis)",
        "freshness": freshness,
        "source_status": source_status,
        "sources_used": [s for s, st in source_status.items() if st.get("ok")],
        "discovered_total": len(disc["candidates"]),
        "assessed_total": len(movers),
        "count": len(limited),
        "movers": limited,
        "errors": errors,
    }


# ── CLI (dry-run) ────────────────────────────────────────────────────────────

def _print_table(res: Dict[str, Any]) -> None:
    icon = {INVESTIGATE: "🔥", WATCH: "⚠ ", REJECT: "✗ ", UNKNOWN: "? "}
    print(f"\n🔥 TODAY'S MOVERS — discovered {res['discovered_at']}")
    print(f"   source: {res['data_source']}   freshness: {res['freshness']}   "
          f"used: {', '.join(res['sources_used']) or 'NONE'}")
    for s, st in res["source_status"].items():
        flag = "ok" if st.get("ok") else f"FAIL ({st.get('error')})"
        print(f"     - {s:14} {flag}  n={st.get('count')}  ts={st.get('timestamp')}")
        if s == "SECTOR_LEADER" and st.get("green_sectors"):
            print(f"       green sectors: {', '.join(st['green_sectors'])}")
    if res["errors"]:
        print(f"   errors: {res['errors']}")
    print(f"   discovered={res['discovered_total']} assessed={res['assessed_total']} "
          f"showing={res['count']}\n")

    hdr = (f"{'Symbol':<14}{'%Chg':>7}{'VolSurge':>9}{'52W%':>6}"
           f"{'OUR':>5}{'OURst':>8}{'VIVEK':>19}{'Verdict':>15}  Sources")
    print(hdr)
    print("─" * len(hdr))
    for m in res["movers"]:
        pc = f"{m['pct_change']:+.1f}" if m.get("pct_change") is not None else "—"
        vs = f"{m['vol_surge']:.1f}x" if m.get("vol_surge") is not None else "—"
        p52 = f"{m['pos_52w_pct']:.0f}" if m.get("pos_52w_pct") is not None else "—"
        our = m.get("our_score") if m.get("our_score") is not None else "—"
        ourst = m.get("our_state") or "—"
        vv = m.get("vivek_state") or "—"
        vd = m.get("verdict")
        print(f"{m['symbol']:<14}{pc:>7}{vs:>9}{p52:>6}{str(our):>5}{ourst:>8}"
              f"{vv:>19}{icon.get(vd,'')+str(vd):>15}  {','.join(m.get('sources',[]))}")
    print()


def main() -> None:
    logging.basicConfig(level=logging.WARNING)
    parser = argparse.ArgumentParser(description="Today's Movers discovery (read-only)")
    parser.add_argument("--limit", type=int, default=20,
                        help="Number of discovered movers to show (default 20)")
    parser.add_argument("--json", action="store_true", help="Print raw JSON")
    args = parser.parse_args()

    res = discover(limit=args.limit)
    if args.json:
        import json
        print(json.dumps(res, indent=2, default=str))
    else:
        _print_table(res)


if __name__ == "__main__":
    main()
