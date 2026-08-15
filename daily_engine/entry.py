"""
daily_engine.entry — Phase 8-13: entry-readiness, gap check, pretrade, risk.

Separates a GOOD STOCK from one that is READY TO ENTER. Reuses existing entry levels
(``opportunity_finder._compute_levels`` via OUR) and the existing read-only
``pretrade_check.run_pretrade_check``. It NEVER invents a new entry/stop and NEVER
places an order.

Entry status:
    READY   — VIVEK CONFIRMED_BUY + FRESH + price in zone + acceptable gap +
              pretrade != NO-GO + risk OK + Kronos not strongly contradictory
    WAIT    — a valid VIVEK setup whose entry trigger has not (yet) passed
    WATCH   — no VIVEK entry, but OUR / Kronos surfaced it (research/confirmation)
    INVALID — setup mechanically broken (below stop, no levels, non-positive risk)
    AVOID   — VIVEK bearish/exit, or explicitly invalidated
"""
from __future__ import annotations

import io
import math
from contextlib import redirect_stdout
from typing import Dict, Optional

from daily_engine import settings, data, vivek_adapter
from daily_engine.vivek_adapter import SIG_CONFIRMED_BUY

READY = "READY"
WAIT = "WAIT"
WATCH = "WATCH"
INVALID = "INVALID"
AVOID = "AVOID"

_EXIT_STATES = (
    vivek_adapter.SIG_SELL,
    vivek_adapter.SIG_CLOSE,
    vivek_adapter.SIG_EXIT_CONS,
    vivek_adapter.SIG_EXIT_AGG,
)


def _risk_block(entry_ref: float, stop: float, levels: Dict) -> Optional[Dict]:
    """Position risk using the LIVE config risk model (read-only). None if unsound."""
    risk_per_share = round(entry_ref - stop, 2)
    if risk_per_share <= 0:
        return None
    risk_budget = settings.CAPITAL * (settings.RISK_PER_TRADE_PCT / 100.0)
    shares = int(math.floor(risk_budget / risk_per_share))
    return {
        "entry": round(entry_ref, 2),
        "stop": round(stop, 2),
        "risk_per_share": risk_per_share,
        "shares": shares,
        "total_capital": round(shares * entry_ref, 2),
        "total_risk": round(shares * risk_per_share, 2),
        "target_1": levels.get("target_1"),
        "target_2": levels.get("target_2"),
        "target_3": levels.get("target_3"),
        "rr_t1": levels.get("rr_t1"),
        "rr_t2": levels.get("rr_t2"),
        "rr_t3": levels.get("rr_t3"),
    }


def _run_pretrade(symbol: str, entry: float, stop: float, shares: int) -> Optional[Dict]:
    """Existing read-only pretrade validation; stdout suppressed. None on failure."""
    try:
        from pretrade_check import run_pretrade_check

        buf = io.StringIO()
        with redirect_stdout(buf):
            return run_pretrade_check(symbol, entry_price=entry, stop_price=stop, shares=shares)
    except Exception:
        return None


def assess_entry(rec: Dict, run_pretrade: bool = True) -> Dict:
    """
    Decide the entry status for one union record. Returns a dict merged into the record:
        entry_status, entry_reasons (list), risk (dict|None), gap_pct, live_price,
        pretrade_verdict.
    """
    out = {
        "entry_status": WATCH,
        "entry_reasons": [],
        "risk": None,
        "gap_pct": None,
        "live_price": None,
        "pretrade_verdict": None,
    }
    reasons = out["entry_reasons"]

    vivek = rec.get("vivek", "")
    our = rec.get("our")
    kro = rec.get("kronos") or {}
    fresh = rec.get("freshness")

    # AVOID — VIVEK explicitly bearish / exit.
    if vivek in _EXIT_STATES:
        out["entry_status"] = AVOID
        reasons.append("VIVEK %s (exit/bearish)" % vivek)
        return out

    # Not a VIVEK confirmed entry ⇒ research/confirmation candidate only.
    if vivek != SIG_CONFIRMED_BUY:
        out["entry_status"] = WATCH
        if rec.get("in_kronos") and not rec.get("in_our"):
            reasons.append("Kronos discovery — research/confirmation only (no VIVEK setup)")
        elif rec.get("in_our"):
            reasons.append("OUR setup without VIVEK confirmation — watch")
        else:
            reasons.append("No VIVEK entry setup")
        return out

    # ── From here: VIVEK CONFIRMED_BUY — evaluate true entry-readiness ──────────
    levels = (our or {}).get("levels") if our else None
    if not levels:
        out["entry_status"] = INVALID
        reasons.append("No entry levels available")
        return out

    entry_low = float(levels["entry_low"])
    entry_high = float(levels["entry_high"])
    stop = float(levels["stop"])
    last_close = rec.get("last_close")

    live = data.live_price(rec["symbol"])
    if live is None or live <= 0:
        live = last_close
    out["live_price"] = round(float(live), 2) if live else None

    if live and last_close and last_close > 0:
        out["gap_pct"] = round((live - last_close) / last_close * 100.0, 2)

    ref = float(live) if live else entry_high

    # Mechanical invalidation.
    if ref <= stop:
        out["entry_status"] = INVALID
        reasons.append("Price at/below stop — setup broken")
        return out

    risk = _risk_block(min(ref, entry_high), stop, levels)
    if risk is None:
        out["entry_status"] = INVALID
        reasons.append("Non-positive risk-per-share")
        return out
    out["risk"] = risk
    if risk["shares"] < 1:
        out["entry_status"] = AVOID
        reasons.append("Risk too high — <1 share within risk budget")
        return out

    # Blocking conditions ⇒ WAIT (good setup, not triggerable now).
    blocked = False
    if fresh != data.FRESH:
        blocked = True
        reasons.append("DATA %s — verify before trading" % fresh)
    if ref > entry_high:
        blocked = True
        reasons.append("Price above entry zone — wait for pullback")
    if out["gap_pct"] is not None and abs(out["gap_pct"]) > settings.GAP_MAX_PCT:
        blocked = True
        reasons.append("Excessive gap %.1f%% — don't chase" % out["gap_pct"])
    if kro.get("contradictory"):
        blocked = True
        reasons.append("Kronos strongly contradictory")

    # Pretrade validation (read-only) — only for otherwise-eligible, fresh candidates.
    if run_pretrade and not blocked:
        pt = _run_pretrade(rec["symbol"], risk["entry"], risk["stop"], risk["shares"])
        if pt is not None:
            out["pretrade_verdict"] = pt.get("verdict")
            if pt.get("verdict") == "NO-GO":
                blocked = True
                reasons.append("Pretrade NO-GO")
            elif pt.get("verdict") == "CAUTION":
                reasons.append("Pretrade CAUTION")

    if blocked:
        out["entry_status"] = WAIT
    else:
        out["entry_status"] = READY
        reasons.append("VIVEK confirmed + in entry zone + risk OK")
    return out


def apply(records, run_pretrade: bool = True):
    """Assess every record and merge the entry decision in place."""
    for rec in records:
        rec.update(assess_entry(rec, run_pretrade=run_pretrade))
    return records
