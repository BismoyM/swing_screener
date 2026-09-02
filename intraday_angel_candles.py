"""
intraday_angel_candles.py — Angel One real-time 5m candle fetcher for intraday ICS.

Drop-in replacement for yfinance-based _fetch_5m() in intraday_entry.py.
Uses market_data._AngelDataProvider.get_ohlcv_bulk() — same session token,
same lazy-login + auto-reconnect logic, no new auth code.

Angel One candles arrive with < 1 second delay vs yfinance's 15-minute delay.

Public API
----------
    fetch_5m_angel(symbols) -> dict[str, pd.DataFrame]
    is_angel_available()    -> bool
"""

from __future__ import annotations

import datetime
import logging
from typing import Dict

log = logging.getLogger(__name__)

_TODAY = datetime.date.today()


def is_angel_available() -> bool:
    """True if Angel One session is active and can serve candle data."""
    try:
        from market_data import _AngelDataProvider
        return _AngelDataProvider._connect()
    except Exception:
        return False


def fetch_5m_angel(symbols: list[str]) -> Dict[str, "pd.DataFrame"]:
    """
    Fetch today's 5-minute OHLCV bars for each symbol via Angel One SmartAPI.

    Returns {symbol: pd.DataFrame} with columns [Open, High, Low, Close, Volume]
    and a UTC datetime index — identical shape to what yfinance _fetch_5m() returns.

    Falls back to an empty dict on any connection failure so callers can
    gracefully fall back to yfinance.

    Rate limiting: get_ohlcv_bulk uses 4 concurrent workers + 100ms inter-call
    sleep, which stays within Angel One's ~3 req/sec per connection limit.
    """
    if not symbols:
        return {}

    try:
        import pandas as pd
        from market_data import _AngelDataProvider

        # days=1: fromdate = yesterday 09:15, todate = today 15:30
        # After today-filter below we keep only today's session bars.
        raw: dict = _AngelDataProvider.get_ohlcv_bulk(symbols, interval="5m", days=1)

        if not raw:
            log.debug("Angel candles returned empty — no session or token expired")
            return {}

        result: Dict[str, pd.DataFrame] = {}
        for sym, df in raw.items():
            if df is None or df.empty:
                continue

            # Index is UTC timestamps; NSE session (09:15–15:30 IST = 03:45–10:00 UTC)
            # never crosses midnight, so UTC date == IST date for all market hours.
            if hasattr(df.index, "date"):
                today_df = df[df.index.date == _TODAY]
            else:
                today_df = df

            if not today_df.empty:
                result[sym] = today_df

        log.debug(
            "Angel 5m candles: %d/%d symbols returned data for %s",
            len(result), len(symbols), _TODAY.isoformat(),
        )
        return result

    except Exception as e:
        log.warning("fetch_5m_angel failed (%s) — caller should fall back to yfinance", e)
        return {}
