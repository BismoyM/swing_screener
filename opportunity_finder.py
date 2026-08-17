#!/usr/bin/env python3
"""
opportunity_finder.py — Top 3 Swing Opportunities

Scans WATCHLIST (from config.py SECTOR_MAP) and scores each stock on:
    EMA alignment    25 pts  (price > EMA21 > EMA50; partial 12 pts)
    RSI zone         20 pts  (plateau 50-65; partial 45-50 for first pullbacks)
    Volume           20 pts  (logarithmic on 3-day avg ratio; saturates at 3×)
    ADX              20 pts  (logarithmic; inflects at 25, saturates at 40)
    RS vs Nifty      15 pts  (bounded linear: 0 at −2%, 15 at +6% outperformance)
    ─────────────────────────
    Max              100 pts

Minimum score to qualify: 60.

Returns top 3 with entry zone, stop, T1, T2, R:R, expected holding days,
confidence %, and a plain-language WHY narrative.

Run standalone: python3 opportunity_finder.py
Imported by:    morning_brief.py
"""

import math
import json
import os
import yfinance as yf
import pandas as pd
from config import WATCHLIST
from technical import add_stochastic
from patterns import detect_patterns


def _get_sector(symbol):
    """Return sector name for a symbol from SECTOR_MAP, or 'Other'."""
    from config import SECTOR_MAP
    for sector, symbols in SECTOR_MAP.items():
        if symbol in symbols:
            return sector
    return "Other"


# ── Company name lookup (built from EQUITY_L.csv, no API calls) ───────────────
_NAMES_PATH = os.path.join(os.path.dirname(__file__), "symbol_names.json")
try:
    with open(_NAMES_PATH) as _f:
        SYMBOL_NAMES: dict = json.load(_f)
except Exception:
    SYMBOL_NAMES = {}


# UNIVERSE is driven by WATCHLIST (auto-generated from SECTOR_MAP in config.py).
# Add stocks to SECTOR_MAP there — no other list to maintain.
UNIVERSE = list(dict.fromkeys(WATCHLIST))  # preserve order, deduplicate

MIN_SCORE        = 40
ATR_MULTIPLIER   = 1.5   # stop = entry - 1.5×ATR
T1_RR            = 1.5   # T1 at 1.5R
T2_RR            = 2.5   # T2 at 2.5R


__all__ = [
    'get_top_opportunities',
    'score_single',
    'print_opportunities_panel',
    'UNIVERSE',
    'MIN_SCORE',
]


# ─────────────────────────────────────────────────────────────
# SCORING
# ─────────────────────────────────────────────────────────────

def _compute_indicators(df, nifty_ret_1m=0.0):
    """
    Compute all indicators, pattern flags and support/resistance levels for
    a single stock. Returns an indicator dict, or None on insufficient data.

    This is the pure data layer — it does NOT compute the composite score
    (see _compute_score) and does NOT mutate the input DataFrame beyond the
    stochastic columns added by technical.add_stochastic.
    """
    if df is None or len(df) < 50:
        return None

    close = df['Close'].dropna()
    high  = df['High'].dropna()
    low   = df['Low'].dropna()
    vol   = df['Volume'].dropna()

    if len(close) < 50:
        return None

    price  = float(close.iloc[-1])
    ema21_series = close.ewm(span=21, adjust=False).mean()
    ema21  = float(ema21_series.iloc[-1])
    ema50  = float(close.ewm(span=50, adjust=False).mean().iloc[-1])
    ema200 = float(close.ewm(span=200, adjust=False).mean().iloc[-1]) if len(close) >= 200 else None

    # RSI(14)
    delta = close.diff()
    gain  = delta.clip(lower=0).rolling(14).mean()
    loss  = (-delta.clip(upper=0)).rolling(14).mean()
    rsi   = float((100 - 100 / (1 + gain / loss)).iloc[-1])

    # ADX (simplified — use range of DI calculation)
    hi_shift  = high.shift(1)
    lo_shift  = low.shift(1)
    cl_shift  = close.shift(1)

    up_move   = high - hi_shift
    dn_move   = lo_shift - low

    plus_dm   = up_move.clip(lower=0).where(up_move > dn_move, 0)
    minus_dm  = dn_move.clip(lower=0).where(dn_move > up_move, 0)

    tr = pd.concat([
        high - low,
        (high - cl_shift).abs(),
        (low  - cl_shift).abs(),
    ], axis=1).max(axis=1)

    atr14     = tr.rolling(14).mean()
    plus_di   = (plus_dm.rolling(14).mean()  / atr14).fillna(0) * 100
    minus_di  = (minus_dm.rolling(14).mean() / atr14).fillna(0) * 100
    dx        = ((plus_di - minus_di).abs() / (plus_di + minus_di + 1e-9)) * 100
    adx       = float(dx.rolling(14).mean().iloc[-1])

    # Volume — 3-day trailing average smooths single-session spikes (earnings, FII events)
    avg_vol   = float(vol.tail(20).mean())
    vol_3d    = float(vol.tail(3).mean())
    vol_ratio = vol_3d / avg_vol if avg_vol > 0 else 0.0

    # 1-month RS vs Nifty
    ret_1m = (price / float(close.iloc[-21]) - 1) * 100 if len(close) >= 21 else 0.0
    rs_pos = ret_1m > nifty_ret_1m

    # ATR
    atr_val = float(atr14.iloc[-1])

    # Slow Stochastic %K(14,3) and %D(14,3) — shared implementation in technical.py
    stoch_df = add_stochastic(df.copy(), k_period=14, smooth_k=3, smooth_d=3)
    slow_k  = stoch_df['Stoch_K']
    slow_d  = stoch_df['Stoch_D']
    stoch_k = float(slow_k.iloc[-1])
    stoch_d = float(slow_d.iloc[-1])

    # ── Pattern detection ──────────────────────────────────────────
    patterns = []

    # Ascending Triangle: 4 consecutive rising daily lows + %K > %D (matches Chartink)
    if len(low) >= 4:
        recent_lows = [float(low.iloc[-(i + 1)]) for i in range(5)]  # newest first
        rising_lows = all(recent_lows[i] > recent_lows[i + 1] for i in range(3))
        if rising_lows and stoch_k > stoch_d:
            patterns.append('Ascending Triangle')

    # Stoch Crossover: %K crossed above %D last bar
    stoch_k_prev = float(slow_k.iloc[-2]) if len(slow_k.dropna()) >= 2 else stoch_k
    stoch_d_prev = float(slow_d.iloc[-2]) if len(slow_d.dropna()) >= 2 else stoch_d
    if stoch_k > stoch_d and stoch_k_prev <= stoch_d_prev:
        if 'Ascending Triangle' not in patterns:
            patterns.append('Stoch Crossover')

    above_ema = close > ema21_series
    streak = 0
    for i in range(len(above_ema) - 1, -1, -1):
        if above_ema.iloc[i]:
            streak += 1
        else:
            break
    days_breakout = streak if 0 < streak < len(above_ema) else None

    # Levels
    resistance = float(high.tail(20).max())
    support    = max(ema21, float(low.tail(10).min()))

    # ── Candlestick patterns (display only — never added to score) ──
    candlestick_patterns = detect_patterns(df)

    ind = {
        'price':      price,
        'ema21':      ema21,
        'ema50':      ema50,
        'ema200':     ema200,   # BUG-8 fix: computed above (None if < 200 days)
        'rsi':        rsi,
        'adx':        adx,
        'vol_ratio':  vol_ratio,
        'ret_1m':     ret_1m,
        'nifty_ret_1m': nifty_ret_1m,
        'rs_pos':     rs_pos,
        'atr':        atr_val,
        'resistance': resistance,
        'support':    support,
        'resistance_50d': float(high.tail(50).max()) if len(high) >= 50 else float(resistance * 1.08),
        'swing_low_10':   float(low.tail(10).min()),
        'close_30d':   [round(float(v), 2) for v in close.tail(30).values],
        'close_30d_dates': [str(d.date()) for d in close.tail(30).index],
        'days_since_breakout': days_breakout,
        'patterns':    patterns,
        'candlestick_patterns': candlestick_patterns,
        'stoch_k':     round(stoch_k, 1),
        'stoch_d':     round(stoch_d, 1),
        # BUG-9 fix: last completed OHLCV candle
        'open':        float(df['Open'].iloc[-1])   if not df['Open'].empty   else None,
        'high':        float(df['High'].iloc[-1])   if not df['High'].empty   else None,
        'low':         float(df['Low'].iloc[-1])    if not df['Low'].empty    else None,
        'close_val':   price,   # alias — 'close' key reserved for series above
        'volume':      (int(df['Volume'].iloc[-1]) if not df['Volume'].empty and pd.notna(df['Volume'].iloc[-1]) else None),
        # BUG-10 fix: date of last candle
        'data_timestamp': str(close.index[-1].date()) if len(close) > 0 else None,

        # IPO age metadata — derived from first available candle in the 80d window.
        # If the stock listed within the last 80 days, first_candle_date > (today - 80d),
        # giving a reliable lower-bound for ipo_age_days.
        # For established stocks the first candle is simply the start of the 80d window,
        # so ipo_age_days will be ≥80 — bucket them as ">90d (established)".
        'listing_date':   str(close.index[0].date()) if len(close) > 0 else None,
        'ipo_age_days':   (close.index[-1] - close.index[0]).days if len(close) > 0 else None,
    }
    return ind


def _compute_score(ind):
    """
    Compute the composite 100-point screener score from a raw indicator dict.

    Returns (score:int, component_scores:dict). Pattern quality — chart or
    candlestick — is NEVER added to the score (display only).
    """
    price     = ind['price']
    ema21     = ind['ema21']
    ema50     = ind['ema50']
    rsi       = ind['rsi']
    vol_ratio = ind['vol_ratio']
    adx       = ind['adx']
    ret_1m    = ind['ret_1m']
    nifty_ret_1m = ind.get('nifty_ret_1m', 0.0)

    # ── Scoring (float accumulator; single round at end) ──
    score = 0.0

    # 1. EMA alignment (25 pts)
    ema_score = 0.0
    if price > ema21 and ema21 > ema50:
        ema_score = 25.0
    elif price > ema21:
        ema_score = 12.0
    score += ema_score

    # 2. RSI zone (20 pts)
    rsi_score = 0.0
    if 50 <= rsi <= 65:
        rsi_score = 20.0
    elif 45 <= rsi < 50:
        rsi_score = 10 + 10 * (rsi - 45) / 5
    elif 65 < rsi <= 72:
        rsi_score = 20 * (72 - rsi) / 7
    score += rsi_score

    # 3. Volume (20 pts)
    vol_score = 0.0
    if vol_ratio > 1.0:
        vol_score = 20 * min(1.0, math.log(vol_ratio) / math.log(3.0))
    score += vol_score

    # 4. ADX (20 pts)
    adx_score = 0.0
    if adx > 15:
        adx_score = 20 * min(1.0, math.log(adx / 15) / math.log(40 / 15))
    score += adx_score

    # 5. Relative Strength (15 pts)
    outperf = ret_1m - nifty_ret_1m
    rs_score = 15 * min(1.0, max(0.0, (outperf + 2) / 8))
    score += rs_score

    component_scores = {
        'score_ema': round(ema_score),
        'score_rsi': round(rsi_score),
        'score_vol': round(vol_score),
        'score_adx': round(adx_score),
        'score_rs':  round(rs_score),
    }
    return round(score), component_scores


def _score_stock(df, nifty_ret_1m=0.0):
    """
    Thin orchestrator: compute indicators, then score them.
    Returns (score, indicator_dict) or (0, None) on failure.
    """
    ind = _compute_indicators(df, nifty_ret_1m)
    if ind is None:
        return 0, None
    score, component_scores = _compute_score(ind)
    ind.update(component_scores)
    return score, ind



def _setup_type(ind):
    """Infer setup type from indicators."""
    price     = ind['price']
    ema21     = ind['ema21']
    resistance = ind['resistance']
    pct_to_res = (resistance / price - 1) * 100

    if ind['rsi'] < 55 and (price / ema21 - 1) * 100 < 3:
        return "First Pullback to EMA21"
    if pct_to_res < 2 and ind['adx'] > 25:
        return "Breakout Watch (near resistance)"
    if ind['rsi'] < 58 and ind['adx'] > 30:
        return "Trend Continuation (strong ADX)"
    return "Momentum Swing"


def _compute_levels(ind):
    """
    Target engine — targets from nearest technical resistance levels.

    Entry: ATR-adapted pullback zone around EMA21
    Stop:  Technical invalidation below EMA21 / swing low (1–4×ATR band)
    T1:    Nearest resistance above entry (20-day high) or 2×ATR
    T2:    Measured move (4R) or 50-day high (whichever is closer & within 30%)
    T3:    Only if Fibonacci 1.618 gives ≥ 5R — skip otherwise
    """
    price        = ind['price']
    atr          = ind['atr']
    ema21        = ind['ema21']
    res_20d      = ind.get('resistance', price * 1.03)
    res_50d      = ind.get('resistance_50d', res_20d * 1.08)
    swing_low_10 = ind.get('swing_low_10', ind.get('support', ema21 - 1.5 * atr))

    # ── Entry Zone ────────────────────────────────────────────────────
    entry_low  = round(max(ema21 - 0.5 * atr, min(price, ema21) * 0.995), 2)
    entry_high = round(min(price * 1.005, ema21 + 0.8 * atr), 2)
    if entry_low >= entry_high:
        entry_high = round(entry_low * 1.01, 2)

    # ── Stop Loss — technical invalidation ────────────────────────────
    stop_ema   = round(ema21 - 1.2 * atr, 2)
    stop_swing = round(swing_low_10 * 0.995, 2)
    stop       = max(stop_ema, stop_swing)
    # Sanity: at least 1×ATR below entry (avoid noise stops)
    if entry_low - stop < atr:
        stop = round(entry_low - atr, 2)
    # Sanity: no more than 4×ATR (excessive risk)
    if entry_low - stop > 4 * atr:
        stop = round(entry_low - 4 * atr, 2)

    risk_per_unit = max(entry_low - stop, 0.01)

    # ── T1: Nearest resistance above entry ───────────────────────────
    rr_20d = (res_20d - entry_low) / risk_per_unit if risk_per_unit > 0 else 0.0
    if res_20d > entry_high and 1.5 <= rr_20d <= 5.0:
        t1 = round(res_20d, 2)
    elif rr_20d < 1.5:
        t1 = round(entry_low + 2.5 * risk_per_unit, 2)
    else:
        t1 = round(entry_low + 2.5 * risk_per_unit, 2)
    t1 = max(t1, round(entry_low * 1.03, 2))    # at least 3% upside

    # ── T2: 4R measured move or 50-day high ──────────────────────────
    t2_projection = round(entry_low + 4.0 * risk_per_unit, 2)
    if res_50d > t1 * 1.03 and res_50d <= entry_low * 1.30:
        t2 = round(res_50d, 2)
        if t2 <= t1:
            t2 = t2_projection
    else:
        t2 = t2_projection
    t2 = max(t2, round(t1 * 1.03, 2))

    # ── T3: Fibonacci 1.618 — only if ≥ 5R (meaningful level) ───────
    swing_range = t1 - entry_low
    t3_fib = round(entry_low + swing_range * 1.618, 2)
    rr_t3_check = (t3_fib - entry_low) / risk_per_unit if risk_per_unit > 0 else 0
    t3 = t3_fib if rr_t3_check >= 5.0 else None

    # ── R:R Ratios ────────────────────────────────────────────────────
    rr_t1 = round((t1 - entry_low) / risk_per_unit, 1) if risk_per_unit > 0 else 0.0
    rr_t2 = round((t2 - entry_low) / risk_per_unit, 1) if risk_per_unit > 0 else 0.0
    rr_t3 = round((t3 - entry_low) / risk_per_unit, 1) if (t3 and risk_per_unit > 0) else None

    # ── Holding Period ────────────────────────────────────────────────
    adx_val = ind['adx']
    if adx_val > 45:
        exp_days = "3-7 days (very strong trend)"
    elif adx_val > 35:
        exp_days = "5-12 days (strong trend)"
    elif adx_val > 25:
        exp_days = "10-18 days (moderate trend)"
    else:
        exp_days = "15-25 days (early trend)"

    return {
        'entry_low':        entry_low,
        'entry_high':       entry_high,
        'stop':             stop,
        'risk_per_unit':    round(risk_per_unit, 2),
        'target_1':         t1,
        'target_2':         t2,
        'target_3':         t3,
        'rr_ratio':         rr_t2,
        'rr_t1':            rr_t1,
        'rr_t2':            rr_t2,
        'rr_t3':            rr_t3,
        'expected_holding': exp_days,
    }


def _confidence_pct(ind, levels):
    """
    Execution-quality confidence — answers: can this setup be traded TODAY?

    Five continuous factors, weighted by importance (total 100, capped at 90):
    1. Price vs entry zone   0–30  smooth decay from zone centre outward
    2. RR to T2              0–25  linear: 0 at RR=1.0 → 25 at RR=2.5+
    3. EMA21 extension       0–20  linear: 20 at 0% → 0 at 7%+
    4. Volume confirmation   0–15  continuous: saturates at 2.5×
    5. Stop quality          0–10  inverse of stop width; 0 at 8%+
    """
    price    = ind['price']
    ema21    = ind['ema21']
    vol      = ind['vol_ratio']
    entry_lo = levels['entry_low']
    entry_hi = levels['entry_high']
    stop     = levels['stop']
    rr_t2    = levels['rr_t2']

    # 1. Price vs entry zone (0–30): smooth decay from zone centre
    zone_mid  = (entry_lo + entry_hi) / 2
    zone_half = max((entry_hi - entry_lo) / 2, 0.01)
    dist = abs(price - zone_mid) / zone_half   # 0=centre, 1=edge, >1=outside
    zone_c = (15 + 15 * (1 - dist)) if dist <= 1.0 else max(0.0, 15 * (2 - dist))

    # 2. RR to T2 (0–25): linear, 0 at RR=1.0 → 25 at RR=2.5+
    rr_c = min(25.0, max(0.0, (rr_t2 - 1.0) / 1.5 * 25))

    # 3. EMA21 extension (0–20): 20 at 0% → 0 at 7%+
    ext_pct = (price / ema21 - 1) * 100 if ema21 > 0 else 0.0
    ema_c   = max(0.0, 20 * (1 - ext_pct / 7.0))

    # 4. Volume (0–15): continuous, saturates at 2.5×
    vol_c = min(15.0, (vol / 2.5) * 15)

    # 5. Stop quality (0–10): tighter is better; 0 when stop >8% below entry
    stop_pct = (entry_lo - stop) / entry_lo * 100 if entry_lo > 0 else 8.0
    stop_c   = max(0.0, 10 * (1 - stop_pct / 8.0))

    return min(90, round(zone_c + rr_c + ema_c + vol_c + stop_c))


def _why_narrative(symbol, score, ind, levels, setup_type):
    """Natural-language explanation mentioning specific price levels."""
    rsi    = ind['rsi']
    adx    = ind['adx']
    vol    = ind['vol_ratio']
    ema21  = ind['ema21']
    rs_pos = ind.get('rs_pos', False)
    ret_1m = ind['ret_1m']
    t1     = levels['target_1']
    t2     = levels['target_2']
    stop   = levels['stop']

    if adx > 40:
        trend_desc = f"ADX {adx:.0f} signals a very strong, established trend"
    elif adx > 30:
        trend_desc = f"ADX {adx:.0f} confirms a healthy trend"
    elif adx > 20:
        trend_desc = f"ADX {adx:.0f} shows a developing trend"
    else:
        trend_desc = f"ADX {adx:.0f} indicates an early-stage move — confirmation needed"

    price_vs_ema = (ind['price'] / ema21 - 1) * 100
    if abs(price_vs_ema) <= 2:
        entry_desc = f"Price is sitting inside the ideal EMA21 pullback zone with {trend_desc}"
    elif price_vs_ema > 2:
        entry_desc = f"Price is {price_vs_ema:.1f}% above EMA21 ₹{ema21:.0f} with {trend_desc}"
    else:
        entry_desc = f"Price is testing EMA21 ₹{ema21:.0f} — {trend_desc}"

    if 50 <= rsi <= 65:
        rsi_desc = f"RSI {rsi:.0f} leaves room for continuation"
    elif rsi > 65:
        rsi_desc = f"RSI {rsi:.0f} is elevated — momentum strong but watch for pullback"
    else:
        rsi_desc = f"RSI {rsi:.0f} is recovering — early momentum building"

    if vol >= 2.0:
        vol_desc = f"volume at {vol:.1f}× average signals institutional participation"
    elif vol >= 1.5:
        vol_desc = f"volume at {vol:.1f}× average confirms the move"
    else:
        vol_desc = f"volume at {vol:.1f}× average — watch for expansion on breakout"

    target_desc = f"First resistance near ₹{t1:.0f}"
    if t2 > t1:
        target_desc += f", followed by ₹{t2:.0f} where previous supply exists"

    if rs_pos:
        rs_desc = f"{symbol} is outperforming Nifty by {abs(ret_1m):.1f}% this month — sector momentum is positive."
    else:
        rs_desc = f"{symbol} is trailing Nifty this month — sector headwinds may limit the upside."

    parts = [
        f"{entry_desc}.",
        f"{rsi_desc} while {vol_desc}.",
        f"{target_desc}.",
        f"Risk remains limited below EMA21 at ₹{stop:.0f}.",
        rs_desc,
    ]
    return "  ".join(parts)


def _why_fail(ind, levels):
    """Build 1-2 plain-language failure-risk bullets."""
    risks = []

    if ind['rsi'] > 62:
        risks.append(f"RSI {ind['rsi']:.0f} is elevated — any Nifty weakness could trigger a sharp pullback.")

    if ind['adx'] < 25:
        risks.append(f"ADX {ind['adx']:.0f} is weak; trend not confirmed — risk of a false breakout.")

    if ind['vol_ratio'] < 1.3:
        risks.append(f"Volume only {ind['vol_ratio']:.1f}× average — move lacks conviction, smart money may be absent.")

    stop_dist_pct = ((levels['entry_low'] - levels['stop']) / levels['entry_low']) * 100
    if stop_dist_pct < 2.5:
        risks.append(f"Stop is tight at {stop_dist_pct:.1f}% — intraday noise can stop you out before the move begins.")

    if levels['rr_ratio'] < 2.0:
        risks.append(f"R:R of {levels['rr_ratio']:.1f}:1 is marginal — wait for a better entry if price dips into lower zone.")

    if not ind['rs_pos']:
        risks.append("Stock is underperforming Nifty this month — sector rotation could weigh on the move.")

    # Always include a macro tail-risk bullet
    risks.append("If Nifty breaks key support, sector stocks tend to sell off in sympathy regardless of setup.")

    return risks[:2]


def _risk_level(ind, levels):
    """Return 'Low' / 'Medium' / 'High' based on ATR%, EMA distance, stop width."""
    price = ind['price']
    ema21 = ind['ema21']
    atr = ind['atr']
    entry_lo = levels.get('entry_low', price)

    atr_pct = (atr / price * 100) if price > 0 else 3.0
    ema_dist = abs(price / ema21 - 1) * 100 if ema21 > 0 else 5.0
    stop_pct = ((entry_lo - levels['stop']) / entry_lo * 100) if entry_lo > 0 else 3.0

    risk_pts = 0
    if atr_pct > 2.5:
        risk_pts += 1
    if atr_pct > 4.0:
        risk_pts += 1
    if ema_dist > 5.0:
        risk_pts += 1
    if stop_pct > 5.0:
        risk_pts += 1

    if risk_pts >= 3:
        return "High"
    if risk_pts >= 1:
        return "Medium"
    return "Low"


# ─────────────────────────────────────────────────────────────
# PUBLIC API
# ─────────────────────────────────────────────────────────────

def score_single(df, nifty_ret_1m=0.0):
    """Score one stock DataFrame. Returns (score, ind, levels, setup_type) or None."""
    score, ind = _score_stock(df, nifty_ret_1m)
    if ind is None:
        return None
    return score, ind, _compute_levels(ind), _setup_type(ind)


def get_top_opportunities(n=None, exclude_symbols=None):
    """
    Scan UNIVERSE, score each stock, return qualifying dicts sorted by score.

    n: max results to return; None = return all qualifying setups.
    exclude_symbols: list of symbols already in the journal (avoid doubling up).

    Each result dict:
        symbol, score, setup_type, entry_zone (low/high), stop,
        target_1, target_2, rr_ratio, expected_holding_days, confidence_pct,
        why_narrative (list of bullet strings), why_fail (list of risk strings),
        position_size (shares), position_value (₹ deployed)
    """
    exclude    = set(s.upper() for s in (exclude_symbols or []))
    candidates = [s for s in UNIVERSE if s.upper() not in exclude]

    # Batch fetch Nifty for RS calculation + regime classification
    market_regime = 'UNKNOWN'
    try:
        try:
            from market_data import get_candles as _md_get_candles
            nifty_df = _md_get_candles('^NSEI', interval='1d', days=320)
            if nifty_df is None or nifty_df.empty:
                nifty_df = yf.Ticker('^NSEI').history(period='300d')
        except Exception:
            nifty_df  = yf.Ticker('^NSEI').history(period='300d')
        nifty_ret = float(nifty_df['Close'].iloc[-1] / nifty_df['Close'].iloc[-21] - 1) * 100 if len(nifty_df) >= 21 else 0.0

        # Simple BULL/SIDEWAYS/BEAR from EMA200 + EMA21 + RSI
        if len(nifty_df) >= 200:
            nc    = nifty_df['Close']
            ne200 = float(nc.ewm(span=200, adjust=False).mean().iloc[-1])
            ne21  = float(nc.ewm(span=21,  adjust=False).mean().iloc[-1])
            ne50  = float(nc.ewm(span=50,  adjust=False).mean().iloc[-1])
            np_   = float(nc.iloc[-1])
            nd    = nc.diff()
            nr    = float((100 - 100 / (1 + nd.clip(lower=0).rolling(14).mean() /
                          (-nd.clip(upper=0)).rolling(14).mean())).iloc[-1])
            bull  = sum([np_ > ne200, np_ > ne21, ne21 > ne50, nr > 55])
            bear  = sum([np_ < ne200, np_ < ne21, ne21 < ne50, nr < 45])
            market_regime = 'BULL' if bull >= 3 else ('BEAR' if bear >= 3 else 'SIDEWAYS')
    except Exception:
        nifty_ret = 0.0

    # Batch OHLCV: Angel One first → yfinance fallback
    try:
        from market_data import get_ohlcv_bulk as _of_bulk
        batch_data = _of_bulk(candidates, days=90, interval='1d')
    except Exception:
        batch_data = {}

    # yfinance fallback for any missing symbols
    missing_candidates = [s for s in candidates if s not in batch_data]
    raw = None
    if missing_candidates:
        tickers = [f"{s}.NS" for s in missing_candidates]
        try:
            raw = yf.download(
                tickers,
                period="80d",
                group_by='ticker',
                auto_adjust=True,
                progress=False,
                threads=True,
            )
        except Exception:
            raw = None

    scored = []

    for symbol in candidates:
        ticker = f"{symbol}.NS"
        df = batch_data.get(symbol)

        if df is None and raw is not None:
            try:
                if len(missing_candidates) == 1:
                    df = raw
                else:
                    df = raw[ticker] if ticker in raw else None
                if df is not None and df.empty:
                    df = None
            except Exception:
                df = None

        if df is None:
            try:
                df = yf.Ticker(ticker).history(period='80d')
                if df.empty:
                    df = None
            except Exception:
                df = None

        try:
            score, ind = _score_stock(df, nifty_ret)
        except Exception as exc:
            # Partial/stale data (e.g. yfinance rate-limited → a cached frame
            # missing its 'Close' column) must skip this one symbol rather than
            # aborting the entire scan — which previously crashed the whole
            # morning brief. Scoring math for valid symbols is unchanged.
            print(f"[opportunity_finder] skipping {symbol}: scoring failed on "
                  f"partial data ({type(exc).__name__}: {exc})")
            continue

        if score < MIN_SCORE or ind is None:
            continue

        setup    = _setup_type(ind)
        levels   = _compute_levels(ind)
        conf_pct = _confidence_pct(ind, levels)
        why_bullets  = _why_narrative(symbol, score, ind, levels, setup).split("  ")
        fail_bullets = _why_fail(ind, levels)

        risk_per_unit = levels['risk_per_unit']
        shares = max(1, int(3000 / risk_per_unit))
        max_shares = max(1, int(120_000 / max(levels['entry_low'], 0.01)))
        shares = min(shares, max_shares)
        pos_value = round(shares * levels['entry_low'], 0)

        scored.append({
            'symbol':                symbol,
            'score':                 score,
            'setup_type':            setup,
            'entry_zone_low':        levels['entry_low'],
            'entry_zone_high':       levels['entry_high'],
            'stop':                  levels['stop'],
            'risk_per_unit':         risk_per_unit,
            'target_1':              levels['target_1'],
            'target_2':              levels['target_2'],
            'target_3':              levels['target_3'],
            'rr_ratio':              levels['rr_ratio'],
            'rr_t1':                 levels['rr_t1'],
            'rr_t2':                 levels['rr_t2'],
            'rr_t3':                 levels['rr_t3'],
            'expected_holding_days': levels['expected_holding'],
            'confidence_pct':        conf_pct,
            'why_narrative':         why_bullets,
            'why_fail':              fail_bullets,
            'position_size':         shares,
            'position_value':        pos_value,
            'rsi':                   round(ind['rsi'], 1),
            'adx':                   round(ind['adx'], 1),
            'vol_ratio':             round(ind['vol_ratio'], 2),
            'ret_1m':                round(ind['ret_1m'], 2),
            'score_ema':             ind.get('score_ema', 0),
            'score_rsi':             ind.get('score_rsi', 0),
            'score_vol':             ind.get('score_vol', 0),
            'score_adx':             ind.get('score_adx', 0),
            'score_rs':              ind.get('score_rs', 0),
            'risk_level':            _risk_level(ind, levels),
            'sector':                _get_sector(symbol),
            'days_since_breakout':   ind.get('days_since_breakout'),
            'close_30d':             ind.get('close_30d', []),
            'close_30d_dates':       ind.get('close_30d_dates', []),
            'patterns':              ind.get('patterns', []),
            'candlestick_patterns':  ind.get('candlestick_patterns', []),
            'stoch_k':               ind.get('stoch_k'),
            'stoch_d':               ind.get('stoch_d'),
            # ── snapshot enrichment (not used by callers, written to DB) ──
            'ema21':                 ind.get('ema21'),
            'ema50':                 ind.get('ema50'),
            'ema200':                ind.get('ema200'),   # populated if ≥200 days of data
            'atr':                   ind.get('atr'),
            'rs_pos':                ind.get('rs_pos'),
            'support':               ind.get('support'),
            'resistance':            ind.get('resistance'),
            'nifty_ret_1m':          nifty_ret,
            'open':                  ind.get('open'),
            'high':                  ind.get('high'),
            'low':                   ind.get('low'),
            'close':                 ind.get('price'),    # 'price' is last close in ind
            'volume':                ind.get('volume'),
            'data_timestamp':        ind.get('data_timestamp'),
            'listing_date':          ind.get('listing_date'),
            'ipo_age_days':          ind.get('ipo_age_days'),
            'company_name':          SYMBOL_NAMES.get(symbol, ""),
            'market_regime':         market_regime,   # BULL/SIDEWAYS/BEAR — stored in snapshot
        })

    scored.sort(key=lambda x: x['score'], reverse=True)

    # ── Phase 2: write snapshot (additive, never raises) ──────────────────
    # Persists full indicator set to scan_snapshots table.
    # Does NOT change scoring, strategy, or what callers receive.
    try:
        import snapshot as _snap
        _snap.write_batch(scored)
    except Exception as _snap_err:
        # Snapshot write failure is non-fatal — scan results still returned
        import sys
        print(f"[snapshot] write_batch warning: {_snap_err}", file=sys.stderr)

    return scored if n is None else scored[:n]


def get_top_opportunities_from_snapshot(n=None, exclude_symbols=None):
    """
    Phase 3 — return opportunities from the snapshot DB.

    The dashboard is a PURE CONSUMER.  This function never triggers a live scan.
    The scheduler (cron @ 9:20 AM) is the sole owner of freshness — it always
    calls get_top_opportunities() which writes to the snapshot via Phase 2.

    Returns:
        list[dict] — same structure as get_top_opportunities(), or [] if:
          • DB is missing / unreadable
          • No scan rows exist yet
        dict with 'stale' key is NOT returned — callers check meta separately
        via snapshot.get_latest_scan() if they need to show a staleness warning.

    Args:
        n:               max results (None = all qualifying)
        exclude_symbols: symbols to exclude (e.g. already open positions)
    """
    import json as _json
    try:
        import snapshot as _snap

        rows = _snap.get_all_latest()
        if not rows:
            return []

        exclude = set(s.upper() for s in (exclude_symbols or []))
        result  = []
        sector_counts: dict = {}  # track sectors already in result for this run

        for row in rows:
            sym = (row.get("symbol") or "").upper()
            if sym in exclude:
                continue

            # Unpack details_json for rich display fields
            details = {}
            if row.get("details_json"):
                try:
                    details = _json.loads(row["details_json"])
                except (ValueError, TypeError):
                    details = {}

            opp = {
                # Core identity
                "symbol":                sym,
                "score":                 row.get("score", 0),
                "setup_type":            row.get("setup_type", "—"),
                "sector":                row.get("sector"),

                # Entry levels
                "entry_zone_low":        row.get("entry_zone_low"),
                "entry_zone_high":       row.get("entry_zone_high"),
                "stop":                  row.get("stop"),
                "risk_per_unit":         row.get("risk_per_unit"),
                "target_1":              row.get("target_1"),
                "target_2":              row.get("target_2"),
                "target_3":              row.get("target_3"),
                "rr_ratio":              row.get("rr_ratio"),
                "rr_t1":                 row.get("rr_t1"),
                "rr_t2":                 row.get("rr_t2"),
                "rr_t3":                 details.get("rr_t3"),
                "expected_holding_days": row.get("expected_holding"),

                # Confidence & narrative (dashboard key = confidence_pct)
                "confidence_pct":        row.get("confidence"),
                "why_narrative":         details.get("why_narrative") or [],
                "why_fail":              details.get("why_fail") or [],

                # Position sizing
                "position_size":         details.get("position_size"),
                "position_value":        details.get("position_value"),

                # Indicators (col name → opportunity key mapping)
                "rsi":                   row.get("rsi"),
                "adx":                   row.get("adx"),
                "vol_ratio":             row.get("volume_ratio"),   # snapshot col = volume_ratio
                "ret_1m":                row.get("ret_1m"),

                # Score breakdown
                "score_ema":             row.get("score_ema"),
                "score_rsi":             row.get("score_rsi"),
                "score_vol":             row.get("score_vol"),
                "score_adx":             row.get("score_adx"),
                "score_rs":              row.get("score_rs"),

                # Display
                "risk_level":            row.get("risk_level"),
                "days_since_breakout":   details.get("days_since_breakout"),
                "close_30d":             details.get("close_30d") or [],
                "close_30d_dates":       details.get("close_30d_dates") or [],
                "patterns":              details.get("patterns") or [],
                "candlestick_patterns":  details.get("candlestick_patterns") or [],
                "stoch_k":               row.get("stoch_k"),
                "stoch_d":               row.get("stoch_d"),

                # Snapshot metadata (extra, ignored by existing callers)
                "snapshot_scan_time":    row.get("scan_time"),
                "snapshot_close":        row.get("close"),   # price at scan time
                "listing_date":          row.get("listing_date"),
                "ipo_age_days":          row.get("ipo_age_days"),
                "company_name":          row.get("company_name") or SYMBOL_NAMES.get(sym, ""),
            }

            # ── Sector-count guard (Phase B: max MAX_STOCKS_PER_SECTOR per sector) ──
            try:
                from config import MAX_STOCKS_PER_SECTOR as _MSS
            except ImportError:
                _MSS = 2
            sec = opp.get("sector") or "Other"
            if sector_counts.get(sec, 0) >= _MSS:
                opp["skip_reason"] = f"Sector cap: already {sector_counts[sec]} in {sec}"
                continue  # skip — don't add to result

            # ── Duplicate-exposure guard (same sector + high momentum correlation) ──
            # Block a second stock if it has identical setup_type AND same sector
            _dup = any(
                r.get("sector") == sec and r.get("setup_type") == opp.get("setup_type")
                for r in result
            )
            if _dup:
                opp["skip_reason"] = f"Duplicate exposure: same sector+setup as existing opportunity"
                continue

            result.append(opp)
            sector_counts[sec] = sector_counts.get(sec, 0) + 1

        # Already sorted by score DESC from get_all_latest()
        return result if n is None else result[:n]

    except Exception as _e:
        # DB read failed (corrupt file, schema mismatch, etc.) — return empty.
        # The dashboard should show a "no data" state; the scheduler owns refresh.
        import sys
        print(f"[snapshot] read error: {_e}", file=sys.stderr)
        return []


# ─────────────────────────────────────────────────────────────
# PRINTER
# ─────────────────────────────────────────────────────────────

def print_opportunities_panel(opps=None, exclude_symbols=None):
    if opps is None:
        opps = get_top_opportunities(n=3, exclude_symbols=exclude_symbols)

    W = 72
    print(f"\n{'─' * W}")
    print(f"  SECTION 3 — TOP SWING OPPORTUNITIES  (from {len(UNIVERSE)}-stock universe)")
    print(f"{'─' * W}")

    if not opps:
        print(f"\n  No qualifying setups found today (minimum score {MIN_SCORE}/100).")
        print(f"  Market may be overextended or in a non-trending phase.")
        print(f"  Patience is the correct response — wait for the market to set up.")
        return

    for i, o in enumerate(opps, 1):
        print(f"\n  #{i}  {o['symbol']}   Score {o['score']}/100   {o['confidence_pct']}% confidence")
        print(f"  {'─' * 50}")
        print(f"  Setup     : {o['setup_type']}")
        print(f"  Entry zone: ₹{o['entry_zone_low']:.2f}  –  ₹{o['entry_zone_high']:.2f}")
        print(f"  Stop loss : ₹{o['stop']:.2f}")
        print(f"  Target 1  : ₹{o['target_1']:.2f}   (R:R {o['rr_ratio']:.1f}:1)")
        print(f"  Target 2  : ₹{o['target_2']:.2f}")
        print(f"  Hold for  : {o['expected_holding_days']}")
        print(f"  RSI {o['rsi']:.0f}   ADX {o['adx']:.0f}   Vol {o['vol_ratio']:.1f}×   1M {o['ret_1m']:+.1f}%")
        print(f"\n  WHY: {o['why_narrative']}")

        # Remind user to run pretrade check
        print(f"\n  → Before entering: python3 pretrade_check.py {o['symbol']} --entry {o['entry_zone_low']:.2f} --stop {o['stop']:.2f}")

    if len(opps) < 3:
        print(f"\n  Only {len(opps)} setup(s) passed the quality filter today — do not force trades.")


# ─────────────────────────────────────────────────────────────
# ENTRY POINT
# ─────────────────────────────────────────────────────────────

if __name__ == '__main__':
    print("Scanning universe for top swing opportunities...")
    opps = get_top_opportunities(n=3)
    print_opportunities_panel(opps)
    print()
