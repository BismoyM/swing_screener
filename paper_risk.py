# ─────────────────────────────────────────────────────────────
# paper_risk.py — Analysis Tier: Risk Management Engine
#
# Validates trade entries against portfolio risk rules.
# Computes optimal position sizing for paper trades.
# Checks exit conditions during position monitoring.
#
# Architecture tier: ANALYSIS
# Imports: paper_engine (Data), config
# Imported by: paper_scheduler, dashboard
#
# Rules:
#   Entry:  score≥MIN_SCORE_ENTRY, confidence≥MIN_CONFIDENCE, RR≥MIN_RR
#           market regime not BEAR, no duplicate position
#           max MAX_PAPER_POSITIONS open, max cash allocation ≤ MAX_POSITION_PCT
#           max sector exposure ≤ MAX_SECTOR_PCT of total capital
#
#   Exit:   stop hit, T1 hit (partial exit), T2 hit (partial), T3/trailing
#           time exit (> MAX_HOLD_DAYS and flat/loss), regime change to BEAR
# ─────────────────────────────────────────────────────────────

from __future__ import annotations

import math
from typing import Dict, List, Optional, Tuple

from paper_engine import (
    PAPER_CAPITAL,
    get_open_positions,
    get_portfolio_state,
)

__all__ = [
    "validate_entry",
    "compute_position_size",
    "check_exit_conditions",
    "get_sector_exposure",
    "PAPER_RULES",
]

# ── Paper Trading Rules ────────────────────────────────────────────────────────

PAPER_RULES: Dict = {
    # Entry filters
    "min_score":         85,      # minimum screener score (out of 100)
    "min_confidence":    70,      # minimum execution confidence %
    "min_rr":            2.0,     # minimum Risk:Reward ratio (to T2)
    "block_bear_regime": True,    # no new entries in BEAR market
    "block_sideways":    False,   # allow entries in SIDEWAYS (cautious sizing)

    # Position limits
    "max_positions":     12,      # maximum concurrent open positions
    "max_position_pct":  10.0,    # max % of total capital per position (₹1L)
    "max_risk_pct":      1.0,     # max % of capital risked per trade (₹10,000)
    "max_sector_pct":    25.0,    # max % of portfolio in any single sector
    "sideways_size_mult": 0.75,   # scale position to 75% in SIDEWAYS regime

    # Exit rules
    "trail_after_t1":    True,    # move stop to entry after T1 hit
    "partial_exit_t1":   40,      # % of position to exit at T1
    "partial_exit_t2":   40,      # % of position to exit at T2
    "t3_trail_pct":      20,      # % to trail after T2 (remaining)
    "max_hold_days":     30,      # force review after N days
    "time_exit_days":    45,      # forced exit if open > N days
}


# ── Entry Validation ───────────────────────────────────────────────────────────

def validate_entry(
    opportunity: Dict,
    market_regime: str = "BULL",
) -> Tuple[bool, str]:
    """
    Validate whether a paper trade should be entered.

    Args:
        opportunity: dict from get_top_opportunities() — must have:
                     symbol, score, confidence, entry_low, entry_high,
                     stop, target_2, sector
        market_regime: BULL | SIDEWAYS | BEAR

    Returns:
        (ok: bool, reason: str)
    """
    sym = opportunity.get("symbol", "?")
    score = opportunity.get("score", 0)
    confidence = opportunity.get("confidence", 0)
    entry_high = opportunity.get("entry_high") or opportunity.get("entry", 0)
    stop = opportunity.get("stop", 0)
    target_2 = opportunity.get("target_2", 0)
    sector = opportunity.get("sector") or opportunity.get("ind", {}).get("sector", "Unknown")

    # ── Rule 1: Score ──────────────────────────────────────────
    if score < PAPER_RULES["min_score"]:
        return False, f"Score {score} < min {PAPER_RULES['min_score']}"

    # ── Rule 2: Confidence ─────────────────────────────────────
    if confidence < PAPER_RULES["min_confidence"]:
        return False, f"Confidence {confidence}% < min {PAPER_RULES['min_confidence']}%"

    # ── Rule 3: Risk-Reward ────────────────────────────────────
    if entry_high > 0 and stop > 0 and target_2 > 0:
        risk = entry_high - stop
        reward = target_2 - entry_high
        rr = round(reward / risk, 2) if risk > 0 else 0
        if rr < PAPER_RULES["min_rr"]:
            return False, f"R:R {rr:.1f} < min {PAPER_RULES['min_rr']}"
    else:
        return False, "Invalid price levels (entry/stop/target)"

    # ── Rule 4: Market Regime ──────────────────────────────────
    if PAPER_RULES["block_bear_regime"] and market_regime == "BEAR":
        return False, "Market regime is BEAR — no new entries"
    if PAPER_RULES["block_sideways"] and market_regime == "SIDEWAYS":
        return False, "Market regime is SIDEWAYS — entries blocked"

    # ── Rule 5: No duplicate position ─────────────────────────
    from paper_engine import get_position_by_symbol
    existing = get_position_by_symbol(sym)
    if existing:
        return False, f"Already have open position in {sym}"

    # ── Rule 6: Max positions ──────────────────────────────────
    open_positions = get_open_positions()
    if len(open_positions) >= PAPER_RULES["max_positions"]:
        return False, f"Max positions ({PAPER_RULES['max_positions']}) reached"

    # ── Rule 7: Cash available ─────────────────────────────────
    state = get_portfolio_state()
    cash = state.get("cash", 0)
    max_position_value = PAPER_CAPITAL * PAPER_RULES["max_position_pct"] / 100
    if cash < max_position_value * 0.5:
        return False, f"Insufficient cash ₹{cash:,.0f}"

    # ── Rule 8: Sector exposure ────────────────────────────────
    sector_exp = get_sector_exposure()
    sector_pct = sector_exp.get(sector, 0)
    if sector_pct >= PAPER_RULES["max_sector_pct"]:
        return False, f"Sector {sector} at {sector_pct:.0f}% (max {PAPER_RULES['max_sector_pct']}%)"

    return True, "All checks passed"


# ── Position Sizing ────────────────────────────────────────────────────────────

def compute_position_size(
    opportunity: Dict,
    market_regime: str = "BULL",
) -> Dict:
    """
    Compute shares and position value for a paper trade.

    Uses 1% risk per trade rule.
    In SIDEWAYS regime, scales position by sideways_size_mult.

    Returns dict with:
        shares, position_value, risk_amount, risk_pct,
        entry_price, stop_loss, target_1, target_2, target_3
    """
    entry = opportunity.get("entry_high") or opportunity.get("entry", 0)
    stop = opportunity.get("stop", 0)
    target_1 = opportunity.get("target_1", 0)
    target_2 = opportunity.get("target_2", 0)
    target_3 = opportunity.get("target_3")

    risk_per_share = entry - stop
    if risk_per_share <= 0 or entry <= 0:
        return {}

    # Base position: risk 1% of capital
    risk_budget = PAPER_CAPITAL * PAPER_RULES["max_risk_pct"] / 100  # ₹10,000
    if market_regime == "SIDEWAYS":
        risk_budget *= PAPER_RULES["sideways_size_mult"]

    shares = max(1, int(risk_budget / risk_per_share))

    # Cap at max position size (10% of capital)
    max_position = PAPER_CAPITAL * PAPER_RULES["max_position_pct"] / 100
    max_shares_by_value = int(max_position / entry)
    shares = min(shares, max_shares_by_value)

    # Cap by available cash
    state = get_portfolio_state()
    cash = state.get("cash", 0)
    max_shares_by_cash = int(cash * 0.95 / entry)  # leave 5% buffer
    shares = min(shares, max_shares_by_cash)

    if shares < 1:
        return {}

    position_value = round(shares * entry, 2)
    actual_risk = round(shares * risk_per_share, 2)
    risk_pct = round(actual_risk / PAPER_CAPITAL * 100, 2)

    # Partial exit share plan
    shares_t1 = max(1, int(shares * PAPER_RULES["partial_exit_t1"] / 100))
    shares_t2 = int(shares * PAPER_RULES["partial_exit_t2"] / 100)
    shares_t3 = max(0, shares - shares_t1 - shares_t2)

    return {
        "shares":          shares,
        "position_value":  position_value,
        "risk_amount":     actual_risk,
        "risk_pct":        risk_pct,
        "entry_price":     round(entry, 2),
        "stop_loss":       round(stop, 2),
        "target_1":        round(target_1, 2) if target_1 else None,
        "target_2":        round(target_2, 2) if target_2 else None,
        "target_3":        round(target_3, 2) if target_3 else None,
        "shares_t1":       shares_t1,
        "shares_t2":       shares_t2,
        "shares_t3":       shares_t3,
    }


# ── Exit Conditions ────────────────────────────────────────────────────────────

def check_exit_conditions(
    position: Dict,
    current_price: float,
    market_regime: str = "BULL",
) -> List[Dict]:
    """
    Check all exit conditions for an open position.

    Returns list of triggered exits (may be empty). Each exit dict:
        type:     'STOP' | 'T1' | 'T2' | 'T3' | 'TIME' | 'REGIME'
        reason:   human-readable reason string
        shares:   shares to exit (full or partial)
        price:    suggested exit price
        priority: 1=immediate, 2=next signal, 3=review
    """
    if not position or current_price <= 0:
        return []

    exits = []
    sym = position.get("symbol", "?")
    entry = position["entry_price"]
    stop = position["stop_loss"]
    target_1 = position.get("target_1", 0) or 0
    target_2 = position.get("target_2", 0) or 0
    target_3 = position.get("target_3") or 0
    shares_open = position["shares_open"]
    t1_hit = bool(position.get("t1_hit"))
    t2_hit = bool(position.get("t2_hit"))

    from datetime import date, datetime
    entry_date = position.get("entry_date", date.today().isoformat())
    try:
        hold_days = (date.today() - datetime.strptime(entry_date, "%Y-%m-%d").date()).days
    except Exception:
        hold_days = 0

    # ── Stop Loss Hit ──────────────────────────────────────────
    if current_price <= stop:
        pct_loss = round((current_price - entry) / entry * 100, 2)
        exits.append({
            "type":     "STOP",
            "reason":   f"Stop loss hit at ₹{current_price:.2f} ({pct_loss:.1f}%)",
            "shares":   shares_open,
            "price":    current_price,
            "priority": 1,
        })
        return exits  # Stop overrides all other conditions

    # ── Target 1 Hit (partial exit) ───────────────────────────
    if target_1 > 0 and current_price >= target_1 and not t1_hit:
        shares_exit = max(1, int(shares_open * PAPER_RULES["partial_exit_t1"] / 100))
        pct_gain = round((current_price - entry) / entry * 100, 2)
        new_stop = entry  # move stop to entry (breakeven) after T1
        exits.append({
            "type":      "T1",
            "reason":    f"Target 1 hit ₹{current_price:.2f} (+{pct_gain:.1f}%). Exit {shares_exit} shares, move stop to entry.",
            "shares":    shares_exit,
            "price":     current_price,
            "new_stop":  new_stop,
            "priority":  2,
        })

    # ── Target 2 Hit (partial exit) ───────────────────────────
    if target_2 > 0 and current_price >= target_2 and t1_hit and not t2_hit:
        shares_exit = max(1, int(shares_open * PAPER_RULES["partial_exit_t2"] / 100))
        pct_gain = round((current_price - entry) / entry * 100, 2)
        # Move stop to T1 level for trailing
        new_stop = target_1 if target_1 > 0 else entry
        exits.append({
            "type":      "T2",
            "reason":    f"Target 2 hit ₹{current_price:.2f} (+{pct_gain:.1f}%). Exit {shares_exit} shares, trail stop to T1.",
            "shares":    shares_exit,
            "price":     current_price,
            "new_stop":  new_stop,
            "priority":  2,
        })

    # ── Target 3 / Trail ──────────────────────────────────────
    if target_3 > 0 and current_price >= target_3 and t2_hit:
        pct_gain = round((current_price - entry) / entry * 100, 2)
        exits.append({
            "type":     "T3",
            "reason":   f"Target 3 hit ₹{current_price:.2f} (+{pct_gain:.1f}%). Full exit.",
            "shares":   shares_open,
            "price":    current_price,
            "priority": 2,
        })

    # ── Regime Change (warning, not auto-exit) ─────────────────
    if market_regime == "BEAR" and not t1_hit:
        unrealised_pct = round((current_price - entry) / entry * 100, 2)
        if unrealised_pct < 5:  # Only flag if position hasn't moved up significantly
            exits.append({
                "type":     "REGIME",
                "reason":   f"Market turned BEAR. {sym} at {unrealised_pct:+.1f}% unrealised. Consider reducing.",
                "shares":   shares_open,
                "price":    current_price,
                "priority": 3,
            })

    # ── Time Exit ──────────────────────────────────────────────
    if hold_days >= PAPER_RULES["time_exit_days"]:
        unrealised_pct = round((current_price - entry) / entry * 100, 2)
        exits.append({
            "type":     "TIME",
            "reason":   f"Held {hold_days} days (max {PAPER_RULES['time_exit_days']}). {unrealised_pct:+.1f}% unrealised. Force exit.",
            "shares":   shares_open,
            "price":    current_price,
            "priority": 1,
        })

    # ── Approaching Stop (warning) ─────────────────────────────
    elif not exits:  # Only if no other exits triggered
        pct_to_stop = round((current_price - stop) / entry * 100, 2)
        if 0 < pct_to_stop < 1.0:  # Within 1% of stop
            exits.append({
                "type":     "WATCH",
                "reason":   f"Within {pct_to_stop:.1f}% of stop loss ₹{stop:.2f}. Watch closely.",
                "shares":   0,  # no action needed yet
                "price":    current_price,
                "priority": 3,
            })

    return exits


# ── Sector Exposure ────────────────────────────────────────────────────────────

def get_sector_exposure() -> Dict[str, float]:
    """
    Returns dict of {sector: pct_of_total_capital} for all open positions.
    """
    positions = get_open_positions()
    sector_value: Dict[str, float] = {}

    for p in positions:
        sector = p.get("sector") or "Unknown"
        price = p.get("last_price") or p["entry_price"]
        value = price * p["shares_open"]
        sector_value[sector] = sector_value.get(sector, 0) + value

    return {
        sector: round(val / PAPER_CAPITAL * 100, 1)
        for sector, val in sector_value.items()
    }


# ── Portfolio Risk Summary ─────────────────────────────────────────────────────

def get_portfolio_risk_summary() -> Dict:
    """
    Returns a full risk snapshot of the current paper portfolio.
    """
    positions = get_open_positions()
    state = get_portfolio_state()

    total_risk = sum(
        (p["entry_price"] - p["stop_loss"]) * p["shares_open"]
        for p in positions
    )
    deployed = state.get("equity_value", 0)
    cash = state.get("cash", 0)
    total = state.get("total_value", PAPER_CAPITAL)

    sector_exp = get_sector_exposure()
    max_sector = max(sector_exp.values()) if sector_exp else 0
    max_sector_name = max(sector_exp, key=sector_exp.get) if sector_exp else "—"

    warnings = []
    if len(positions) >= PAPER_RULES["max_positions"]:
        warnings.append("Portfolio full — no new entries allowed")
    if total_risk / PAPER_CAPITAL * 100 > 8:
        warnings.append(f"Total portfolio risk {total_risk / PAPER_CAPITAL * 100:.1f}% (>8%)")
    if deployed / total * 100 > 80:
        warnings.append(f"Portfolio {deployed/total*100:.0f}% deployed — low cash buffer")
    if max_sector > PAPER_RULES["max_sector_pct"]:
        warnings.append(f"{max_sector_name} sector at {max_sector:.0f}% (>{PAPER_RULES['max_sector_pct']}%)")

    heat = "COOL"
    if total_risk / PAPER_CAPITAL * 100 > 6 or len(positions) > 8:
        heat = "WARM"
    if total_risk / PAPER_CAPITAL * 100 > 9 or len(positions) >= PAPER_RULES["max_positions"]:
        heat = "HOT"

    return {
        "n_positions":       len(positions),
        "max_positions":     PAPER_RULES["max_positions"],
        "slots_available":   max(0, PAPER_RULES["max_positions"] - len(positions)),
        "total_risk":        round(total_risk, 0),
        "risk_pct":          round(total_risk / PAPER_CAPITAL * 100, 2),
        "deployed":          round(deployed, 0),
        "deployed_pct":      round(deployed / total * 100, 1),
        "cash":              round(cash, 0),
        "cash_pct":          round(cash / total * 100, 1),
        "portfolio_heat":    heat,
        "sector_exposure":   sector_exp,
        "max_sector":        max_sector,
        "max_sector_name":   max_sector_name,
        "warnings":          warnings,
    }
