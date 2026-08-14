"""marketstack_client.py — OHLCV fallback when yfinance returns no data.

Marketstack free tier: 100 req/month → use sparingly as last-resort fallback.
Sign up: https://marketstack.com/ → API Keys
Set MARKETSTACK_KEY in credentials.py.

Exchange code for NSE: "XNSE"

Usage (internal — called by market_data.py):
    from marketstack_client import get_ohlcv_fallback
    df = get_ohlcv_fallback("GSPL", days=120)
    # Returns pd.DataFrame with columns: Open, High, Low, Close, Volume, Date
    # or None if unavailable.
"""

from __future__ import annotations

import logging
from typing import Optional

import pandas as pd
import requests

logger = logging.getLogger(__name__)

_BASE = "https://api.marketstack.com/v1"
_EXCHANGE = "XNSE"  # NSE exchange code in Marketstack


def _cred(attr: str, default: str = "") -> str:
    try:
        import credentials as _c
        return getattr(_c, attr, default) or default
    except ImportError:
        return default


def get_ohlcv_fallback(symbol: str, days: int = 120) -> Optional[pd.DataFrame]:
    """Return OHLCV DataFrame for *symbol* from Marketstack.

    Returns None if:
    - MARKETSTACK_KEY is empty (key not set yet)
    - API returns error
    - No data available for the symbol

    DataFrame columns: Open, High, Low, Close, Volume (Date as index).
    """
    key = _cred("MARKETSTACK_KEY")
    if not key:
        return None

    ticker = f"{symbol}.{_EXCHANGE}"
    params = {
        "access_key": key,
        "symbols": ticker,
        "limit": min(days, 1000),
        "sort": "DESC",
    }
    try:
        r = requests.get(f"{_BASE}/eod", params=params, timeout=15)
        if r.status_code == 401:
            logger.warning("Marketstack: invalid API key")
            return None
        if r.status_code != 200:
            logger.debug("Marketstack HTTP %s for %s", r.status_code, symbol)
            return None

        data = r.json()
        rows = data.get("data", [])
        if not rows:
            logger.debug("Marketstack: no data for %s", symbol)
            return None

        records = []
        for row in rows:
            records.append({
                "Date": row["date"][:10],
                "Open": float(row.get("open") or 0),
                "High": float(row.get("high") or 0),
                "Low": float(row.get("low") or 0),
                "Close": float(row.get("close") or 0),
                "Volume": float(row.get("volume") or 0),
            })

        df = pd.DataFrame(records)
        df["Date"] = pd.to_datetime(df["Date"])
        df = df.sort_values("Date").set_index("Date")
        df = df[df["Close"] > 0]  # drop zero-price rows

        if len(df) < 5:
            logger.debug("Marketstack: only %d usable rows for %s", len(df), symbol)
            return None

        logger.info("Marketstack: %d rows for %s", len(df), symbol)
        return df

    except Exception as exc:
        logger.debug("Marketstack error for %s: %s", symbol, exc)
        return None


def get_last_price(symbol: str) -> Optional[float]:
    """Return the last EOD close price for *symbol*.

    Cheaper than fetching full history — uses limit=1.
    """
    key = _cred("MARKETSTACK_KEY")
    if not key:
        return None

    ticker = f"{symbol}.{_EXCHANGE}"
    params = {"access_key": key, "symbols": ticker, "limit": 1}
    try:
        r = requests.get(f"{_BASE}/eod", params=params, timeout=10)
        if r.status_code != 200:
            return None
        rows = r.json().get("data", [])
        if rows:
            return float(rows[0].get("close") or 0) or None
        return None
    except Exception:
        return None


if __name__ == "__main__":
    import sys
    sym = sys.argv[1] if len(sys.argv) > 1 else "GSPL"
    df = get_ohlcv_fallback(sym, days=90)
    if df is not None:
        print(f"{sym}: {len(df)} rows, last close = {df['Close'].iloc[-1]:.2f}")
    else:
        print(f"{sym}: no data (key empty or API error)")
