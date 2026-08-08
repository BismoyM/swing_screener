# ─────────────────────────────────────────────────────────────
# broker_auth.py — Broker Token Manager
#
# Handles daily OAuth token storage, loading, and expiry checks
# for Zerodha, Fyers, Angel One, and Upstox.
#
# Tokens stored in: ~/swing_broker_tokens.json  (gitignored)
# TOTP secrets stored in: credentials.py        (gitignored)
#
# Each broker needs a one-time web login to generate the first token.
# After that, if TOTP is configured, tokens can auto-renew daily.
#
# Usage:
#   from broker_auth import TokenManager
#   tm = TokenManager()
#   tm.save('zerodha', access_token='abc123')
#   token = tm.get('zerodha')   # returns None if expired
# ─────────────────────────────────────────────────────────────

from __future__ import annotations

import json
import os
from datetime import date, datetime
from typing import Dict, Optional

__all__ = ["TokenManager"]

TOKEN_FILE = os.path.expanduser("~/swing_broker_tokens.json")


class TokenManager:
    """
    Persistent token store for all broker sessions.

    Tokens are keyed by broker name. Each entry stores:
        access_token  — the live access token
        date          — YYYY-MM-DD when the token was generated
        extra         — any broker-specific extras (refresh_token, etc.)

    NSE broker tokens expire at 6:00 AM the next day (or midnight).
    A token generated today is considered valid until tomorrow's market open.
    """

    def __init__(self):
        self._data: Dict = self._load()

    def _load(self) -> Dict:
        if os.path.exists(TOKEN_FILE):
            try:
                with open(TOKEN_FILE) as f:
                    return json.load(f)
            except Exception:
                return {}
        return {}

    def _save(self) -> None:
        with open(TOKEN_FILE, "w") as f:
            json.dump(self._data, f, indent=2)
        os.chmod(TOKEN_FILE, 0o600)

    def save(self, broker: str, access_token: str, **extra) -> None:
        """Save a new token for the given broker."""
        self._data[broker] = {
            "access_token": access_token,
            "date":         date.today().isoformat(),
            "extra":        extra,
        }
        self._save()

    def get(self, broker: str) -> Optional[str]:
        """
        Return today's valid access token, or None if missing/expired.
        Tokens are considered expired after midnight (next calendar day).
        """
        entry = self._data.get(broker)
        if not entry:
            return None
        if entry.get("date") != date.today().isoformat():
            return None  # Expired — needs renewal
        return entry.get("access_token")

    def get_extra(self, broker: str, key: str, default=None):
        """Return an extra field from the stored token."""
        entry = self._data.get(broker, {})
        return entry.get("extra", {}).get(key, default)

    def is_valid(self, broker: str) -> bool:
        return self.get(broker) is not None

    def clear(self, broker: str) -> None:
        self._data.pop(broker, None)
        self._save()

    def status(self) -> Dict[str, str]:
        """Return token status for all brokers."""
        today = date.today().isoformat()
        result = {}
        for broker, entry in self._data.items():
            if entry.get("date") == today:
                result[broker] = f"valid (since {entry['date']})"
            else:
                result[broker] = f"expired (was {entry.get('date', '?')})"
        for broker in ["zerodha", "fyers", "angel", "upstox"]:
            if broker not in result:
                result[broker] = "not set"
        return result
