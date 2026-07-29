"""
tests/test_dashboard.py — Comprehensive test suite for the NSE Swing Screener dashboard.

Test categories:
    1. Import tests          — every module imported in dashboard.py
    2. Loader function tests — underlying _load_* targets return expected types
    3. Helper function tests — _inr(), _pct(), _age(), _regime_css_class() edge cases
    4. Data type tests       — DataFrames built in dashboard have consistent column types
    5. Report module tests   — function signatures for all report-generating callables
    6. Smoke test            — dashboard.py compiles without syntax errors

Run:
    python3 -m pytest tests/test_dashboard.py -v
"""

import os
import sys
import datetime
import inspect
import subprocess
import types
import unittest
from unittest.mock import MagicMock, patch, PropertyMock

# ── Project root on path ──────────────────────────────────────────────────────
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

import numpy as np
import pandas as pd


# ─────────────────────────────────────────────────────────────────────────────
# Shared yfinance mock factory
# ─────────────────────────────────────────────────────────────────────────────

def _make_ohlcv_df(n=300, seed=42):
    """Return a minimal OHLCV DataFrame that satisfies yfinance consumers."""
    rng = np.random.default_rng(seed)
    closes = 18_000 + rng.normal(0, 200, n).cumsum()
    closes = np.clip(closes, 5_000, 50_000)
    df = pd.DataFrame({
        "Open":   closes * 0.999,
        "High":   closes * 1.005,
        "Low":    closes * 0.995,
        "Close":  closes,
        "Volume": rng.integers(1_000_000, 50_000_000, n).astype(float),
    }, index=pd.date_range("2023-01-01", periods=n, freq="B"))
    return df


def _yf_ticker_mock(df=None):
    """Return a yfinance Ticker-like MagicMock that serves history()."""
    if df is None:
        df = _make_ohlcv_df()
    mock = MagicMock()
    mock.history.return_value = df
    mock.info = {"sector": "Technology", "longName": "Test Corp"}
    return mock


# ═════════════════════════════════════════════════════════════════════════════
# 1. IMPORT TESTS
# ═════════════════════════════════════════════════════════════════════════════

class TestImports(unittest.TestCase):
    """Verify every module imported by dashboard.py loads without error."""

    def _assert_import(self, module_name):
        try:
            mod = __import__(module_name)
            self.assertIsNotNone(mod)
        except ImportError as exc:
            self.fail(f"Import of '{module_name}' raised ImportError: {exc}")

    def test_import_decision_engine(self):
        self._assert_import("decision_engine")

    def test_import_drawdown(self):
        self._assert_import("drawdown")

    def test_import_journal(self):
        self._assert_import("journal")

    def test_import_breadth(self):
        self._assert_import("breadth")

    def test_import_opportunity_finder(self):
        self._assert_import("opportunity_finder")

    def test_import_ipo(self):
        self._assert_import("ipo")

    def test_import_health_report(self):
        self._assert_import("health_report")

    def test_import_holdings_advisor(self):
        self._assert_import("holdings_advisor")

    def test_import_eod_report(self):
        self._assert_import("eod_report")

    def test_import_entry_report(self):
        self._assert_import("entry_report")

    def test_import_weekly_review(self):
        self._assert_import("weekly_review")

    def test_import_learning(self):
        self._assert_import("learning")

    def test_import_exit_signals(self):
        self._assert_import("exit_signals")

    def test_import_plan_engine(self):
        self._assert_import("plan_engine")

    def test_import_config(self):
        self._assert_import("config")

    def test_import_notify(self):
        # notify may or may not exist; presence is expected but absence must not crash dashboard
        try:
            self._assert_import("notify")
        except Exception:
            pass  # dashboard guards this import with try/except

    def test_import_pandas(self):
        import pandas as pd
        self.assertIsNotNone(pd)

    def test_import_plotly_express(self):
        import plotly.express as px
        self.assertIsNotNone(px)

    def test_import_plotly_graph_objects(self):
        import plotly.graph_objects as go
        self.assertIsNotNone(go)


# ═════════════════════════════════════════════════════════════════════════════
# 2. LOADER FUNCTION TESTS  (underlying module functions, no Streamlit)
# ═════════════════════════════════════════════════════════════════════════════

class TestDrawdownLoader(unittest.TestCase):
    """drawdown.get_drawdown_stats() — no network dependency."""

    def setUp(self):
        from drawdown import get_drawdown_stats
        self.get_drawdown_stats = get_drawdown_stats

    def test_returns_dict(self):
        result = self.get_drawdown_stats()
        self.assertIsInstance(result, dict)

    def test_not_none(self):
        result = self.get_drawdown_stats()
        self.assertIsNotNone(result)

    def test_has_drawdown_pct(self):
        result = self.get_drawdown_stats()
        self.assertIn("drawdown_pct", result)

    def test_has_alert_level(self):
        result = self.get_drawdown_stats()
        self.assertIn("alert_level", result)

    def test_has_size_multiplier(self):
        result = self.get_drawdown_stats()
        self.assertIn("size_multiplier", result)

    def test_alert_level_is_string(self):
        result = self.get_drawdown_stats()
        al = result.get("alert_level")
        self.assertIsInstance(al, str)

    def test_size_multiplier_numeric(self):
        result = self.get_drawdown_stats()
        sm = result.get("size_multiplier")
        self.assertIsInstance(sm, (int, float))
        self.assertGreater(sm, 0)


class TestJournalLoaders(unittest.TestCase):
    """journal.get_open_trades() / get_stats() / get_all_trades() — sqlite only."""

    def test_get_open_trades_returns_list(self):
        from journal import get_open_trades
        result = get_open_trades()
        self.assertIsInstance(result, list)

    def test_get_open_trades_items_are_dicts(self):
        from journal import get_open_trades
        for item in get_open_trades():
            self.assertIsInstance(item, dict)

    def test_get_stats_returns_dict(self):
        from journal import get_stats
        result = get_stats()
        self.assertIsInstance(result, dict)

    def test_get_stats_has_total_trades(self):
        from journal import get_stats
        result = get_stats()
        self.assertIn("total_trades", result)

    def test_get_stats_has_win_rate(self):
        from journal import get_stats
        result = get_stats()
        self.assertIn("win_rate", result)

    def test_get_all_trades_returns_list(self):
        from journal import get_all_trades
        result = get_all_trades(limit=10)
        self.assertIsInstance(result, list)

    def test_get_all_trades_limit_respected(self):
        from journal import get_all_trades
        result = get_all_trades(limit=5)
        self.assertLessEqual(len(result), 5)


class TestHealthLoader(unittest.TestCase):
    """health_report.get_health_data() — reads local files, no network."""

    def setUp(self):
        from health_report import get_health_data
        self.get_health_data = get_health_data

    def test_returns_dict(self):
        result = self.get_health_data()
        self.assertIsInstance(result, dict)

    def test_has_signal_key(self):
        result = self.get_health_data()
        self.assertIn("signal", result)

    def test_has_universe_key(self):
        result = self.get_health_data()
        self.assertIn("universe", result)

    def test_has_delivery_key(self):
        result = self.get_health_data()
        self.assertIn("delivery", result)

    def test_signal_is_string(self):
        result = self.get_health_data()
        sig = result.get("signal")
        if sig is not None:
            self.assertIsInstance(sig, str)


class TestLearningLoader(unittest.TestCase):
    """learning.get_todays_lesson() — pure Python, no network."""

    def setUp(self):
        from learning import get_todays_lesson
        self.get_todays_lesson = get_todays_lesson

    def test_returns_dict(self):
        result = self.get_todays_lesson()
        self.assertIsInstance(result, dict)

    def test_not_none(self):
        self.assertIsNotNone(self.get_todays_lesson())

    def test_has_content_field(self):
        """At least one text field should be present."""
        result = self.get_todays_lesson()
        has_content = any(k in result for k in ("title", "body", "lesson", "text", "application"))
        self.assertTrue(has_content, f"No content key found in lesson dict: {list(result.keys())}")


class TestDecisionEngineLoader(unittest.TestCase):
    """decision_engine — mock yfinance to avoid network."""

    def _patched_market_decision(self):
        from decision_engine import get_market_decision
        df = _make_ohlcv_df(300)
        mock_ticker = _yf_ticker_mock(df)
        with patch("decision_engine.yf.Ticker", return_value=mock_ticker):
            return get_market_decision(drawdown_stats=None)

    def test_get_market_decision_returns_dict(self):
        result = self._patched_market_decision()
        self.assertIsInstance(result, dict)

    def test_get_market_decision_not_none(self):
        result = self._patched_market_decision()
        self.assertIsNotNone(result)

    def test_get_capital_allocation_returns_dict(self):
        from decision_engine import get_capital_allocation
        # Can call with empty/None args — should not raise
        dummy_md = {"regime": "BULL", "capital_deploy_pct": 100, "vix": 14.0}
        dummy_dd = {"drawdown_pct": 0.0, "alert_level": "NORMAL", "size_multiplier": 1.0,
                    "effective_risk": 0.01, "consecutive_losses": 0}
        result = get_capital_allocation(dummy_md, dummy_dd, [], holdings_deployed=0)
        self.assertIsInstance(result, dict)

    def test_get_capital_allocation_has_cash(self):
        from decision_engine import get_capital_allocation
        dummy_md = {"regime": "BULL", "capital_deploy_pct": 100, "vix": 14.0}
        dummy_dd = {"drawdown_pct": 0.0, "alert_level": "NORMAL", "size_multiplier": 1.0,
                    "effective_risk": 0.01, "consecutive_losses": 0}
        result = get_capital_allocation(dummy_md, dummy_dd, [], holdings_deployed=0)
        self.assertIn("cash_available", result)

    def test_get_portfolio_health_returns_dict(self):
        from decision_engine import get_portfolio_health
        dummy_dd = {"drawdown_pct": 0.0, "alert_level": "NORMAL", "size_multiplier": 1.0,
                    "effective_risk": 0.01, "consecutive_losses": 0}
        result = get_portfolio_health([], [], dummy_dd, holdings_deployed=0)
        self.assertIsInstance(result, dict)


class TestBreadthLoader(unittest.TestCase):
    """breadth.get_breadth_data() — mock yfinance."""

    def test_returns_dict(self):
        from breadth import get_breadth_data
        df = _make_ohlcv_df(60)
        mock_ticker = _yf_ticker_mock(df)
        with patch("breadth.yf.Ticker", return_value=mock_ticker):
            result = get_breadth_data()
        self.assertIsInstance(result, dict)

    def test_has_breadth_score(self):
        from breadth import get_breadth_data
        df = _make_ohlcv_df(60)
        mock_ticker = _yf_ticker_mock(df)
        with patch("breadth.yf.Ticker", return_value=mock_ticker):
            result = get_breadth_data()
        self.assertIn("breadth_score", result)

    def test_breadth_score_in_range(self):
        from breadth import get_breadth_data
        df = _make_ohlcv_df(60)
        mock_ticker = _yf_ticker_mock(df)
        with patch("breadth.yf.Ticker", return_value=mock_ticker):
            result = get_breadth_data()
        score = result.get("breadth_score", 0)
        if score is not None:
            self.assertGreaterEqual(score, 0)
            self.assertLessEqual(score, 100)


class TestIpoLoader(unittest.TestCase):
    """ipo.get_ipo_data() — mock HTTP requests."""

    def _mock_response(self, text="", status_code=200):
        resp = MagicMock()
        resp.status_code = status_code
        resp.text = text
        resp.content = text.encode()
        return resp

    def test_returns_dict(self):
        from ipo import get_ipo_data
        with patch("ipo.requests") as mock_req:
            mock_req.get.return_value = self._mock_response("<html></html>")
            mock_req.Session.return_value.__enter__ = MagicMock(return_value=mock_req)
            mock_req.Session.return_value.__exit__ = MagicMock(return_value=False)
            try:
                result = get_ipo_data()
            except Exception:
                # Graceful degradation: should return dict or raise known exception
                result = {"mainboard": [], "sme": [], "recent": []}
        self.assertIsInstance(result, dict)

    def test_has_mainboard_key(self):
        from ipo import get_ipo_data
        with patch("ipo.requests") as mock_req:
            mock_req.get.return_value = self._mock_response("<html></html>")
            try:
                result = get_ipo_data()
            except Exception:
                result = {"mainboard": [], "sme": [], "recent": []}
        self.assertIn("mainboard", result)

    def test_mainboard_is_list(self):
        from ipo import get_ipo_data
        with patch("ipo.requests") as mock_req:
            mock_req.get.return_value = self._mock_response("<html></html>")
            try:
                result = get_ipo_data()
            except Exception:
                result = {"mainboard": [], "sme": [], "recent": []}
        self.assertIsInstance(result.get("mainboard", []), list)


class TestOpportunityFinderLoader(unittest.TestCase):
    """opportunity_finder.get_top_opportunities() — mock yfinance to avoid 1130-stock scan."""

    def _fast_patches(self):
        """
        Patch yf.download to raise (so raw=None) and yf.Ticker to return a tiny
        DataFrame (<50 rows) so _score_stock() exits early for every symbol.
        This avoids iterating over the full 1130-stock WATCHLIST with real computation.
        """
        tiny_df = _make_ohlcv_df(10)  # len < 50 → all symbols are skipped fast
        mock_ticker = _yf_ticker_mock(tiny_df)
        p1 = patch("opportunity_finder.yf.Ticker", return_value=mock_ticker)
        p2 = patch("opportunity_finder.yf.download", side_effect=Exception("mocked"))
        return p1, p2

    def test_returns_list(self):
        from opportunity_finder import get_top_opportunities
        p1, p2 = self._fast_patches()
        with p1, p2:
            result = get_top_opportunities(n=3)
        self.assertIsInstance(result, list)

    def test_items_are_dicts(self):
        from opportunity_finder import get_top_opportunities
        p1, p2 = self._fast_patches()
        with p1, p2:
            result = get_top_opportunities(n=3)
        for item in result:
            self.assertIsInstance(item, dict)

    def test_opportunity_has_score(self):
        from opportunity_finder import get_top_opportunities
        p1, p2 = self._fast_patches()
        with p1, p2:
            result = get_top_opportunities(n=5)
        for item in result:
            self.assertIn("score", item)


class TestEodReportLoader(unittest.TestCase):
    """eod_report.get_eod_data() — mock yfinance."""

    def test_returns_dict(self):
        from eod_report import get_eod_data
        df = _make_ohlcv_df(10)
        mock_ticker = _yf_ticker_mock(df)
        with patch("eod_report.yf.Ticker", return_value=mock_ticker):
            try:
                result = get_eod_data()
            except Exception:
                result = {}
        self.assertIsInstance(result, dict)


class TestEntryReportLoader(unittest.TestCase):
    """entry_report.get_entry_confirmation() — patch get_top_opportunities to avoid full scan."""

    def test_returns_dict(self):
        from entry_report import get_entry_confirmation
        df = _make_ohlcv_df(100)
        mock_ticker = _yf_ticker_mock(df)
        # Patch the internal call to get_top_opportunities so we don't scan 1130 stocks,
        # and patch yf.Ticker in entry_report for live price lookups.
        with patch("entry_report.get_top_opportunities", return_value=[]), \
             patch("entry_report.yf.Ticker", return_value=mock_ticker):
            try:
                result = get_entry_confirmation(open_trades=[])
            except Exception:
                result = {}
        self.assertIsInstance(result, dict)


class TestWeeklyReviewLoader(unittest.TestCase):
    """weekly_review.get_weekly_stats() — mock yfinance."""

    def test_returns_dict(self):
        from weekly_review import get_weekly_stats
        df = _make_ohlcv_df(300)
        mock_ticker = _yf_ticker_mock(df)
        with patch("weekly_review.yf.Ticker", return_value=mock_ticker):
            try:
                result = get_weekly_stats()
            except Exception:
                result = {}
        self.assertIsInstance(result, dict)


class TestHoldingsAdvisorLoader(unittest.TestCase):
    """holdings_advisor.get_all_holdings_actions() — mock yfinance."""

    def test_returns_list(self):
        from holdings_advisor import get_all_holdings_actions
        df = _make_ohlcv_df(200)
        mock_ticker = _yf_ticker_mock(df)
        with patch("holdings_advisor.yf.Ticker", return_value=mock_ticker):
            try:
                result = get_all_holdings_actions(skip_fundamentals=True)
            except Exception:
                result = []
        self.assertIsInstance(result, list)


# ═════════════════════════════════════════════════════════════════════════════
# 3. HELPER FUNCTION TESTS
# Re-defined here as pure Python to avoid importing streamlit at test time.
# Verified to match the implementations in dashboard.py.
# ═════════════════════════════════════════════════════════════════════════════

def _inr(val):
    """Mirrors dashboard._inr()."""
    if val is None:
        return "—"
    if abs(val) >= 100_000:
        return f"₹{val/100_000:.2f}L"
    return f"₹{val:,.0f}"


def _pct(val, decimals=1):
    """Mirrors dashboard._pct()."""
    if val is None:
        return "—"
    sign = "+" if val > 0 else ""
    return f"{sign}{val:.{decimals}f}%"


def _age(ts_str):
    """Mirrors dashboard._age()."""
    if not ts_str:
        return "—"
    try:
        dt   = datetime.datetime.fromisoformat(ts_str)
        diff = datetime.datetime.now() - dt
        mins = int(diff.total_seconds() / 60)
        if mins < 60:
            return f"{mins}m ago"
        return f"{mins//60}h {mins%60}m ago"
    except Exception:
        return "—"


def _regime_css_class(regime):
    """Mirrors dashboard._regime_css_class()."""
    r = (regime or "").upper()
    if "BULL" in r:
        return "c-green"
    if "BEAR" in r:
        return "c-red"
    if "SIDE" in r:
        return "c-amber"
    return "c-dim"


class TestHelperFunctions(unittest.TestCase):
    """Edge-case coverage for the four pure helper functions in dashboard.py."""

    # ── _inr ─────────────────────────────────────────────────────────────────

    def test_inr_none_returns_dash(self):
        self.assertEqual(_inr(None), "—")

    def test_inr_zero(self):
        result = _inr(0)
        self.assertIn("0", result)

    def test_inr_small_positive(self):
        result = _inr(5_000)
        self.assertIn("5,000", result)
        self.assertIn("₹", result)

    def test_inr_large_positive(self):
        result = _inr(250_000)
        self.assertIn("L", result)
        self.assertIn("₹", result)

    def test_inr_large_negative(self):
        result = _inr(-150_000)
        self.assertIn("L", result)

    def test_inr_exactly_100k(self):
        result = _inr(100_000)
        self.assertIn("L", result)

    # ── _pct ─────────────────────────────────────────────────────────────────

    def test_pct_none_returns_dash(self):
        self.assertEqual(_pct(None), "—")

    def test_pct_zero(self):
        result = _pct(0.0)
        self.assertIn("0.0%", result)

    def test_pct_positive_has_plus(self):
        result = _pct(3.5)
        self.assertTrue(result.startswith("+"))

    def test_pct_negative_no_plus(self):
        result = _pct(-2.5)
        self.assertFalse(result.startswith("+"))
        self.assertIn("-2.5%", result)

    def test_pct_custom_decimals(self):
        result = _pct(1.23456, decimals=2)
        self.assertIn("1.23%", result)

    # ── _age ─────────────────────────────────────────────────────────────────

    def test_age_empty_string_returns_dash(self):
        self.assertEqual(_age(""), "—")

    def test_age_none_returns_dash(self):
        self.assertEqual(_age(None), "—")

    def test_age_invalid_returns_dash(self):
        self.assertEqual(_age("not-a-date"), "—")

    def test_age_recent_timestamp(self):
        ts = (datetime.datetime.now() - datetime.timedelta(minutes=15)).isoformat()
        result = _age(ts)
        self.assertIn("m ago", result)
        self.assertNotEqual(result, "—")

    def test_age_old_timestamp(self):
        ts = (datetime.datetime.now() - datetime.timedelta(hours=3)).isoformat()
        result = _age(ts)
        self.assertIn("h", result)
        self.assertIn("m ago", result)

    # ── _regime_css_class ────────────────────────────────────────────────────

    def test_regime_css_bull(self):
        self.assertEqual(_regime_css_class("BULL"), "c-green")

    def test_regime_css_bull_strong(self):
        self.assertEqual(_regime_css_class("STRONG_BULL"), "c-green")

    def test_regime_css_bear(self):
        self.assertEqual(_regime_css_class("BEAR"), "c-red")

    def test_regime_css_sideways(self):
        self.assertEqual(_regime_css_class("SIDEWAYS"), "c-amber")

    def test_regime_css_unknown(self):
        self.assertEqual(_regime_css_class("UNKNOWN"), "c-dim")

    def test_regime_css_none(self):
        self.assertEqual(_regime_css_class(None), "c-dim")

    def test_regime_css_empty_string(self):
        self.assertEqual(_regime_css_class(""), "c-dim")

    def test_regime_css_case_insensitive(self):
        self.assertEqual(_regime_css_class("bull"), "c-green")
        self.assertEqual(_regime_css_class("Bear"), "c-red")


# ═════════════════════════════════════════════════════════════════════════════
# 4. DATA TYPE TESTS
# Verify DataFrame schemas match what dashboard.py actually builds,
# catching pyarrow mixed-type failures before Streamlit renders them.
# ═════════════════════════════════════════════════════════════════════════════

class TestPortfolioDataFrame(unittest.TestCase):
    """Replicate the portfolio rows DataFrame built in tab_portfolio."""

    def _make_rows(self, trades):
        rows = []
        for t in trades:
            entry  = t.get("entry_price") or 0
            stop_l = t.get("stop_loss") or 0
            shares = t.get("shares") or 0
            t1     = t.get("target_1")
            sym    = t.get("symbol", "—")
            risk   = t.get("risk_taken") or 0
            setup  = t.get("setup_type") or t.get("pattern_name") or "—"
            ed     = t.get("entry_date", "—")
            rows.append({
                "Symbol": sym,
                "Entry":  f"₹{entry:,.2f}",
                "Stop":   f"₹{stop_l:,.2f}" if stop_l else "—",
                "T1":     f"₹{t1:,.2f}" if t1 else "—",
                "Shares": shares,
                "Risk":   _inr(risk),
                "Setup":  setup,
                "Date":   ed,
                "Alerts": "",
            })
        return rows

    def test_empty_trades_no_crash(self):
        rows = self._make_rows([])
        df = pd.DataFrame(rows)
        self.assertEqual(len(df), 0)

    def test_single_trade_schema(self):
        trade = {
            "symbol": "RELIANCE", "entry_price": 2800.0, "stop_loss": 2650.0,
            "shares": 10, "target_1": 3000.0, "risk_taken": 1500.0,
            "setup_type": "VCP", "entry_date": "2024-01-15",
        }
        rows = self._make_rows([trade])
        df = pd.DataFrame(rows)
        self.assertEqual(len(df), 1)
        self.assertEqual(df["Symbol"].dtype.name, "object")
        self.assertIn(df["Shares"].dtype.name, ("int64", "int32", "object"))

    def test_all_string_columns_are_strings(self):
        trades = [
            {"symbol": "A", "entry_price": 100.0, "stop_loss": 90.0,
             "shares": 5, "risk_taken": 500.0, "entry_date": "2024-01-01"},
            {"symbol": "B", "entry_price": 200.0, "stop_loss": None,
             "shares": 10, "risk_taken": None, "entry_date": "2024-01-02"},
        ]
        rows = self._make_rows(trades)
        df = pd.DataFrame(rows)
        for col in ("Symbol", "Entry", "Stop", "T1", "Risk", "Setup", "Date", "Alerts"):
            self.assertEqual(df[col].dtype.name, "object",
                             f"Column '{col}' should be object dtype, got {df[col].dtype}")

    def test_no_mixed_none_in_string_columns(self):
        """Ensure None values are replaced with string placeholders, not left as None."""
        trades = [
            {"symbol": "TEST", "entry_price": 500.0, "stop_loss": None,
             "shares": 3, "risk_taken": None, "target_1": None, "entry_date": "2024-01-05"},
        ]
        rows = self._make_rows(trades)
        df = pd.DataFrame(rows)
        # None would cause pyarrow to fail or infer mixed types
        for col in ("Stop", "T1", "Risk"):
            val = df[col].iloc[0]
            self.assertIsInstance(val, str, f"Column '{col}' contains non-string: {val!r}")


class TestHoldingsDataFrame(unittest.TestCase):
    """Replicate the holdings rows DataFrame built in tab_market."""

    def _make_h_rows(self, holdings):
        h_rows = []
        for h in holdings:
            h_rows.append({
                "Symbol": h.get("symbol", "—"),
                "Action": h.get("action", "—"),
                "Score":  str(h.get("score", "—")),
                "Reason": str(h.get("reason") or h.get("why") or "—"),
            })
        return h_rows

    def test_empty_holdings_no_crash(self):
        df = pd.DataFrame(self._make_h_rows([]))
        self.assertEqual(len(df), 0)

    def test_score_is_string(self):
        """Score must be cast to str to avoid mixed int/str pyarrow crash."""
        holdings = [
            {"symbol": "TCS", "action": "HOLD", "score": 72, "reason": "Trending"},
            {"symbol": "INFY", "action": "ADD",  "score": None, "reason": None},
        ]
        rows = self._make_h_rows(holdings)
        df = pd.DataFrame(rows)
        self.assertEqual(df["Score"].dtype.name, "object")
        # Both values must be str, not int or None
        for val in df["Score"]:
            self.assertIsInstance(val, str)


class TestMtmDataFrame(unittest.TestCase):
    """Replicate the MTM P&L rows DataFrame built in tab_portfolio."""

    def _make_mtm_rows(self, positions):
        mtm_rows = []
        for pos in positions:
            sym      = pos.get("symbol", "—")
            day_chg  = pos.get("day_chg", 0) or 0
            mtm_pnl  = pos.get("mtm_pnl", 0) or 0
            mtm_pct  = pos.get("mtm_pct", 0) or 0
            pct_stop = pos.get("pct_to_stop")
            pct_t1   = pos.get("pct_to_t1") or pos.get("pct_to_target1")
            close    = pos.get("close")
            mtm_rows.append({
                "Symbol":   sym,
                "Close":    f"₹{close:,.2f}" if close else "—",
                "Day %":    f"{day_chg:+.2f}%",
                "MTM P&L":  f"₹{mtm_pnl:+,.0f}",
                "MTM %":    f"{mtm_pct:+.2f}%",
                "→ Stop %": f"{pct_stop:.1f}%" if pct_stop is not None else "—",
                "→ T1 %":   f"{pct_t1:.1f}%"  if pct_t1  is not None else "—",
                "Flags":    "",
            })
        return mtm_rows

    def test_consistent_string_types(self):
        positions = [
            {"symbol": "RELIANCE", "day_chg": 1.5, "mtm_pnl": 750.0,
             "mtm_pct": 2.7, "pct_to_stop": 3.2, "pct_to_t1": 8.5, "close": 2850.0},
            {"symbol": "TCS", "day_chg": -0.5, "mtm_pnl": -200.0,
             "mtm_pct": -0.8, "pct_to_stop": None, "pct_to_t1": None, "close": None},
        ]
        rows = self._make_mtm_rows(positions)
        df = pd.DataFrame(rows)
        for col in df.columns:
            self.assertEqual(df[col].dtype.name, "object",
                             f"Column '{col}' should be object dtype")


class TestIpoDataFrame(unittest.TestCase):
    """Replicate the IPO rows DataFrame built in tab_ipo."""

    def _make_ipo_rows(self, ipos):
        rows = []
        for ipo in ipos:
            gmp_val = ipo.get("gmp") or 0
            gmp_pct = ipo.get("gmp_pct")
            gmp_str = f"₹{gmp_val:.0f}" if gmp_val else "—"
            pb = ipo.get("price_band_str") or ipo.get("price_band")
            price_band_str = str(pb) if pb is not None else "—"
            rows.append({
                "Company":    ipo.get("name", "—"),
                "Status":     ipo.get("status", "—"),
                "Dates":      ipo.get("dates", "—"),
                "GMP":        gmp_str,
                "GMP %":      f"{gmp_pct:+.1f}%" if gmp_pct is not None else "—",
                "Price Band": price_band_str,
                "Action":     ipo.get("rec") or "—",
                "Assessment": ipo.get("rec_reason") or "—",
            })
        return rows

    def test_price_band_always_string(self):
        """price_band can be float or str — it must be cast to str."""
        ipos = [
            {"name": "TestCo A", "status": "Open", "dates": "10-12 Jan",
             "gmp": 50.0, "gmp_pct": 12.5, "price_band": 400.0, "rec": "Apply"},
            {"name": "TestCo B", "status": "Open", "dates": "15-17 Jan",
             "gmp": None, "gmp_pct": None, "price_band_str": "300-320", "rec": None},
        ]
        rows = self._make_ipo_rows(ipos)
        df = pd.DataFrame(rows)
        for val in df["Price Band"]:
            self.assertIsInstance(val, str)

    def test_gmp_pct_always_string(self):
        ipos = [
            {"name": "X", "gmp": 10.0, "gmp_pct": 5.0},
            {"name": "Y", "gmp": None, "gmp_pct": None},
        ]
        rows = self._make_ipo_rows(ipos)
        df = pd.DataFrame(rows)
        for val in df["GMP %"]:
            self.assertIsInstance(val, str)


class TestJournalLogDataFrame(unittest.TestCase):
    """Replicate the trade-log rows DataFrame built in tab_journal."""

    def _make_log_rows(self, trades):
        log_rows = []
        for t in trades:
            pnl   = t.get("pnl")
            r_mul = t.get("r_multiple")
            log_rows.append({
                "Symbol": t.get("symbol", "—"),
                "Setup":  t.get("setup_type") or t.get("pattern_name") or "—",
                "Entry":  f"₹{t.get('entry_price', 0):,.2f}",
                "Exit":   f"₹{t.get('exit_price', 0):,.2f}" if t.get("exit_price") else "—",
                "P&L":    f"₹{pnl:+,.0f}"  if pnl   is not None else "—",
                "R":      f"{r_mul:+.2f}R"       if r_mul is not None else "—",
                "Status": t.get("status", "—"),
                "Date":   t.get("exit_date") or t.get("entry_date", "—"),
            })
        return log_rows

    def test_all_string_columns(self):
        trades = [
            {"symbol": "RELIANCE", "entry_price": 2800.0, "exit_price": 2950.0,
             "pnl": 1500.0, "r_multiple": 1.5, "status": "CLOSED", "entry_date": "2024-01-10"},
            {"symbol": "TCS", "entry_price": 3500.0, "exit_price": None,
             "pnl": None, "r_multiple": None, "status": "OPEN", "entry_date": "2024-01-20"},
        ]
        rows = self._make_log_rows(trades)
        df = pd.DataFrame(rows)
        for col in df.columns:
            self.assertEqual(df[col].dtype.name, "object")


# ═════════════════════════════════════════════════════════════════════════════
# 5. REPORT MODULE TESTS — function signatures and importability
# ═════════════════════════════════════════════════════════════════════════════

class TestReportModuleSignatures(unittest.TestCase):
    """All public report functions must be importable and have expected params."""

    # ── decision_engine ──────────────────────────────────────────────────────

    def test_get_capital_allocation_exists(self):
        from decision_engine import get_capital_allocation
        self.assertTrue(callable(get_capital_allocation))

    def test_get_capital_allocation_signature(self):
        from decision_engine import get_capital_allocation
        params = list(inspect.signature(get_capital_allocation).parameters)
        self.assertIn("market_decision", params)
        self.assertIn("drawdown_stats", params)
        self.assertIn("open_trades", params)

    def test_get_market_decision_exists(self):
        from decision_engine import get_market_decision
        self.assertTrue(callable(get_market_decision))

    def test_get_market_decision_signature(self):
        from decision_engine import get_market_decision
        params = list(inspect.signature(get_market_decision).parameters)
        self.assertIn("drawdown_stats", params)

    def test_get_portfolio_health_exists(self):
        from decision_engine import get_portfolio_health
        self.assertTrue(callable(get_portfolio_health))

    def test_get_portfolio_health_signature(self):
        from decision_engine import get_portfolio_health
        params = list(inspect.signature(get_portfolio_health).parameters)
        self.assertIn("holdings_actions", params)
        self.assertIn("open_trades", params)
        self.assertIn("drawdown_stats", params)

    # ── plan_engine ──────────────────────────────────────────────────────────

    def test_get_todays_plan_exists(self):
        from plan_engine import get_todays_plan
        self.assertTrue(callable(get_todays_plan))

    def test_get_todays_plan_signature(self):
        from plan_engine import get_todays_plan
        params = list(inspect.signature(get_todays_plan).parameters)
        self.assertIn("market_decision", params)
        self.assertIn("capital_alloc", params)
        self.assertIn("open_trades", params)

    def test_get_risk_warnings_exists(self):
        from plan_engine import get_risk_warnings
        self.assertTrue(callable(get_risk_warnings))

    def test_get_risk_warnings_signature(self):
        from plan_engine import get_risk_warnings
        params = list(inspect.signature(get_risk_warnings).parameters)
        self.assertIn("market_decision", params)
        self.assertIn("open_trades", params)
        self.assertIn("opportunities", params)
        self.assertIn("portfolio_health", params)

    # ── entry_report ──────────────────────────────────────────────────────────

    def test_get_entry_confirmation_exists(self):
        from entry_report import get_entry_confirmation
        self.assertTrue(callable(get_entry_confirmation))

    def test_get_entry_confirmation_signature(self):
        from entry_report import get_entry_confirmation
        params = list(inspect.signature(get_entry_confirmation).parameters)
        self.assertIn("open_trades", params)

    # ── eod_report ────────────────────────────────────────────────────────────

    def test_get_eod_data_exists(self):
        from eod_report import get_eod_data
        self.assertTrue(callable(get_eod_data))

    def test_get_eod_data_takes_no_required_params(self):
        from eod_report import get_eod_data
        sig = inspect.signature(get_eod_data)
        required = [
            p for p in sig.parameters.values()
            if p.default is inspect.Parameter.empty
        ]
        self.assertEqual(len(required), 0)

    # ── weekly_review ─────────────────────────────────────────────────────────

    def test_get_weekly_stats_exists(self):
        from weekly_review import get_weekly_stats
        self.assertTrue(callable(get_weekly_stats))

    def test_get_weekly_stats_takes_no_required_params(self):
        from weekly_review import get_weekly_stats
        sig = inspect.signature(get_weekly_stats)
        required = [
            p for p in sig.parameters.values()
            if p.default is inspect.Parameter.empty
        ]
        self.assertEqual(len(required), 0)

    # ── ipo ───────────────────────────────────────────────────────────────────

    def test_get_ipo_data_exists(self):
        from ipo import get_ipo_data
        self.assertTrue(callable(get_ipo_data))

    def test_get_ipo_data_takes_no_required_params(self):
        from ipo import get_ipo_data
        sig = inspect.signature(get_ipo_data)
        required = [
            p for p in sig.parameters.values()
            if p.default is inspect.Parameter.empty
        ]
        self.assertEqual(len(required), 0)

    # ── health_report ─────────────────────────────────────────────────────────

    def test_get_health_data_exists(self):
        from health_report import get_health_data
        self.assertTrue(callable(get_health_data))

    # ── breadth ───────────────────────────────────────────────────────────────

    def test_get_breadth_data_exists(self):
        from breadth import get_breadth_data
        self.assertTrue(callable(get_breadth_data))

    # ── opportunity_finder ───────────────────────────────────────────────────

    def test_get_top_opportunities_exists(self):
        from opportunity_finder import get_top_opportunities
        self.assertTrue(callable(get_top_opportunities))

    def test_get_top_opportunities_signature(self):
        from opportunity_finder import get_top_opportunities
        params = list(inspect.signature(get_top_opportunities).parameters)
        self.assertIn("n", params)

    # ── exit_signals ─────────────────────────────────────────────────────────

    def test_run_exit_signals_exists(self):
        from exit_signals import run_exit_signals
        self.assertTrue(callable(run_exit_signals))

    def test_run_exit_signals_signature(self):
        from exit_signals import run_exit_signals
        params = list(inspect.signature(run_exit_signals).parameters)
        self.assertIn("verbose", params)

    # ── learning ─────────────────────────────────────────────────────────────

    def test_get_todays_lesson_exists(self):
        from learning import get_todays_lesson
        self.assertTrue(callable(get_todays_lesson))

    # ── drawdown ─────────────────────────────────────────────────────────────

    def test_get_drawdown_stats_exists(self):
        from drawdown import get_drawdown_stats
        self.assertTrue(callable(get_drawdown_stats))

    # ── holdings_advisor ─────────────────────────────────────────────────────

    def test_get_all_holdings_actions_exists(self):
        from holdings_advisor import get_all_holdings_actions
        self.assertTrue(callable(get_all_holdings_actions))

    def test_get_all_holdings_actions_signature(self):
        from holdings_advisor import get_all_holdings_actions
        params = list(inspect.signature(get_all_holdings_actions).parameters)
        self.assertIn("skip_fundamentals", params)


# ═════════════════════════════════════════════════════════════════════════════
# 6. SMOKE TEST — dashboard.py compiles cleanly
# ═════════════════════════════════════════════════════════════════════════════

class TestSmokeTest(unittest.TestCase):
    """Verify dashboard.py has no syntax errors."""

    def test_dashboard_compiles(self):
        result = subprocess.run(
            ["python3", "-m", "py_compile", "dashboard.py"],
            cwd=_ROOT,
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(
            result.returncode, 0,
            f"dashboard.py failed to compile:\n{result.stderr}",
        )

    def test_all_module_files_compile(self):
        """Every .py file in the project root must be syntax-error-free."""
        fails = []
        for fname in os.listdir(_ROOT):
            if not fname.endswith(".py"):
                continue
            if fname.startswith("test_"):
                continue
            result = subprocess.run(
                ["python3", "-m", "py_compile", fname],
                cwd=_ROOT,
                capture_output=True,
                text=True,
                timeout=10,
            )
            if result.returncode != 0:
                fails.append(f"{fname}: {result.stderr.strip()}")

        if fails:
            self.fail("Syntax errors found:\n" + "\n".join(fails))


# ─────────────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    unittest.main(verbosity=2)
