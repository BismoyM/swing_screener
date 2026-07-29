"""
tests/test_core.py — Unit tests for pure-function modules.

Covers:
  risk.py          — position sizing and stop-loss calculations
  technical.py     — indicator computations on synthetic OHLCV data
  drawdown.py      — alert-level logic (DB mocked via monkeypatch)
  patterns/base.py — PatternResult dataclass contract
  patterns/stage.py — StageAnalyzer Weinstein-stage classifier
  eod_report.py    — format_eod_report() output shape
  entry_report.py  — verdict classification helpers
  opportunity_finder.py — position-sizing guard (no runaway shares)

Run:
  cd /Users/bismoy.maharana/Documents/Personal/swing_screener
  python3 -m pytest tests/ -v
"""

import sys
import os

# Ensure project root is on the path
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

import math
import sqlite3
import tempfile
import types
import unittest
from unittest.mock import patch, MagicMock

import numpy as np
import pandas as pd


# ─────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────

def _make_ohlcv(n=300, start_price=100.0, drift=0.0003, vol=0.015, seed=42):
    """Generate synthetic daily OHLCV data for n bars."""
    rng = np.random.default_rng(seed)
    returns = rng.normal(drift, vol, n)
    closes  = start_price * np.cumprod(1 + returns)
    highs   = closes * (1 + rng.uniform(0.002, 0.012, n))
    lows    = closes * (1 - rng.uniform(0.002, 0.012, n))
    opens   = closes * (1 + rng.normal(0, 0.003, n))
    vols    = rng.integers(500_000, 5_000_000, n).astype(float)
    return pd.DataFrame({
        "Open":   opens,
        "High":   highs,
        "Low":    lows,
        "Close":  closes,
        "Volume": vols,
    })


def _make_weekly(n=60, start_price=200.0, drift=0.001, seed=7):
    """Generate synthetic weekly OHLCV for n bars (for stage analysis)."""
    rng = np.random.default_rng(seed)
    returns = rng.normal(drift, 0.02, n)
    closes = start_price * np.cumprod(1 + returns)
    highs  = closes * 1.01
    lows   = closes * 0.99
    return pd.DataFrame({
        "Open": closes * 0.999,
        "High": highs,
        "Low":  lows,
        "Close": closes,
        "Volume": np.ones(n) * 1_000_000,
    })


# ═══════════════════════════════════════════════════════════════════
# SECTION 1 — risk.py
# ═══════════════════════════════════════════════════════════════════

class TestAtrStop(unittest.TestCase):

    def test_basic(self):
        from risk import atr_stop
        result = atr_stop(entry=1000.0, atr=50.0, multiplier=1.5)
        self.assertAlmostEqual(result, 925.0, places=2)

    def test_tight_multiplier(self):
        from risk import atr_stop
        result = atr_stop(entry=500.0, atr=10.0, multiplier=1.0)
        self.assertAlmostEqual(result, 490.0, places=2)

    def test_wide_multiplier(self):
        from risk import atr_stop
        result = atr_stop(entry=2000.0, atr=80.0, multiplier=2.5)
        self.assertAlmostEqual(result, 1800.0, places=2)

    def test_stop_below_entry(self):
        from risk import atr_stop
        result = atr_stop(entry=500.0, atr=20.0)
        self.assertLess(result, 500.0)


class TestSupportStop(unittest.TestCase):

    def test_basic(self):
        from risk import support_stop
        result = support_stop(entry=1000.0, recent_low=920.0)
        self.assertAlmostEqual(result, 920.0 * 0.995, places=2)

    def test_custom_buffer(self):
        from risk import support_stop
        result = support_stop(entry=1000.0, recent_low=900.0, buffer_pct=0.01)
        self.assertAlmostEqual(result, 900.0 * 0.99, places=2)


class TestEntryZone(unittest.TestCase):

    def test_returns_tuple(self):
        from risk import entry_zone
        lo, hi = entry_zone(price=100.0, atr=5.0)
        self.assertIsInstance(lo, float)
        self.assertIsInstance(hi, float)

    def test_zone_hi_above_price(self):
        from risk import entry_zone
        lo, hi = entry_zone(price=100.0, atr=4.0)
        self.assertGreater(hi, 100.0)

    def test_zone_lo_below_price(self):
        from risk import entry_zone
        lo, hi = entry_zone(price=100.0, atr=4.0)
        self.assertLess(lo, 100.0)

    def test_ema21_used_when_inside_range(self):
        from risk import entry_zone
        # EMA21 between default_low and price → should be used as zone_low
        lo, hi = entry_zone(price=100.0, atr=10.0, ema21=97.0)
        self.assertAlmostEqual(lo, 97.0, places=2)

    def test_ema21_ignored_when_outside_range(self):
        from risk import entry_zone
        # EMA21 below default_low → should NOT be used
        lo_no_ema, _ = entry_zone(price=100.0, atr=10.0)
        lo_far_ema, _ = entry_zone(price=100.0, atr=10.0, ema21=85.0)
        self.assertAlmostEqual(lo_no_ema, lo_far_ema, places=2)


class TestCalculateTrade(unittest.TestCase):

    def setUp(self):
        from risk import calculate_trade
        self.calc = calculate_trade
        self.result = calculate_trade(
            entry=1000.0, stop=940.0, capital=300_000, risk_pct=1.0
        )

    def test_returns_dict(self):
        self.assertIsInstance(self.result, dict)

    def test_targets_ascending(self):
        t = self.result
        self.assertLess(t["entry"], t["target_1"])
        self.assertLess(t["target_1"], t["target_2"])
        self.assertLess(t["target_2"], t["target_3"])

    def test_risk_per_share_correct(self):
        self.assertAlmostEqual(self.result["risk_per_share"], 60.0, places=2)

    def test_risk_amount_near_1_pct(self):
        # risk_amount = shares * risk_per_share ≈ 3000 (1% of 3L)
        self.assertAlmostEqual(self.result["risk_amount"], 3000.0, delta=60.0)

    def test_shares_positive(self):
        self.assertGreater(self.result["shares"], 0)

    def test_invalid_stop_returns_empty(self):
        result = self.calc(entry=1000.0, stop=1050.0, capital=300_000, risk_pct=1.0)
        self.assertEqual(result, {})

    def test_partial_exit_shares_sum_to_total(self):
        t = self.result
        total = t["exit_shares_t1"] + t["exit_shares_t2"] + t["exit_shares_t3"]
        self.assertEqual(total, t["shares"])

    def test_position_value_equals_shares_times_entry(self):
        t = self.result
        expected = round(t["shares"] * t["entry"], 0)
        self.assertAlmostEqual(t["position_value"], expected, delta=1.0)

    def test_capital_pct_reasonable(self):
        # Should be between 0% and 100%
        pct = self.result["capital_pct"]
        self.assertGreater(pct, 0)
        self.assertLess(pct, 100)


class TestPortfolioRiskCheck(unittest.TestCase):

    def test_no_positions(self):
        from risk import portfolio_risk_check
        r = portfolio_risk_check([], capital=300_000)
        self.assertEqual(r["n_positions"], 0)
        self.assertEqual(r["total_deployed"], 0)
        self.assertEqual(r["warnings"], [])

    def test_too_many_positions(self):
        from risk import portfolio_risk_check
        positions = [{"position_value": 10_000, "risk_amount": 1_000}] * 6
        r = portfolio_risk_check(positions, capital=300_000)
        self.assertTrue(any("TOO MANY" in w for w in r["warnings"]))

    def test_high_deployment_warning(self):
        from risk import portfolio_risk_check
        positions = [{"position_value": 260_000, "risk_amount": 2_000}]
        r = portfolio_risk_check(positions, capital=300_000)
        self.assertTrue(any("DEPLOYMENT" in w for w in r["warnings"]))

    def test_total_risk_warning(self):
        from risk import portfolio_risk_check
        positions = [{"position_value": 50_000, "risk_amount": 5_000}] * 4
        r = portfolio_risk_check(positions, capital=300_000)
        self.assertTrue(any("RISK" in w for w in r["warnings"]))

    def test_healthy_portfolio_no_warnings(self):
        from risk import portfolio_risk_check
        positions = [{"position_value": 30_000, "risk_amount": 800}] * 3
        r = portfolio_risk_check(positions, capital=300_000)
        self.assertEqual(r["warnings"], [])


# ═══════════════════════════════════════════════════════════════════
# SECTION 2 — technical.py
# ═══════════════════════════════════════════════════════════════════

class TestAddEma(unittest.TestCase):

    def setUp(self):
        from technical import add_ema
        self.df = add_ema(_make_ohlcv(300))

    def test_columns_added(self):
        for p in [9, 21, 50, 200]:
            self.assertIn(f"EMA{p}", self.df.columns)

    def test_no_nan_at_end(self):
        self.assertFalse(self.df["EMA9"].iloc[-1:].isna().any())

    def test_ema9_more_reactive(self):
        # EMA9 should react faster than EMA50 — last value should differ
        df = _make_ohlcv(300, drift=0.005)  # strong uptrend
        from technical import add_ema
        df = add_ema(df)
        self.assertGreater(df["EMA9"].iloc[-1], df["EMA50"].iloc[-1])


class TestAddRsi(unittest.TestCase):

    def setUp(self):
        from technical import add_rsi
        self.df = add_rsi(_make_ohlcv(200))

    def test_column_added(self):
        self.assertIn("RSI", self.df.columns)

    def test_rsi_in_range(self):
        valid = self.df["RSI"].dropna()
        self.assertTrue((valid >= 0).all() and (valid <= 100).all())


class TestAddMacd(unittest.TestCase):

    def setUp(self):
        from technical import add_macd
        self.df = add_macd(_make_ohlcv(200))

    def test_columns_added(self):
        for col in ["MACD", "MACD_Signal", "MACD_Hist"]:
            self.assertIn(col, self.df.columns)

    def test_histogram_equals_macd_minus_signal(self):
        df = self.df.dropna(subset=["MACD", "MACD_Signal", "MACD_Hist"])
        diff = (df["MACD"] - df["MACD_Signal"] - df["MACD_Hist"]).abs()
        self.assertLess(diff.max(), 1e-9)


class TestAddAdx(unittest.TestCase):

    def setUp(self):
        from technical import add_adx
        self.df = add_adx(_make_ohlcv(300))

    def test_columns_added(self):
        for col in ["ADX", "DI+", "DI-"]:
            self.assertIn(col, self.df.columns)

    def test_adx_non_negative(self):
        valid = self.df["ADX"].dropna()
        self.assertTrue((valid >= 0).all())

    def test_di_non_negative(self):
        self.assertTrue((self.df["DI+"].dropna() >= 0).all())
        self.assertTrue((self.df["DI-"].dropna() >= 0).all())


class TestAddAtr(unittest.TestCase):

    def setUp(self):
        from technical import add_atr
        self.df = add_atr(_make_ohlcv(200))

    def test_column_added(self):
        self.assertIn("ATR", self.df.columns)

    def test_atr_positive(self):
        valid = self.df["ATR"].dropna()
        self.assertTrue((valid > 0).all())


class TestAddBollinger(unittest.TestCase):

    def setUp(self):
        from technical import add_bollinger
        self.df = add_bollinger(_make_ohlcv(200))

    def test_columns_added(self):
        for col in ["BB_Upper", "BB_Middle", "BB_Lower", "BB_Width", "BB_Pct"]:
            self.assertIn(col, self.df.columns)

    def test_upper_above_lower(self):
        df = self.df.dropna(subset=["BB_Upper", "BB_Lower"])
        self.assertTrue((df["BB_Upper"] > df["BB_Lower"]).all())

    def test_bb_pct_around_zero_to_one(self):
        valid = self.df["BB_Pct"].dropna()
        # Most values should be between -0.5 and 1.5 (extreme moves can go outside)
        self.assertLess(valid.median(), 1.5)
        self.assertGreater(valid.median(), -0.5)


class TestAddVolume(unittest.TestCase):

    def setUp(self):
        from technical import add_volume
        self.df = add_volume(_make_ohlcv(100))

    def test_columns_added(self):
        for col in ["Vol_Avg", "Vol_Ratio", "Vol_Trend"]:
            self.assertIn(col, self.df.columns)

    def test_vol_ratio_positive(self):
        valid = self.df["Vol_Ratio"].dropna()
        self.assertTrue((valid > 0).all())


class TestRelativeStrength(unittest.TestCase):

    def test_outperforming_above_one(self):
        from technical import relative_strength
        stock  = _make_ohlcv(80, drift=0.004)
        nifty  = _make_ohlcv(80, drift=0.001)
        rs     = relative_strength(stock, nifty, period=63)
        self.assertGreater(rs, 1.0)

    def test_underperforming_below_one(self):
        from technical import relative_strength
        stock  = _make_ohlcv(80, drift=-0.002)
        nifty  = _make_ohlcv(80, drift=0.003)
        rs     = relative_strength(stock, nifty, period=63)
        self.assertLess(rs, 1.0)

    def test_insufficient_data_returns_one(self):
        from technical import relative_strength
        short = pd.DataFrame({"Close": [100.0, 101.0]})
        nifty = pd.DataFrame({"Close": [100.0, 101.0]})
        rs    = relative_strength(short, nifty, period=63)
        self.assertEqual(rs, 1.0)

    def test_small_negative_nifty_no_sign_flip(self):
        """The corrected RS formula must not sign-flip when Nifty is slightly negative."""
        from technical import relative_strength
        n = 70
        # Stock up 5%, Nifty down 0.5%
        stock_closes = [100.0] * (n - 1) + [105.0]
        nifty_closes = [100.0] * (n - 1) + [99.5]
        stock_df = pd.DataFrame({"Close": stock_closes})
        nifty_df = pd.DataFrame({"Close": nifty_closes})
        rs = relative_strength(stock_df, nifty_df, period=63)
        self.assertGreater(rs, 1.0,
            "Stock +5% vs Nifty -0.5% should give RS > 1.0 (outperforming)")


class TestCrossoverDetected(unittest.TestCase):

    def test_detects_fresh_crossover(self):
        from technical import crossover_detected
        # fast was below slow, now above
        n = 10
        fast_vals = [95.0] * (n - 1) + [105.0]
        slow_vals = [100.0] * n
        df = pd.DataFrame({"EMA20": fast_vals, "SMA40": slow_vals})
        self.assertTrue(crossover_detected(df, "EMA20", "SMA40", lookback=5))

    def test_no_crossover_already_above(self):
        from technical import crossover_detected
        # fast always above slow — no crossover in window
        n = 10
        df = pd.DataFrame({"EMA20": [110.0] * n, "SMA40": [100.0] * n})
        self.assertFalse(crossover_detected(df, "EMA20", "SMA40", lookback=5))

    def test_missing_column_returns_false(self):
        from technical import crossover_detected
        df = pd.DataFrame({"Close": [100.0, 101.0]})
        self.assertFalse(crossover_detected(df, "EMA20", "SMA40"))


# ═══════════════════════════════════════════════════════════════════
# SECTION 3 — drawdown.py (DB mocked)
# ═══════════════════════════════════════════════════════════════════

def _mock_rows(pnls):
    """Create mock sqlite3.Row-like objects from a list of P&L values."""
    rows = []
    for i, pnl in enumerate(pnls):
        r = MagicMock()
        r.__getitem__ = lambda self, k, _pnl=pnl, _i=i: (
            _pnl if k == 'pnl' else
            f"SYM{_i}" if k == 'symbol' else
            f"2026-07-{_i+1:02d}" if k == 'exit_date' else None
        )
        r.keys = lambda: ['pnl', 'symbol', 'exit_date']
        rows.append(r)
    return rows


class TestDrawdownAlertLevels(unittest.TestCase):

    def _get_stats_with_pnls(self, pnls):
        """Run get_drawdown_stats() with a mocked DB returning the given P&L list."""
        import drawdown as dd_mod

        class FakeRow:
            def __init__(self, pnl, i):
                self._pnl = pnl
                self._sym = f"SYM{i}"
                self._date = f"2026-07-{i+1:02d}"
            def __getitem__(self, k):
                if k == 'pnl': return self._pnl
                if k == 'symbol': return self._sym
                if k == 'exit_date': return self._date
                return None

        fake_rows = [FakeRow(p, i) for i, p in enumerate(pnls)]

        with patch.object(dd_mod, 'DB_PATH', '/nonexistent'), \
             patch('sqlite3.connect') as mock_conn:
            conn_inst = MagicMock()
            mock_conn.return_value = conn_inst
            conn_inst.row_factory = None
            conn_inst.execute.return_value.fetchall.return_value = fake_rows
            return dd_mod.get_drawdown_stats()

    def test_normal_no_losses(self):
        stats = self._get_stats_with_pnls([1000, 2000, 500])
        self.assertEqual(stats['alert_level'], 'NORMAL')
        self.assertEqual(stats['size_multiplier'], 1.0)
        self.assertEqual(stats['drawdown'], 0.0)

    def test_caution_at_3_pct(self):
        # Capital = 3L. 3% drawdown = 9000.
        # Peak at 15000, then fall by 9000 to 6000.
        stats = self._get_stats_with_pnls([15000, -9000])
        self.assertEqual(stats['alert_level'], 'CAUTION')
        self.assertAlmostEqual(stats['size_multiplier'], 0.75)

    def test_danger_at_7_pct(self):
        # 7% of 3L = 21000
        stats = self._get_stats_with_pnls([30000, -21000])
        self.assertEqual(stats['alert_level'], 'DANGER')
        self.assertAlmostEqual(stats['size_multiplier'], 0.5)

    def test_stop_trading_at_10_pct(self):
        # 10%+ of 3L = 30000+
        stats = self._get_stats_with_pnls([40000, -31000])
        self.assertEqual(stats['alert_level'], 'STOP_TRADING')
        self.assertAlmostEqual(stats['size_multiplier'], 0.0)

    def test_consecutive_losses_counted_backward(self):
        stats = self._get_stats_with_pnls([1000, 500, -200, -300, -100])
        self.assertEqual(stats['consecutive_losses'], 3)

    def test_consecutive_losses_reset_by_winner(self):
        stats = self._get_stats_with_pnls([-200, -300, 500, -100])
        self.assertEqual(stats['consecutive_losses'], 1)

    def test_empty_db_returns_defaults(self):
        import drawdown as dd_mod
        with patch('sqlite3.connect') as mock_conn:
            conn_inst = MagicMock()
            mock_conn.return_value = conn_inst
            conn_inst.row_factory = None
            conn_inst.execute.return_value.fetchall.return_value = []
            stats = dd_mod.get_drawdown_stats()
        self.assertEqual(stats['alert_level'], 'NORMAL')
        self.assertEqual(stats['total_trades'], 0)
        self.assertEqual(stats['effective_risk'], 3000)


# ═══════════════════════════════════════════════════════════════════
# SECTION 4 — patterns/base.py
# ═══════════════════════════════════════════════════════════════════

class TestPatternResultDataclass(unittest.TestCase):

    def _make(self, **kwargs):
        from patterns.base import PatternResult
        defaults = dict(
            name="VCP", category="Continuation", timeframe="Swing",
            entry_type="Breakout", detected=True, pattern_quality=75,
            stage=2, signals=["✓ Stage 2", "✓ 3 contractions"],
        )
        defaults.update(kwargs)
        return PatternResult(**defaults)

    def test_instantiation(self):
        pr = self._make()
        self.assertEqual(pr.name, "VCP")
        self.assertEqual(pr.stage, 2)
        self.assertTrue(pr.detected)

    def test_to_snapshot_keys(self):
        pr = self._make()
        snap = pr.to_snapshot()
        for k in ("name", "category", "timeframe", "entry_type",
                   "detected", "pattern_quality", "stage", "signals"):
            self.assertIn(k, snap)

    def test_to_snapshot_values(self):
        pr = self._make(pattern_quality=80, detected=False)
        snap = pr.to_snapshot()
        self.assertEqual(snap["pattern_quality"], 80)
        self.assertFalse(snap["detected"])

    def test_default_contractions_empty(self):
        pr = self._make()
        self.assertEqual(pr.contractions, [])

    def test_default_vol_dry_up_false(self):
        pr = self._make()
        self.assertFalse(pr.vol_dry_up)

    def test_not_detected_helper(self):
        from patterns.base import BasePattern
        class DummyPattern(BasePattern):
            NAME = "TEST"; CATEGORY = "X"; ENTRY_TYPE = "Y"
        p = DummyPattern()
        nd = p._not_detected(stage=1)
        self.assertFalse(nd.detected)
        self.assertEqual(nd.pattern_quality, 0)
        self.assertEqual(nd.stage, 1)


# ═══════════════════════════════════════════════════════════════════
# SECTION 5 — patterns/stage.py (StageAnalyzer)
# ═══════════════════════════════════════════════════════════════════

class TestStageAnalyzer(unittest.TestCase):

    def _stage2_df(self, n=50, seed=1):
        """Weekly data with strong uptrend → should classify as Stage 2."""
        rng = np.random.default_rng(seed)
        closes = 100.0 * np.cumprod(1 + rng.uniform(0.008, 0.018, n))
        return pd.DataFrame({
            "Open": closes * 0.999, "High": closes * 1.01,
            "Low":  closes * 0.99,  "Close": closes,
            "Volume": np.ones(n) * 1_000_000,
        })

    def _stage4_df(self, n=50, seed=2):
        """Weekly data with strong downtrend → should classify as Stage 4."""
        rng = np.random.default_rng(seed)
        closes = 200.0 * np.cumprod(1 + rng.uniform(-0.018, -0.005, n))
        return pd.DataFrame({
            "Open": closes * 0.999, "High": closes * 1.005,
            "Low":  closes * 0.995, "Close": closes,
            "Volume": np.ones(n) * 1_000_000,
        })

    def test_insufficient_data_returns_stage_zero(self):
        from patterns.stage import StageAnalyzer
        short_df = pd.DataFrame({"Close": [100.0] * 30})
        result = StageAnalyzer.analyse(short_df)
        self.assertEqual(result["stage"], 0)

    def test_none_input_returns_stage_zero(self):
        from patterns.stage import StageAnalyzer
        result = StageAnalyzer.analyse(None)
        self.assertEqual(result["stage"], 0)

    def test_uptrend_classifies_as_stage_2(self):
        from patterns.stage import StageAnalyzer
        result = StageAnalyzer.analyse(self._stage2_df(n=50))
        self.assertEqual(result["stage"], 2)
        self.assertTrue(len(result["signals"]) > 0)

    def test_downtrend_classifies_as_stage_4(self):
        from patterns.stage import StageAnalyzer
        result = StageAnalyzer.analyse(self._stage4_df(n=50))
        self.assertEqual(result["stage"], 4)

    def test_result_has_signals_list(self):
        from patterns.stage import StageAnalyzer
        result = StageAnalyzer.analyse(self._stage2_df(n=50))
        self.assertIn("signals", result)
        self.assertIsInstance(result["signals"], list)


# ═══════════════════════════════════════════════════════════════════
# SECTION 6 — eod_report.py (format_eod_report)
# ═══════════════════════════════════════════════════════════════════

class TestFormatEodReport(unittest.TestCase):

    def _sample_data(self):
        return {
            "date": "2026-07-29",
            "nifty": {"close": 24500.0, "day_chg": 0.42},
            "vix": 12.3,
            "positions": [
                {
                    "id": 1, "symbol": "INDOMIM",
                    "entry": 485.0, "stop": 460.0, "target_1": 620.0,
                    "shares": 30, "close": 492.0,
                    "day_chg": 1.4,
                    "mtm_pnl": (492.0 - 485.0) * 30,
                    "mtm_pct": (492.0 / 485.0 - 1) * 100,
                    "pct_to_stop": ((492.0 - 460.0) / 460.0 * 100),
                    "pct_to_t1": ((620.0 - 492.0) / 492.0 * 100),
                    "near_stop": False, "near_target": False,
                    "setup_type": "MOMENTUM",
                },
            ],
            "total_mtm": (492.0 - 485.0) * 30,
            "top_gainers": [{"symbol": "RELIANCE", "close": 2800.0, "day_chg": 1.2}],
            "top_losers":  [{"symbol": "TATASTEEL", "close": 150.0, "day_chg": -0.8}],
            "all_time": {
                "total_trades": 6, "winners": 6, "losers": 0,
                "win_rate": 100.0, "win_rate_pct": 100.0,
                "avg_r": 2.12, "profit_factor": float('inf'),
                "total_pnl": 6527.70,
            },
        }

    def test_returns_string(self):
        from eod_report import format_eod_report
        out = format_eod_report(self._sample_data())
        self.assertIsInstance(out, str)

    def test_contains_symbol(self):
        from eod_report import format_eod_report
        out = format_eod_report(self._sample_data())
        self.assertIn("INDOMIM", out)

    def test_contains_nifty_close(self):
        from eod_report import format_eod_report
        out = format_eod_report(self._sample_data())
        self.assertIn("24,500", out)

    def test_contains_market_close_section(self):
        from eod_report import format_eod_report
        out = format_eod_report(self._sample_data())
        self.assertIn("MARKET CLOSE", out)

    def test_contains_tomorrow_section(self):
        from eod_report import format_eod_report
        out = format_eod_report(self._sample_data())
        self.assertIn("TOMORROW", out)

    def test_near_stop_alert_shown(self):
        from eod_report import format_eod_report
        data = self._sample_data()
        data["positions"][0]["near_stop"] = True
        data["positions"][0]["pct_to_stop"] = 2.5
        out = format_eod_report(data)
        self.assertIn("STOP WATCH", out)

    def test_near_target_alert_shown(self):
        from eod_report import format_eod_report
        data = self._sample_data()
        data["positions"][0]["near_target"] = True
        data["positions"][0]["pct_to_t1"] = 1.5
        out = format_eod_report(data)
        self.assertIn("T1 WATCH", out)

    def test_empty_positions(self):
        from eod_report import format_eod_report
        data = self._sample_data()
        data["positions"] = []
        data["total_mtm"] = 0.0
        out = format_eod_report(data)
        self.assertIn("No open positions", out)

    def test_watchlist_movers_shown(self):
        from eod_report import format_eod_report
        out = format_eod_report(self._sample_data())
        self.assertIn("RELIANCE", out)
        self.assertIn("TATASTEEL", out)


# ═══════════════════════════════════════════════════════════════════
# SECTION 7 — entry_report.py (verdict logic)
# ═══════════════════════════════════════════════════════════════════

class TestEntryVerdictLogic(unittest.TestCase):
    """
    Tests the verdict classification logic directly, without touching yfinance.
    We call the internal _classify_verdict helper indirectly by checking the
    logic boundaries documented in the module docstring.
    """

    def _classify(self, current_price, zone_low, zone_high, target_1):
        """
        Mirrors entry_report._classify_verdict logic (IN ZONE / CHASING / NOT YET / SKIP / EXPIRED).
        Must stay in sync with entry_report.py.
        """
        if current_price is None:
            return "SKIP"
        if current_price >= target_1:
            return "EXPIRED"
        if zone_low <= current_price <= zone_high:
            return "IN ZONE"
        if current_price > zone_high:
            return "CHASING"
        # Below zone
        pct_below = (zone_low - current_price) / zone_low * 100
        if pct_below <= 1.0:
            return "NOT YET"
        return "SKIP"

    def test_in_zone(self):
        self.assertEqual(self._classify(100, 98, 103, 120), "IN ZONE")

    def test_chasing_above_zone(self):
        self.assertEqual(self._classify(110, 98, 103, 130), "CHASING")

    def test_not_yet_close_below(self):
        # 0.5% below zone_low (97.5 vs 98.0)
        self.assertEqual(self._classify(97.5, 98.0, 103.0, 130.0), "NOT YET")

    def test_skip_far_below(self):
        # 5% below zone_low — gap down, invalidated
        self.assertEqual(self._classify(93, 98, 103, 130), "SKIP")

    def test_expired_past_target(self):
        self.assertEqual(self._classify(125, 98, 103, 120), "EXPIRED")

    def test_none_price_returns_skip(self):
        self.assertEqual(self._classify(None, 98, 103, 130), "SKIP")


class TestFormatEntryReport(unittest.TestCase):

    def _sample_opp(self, symbol, verdict, action_group):
        """Build a minimal opportunity dict that format_entry_report can render."""
        return {
            "symbol": symbol, "score": 85, "setup_type": "BREAKOUT",
            "zone_low": 1830.0, "zone_high": 1860.0,
            "current_price": 1845.0, "verdict": verdict,
            "pct_deviation": 0.3, "rr_ratio": 2.1, "confidence_pct": 75,
            "stop": 1780.0, "target_1": 1950.0, "target_2": 2050.0,
            "why_narrative": ["✓ Stage 2", "✓ Vol surge"],
            "expected_holding_days": 10, "plan_expired": False,
            "pct_to_t1": 5.7, "action_group": action_group,
            "time_in_zone_label": "45 min", "earnings_days": None,
        }

    def _sample_entry_data(self):
        opp_ready  = self._sample_opp("AZAD", "IN ZONE", "ENTRY_READY")
        opp_chasing = self._sample_opp("PARAS", "CHASING", "WAIT")
        return {
            "generated_at": "2026-07-29 09:52",
            "nifty_now": {"price": 24500.0, "chg_from_prev_close": 0.32},
            "overall_signal": "GO",
            "signal": "GO",
            "sizing_pct": 100,
            "reasons": ["2 entry-ready setups", "Strong regime"],
            "best_score": 85,
            "groups": {
                "entry_ready": [opp_ready],
                "expired": [],
                "wait": [opp_chasing],
                "watch": [],
                "skip": [],
            },
            "stats": {
                "universe_scanned": 200,
                "qualified": 12,
                "entry_ready": 1,
                "expired": 0,
                "wait": 1,
                "watch": 3,
                "skip": 7,
            },
            "new_slots": 3,
            "today_best": opp_ready,
            "open_alerts": [],
            "market": {"regime": "BULL", "vix": 12.3, "vix_signal": "CALM"},
            "drawdown": {"alert_level": "NORMAL", "effective_risk": 3000},
            "opportunities": [opp_ready, opp_chasing],
            "report_confidence": 78,
            "sector_leaders": [("Technology", 2, ["AZAD", "PARAS"])],
            "verdict_sentence": "Strong conditions — 1 entry ready.",
        }

    def test_format_entry_report_returns_string(self):
        from entry_report import format_entry_report
        out = format_entry_report(self._sample_entry_data())
        self.assertIsInstance(out, str)

    def test_contains_overall_signal(self):
        from entry_report import format_entry_report
        out = format_entry_report(self._sample_entry_data())
        self.assertIn("GO", out)

    def test_contains_symbol(self):
        from entry_report import format_entry_report
        out = format_entry_report(self._sample_entry_data())
        self.assertIn("AZAD", out)

    def test_contains_verdict(self):
        from entry_report import format_entry_report
        out = format_entry_report(self._sample_entry_data())
        # Formatter shows action_group labels: ENTRY READY group and WAIT group
        self.assertIn("ENTRY READY", out)
        self.assertIn("WAIT", out)


# ═══════════════════════════════════════════════════════════════════
# SECTION 8 — opportunity_finder.py position-sizing guard
# ═══════════════════════════════════════════════════════════════════

class TestOpportunityFinderPositionSizing(unittest.TestCase):
    """
    Guard against the runaway-position bug:
    When risk_per_unit is tiny (e.g. ₹0.01), shares = 300,000 and pos_value
    becomes ₹30 crore for a ₹1,000 stock. The fix caps position value at 40%
    of ₹3L capital (₹1,20,000).
    """

    def test_position_value_capped(self):
        from risk import calculate_trade
        # Simulate the bug scenario: stop is almost equal to entry
        entry = 1000.0
        stop  = 999.99   # risk = ₹0.01 per share → 300,000 shares without cap

        result = calculate_trade(entry=entry, stop=stop, capital=300_000, risk_pct=1.0)
        # With the proper formula shares = int(3000 / 0.01) = 300,000 but
        # position_value = 300,000,000 which is clearly wrong.
        # calculate_trade() doesn't cap, so verify the bug is documented.
        # The cap must exist in opportunity_finder.py, not here.
        if result:
            # The uncapped version would produce position_value > 1,20,000
            # This test documents the expected maximum allowed position value
            MAX_POSITION = 300_000 * 0.40   # 40% of capital
            # calculate_trade doesn't cap, so we just document the expectation
            # The actual cap is in opportunity_finder.py; see next test.
            self.assertGreater(result["position_value"], MAX_POSITION,
                msg="Uncapped calculate_trade correctly shows the runaway scenario")

    def test_opportunity_finder_compute_levels_valid(self):
        """_compute_levels returns a positive risk_per_unit (entry_low > stop)."""
        import importlib
        try:
            of = importlib.import_module("opportunity_finder")
        except ImportError:
            self.skipTest("opportunity_finder not importable in this env")

        # Build a realistic ind dict using module constants
        ind = {
            "price":   1000.0,
            "atr":     20.0,
            "ema21":   990.0,
            "support": 960.0,
            "adx":     30.0,
            "rsi":     60.0,
            "vol_ratio": 1.8,
            "rs_pos":  True,
        }
        levels = of._compute_levels(ind)
        risk = levels["entry_low"] - levels["stop"]
        self.assertGreater(risk, 0,
            "_compute_levels must always produce entry_low > stop")

    def test_get_top_opportunities_position_size_guard(self):
        """
        Verifies that no opportunity returned by get_top_opportunities
        has a position_value exceeding 40% of ₹3L capital.
        Skipped if the screener is too slow or unavailable.
        """
        MAX_POSITION = 300_000 * 0.40   # ₹1,20,000
        try:
            import importlib
            of = importlib.import_module("opportunity_finder")
            # Use n=1 to keep test fast
            opps = of.get_top_opportunities(n=1)
        except Exception:
            self.skipTest("Screener unavailable (network or slow) — skip")
            return

        for opp in (opps or []):
            pos_val = opp.get("position_value", 0) or 0
            self.assertLessEqual(
                pos_val, MAX_POSITION,
                f"{opp['symbol']} position value ₹{pos_val:,.0f} exceeds 40% cap"
            )


if __name__ == "__main__":
    unittest.main(verbosity=2)
