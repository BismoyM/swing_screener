import os
import sys
import unittest
from unittest.mock import MagicMock, patch

import pandas as pd

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)


def _candles(n=65):
    """Return n rows of mock daily OHLCV with a date column (all past dates)."""
    import numpy as np
    dates = pd.date_range(end=pd.Timestamp.today() - pd.Timedelta(days=1), periods=n, freq="B")
    return pd.DataFrame(
        {
            "date": dates.strftime("%Y-%m-%d"),
            "Open": np.linspace(90.0, 110.0, n),
            "High": np.linspace(91.0, 111.0, n),
            "Low": np.linspace(89.0, 109.0, n),
            "Close": np.linspace(90.0, 110.0, n),
            "Volume": [1000.0] * n,
        }
    )


def _signal_df(sma40=95.0, n=65):
    import numpy as np
    return pd.DataFrame({"VEQ_SMA40": [sma40] * n})


def _state(signal="HOLD", confirmed_buy=False, exit_conservative=False, exit_aggressive=False, has_data=True):
    return {
        "signal": signal,
        "confirmed_buy": confirmed_buy,
        "exit_conservative": exit_conservative,
        "exit_aggressive": exit_aggressive,
        "has_data": has_data,
        "atr40": 3.2,
        "trend": "BULLISH",
    }


# Entries are switched off in production (vivek_paper_runner.VIVEK_ENTRIES_ENABLED = False,
# 2026-10-29: swing book discarded at PF 0.69). These tests verify the entry machinery
# itself, so they run with the switch on; TestEntriesDisabled covers the switch.
@patch("vivek_paper_runner.VIVEK_ENTRIES_ENABLED", True)
class TestVivekPaperRunner(unittest.TestCase):

    @patch("vivek_paper_runner._get_paper_engine")
    @patch("vivek_paper_runner.get_vivek_state")
    @patch("vivek_paper_runner.generate_vivek_signals")
    @patch("vivek_paper_runner.get_candles")
    def test_dry_run_returns_correct_structure(self, mock_candles, mock_signals, mock_state, mock_engine_factory):
        from vivek_paper_runner import run_vivek_paper_scan

        engine = MagicMock()
        engine.get_position_by_symbol.return_value = None
        engine.get_open_positions.return_value = []
        mock_engine_factory.return_value = engine
        mock_candles.return_value = _candles()
        mock_signals.return_value = _signal_df()
        mock_state.return_value = _state(signal="HOLD")

        result = run_vivek_paper_scan(symbols=["INFY"], dry_run=True)

        self.assertEqual(set(result.keys()), {"entered", "exited", "stopped", "partial", "skipped", "errors", "symbols_scanned"})
        self.assertEqual(result["symbols_scanned"], 1)
        self.assertEqual(result["entered"], [])
        self.assertEqual(result["exited"], [])
        self.assertEqual(result["errors"], [])
        self.assertEqual(result["skipped"][0]["reason"], "no_action")

    @patch("vivek_paper_runner._is_market_open", return_value=True)
    @patch("vivek_paper_runner._get_paper_engine")
    @patch("vivek_paper_runner.get_ltp", return_value=100.0)
    @patch("vivek_paper_runner.get_vivek_state")
    @patch("vivek_paper_runner.generate_vivek_signals")
    @patch("vivek_paper_runner.get_candles")
    def test_entry_logic_fires_when_buy_and_no_open_position(
        self, mock_candles, mock_signals, mock_state, mock_ltp, mock_engine_factory, mock_market_open
    ):
        from vivek_paper_runner import run_vivek_paper_scan

        engine = MagicMock()
        engine.get_position_by_symbol.return_value = None
        engine.record_signal.return_value = 42
        engine.open_position.return_value = {"id": 9}
        mock_engine_factory.return_value = engine
        mock_candles.return_value = _candles()
        mock_signals.return_value = _signal_df(95.0)
        mock_state.return_value = _state(signal="BUY", confirmed_buy=True)

        result = run_vivek_paper_scan(symbols=["INFY"], dry_run=False)

        self.assertEqual(len(result["entered"]), 1)
        self.assertEqual(result["entered"][0]["symbol"], "INFY")
        engine.open_position.assert_called_once()
        kwargs = engine.open_position.call_args.kwargs
        self.assertEqual(kwargs["symbol"], "INFY")
        self.assertEqual(kwargs["entry_price"], 100.0)
        self.assertEqual(kwargs["stop_loss"], 95.0)
        self.assertEqual(kwargs["target_1"], 110.0)
        self.assertEqual(kwargs["target_2"], 115.0)
        self.assertEqual(kwargs["shares"], 600)  # 1% of ₹300K / ₹5 risk = 600
        self.assertEqual(kwargs["strategy_version"], "vivek_v1")

    @patch("vivek_paper_runner._get_paper_engine")
    @patch("vivek_paper_runner.get_vivek_state")
    @patch("vivek_paper_runner.generate_vivek_signals")
    @patch("vivek_paper_runner.get_candles")
    def test_entry_logic_skips_when_hold(self, mock_candles, mock_signals, mock_state, mock_engine_factory):
        from vivek_paper_runner import run_vivek_paper_scan

        engine = MagicMock()
        engine.get_position_by_symbol.return_value = None
        engine.get_open_positions.return_value = []
        mock_engine_factory.return_value = engine
        mock_candles.return_value = _candles()
        mock_signals.return_value = _signal_df()
        mock_state.return_value = _state(signal="HOLD")

        result = run_vivek_paper_scan(symbols=["TCS"], dry_run=False)

        self.assertEqual(result["entered"], [])
        self.assertEqual(result["skipped"][0]["reason"], "no_action")
        engine.open_position.assert_not_called()

    @patch("vivek_paper_runner._is_market_open", return_value=True)
    @patch("vivek_paper_runner._get_paper_engine")
    @patch("vivek_paper_runner.get_vivek_state")
    @patch("vivek_paper_runner.generate_vivek_signals")
    @patch("vivek_paper_runner.get_candles")
    def test_entry_logic_skips_when_position_already_open(
        self, mock_candles, mock_signals, mock_state, mock_engine_factory, mock_market_open
    ):
        from vivek_paper_runner import run_vivek_paper_scan

        engine = MagicMock()
        engine.get_position_by_symbol.return_value = {"id": 5, "status": "OPEN"}
        engine.get_open_positions.return_value = []
        mock_engine_factory.return_value = engine
        mock_candles.return_value = _candles()
        mock_signals.return_value = _signal_df()
        mock_state.return_value = _state(signal="BUY", confirmed_buy=True)

        result = run_vivek_paper_scan(symbols=["SBIN"], dry_run=False)

        self.assertEqual(result["entered"], [])
        self.assertEqual(result["skipped"][0]["reason"], "position_already_open")
        engine.open_position.assert_not_called()

    @patch("vivek_paper_runner._get_paper_engine")
    @patch("vivek_paper_runner.get_ltp", return_value=101.5)
    @patch("vivek_paper_runner.get_vivek_state")
    @patch("vivek_paper_runner.generate_vivek_signals")
    @patch("vivek_paper_runner.get_candles")
    def test_exit_logic_fires_when_close_and_position_open(
        self, mock_candles, mock_signals, mock_state, mock_ltp, mock_engine_factory
    ):
        from vivek_paper_runner import run_vivek_paper_scan

        engine = MagicMock()
        engine.get_position_by_symbol.return_value = {"id": 12, "status": "OPEN"}
        engine.get_open_positions.return_value = []
        mock_engine_factory.return_value = engine
        mock_candles.return_value = _candles()
        mock_signals.return_value = _signal_df()
        mock_state.return_value = _state(signal="CLOSE")

        result = run_vivek_paper_scan(symbols=["HDFCBANK"], dry_run=False)

        self.assertEqual(len(result["exited"]), 1)
        engine.close_position.assert_called_once_with(12, 101.5, "vivek_CLOSE")

    @patch("vivek_paper_runner._get_paper_engine")
    @patch("vivek_paper_runner.get_vivek_state")
    @patch("vivek_paper_runner.generate_vivek_signals")
    @patch("vivek_paper_runner.get_candles")
    def test_exit_logic_skips_when_no_open_position(self, mock_candles, mock_signals, mock_state, mock_engine_factory):
        from vivek_paper_runner import run_vivek_paper_scan

        engine = MagicMock()
        engine.get_position_by_symbol.return_value = None
        engine.get_open_positions.return_value = []
        mock_engine_factory.return_value = engine
        mock_candles.return_value = _candles()
        mock_signals.return_value = _signal_df()
        mock_state.return_value = _state(signal="SELL")

        result = run_vivek_paper_scan(symbols=["ICICIBANK"], dry_run=False)

        self.assertEqual(result["exited"], [])
        self.assertEqual(result["skipped"][0]["reason"], "no_open_position")
        engine.close_position.assert_not_called()

    @patch("vivek_paper_runner._is_market_open", return_value=True)
    @patch("vivek_paper_runner._get_paper_engine")
    @patch("vivek_paper_runner.get_ltp", return_value=100.0)
    @patch("vivek_paper_runner.get_vivek_state")
    @patch("vivek_paper_runner.generate_vivek_signals")
    @patch("vivek_paper_runner.get_candles")
    def test_one_percent_risk_rule_calculation_is_correct(
        self, mock_candles, mock_signals, mock_state, mock_ltp, mock_engine_factory, mock_market_open
    ):
        from vivek_paper_runner import run_vivek_paper_scan

        engine = MagicMock()
        engine.get_position_by_symbol.return_value = None
        engine.get_open_positions.return_value = []
        engine.record_signal.return_value = 1
        mock_engine_factory.return_value = engine
        mock_candles.return_value = _candles()
        mock_signals.return_value = _signal_df(98.0)
        mock_state.return_value = _state(signal="BUY", confirmed_buy=True)

        run_vivek_paper_scan(symbols=["AXISBANK"], dry_run=False)

        kwargs = engine.open_position.call_args.kwargs
        self.assertEqual(kwargs["shares"], 1500)  # 1% of ₹300K capital / ₹2 risk = 1500

    @patch("vivek_paper_runner._is_market_open", return_value=True)
    @patch("vivek_paper_runner._get_paper_engine")
    @patch("vivek_paper_runner.get_ltp", return_value=100.0)
    @patch("vivek_paper_runner.get_vivek_state")
    @patch("vivek_paper_runner.generate_vivek_signals")
    @patch("vivek_paper_runner.get_candles")
    def test_stop_uses_last_sma40_value(
        self, mock_candles, mock_signals, mock_state, mock_ltp, mock_engine_factory, mock_market_open
    ):
        from vivek_paper_runner import run_vivek_paper_scan

        engine = MagicMock()
        engine.get_position_by_symbol.return_value = None
        engine.get_open_positions.return_value = []
        engine.record_signal.return_value = 1
        mock_engine_factory.return_value = engine
        mock_candles.return_value = _candles()
        mock_signals.return_value = pd.DataFrame({"VEQ_SMA40": [91.0, 96.5]})
        mock_state.return_value = _state(signal="BUY", confirmed_buy=True)

        run_vivek_paper_scan(symbols=["KOTAKBANK"], dry_run=False)

        self.assertEqual(engine.open_position.call_args.kwargs["stop_loss"], 96.5)

    @patch("vivek_paper_runner._is_market_open", return_value=True)
    @patch("vivek_paper_runner._get_paper_engine")
    @patch("vivek_paper_runner.get_ltp", return_value=100.0)
    @patch("vivek_paper_runner.get_vivek_state")
    @patch("vivek_paper_runner.generate_vivek_signals")
    @patch("vivek_paper_runner.get_candles")
    def test_target_1_formula_is_correct(
        self, mock_candles, mock_signals, mock_state, mock_ltp, mock_engine_factory, mock_market_open
    ):
        from vivek_paper_runner import run_vivek_paper_scan

        engine = MagicMock()
        engine.get_position_by_symbol.return_value = None
        engine.get_open_positions.return_value = []
        engine.record_signal.return_value = 1
        mock_engine_factory.return_value = engine
        mock_candles.return_value = _candles()
        mock_signals.return_value = _signal_df(94.0)
        mock_state.return_value = _state(signal="BUY", confirmed_buy=True)

        run_vivek_paper_scan(symbols=["LT"], dry_run=False)

        self.assertEqual(engine.open_position.call_args.kwargs["target_1"], 112.0)

    @patch("vivek_paper_runner._is_market_open", return_value=True)
    @patch("vivek_paper_runner._get_paper_engine")
    @patch("vivek_paper_runner.get_ltp", return_value=100.0)
    @patch("vivek_paper_runner.get_vivek_state")
    @patch("vivek_paper_runner.generate_vivek_signals")
    @patch("vivek_paper_runner.get_candles")
    def test_target_2_formula_is_correct(
        self, mock_candles, mock_signals, mock_state, mock_ltp, mock_engine_factory, mock_market_open
    ):
        from vivek_paper_runner import run_vivek_paper_scan

        engine = MagicMock()
        engine.get_position_by_symbol.return_value = None
        engine.get_open_positions.return_value = []
        engine.record_signal.return_value = 1
        mock_engine_factory.return_value = engine
        mock_candles.return_value = _candles()
        mock_signals.return_value = _signal_df(94.0)
        mock_state.return_value = _state(signal="BUY", confirmed_buy=True)

        run_vivek_paper_scan(symbols=["ITC"], dry_run=False)

        self.assertEqual(engine.open_position.call_args.kwargs["target_2"], 118.0)

    @patch("vivek_paper_runner._get_paper_engine")
    @patch("vivek_paper_runner.get_candles", return_value=None)
    def test_handles_none_candles_gracefully(self, mock_candles, mock_engine_factory):
        from vivek_paper_runner import run_vivek_paper_scan

        mock_engine_factory.return_value = MagicMock()

        result = run_vivek_paper_scan(symbols=["ASIANPAINT"], dry_run=False)

        self.assertEqual(result["errors"], [])
        self.assertEqual(result["skipped"][0]["reason"], "no_candles")

    @patch("vivek_paper_runner._get_paper_engine")
    @patch("vivek_paper_runner.get_candles", return_value=pd.DataFrame())
    def test_handles_empty_candles_gracefully(self, mock_candles, mock_engine_factory):
        from vivek_paper_runner import run_vivek_paper_scan

        mock_engine_factory.return_value = MagicMock()

        result = run_vivek_paper_scan(symbols=["ULTRACEMCO"], dry_run=False)

        self.assertEqual(result["errors"], [])
        self.assertEqual(result["skipped"][0]["reason"], "no_candles")

    @patch("vivek_paper_runner._is_market_open", return_value=False)
    @patch("vivek_paper_runner._get_paper_engine")
    @patch("vivek_paper_runner.get_vivek_state")
    @patch("vivek_paper_runner.generate_vivek_signals")
    @patch("vivek_paper_runner.get_candles")
    def test_entry_logic_skips_when_market_closed(
        self, mock_candles, mock_signals, mock_state, mock_engine_factory, mock_market_open
    ):
        from vivek_paper_runner import run_vivek_paper_scan

        engine = MagicMock()
        engine.get_position_by_symbol.return_value = None
        engine.get_open_positions.return_value = []
        mock_engine_factory.return_value = engine
        mock_candles.return_value = _candles()
        mock_signals.return_value = _signal_df()
        mock_state.return_value = _state(signal="BUY", confirmed_buy=True)

        result = run_vivek_paper_scan(symbols=["TITAN"], dry_run=False)

        self.assertEqual(result["skipped"][0]["reason"], "market_closed")
        engine.open_position.assert_not_called()

    @patch("vivek_paper_runner._is_market_open", return_value=True)
    @patch("vivek_paper_runner._get_paper_engine")
    @patch("vivek_paper_runner.get_ltp", return_value=100.0)
    @patch("vivek_paper_runner.get_vivek_state")
    @patch("vivek_paper_runner.generate_vivek_signals")
    @patch("vivek_paper_runner.get_candles")
    def test_confirmed_buy_enters_position(
        self, mock_candles, mock_signals, mock_state, mock_ltp, mock_engine_factory, mock_market_open
    ):
        from vivek_paper_runner import run_vivek_paper_scan

        engine = MagicMock()
        engine.get_position_by_symbol.return_value = None
        engine.record_signal.return_value = 8
        mock_engine_factory.return_value = engine
        mock_candles.return_value = _candles()
        mock_signals.return_value = _signal_df(95.0)
        mock_state.return_value = _state(signal="HOLD", confirmed_buy=True)

        result = run_vivek_paper_scan(symbols=["BAJFINANCE"], dry_run=False)

        self.assertEqual(result["entered"][0]["state"], "CONFIRMED_BUY")
        engine.open_position.assert_called_once()


if __name__ == "__main__":
    unittest.main()


@patch("vivek_paper_runner.VIVEK_ENTRIES_ENABLED", False)
class TestEntriesDisabled(unittest.TestCase):

    @patch("vivek_paper_runner._is_market_open", return_value=True)
    @patch("vivek_paper_runner._get_paper_engine")
    @patch("vivek_paper_runner.get_ltp", return_value=100.0)
    @patch("vivek_paper_runner.get_vivek_state")
    @patch("vivek_paper_runner.generate_vivek_signals")
    @patch("vivek_paper_runner.get_candles")
    def test_confirmed_buy_opens_nothing_when_entries_disabled(
        self, mock_candles, mock_signals, mock_state, mock_ltp, mock_engine_factory, mock_market_open
    ):
        from vivek_paper_runner import run_vivek_paper_scan

        engine = MagicMock()
        engine.get_position_by_symbol.return_value = None
        engine.get_open_positions.return_value = []
        engine.record_signal.return_value = 42
        engine.open_position.return_value = {"id": 9}
        mock_engine_factory.return_value = engine
        mock_candles.return_value = _candles()
        mock_signals.return_value = _signal_df(95.0)
        mock_state.return_value = _state(signal="BUY", confirmed_buy=True)

        result = run_vivek_paper_scan(symbols=["INFY"], dry_run=False)

        self.assertEqual(result["entered"], [])
        engine.open_position.assert_not_called()
        self.assertEqual(result["errors"], [])
        # the declined signal is still recorded, so the switch leaves evidence behind
        self.assertIn({"symbol": "INFY", "reason": "entries_disabled", "state": "CONFIRMED_BUY"},
                      result["skipped"])
