# ─────────────────────────────────────────────────────────────
# technical.py — all indicator calculations
#
# Each function is pure: takes a DataFrame, returns it with new columns added.
# All indicators are implemented from scratch (no ta-lib dependency).
# ─────────────────────────────────────────────────────────────

import pandas as pd
import numpy as np


# ─────────────────────────────────────────────────────────────
# EMA  (Exponential Moving Average)
# ─────────────────────────────────────────────────────────────

def add_ema(df: pd.DataFrame, periods: list = [9, 21, 50, 200]) -> pd.DataFrame:
    """
    EMA gives more weight to recent prices than SMA.
    EMA9  → very short-term momentum (intraday/swing entry timing)
    EMA21 → short-term trend (primary swing trend gauge)
    EMA50 → medium-term trend
    EMA200→ long-term trend (bull/bear separator)

    Rule: Price > EMA21 > EMA50 > EMA200 = perfect uptrend alignment
    """
    for p in periods:
        df[f'EMA{p}'] = df['Close'].ewm(span=p, adjust=False).mean()
    return df


# ─────────────────────────────────────────────────────────────
# SMA  (Simple Moving Average)
# ─────────────────────────────────────────────────────────────

def add_sma(df: pd.DataFrame, periods: list = [20, 50, 200]) -> pd.DataFrame:
    """
    SMA gives equal weight to all days in the window.
    More stable than EMA, slower to react.
    SMA200 is the classic institutional support/resistance level.
    """
    for p in periods:
        df[f'SMA{p}'] = df['Close'].rolling(p).mean()
    return df


# ─────────────────────────────────────────────────────────────
# RSI  (Relative Strength Index) — Wilder's RSI
# ─────────────────────────────────────────────────────────────

def add_rsi(df: pd.DataFrame, period: int = 14) -> pd.DataFrame:
    """
    Measures momentum speed and direction. Range: 0–100.

    Zones for SWING trading:
    < 30  → Oversold (reversal watch, not direct entry)
    45–72 → Momentum zone (sweet spot for swing entries)
    > 72  → Overbought (risky to buy, better to wait for pullback)

    Formula:
        RS = Avg Gain over N days / Avg Loss over N days
        RSI = 100 - (100 / (1 + RS))
    """
    delta = df['Close'].diff()
    gain  = delta.clip(lower=0).rolling(period).mean()
    loss  = (-delta.clip(upper=0)).rolling(period).mean()
    rs    = gain / loss.replace(0, np.nan)
    df['RSI'] = 100 - (100 / (1 + rs))
    return df


# ─────────────────────────────────────────────────────────────
# MACD  (Moving Average Convergence Divergence)
# ─────────────────────────────────────────────────────────────

def add_macd(df: pd.DataFrame, fast: int = 12, slow: int = 26, signal: int = 9) -> pd.DataFrame:
    """
    Tracks the relationship between two EMAs. Shows momentum direction and shifts.

    Components:
    MACD Line    = EMA(12) - EMA(26)      → speed of price change
    Signal Line  = EMA(9) of MACD Line    → trigger for buy/sell
    Histogram    = MACD - Signal          → momentum acceleration

    Swing trade signals:
    Bullish: MACD > Signal, Histogram > 0 and rising
    Bearish: MACD < Signal, Histogram < 0 and falling
    Bullish divergence: Price makes lower low, MACD makes higher low (trend reversal)
    """
    ema_fast = df['Close'].ewm(span=fast,   adjust=False).mean()
    ema_slow = df['Close'].ewm(span=slow,   adjust=False).mean()
    df['MACD']        = ema_fast - ema_slow
    df['MACD_Signal'] = df['MACD'].ewm(span=signal, adjust=False).mean()
    df['MACD_Hist']   = df['MACD'] - df['MACD_Signal']
    return df


# ─────────────────────────────────────────────────────────────
# ADX  (Average Directional Index) — Wilder's
# ─────────────────────────────────────────────────────────────

def add_adx(df: pd.DataFrame, period: int = 14) -> pd.DataFrame:
    """
    Measures TREND STRENGTH, not direction. Range: 0–100.

    Interpretation:
    < 20  → Sideways/choppy market (avoid swing entries)
    20–25 → Weak trend forming (watch)
    25–40 → Good trending conditions (ideal for swings)
    > 40  → Strong trend (trail your stop, don't fight it)

    Formula:
        True Range (TR) = max(H-L, |H-prevC|, |L-prevC|)
        +DM = today's High - yesterday's High (if positive and > -DM, else 0)
        -DM = yesterday's Low - today's Low   (if positive and > +DM, else 0)
        DI+ = Smoothed(+DM) / Smoothed(ATR)
        DI- = Smoothed(-DM) / Smoothed(ATR)
        DX  = |DI+ - DI-| / (DI+ + DI-) × 100
        ADX = Smoothed(DX) using EWM
    """
    h, l, c = df['High'], df['Low'], df['Close']
    tr = pd.concat([
        h - l,
        (h - c.shift()).abs(),
        (l - c.shift()).abs(),
    ], axis=1).max(axis=1)

    up   = h.diff()
    down = -l.diff()
    dm_plus  = up.where((up > down)   & (up > 0),   0.0)
    dm_minus = down.where((down > up) & (down > 0), 0.0)

    alpha    = 1 / period
    atr      = tr.ewm(alpha=alpha, min_periods=period, adjust=False).mean()
    di_plus  = 100 * dm_plus.ewm(alpha=alpha,  min_periods=period, adjust=False).mean() / atr
    di_minus = 100 * dm_minus.ewm(alpha=alpha, min_periods=period, adjust=False).mean() / atr

    dx       = (di_plus - di_minus).abs() / (di_plus + di_minus).replace(0, np.nan) * 100
    df['ADX'] = dx.ewm(alpha=alpha, min_periods=period, adjust=False).mean()
    df['DI+'] = di_plus
    df['DI-'] = di_minus
    return df


# ─────────────────────────────────────────────────────────────
# ATR  (Average True Range)
# ─────────────────────────────────────────────────────────────

def add_atr(df: pd.DataFrame, period: int = 14) -> pd.DataFrame:
    """
    Measures VOLATILITY — how much a stock moves on average per day.
    Used to set stop losses that breathe with the stock's natural movement.

    ATR stop = Entry - (ATR × multiplier)
    If ATR = ₹50 and multiplier = 1.5, stop is ₹75 below entry.
    This adjusts automatically: volatile stocks get wider stops, stable ones get tighter.

    Formula: Smoothed EWM of True Range (same TR as ADX calculation)
    """
    h, l, c = df['High'], df['Low'], df['Close']
    tr = pd.concat([
        h - l,
        (h - c.shift()).abs(),
        (l - c.shift()).abs(),
    ], axis=1).max(axis=1)
    df['ATR'] = tr.ewm(alpha=1/period, min_periods=period, adjust=False).mean()
    return df


# ─────────────────────────────────────────────────────────────
# Bollinger Bands
# ─────────────────────────────────────────────────────────────

def add_bollinger(df: pd.DataFrame, period: int = 20, std_mult: float = 2.0) -> pd.DataFrame:
    """
    Bands that expand and contract based on volatility.

    Components:
    BB_Middle = SMA(20)
    BB_Upper  = SMA + 2×std  (resistance zone when price touches this)
    BB_Lower  = SMA - 2×std  (support zone when price touches this)
    BB_Pct    = %B: where price is within the bands (0=lower, 1=upper)
    BB_Width  = band width / middle price (normalized volatility measure)

    Swing signals:
    %B > 0.8  → Price near upper band (overbought, wait for pullback)
    %B 0.4–0.8 → Momentum zone (safe entry zone)
    %B < 0.2  → Near lower band (oversold, look for reversal)
    Squeeze (BB_Width shrinking) → breakout is imminent, direction unknown
    """
    mid = df['Close'].rolling(period).mean()
    std = df['Close'].rolling(period).std()
    df['BB_Upper']  = mid + std_mult * std
    df['BB_Middle'] = mid
    df['BB_Lower']  = mid - std_mult * std
    df['BB_Width']  = (df['BB_Upper'] - df['BB_Lower']) / mid
    band_range      = df['BB_Upper'] - df['BB_Lower']
    df['BB_Pct']    = (df['Close'] - df['BB_Lower']) / band_range.replace(0, np.nan)
    return df


# ─────────────────────────────────────────────────────────────
# Stochastic Oscillator (Slow %K / %D)
# ─────────────────────────────────────────────────────────────

def add_stochastic(df: pd.DataFrame, k_period: int = 14,
                   smooth_k: int = 3, smooth_d: int = 3) -> pd.DataFrame:
    """
    Slow Stochastic Oscillator — momentum vs the recent high/low range.

    Fast %K = 100 × (Close - LowN) / (HighN - LowN)
    Slow %K = SMA(Fast %K, smooth_k)     → the plotted %K line
    Slow %D = SMA(Slow %K, smooth_d)     → the signal line

    Swing signals:
      %K crossing above %D from below 20 → bullish reversal trigger
      %K > %D with rising lows           → ascending-triangle confirmation

    Adds columns: Stoch_K, Stoch_D
    """
    low_n  = df['Low'].rolling(k_period).min()
    high_n = df['High'].rolling(k_period).max()
    fast_k = 100 * (df['Close'] - low_n) / (high_n - low_n + 1e-9)
    df['Stoch_K'] = fast_k.rolling(smooth_k).mean()
    df['Stoch_D'] = df['Stoch_K'].rolling(smooth_d).mean()
    return df


# ─────────────────────────────────────────────────────────────
# Volume Indicators
# ─────────────────────────────────────────────────────────────

def add_volume(df: pd.DataFrame, avg_period: int = 20) -> pd.DataFrame:
    """
    Volume analysis: is the move backed by conviction?

    Vol_Ratio = today's volume / 20-day average volume
    > 1.5 → Breakout volume (institutions moving in)
    > 2.0 → Strong breakout (high conviction)
    < 0.7 → Low conviction move (fade risk)

    Vol_Trend = 5-day avg volume / 20-day avg volume
    Rising = participation expanding (healthy trend)
    Falling = distribution or loss of interest
    """
    df['Vol_Avg']   = df['Volume'].rolling(avg_period).mean()
    df['Vol_Ratio'] = df['Volume'] / df['Vol_Avg'].replace(0, np.nan)
    df['Vol_Trend'] = df['Volume'].rolling(5).mean() / df['Vol_Avg'].replace(0, np.nan)
    return df


# Below this share of a normal day's volume, the median stock is not quiet --
# the session simply has not finished. See is_partial_session().
PARTIAL_SESSION_MAX_RATIO = 0.35


def is_partial_session(frames, max_ratio: float = PARTIAL_SESSION_MAX_RATIO) -> bool:
    """True when the final bar across these symbols is an unfinished session.

    A price cache refreshed during market hours ends with a part-day volume
    count -- measured at a ~1.8% median of the 20-day average across the NSE
    universe. Any ratio taken from that bar reads as near-zero volume and can
    never clear a surge threshold, so a volume test built on it is silently
    dead rather than merely quiet.

    One stock with thin volume is a thin stock; the *median* stock showing a
    fraction of its normal day means the whole market is still trading. Asking
    the corpus this way needs no clock, no exchange calendar and no market-hours
    table, so it stays correct on holidays, half-days and stale caches alike.

    `frames` is any iterable of OHLCV DataFrames.
    """
    ratios = []
    for df in frames:
        try:
            if df is None or len(df) < 21:
                continue
            avg = float(df['Volume'].iloc[-21:-1].mean())
            last = float(df['Volume'].iloc[-1])
            if avg > 0:
                ratios.append(last / avg)
        except Exception:
            continue
    if not ratios:
        return False
    ratios.sort()
    n = len(ratios)
    median = ratios[n // 2] if n % 2 else (ratios[n // 2 - 1] + ratios[n // 2]) / 2.0
    return median < max_ratio


# ─────────────────────────────────────────────────────────────
# 52-Week Range
# ─────────────────────────────────────────────────────────────

def add_52w_range(df: pd.DataFrame) -> pd.DataFrame:
    """
    Relative Strength within the 52-week range.

    Range_Pos = (Price - 52W Low) / (52W High - 52W Low)
    0 = at 52-week low, 1 = at 52-week high

    Swing setups:
    > 0.70 = Price in upper 30% of range (leadership stocks)
    < 0.30 = Price near 52-week low (falling knife — avoid)
    """
    df['High52W']    = df['High'].rolling(252).max()
    df['Low52W']     = df['Low'].rolling(252).min()
    rng              = df['High52W'] - df['Low52W']
    df['Range52_Pos']   = (df['Close'] - df['Low52W']) / rng.replace(0, np.nan)
    df['Pct_from_52H'] = (df['Close'] - df['High52W']) / df['High52W'] * 100
    # Distance above the 52-week low, the mirror of Pct_from_52H. Positive and
    # near zero means the stock is sitting on its low. Guarding against a zero
    # low keeps a bad candle from producing an infinity.
    low = df['Low52W'].replace(0, np.nan)
    df['Pct_from_52L'] = (df['Close'] - low) / low * 100
    return df


# ─────────────────────────────────────────────────────────────
# Relative Strength vs Nifty
# ─────────────────────────────────────────────────────────────

def relative_strength(stock_df: pd.DataFrame, nifty_df: pd.DataFrame, period: int = 63) -> float:
    """
    RS = (1 + stock_return) / (1 + nifty_return)   — total-return ratio

    This formula works correctly in ALL market conditions:
      stock +5%, Nifty -0.55%  →  RS = 1.056 (outperforming, correct)
      stock -10%, Nifty -0.55% →  RS = 0.904 (underperforming, correct)

    The old simple ratio (stock_ret / nifty_ret) breaks when Nifty has a
    tiny negative return — dividing a positive stock return by a negative
    number gives a negative RS, which is wrong.

    Uses 63-day (3-month) lookback — standard institutional lookback.

    > 1.5  → Strong outperformance (rare leaders, institutional accumulation)
    > 1.0  → Outperforming Nifty (beat the index)
    = 1.0  → Moving in line with Nifty
    < 0.7  → Underperforming Nifty (laggard, avoid for swing trades)
    """
    try:
        n = min(period, len(stock_df) - 1, len(nifty_df) - 1)
        if n < 5:
            return 1.0
        stock_ret = stock_df['Close'].iloc[-1] / stock_df['Close'].iloc[-n] - 1
        nifty_ret = nifty_df['Close'].iloc[-1] / nifty_df['Close'].iloc[-n] - 1

        # Correct formula: total-return ratio. Works in ALL market conditions.
        # RS = (1 + stock_ret) / (1 + nifty_ret)
        # >1.0 = outperforming Nifty, <1.0 = underperforming, =1.0 = in line
        # This avoids the sign-flip bug when Nifty has a small negative return.
        nifty_factor = 1 + nifty_ret
        if abs(nifty_factor) < 0.01:   # only if Nifty nearly zeroed out (extreme crash)
            return 1.0
        rs = (1 + stock_ret) / nifty_factor
        return round(rs, 2)
    except Exception:
        return 1.0


# ─────────────────────────────────────────────────────────────
# Master function — add all indicators in one call
# ─────────────────────────────────────────────────────────────

def crossover_detected(df: pd.DataFrame,
                       fast_col: str = 'EMA20',
                       slow_col: str = 'SMA40',
                       lookback: int = 5) -> bool:
    """
    Returns True if fast_col crossed above slow_col within the last `lookback` bars.
    Catches stocks at the start of the move — not ones already trending for weeks.
    Used to mimic Chartink's 'EMA20 Crossed above SMA40' fresh-signal filter.
    """
    if fast_col not in df.columns or slow_col not in df.columns:
        return False
    fast = df[fast_col]
    slow = df[slow_col]
    # need at least 2 rows to detect a crossover
    if len(fast) < 2 or len(slow) < 2:
        return False
    # look at last lookback+1 bars: check if fast was below slow before and above now
    window = min(lookback + 1, len(df))
    recent_fast = fast.iloc[-window:]
    recent_slow = slow.iloc[-window:]
    diff = recent_fast - recent_slow
    # crossover = diff went from ≤0 to >0 within the window
    was_below = (diff.iloc[:-1] <= 0).any()
    is_above  = diff.iloc[-1] > 0
    return bool(was_below and is_above)


def add_all(df: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    """Apply every indicator to df. Pass CRITERIA dict from config.py."""
    df = add_ema(df, [9, 20, 21, 50, 200])
    df = add_sma(df, [20, 40, 50, 200])   # SMA40 added for crossover detection
    df = add_rsi(df, cfg['rsi_period'])
    df = add_macd(df, cfg['macd_fast'], cfg['macd_slow'], cfg['macd_signal'])
    df = add_adx(df, cfg['adx_period'])
    df = add_atr(df, cfg['atr_period'])
    df = add_bollinger(df, cfg['bb_period'], cfg['bb_std'])
    df = add_volume(df, cfg['volume_avg_period'])
    df = add_52w_range(df)
    return df
