"""
price_fetcher.py — Multi-source NSE price fetcher.

Source chain (fastest → most reliable):
  1. Yahoo Finance REST API  — direct HTTP, no library, skips NaN rows by design
  2. yfinance library        — fallback, period=5d + dropna for stale-day resilience

Usage:
    from price_fetcher import get_price, get_price_change

    price              = get_price("RELIANCE")        # float or None
    close, day_chg_pct = get_price_change("TCS")      # (float, float) or (None, None)
"""

import json
import logging
import math
import ssl
import urllib.request
import warnings
from typing import Optional, Tuple

import yfinance as yf

logger = logging.getLogger(__name__)

# ── Shared SSL context (bypasses macOS LibreSSL quirks) ───────────────────────
_SSL_CTX = ssl.create_default_context()
_SSL_CTX.check_hostname = False
_SSL_CTX.verify_mode = ssl.CERT_NONE

_HEADERS = {"User-Agent": "swing-screener/1.0"}

_YF_BASE = "https://query1.finance.yahoo.com/v8/finance/chart"


# ── Internal helpers ──────────────────────────────────────────────────────────

def _yahoo_rest_closes(symbol_ns: str, days: int = 5) -> list:
    """Return list of recent non-None close prices via Yahoo Finance REST API."""
    url = f"{_YF_BASE}/{symbol_ns}?interval=1d&range={days}d"
    try:
        req = urllib.request.Request(url, headers=_HEADERS)
        with urllib.request.urlopen(req, context=_SSL_CTX, timeout=8) as r:
            data = json.loads(r.read())
        raw = data["chart"]["result"][0]["indicators"]["quote"][0]["close"]
        return [float(c) for c in raw if c is not None]
    except Exception as e:
        logger.debug("Yahoo REST failed for %s: %s", symbol_ns, e)
        return []


def _yfinance_closes(symbol_ns: str) -> list:
    """Return list of recent non-NaN close prices via yfinance (fallback)."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            df = yf.Ticker(symbol_ns).history(period="5d")
        if df is None or df.empty:
            return []
        df = df.dropna(subset=["Close"])
        return [float(v) for v in df["Close"].tolist() if not math.isnan(v)]
    except Exception as e:
        logger.debug("yfinance failed for %s: %s", symbol_ns, e)
        return []


def _get_closes(symbol: str) -> list:
    """Try Yahoo REST first, fall back to yfinance. Returns list of close prices."""
    symbol_ns = f"{symbol}.NS"
    closes = _yahoo_rest_closes(symbol_ns)
    if closes:
        return closes
    return _yfinance_closes(symbol_ns)


# ── Public API ────────────────────────────────────────────────────────────────

def get_price(symbol: str) -> Optional[float]:
    """
    Return the latest closing price for an NSE symbol.

    Args:
        symbol: NSE symbol without .NS suffix, e.g. "RELIANCE"
    Returns:
        Latest closing price as float, or None if all sources fail.
    """
    closes = _get_closes(symbol)
    return closes[-1] if closes else None


def get_price_change(symbol: str) -> Tuple[Optional[float], Optional[float]]:
    """
    Return (close_today, day_change_pct) for an NSE symbol.

    Args:
        symbol: NSE symbol without .NS suffix, e.g. "TCS"
    Returns:
        (close, day_chg_pct) tuple, or (None, None) on failure.
    """
    closes = _get_closes(symbol)
    if len(closes) < 2:
        return None, None
    close_today = closes[-1]
    close_prev  = closes[-2]
    if close_prev == 0:
        return None, None
    day_chg = (close_today / close_prev - 1) * 100
    return close_today, day_chg
