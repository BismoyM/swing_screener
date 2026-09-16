"""Read-only feed builder for the terminal's 52-Week Levels page.

Mirrors the data assembly in ``tab_52week.py`` so the React terminal shows the
same content as the Streamlit dashboard. All logic lives in ``levels_52w``;
this module only invokes ``scan()`` and reshapes the result for the API. It
never writes, scores, or alters any engine.

Why a subprocess rather than a direct import: ``levels_52w`` pulls in pandas
(via fetch/technical), and the terminal's backend venv deliberately does not
carry the scientific stack — only the swing_screener venv does. This is the
same reason ``live_bridge`` shells out. ``radar_feed`` can import directly
because ``outcome_store`` is pure stdlib.

No demo/fallback data is served. A failure is reported in the payload's own
``error`` field with empty tables, so the UI renders an honest data-health
state. Fabricated 52-week extremes would be worse than showing nothing,
because a made-up "AT_HIGH" is indistinguishable from a real one.
"""
from __future__ import annotations

import json
import logging
import subprocess
import time
from typing import Any, Dict, Optional

import live_bridge as _lb

logger = logging.getLogger(__name__)

# 52-week extremes move slowly and the underlying OHLCV is served from the cache
# the daily screener fills (a full ~1100-symbol scan costs ~3s warm). A short TTL
# keeps the page responsive without ever masking a new session.
_TTL_SECONDS = 300

# Generous relative to the ~3s warm path: a cold price cache makes get_ohlcv do
# real work, and a timeout here yields an honest error rather than a partial table.
_TIMEOUT = 120

_SENTINEL = "<<<NSE_JSON>>>"

_cache: Dict[str, Any] = {}

_SCAN_SCRIPT = r"""
import json, sys
out = {"ok": False, "error": None, "data": None}
try:
    from levels_52w import scan
    out["data"] = scan()
    out["ok"] = True
except Exception as exc:
    out["error"] = "%s: %s" % (type(exc).__name__, exc)


def _plain(value):
    '''Coerce numpy/pandas scalars the JSON encoder would otherwise reject.

    Returning None for a value we cannot represent is deliberate: the UI prints
    an em dash for None and never substitutes 0, because a zero distance from
    the 52-week high genuinely means "at the high".'''
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    for attr in ("item", "isoformat"):
        if hasattr(value, attr):
            try:
                return _plain(getattr(value, attr)())
            except Exception:
                pass
    if isinstance(value, dict):
        return {str(k): _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    try:
        json.dumps(value)
        return value
    except Exception:
        return None


sys.stdout.write("<<<NSE_JSON>>>" + json.dumps(_plain(out)))
"""


def _empty(error: Optional[str]) -> Dict[str, Any]:
    """A scan()-shaped result for when the scan could not run at all."""
    return {
        "highs": [], "lows": [],
        "at_pct": None, "near_pct": None,
        "scanned": 0, "eligible": 0, "skipped_short_history": 0,
        "data_timestamp": None, "source": None, "error": error,
        "session_partial": False, "volume_asof": None, "stale_symbols": 0,
        "counts": {"at_high": 0, "near_high": 0, "at_low": 0, "near_low": 0},
    }


def _run_scan() -> Dict[str, Any]:
    ss_dir = _lb.SS_DIR
    if ss_dir is None:
        return _empty("swing_screener directory not found — 52-week levels need "
                      "its price cache and pandas environment")

    py = _lb._resolve_python(ss_dir)
    try:
        proc = subprocess.run(
            [py, "-c", _SCAN_SCRIPT],
            cwd=str(ss_dir),
            capture_output=True,
            text=True,
            timeout=_TIMEOUT,
        )
    except subprocess.TimeoutExpired:
        return _empty("52-week scan timed out after %ds" % _TIMEOUT)
    except Exception as exc:
        return _empty("%s: %s" % (type(exc).__name__, exc))

    out = proc.stdout or ""
    idx = out.find(_SENTINEL)
    if idx == -1:
        tail = (proc.stderr or out)[-300:].strip()
        return _empty("scan produced no JSON (rc=%s): %s" % (proc.returncode, tail))

    try:
        envelope = json.loads(out[idx + len(_SENTINEL):])
    except Exception as exc:
        return _empty("could not parse scan output: %s" % exc)

    if not envelope.get("ok") or not isinstance(envelope.get("data"), dict):
        return _empty(envelope.get("error") or "scan returned no data")

    payload = envelope["data"]
    payload["counts"] = {
        "at_high": sum(1 for r in payload.get("highs", []) if r.get("band") == "AT_HIGH"),
        "near_high": sum(1 for r in payload.get("highs", []) if r.get("band") == "NEAR_HIGH"),
        "at_low": sum(1 for r in payload.get("lows", []) if r.get("band") == "AT_LOW"),
        "near_low": sum(1 for r in payload.get("lows", []) if r.get("band") == "NEAR_LOW"),
    }
    return payload


def get_levels_52w(force: bool = False) -> Dict[str, Any]:
    """Return the 52-week high/low scan for the terminal.

    Never raises: a failure is reported in the payload's ``error`` field with
    empty tables, which the page renders as a data-health state.
    """
    now = time.time()
    hit = _cache.get("payload")
    if hit and not force and (now - hit[0] < _TTL_SECONDS):
        return hit[1]

    payload = _run_scan()
    if payload.get("error"):
        logger.warning("52w feed unavailable: %s", payload["error"])
        # Not cached: a transient failure should be retried on the next request
        # rather than pinned for the whole TTL.
        return payload

    _cache["payload"] = (now, payload)
    return payload
