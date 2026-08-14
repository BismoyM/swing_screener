import os
import sys
import time
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

import breadth
import regime
import sector_engine
import sector_rotation


def _make_frame(closes, volumes):
    index = pd.date_range("2026-01-01", periods=len(closes), freq="B")
    closes = pd.Series(closes, index=index, dtype="float64")
    volumes = pd.Series(volumes, index=index, dtype="float64")
    return pd.DataFrame(
        {
            "Open": closes * 0.99,
            "High": closes * 1.01,
            "Low": closes * 0.98,
            "Close": closes,
            "Volume": volumes,
        }
    )


def _series_return(values, lookback):
    values = pd.Series(values, dtype="float64").dropna()
    return (float(values.iloc[-1]) / float(values.iloc[-lookback - 1]) - 1.0) * 100.0


def test_breadth_calculation_math():
    score, label = breadth._compute_breadth_score(vix=12.0, positive_sectors=6, total_sectors=8)
    expected = int((6 / 8) * 60 + 90 * 0.4)
    assert score == expected
    assert label == "STRONG"


def test_sector_score_formula_produces_expected_output():
    sector_close = pd.Series(np.arange(100, 130), dtype="float64")
    frame_a = _make_frame(np.arange(100, 130), [100] * 15 + [200] * 5 + [200] * 10)
    frame_b = _make_frame(np.arange(130, 100, -1), [100] * 30)
    frames = {"AAA": frame_a, "BBB": frame_b}

    with patch("sector_engine._sector_symbols", return_value=["AAA", "BBB"]), patch(
        "sector_engine._download_symbol_frames", return_value=(frames, [])
    ), patch(
        "sector_engine._get_nifty_returns", return_value={"return_1m": 0.0}
    ), patch(
        "sector_engine._get_sector_price_context", return_value=sector_close
    ):
        result = sector_engine.compute_sector("Synthetic")
        _, _, _, breadth_pct, _, _, breakout_pct, vol_expansion = sector_engine._build_stock_leaders(
            "Synthetic", frames, nifty_1m_return=0.0
        )

    return_1d = _series_return(sector_close, 1)
    return_5d = _series_return(sector_close, 5)
    return_1m = _series_return(sector_close, 21)
    return_score = (
        sector_engine._clip(50.0 + return_1d * 10.0, 0.0, 100.0) * 0.2
        + sector_engine._clip(50.0 + return_5d * 5.0, 0.0, 100.0) * 0.3
        + sector_engine._clip(50.0 + return_1m * 3.0, 0.0, 100.0) * 0.5
    )
    vol_score = sector_engine._vol_ratio_to_score(vol_expansion)
    trend_score = sector_engine._trend_proxy_score(sector_close)
    expected_breakdown = {
        "momentum": round(return_score * 0.40, 1),
        "breadth": round(breadth_pct * 0.30, 1),
        "vol": round(vol_score * 0.15, 1),
        "breakout": round(breakout_pct * 0.10, 1),
        "trend": round(trend_score * 0.05, 1),
    }
    expected_score = round(sector_engine._clip(sum(expected_breakdown.values()), 0.0, 100.0), 1)

    assert result.return_1d == round(return_1d, 2)
    assert result.return_5d == round(return_5d, 2)
    assert result.return_1m == round(return_1m, 2)
    assert result.breadth_pct == breadth_pct
    assert result.breakout_pct == breakout_pct
    assert result.vol_expansion == vol_expansion
    assert result.score_breakdown == expected_breakdown
    assert result.score == expected_score


def test_regime_determination_clear_cases():
    bull = _make_frame(np.linspace(100, 200, 260), np.full(260, 1_000_000.0))
    bear = _make_frame(np.linspace(200, 100, 260), np.full(260, 1_000_000.0))
    sideways = _make_frame(np.full(260, 100.0), np.full(260, 1_000_000.0))

    assert regime.detect_regime(bull)["label"] == "BULL"
    assert regime.detect_regime(bear)["label"] == "BEAR"
    assert regime.detect_regime(sideways)["label"] == "SIDEWAYS"


def test_breadth_is_not_hardcoded():
    with patch("breadth._fetch_vix", return_value=(12.0, "LOW", "low")), patch(
        "breadth._fetch_sector_returns",
        return_value={"IT": 1.0, "Bank": 2.0, "FMCG": -1.0, "Pharma": -0.5},
    ):
        strong = breadth.get_breadth_data()

    with patch("breadth._fetch_vix", return_value=(25.0, "HIGH", "high")), patch(
        "breadth._fetch_sector_returns",
        return_value={"IT": -1.0, "Bank": -2.0, "FMCG": -1.0, "Pharma": -0.5},
    ):
        weak = breadth.get_breadth_data()

    assert strong["breadth_score"] != weak["breadth_score"]
    assert strong["positive_sectors"] == 2
    assert weak["positive_sectors"] == 0


def test_cache_freshness_detection_for_sector_results():
    original = dict(sector_engine._CACHE)
    created = []

    class DummyThread:
        def __init__(self, target=None, daemon=None):
            self.target = target
            self.daemon = daemon
            created.append(self)

        def start(self):
            return None

    try:
        sector_engine._CACHE.update(
            {"timestamp": time.time(), "results": [{"name": "IT"}], "refreshing": False}
        )
        fresh = sector_engine.get_cached_results()
        assert fresh == [{"name": "IT"}]
        assert sector_engine.is_sector_refreshing() is False

        sector_engine._CACHE.update({"timestamp": 0.0, "results": [{"name": "IT"}], "refreshing": False})
        with patch("sector_engine.threading.Thread", DummyThread):
            stale = sector_engine.get_cached_results()
        assert stale == [{"name": "IT"}]
        assert sector_engine.is_sector_refreshing() is True
        assert created
    finally:
        sector_engine._CACHE.clear()
        sector_engine._CACHE.update(original)


def test_sector_coverage_matches_intel_mapping():
    for sector, symbols in sector_rotation.SECTOR_STOCKS.items():
        expected = [sector_engine._normalize_symbol(s) for s in symbols if sector_engine._normalize_symbol(s)]
        assert sector_engine._sector_symbols(sector) == expected


def test_volume_expansion_calculation():
    frame_a = _make_frame(np.arange(100, 130), [100] * 15 + [200] * 5 + [200] * 10)
    frame_b = _make_frame(np.arange(130, 100, -1), [100] * 30)
    stock_rows, leaders, emerging, breadth_pct, breadth_hits, total_valid, breakout_pct, vol_expansion = (
        sector_engine._build_stock_leaders("Synthetic", {"AAA": frame_a, "BBB": frame_b}, nifty_1m_return=0.0)
    )

    assert len(stock_rows) == 0
    assert leaders == []
    assert emerging == []
    assert breadth_pct == 0.0
    assert breadth_hits == 0
    assert total_valid == 0
    assert breakout_pct == 0.0
    assert vol_expansion == 0.0


def test_volume_expansion_calculation_with_patched_universe():
    frame_a = _make_frame(np.arange(100, 130), [100] * 15 + [200] * 5 + [200] * 10)
    frame_b = _make_frame(np.arange(130, 100, -1), [100] * 30)
    with patch("sector_engine._sector_symbols", return_value=["AAA", "BBB"]):
        stock_rows, leaders, emerging, breadth_pct, breadth_hits, total_valid, breakout_pct, vol_expansion = (
            sector_engine._build_stock_leaders("Synthetic", {"AAA": frame_a, "BBB": frame_b}, nifty_1m_return=0.0)
        )

    assert len(stock_rows) == 2
    assert leaders == []
    assert emerging == []
    assert breadth_pct == 50.0
    assert breadth_hits == 1
    assert total_valid == 2
    assert breakout_pct == 50.0
    assert vol_expansion == 1.07


def test_intel_modules_do_not_reference_trade_execution_paths():
    paths = [
        Path(_ROOT, "sector_engine.py"),
        Path(_ROOT, "sector_rotation.py"),
        Path(_ROOT, "tab_market_intel.py"),
        Path(_ROOT, "breadth.py"),
        Path(_ROOT, "decision_engine.py"),
    ]
    forbidden = [
        "paper_engine.open_position",
        "vivek_paper_runner",
        "SemiAutoBroker",
        "PaperBroker",
        "place_order",
        "Zerodha",
        "zerodha",
    ]
    blob = "\n".join(path.read_text() for path in paths)
    for token in forbidden:
        assert token not in blob


def test_intel_modules_do_not_modify_databases():
    paths = [
        Path(_ROOT, "sector_engine.py"),
        Path(_ROOT, "sector_rotation.py"),
        Path(_ROOT, "tab_market_intel.py"),
        Path(_ROOT, "breadth.py"),
        Path(_ROOT, "decision_engine.py"),
        Path(_ROOT, "market_data.py"),
    ]
    forbidden = [
        "sqlite3",
        "swing_paper_trading.db",
        "phase9.db",
        "INSERT INTO",
        "UPDATE ",
        "DELETE FROM",
    ]
    blob = "\n".join(path.read_text() for path in paths)
    for token in forbidden:
        assert token not in blob
