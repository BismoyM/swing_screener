"""
tests/test_strategy_center_ui.py — 16 tests for Dashboard Phase 1 Strategy Center.

Covers: DB read-only, LIVE/STALE label logic, SHADOW-only labeling,
        no broker calls, position rendering, INR formatting, immutability.
"""

from __future__ import annotations

import os
import sqlite3
import sys
import types
import unittest
from datetime import datetime
import sys, os; sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ist import IST as _IST


def _make_streamlit_stub() -> types.ModuleType:
    st = types.ModuleType("streamlit")

    class _CacheData:
        def __call__(self, fn=None, **kwargs):
            if fn is not None:
                return fn
            return lambda f: f

    st.cache_data = _CacheData()
    st.markdown = lambda *a, **kw: None
    st.columns = lambda n: [MagicMock() for _ in range(n if isinstance(n, int) else len(n))]
    st.dataframe = lambda *a, **kw: None
    st.caption = lambda *a, **kw: None
    st.error = lambda *a, **kw: None
    st.expander = MagicMock()
    st.expander.return_value.__enter__ = lambda s: s
    st.expander.return_value.__exit__ = lambda s, *a: False
    return st


def _stub_ui_components() -> types.ModuleType:
    mod = types.ModuleType("ui_components")
    mod.inr = lambda v, **kw: f"₹{v:,.0f}" if v is not None else "₹0"
    mod.pct = lambda v, **kw: f"{v:+.1f}%"
    mod.metric_card = lambda label, value, **kw: f'<div>{label}: {value}</div>'
    mod.section_header = lambda title, **kw: f'<h3>{title}</h3>'
    mod.empty_state = lambda icon, title, sub="", **kw: f'<div>{icon} {title}</div>'
    mod.warn_card = lambda msg, **kw: f'<div class="warn">{msg}</div>'
    mod.status_badge = lambda label, **kw: f'<span>{label}</span>'
    return mod


def _stub_market_status(is_live=False, is_trading_day=False, status="CLOSED",
                         last_update="—", data_age_str="—", source="yfinance",
                         label="CLOSED") -> types.ModuleType:
    mod = types.ModuleType("market_status")

    def get_market_status():
        return dict(
            is_live=is_live, is_trading_day=is_trading_day, status=status,
            last_update=last_update, data_age_str=data_age_str,
            source=source, label=label,
            session_open=None, session_close=None, next_open=None,
        )

    mod.get_market_status = get_market_status
    return mod


def _stub_config(watchlist_size: int = 100) -> types.ModuleType:
    mod = types.ModuleType("config")
    mod.WATCHLIST = [f"SYM{i}" for i in range(watchlist_size)]
    return mod


def _make_phase9_db(path: str) -> None:
    conn = sqlite3.connect(path)
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS p9_vivek_positions (
            id INTEGER PRIMARY KEY, symbol TEXT, status TEXT,
            signal_date TEXT, entry_price REAL, exit_price REAL,
            net_pnl REAL, stop REAL, target_1 REAL,
            exit_date TEXT, exit_reason TEXT, holding_days INTEGER,
            vivek_signal_state TEXT, actual_market_price REAL
        );
        CREATE TABLE IF NOT EXISTS p9_our_shadow (
            id INTEGER PRIMARY KEY, symbol TEXT, signal_date TEXT,
            our_score REAL, vivek_state TEXT
        );
        CREATE TABLE IF NOT EXISTS p9_run_log (
            id INTEGER PRIMARY KEY, run_id TEXT, data_fresh INTEGER
        );
        INSERT INTO p9_vivek_positions
            (symbol, status, signal_date, entry_price, stop, target_1, vivek_signal_state)
            VALUES ('OPEN1', 'OPEN', '2026-08-10', 100.0, 90.0, 115.0, 'BUY');
        INSERT INTO p9_vivek_positions
            (symbol, status, signal_date, stop, target_1, vivek_signal_state)
            VALUES ('PEND1', 'PENDING', '2026-08-10', 88.0, 110.0, 'BUY');
        INSERT INTO p9_vivek_positions
            (symbol, status, exit_date, exit_reason, net_pnl, holding_days, entry_price, exit_price)
            VALUES ('CLOSE1', 'CLOSED', '2026-08-09', 'TARGET', 500.0, 3, 100.0, 115.0);
        INSERT INTO p9_our_shadow (symbol, signal_date, our_score, vivek_state)
            VALUES ('SHAD1', '2026-08-10', 72.5, 'BUY');
        INSERT INTO p9_run_log (run_id, data_fresh) VALUES ('2026-08-10', 1);
    """)
    conn.commit()
    conn.close()


def _load_sc(st_mod=None, ms_mod=None, cfg_mod=None, cache_dir: str = "/tmp") -> types.ModuleType:
    mods = {
        "streamlit": st_mod or _make_streamlit_stub(),
        "market_status": ms_mod or _stub_market_status(),
        "config": cfg_mod or _stub_config(),
        "ui_components": _stub_ui_components(),
    }
    ohlcv = types.ModuleType("ohlcv_cache")
    ohlcv._CACHE_DIR = cache_dir
    mods["ohlcv_cache"] = ohlcv

    with patch.dict("sys.modules", mods):
        if "strategy_center_ui" in sys.modules:
            del sys.modules["strategy_center_ui"]
        import strategy_center_ui as sc
        return sc


# ═════════════════════════════════════════════════════════════════════════════

class TestPhase9DBRead(unittest.TestCase):

    def setUp(self):
        import tempfile
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp.name, "phase9.db")
        _make_phase9_db(self.db_path)

    def tearDown(self):
        self.tmp.cleanup()

    def test_phase9_db_read(self):
        sc = _load_sc()
        data = sc._load_phase9_data(db_path=self.db_path)
        assert len(data["open_positions"]) == 1
        assert len(data["pending_positions"]) == 1
        assert len(data["closed_positions"]) == 1
        assert len(data["our_shadow_signals"]) == 1
        assert data["realized_pnl"] == pytest.approx(500.0)

    def test_empty_db(self):
        sc = _load_sc()
        data = sc._load_phase9_data(db_path="/nonexistent/phase9.db")
        assert data["open_positions"] == []
        assert data["pending_positions"] == []
        assert data["our_shadow_signals"] == []
        assert data["realized_pnl"] == 0.0
        assert data["run_log"] is None

    def test_db_not_mutated(self):
        sc = _load_sc()
        count_before = sqlite3.connect(self.db_path).execute(
            "SELECT COUNT(*) FROM p9_vivek_positions"
        ).fetchone()[0]
        sc._load_phase9_data(db_path=self.db_path)
        count_after = sqlite3.connect(self.db_path).execute(
            "SELECT COUNT(*) FROM p9_vivek_positions"
        ).fetchone()[0]
        assert count_before == count_after

    def test_vivek_pending_renders(self):
        sc = _load_sc()
        data = sc._load_phase9_data(db_path=self.db_path)
        assert "PEND1" in [p["symbol"] for p in data["pending_positions"]]

    def test_vivek_open_renders(self):
        sc = _load_sc()
        data = sc._load_phase9_data(db_path=self.db_path)
        pos = data["open_positions"][0]
        assert pos["symbol"] == "OPEN1"
        assert pos["entry_price"] == pytest.approx(100.0)
        assert pos["stop"] == pytest.approx(90.0)
        assert pos["target_1"] == pytest.approx(115.0)

    def test_vivek_closed_renders(self):
        sc = _load_sc()
        data = sc._load_phase9_data(db_path=self.db_path)
        pos = data["closed_positions"][0]
        assert pos["symbol"] == "CLOSE1"
        assert pos["exit_reason"] == "TARGET"
        assert pos["net_pnl"] == pytest.approx(500.0)

    def test_our_shadow_renders(self):
        sc = _load_sc()
        data = sc._load_phase9_data(db_path=self.db_path)
        sig = data["our_shadow_signals"][0]
        assert sig["symbol"] == "SHAD1"
        assert sig["our_score"] == pytest.approx(72.5)

    def test_our_shadow_no_paper_position(self):
        sc = _load_sc()
        data = sc._load_phase9_data(db_path=self.db_path)
        vivek_syms = (
            [p["symbol"] for p in data["open_positions"]]
            + [p["symbol"] for p in data["pending_positions"]]
            + [p["symbol"] for p in data["closed_positions"]]
        )
        assert "SHAD1" not in vivek_syms


class TestLiveStatusLogic(unittest.TestCase):

    def test_market_closed_no_live_label(self):
        sc = _load_sc()
        result = sc._is_data_fresh({"is_live": False}, run_log=None)
        assert result is False

    def test_live_status_shown(self):
        sc = _load_sc()
        today = datetime.now(_IST).strftime("%Y-%m-%d")
        ms = {"is_live": True, "_cache_mtime_ist": None}
        result = sc._is_data_fresh(ms, run_log={"run_id": today, "data_fresh": 1})
        assert result is True

    def test_stale_data_shown(self):
        sc = _load_sc()
        ms = {"is_live": True, "_cache_mtime_ist": None}
        result = sc._is_data_fresh(ms, run_log=None)
        assert result is False

    def test_cache_pre_market_open_not_fresh(self):
        sc = _load_sc()
        today = datetime.now(_IST).date()
        pre_open = datetime(today.year, today.month, today.day, 8, 0, 0, tzinfo=_IST)
        result = sc._is_data_fresh({"is_live": True, "_cache_mtime_ist": pre_open}, run_log=None)
        assert result is False

    def test_cache_post_market_open_is_fresh(self):
        sc = _load_sc()
        today = datetime.now(_IST).date()
        post_open = datetime(today.year, today.month, today.day, 9, 30, 0, tzinfo=_IST)
        result = sc._is_data_fresh({"is_live": True, "_cache_mtime_ist": post_open}, run_log=None)
        assert result is True


class TestFormattingAndLabels(unittest.TestCase):

    def test_pnl_inr_format(self):
        from ui_components import inr
        assert "500" in inr(500.0)
        assert "1,000" in inr(1000.0)

    def test_our_shadow_label_present(self):
        captured = []
        st = _make_streamlit_stub()
        st.markdown = lambda html, **kw: captured.append(html)
        sc = _load_sc(st_mod=st)
        sc.render_our_shadow({"our_shadow_signals": [], "total_our_signals": 0})
        joined = " ".join(str(c) for c in captured)
        assert "SHADOW" in joined
        assert "NO POSITIONS" in joined


class TestNoBrokerCalls(unittest.TestCase):

    def test_no_broker_calls(self):
        src = (ROOT / "strategy_center_ui.py").read_text()
        forbidden = ["SmartConnect", "smartapi", "place_order", "modify_order",
                     "cancel_order", "order_book", "kiteconnect", "NorenApi"]
        for term in forbidden:
            assert term not in src, f"Forbidden broker term '{term}' found in strategy_center_ui.py"


if __name__ == "__main__":
    unittest.main()
