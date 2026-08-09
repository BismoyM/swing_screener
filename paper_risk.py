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
    "get_portfolio_risk_summary",
    "get_effective_rules",
    "set_rule_override",
    "PAPER_RULES",
    "PAPER_TEST_MODE",
    "is_test_mode",
]

# ── Paper Trading Rules ────────────────────────────────────────────────────────

PAPER_RULES: Dict = {
    # Entry filters
    "min_score":           85,    # minimum screener score (out of 100)
    "min_confidence":      70,    # minimum execution confidence %
    "min_rr":              2.0,   # minimum Risk:Reward ratio (to T2)
    "block_bear_regime":   True,  # no new entries in BEAR market
    "block_sideways":      False, # allow entries in SIDEWAYS (cautious sizing)

    # Position limits
    "max_positions":       12,    # maximum concurrent open positions (BULL mode)
    "max_position_pct":    10.0,  # max % of total capital per position (₹1L on ₹10L)
    "max_risk_pct":        1.0,   # max % of capital risked per trade (₹10,000 on ₹10L)
    "max_sector_pct":      25.0,  # secondary: max % of portfolio in any single sector
    "max_stocks_per_sector": 3,   # primary: max N positions in same sector (e.g. max 3 banks)
    "sideways_size_mult":  0.75,  # scale position to 75% in SIDEWAYS regime

    # Exit / winners-run rules  (Let Winners Run philosophy)
    # T1: sell 30%, move stop to entry (breakeven)
    # T2: sell 25% more, move stop to T1 level
    # Remaining 45%: trails with ATR until T3 or stop
    "partial_exit_t1":   30,      # % of position to exit at T1  (was 40)
    "partial_exit_t2":   25,      # % of position to exit at T2  (was 40)
    # remaining 45% trails → captured by check_exit_conditions T3/TRAIL logic

    "trail_after_t1":    True,    # move stop to entry after T1 hit
    "max_hold_days":     30,      # force HOLDING re-evaluation after N days
    "time_exit_days":    60,      # hard forced exit if open > 60 days (mandate)
}

# ── Market Mode Rules (regime-specific overrides) ──────────────────────────────
#
# These override PAPER_RULES values based on the current NIFTY market regime.
# NIFTY is NOT traded — it's used ONLY as a regime filter here.
#
# 🟢 BULL  : Normal buying, max 12 positions
# 🟡 SIDEWAYS : Cautious, max 6 positions, higher confidence required
# 🔴 BEAR  : No new long positions
#
REGIME_RULES: Dict[str, Dict] = {
    "BULL": {
        "max_positions":   12,
        "min_confidence":  70,
        "min_score":       85,
        "max_entries_per_day": 4,
        "size_mult":       1.0,   # full position size
        "label":           "🟢 Bull Market — Normal buying",
    },
    "SIDEWAYS": {
        "max_positions":   6,
        "min_confidence":  75,    # stricter — need higher conviction
        "min_score":       88,    # stricter — only best setups
        "max_entries_per_day": 2,
        "size_mult":       0.75,  # 75% position size (same as sideways_size_mult)
        "label":           "🟡 Sideways Market — Cautious, fewer positions",
    },
    "BEAR": {
        "max_positions":   0,     # no new long positions
        "min_confidence":  90,
        "min_score":       95,
        "max_entries_per_day": 0,
        "size_mult":       0.0,
        "label":           "🔴 Bear Market — No new buys",
    },
}

# ── TEST MODE — QA pipeline verification only ─────────────────────────────────
#
# When PAPER_TEST_MODE = True, SIDEWAYS thresholds are relaxed ONLY enough to
# allow a few qualified candidates through so the full pipeline can be tested.
#
# ⚠️  PRODUCTION RULES ARE NOT MODIFIED.
# ⚠️  This flag must be manually set False after QA is complete.
# ⚠️  Risk management (stop-loss, RR, sector limits, daily loss) is NEVER relaxed.
#
PAPER_TEST_MODE: bool = False  # set True only for QA pipeline testing

TEST_MODE_SIDEWAYS_OVERRIDES: Dict = {
    "min_score":       84,    # relaxed from 88 → 84 (QA only)
    "min_confidence":  70,    # relaxed from 75 → 70 (QA only)
    "max_positions":   10,    # relaxed from 6  → 10 (QA only)
    # size_mult, stop-loss, RR, sector limits — UNCHANGED
}


def _capital_base() -> float:
    """Configured paper capital base from settings, falling back to PAPER_CAPITAL."""
    try:
        from paper_engine import get_setting
        raw = get_setting("initial_capital")
        if raw is not None:
            return float(raw)
    except Exception:
        pass
    return float(PAPER_CAPITAL)


def is_test_mode() -> bool:
    """Return True if PAPER_TEST_MODE is active."""
    return PAPER_TEST_MODE


def get_regime_rules(regime: str) -> Dict:
    """
    Return the active rule set for the given market regime.
    Merges PAPER_RULES → DB overrides → regime overrides → test mode overrides.

    When PAPER_TEST_MODE is True and regime is SIDEWAYS, relaxed QA thresholds
    are applied on top so the full pipeline can be exercised.
    Production rules (REGIME_RULES) are never modified.
    """
    base = get_effective_rules()  # includes any DB overrides
    override = REGIME_RULES.get(regime.upper(), REGIME_RULES["BULL"])
    merged = dict(base)
    merged.update({k: v for k, v in override.items() if k in base or k in ("size_mult", "max_entries_per_day", "label")})

    # Apply QA test mode relaxations (SIDEWAYS only — other regimes unaffected)
    if PAPER_TEST_MODE and regime.upper() == "SIDEWAYS":
        for k, v in TEST_MODE_SIDEWAYS_OVERRIDES.items():
            merged[k] = v
        merged["label"] = "🧪 [TEST] " + merged.get("label", "SIDEWAYS")

    return merged


# ── Configurable Rule Overrides ────────────────────────────────────────────────
# These rules can be changed at runtime via the dashboard without editing code.
# Overridable keys: max_risk_pct, min_score, min_confidence, max_positions,
#                   max_position_pct, max_sector_pct, min_rr

_OVERRIDABLE_NUMERIC = {
    "max_risk_pct", "min_score", "min_confidence",
    "max_positions", "max_position_pct", "max_sector_pct",
    "max_stocks_per_sector", "min_rr",
}


def get_effective_rules() -> Dict:
    """
    Return PAPER_RULES merged with any DB overrides from paper_settings.

    Overrides are stored as 'rule_<key>' in paper_settings, e.g.:
        rule_max_risk_pct = "2.0"

    This allows the dashboard to change risk limits without restarting.
    """
    rules = dict(PAPER_RULES)  # start with defaults
    try:
        from paper_engine import get_setting
        for key in _OVERRIDABLE_NUMERIC:
            raw = get_setting(f"rule_{key}")
            if raw is not None:
                try:
                    rules[key] = float(raw) if "." in str(raw) else int(raw)
                except (ValueError, TypeError):
                    pass
    except Exception:
        pass
    return rules


def set_rule_override(key: str, value) -> None:
    """
    Persist a rule override to paper_settings DB.
    Call this from the dashboard settings section.
    """
    if key not in _OVERRIDABLE_NUMERIC:
        raise ValueError(f"'{key}' is not overridable. Valid keys: {sorted(_OVERRIDABLE_NUMERIC)}")
    from paper_engine import set_setting
    set_setting(f"rule_{key}", str(value))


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
    # opportunity_finder returns 'confidence_pct'; fall back to 'confidence' for compat
    confidence = opportunity.get("confidence_pct") or opportunity.get("confidence") or 0
    # opportunity_finder returns 'entry_zone_low/high'; fall back to legacy keys
    entry_high = (opportunity.get("entry_high") or opportunity.get("entry_zone_high")
                  or opportunity.get("entry") or 0)
    stop = opportunity.get("stop", 0)
    target_2 = opportunity.get("target_2", 0)
    sector = opportunity.get("sector") or opportunity.get("ind", {}).get("sector", "Unknown")

    # Use regime-aware rules — applies BULL/SIDEWAYS/BEAR overrides automatically
    rules = get_regime_rules(market_regime)

    # ── Rule 1: Score ──────────────────────────────────────────
    if score < rules["min_score"]:
        return False, f"Score {score} < min {rules['min_score']} ({market_regime} mode)"

    # ── Rule 2: Confidence ─────────────────────────────────────
    if confidence < rules["min_confidence"]:
        return False, f"Confidence {confidence}% < min {rules['min_confidence']}% ({market_regime} mode)"

    # ── Rule 3: Risk-Reward ────────────────────────────────────
    if entry_high > 0 and stop > 0 and target_2 > 0:
        risk = entry_high - stop
        reward = target_2 - entry_high
        rr = round(reward / risk, 2) if risk > 0 else 0
        if rr < rules["min_rr"]:
            return False, f"R:R {rr:.1f} < min {rules['min_rr']}"
    else:
        return False, "Invalid price levels (entry/stop/target)"

    # ── Rule 4: Market Regime ──────────────────────────────────
    # BEAR: max_positions=0 means no new entries
    if market_regime == "BEAR" and rules.get("max_positions", 0) == 0:
        return False, "Market regime is BEAR — no new long positions"

    # ── Rule 5: No duplicate position (paper + long-term holdings) ────────────
    from paper_engine import get_position_by_symbol, get_bought_today
    existing = get_position_by_symbol(sym)
    if existing:
        return False, f"Already open position in {sym} (ID {existing['id']})"

    # Check long-term holdings held outside paper system
    try:
        from notify import HOLDINGS_META
        if sym.upper() in {h.upper() for h in HOLDINGS_META}:
            return False, f"{sym} already held in long-term portfolio"
    except ImportError:
        pass

    # No double-entry on same day (idempotency — scan can run multiple times safely)
    if sym in get_bought_today():
        return False, f"{sym} already bought today — no duplicate same-day entries"

    # ── Rule 6: Max positions (regime-aware) ──────────────────────────────────
    open_positions = get_open_positions()
    regime_max = rules.get("max_positions", PAPER_RULES["max_positions"])
    if len(open_positions) >= regime_max:
        return False, f"Max positions ({regime_max}) reached for {market_regime} regime"

    # ── Rule 7: Cash available ─────────────────────────────────────────────────
    state = get_portfolio_state()
    cash = state.get("cash", 0)
    max_position_value = PAPER_CAPITAL * rules["max_position_pct"] / 100
    if cash < max_position_value * 0.5:
        return False, f"Insufficient cash ₹{cash:,.0f}"

    # ── Rule 8: Sector by stock count (primary) + % cap (secondary) ───────────
    from paper_engine import get_sector_stock_counts
    sector_counts = get_sector_stock_counts()
    sector_count = sector_counts.get(sector, 0)
    max_per_sector = int(rules.get("max_stocks_per_sector", 3))
    if sector_count >= max_per_sector:
        return False, (
            f"Sector '{sector}' already has {sector_count} stocks "
            f"(max {max_per_sector} per sector)"
        )
    sector_exp = get_sector_exposure()
    sector_pct = sector_exp.get(sector, 0)
    if sector_pct >= rules["max_sector_pct"]:
        return False, f"Sector {sector} at {sector_pct:.0f}% of capital (max {rules['max_sector_pct']}%)"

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
    # Use live market price as actual entry; fall back to entry_high from signal
    sym = opportunity.get("symbol", "")
    live_price = 0.0
    if sym:
        try:
            import signal as _signal
            import yfinance as yf

            def _timeout_handler(signum, frame):
                raise TimeoutError("yfinance fetch timed out")

            _signal.signal(_signal.SIGALRM, _timeout_handler)
            _signal.alarm(10)
            try:
                _tk = yf.Ticker(f"{sym}.NS")
                _hist = _tk.history(period="1d", interval="1m")
                if not _hist.empty:
                    live_price = float(_hist["Close"].iloc[-1])
            finally:
                _signal.alarm(0)
        except Exception:
            pass
    entry = live_price or (opportunity.get("entry_high") or opportunity.get("entry_zone_high")
                           or opportunity.get("entry") or 0)
    stop = opportunity.get("stop", 0)
    target_1 = opportunity.get("target_1", 0)
    target_2 = opportunity.get("target_2", 0)
    target_3 = opportunity.get("target_3")

    risk_per_share = entry - stop
    if risk_per_share <= 0 or entry <= 0:
        return {}

    rules = get_regime_rules(market_regime)  # regime-aware: SIDEWAYS gets 0.75 mult

    # Risk budget = max_risk_pct % of capital (default 1%, configurable)
    capital_base = _capital_base()
    risk_budget = capital_base * rules["max_risk_pct"] / 100
    # Apply regime size multiplier (BULL=1.0, SIDEWAYS=0.75, BEAR=0.0)
    size_mult = rules.get("size_mult", 1.0)
    risk_budget *= size_mult

    shares = max(1, int(risk_budget / risk_per_share))

    # Cap at max position size (default 10% of capital)
    max_position = capital_base * rules["max_position_pct"] / 100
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
    risk_pct = round(actual_risk / capital_base * 100, 2) if capital_base else 0.0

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

    rules = get_effective_rules()

    # ── Target 1 Hit: sell 30%, move stop to entry (breakeven) ────────────────
    # Philosophy: capture first target but let 70% ride for bigger gains
    if target_1 > 0 and current_price >= target_1 and not t1_hit:
        t1_exit_pct = rules.get("partial_exit_t1", 30)
        shares_exit = max(1, int(shares_open * t1_exit_pct / 100))
        pct_gain = round((current_price - entry) / entry * 100, 2)
        new_stop = entry  # breakeven stop — worst case: scratch trade
        exits.append({
            "type":      "T1",
            "reason":    (
                f"T1 hit ₹{current_price:.2f} (+{pct_gain:.1f}%). "
                f"Sell {shares_exit} shares ({t1_exit_pct}%). "
                f"Move stop to entry ₹{entry:.2f} (breakeven). "
                f"Let remaining {shares_open - shares_exit} shares run."
            ),
            "shares":    shares_exit,
            "price":     current_price,
            "new_stop":  new_stop,
            "priority":  2,
        })

    # ── Target 2 Hit: sell 25% more, trail stop to T1 ─────────────────────────
    # Philosophy: bank more profit, protect remaining 45% with trailing stop at T1
    if target_2 > 0 and current_price >= target_2 and t1_hit and not t2_hit:
        t2_exit_pct = rules.get("partial_exit_t2", 25)
        shares_exit = max(1, int(shares_open * t2_exit_pct / 100))
        pct_gain = round((current_price - entry) / entry * 100, 2)
        # Trail stop to T1 level — if price falls back to T1 we still keep the gains
        new_stop = round(target_1, 2) if target_1 > entry else entry
        exits.append({
            "type":      "T2",
            "reason":    (
                f"T2 hit ₹{current_price:.2f} (+{pct_gain:.1f}%). "
                f"Sell {shares_exit} shares ({t2_exit_pct}%). "
                f"Trail stop up to T1 ₹{new_stop:.2f}. "
                f"Remaining {shares_open - shares_exit} shares trail freely."
            ),
            "shares":    shares_exit,
            "price":     current_price,
            "new_stop":  new_stop,
            "priority":  2,
        })

    # ── Target 3 / Full trail exit ────────────────────────────────────────────
    # Remaining ~45% exits here — an exceptional trend ran all the way to T3
    if target_3 > 0 and current_price >= target_3 and t2_hit:
        pct_gain = round((current_price - entry) / entry * 100, 2)
        exits.append({
            "type":     "T3",
            "reason":   (
                f"T3 hit ₹{current_price:.2f} (+{pct_gain:.1f}%). "
                f"Full exit — trend ran as expected. Excellent trade."
            ),
            "shares":   shares_open,
            "price":    current_price,
            "priority": 2,
        })

    # ── Market Regime deterioration ────────────────────────────────────────────
    # Auto-exit only if in loss; flag as warning if in profit
    if market_regime == "BEAR" and not t1_hit:
        unrealised_pct = round((current_price - entry) / entry * 100, 2)
        if unrealised_pct <= 0:
            exits.append({
                "type":     "REGIME",
                "reason":   f"Market turned BEAR and {sym} is at {unrealised_pct:+.1f}%. Original thesis invalidated. Exit.",
                "shares":   shares_open,
                "price":    current_price,
                "priority": 1,
            })
        else:
            exits.append({
                "type":     "REGIME_WATCH",
                "reason":   f"Market turned BEAR but {sym} is +{unrealised_pct:.1f}%. Monitor closely.",
                "shares":   0,
                "price":    current_price,
                "priority": 3,
            })

    # ── Hard time exit (trading mandate: max 60 days) ─────────────────────────
    time_exit_days = int(rules.get("time_exit_days", 60))
    if hold_days >= time_exit_days:
        unrealised_pct = round((current_price - entry) / entry * 100, 2)
        exits.append({
            "type":     "TIME",
            "reason":   f"Mandate limit: held {hold_days}d (max {time_exit_days}d). {unrealised_pct:+.1f}%. Force exit.",
            "shares":   shares_open,
            "price":    current_price,
            "priority": 1,
        })

    # ── Approaching stop (early warning) ──────────────────────────────────────
    elif not exits:
        pct_to_stop = round((current_price - stop) / entry * 100, 2)
        if 0 < pct_to_stop < 1.0:
            exits.append({
                "type":     "WATCH",
                "reason":   f"Within {pct_to_stop:.1f}% of stop ₹{stop:.2f}. Watch closely.",
                "shares":   0,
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
    capital_base = _capital_base()

    for p in positions:
        sector = p.get("sector") or "Unknown"
        price = p.get("last_price") or p["entry_price"]
        value = price * p["shares_open"]
        sector_value[sector] = sector_value.get(sector, 0) + value

    return {
        sector: round(val / capital_base * 100, 1) if capital_base else 0.0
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
    capital_base = _capital_base()
    total = state.get("total_value", capital_base)

    sector_exp = get_sector_exposure()
    max_sector = max(sector_exp.values()) if sector_exp else 0
    max_sector_name = max(sector_exp, key=sector_exp.get) if sector_exp else "—"

    warnings = []
    if len(positions) >= PAPER_RULES["max_positions"]:
        warnings.append("Portfolio full — no new entries allowed")
    risk_pct_total = (total_risk / capital_base * 100) if capital_base else 0.0
    if risk_pct_total > 8:
        warnings.append(f"Total portfolio risk {risk_pct_total:.1f}% (>8%)")
    if deployed / total * 100 > 80:
        warnings.append(f"Portfolio {deployed/total*100:.0f}% deployed — low cash buffer")
    if max_sector > PAPER_RULES["max_sector_pct"]:
        warnings.append(f"{max_sector_name} sector at {max_sector:.0f}% (>{PAPER_RULES['max_sector_pct']}%)")

    heat = "COOL"
    if risk_pct_total > 6 or len(positions) > 8:
        heat = "WARM"
    if risk_pct_total > 9 or len(positions) >= PAPER_RULES["max_positions"]:
        heat = "HOT"

    return {
        "n_positions":       len(positions),
        "max_positions":     PAPER_RULES["max_positions"],
        "slots_available":   max(0, PAPER_RULES["max_positions"] - len(positions)),
        "total_risk":        round(total_risk, 0),
        "risk_pct":          round(risk_pct_total, 2),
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


# ── Holding Thesis Evaluator ───────────────────────────────────────────────────

def evaluate_holding_thesis(
    position: Dict,
    current_price: float,
    market_regime: str = "BULL",
) -> Dict:
    """
    Daily thesis re-evaluation engine.

    Instead of selling just because a position is profitable, ask:
    'Is the original thesis still valid?'

    Checks (in order of priority):
      1. Stop intact?           — is price still above stop?
      2. Regime supportive?     — is market not BEAR?
      3. Trend intact?          — price above entry (up-trend holding)
      4. Profit-taking zone?    — near T1/T2 (opportunity to bank some)
      5. Time mandate?          — within 60-day holding limit?

    Returns:
      {
        "verdict":  "HOLD" | "WATCH" | "EXIT",
        "score":    0-10,          # higher = stronger hold thesis
        "reasons":  [str],         # passing checks
        "concerns": [str],         # failing checks
        "action":   str,           # plain-English action summary
      }
    """
    if not position or current_price <= 0:
        return {"verdict": "WATCH", "score": 0, "reasons": [], "concerns": ["No data"], "action": "—"}

    sym          = position.get("symbol", "?")
    entry        = position.get("entry_price", current_price)
    stop         = position.get("stop_loss", 0)
    target_1     = position.get("target_1", 0) or 0
    target_2     = position.get("target_2", 0) or 0
    t1_hit       = bool(position.get("t1_hit"))
    score        = position.get("score") or 0
    confidence   = position.get("confidence") or 0
    atr          = position.get("atr") or 0

    from datetime import date, datetime
    entry_date   = position.get("entry_date", date.today().isoformat())
    try:
        hold_days = (date.today() - datetime.strptime(entry_date, "%Y-%m-%d").date()).days
    except Exception:
        hold_days = 0

    rules        = get_effective_rules()
    reasons      = []
    concerns     = []
    thesis_score = 0

    # ── 1. Stop intact ─────────────────────────────────────────────────────────
    if current_price > stop:
        reasons.append(f"Stop intact (price ₹{current_price:.2f} > stop ₹{stop:.2f})")
        thesis_score += 2
    else:
        concerns.append(f"STOP HIT — price ₹{current_price:.2f} ≤ stop ₹{stop:.2f}")
        # Stop hit → always EXIT
        return {
            "verdict":  "EXIT",
            "score":    0,
            "reasons":  reasons,
            "concerns": concerns,
            "action":   f"Exit immediately — stop loss ₹{stop:.2f} violated",
        }

    # ── 2. Regime supportive ───────────────────────────────────────────────────
    if market_regime == "BULL":
        reasons.append("Market regime BULL — favourable")
        thesis_score += 2
    elif market_regime == "SIDEWAYS":
        reasons.append("Market regime SIDEWAYS — neutral")
        thesis_score += 1
    else:  # BEAR
        concerns.append("Market regime BEAR — headwind against longs")
        thesis_score -= 1

    # ── 3. Position is profitable or breakeven ─────────────────────────────────
    unrealised_pct = round((current_price - entry) / entry * 100, 2) if entry > 0 else 0
    if unrealised_pct >= 3:
        reasons.append(f"Position +{unrealised_pct:.1f}% — thesis working")
        thesis_score += 2
    elif unrealised_pct >= 0:
        reasons.append(f"Position +{unrealised_pct:.1f}% — flat, watching")
        thesis_score += 1
    else:
        concerns.append(f"Position {unrealised_pct:.1f}% — in drawdown, review thesis")
        thesis_score -= 1

    # ── 4. Score still valid ───────────────────────────────────────────────────
    if score >= rules.get("min_score", 85):
        reasons.append(f"Entry score {score} still above minimum")
        thesis_score += 1
    else:
        concerns.append(f"Score {score} below current minimum {rules.get('min_score', 85)}")

    # ── 5. T1/T2 context ──────────────────────────────────────────────────────
    if t1_hit:
        reasons.append("T1 already captured — stop at breakeven, risk-free hold")
        thesis_score += 2
    elif target_1 > 0:
        pct_to_t1 = round((target_1 - current_price) / entry * 100, 2)
        if pct_to_t1 < 0:
            reasons.append(f"Near T1 — {abs(pct_to_t1):.1f}% above T1 level")
            thesis_score += 1
        else:
            reasons.append(f"T1 at ₹{target_1:.2f} ({pct_to_t1:.1f}% away)")

    # ── 6. Hold time still within mandate ─────────────────────────────────────
    time_limit = int(rules.get("time_exit_days", 60))
    if hold_days <= 20:
        reasons.append(f"Held {hold_days}d — still within typical swing window")
        thesis_score += 1
    elif hold_days <= time_limit:
        reasons.append(f"Held {hold_days}d — approaching long-hold territory")
    else:
        concerns.append(f"Held {hold_days}d — exceeds {time_limit}d mandate")
        thesis_score -= 2

    # ── Verdict ────────────────────────────────────────────────────────────────
    if thesis_score >= 6:
        verdict = "HOLD"
        action  = f"Continue holding {sym} — thesis intact ({thesis_score}/10)"
    elif thesis_score >= 3:
        verdict = "WATCH"
        action  = f"Watch {sym} — monitor daily ({thesis_score}/10)"
    else:
        verdict = "EXIT"
        action  = f"Consider exiting {sym} — thesis weakening ({thesis_score}/10)"

    # If market regime is BEAR and position not in profit → override to EXIT
    if market_regime == "BEAR" and unrealised_pct <= 0:
        verdict = "EXIT"
        action  = f"Exit {sym} — BEAR regime + no profit buffer"

    return {
        "verdict":        verdict,
        "score":          max(0, thesis_score),
        "reasons":        reasons,
        "concerns":       concerns,
        "action":         action,
        "hold_days":      hold_days,
        "unrealised_pct": unrealised_pct,
    }
