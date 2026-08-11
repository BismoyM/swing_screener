"""
strategy/vivek_equity_tool.py — Vivek Equity Tool (research implementation)

Python re-implementation of the Pine Script "Vivek Equity Tool" by Vivek_AlfaTraders.
Source: TradingView @version=5, MPL-2.0 licence.

RESEARCH ONLY — not connected to live or paper trading.

Pine Script parameters (defaults, used verbatim):
    EMA Fast 1  : 10
    EMA Fast 2  : 20
    SMA Trend   : 40
    ATR period  : 40
    Range mult  : 0.618
    EMA source  : close

Core logic implemented here:
    1. Wilder's ATR (RMA) matching ta.atr() exactly — SMA seed, then smoothed
    2. ATR channel: SMA40 ± ATR40 × 0.618
    3. Range / trend classification (NEUTRAL / BULLISH / BEARISH)
    4. Stateful signal machine: BUY / SELL / CLOSE (no duplicate signals)
    5. Golden Cross: EMA20 crosses above SMA40
    6. Death Cross : EMA20 crosses below SMA40
    7. Two-junction confirmed entry (from Vivek's webinar — not in Pine Script):
       Junction 1: EMA10 crosses above EMA20 (fast momentum flip)
       Junction 2: EMA20 crosses above SMA40 (Golden Cross / LB signal)
       CONFIRMED_BUY fires at Junction 2 when EMA10 > EMA20 already
    8. Dual exit modes (from Vivek's webinar):
       Conservative: close price drops below EMA20
       Aggressive  : close price drops below SMA40 (equivalent to current CLOSE signal)

STRUCTURE FILTER (NOT implemented — requires multi-timeframe data):
    Vivek's full framework requires a manual pre-filter before applying tool signals:
    - Monthly chart: stock must be in uptrend (higher highs, higher lows)
    - Weekly chart: previous swing low must NOT be broken
    Absence of this filter inflates false signals on downtrending stocks.
    Backtest results at 180 days degrade significantly without this filter.

Public API:
    calculate_vivek_indicators(df)  → df with VEQ_* columns added
    generate_vivek_signals(df)      → df with VEQ_Signal + VEQ_Condition added
    get_vivek_state(df)             → dict of current-bar values
"""

import numpy as np
import pandas as pd

# ─── constants matching Pine Script defaults ──────────────────────────────────
_EMA_FAST1   = 10
_EMA_FAST2   = 20
_SMA_LEN     = 40
_ATR_LEN     = 40
_RANGE_MULT  = 0.618

# State constants (match f_condition values in Pine Script)
_STATE_SELL    = -1
_STATE_NEUTRAL =  0
_STATE_BUY     =  1

# Signal labels
SIG_BUY             = "BUY"
SIG_CONFIRMED_BUY   = "CONFIRMED_BUY"   # two-junction entry (webinar rule)
SIG_SELL            = "SELL"
SIG_CLOSE           = "CLOSE"
SIG_EXIT_CONS       = "EXIT_CONSERVATIVE"  # price < EMA20
SIG_EXIT_AGG        = "EXIT_AGGRESSIVE"    # price < SMA40
SIG_GOLDEN_CROSS    = "GOLDEN_CROSS"
SIG_DEATH_CROSS     = "DEATH_CROSS"
SIG_HOLD            = "HOLD"

# Trend labels
TREND_BULLISH = "BULLISH"
TREND_BEARISH = "BEARISH"
TREND_NEUTRAL = "NEUTRAL"


# ─────────────────────────────────────────────────────────────────────────────
# Internal helpers
# ─────────────────────────────────────────────────────────────────────────────

def _wilder_atr(df: pd.DataFrame, period: int = _ATR_LEN) -> pd.Series:
    """
    Wilder's ATR (RMA) matching Pine Script ta.atr() exactly.

    Pine Script ta.atr() seeds with SMA of first `period` True Ranges, then
    applies Wilder's smoothing: ATR_i = (ATR_{i-1} * (n-1) + TR_i) / n

    pandas ewm(alpha=1/n, adjust=False) does NOT match this because it begins
    accumulating immediately from bar 0 rather than from a proper SMA seed.
    We implement the correct Wilder algorithm here.
    """
    h = df['High'].values
    l = df['Low'].values
    c = df['Close'].values
    n = len(c)

    tr = np.empty(n)
    tr[0] = h[0] - l[0]
    for i in range(1, n):
        tr[i] = max(h[i] - l[i], abs(h[i] - c[i - 1]), abs(l[i] - c[i - 1]))

    atr = np.full(n, np.nan)
    if n < period:
        return pd.Series(atr, index=df.index)

    # Seed: simple mean of first `period` TRs (index period-1)
    atr[period - 1] = np.mean(tr[:period])

    # Wilder's smoothing for the rest
    inv = 1.0 / period
    for i in range(period, n):
        atr[i] = atr[i - 1] * (1.0 - inv) + tr[i] * inv

    return pd.Series(atr, index=df.index)


def _ema(series: pd.Series, span: int) -> pd.Series:
    """Standard EMA matching Pine Script ta.ema() — adjust=False, span-based alpha."""
    return series.ewm(span=span, adjust=False).mean()


def _sma(series: pd.Series, period: int) -> pd.Series:
    return series.rolling(period).mean()


# ─────────────────────────────────────────────────────────────────────────────
# Public API
# ─────────────────────────────────────────────────────────────────────────────

def calculate_vivek_indicators(df: pd.DataFrame) -> pd.DataFrame:
    """
    Calculate all Vivek Equity Tool indicators on df.

    Input  : DataFrame with columns Open, High, Low, Close (Volume optional).
             Rows must be sorted ascending by date. Incomplete (live) candles
             should be excluded by the caller.

    Returns: copy of df with additional columns:
        VEQ_EMA10         — EMA(close, 10)
        VEQ_EMA20         — EMA(close, 20)
        VEQ_SMA40         — SMA(close, 40)
        VEQ_ATR40         — Wilder ATR(40) — matches Pine ta.atr(40)
        VEQ_Upper         — SMA40 + ATR40 * 0.618
        VEQ_Lower         — SMA40 - ATR40 * 0.618
        VEQ_In_Range      — bool: candle inside the channel
        VEQ_Trend         — "BULLISH" / "BEARISH" / "NEUTRAL"
        VEQ_EMA_Alignment — "BULLISH" / "BEARISH" / "FLAT"
        VEQ_Golden_Cross  — bool: EMA20 crossed above SMA40 this bar
        VEQ_Death_Cross   — bool: EMA20 crossed below SMA40 this bar
    """
    result = df.copy()
    close = result['Close']
    open_ = result['Open']

    result['VEQ_EMA10'] = _ema(close, _EMA_FAST1)
    result['VEQ_EMA20'] = _ema(close, _EMA_FAST2)
    result['VEQ_SMA40'] = _sma(close, _SMA_LEN)
    result['VEQ_ATR40'] = _wilder_atr(result, _ATR_LEN)

    result['VEQ_Upper'] = result['VEQ_SMA40'] + result['VEQ_ATR40'] * _RANGE_MULT
    result['VEQ_Lower'] = result['VEQ_SMA40'] - result['VEQ_ATR40'] * _RANGE_MULT

    upper = result['VEQ_Upper']
    lower = result['VEQ_Lower']

    # Pine Script range condition:
    # f_range = (open <= chTop OR close <= chTop) AND (open >= chBot OR close >= chBot)
    in_range = (
        (open_.le(upper) | close.le(upper)) &
        (open_.ge(lower) | close.ge(lower))
    )
    result['VEQ_In_Range'] = in_range

    # Trend: NEUTRAL if in range, else BULLISH if close >= SMA40, else BEARISH
    # Pine: f_dirTrend = f_range ? 0 : i_maSrc >= f_maTrend ? 1 : -1
    # (i_maSrc defaults to close)
    trend = np.where(
        in_range,
        TREND_NEUTRAL,
        np.where(close >= result['VEQ_SMA40'], TREND_BULLISH, TREND_BEARISH),
    )
    result['VEQ_Trend'] = trend

    # EMA alignment
    ema_align = np.where(
        result['VEQ_EMA10'] > result['VEQ_EMA20'], TREND_BULLISH,
        np.where(result['VEQ_EMA10'] < result['VEQ_EMA20'], TREND_BEARISH, "FLAT"),
    )
    result['VEQ_EMA_Alignment'] = ema_align

    # Golden / Death cross: EMA20 vs SMA40
    ema20_prev = result['VEQ_EMA20'].shift(1)
    sma40_prev = result['VEQ_SMA40'].shift(1)
    # Pine crossover(a, b) = a > b and a[1] <= b[1]  (strict cross, not touch)
    result['VEQ_Golden_Cross'] = (
        (result['VEQ_EMA20'] > result['VEQ_SMA40']) &
        (ema20_prev <= sma40_prev)
    )
    result['VEQ_Death_Cross'] = (
        (result['VEQ_EMA20'] < result['VEQ_SMA40']) &
        (ema20_prev >= sma40_prev)
    )

    # Junction 1: EMA10 crossed above EMA20 (strict Pine crossover semantics)
    ema10_prev = result['VEQ_EMA10'].shift(1)
    result['VEQ_Junction1'] = (
        (result['VEQ_EMA10'] > result['VEQ_EMA20']) &
        (ema10_prev <= result['VEQ_EMA20'].shift(1))
    )

    # Two-junction confirmed buy (webinar rule — stateful):
    # CONFIRMED_BUY fires at Junction 2 (Golden Cross) ONLY when Junction 1 already
    # occurred on a PRIOR bar (EMA10 crossed EMA20 before this bar, not same-bar).
    # This prevents same-bar simultaneous alignment from being mislabelled confirmed.
    j1_ever_prior = result['VEQ_Junction1'].shift(1).fillna(False).infer_objects(copy=False)
    # Carry the J1 "seen" flag forward so any prior bar's J1 qualifies.
    j1_seen_before = j1_ever_prior.cummax().astype(bool)
    result['VEQ_Confirmed_Buy'] = (
        result['VEQ_Golden_Cross'] &
        j1_seen_before
    )

    # Dual exit modes (price-based — from webinar, not in Pine Script)
    # Conservative: closing price drops below EMA20 while in bullish trend
    result['VEQ_Exit_Conservative'] = (
        (result['VEQ_Trend'] == TREND_BULLISH) &
        (close < result['VEQ_EMA20'])
    )
    # Aggressive: closing price drops below SMA40 (trend flip point)
    result['VEQ_Exit_Aggressive'] = (
        (result['VEQ_Trend'] == TREND_BULLISH) &
        (close < result['VEQ_SMA40'])
    )

    return result


def generate_vivek_signals(df: pd.DataFrame) -> pd.DataFrame:
    """
    Apply the stateful signal machine on top of the indicators.

    Implements Pine Script's f_condition series exactly:

        f_condition[1] != BUY  and buyCond  → BUY
        f_condition[1] != SELL and sellCond → SELL
        f_condition[1] != NEUT and closeCond→ NEUTRAL
        else preserve f_condition[1]          (nz fallback)

    Edge signals (fire only on state *change*, not on every candle):
        f_buy   = condition ==  1 and condition[1] !=  1
        f_sell  = condition == -1 and condition[1] != -1
        f_close = condition[1] != 0 and closeCond

    Returns df (copy) with additional columns:
        VEQ_Condition   — int: -1 / 0 / 1
        VEQ_Buy         — bool
        VEQ_Sell        — bool
        VEQ_Close       — bool
        VEQ_Signal      — str: BUY / SELL / CLOSE / GOLDEN_CROSS / DEATH_CROSS / HOLD
    """
    result = calculate_vivek_indicators(df)
    n = len(result)

    trend_arr   = result['VEQ_Trend'].values
    ema10_arr   = result['VEQ_EMA10'].values
    ema20_arr   = result['VEQ_EMA20'].values
    sma40_arr   = result['VEQ_SMA40'].values
    golden_arr  = result['VEQ_Golden_Cross'].values
    death_arr   = result['VEQ_Death_Cross'].values

    condition   = np.zeros(n, dtype=float)   # matches nz(f_condition[1]) = 0 at bar 0
    buy_arr     = np.zeros(n, dtype=bool)
    sell_arr    = np.zeros(n, dtype=bool)
    close_arr   = np.zeros(n, dtype=bool)

    for i in range(n):
        prev_cond = condition[i - 1] if i > 0 else _STATE_NEUTRAL

        # Need SMA40 to be valid (requires 40 bars minimum)
        if np.isnan(sma40_arr[i]):
            condition[i] = _STATE_NEUTRAL
            continue

        t = trend_arr[i]
        e10 = ema10_arr[i]
        e20 = ema20_arr[i]

        buy_cond   = (t == TREND_BULLISH) and (e10 > e20)
        sell_cond  = (t == TREND_BEARISH) and (e10 < e20)
        buy_close  = (t == TREND_BULLISH) and (e10 < e20)
        sell_close = (t == TREND_BEARISH) and (e10 > e20)
        close_cond = buy_close or sell_close

        # State machine — exact Pine Script logic
        if prev_cond != _STATE_BUY and buy_cond:
            condition[i] = _STATE_BUY
        elif prev_cond != _STATE_SELL and sell_cond:
            condition[i] = _STATE_SELL
        elif prev_cond != _STATE_NEUTRAL and close_cond:
            condition[i] = _STATE_NEUTRAL
        else:
            condition[i] = prev_cond   # nz(f_condition[1])

        # Edge signals — only on state change
        buy_arr[i]  = (condition[i] == _STATE_BUY)  and (prev_cond != _STATE_BUY)
        sell_arr[i] = (condition[i] == _STATE_SELL) and (prev_cond != _STATE_SELL)
        # f_close in Pine uses f_condition[1] (previous bar) != 0 AND close_cond
        close_arr[i] = (prev_cond != _STATE_NEUTRAL) and close_cond

    result['VEQ_Condition'] = condition.astype(int)
    result['VEQ_Buy']       = buy_arr
    result['VEQ_Sell']      = sell_arr
    result['VEQ_Close']     = close_arr

    # Combined signal label (priority: BUY > SELL > CLOSE > crosses > HOLD)
    signals = np.full(n, SIG_HOLD, dtype=object)
    for i in range(n):
        if buy_arr[i]:
            signals[i] = SIG_BUY
        elif sell_arr[i]:
            signals[i] = SIG_SELL
        elif close_arr[i]:
            signals[i] = SIG_CLOSE
        elif golden_arr[i]:
            signals[i] = SIG_GOLDEN_CROSS
        elif death_arr[i]:
            signals[i] = SIG_DEATH_CROSS

    result['VEQ_Signal'] = signals

    return result


def get_vivek_state(df: pd.DataFrame) -> dict:
    """
    Compute the full signal history and return the latest-bar state as a dict.

    Caller must pass a DataFrame that:
    - is sorted ascending by date
    - excludes today's live/incomplete candle (use only closed candles)
    - has at least 60 rows for reliable indicator values (40 required minimum)

    Returns dict with keys:
        ema10, ema20, sma40, atr40
        channel_upper, channel_lower
        trend, ema_alignment
        signal, golden_cross, death_cross, close_signal
        condition      — int: -1 / 0 / 1
        has_data       — bool: False if fewer than 40 bars
    """
    if df is None or len(df) < _SMA_LEN:
        return {
            'ema10': None, 'ema20': None, 'sma40': None, 'atr40': None,
            'channel_upper': None, 'channel_lower': None,
            'trend': TREND_NEUTRAL, 'ema_alignment': "FLAT",
            'signal': SIG_HOLD, 'golden_cross': False, 'death_cross': False,
            'close_signal': False, 'condition': _STATE_NEUTRAL,
            'has_data': False,
        }

    result = generate_vivek_signals(df)
    last = result.iloc[-1]

    def _r(val, decimals=2):
        return round(float(val), decimals) if pd.notna(val) else None

    return {
        'ema10':               _r(last['VEQ_EMA10']),
        'ema20':               _r(last['VEQ_EMA20']),
        'sma40':               _r(last['VEQ_SMA40']),
        'atr40':               _r(last['VEQ_ATR40']),
        'channel_upper':       _r(last['VEQ_Upper']),
        'channel_lower':       _r(last['VEQ_Lower']),
        'trend':               str(last['VEQ_Trend']),
        'ema_alignment':       str(last['VEQ_EMA_Alignment']),
        'signal':              str(last['VEQ_Signal']),
        'golden_cross':        bool(last['VEQ_Golden_Cross']),
        'death_cross':         bool(last['VEQ_Death_Cross']),
        'close_signal':        bool(last['VEQ_Close']),
        'condition':           int(last['VEQ_Condition']),
        # Two-junction webinar signals
        'junction1':           bool(last['VEQ_Junction1']),
        'confirmed_buy':       bool(last['VEQ_Confirmed_Buy']),
        # Dual exit modes
        'exit_conservative':   bool(last['VEQ_Exit_Conservative']),
        'exit_aggressive':     bool(last['VEQ_Exit_Aggressive']),
        'has_data':            True,
    }


def get_vivek_signals_history(df: pd.DataFrame) -> pd.DataFrame:
    """
    Return only the rows where a signal was generated (BUY / SELL / CLOSE /
    GOLDEN_CROSS / DEATH_CROSS). Useful for backtest and reporting.
    """
    result = generate_vivek_signals(df)
    return result[result['VEQ_Signal'] != SIG_HOLD].copy()
