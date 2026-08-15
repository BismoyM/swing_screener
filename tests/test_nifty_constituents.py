"""
tests/test_nifty_constituents.py

Tests for nifty_constituents.py:
  - Live NSE CSV fetch (mocked)
  - Fallback CSV loading when live fails
  - Cache idempotency (module-level and disk)
  - Return type guarantees
  - No WATCHLIST / MIN_SCORE side-effects
"""

from __future__ import annotations

import io
import json
import os
import sys
import types
from datetime import datetime, timedelta
from unittest.mock import MagicMock, patch

import pytest

# Ensure the package root is importable
_ROOT = os.path.join(os.path.dirname(__file__), "..")
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

import nifty_constituents as nc


# ─────────────────────────────────────────────────────────────────────────────
# Fixtures / helpers
# ─────────────────────────────────────────────────────────────────────────────

def _reset_module_cache():
    """Clear nc module-level cache so each test starts clean."""
    nc._cache = None
    nc._cache_source = ""
    nc._cache_time = None


def _nse_csv_text(symbols):
    """Build a minimal NSE-format CSV string for the given symbols."""
    header = "Company Name,Industry,Symbol,Series,ISIN Code"
    rows = [f"Fake Co.,Finance,{s},EQ,INE000A00000" for s in symbols]
    return "\n".join([header] + rows)


def _sample_data():
    """Minimal fake constituent data satisfying the subset invariant."""
    return {
        "nifty50":  frozenset(["RELIANCE", "HDFCBANK", "INFY"]),
        "nifty100": frozenset(["RELIANCE", "HDFCBANK", "INFY", "IRCTC"]),
        "nifty200": frozenset(["RELIANCE", "HDFCBANK", "INFY", "IRCTC", "BATAINDIA"]),
        "nifty500": frozenset(["RELIANCE", "HDFCBANK", "INFY", "IRCTC", "BATAINDIA", "CERA"]),
    }


def _mock_session_for(per_key_symbols: dict):
    """Return a patched requests.Session that returns CSVs per URL."""
    def _get(url, timeout=15):
        for key, syms in per_key_symbols.items():
            if key in url:
                resp = MagicMock()
                resp.status_code = 200
                resp.raise_for_status = lambda: None
                resp.text = _nse_csv_text(syms)
                return resp
        raise RuntimeError(f"Unexpected URL: {url}")

    mock_sess = MagicMock()
    mock_sess.get = _get
    return mock_sess


# ─────────────────────────────────────────────────────────────────────────────
# 1. _parse_csv: NSE-format and single-column format
# ─────────────────────────────────────────────────────────────────────────────

def test_parse_csv_nse_format():
    text = _nse_csv_text(["RELIANCE", "HDFCBANK"])
    result = nc._parse_csv(text)
    assert "RELIANCE" in result
    assert "HDFCBANK" in result


def test_parse_csv_single_column():
    text = "Symbol\nRELIANCE\nHDFCBANK\nINFY\n"
    result = nc._parse_csv(text)
    assert result == frozenset(["RELIANCE", "HDFCBANK", "INFY"])


def test_parse_csv_strips_whitespace():
    text = "Symbol\n  RELIANCE  \nHDFCBANK\n"
    result = nc._parse_csv(text)
    assert "RELIANCE" in result


def test_parse_csv_empty_returns_empty():
    assert nc._parse_csv("Symbol\n") == frozenset()
    assert nc._parse_csv("") == frozenset()


# ─────────────────────────────────────────────────────────────────────────────
# 2. Live fetch succeeds: data flows through correctly
# ─────────────────────────────────────────────────────────────────────────────

def test_live_fetch_returns_all_four_keys():
    _reset_module_cache()
    symbols = {"nifty50": ["A"], "nifty100": ["A", "B"],
               "nifty200": ["A", "B", "C"], "nifty500": ["A", "B", "C", "D"]}
    mock_sess = _mock_session_for(symbols)

    with patch("nifty_constituents.requests.Session", return_value=mock_sess):
        result = nc._fetch_live()

    assert result is not None
    assert set(result.keys()) == {"nifty50", "nifty100", "nifty200", "nifty500"}
    assert "A" in result["nifty50"]


def test_live_fetch_returns_none_on_http_error():
    _reset_module_cache()
    mock_sess = MagicMock()
    mock_sess.get.side_effect = RuntimeError("timeout")

    with patch("nifty_constituents.requests.Session", return_value=mock_sess):
        result = nc._fetch_live()

    assert result is None


# ─────────────────────────────────────────────────────────────────────────────
# 3. Fallback CSV is used when live fetch fails and no cache exists
# ─────────────────────────────────────────────────────────────────────────────

def test_fallback_used_when_live_fails():
    _reset_module_cache()
    with patch("nifty_constituents._fetch_live", return_value=None), \
         patch("nifty_constituents._load_disk_cache", return_value=None):
        data = nc._get_data(force_refresh=True)

    # Bundled fallback CSVs must provide a non-empty Nifty 50
    assert len(data["nifty50"]) > 0
    assert "RELIANCE" in data["nifty50"]


def test_fallback_source_label():
    _reset_module_cache()
    with patch("nifty_constituents._fetch_live", return_value=None), \
         patch("nifty_constituents._load_disk_cache", return_value=None):
        nc._get_data(force_refresh=True)

    assert nc._cache_source == "bundled_fallback"


# ─────────────────────────────────────────────────────────────────────────────
# 4. Fresh disk cache used without hitting NSE
# ─────────────────────────────────────────────────────────────────────────────

def test_fresh_disk_cache_skips_live_fetch():
    _reset_module_cache()
    cached = _sample_data()

    with patch("nifty_constituents._load_disk_cache", return_value=cached) as mock_cache, \
         patch("nifty_constituents._fetch_live") as mock_live:
        data = nc._get_data()

    mock_live.assert_not_called()
    assert data["nifty50"] == cached["nifty50"]


def test_disk_cache_source_label():
    _reset_module_cache()
    cached = _sample_data()

    with patch("nifty_constituents._load_disk_cache", return_value=cached):
        nc._get_data()

    assert nc._cache_source == "disk_cache"


# ─────────────────────────────────────────────────────────────────────────────
# 5. Cache idempotency: second call returns same data without re-fetching
# ─────────────────────────────────────────────────────────────────────────────

def test_module_cache_prevents_double_fetch():
    _reset_module_cache()
    fake = _sample_data()

    with patch("nifty_constituents._fetch_live", return_value=fake) as mock_fetch, \
         patch("nifty_constituents._load_disk_cache", return_value=None), \
         patch("nifty_constituents._save_disk_cache"):
        r1 = nc.get_nifty50()
        r2 = nc.get_nifty50()  # should hit module-level cache, not live fetch

    mock_fetch.assert_called_once()
    assert r1 == r2


def test_force_refresh_calls_live_again():
    _reset_module_cache()
    fake = _sample_data()

    with patch("nifty_constituents._fetch_live", return_value=fake) as mock_fetch, \
         patch("nifty_constituents._load_disk_cache", return_value=None), \
         patch("nifty_constituents._save_disk_cache"):
        nc.get_nifty50()                     # first call
        nc.get_nifty50(force_refresh=True)   # should re-fetch

    assert mock_fetch.call_count == 2


# ─────────────────────────────────────────────────────────────────────────────
# 6. Return types are frozensets
# ─────────────────────────────────────────────────────────────────────────────

def test_return_types_are_frozensets():
    _reset_module_cache()
    fake = _sample_data()
    with patch("nifty_constituents._get_data", return_value=fake):
        assert isinstance(nc.get_nifty50(), frozenset)
        assert isinstance(nc.get_nifty100(), frozenset)
        assert isinstance(nc.get_nifty200(), frozenset)
        assert isinstance(nc.get_nifty500(), frozenset)


# ─────────────────────────────────────────────────────────────────────────────
# 7. Subset invariant (Nifty50 ⊆ 100 ⊆ 200 ⊆ 500) on sample data
# ─────────────────────────────────────────────────────────────────────────────

def test_subset_invariant_on_sample_data():
    _reset_module_cache()
    fake = _sample_data()
    with patch("nifty_constituents._get_data", return_value=fake):
        n50  = nc.get_nifty50()
        n100 = nc.get_nifty100()
        n200 = nc.get_nifty200()
        n500 = nc.get_nifty500()

    assert n50 <= n100,  "Nifty 50 must be a subset of Nifty 100"
    assert n100 <= n200, "Nifty 100 must be a subset of Nifty 200"
    assert n200 <= n500, "Nifty 200 must be a subset of Nifty 500"


def test_subset_invariant_on_bundled_fallback():
    """Bundled fallback CSVs must satisfy the subset invariant."""
    fb = nc._read_fallback()
    assert fb["nifty50"] <= fb["nifty100"],  "fallback: Nifty50 not ⊆ Nifty100"
    assert fb["nifty100"] <= fb["nifty200"], "fallback: Nifty100 not ⊆ Nifty200"
    assert fb["nifty200"] <= fb["nifty500"], "fallback: Nifty200 not ⊆ Nifty500"


# ─────────────────────────────────────────────────────────────────────────────
# 8. cache_stats() returns correct metadata
# ─────────────────────────────────────────────────────────────────────────────

def test_cache_stats_after_live_fetch():
    _reset_module_cache()
    fake = _sample_data()

    with patch("nifty_constituents._fetch_live", return_value=fake), \
         patch("nifty_constituents._load_disk_cache", return_value=None), \
         patch("nifty_constituents._save_disk_cache"):
        stats = nc.cache_stats()

    assert stats["source"] == "live"
    assert stats["nifty50_count"] == len(fake["nifty50"])
    assert stats["nifty500_count"] == len(fake["nifty500"])
    assert "fetched_at" in stats
    assert "cache_file" in stats


# ─────────────────────────────────────────────────────────────────────────────
# 9. No WATCHLIST / MIN_SCORE side-effects
# ─────────────────────────────────────────────────────────────────────────────

def test_no_watchlist_or_minscore_modified():
    """Calling nifty_constituents must never alter config.WATCHLIST or MIN_SCORE."""
    import config
    original_watchlist_len = len(config.WATCHLIST)
    original_min_score = config.MIN_SCORE

    _reset_module_cache()
    fake = _sample_data()

    with patch("nifty_constituents._fetch_live", return_value=fake), \
         patch("nifty_constituents._load_disk_cache", return_value=None), \
         patch("nifty_constituents._save_disk_cache"):
        nc.get_all(force_refresh=True)

    assert len(config.WATCHLIST) == original_watchlist_len, "WATCHLIST length changed!"
    assert config.MIN_SCORE == original_min_score, "MIN_SCORE changed!"


# ─────────────────────────────────────────────────────────────────────────────
# 10. get_all() keys
# ─────────────────────────────────────────────────────────────────────────────

def test_get_all_returns_all_four_keys():
    _reset_module_cache()
    fake = _sample_data()
    with patch("nifty_constituents._get_data", return_value=fake):
        result = nc.get_all()

    assert set(result.keys()) == {"nifty50", "nifty100", "nifty200", "nifty500"}


# ─────────────────────────────────────────────────────────────────────────────
# 11. Bundled fallback CSV files exist and are non-empty
# ─────────────────────────────────────────────────────────────────────────────

def test_bundled_fallback_files_exist():
    for key, path in nc._FALLBACK_FILES.items():
        assert os.path.exists(path), f"Fallback file missing: {path}"
        with open(path) as f:
            content = f.read()
        assert len(content.strip()) > 0, f"Fallback file empty: {path}"


def test_bundled_fallback_nifty50_count():
    fb = nc._read_fallback()
    # Should have exactly 50 stocks
    assert len(fb["nifty50"]) == 50, (
        f"Nifty 50 fallback has {len(fb['nifty50'])} stocks, expected 50"
    )
