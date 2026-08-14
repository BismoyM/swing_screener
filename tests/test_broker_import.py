import unittest
from unittest.mock import patch

import pandas as pd

import broker_import


class TestBrokerImport(unittest.TestCase):
    def test_detects_angel_one(self):
        df = pd.DataFrame(columns=[
            "Symbol", "Exchange", "Segment", "Series", "Trade Date",
            "Trade Type", "Quantity", "Price", "Trade No", "Order No",
        ])
        self.assertEqual(broker_import.detect_broker(df), "angel_one")

    def test_detects_zerodha(self):
        df = pd.DataFrame(columns=[
            "symbol", "trade_date", "exchange", "segment", "series",
            "trade_type", "quantity", "price", "order_id", "trade_id",
            "order_execution_time",
        ])
        self.assertEqual(broker_import.detect_broker(df), "zerodha")

    def test_detects_upstox(self):
        df = pd.DataFrame(columns=[
            "Instrument Name", "Trade Date", "Buy/Sell", "Quantity", "Price", "Exchange",
        ])
        self.assertEqual(broker_import.detect_broker(df), "upstox")

    def test_detects_generic(self):
        df = pd.DataFrame(columns=["Ticker", "Date", "Side", "Qty", "Avg Price", "Venue"])
        self.assertEqual(broker_import.detect_broker(df), "generic")

    def test_detect_broker_raises_for_unknown_columns(self):
        df = pd.DataFrame(columns=["foo", "bar"])
        with self.assertRaises(ValueError):
            broker_import.detect_broker(df)

    def test_parse_trades_normalises_rows(self):
        df = pd.DataFrame([
            {
                "symbol": "reliance.ns",
                "trade_date": "2026-08-01 09:20:00",
                "exchange": "NSE",
                "segment": "EQ",
                "series": "EQ",
                "trade_type": "buy",
                "quantity": 10,
                "price": 2480.5,
            },
            {
                "symbol": "tcs.bo",
                "trade_date": "01/08/2026",
                "exchange": "BSE",
                "segment": "EQ",
                "series": "EQ",
                "trade_type": "SELL",
                "quantity": 5,
                "price": 4200,
            },
            {
                "symbol": "bad",
                "trade_date": "not-a-date",
                "exchange": "NSE",
                "segment": "EQ",
                "series": "EQ",
                "trade_type": "BUY",
                "quantity": 1,
                "price": 1,
            },
        ])

        trades = broker_import.parse_trades(df)

        self.assertEqual(len(trades), 2)
        self.assertEqual(trades[0]["symbol"], "RELIANCE")
        self.assertEqual(trades[0]["trade_type"], "BUY")
        self.assertEqual(trades[1]["symbol"], "TCS")
        self.assertEqual(trades[1]["exchange"], "BSE")
        self.assertTrue(broker_import.get_parse_errors())

    def test_match_trades_fifo_with_partial_sell(self):
        trades = [
            {"symbol": "ABC", "trade_date": "2026-08-01", "trade_type": "BUY", "quantity": 100, "price": 10.0, "broker": "zerodha", "raw_row": 0},
            {"symbol": "ABC", "trade_date": "2026-08-02", "trade_type": "SELL", "quantity": 40, "price": 12.0, "broker": "zerodha", "raw_row": 1},
            {"symbol": "ABC", "trade_date": "2026-08-03", "trade_type": "SELL", "quantity": 30, "price": 11.0, "broker": "zerodha", "raw_row": 2},
        ]

        matched = broker_import.match_trades(trades)

        self.assertEqual(len(matched), 3)
        self.assertEqual(matched[0]["status"], "CLOSED")
        self.assertEqual(matched[0]["shares"], 40)
        self.assertEqual(matched[0]["pnl"], 80.0)
        self.assertEqual(matched[1]["shares"], 30)
        self.assertEqual(matched[2]["status"], "OPEN")
        self.assertEqual(matched[2]["shares"], 30)

    @patch("journal.close_trade")
    @patch("journal.add_trade")
    @patch("journal.get_all_trades")
    def test_import_to_journal_skips_duplicates_and_closes_trades(self, mock_get_all, mock_add, mock_close):
        mock_get_all.return_value = [
            {"symbol": "ABC", "entry_date": "2026-08-01", "entry_price": 10.0, "shares": 10}
        ]
        mock_add.return_value = 42

        result = broker_import.import_to_journal([
            {"symbol": "ABC", "entry_date": "2026-08-01", "entry_price": 10.0, "shares": 10, "status": "OPEN", "broker": "angel_one"},
            {"symbol": "XYZ", "entry_date": "2026-08-02", "entry_price": 20.0, "exit_date": "2026-08-05", "exit_price": 25.0, "shares": 5, "status": "CLOSED", "broker": "zerodha"},
        ])

        self.assertEqual(result["imported"], 1)
        self.assertEqual(result["skipped"], 1)
        mock_add.assert_called_once()
        mock_close.assert_called_once_with(42, 25.0, exit_reason="MANUAL", exit_date="2026-08-05")

    @patch("journal.get_all_trades")
    def test_get_real_trades_filters_and_sorts(self, mock_get_all):
        mock_get_all.return_value = [
            {"id": 1, "symbol": "ABC", "entry_date": "2026-08-01", "setup_type": "OTHER"},
            {"id": 2, "symbol": "XYZ", "entry_date": "2026-08-03", "setup_type": "REAL_TRADE"},
            {"id": 3, "symbol": "PQR", "entry_date": "2026-08-02", "setup_type": "real_trade"},
        ]

        real_trades = broker_import.get_real_trades()

        self.assertEqual([t["symbol"] for t in real_trades], ["XYZ", "PQR"])


if __name__ == "__main__":
    unittest.main()
