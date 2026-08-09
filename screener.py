"""
swing_screener.py — NSE Swing Trade Screener v1.0

Screens NSE stocks against technical criteria used in swing trading:
  ✓ Price above 50 DMA and 200 DMA  (trend confirmation)
  ✓ RSI between 45–72               (momentum, not overbought)
  ✓ ADX above 20                    (trending, not sideways)
  ✓ Volume ratio > 1.5x             (breakout volume)
  ✓ Price in upper 30% of 52w range (relative strength)

Usage:
  pip install yfinance pandas numpy
  python screener.py
"""

import yfinance as yf
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
import warnings
from config import MIN_SCORE

warnings.filterwarnings('ignore')


# ─────────────────────────────────────────────────────────────
# CONFIGURATION — tune these numbers to adjust sensitivity
# ─────────────────────────────────────────────────────────────

CRITERIA = {
    'ma_short':             50,     # Short moving average period
    'ma_long':             200,     # Long moving average period
    'volume_avg_period':    20,     # Period for average volume baseline
    'volume_multiplier':   1.5,     # Breakout = today's vol > 1.5x 20-day avg
    'rsi_period':           14,
    'rsi_min':              45,     # Below this = weak momentum
    'rsi_max':              72,     # Above this = overbought, risky entry
    'adx_period':           14,
    'adx_min':              20,     # Below this = choppy/sideways market
    'high52w_proximity':   0.70,    # Price must be in top 30% of 52-week range
    'min_price':            20,     # Filter out sub-₹20 penny stocks
}

# ─────────────────────────────────────────────────────────────
# STOCK UNIVERSE
# Edit this list. These are NSE symbols (without .NS suffix).
# ─────────────────────────────────────────────────────────────

WATCHLIST = [
    # Nifty 50
    'RELIANCE', 'TCS', 'HDFCBANK', 'INFY', 'ICICIBANK',
    'HINDUNILVR', 'ITC', 'SBIN', 'BAJFINANCE', 'BHARTIARTL',
    'KOTAKBANK', 'LT', 'ASIANPAINT', 'AXISBANK', 'MARUTI',
    'SUNPHARMA', 'TITAN', 'WIPRO', 'HCLTECH', 'ONGC',
    'TATASTEEL', 'NTPC', 'POWERGRID', 'TECHM', 'BAJAJ-AUTO',
    'JSWSTEEL', 'ADANIPORTS', 'DIVISLAB', 'DRREDDY', 'CIPLA',
    # Mid / Small cap
    'TRENT', 'PIDILITIND', 'HAVELLS', 'BERGEPAINT', 'VOLTAS',
    'PERSISTENT', 'COFORGE', 'MPHASIS', 'LTIM', 'BSE',
    'ANANTRAJ', 'RADICO', 'EICHERMOT', 'APOLLOHOSP', 'INDHOTEL',
    'OBEROIRLTY', 'GODREJPROP', 'PRESTIGE', 'BRIGADE',
    # Bismoy's current holdings
    'BSE', 'RADICO', 'ANANTRAJ',
]

# Remove duplicates while preserving order
WATCHLIST = list(dict.fromkeys(WATCHLIST))


# ─────────────────────────────────────────────────────────────
# INDICATOR FUNCTIONS
# ─────────────────────────────────────────────────────────────

def rsi(close: pd.Series, period: int = 14) -> pd.Series:
    """
    Relative Strength Index — measures momentum.
    RSI > 50: bullish momentum
    RSI > 70: overbought (dangerous for new entry)
    RSI < 30: oversold (possible reversal setup)
    """
    delta = close.diff()
    gain = delta.clip(lower=0).rolling(period).mean()
    loss = (-delta.clip(upper=0)).rolling(period).mean()
    rs = gain / loss.replace(0, np.nan)
    return 100 - (100 / (1 + rs))


def adx(high: pd.Series, low: pd.Series, close: pd.Series, period: int = 14) -> pd.Series:
    """
    Average Directional Index — measures TREND STRENGTH, not direction.
    ADX > 20: trending (good for swing trades)
    ADX > 40: strongly trending
    ADX < 20: choppy/sideways (avoid swing entries)
    """
    tr = pd.concat([
        high - low,
        (high - close.shift()).abs(),
        (low - close.shift()).abs()
    ], axis=1).max(axis=1)

    up = high.diff()
    down = -low.diff()
    dm_plus  = up.where((up > down) & (up > 0), 0.0)
    dm_minus = down.where((down > up) & (down > 0), 0.0)

    alpha = 1 / period
    atr      = tr.ewm(alpha=alpha, min_periods=period, adjust=False).mean()
    di_plus  = 100 * dm_plus.ewm(alpha=alpha, min_periods=period, adjust=False).mean() / atr
    di_minus = 100 * dm_minus.ewm(alpha=alpha, min_periods=period, adjust=False).mean() / atr

    dx = (di_plus - di_minus).abs() / (di_plus + di_minus).replace(0, np.nan) * 100
    return dx.ewm(alpha=alpha, min_periods=period, adjust=False).mean()


# ─────────────────────────────────────────────────────────────
# CORE ANALYSIS FUNCTION
# ─────────────────────────────────────────────────────────────

def analyse(symbol: str, criteria: dict) -> dict:
    """
    Fetches historical data for a stock and computes all metrics.
    Returns a dict of metrics, or empty dict if data unavailable.
    """
    ticker = yf.Ticker(f"{symbol}.NS")
    end    = datetime.today()
    start  = end - timedelta(days=420)   # 420 days covers 200 DMA with buffer

    df = ticker.history(start=start, end=end, interval='1d')

    if df.empty or len(df) < criteria['ma_long']:
        return {}

    c = df['Close']
    h = df['High']
    l = df['Low']
    v = df['Volume']

    # Core indicators
    ma50_series  = c.rolling(criteria['ma_short']).mean()
    ma200_series = c.rolling(criteria['ma_long']).mean()
    vol_avg      = v.rolling(criteria['volume_avg_period']).mean()
    rsi_series   = rsi(c, criteria['rsi_period'])
    adx_series   = adx(h, l, c, criteria['adx_period'])

    # Latest snapshot
    price     = c.iloc[-1]
    ma50_val  = ma50_series.iloc[-1]
    ma200_val = ma200_series.iloc[-1]
    rsi_val   = rsi_series.iloc[-1]
    adx_val   = adx_series.iloc[-1]
    vol_today = v.iloc[-1]
    vol_base  = vol_avg.iloc[-1]
    vol_ratio = vol_today / vol_base if vol_base > 0 else 0

    # 52-week range
    high52 = h.rolling(252).max().iloc[-1]
    low52  = l.rolling(252).min().iloc[-1]
    rng52  = high52 - low52
    pos_in_range = (price - low52) / rng52 if rng52 > 0 else 0
    pct_from_high = (price - high52) / high52 * 100

    # Pass/fail on each criterion
    above_50  = price > ma50_val
    above_200 = price > ma200_val
    rsi_ok    = criteria['rsi_min'] <= rsi_val <= criteria['rsi_max']
    adx_ok    = adx_val >= criteria['adx_min']
    vol_ok    = vol_ratio >= criteria['volume_multiplier']
    range_ok  = pos_in_range >= criteria['high52w_proximity']
    price_ok  = price >= criteria['min_price']

    return {
        'Symbol':        symbol,
        'Price':         round(price, 1),
        '50 DMA':        round(ma50_val, 1),
        '200 DMA':       round(ma200_val, 1),
        'RSI':           round(rsi_val, 1),
        'ADX':           round(adx_val, 1),
        'Vol Ratio':     round(vol_ratio, 2),
        '52W High':      round(high52, 1),
        '% from 52H':   round(pct_from_high, 1),
        'Range Pos':     round(pos_in_range, 2),
        # Internal flags (not displayed in output)
        '_above_50':     above_50,
        '_above_200':    above_200,
        '_rsi_ok':       rsi_ok,
        '_adx_ok':       adx_ok,
        '_vol_ok':       vol_ok,
        '_range_ok':     range_ok,
        '_price_ok':     price_ok,
    }


# ─────────────────────────────────────────────────────────────
# SCORING — max 100 points
# ─────────────────────────────────────────────────────────────

def score(s: dict) -> int:
    """
    Score breakdown:
      25 pts — Price above 50 DMA  (primary trend)
      25 pts — Price above 200 DMA (long-term trend)
      20 pts — RSI in momentum zone
      15 pts — ADX confirms trend
      10 pts — Volume breakout
       5 pts — Price in upper 52-week range
    """
    return (
        25 * s['_above_50']  +
        25 * s['_above_200'] +
        20 * s['_rsi_ok']    +
        15 * s['_adx_ok']    +
        10 * s['_vol_ok']    +
         5 * s['_range_ok']
    )


def passes_hard_filters(s: dict) -> bool:
    """
    Non-negotiable: must be above BOTH moving averages with valid price.
    RSI filter is soft — near-misses still show up in watchlist.
    """
    return s['_above_50'] and s['_above_200'] and s['_price_ok']


# ─────────────────────────────────────────────────────────────
# DISPLAY
# ─────────────────────────────────────────────────────────────

DISPLAY_COLS = ['Symbol', 'Price', '50 DMA', '200 DMA', 'RSI', 'ADX', 'Vol Ratio', '% from 52H', 'Score']

def _separator(n=70): print('─' * n)

def print_table(stocks: list, title: str):
    if not stocks:
        return
    df = pd.DataFrame(stocks)[DISPLAY_COLS]
    print(f"\n{title}")
    _separator()
    print(df.to_string(index=False))
    _separator()


# ─────────────────────────────────────────────────────────────
# MAIN SCREENER
# ─────────────────────────────────────────────────────────────

def run(watchlist: list = WATCHLIST, criteria: dict = CRITERIA):
    print(f"\nNSE Swing Screener — {datetime.today().strftime('%d %b %Y  %H:%M')}")
    print(f"Universe: {len(watchlist)} stocks\n")

    results = []
    failed  = []

    for i, sym in enumerate(watchlist, 1):
        print(f"  [{i:02d}/{len(watchlist)}] {sym:<15}", end='\r')
        data = analyse(sym, criteria)
        if data:
            data['Score'] = score(data)
            results.append(data)
        else:
            failed.append(sym)

    print(" " * 60, end='\r')   # clear progress line

    # Split into tiers
    qualified  = sorted([r for r in results if passes_hard_filters(r) and r['Score'] >= MIN_SCORE],
                        key=lambda x: x['Score'], reverse=True)
    watchlist_ = sorted([r for r in results if passes_hard_filters(r) and r['Score'] < MIN_SCORE],
                        key=lambda x: x['Score'], reverse=True)
    avoided    = [r for r in results if not passes_hard_filters(r)]

    # Output
    print_table(qualified,  f"QUALIFIED — {len(qualified)} stocks (Score ≥ 60, above both DMAs)")
    print_table(watchlist_[:10], f"WATCHLIST — {len(watchlist_)} near-misses (monitor these)")

    if avoided:
        avoided_syms = [r['Symbol'] for r in avoided]
        print(f"\nAVOID (below 50/200 DMA): {', '.join(avoided_syms)}")

    if failed:
        print(f"\nData unavailable: {', '.join(failed)}")

    print(f"\nDone. {len(qualified)} actionable, {len(watchlist_)} to watch.")
    return qualified


if __name__ == '__main__':
    run()
