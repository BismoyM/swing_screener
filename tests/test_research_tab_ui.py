"""
tests/test_research_tab_ui.py — Phase 11 Research tab unit tests.

All 295 pre-existing tests must remain green. These 14+ tests must also pass.
No network calls, no broker calls, no strategy mutations.
"""

import os
import sqlite3
import tempfile
import textwrap
from unittest.mock import MagicMock, patch

import pytest


# ── helpers ───────────────────────────────────────────────────────────────────

def _make_phase9_db(path: str, vivek_rows=None, shadow_rows=None, run_rows=None):
    """Create a minimal phase9.db fixture with the expected schema."""
    conn = sqlite3.connect(path)
    conn.execute(
        """CREATE TABLE p9_vivek_positions (
            id INTEGER PRIMARY KEY,
            symbol TEXT, status TEXT, run_id TEXT,
            entry_price REAL, stop REAL, target_1 REAL,
            net_pnl REAL, exit_reason TEXT, exit_date TEXT,
            holding_days INTEGER, vivek_signal_state TEXT
        )"""
    )
    conn.execute(
        """CREATE TABLE p9_our_shadow (
            id INTEGER PRIMARY KEY,
            symbol TEXT, signal_date TEXT, our_score REAL,
            vivek_state TEXT, run_id TEXT
        )"""
    )
    conn.execute(
        """CREATE TABLE p9_run_log (
            id INTEGER PRIMARY KEY,
            run_id TEXT, status TEXT, data_fresh INTEGER,
            open_positions INTEGER, realized_pnl REAL
        )"""
    )

    for row in (vivek_rows or []):
        conn.execute(
            "INSERT INTO p9_vivek_positions "
            "(symbol, status, run_id, entry_price, stop, target_1, net_pnl, exit_reason, exit_date, holding_days) "
            "VALUES (?,?,?,?,?,?,?,?,?,?)",
            row,
        )
    for row in (shadow_rows or []):
        conn.execute(
            "INSERT INTO p9_our_shadow (symbol, signal_date, our_score, vivek_state, run_id) "
            "VALUES (?,?,?,?,?)",
            row,
        )
    for row in (run_rows or []):
        conn.execute(
            "INSERT INTO p9_run_log (run_id, status, data_fresh, open_positions, realized_pnl) "
            "VALUES (?,?,?,?,?)",
            row,
        )
    conn.commit()
    conn.close()


def _make_phase10_report(path: str, *, decision="OOS INCONCLUSIVE", bad_table=False):
    """Write a minimal PHASE10_SMA200_OOS_REPORT.md for parsing tests."""
    if bad_table:
        content = "# Phase 10\n## Results Summary\nno table here\n## Decision\nUNKNOWN\n"
    else:
        content = textwrap.dedent(
            f"""
            # Phase 10 SMA200 OOS Report
            Run date: 2026-08-11
            OOS period: 2025-01-01 → 2026-08-11

            ## Results Summary

            | Metric | VIVEK BASELINE | VIVEK+SMA200 |
            |---|---|---|
            | trade_count | 250 | 63 |
            | profit_factor | 1.64 | 1.96 |
            | net_pnl | ₹360,216 | ₹146,123 |
            | max_drawdown | ₹-70,987 | ₹-38,183 |

            ## Decision

            {decision}
            """
        ).strip()
    with open(path, "w") as fh:
        fh.write(content)


# ── module-level guard ────────────────────────────────────────────────────────

# Patch streamlit at import time so research_tab_ui can be imported in a test context.
_ST_MOCK = MagicMock()
import sys

# Prefer the real package when it is installed. setdefault alone is not enough:
# this module is imported during collection, often before anything has imported
# streamlit, so the mock would win and then outlive this file -- every later
# test in the process inherits it and 'import streamlit.testing.v1' fails with
# 'streamlit is not a package', silently skipping the AppTest UI tests.
try:  # pragma: no cover - depends on the environment
    import streamlit  # noqa: F401
except Exception:
    sys.modules.setdefault("streamlit", _ST_MOCK)

# Also mock ui_components so the import doesn't fail in CI (no installed Streamlit).
_UI_MOCK = MagicMock()
_UI_MOCK.section_header = lambda t: f"<h3>{t}</h3>"
_UI_MOCK.metric_card = lambda *a, **kw: "<div>metric</div>"
_UI_MOCK.empty_state = lambda *a, **kw: "<div>empty</div>"
_UI_MOCK.warn_card = lambda *a, **kw: "<div>warn</div>"
_UI_MOCK.inr = lambda v: f"₹{v:,.2f}"
try:  # pragma: no cover - depends on the environment
    import ui_components  # noqa: F401
except Exception:
    sys.modules.setdefault("ui_components", _UI_MOCK)


# ── Phase 10 parser tests ──────────────────────────────────────────────────────

class TestParsePhase10Report:
    def test_parse_success_returns_dict(self, tmp_path):
        rpt = str(tmp_path / "report.md")
        _make_phase10_report(rpt)

        # Clear st.cache_data for clean state
        with patch("streamlit.cache_data", lambda **kw: lambda fn: fn):
            from research_tab_ui import _parse_phase10_report
            result = _parse_phase10_report.__wrapped__(rpt) if hasattr(
                _parse_phase10_report, "__wrapped__"
            ) else _parse_phase10_report(rpt)

        assert result is not None
        assert result["run_date"] == "2026-08-11"
        assert result["oos_period"] == "2025-01-01 → 2026-08-11"
        assert "decision" in result
        assert "OOS INCONCLUSIVE" in result["decision"]

    def test_parse_metrics_present(self, tmp_path):
        rpt = str(tmp_path / "report.md")
        _make_phase10_report(rpt)
        with patch("streamlit.cache_data", lambda **kw: lambda fn: fn):
            from research_tab_ui import _parse_phase10_report
            fn = getattr(_parse_phase10_report, "__wrapped__", _parse_phase10_report)
            result = fn(rpt)
        assert result is not None
        m = result["metrics"]
        assert "trade_count" in m
        assert m["trade_count"] == ("250", "63")
        assert m["profit_factor"] == ("1.64", "1.96")

    def test_parse_missing_file_returns_none(self, tmp_path):
        with patch("streamlit.cache_data", lambda **kw: lambda fn: fn):
            from research_tab_ui import _parse_phase10_report
            fn = getattr(_parse_phase10_report, "__wrapped__", _parse_phase10_report)
            result = fn(str(tmp_path / "nonexistent.md"))
        assert result is None

    def test_parse_bad_table_returns_none(self, tmp_path):
        rpt = str(tmp_path / "report.md")
        _make_phase10_report(rpt, bad_table=True)
        with patch("streamlit.cache_data", lambda **kw: lambda fn: fn):
            from research_tab_ui import _parse_phase10_report
            fn = getattr(_parse_phase10_report, "__wrapped__", _parse_phase10_report)
            result = fn(rpt)
        assert result is None


# ── Phase 9 DB loader tests ────────────────────────────────────────────────────

class TestLoadPhase9Summary:
    def test_db_absent_returns_available_false(self, tmp_path):
        with patch("streamlit.cache_data", lambda **kw: lambda fn: fn):
            from research_tab_ui import _load_phase9_summary
            fn = getattr(_load_phase9_summary, "__wrapped__", _load_phase9_summary)
            result = fn(str(tmp_path / "missing.db"))
        assert result["available"] is False

    def test_db_present_returns_available_true(self, tmp_path):
        db = str(tmp_path / "phase9.db")
        _make_phase9_db(
            db,
            vivek_rows=[
                ("RELIANCE", "OPEN",   "2026-08-12", 2800, 2650, 3000, 0.0, None, None, 0),
                ("TCS",      "CLOSED", "2026-08-12", 3500, 3300, 3800, 1500.0, "TARGET1", "2026-08-11", 5),
            ],
            run_rows=[("2026-08-12", "OK", 1, 1, 1500.0)],
        )
        with patch("streamlit.cache_data", lambda **kw: lambda fn: fn):
            from research_tab_ui import _load_phase9_summary
            fn = getattr(_load_phase9_summary, "__wrapped__", _load_phase9_summary)
            result = fn(db)
        assert result["available"] is True
        assert result["open"] == 1
        assert result["closed"] == 1
        assert result["realized_pnl"] == pytest.approx(1500.0)

    def test_db_not_mutated(self, tmp_path):
        db = str(tmp_path / "phase9.db")
        _make_phase9_db(
            db,
            vivek_rows=[("HDFC", "OPEN", "2026-08-12", 1700, 1600, 1900, 0.0, None, None, 0)],
        )
        conn = sqlite3.connect(db)
        before = conn.execute("SELECT COUNT(*) FROM p9_vivek_positions").fetchone()[0]
        conn.close()

        with patch("streamlit.cache_data", lambda **kw: lambda fn: fn):
            from research_tab_ui import _load_phase9_summary
            fn = getattr(_load_phase9_summary, "__wrapped__", _load_phase9_summary)
            fn(db)

        conn = sqlite3.connect(db)
        after = conn.execute("SELECT COUNT(*) FROM p9_vivek_positions").fetchone()[0]
        conn.close()
        assert before == after

    def test_profit_factor_positive(self, tmp_path):
        db = str(tmp_path / "phase9.db")
        _make_phase9_db(
            db,
            vivek_rows=[
                ("AAA", "CLOSED", "2026-08-12", 100, 90, 120, 2000.0, "TARGET1", "2026-08-10", 3),
                ("BBB", "CLOSED", "2026-08-12", 200, 190, 250, -500.0, "STOP",    "2026-08-11", 2),
            ],
        )
        with patch("streamlit.cache_data", lambda **kw: lambda fn: fn):
            from research_tab_ui import _load_phase9_summary
            fn = getattr(_load_phase9_summary, "__wrapped__", _load_phase9_summary)
            result = fn(db)
        assert result["profit_factor"] == pytest.approx(4.0)  # 2000 / 500


# ── Confluence loader tests ────────────────────────────────────────────────────

class TestLoadConfluenceData:
    def test_absent_db_returns_not_available(self, tmp_path):
        with patch("streamlit.cache_data", lambda **kw: lambda fn: fn):
            from research_tab_ui import _load_confluence_data
            fn = getattr(_load_confluence_data, "__wrapped__", _load_confluence_data)
            result = fn(str(tmp_path / "missing.db"))
        assert result["available"] is False

    def test_agree_symbols_detected(self, tmp_path):
        db = str(tmp_path / "phase9.db")
        _make_phase9_db(
            db,
            vivek_rows=[
                ("RELIANCE", "OPEN", "2026-08-12", 2800, 2650, 3000, 0.0, None, None, 0),
                ("TCS",      "OPEN", "2026-08-12", 3500, 3300, 3800, 0.0, None, None, 0),
            ],
            shadow_rows=[
                ("RELIANCE", "2026-08-12", 72.0, "BULLISH", "2026-08-12"),
                ("INFY",     "2026-08-12", 55.0, "NEUTRAL", "2026-08-12"),
            ],
            run_rows=[("2026-08-12", "OK", 1, 2, 0.0)],
        )
        with patch("streamlit.cache_data", lambda **kw: lambda fn: fn):
            from research_tab_ui import _load_confluence_data
            fn = getattr(_load_confluence_data, "__wrapped__", _load_confluence_data)
            result = fn(db)
        assert result["available"] is True
        assert "RELIANCE" in result["agree"]
        assert "TCS" in result["vivek_only"]
        assert "INFY" in result["our_only"]


# ── Architecture / constraint tests ───────────────────────────────────────────

class TestArchitectureConstraints:
    def test_no_broker_calls_in_module(self):
        """research_tab_ui.py must not call any broker API."""
        src_path = os.path.join(
            os.path.dirname(os.path.dirname(__file__)), "research_tab_ui.py"
        )
        src = open(src_path).read()
        forbidden = ["SmartConnect", "smartapi", "place_order", "modify_order",
                     "cancel_order", "generate_session"]
        for kw in forbidden:
            assert kw not in src, f"Forbidden broker call '{kw}' found in research_tab_ui.py"

    def test_vivek_is_primary_label_present(self):
        src_path = os.path.join(
            os.path.dirname(os.path.dirname(__file__)), "research_tab_ui.py"
        )
        src = open(src_path).read()
        assert "PRIMARY" in src, "VIVEK must be labeled PRIMARY"

    def test_our_is_shadow_label_present(self):
        src_path = os.path.join(
            os.path.dirname(os.path.dirname(__file__)), "research_tab_ui.py"
        )
        src = open(src_path).read()
        assert "SHADOW" in src, "OUR must be labeled SHADOW or RESEARCH"

    def test_confluence_comparison_only_label(self):
        src_path = os.path.join(
            os.path.dirname(os.path.dirname(__file__)), "research_tab_ui.py"
        )
        src = open(src_path).read()
        assert "COMPARISON" in src.upper() or "comparison" in src, (
            "CONFLUENCE must be described as a comparison layer"
        )

    def test_sma200_research_only_label(self):
        src_path = os.path.join(
            os.path.dirname(os.path.dirname(__file__)), "research_tab_ui.py"
        )
        src = open(src_path).read()
        assert "SMA200" in src, "SMA200 must be mentioned in the Research tab"
        assert "RESEARCH ONLY" in src or "research only" in src.lower(), (
            "SMA200 must be labeled research only"
        )

    def test_confirmed_buy_label_present(self):
        """CONFIRMED_BUY must replace the old BUY / Golden Cross label."""
        src_path = os.path.join(
            os.path.dirname(os.path.dirname(__file__)), "research_tab_ui.py"
        )
        src = open(src_path).read()
        assert "CONFIRMED_BUY" in src, (
            "Filter label must use CONFIRMED_BUY, not plain 'BUY / Golden Cross'"
        )

    def test_phase8_data_unavailable_text_present(self):
        """D1 decision: Phase 8 must say Data unavailable, not hard-code numbers."""
        src_path = os.path.join(
            os.path.dirname(os.path.dirname(__file__)), "research_tab_ui.py"
        )
        src = open(src_path).read()
        assert "Data unavailable" in src or "unavailable" in src.lower(), (
            "Phase 8 must display 'Data unavailable' when no report exists"
        )

    def test_phase10_runtime_parsed_not_hardcoded(self):
        """D4 decision: Phase 10 metrics come from runtime parsing, not hard-coded strings."""
        src_path = os.path.join(
            os.path.dirname(os.path.dirname(__file__)), "research_tab_ui.py"
        )
        src = open(src_path).read()
        # The parsing function must be defined
        assert "_parse_phase10_report" in src, (
            "Must define _parse_phase10_report() for runtime parsing"
        )
        # Numbers from the report must NOT be hard-coded as literals
        assert "360,216" not in src, "Net P&L ₹360,216 must not be hard-coded"
        assert "146,123" not in src, "Net P&L ₹146,123 must not be hard-coded"

    def test_phase9_db_read_only_uri(self):
        """phase9.db must always be opened with mode=ro."""
        src_path = os.path.join(
            os.path.dirname(os.path.dirname(__file__)), "research_tab_ui.py"
        )
        src = open(src_path).read()
        assert "mode=ro" in src, "phase9.db must be opened read-only (mode=ro)"

    def test_no_independent_yfinance_calls(self):
        """No direct yfinance calls — use existing market_data / cache layer."""
        src_path = os.path.join(
            os.path.dirname(os.path.dirname(__file__)), "research_tab_ui.py"
        )
        src = open(src_path).read()
        assert "yf.download" not in src and "yfinance.download" not in src, (
            "research_tab_ui must not call yfinance directly"
        )
