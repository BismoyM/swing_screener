"""
tests/test_data_health.py — Angel data-source health detection.

Network-free: the Angel provider's connect/probe are monkeypatched so the health
state machine (HEALTHY / EXPIRED / UNAVAILABLE) is exercised deterministically,
including the self-healing re-login retry on a recoverable stale token.
"""

import os
import sys

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

import market_data as md


def _patch(monkeypatch, *, creds=True, connect=True, ltp=100.0, ok=True):
    monkeypatch.setattr(md, "_angel_credentials_configured", lambda: creds)
    monkeypatch.setattr(md._AngelDataProvider, "_connect",
                        staticmethod(lambda: connect), raising=False)
    monkeypatch.setattr(md._AngelDataProvider, "get_ltp",
                        staticmethod(lambda symbol: ltp), raising=False)
    md._AngelDataProvider._ok = ok


def test_unavailable_when_credentials_missing(monkeypatch):
    _patch(monkeypatch, creds=False)
    assert md.angel_health() == md.ANGEL_UNAVAILABLE


def test_expired_when_configured_but_connect_fails(monkeypatch):
    _patch(monkeypatch, creds=True, connect=False)
    assert md.angel_health() == md.ANGEL_EXPIRED


def test_healthy_when_connected_and_probe_returns_price(monkeypatch):
    _patch(monkeypatch, creds=True, connect=True, ltp=1320.0)
    assert md.angel_health() == md.ANGEL_HEALTHY


def test_healthy_without_probe_when_connected(monkeypatch):
    # probe=False must not require a live fetch.
    _patch(monkeypatch, creds=True, connect=True, ltp=None)
    assert md.angel_health(probe=False) == md.ANGEL_HEALTHY


def test_expired_when_probe_fails_and_reconnect_cannot_recover(monkeypatch):
    # Probe returns no price and the token self-invalidated; a reconnect that
    # still yields no price -> EXPIRED (unrecoverable stale token).
    _patch(monkeypatch, creds=True, connect=True, ltp=None, ok=False)
    assert md.angel_health() == md.ANGEL_EXPIRED


def test_self_heal_reprobe_after_stale_token(monkeypatch):
    # First probe fails on an expired token (ok=False), the retry re-logs in and
    # the second probe succeeds -> HEALTHY (recoverable stale token).
    calls = {"n": 0}

    def _ltp(symbol):
        calls["n"] += 1
        return None if calls["n"] == 1 else 1316.0

    monkeypatch.setattr(md, "_angel_credentials_configured", lambda: True)
    monkeypatch.setattr(md._AngelDataProvider, "_connect",
                        staticmethod(lambda: True), raising=False)
    monkeypatch.setattr(md._AngelDataProvider, "get_ltp",
                        staticmethod(_ltp), raising=False)
    md._AngelDataProvider._ok = False   # first probe sees a self-invalidated token
    assert md.angel_health() == md.ANGEL_HEALTHY
    assert calls["n"] == 2              # re-probed after the reconnect


def test_data_health_dict_shape_and_stale_flag(monkeypatch):
    _patch(monkeypatch, creds=True, connect=True, ltp=100.0)
    h = md.data_health()
    assert h["angel"] == md.ANGEL_HEALTHY
    assert h["price_source"] == "angel"
    assert h["price_stale"] is False
    assert "checked_at" in h

    _patch(monkeypatch, creds=False)
    h2 = md.data_health()
    assert h2["angel"] == md.ANGEL_UNAVAILABLE
    assert h2["price_source"] == "yfinance"
    assert h2["price_stale"] is True
