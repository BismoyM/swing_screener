"""Offline tests for the Options tab additions in dashboard.py."""

import ast
import os
import sys
import types
import unittest
from unittest.mock import patch

import pandas as pd
import plotly.graph_objects as go

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_DASHBOARD = os.path.join(_ROOT, "dashboard.py")


def _source():
    with open(_DASHBOARD, "r", encoding="utf-8") as fh:
        return fh.read()


def _tree():
    return ast.parse(_source(), filename=_DASHBOARD)


class _FakeStreamlit:
    def cache_data(self, *args, **kwargs):
        def deco(func):
            func.clear = lambda: None
            return func
        return deco


def _load_option_defs():
    names = {
        "_load_options_book",
        "_load_options_price_map",
        "_load_options_book_mtm",
        "_load_options_surface",
        "_load_options_wide_scan",
        "_options_contract_key",
        "_options_leg_summary",
        "_options_positions_rows",
        "_options_history_rows",
        "_options_scan_summary_rows",
        "_options_match_rows",
        "_options_wall_figure",
    }
    module = ast.Module(
        body=[node for node in _tree().body if isinstance(node, ast.FunctionDef) and node.name in names],
        type_ignores=[],
    )
    ast.fix_missing_locations(module)
    ns = {
        "st": _FakeStreamlit(),
        "pd": pd,
        "go": go,
        "datetime": __import__("datetime"),
        "plotly_layout": lambda: {"template": "plotly_dark", "paper_bgcolor": "rgba(0,0,0,0)", "plot_bgcolor": "rgba(0,0,0,0)"},
    }
    exec(compile(module, _DASHBOARD, "exec"), ns)
    return ns


class TestOptionsTabWiring(unittest.TestCase):
    def test_tab_label_and_variable_counts_match(self):
        tree = _tree()
        labels = None
        unpacked = None
        for node in tree.body:
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name) and target.id == "_TAB_LABELS":
                        labels = [elt.s for elt in node.value.elts]
                    if isinstance(target, ast.Tuple):
                        names = [elt.id for elt in target.elts if isinstance(elt, ast.Name)]
                        if "tab_options" in names:
                            unpacked = names
        self.assertIsNotNone(labels)
        self.assertIsNotNone(unpacked)
        self.assertIn("Options", labels)
        self.assertEqual(labels.index("Options"), labels.index("Paper") + 1)
        self.assertEqual(len(labels), len(unpacked))

    def test_options_modules_imported_only_inside_loaders(self):
        tree = _tree()
        forbidden = {
            "options_chain", "options_paper_engine", "options_oi_scanner",
            "options_strategy", "options_paper_runner",
        }
        top_imports = []
        for node in tree.body:
            if isinstance(node, ast.Import):
                top_imports.extend(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                top_imports.append(node.module)
        self.assertFalse(forbidden.intersection(top_imports))


class TestOptionsLoaders(unittest.TestCase):
    def test_book_loader_returns_expected_shape_without_real_db(self):
        ns = _load_option_defs()
        fake_engine = types.ModuleType("options_paper_engine")
        fake_engine.get_portfolio_state = lambda price_map=None: {
            "cash": 200000, "initial_capital": 200000, "open_positions": 0,
            "cost_basis": 0, "positions_value": 0, "unrealized_pnl": 0,
            "realized_pnl": 0, "total_value": 200000,
            "marked_to_market": False, "return_pct": 0,
        }
        fake_engine.get_open_positions = lambda: []
        fake_engine.get_closed_trades = lambda limit=None: []
        with patch.dict(sys.modules, {"options_paper_engine": fake_engine}):
            result = ns["_load_options_book"]()
        self.assertEqual(sorted(result.keys()), ["closed", "positions", "state"])
        self.assertEqual(result["positions"], [])
        self.assertEqual(result["closed"], [])
        self.assertEqual(result["state"]["cash"], 200000)

    def test_price_loader_maps_token_and_symbol_to_ltp(self):
        ns = _load_option_defs()
        fake_chain = types.ModuleType("options_chain")
        fake_chain.get_quotes = lambda contracts: {"101": {"ltp": "123.45"}}
        with patch.dict(sys.modules, {"options_chain": fake_chain}):
            result = ns["_load_options_price_map"]((("NIFTY26SEP24000CE", "101"),))
        self.assertIsNone(result["error"])
        self.assertEqual(result["prices"]["101"], 123.45)
        self.assertEqual(result["prices"]["NIFTY26SEP24000CE"], 123.45)

    def test_surface_loader_preserves_degraded_error_state(self):
        ns = _load_option_defs()
        fake_scanner = types.ModuleType("options_oi_scanner")
        fake_scanner.scan_symbol = lambda symbol: {
            "symbol": symbol,
            "error": "option quotes unavailable (broker throttled/expired)",
        }
        fake_scanner.oi_walls = lambda underlying: {
            "underlying": underlying,
            "strikes": [],
            "error": "option quotes unavailable (broker throttled/expired)",
        }
        with patch.dict(sys.modules, {"options_oi_scanner": fake_scanner}), patch("time.sleep", lambda _secs: None):
            result = ns["_load_options_surface"](("NIFTY", "BANKNIFTY"), "NIFTY")
        self.assertEqual(len(result["scans"]), 2)
        self.assertTrue(all("error" in row for row in result["scans"]))
        self.assertIn("unavailable", result["walls"]["error"])


class TestOptionsRows(unittest.TestCase):
    def setUp(self):
        self.ns = _load_option_defs()

    def assert_numeric_or_none(self, rows, columns):
        for row in rows:
            for col in columns:
                self.assertFalse(isinstance(row[col], str), "%s mixed string into numeric column" % col)

    def test_empty_book_rows_render_cleanly(self):
        self.assertEqual(self.ns["_options_positions_rows"]([]), [])
        self.assertEqual(self.ns["_options_history_rows"]([]), [])
        self.assertEqual(self.ns["_options_match_rows"]([]), [])

    def test_position_rows_do_not_mix_dash_into_numeric_columns(self):
        positions = [{
            "id": 1, "strategy": "BULL_CALL_SPREAD", "underlying": "NIFTY",
            "expiry": "2026-09-24", "net_debit_total": 5000.0,
            "max_profit": None, "breakeven": 24100.0,
            "target_premium": 140.0, "stop_premium": 70.0,
            "legs": [{"side": "BUY", "strike": 24000, "option_type": "CE", "qty": 65, "entry_premium": 100.0}],
        }]
        rows = self.ns["_options_positions_rows"](positions, {1: {"current_value": None, "unrealized_pnl": None, "unrealized_pct": None}})
        numeric = ["DTE", "Debit Paid", "Current Value", "Unrealized P&L", "Unrealized %", "Max Profit", "Breakeven", "Target", "Stop"]
        self.assert_numeric_or_none(rows, numeric)
        df = pd.DataFrame(rows)
        self.assertNotEqual(df["Debit Paid"].dtype.name, "object")

    def test_history_and_scan_rows_keep_numeric_columns_numeric(self):
        hist = self.ns["_options_history_rows"]([{
            "strategy": "LONG_CALL", "underlying": "NIFTY", "gross_pnl": 1000.0,
            "net_pnl": 780.5, "charges_total": 219.5,
        }])
        self.assert_numeric_or_none(hist, ["Gross P&L", "Net P&L", "Charges"])

        scans = self.ns["_options_scan_summary_rows"]([{
            "symbol": "NIFTY", "spot": 24000.0, "atm": 24000, "pcr": 1.1,
            "call_wall": {"strike": 24500, "oi": 100000, "ratio": 2.0, "is_wall": True},
            "put_wall": {"strike": 23800, "oi": 90000, "ratio": 1.8, "is_wall": True},
        }])
        numeric = ["Spot", "ATM", "PCR", "Call Wall", "Call OI", "Call Ratio", "Put Wall", "Put OI", "Put Ratio"]
        self.assert_numeric_or_none(scans, numeric)

    def test_error_path_is_not_rendered_as_no_signal(self):
        src = _source()
        self.assertIn("data unavailable", src)
        self.assertIn("This is not a data outage", src)
        self.assertIn("elif not _scan_bad", src)


if __name__ == "__main__":
    unittest.main()
