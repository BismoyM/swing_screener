"""nifty_constituents.py — Live Nifty 50/100/200/500 constituent fetcher.

Fetches current index membership from NSE archives CSV endpoints.
Caches locally for 24h. Falls back to bundled CSVs when NSE is unreachable.

Does NOT modify WATCHLIST, config.py, scoring, or any strategy logic.

Public API:
    get_nifty50(force_refresh=False)   → frozenset[str]
    get_nifty100(force_refresh=False)  → frozenset[str]
    get_nifty200(force_refresh=False)  → frozenset[str]
    get_nifty500(force_refresh=False)  → frozenset[str]
    get_all(force_refresh=False)       → dict[str, frozenset[str]]
    cache_stats()                       → dict
"""

from __future__ import annotations

import csv
import io
import json
import logging
import os
from datetime import datetime, timedelta
from typing import Dict, FrozenSet, Optional

import requests

logger = logging.getLogger(__name__)

_DIR = os.path.dirname(os.path.abspath(__file__))
_CACHE_FILE = os.path.join(_DIR, "nifty_constituents_cache.json")
_DATA_DIR = os.path.join(_DIR, "data")
_CACHE_TTL_HOURS = 24

_NSE_CSV_URLS = {
    "nifty50":  "https://archives.nseindia.com/content/indices/ind_nifty50list.csv",
    "nifty100": "https://archives.nseindia.com/content/indices/ind_nifty100list.csv",
    "nifty200": "https://archives.nseindia.com/content/indices/ind_nifty200list.csv",
    "nifty500": "https://archives.nseindia.com/content/indices/ind_nifty500list.csv",
}

_FALLBACK_FILES = {
    "nifty50":  os.path.join(_DATA_DIR, "fallback_nifty50.csv"),
    "nifty100": os.path.join(_DATA_DIR, "fallback_nifty100.csv"),
    "nifty200": os.path.join(_DATA_DIR, "fallback_nifty200.csv"),
    "nifty500": os.path.join(_DATA_DIR, "fallback_nifty500.csv"),
}

_INDEX_KEYS = ("nifty50", "nifty100", "nifty200", "nifty500")

# Module-level runtime cache (cleared by force_refresh)
_cache: Optional[Dict[str, FrozenSet[str]]] = None
_cache_source: str = ""
_cache_time: Optional[datetime] = None


# ─────────────────────────────────────────────────────────────────────────────
# Internal helpers
# ─────────────────────────────────────────────────────────────────────────────

def _parse_csv(text: str) -> FrozenSet[str]:
    """Parse NSE constituent CSV → frozenset of bare NSE symbols.

    Handles both the full NSE format (Company Name, Industry, Symbol, ...) and
    the minimal single-column format (Symbol) used by the bundled fallback files.
    """
    symbols = set()
    reader = csv.DictReader(io.StringIO(text.strip()))
    for row in reader:
        sym = (row.get("Symbol") or row.get("SYMBOL") or "").strip().upper()
        if sym:
            symbols.add(sym)
    return frozenset(symbols)


def _nse_session() -> requests.Session:
    """Return a session with NSE cookie (homepage visit primes cookies)."""
    session = requests.Session()
    session.headers.update({
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 Chrome/120 Safari/537.36"
        ),
        "Accept": "*/*",
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": "https://www.nseindia.com/",
    })
    try:
        session.get("https://www.nseindia.com", timeout=10)
    except Exception:
        pass  # proceed without cookie — archives may still respond
    return session


def _fetch_live() -> Optional[Dict[str, FrozenSet[str]]]:
    """Fetch all four index CSVs from NSE archives.

    Returns a fully-populated dict on success, None on any failure.
    """
    result: Dict[str, FrozenSet[str]] = {}
    try:
        session = _nse_session()
        for key, url in _NSE_CSV_URLS.items():
            resp = session.get(url, timeout=15)
            resp.raise_for_status()
            parsed = _parse_csv(resp.text)
            if not parsed:
                logger.debug("Empty parse for %s — aborting live fetch", key)
                return None
            result[key] = parsed
    except Exception as exc:
        logger.debug("NSE live constituent fetch failed: %s", exc)
        return None
    return result if len(result) == len(_INDEX_KEYS) else None


def _read_fallback() -> Dict[str, FrozenSet[str]]:
    """Read bundled fallback CSV files. Never raises — returns frozenset() on any error."""
    result: Dict[str, FrozenSet[str]] = {}
    for key, path in _FALLBACK_FILES.items():
        try:
            with open(path, encoding="utf-8") as f:
                result[key] = _parse_csv(f.read())
        except Exception as exc:
            logger.debug("Could not read fallback %s: %s", key, exc)
            result[key] = frozenset()
    return result


def _load_disk_cache(allow_stale: bool = False) -> Optional[Dict[str, FrozenSet[str]]]:
    """Load the on-disk JSON cache.

    Returns None if the file is missing, corrupt, or (when allow_stale=False) expired.
    """
    try:
        with open(_CACHE_FILE, encoding="utf-8") as f:
            data = json.load(f)
        fetched_at = datetime.fromisoformat(data["fetched_at"])
        if not allow_stale and (datetime.now() - fetched_at) > timedelta(hours=_CACHE_TTL_HOURS):
            return None
        return {k: frozenset(data[k]) for k in _INDEX_KEYS if k in data}
    except Exception:
        return None


def _save_disk_cache(data: Dict[str, FrozenSet[str]]) -> None:
    """Persist index data to the on-disk JSON cache."""
    try:
        payload: dict = {"fetched_at": datetime.now().isoformat()}
        for k in _INDEX_KEYS:
            payload[k] = sorted(data.get(k, []))
        with open(_CACHE_FILE, "w", encoding="utf-8") as f:
            json.dump(payload, f)
    except Exception as exc:
        logger.debug("Failed to write constituent cache: %s", exc)


# ─────────────────────────────────────────────────────────────────────────────
# Core loading logic (4-tier fallback)
# ─────────────────────────────────────────────────────────────────────────────

def _get_data(force_refresh: bool = False) -> Dict[str, FrozenSet[str]]:
    """Return constituent data, populating the module-level cache.

    Fetch order:
      1. Module-level runtime cache (skipped when force_refresh=True)
      2. Fresh on-disk cache (within 24h TTL)
      3. Live NSE archives CSV fetch
      4. Stale on-disk cache (any age — beats bundled fallback if available)
      5. Bundled fallback CSVs
    """
    global _cache, _cache_source, _cache_time

    if not force_refresh and _cache is not None:
        return _cache

    # Tier 2: fresh disk cache
    if not force_refresh:
        cached = _load_disk_cache(allow_stale=False)
        if cached:
            _cache = cached
            _cache_source = "disk_cache"
            _cache_time = datetime.now()
            return _cache

    # Tier 3: live NSE fetch
    live = _fetch_live()
    if live:
        _save_disk_cache(live)
        _cache = live
        _cache_source = "live"
        _cache_time = datetime.now()
        return _cache

    # Tier 4: stale disk cache
    stale = _load_disk_cache(allow_stale=True)
    if stale:
        _cache = stale
        _cache_source = "stale_cache"
        _cache_time = datetime.now()
        logger.warning(
            "nifty_constituents: live fetch failed — using stale cache"
        )
        return _cache

    # Tier 5: bundled fallback CSVs
    fb = _read_fallback()
    _cache = fb
    _cache_source = "bundled_fallback"
    _cache_time = datetime.now()
    logger.warning(
        "nifty_constituents: using bundled fallback CSVs "
        "(live fetch and disk cache both unavailable)"
    )
    return _cache


# ─────────────────────────────────────────────────────────────────────────────
# Public API
# ─────────────────────────────────────────────────────────────────────────────

def get_nifty50(force_refresh: bool = False) -> FrozenSet[str]:
    """Return current Nifty 50 constituent NSE symbols."""
    return _get_data(force_refresh).get("nifty50", frozenset())


def get_nifty100(force_refresh: bool = False) -> FrozenSet[str]:
    """Return current Nifty 100 constituent NSE symbols."""
    return _get_data(force_refresh).get("nifty100", frozenset())


def get_nifty200(force_refresh: bool = False) -> FrozenSet[str]:
    """Return current Nifty 200 constituent NSE symbols."""
    return _get_data(force_refresh).get("nifty200", frozenset())


def get_nifty500(force_refresh: bool = False) -> FrozenSet[str]:
    """Return current Nifty 500 constituent NSE symbols."""
    return _get_data(force_refresh).get("nifty500", frozenset())


def get_all(force_refresh: bool = False) -> Dict[str, FrozenSet[str]]:
    """Return all four indices as a dict keyed by 'nifty50', 'nifty100', etc."""
    return dict(_get_data(force_refresh))


def cache_stats() -> dict:
    """Return metadata about the current data source and counts."""
    data = _get_data()
    return {
        "source":         _cache_source,
        "fetched_at":     _cache_time.isoformat() if _cache_time else None,
        "nifty50_count":  len(data.get("nifty50", frozenset())),
        "nifty100_count": len(data.get("nifty100", frozenset())),
        "nifty200_count": len(data.get("nifty200", frozenset())),
        "nifty500_count": len(data.get("nifty500", frozenset())),
        "cache_file":     _CACHE_FILE,
    }


# ─────────────────────────────────────────────────────────────────────────────
# CLI smoke test
# ─────────────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    logging.basicConfig(level=logging.DEBUG)
    stats = cache_stats()
    print(f"\nNifty Constituent Fetcher")
    print(f"  Source     : {stats['source']}")
    print(f"  Nifty  50  : {stats['nifty50_count']} stocks")
    print(f"  Nifty 100  : {stats['nifty100_count']} stocks")
    print(f"  Nifty 200  : {stats['nifty200_count']} stocks")
    print(f"  Nifty 500  : {stats['nifty500_count']} stocks")
    print(f"\nSample Nifty 50: {sorted(get_nifty50())[:5]}")
