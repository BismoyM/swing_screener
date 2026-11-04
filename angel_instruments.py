# ─────────────────────────────────────────────────────────────
# angel_instruments.py — Angel One NSE Instrument Master Cache
#
# Downloads Angel One's NSE equity scrip master once per day and
# caches it locally for O(1) symbol → instrument-token lookup.
# Replaces the slow and unreliable searchScrip() API call.
#
# Public URL (no auth needed):
#   https://margincalculator.angelbroking.com/OpenAPI_File/files/OpenAPIScripMaster.json
#
# Cache file: ~/angel_instruments_YYYY-MM-DD.json  (auto-cleared daily)
#
# Usage:
#   from angel_instruments import get_symbol_token, refresh_instrument_cache
#   token = get_symbol_token("RELIANCE")    # → "2885"
#   token = get_symbol_token("INFY")        # → "1594"
#   refresh_instrument_cache()              # force re-download
#
# Architecture tier: DATA
# ─────────────────────────────────────────────────────────────

from __future__ import annotations

import json
import logging
import os
import urllib.request
from datetime import date
from typing import Dict, Optional, List

logger = logging.getLogger(__name__)

__all__ = [
    "get_symbol_token",
    "get_instrument_info",
    "get_all_nse_equity",
    "refresh_instrument_cache",
    "is_cache_fresh",
]

# ── Config ─────────────────────────────────────────────────────────────────────

SCRIP_MASTER_URL = (
    "https://margincalculator.angelbroking.com/OpenAPI_File/files/OpenAPIScripMaster.json"
)
CACHE_DIR  = os.path.expanduser("~")
_cache_file  = os.path.join(CACHE_DIR, f"angel_instruments_{date.today().isoformat()}.json")

# In-memory lookup: "RELIANCE" → {"token": "2885", "symbol": "RELIANCE", ...}
_symbol_map: Dict[str, Dict] = {}
_loaded     = False


# ── Cache helpers ──────────────────────────────────────────────────────────────

def _cache_path() -> str:
    return os.path.join(CACHE_DIR, f"angel_instruments_{date.today().isoformat()}.json")


def is_cache_fresh() -> bool:
    """Return True if today's instrument cache exists on disk."""
    return os.path.exists(_cache_path())


def _clean_old_caches() -> None:
    """Remove instrument cache files older than today (keep disk clean)."""
    today_file = _cache_path()
    for fname in os.listdir(CACHE_DIR):
        if fname.startswith("angel_instruments_") and fname.endswith(".json"):
            full = os.path.join(CACHE_DIR, fname)
            if full != today_file:
                try:
                    os.remove(full)
                except OSError:
                    pass


# ── Download ───────────────────────────────────────────────────────────────────

def _download_master() -> List[Dict]:
    """
    Download Angel One's full NSE scrip master JSON.
    Returns list of instrument dicts.
    """
    req = urllib.request.Request(
        SCRIP_MASTER_URL,
        headers={"User-Agent": "swing-screener/2.0"},
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        raw = resp.read()

    data = json.loads(raw)
    if not isinstance(data, list):
        raise ValueError(f"Unexpected scrip master format: {type(data)}")
    return data


def _build_symbol_map(instruments: List[Dict]) -> Dict[str, Dict]:
    """
    Build symbol → instrument dict from full master.
    Filters to NSE equity (exch_seg=NSE, instrumenttype=EQ or '' or 'AMXIDX').
    Falls back to AMXIDX for index tokens.
    Prefers EQ suffix for equity stocks.
    """
    symbol_map: Dict[str, Dict] = {}

    for item in instruments:
        exch  = item.get("exch_seg", "")
        itype = item.get("instrumenttype", "")
        sym   = item.get("symbol", "").strip()

        if exch != "NSE":
            continue

        # NSE equity: instrumenttype is "" (blank) or "EQ" for stocks
        # Skip options, futures, index derivatives
        if itype in ("OPTIDX", "OPTFUT", "FUTIDX", "FUTSTK", "OPTSTK"):
            continue

        # Skip symbols that look like derivatives (have date + CE/PE suffix)
        # e.g. NIFTY24JUL24000CE
        if len(sym) > 15 and (sym.endswith("CE") or sym.endswith("PE")):
            continue

        # Normalise: strip "-EQ" suffix that some symbols have
        base_sym = sym.removesuffix("-EQ")

        entry = {
            "token":      item.get("token", ""),
            "symbol":     sym,
            "base_symbol": base_sym,
            "name":       item.get("name", ""),
            "exch_seg":   exch,
            "itype":      itype,
            "lotsize":    int(item.get("lotsize", 1) or 1),
            "tick_size":  float(item.get("tick_size", 0.05) or 0.05),
        }

        # Use base_sym as primary key; prefer EQ-type over index
        if base_sym not in symbol_map or itype == "EQ":
            symbol_map[base_sym] = entry

    return symbol_map


# ── Public API ─────────────────────────────────────────────────────────────────

def _latest_stale_cache() -> Optional[str]:
    """Newest instrument cache from a PREVIOUS day, if any."""
    today_file = _cache_path()
    old = [
        os.path.join(CACHE_DIR, f)
        for f in os.listdir(CACHE_DIR)
        if f.startswith("angel_instruments_") and f.endswith(".json")
        and os.path.join(CACHE_DIR, f) != today_file
    ]
    return max(old, key=os.path.getmtime) if old else None


def _ensure_loaded() -> None:
    """Load instrument map from disk cache or download fresh if missing."""
    global _symbol_map, _loaded

    if _loaded and _symbol_map:
        return

    cache = _cache_path()

    # Load from today's cache if it exists
    if os.path.exists(cache):
        try:
            with open(cache) as f:
                raw = json.load(f)
            _symbol_map = raw
            _loaded = True
            logger.debug("Angel instruments loaded from cache (%d symbols)", len(_symbol_map))
            return
        except Exception as e:
            logger.warning("Failed to load instrument cache: %s", e)

    # Download fresh. If that fails, fall back to the most recent older cache
    # rather than re-downloading on every single call: instrument tokens change
    # rarely, so a day-old map is far better than none. Without this, one
    # unreachable scrip-master endpoint made every caller retry a 30s download
    # (526 attempts in a single session), stalling the whole intraday scan loop.
    try:
        refresh_instrument_cache()
    except Exception as exc:  # noqa: BLE001
        stale = _latest_stale_cache()
        if not stale:
            raise
        try:
            with open(stale) as f:
                _symbol_map = json.load(f)
        except Exception:
            raise exc
        _loaded = True
        logger.warning(
            "Scrip-master download failed (%s) — using stale cache %s (%d symbols)",
            exc, os.path.basename(stale), len(_symbol_map),
        )


def refresh_instrument_cache() -> int:
    """
    Force-download the Angel One NSE instrument master and rebuild cache.
    Returns number of symbols loaded.
    Called automatically once per day, or manually before market open.
    """
    global _symbol_map, _loaded

    logger.info("Downloading Angel One instrument master …")
    instruments = _download_master()
    _symbol_map = _build_symbol_map(instruments)
    _loaded = True

    # Persist to disk
    cache = _cache_path()
    with open(cache, "w") as f:
        json.dump(_symbol_map, f)

    _clean_old_caches()
    logger.info("Angel instruments cached: %d NSE symbols → %s", len(_symbol_map), cache)
    return len(_symbol_map)


# NSE cash-market series suffixes Angel stores in its scrip master. EQ is the
# normal rolling segment (stored bare, e.g. "RELIANCE"); BE/BZ/BT are the
# trade-to-trade / surveillance series (e.g. Ganesh Benzoplast trades as
# "GANESHBE-BE", token 5617); ST/SM are SME segments. Resolving only bare + -EQ
# silently dropped every BE/ST holding from the live price feed (LTP showed "—").
# Order matters: bare (EQ) first so a normal EQ name never mis-resolves to a
# same-named BE scrip.
_NSE_SERIES_SUFFIXES = ("", "-EQ", "-BE", "-BZ", "-BT", "-ST", "-SM")


def get_instrument_info(symbol: str) -> Optional[Dict]:
    """
    Return full instrument info dict for a symbol, trying each NSE series suffix.
    Keys: token, symbol, base_symbol, name, exch_seg, itype, lotsize, tick_size
    """
    _ensure_loaded()
    sym = symbol.strip().upper().removesuffix("-EQ")
    for suffix in _NSE_SERIES_SUFFIXES:
        entry = _symbol_map.get(f"{sym}{suffix}")
        if entry:
            return entry
    return None


def get_symbol_token(symbol: str) -> Optional[str]:
    """
    Return the Angel One instrument token for an NSE equity symbol.

    Resolves across NSE cash series (EQ, BE, BZ, BT, ST, SM), so trade-to-trade
    and SME names resolve too — not just the normal EQ segment.

    Args:
        symbol: NSE trading symbol e.g. "RELIANCE", "INFY", "GANESHBE"

    Returns:
        Token string (e.g. "2885") or None if not found.

    Example:
        >>> get_symbol_token("RELIANCE")
        '2885'
    """
    entry = get_instrument_info(symbol)
    return entry["token"] if entry else None


def get_all_nse_equity() -> List[Dict]:
    """
    Return all NSE equity instruments as a list of dicts.
    Useful for building a universe of tradeable stocks.
    """
    _ensure_loaded()
    return list(_symbol_map.values())


# ── CLI helper ─────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import sys

    cmd = sys.argv[1] if len(sys.argv) > 1 else "status"

    if cmd == "refresh":
        n = refresh_instrument_cache()
        print(f"✅ Downloaded {n:,} NSE symbols")

    elif cmd == "lookup":
        symbol = sys.argv[2] if len(sys.argv) > 2 else "RELIANCE"
        info = get_instrument_info(symbol)
        if info:
            print(f"{symbol}: token={info['token']}  name={info['name']}  itype={info['itype']}")
        else:
            print(f"❌ {symbol} not found in instrument master")

    elif cmd == "status":
        if is_cache_fresh():
            _ensure_loaded()
            print(f"✅ Cache fresh ({len(_symbol_map):,} symbols) — {_cache_path()}")
        else:
            print(f"⚠  No cache for today. Run: python3 angel_instruments.py refresh")

    else:
        print("Usage: python3 angel_instruments.py [refresh|lookup SYMBOL|status]")
