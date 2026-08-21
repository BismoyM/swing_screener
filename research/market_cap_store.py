"""Persistent last-known-good market-cap store (values in Crores).

yfinance's ``Ticker.info`` — the source of ``marketCap`` — intermittently fails
under crumb-401 / rate-limiting and returns no market cap for a symbol that
plainly has one. ``research.evidence_gate`` then parks that symbol as
DATA_INCOMPLETE (rank -1) and one such row flips the whole radar run to PARTIAL.
That is exactly why SYRMA vanished from the shortlist on 2026-08-18 even though
its market cap was fetchable minutes later.

This module remembers the last successfully-fetched market cap per symbol on
disk so a transient null can fall back to a recent real value instead of
disqualifying the company. Market cap barely moves day-to-day, so a slightly
stale value is far better than dropping the symbol from research entirely.

Read-only research aid — never used for order sizing or any trading decision.
The backing file is regenerated locally and is not source (gitignored).
"""

import json
import os
import threading
import time
from typing import Optional

_DEFAULT_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    ".market_cap_store.json",
)
_LOCK = threading.Lock()


def _store_path() -> str:
    """Backing file path; override with RADAR_MARKET_CAP_STORE (used by tests)."""
    return os.environ.get("RADAR_MARKET_CAP_STORE", _DEFAULT_PATH)


def _load() -> dict:
    try:
        with open(_store_path(), "r") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def recall(symbol: str) -> Optional[float]:
    """Return the last-known-good market cap (Crores) for ``symbol``, or None."""
    if not symbol:
        return None
    entry = _load().get(symbol.upper())
    if not isinstance(entry, dict):
        return None
    value = entry.get("market_cap_cr")
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def remember(symbol: str, market_cap_cr) -> None:
    """Persist a freshly-fetched, positive market cap (Crores) for ``symbol``.

    No-ops on missing/non-numeric/non-positive input so a bad value can never
    overwrite a good last-known one. Writes are atomic and serialized so the
    radar's concurrent workers can't corrupt or lose each other's updates.
    """
    if not symbol or market_cap_cr is None:
        return
    try:
        value = float(market_cap_cr)
    except (TypeError, ValueError):
        return
    if value <= 0:
        return
    with _LOCK:
        data = _load()
        data[symbol.upper()] = {
            "market_cap_cr": round(value, 1),
            "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
        }
        path = _store_path()
        tmp = "{}.tmp".format(path)
        try:
            with open(tmp, "w") as fh:
                json.dump(data, fh, indent=2, sort_keys=True)
            os.replace(tmp, path)
        except OSError:
            pass
