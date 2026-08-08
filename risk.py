# ─────────────────────────────────────────────────────────────
# risk.py — position sizing, stop loss, and trade target calculator
#
# Core principle: Define your RISK first. Position size follows from that.
# Never enter a trade without knowing exactly where you're wrong (stop loss).
# ─────────────────────────────────────────────────────────────


def atr_stop(entry: float, atr: float, multiplier: float = 1.5) -> float:
    """
    ATR-based stop loss for long positions.

    Stop = Entry − (ATR × multiplier)

    Why ATR? Because stops must breathe with the stock's natural volatility.
    A fixed ₹50 stop on a ₹500 stock (10% away) is too tight.
    A fixed ₹50 stop on a ₹5,000 stock (1% away) gets hit on every wiggle.
    ATR adjusts automatically.

    Typical multipliers:
        1.0 = very tight (scalps, strong breakouts)
        1.5 = standard swing stop (default)
        2.0 = wide stop (small-cap, high-volatility stocks)
        2.5 = very wide (avoid unless position sized down accordingly)
    """
    if atr is None or atr <= 0:
        raise ValueError(f"atr_stop called with invalid atr={atr!r} for entry={entry}")
    stop = entry - (atr * multiplier)
    return round(stop, 2)


def support_stop(entry: float, recent_low: float, buffer_pct: float = 0.005) -> float:
    """
    Support-based stop: just below a recent swing low.
    Buffer = 0.5% below the support level (avoids getting swept by minor noise).

    Use this when the chart shows a clear support level.
    """
    return round(recent_low * (1 - buffer_pct), 2)


def entry_zone(price: float, atr: float, ema21: float = None) -> tuple:
    """
    Suggested buy zone for a swing trade entry.

    Zone Low  = max(EMA21, price - 0.5×ATR) — the natural pullback/support level
    Zone High = price + 0.25×ATR             — slight breakout confirmation

    Place a buy-limit order anywhere inside this range.
    If price gaps past zone_high before you enter, skip — risk/reward has
    deteriorated and you would be chasing a breakout.

    Returns (zone_low, zone_high)
    """
    zone_high    = round(price + 0.25 * atr, 2)
    default_low  = price - 0.5 * atr
    # Use EMA21 as zone_low only if it sits between default_low and price (tighter support)
    if ema21 and default_low < ema21 < price:
        zone_low = round(ema21, 2)
    else:
        zone_low = round(default_low, 2)
    return zone_low, zone_high


def calculate_trade(
    entry:        float,
    stop:         float,
    capital:      float,
    risk_pct:     float,
    rr_t1:        float = 1.5,
    rr_t2:        float = 2.5,
    rr_t3:        float = 4.0,
    exit_pct_t1:  int   = 40,
    exit_pct_t2:  int   = 40,
    exit_pct_t3:  int   = 20,
) -> dict:
    """
    Full trade setup calculator with partial-exit plan.

    Given entry price and stop, computes:
    - How many shares to buy (so your loss = 1% of capital if stop is hit)
    - Targets at 1.5R, 2.5R, 4R
    - Partial exit shares at each target (40% / 40% / trail 20%)
    - Profit at each partial exit level
    - Position value (what % of total capital you're deploying)

    Returns complete dict, or {} if stop >= entry (invalid).
    """
    if capital is None or capital <= 0:
        return {}
    risk_per_share = entry - stop
    if risk_per_share <= 0:
        return {}

    risk_amount  = capital * risk_pct / 100
    shares       = max(1, int(risk_amount / risk_per_share))
    position_val = shares * entry
    actual_risk  = shares * risk_per_share

    r = risk_per_share

    t1 = round(entry + rr_t1 * r, 2)
    t2 = round(entry + rr_t2 * r, 2)
    t3 = round(entry + rr_t3 * r, 2)

    # Partial exit share counts (floor division; remainder goes to trailing tranche)
    shares_t1 = max(1, int(shares * exit_pct_t1 / 100))
    shares_t2 = int(shares * exit_pct_t2 / 100)
    shares_t3 = max(0, shares - shares_t1 - shares_t2)

    p1 = round(shares_t1 * (t1 - entry), 0)
    p2 = round(shares_t2 * (t2 - entry), 0)
    p3 = round(shares_t3 * (t3 - entry), 0) if shares_t3 > 0 else 0

    return {
        'entry':           round(entry, 2),
        'stop_loss':       round(stop, 2),
        'risk_per_share':  round(risk_per_share, 2),
        'shares':          shares,
        'position_value':  round(position_val, 0),
        'risk_amount':     round(actual_risk, 0),
        'capital_pct':     round(position_val / capital * 100, 1),

        # Targets
        'target_1':  t1,
        'target_2':  t2,
        'target_3':  t3,

        # Partial exit plan
        'exit_pct_t1':    exit_pct_t1,
        'exit_pct_t2':    exit_pct_t2,
        'exit_pct_t3':    exit_pct_t3,
        'exit_shares_t1': shares_t1,
        'exit_shares_t2': shares_t2,
        'exit_shares_t3': shares_t3,

        # Profit at each partial exit (NOT full-position — reflects the tranche exited)
        'profit_t1': p1,
        'profit_t2': p2,
        'profit_t3': p3,
        'total_max_profit': p1 + p2 + p3,

        # Strings for display
        'rr_label_1': f'{rr_t1}:1',
        'rr_label_2': f'{rr_t2}:1',
        'rr_label_3': f'{rr_t3}:1',
    }


def portfolio_risk_check(positions: list, capital: float) -> dict:
    """
    Portfolio-level risk check across all open positions.

    Returns:
        total_deployed: How much capital is tied up
        total_risk:     Maximum loss if ALL stops are hit simultaneously
        positions_used: Count of open positions
        warnings:       List of risk warnings
    """
    total_deployed = sum(p.get('position_value', 0) for p in positions)
    total_risk     = sum(p.get('risk_amount', 0)    for p in positions)
    n              = len(positions)
    warnings       = []

    if not capital or capital <= 0:
        return {
            'total_deployed': round(total_deployed, 0),
            'total_risk':     round(total_risk, 0),
            'deployed_pct':   0.0,
            'risk_pct':       0.0,
            'n_positions':    n,
            'warnings':       ['Capital is zero — cannot compute risk percentages'],
        }

    deployed_pct = total_deployed / capital * 100
    risk_pct     = total_risk / capital * 100

    if n > 5:
        warnings.append(f"TOO MANY POSITIONS ({n}) — max 5 concurrent swing trades")
    if deployed_pct > 80:
        warnings.append(f"HIGH DEPLOYMENT ({deployed_pct:.1f}% of capital) — keep 20%+ cash buffer")
    if risk_pct > 5:
        warnings.append(f"TOTAL RISK {risk_pct:.1f}% — if all stops hit you lose ₹{total_risk:,.0f}")

    return {
        'total_deployed': round(total_deployed, 0),
        'total_risk':     round(total_risk, 0),
        'deployed_pct':   round(deployed_pct, 1),
        'risk_pct':       round(risk_pct, 1),
        'n_positions':    n,
        'warnings':       warnings,
    }


# ── Phase B: Conviction-tier position sizing ─────────────────────────────────
# HIGH conviction (score ≥ 85): full 1% risk
# MEDIUM conviction (score 70–84): 0.75% risk
# LOW conviction (score < 70): 0.5% risk
# Sizes are applied to risk_pct before calling calculate_trade().

CONVICTION_TIERS = {
    "HIGH":   {"min_score": 85, "risk_pct_multiplier": 1.0,  "label": "Full size"},
    "MEDIUM": {"min_score": 70, "risk_pct_multiplier": 0.75, "label": "¾ size"},
    "LOW":    {"min_score":  0, "risk_pct_multiplier": 0.5,  "label": "½ size"},
}


def get_conviction_tier(score):
    """Return tier name ('HIGH'|'MEDIUM'|'LOW') for a given opportunity score."""
    score = int(score or 0)
    if score >= CONVICTION_TIERS["HIGH"]["min_score"]:
        return "HIGH"
    if score >= CONVICTION_TIERS["MEDIUM"]["min_score"]:
        return "MEDIUM"
    return "LOW"


def adjusted_risk_pct(score, base_risk_pct=None):
    """
    Return risk_pct adjusted for conviction tier.

    Uses config.RISK_PER_TRADE_PCT as base if base_risk_pct not supplied.
    """
    if base_risk_pct is None:
        try:
            from config import RISK_PER_TRADE_PCT
            base_risk_pct = RISK_PER_TRADE_PCT
        except ImportError:
            base_risk_pct = 1.0
    tier = get_conviction_tier(score)
    multiplier = CONVICTION_TIERS[tier]["risk_pct_multiplier"]
    return round(base_risk_pct * multiplier, 4)
