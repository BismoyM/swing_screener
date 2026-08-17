"""
killswitch_state.py — terminal-LOCAL kill-switch override.

The real broker kill switch lives in the swing_screener platform DB
(broker_safety.KillSwitch, table `paper_settings`). That store is READ-ONLY for
this terminal — we never write to the platform. So the terminal keeps its OWN
persisted override here. Behaviour:

  * If no local override file exists, the effective state MIRRORS the real
    platform status (controlled_by="platform").
  * Once the user toggles the switch from the terminal, we persist the override
    locally and it takes precedence (controlled_by="terminal") until cleared.

This gates only terminal-initiated actions/UI — it can never arm or disarm the
real broker safety in the platform.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional

_STATE_FILE = Path(__file__).parent / "killswitch_state.json"


def _read_local() -> Optional[Dict[str, Any]]:
    try:
        return json.loads(_STATE_FILE.read_text())
    except Exception:
        return None


def get_state(platform_status: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Effective kill-switch state = local override (if any) else platform status."""
    platform_status = platform_status or {}
    platform = {
        "active": bool(platform_status.get("active")),
        "reason": platform_status.get("reason") or "",
        "timestamp": platform_status.get("timestamp"),
    }
    local = _read_local()
    if local is not None:
        eff = {
            "active": bool(local.get("active")),
            "reason": local.get("reason") or "",
            "timestamp": local.get("timestamp"),
            "controlled_by": "terminal",
        }
    else:
        eff = {**platform, "controlled_by": "platform"}
    eff["platform_active"] = platform["active"]
    eff["platform_reason"] = platform["reason"]
    eff["platform_timestamp"] = platform["timestamp"]
    eff["source"] = "live" if platform_status else "unavailable"
    return eff


def set_state(active: bool, reason: str = "") -> Dict[str, Any]:
    active = bool(active)
    if not reason:
        reason = "Trading halted from terminal" if active else "Trading re-armed from terminal"
    st = {
        "active": active,
        "reason": reason,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "source": "terminal",
    }
    _STATE_FILE.write_text(json.dumps(st, indent=2))
    return st


def clear_override() -> None:
    try:
        _STATE_FILE.unlink()
    except FileNotFoundError:
        pass
