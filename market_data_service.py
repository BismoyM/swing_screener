"""
market_data_service.py — Unified market data access with provenance metadata.

Every public function returns a PriceData or MarketStatus object that carries:
  source, timestamp (IST), market_status, is_live, delay_seconds, confidence

Architecture: thin wrapper over market_data.py + nse_holidays.py.
market_data.py remains the implementation layer; this module adds the metadata
contract that the UI needs to display "where did this price come from?"
"""
from __future__ import annotations

import datetime
import time
from dataclasses import dataclass
from typing import Dict, List, Optional

__all__ = [
    "MarketStatus",
    "PriceData",
    "get_market_status",
    "get_price",
    "get_price_bulk",
    "get_nifty",
    "get_vix",
]

# ── IST timezone ──────────────────────────────────────────────────────────────

_IST = datetime.timezone(datetime.timedelta(hours=5, minutes=30))


def _now_ist() -> datetime.datetime:
    return datetime.datetime.now(_IST)


def _fmt_ist(dt: datetime.datetime) -> str:
    return dt.strftime("%Y-%m-%d %H:%M:%S IST")


# ── Dataclasses ───────────────────────────────────────────────────────────────

@dataclass
class MarketStatus:
    is_open: bool
    status_label: str   # LIVE | PRE_MARKET | AFTER_MARKET | HOLIDAY | WEEKEND | CLOSED
    display_icon: str   # 🟢 🟡 🟠 🔴 ⚫
    session_date: str   # YYYY-MM-DD
    checked_at: str     # "2026-08-09 09:15:00 IST"


@dataclass
class PriceData:
    price: float
    source: str          # "Angel One" | "Yahoo Finance" | "unavailable"
    timestamp: str       # "2026-08-09 15:29:58 IST"
    market_status: str   # mirrors MarketStatus.status_label
    is_live: bool        # True only when market open AND source is Angel One
    delay_seconds: int   # 0=live or last-close; 900=Yahoo during market hours; -1=unavailable
    confidence: str      # "HIGH" | "MEDIUM" | "LOW"
    symbol: str = ""


# ── Source detection — cached 60 s, avoids repeated Angel One login calls ─────

_SRC_CACHE: dict = {"source": "yfinance", "expires": 0.0}


def _get_active_source() -> str:
    """Return 'angel' or 'yfinance'. Result cached for 60 seconds."""
    now = time.monotonic()
    if now < _SRC_CACHE["expires"]:
        return _SRC_CACHE["source"]
    try:
        from market_data import get_data_source
        src = get_data_source()
    except Exception:
        src = "yfinance"
    _SRC_CACHE["source"] = src
    _SRC_CACHE["expires"] = now + 60.0
    return src


# ── Metadata builder ──────────────────────────────────────────────────────────

def _build_price_data(price: Optional[float], symbol: str = "") -> PriceData:
    """Attach provenance metadata to a raw price value from market_data.py."""
    ts      = _fmt_ist(_now_ist())
    mkt     = get_market_status()
    src_key = _get_active_source()

    if price is None:
        return PriceData(
            price=0.0, source="unavailable", timestamp=ts,
            market_status=mkt.status_label, is_live=False,
            delay_seconds=-1, confidence="LOW", symbol=symbol,
        )

    src_name = "Angel One" if src_key == "angel" else "Yahoo Finance"

    if src_key == "angel":
        is_live    = mkt.is_open
        delay      = 0
        confidence = "HIGH"
    else:
        is_live    = False
        # Yahoo Finance has ~15-min delay during market hours; last close is authoritative
        delay      = 900 if mkt.is_open else 0
        confidence = "MEDIUM"

    return PriceData(
        price=float(price), source=src_name, timestamp=ts,
        market_status=mkt.status_label, is_live=is_live,
        delay_seconds=delay, confidence=confidence, symbol=symbol,
    )


# ── Public API ────────────────────────────────────────────────────────────────

def get_market_status() -> MarketStatus:
    """
    Single authoritative NSE market status.

    Delegates entirely to nse_holidays.py (the canonical trading calendar).
    Status ladder (checked in order):
      weekend                          → WEEKEND  ⚫
      weekday + NSE holiday            → HOLIDAY  🔴
      weekday 09:00–09:14              → PRE_MARKET 🟡
      weekday 09:15–15:30              → LIVE      🟢
      weekday 15:31–23:59              → AFTER_MARKET 🟠
      before 09:00                     → CLOSED   ⚫
    """
    now_ist  = _now_ist()
    now_naive = now_ist.replace(tzinfo=None)
    date     = now_naive.date()
    t        = now_naive.time()

    try:
        from nse_holidays import is_holiday, is_weekday, market_open_time, market_close_time
        _holiday  = is_holiday(date)
        _weekday  = is_weekday(date)
        _open     = market_open_time
        _close    = market_close_time
    except ImportError:
        _holiday = False
        _weekday = date.weekday() < 5
        _open    = datetime.time(9, 15)
        _close   = datetime.time(15, 30)

    fmt_date = date.isoformat()
    checked  = _fmt_ist(now_ist)

    if not _weekday:
        return MarketStatus(False, "WEEKEND",      "⚫", fmt_date, checked)
    if _holiday:
        return MarketStatus(False, "HOLIDAY",      "🔴", fmt_date, checked)

    _pre_open = datetime.time(9, 0)

    if _pre_open <= t < _open:
        return MarketStatus(False, "PRE_MARKET",   "🟡", fmt_date, checked)
    if _open <= t <= _close:
        return MarketStatus(True,  "LIVE",         "🟢", fmt_date, checked)
    if t > _close:
        return MarketStatus(False, "AFTER_MARKET", "🟠", fmt_date, checked)

    return MarketStatus(False, "CLOSED", "⚫", fmt_date, checked)


def get_price(symbol: str) -> PriceData:
    """Fetch latest traded price for a single NSE symbol with provenance metadata."""
    try:
        from market_data import get_ltp
        price = get_ltp(symbol)
    except Exception:
        price = None
    return _build_price_data(price, symbol)


def get_price_bulk(symbols: List[str]) -> Dict[str, PriceData]:
    """Fetch latest prices for multiple NSE symbols with provenance metadata."""
    try:
        from market_data import get_ltp_bulk
        raw = get_ltp_bulk(symbols)
    except Exception:
        raw = {}
    return {sym: _build_price_data(raw.get(sym), sym) for sym in symbols}


def get_nifty() -> PriceData:
    """Fetch Nifty 50 index value with provenance metadata."""
    try:
        from market_data import get_nifty as _get_nifty
        data  = _get_nifty()
        price = data.get("price") if isinstance(data, dict) else None
    except Exception:
        price = None
    return _build_price_data(price, "NIFTY50")


def get_vix() -> Optional[PriceData]:
    """Fetch India VIX with provenance metadata. Returns None if unavailable."""
    try:
        from market_data import get_vix as _get_vix
        price = _get_vix()
    except Exception:
        price = None
    if price is None:
        return None
    return _build_price_data(price, "INDIAVIX")
