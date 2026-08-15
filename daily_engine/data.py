"""
daily_engine.data — OHLCV fetch + data-quality classification.

Every candidate must carry an explicit data-quality tag so the pipeline can enforce
the hard rule: STALE / UNAVAILABLE / PARTIAL data can never become ENTRY READY.
"""
from __future__ import annotations

import datetime as _dt
from typing import Dict, List, Optional, Tuple

import pandas as pd

from market_data import get_candles_with_source, get_ltp
from daily_engine import settings

# Data-quality states
FRESH = "FRESH"
STALE = "STALE"
PARTIAL = "PARTIAL"
UNAVAILABLE = "UNAVAILABLE"


def _last_bar_date(df: pd.DataFrame) -> Optional[_dt.date]:
    """Best-effort extraction of the most recent bar's calendar date."""
    if df is None or len(df) == 0:
        return None
    try:
        if "date" in df.columns:
            return pd.to_datetime(df["date"].iloc[-1]).date()
        idx = df.index[-1]
        if hasattr(idx, "date"):
            return idx.date()
        return pd.to_datetime(idx).date()
    except Exception:
        return None


def classify_freshness(df: Optional[pd.DataFrame], source: str) -> str:
    """Return FRESH / STALE / PARTIAL / UNAVAILABLE for an OHLCV frame."""
    if df is None or len(df) == 0 or source == "none":
        return UNAVAILABLE
    if len(df) < settings.MIN_BARS:
        return PARTIAL
    last = _last_bar_date(df)
    if last is None:
        return PARTIAL
    age = (_dt.date.today() - last).days
    if age <= settings.FRESH_MAX_AGE_DAYS:
        return FRESH
    return STALE


def fetch(symbol: str, days: int = None) -> Tuple[Optional[pd.DataFrame], str, str]:
    """
    Fetch daily OHLCV for ``symbol``.

    Returns (df, source, freshness) where source is the provider label
    ('angel' | 'ohlcv_cache' | 'marketstack' | 'yfinance' | 'none') and
    freshness is one of FRESH / STALE / PARTIAL / UNAVAILABLE.
    """
    if days is None:
        days = settings.OUR_CANDLE_DAYS
    try:
        df, source = get_candles_with_source(symbol, interval="1d", days=days)
    except Exception:
        df, source = None, "none"
    return df, source, classify_freshness(df, source)


def fetch_batch(symbols: List[str], days: int = None) -> Dict[str, Dict]:
    """Fetch OHLCV for many symbols. Returns {symbol: {df, source, freshness}}."""
    out: Dict[str, Dict] = {}
    for sym in symbols:
        df, source, fresh = fetch(sym, days=days)
        out[sym] = {"df": df, "source": source, "freshness": fresh}
    return out


def live_price(symbol: str) -> Optional[float]:
    """Live last-traded price (Angel → fallback). Used for gap checks at run time."""
    try:
        return get_ltp(symbol)
    except Exception:
        return None


def is_tradeable_quality(freshness: str) -> bool:
    """Only FRESH data is allowed to reach an ENTRY READY verdict."""
    return freshness == FRESH
