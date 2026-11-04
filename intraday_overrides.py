#!/usr/bin/env python3
"""intraday_overrides.py -- bounded, revertible override layer for intraday tunables.

WHY THIS EXISTS
---------------
The self-learning stack (learning_engine loop 3, forward_test) has been producing
correct, evidence-backed proposals for weeks -- "stop taking Breakout Watch",
"the ICS 75-84 band is negative", "avoid the 11:00 hour" -- and every one of them
sat unread in ~/learning_shadow.db because there was no lane that could ACT on a
proposal. Loop 5 (apply_engine.py) is that lane, and this module is the surface it
writes to.

DESIGN RULE: source is never edited by automation.
Every automated change is one key in one JSON file, so reverting a bad decision is
deleting a key -- not a git archaeology exercise. The defaults in
intraday_paper_runner.py always remain the human-authored baseline, and deleting
this file restores that baseline exactly.

SAFETY
------
* Only whitelisted parameters may be overridden. Anything else is ignored.
* Every numeric parameter is clamped to a hard bound that automation cannot
  exceed, so even a buggy or hostile proposal cannot set RISK_PCT to 0.9.
* A malformed file is ignored ENTIRELY rather than partially applied -- a
  half-applied config is more dangerous than no config.
* Every mutation is appended to an audit trail with its reason and evidence.

This module has no repo imports: the runner must be able to depend on it without
pulling in the learning stack.
"""
from __future__ import annotations

import json
import os
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

OVERRIDES_PATH = os.path.expanduser("~/intraday_overrides.json")
AUDIT_PATH = os.path.expanduser("~/intraday_overrides_audit.jsonl")

# param -> (min, max, caster). Automation can never move a value outside this.
NUMERIC_BOUNDS: Dict[str, Tuple[float, float, Any]] = {
    "ICS_ENTRY":          (65, 80, int),
    "ICS_ENTRY_MAX":      (70, 100, int),
    "MAX_TRADES_PER_DAY": (1, 8, int),
    "MAX_CONCURRENT":     (1, 5, int),
    "MIN_STOP_PCT":       (0.008, 0.015, float),
    "STOP_PCT":           (0.010, 0.020, float),
    "TARGET_RR":          (1.5, 3.0, float),
    "RISK_PCT":           (0.005, 0.015, float),
}

# Set-valued parameters. Members are free-form strings (setup names) or ints
# (hours), but the collection type is enforced.
SET_PARAMS: Dict[str, str] = {
    "DEPRIORITISED_SETUPS": "str",   # setup names blocked from NEW entries
    "BLOCKED_HOURS": "int",          # hours (0-23) blocked from NEW entries
    "REGIME_BLOCKED": "str",         # market regimes blocked from NEW entries
}

ALLOWED_PARAMS = set(NUMERIC_BOUNDS) | set(SET_PARAMS)


def _clamp(param: str, value: Any) -> Optional[Any]:
    """Coerce and clamp one value, or None if it is unusable."""
    if param in NUMERIC_BOUNDS:
        lo, hi, cast = NUMERIC_BOUNDS[param]
        try:
            v = cast(value)
        except (TypeError, ValueError):
            return None
        return cast(max(lo, min(hi, v)))
    if param in SET_PARAMS:
        if not isinstance(value, (list, tuple, set)):
            return None
        kind = SET_PARAMS[param]
        out = []
        for item in value:
            if kind == "int":
                try:
                    h = int(item)
                except (TypeError, ValueError):
                    continue
                if 0 <= h <= 23:
                    out.append(h)
            else:
                if isinstance(item, str) and item.strip():
                    out.append(item.strip())
        return sorted(set(out), key=str)
    return None


def load(path: Optional[str] = None) -> Dict[str, Any]:
    """Return the active, validated, clamped overrides. Never raises.

    A missing file means "no overrides" (the normal state). A corrupt file is
    treated the same way, loudly, rather than being partially honoured.
    """
    path = path or OVERRIDES_PATH
    if not os.path.exists(path):
        return {}
    try:
        with open(path, "r") as fh:
            raw = json.load(fh)
    except (ValueError, OSError) as exc:
        print("WARNING: ignoring unreadable %s (%s) -- running on baseline "
              "defaults" % (path, exc))
        return {}
    if not isinstance(raw, dict):
        return {}
    values = raw.get("values", raw)
    if not isinstance(values, dict):
        return {}

    clean: Dict[str, Any] = {}
    for param, value in values.items():
        if param not in ALLOWED_PARAMS:
            continue
        coerced = _clamp(param, value)
        if coerced is not None:
            clean[param] = coerced
    return clean


def apply_to(module, path: Optional[str] = None) -> Dict[str, Any]:
    """Apply overrides onto a module's globals. Returns what was applied.

    Set-valued params are applied as the module's existing container type so a
    runner using `in` on a set keeps its behaviour, and are UNIONed with the
    module's current value rather than replacing it: these sets are de-risk
    lists, so an override may only ever add to them. That keeps a human-authored
    entry in the source default from being dropped by an automated value.
    """
    path = path or OVERRIDES_PATH
    applied: Dict[str, Any] = {}
    for param, value in load(path).items():
        if not hasattr(module, param):
            continue
        current = getattr(module, param)
        if isinstance(current, (set, frozenset)):
            value = set(current) | set(value)
        if current == value:
            continue
        setattr(module, param, value)
        applied[param] = value
    return applied


def _append_audit(entry: Dict[str, Any], path: Optional[str] = None) -> None:
    path = path or AUDIT_PATH
    try:
        with open(path, "a") as fh:
            fh.write(json.dumps(entry, sort_keys=True) + "\n")
    except OSError:
        pass


def set_override(param: str, value: Any, reason: str, source_key: str = "",
                 path: Optional[str] = None) -> Optional[Any]:
    """Set one override. Returns the stored (clamped) value, or None if refused."""
    path = path or OVERRIDES_PATH
    if param not in ALLOWED_PARAMS:
        return None
    coerced = _clamp(param, value)
    if coerced is None:
        return None

    blob: Dict[str, Any] = {"values": {}, "meta": {}}
    if os.path.exists(path):
        try:
            with open(path, "r") as fh:
                existing = json.load(fh)
            if isinstance(existing, dict):
                blob["values"] = existing.get("values", {}) or {}
                blob["meta"] = existing.get("meta", {}) or {}
        except (ValueError, OSError):
            pass

    previous = blob["values"].get(param)
    blob["values"][param] = coerced
    blob["meta"][param] = {
        "reason": reason,
        "source_key": source_key,
        "previous": previous,
        "set_at": datetime.now().isoformat(timespec="seconds"),
    }
    tmp = path + ".tmp"
    with open(tmp, "w") as fh:
        json.dump(blob, fh, indent=2, sort_keys=True)
    os.replace(tmp, path)

    _append_audit({"action": "set", "param": param, "value": coerced,
                   "previous": previous, "reason": reason,
                   "source_key": source_key,
                   "at": datetime.now().isoformat(timespec="seconds")})
    return coerced


def clear_override(param: str, reason: str = "", path: Optional[str] = None) -> bool:
    """Remove one override, restoring the human-authored default."""
    path = path or OVERRIDES_PATH
    if not os.path.exists(path):
        return False
    try:
        with open(path, "r") as fh:
            blob = json.load(fh)
    except (ValueError, OSError):
        return False
    values = blob.get("values", {}) if isinstance(blob, dict) else {}
    if param not in values:
        return False
    previous = values.pop(param)
    blob.get("meta", {}).pop(param, None)
    tmp = path + ".tmp"
    with open(tmp, "w") as fh:
        json.dump(blob, fh, indent=2, sort_keys=True)
    os.replace(tmp, path)

    _append_audit({"action": "clear", "param": param, "previous": previous,
                   "reason": reason,
                   "at": datetime.now().isoformat(timespec="seconds")})
    return True


def meta(path: Optional[str] = None) -> Dict[str, Any]:
    """Per-param provenance: why it was set, when, and what it replaced."""
    path = path or OVERRIDES_PATH
    if not os.path.exists(path):
        return {}
    try:
        with open(path, "r") as fh:
            blob = json.load(fh)
    except (ValueError, OSError):
        return {}
    return blob.get("meta", {}) if isinstance(blob, dict) else {}


def audit_trail(limit: int = 50, path: Optional[str] = None) -> List[Dict[str, Any]]:
    """Most recent override mutations, newest last."""
    path = path or AUDIT_PATH
    if not os.path.exists(path):
        return []
    out: List[Dict[str, Any]] = []
    try:
        with open(path, "r") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    out.append(json.loads(line))
                except ValueError:
                    continue
    except OSError:
        return []
    return out[-limit:]


if __name__ == "__main__":
    active = load()
    provenance = meta()
    if not active:
        print("No overrides active -- running on baseline defaults.")
    else:
        print("Active intraday overrides:")
        for k, v in sorted(active.items()):
            info = provenance.get(k, {})
            print("  %-22s = %-28s  (%s)" % (k, v, info.get("reason", "no reason recorded")))
    trail = audit_trail(10)
    if trail:
        print("\nRecent changes:")
        for e in trail:
            print("  %s  %-5s %-22s -> %s" % (e.get("at", "?"), e.get("action", "?"),
                                              e.get("param", "?"), e.get("value", "(cleared)")))
