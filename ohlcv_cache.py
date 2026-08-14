"""
ohlcv_cache.py — Disk cache for OHLCV data.

Cache key: (days, interval, IST_date)  →  ohlcv_cache/ohlcv_{days}d_{interval}_{date}.pkl
Same-IST-day TTL: a cache written today is valid for the entire IST calendar day.

Public API used by market_data.py:
    save(data, days, interval)
    load(symbols, days, interval) -> (cached_dict, missing_list)
    get_invalid_symbols()         -> dict
    mark_invalid(symbol, reason)
    is_invalid(symbol)            -> bool

Also exported for strategy_center_ui.py:
    _CACHE_DIR   (module-level str)
    _ist_today() (private helper)
"""

from __future__ import annotations

import json
import logging
import os
import pickle
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional, Tuple

import pandas as pd

logger = logging.getLogger(__name__)

_IST = timezone(timedelta(hours=5, minutes=30))
_CACHE_DIR = os.path.join(os.path.dirname(__file__), "ohlcv_cache")
_INVALID_PATH = os.path.join(_CACHE_DIR, "invalid_symbols.json")

os.makedirs(_CACHE_DIR, exist_ok=True)


def _ist_today() -> str:
    return datetime.now(_IST).strftime("%Y-%m-%d")


def _cache_path(days: int, interval: str, date_str: str) -> str:
    return os.path.join(_CACHE_DIR, f"ohlcv_{days}d_{interval}_{date_str}.pkl")


# ── invalid symbols registry ──────────────────────────────────────────────────

def get_invalid_symbols() -> Dict[str, str]:
    """Return permanently invalid symbols {symbol: reason}."""
    if not os.path.exists(_INVALID_PATH):
        return {}
    try:
        with open(_INVALID_PATH) as f:
            return json.load(f)
    except Exception:
        return {}


def is_invalid(symbol: str) -> bool:
    return symbol in get_invalid_symbols()


def mark_invalid(symbol: str, reason: str) -> None:
    """Permanently register a symbol as invalid (persists across runs)."""
    invalid = get_invalid_symbols()
    if symbol not in invalid:
        invalid[symbol] = reason
        try:
            with open(_INVALID_PATH, "w") as f:
                json.dump(invalid, f, indent=2)
            logger.info("ohlcv_cache: marked %s invalid — %s", symbol, reason)
        except Exception as exc:
            logger.warning("ohlcv_cache: could not persist invalid symbol %s: %s", symbol, exc)


# ── cache read / write ────────────────────────────────────────────────────────

def load(
    symbols: List[str],
    days: int,
    interval: str,
) -> Tuple[Dict[str, pd.DataFrame], List[str]]:
    """
    Load today's cache for `symbols`.

    Returns:
        (cached_dict, missing_list)
        cached_dict: symbols that were in cache
        missing_list: symbols not in cache (need fetching)
    """
    today = _ist_today()
    path = _cache_path(days, interval, today)

    if not os.path.exists(path):
        logger.debug("ohlcv_cache: miss (no cache file for %s)", today)
        return {}, list(symbols)

    try:
        with open(path, "rb") as f:
            store: Dict[str, pd.DataFrame] = pickle.load(f)
    except Exception as exc:
        logger.warning("ohlcv_cache: corrupt cache file, ignoring: %s", exc)
        return {}, list(symbols)

    cached = {s: store[s] for s in symbols if s in store}
    missing = [s for s in symbols if s not in store]
    logger.info(
        "ohlcv_cache: %d hits, %d misses  (key: %sd %s %s)",
        len(cached), len(missing), days, interval, today,
    )
    return cached, missing


def save(
    data: Dict[str, pd.DataFrame],
    days: int,
    interval: str,
) -> None:
    """
    Merge `data` into today's cache file.

    Existing entries for other symbols are preserved (incremental merge).
    """
    if not data:
        return
    today = _ist_today()
    path = _cache_path(days, interval, today)

    store: Dict[str, pd.DataFrame] = {}
    if os.path.exists(path):
        try:
            with open(path, "rb") as f:
                store = pickle.load(f)
        except Exception:
            store = {}

    store.update(data)
    try:
        with open(path, "wb") as f:
            pickle.dump(store, f, protocol=pickle.HIGHEST_PROTOCOL)
        logger.debug("ohlcv_cache: saved %d symbols → %s", len(data), path)
    except Exception as exc:
        logger.warning("ohlcv_cache: save failed: %s", exc)
