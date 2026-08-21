"""Tests for the last-known-good market-cap store and its resolver wiring.

Guards the SYRMA regression: a transient yfinance ``Ticker.info`` failure must no
longer null a symbol's market cap (which buries it as DATA_INCOMPLETE and flips
the run to PARTIAL). Fully offline — the store is redirected to a tmp file.
"""
import importlib

import pytest

from research import market_cap_store as store
from services import multibagger_service as m


@pytest.fixture(autouse=True)
def _isolated_store(tmp_path, monkeypatch):
    """Redirect the store to a throwaway file so tests never touch repo root."""
    monkeypatch.setenv("RADAR_MARKET_CAP_STORE", str(tmp_path / "mcap.json"))
    yield


# ── store round-trip ─────────────────────────────────────────────────────────
def test_remember_then_recall():
    assert store.recall("SYRMA") is None
    store.remember("SYRMA", 27724.5)
    assert store.recall("SYRMA") == 27724.5


def test_recall_is_case_insensitive():
    store.remember("syrma", 100.0)
    assert store.recall("SYRMA") == 100.0
    assert store.recall("Syrma") == 100.0


def test_remember_ignores_bad_values():
    store.remember("X", None)
    store.remember("X", 0)
    store.remember("X", -5)
    store.remember("X", "not-a-number")
    assert store.recall("X") is None


def test_remember_does_not_clobber_good_with_bad():
    store.remember("X", 500.0)
    store.remember("X", None)      # transient null must not erase last-known
    store.remember("X", 0)
    assert store.recall("X") == 500.0


def test_persists_across_module_reload(tmp_path, monkeypatch):
    path = str(tmp_path / "persist.json")
    monkeypatch.setenv("RADAR_MARKET_CAP_STORE", path)
    store.remember("ACUTAAS", 25945.0)
    reloaded = importlib.reload(store)
    try:
        assert reloaded.recall("ACUTAAS") == 25945.0
    finally:
        importlib.reload(store)   # restore module state for other tests


def test_recall_tolerates_corrupt_file(tmp_path, monkeypatch):
    path = tmp_path / "corrupt.json"
    path.write_text("{ this is not json")
    monkeypatch.setenv("RADAR_MARKET_CAP_STORE", str(path))
    assert store.recall("ANY") is None


# ── _resolve_market_cap_cr (the build_company_profile wiring) ─────────────────
def test_resolver_remembers_live_value():
    assert m._resolve_market_cap_cr("HFCL", 1.5e11) == 15000.0   # 1.5e11 / 1e7
    assert store.recall("HFCL") == 15000.0


def test_resolver_falls_back_to_last_known_on_null():
    store.remember("SYRMA", 27724.5)
    # Live fetch returned nothing this run (transient info failure).
    assert m._resolve_market_cap_cr("SYRMA", None) == 27724.5


def test_resolver_returns_none_when_no_history():
    assert m._resolve_market_cap_cr("NEVERSEEN", None) is None
    assert m._resolve_market_cap_cr("NEVERSEEN", 0) is None
