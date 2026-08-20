"""
tests/test_phase9_morning_section.py — Phase 9 morning section tests.
"""

import sqlite3
import sys
import uuid
from datetime import datetime, timedelta
import sys, os; sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import phase9_morning_section as p9

from ist import IST as _IST
_ARTIFACT_DIR = ROOT / "tests" / "_generated_phase9"


def _today() -> str:
    return datetime.now(_IST).strftime("%Y-%m-%d")


def _yesterday() -> str:
    return (datetime.now(_IST) - timedelta(days=1)).strftime("%Y-%m-%d")


def _make_phase9_db(path: Path) -> None:
    conn = sqlite3.connect(str(path))
    conn.executescript(
        """
        CREATE TABLE p9_vivek_positions (
            id INTEGER PRIMARY KEY,
            run_id TEXT,
            symbol TEXT,
            signal_date TEXT,
            signal_timestamp TEXT,
            vivek_signal_state TEXT,
            our_score REAL,
            confluence_score REAL,
            entry_date TEXT,
            entry_price REAL,
            theoretical_exec_price REAL,
            stop REAL,
            target_1 REAL,
            exit_date TEXT,
            exit_price REAL,
            exit_reason TEXT,
            actual_market_price REAL,
            slippage REAL,
            txn_cost REAL,
            net_pnl REAL,
            holding_days INTEGER,
            status TEXT
        );
        CREATE TABLE p9_our_shadow (
            id INTEGER PRIMARY KEY,
            run_id TEXT,
            symbol TEXT,
            signal_date TEXT,
            signal_timestamp TEXT,
            our_score REAL,
            our_crossup INTEGER,
            vivek_state TEXT,
            confluence_score REAL
        );
        CREATE TABLE p9_run_log (
            id INTEGER PRIMARY KEY,
            run_id TEXT,
            run_timestamp TEXT,
            market_open INTEGER,
            market_reason TEXT,
            data_source TEXT,
            data_timestamp TEXT,
            data_fresh INTEGER,
            symbols_processed INTEGER,
            vivek_new_signals INTEGER,
            vivek_fills INTEGER,
            vivek_exits INTEGER,
            our_shadow_signals INTEGER,
            open_positions INTEGER,
            realized_pnl REAL,
            unrealized_pnl REAL,
            error TEXT,
            status TEXT
        );
        """
    )
    today = _today()
    yesterday = _yesterday()
    conn.executemany(
        """
        INSERT INTO p9_vivek_positions
        (run_id, symbol, signal_date, signal_timestamp, vivek_signal_state, our_score,
         confluence_score, entry_date, entry_price, theoretical_exec_price, stop,
         target_1, exit_date, exit_price, exit_reason, actual_market_price,
         slippage, txn_cost, net_pnl, holding_days, status)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            ("run-2", "ABDL", today, f"{today} 09:20:00", "BUY", 77, 88, today, 100, 101, 95, 110, None, None, None, 102, 0, 0, None, 0, "OPEN"),
            ("run-2", "VIVK", today, f"{today} 09:25:00", "BUY", 61, 61, today, 200, 201, 190, 220, None, None, None, 202, 0, 0, None, 0, "OPEN"),
            ("run-1", "OLDER", yesterday, f"{yesterday} 09:25:00", "CONFIRMED_BUY", 55, 55, yesterday, 300, 301, 285, 330, None, None, None, 302, 0, 0, None, 1, "OPEN"),
            ("run-1", "CLOSED1", yesterday, f"{yesterday} 09:15:00", "CLOSE", 50, 50, yesterday, 150, 150, 140, 170, today, 170, "TARGET", 170, 0, 0, 500, 3, "CLOSED"),
        ],
    )
    conn.executemany(
        """
        INSERT INTO p9_our_shadow
        (run_id, symbol, signal_date, signal_timestamp, our_score, our_crossup, vivek_state, confluence_score)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            ("run-2", "ABDL", today, f"{today} 09:18:00", 66, 1, "BUY", 88),
            ("run-2", "OURS", today, f"{today} 09:19:00", 64, 1, "HOLD", 64),
            ("run-1", "STALE", yesterday, f"{yesterday} 09:19:00", 59, 1, "BUY", 59),
            ("run-2", "NOPE", today, f"{today} 09:21:00", 40, 0, "SELL", 40),
        ],
    )
    conn.executemany(
        """
        INSERT INTO p9_run_log
        (run_id, run_timestamp, market_open, market_reason, data_source, data_timestamp,
         data_fresh, symbols_processed, vivek_new_signals, vivek_fills, vivek_exits,
         our_shadow_signals, open_positions, realized_pnl, unrealized_pnl, error, status)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            ("run-1", f"{yesterday} 10:00:00", 1, "ok", "Angel One", f"{yesterday} 09:59:00", 0, 12, 1, 0, 0, 1, 1, 250, 100, None, "DONE"),
            ("run-2", f"{today} 10:09:00", 1, "ok", "Angel One", f"{today} 10:08:00", 1, 19, 2, 1, 0, 2, 3, 500, 1234, None, "DONE"),
        ],
    )
    conn.commit()
    conn.close()


@pytest.fixture
def phase9_db_path():
    _ARTIFACT_DIR.mkdir(exist_ok=True)
    path = _ARTIFACT_DIR / ("phase9_{0}.db".format(uuid.uuid4().hex))
    _make_phase9_db(path)
    try:
        yield path
    finally:
        if path.exists():
            path.unlink()


@pytest.fixture
def sample_p9_data():
    return {
        "vivek_signals": [{"symbol": "ABDL"}, {"symbol": "VIVK"}],
        "our_crossups": [{"symbol": "ABDL", "our_score": 66}, {"symbol": "OURS", "our_score": 64}],
        "confluence": ["ABDL"],
        "open_positions": [{"symbol": "ABDL"}, {"symbol": "VIVK"}, {"symbol": "OLDER"}],
        "run_log": {
            "run_timestamp": "{0} 10:09:00".format(_today()),
            "data_source": "Angel One",
            "data_fresh": 1,
            "symbols_processed": 19,
            "unrealized_pnl": 1234,
        },
        "today": _today(),
        "error": None,
    }


def test_get_phase9_morning_data_returns_correct_structure(phase9_db_path, monkeypatch):
    monkeypatch.setattr(p9, "_DB_PATH", str(phase9_db_path))
    data = p9.get_phase9_morning_data()
    assert data["error"] is None
    assert data["today"] == _today()
    assert [row["symbol"] for row in data["vivek_signals"]] == ["VIVK", "ABDL"]
    assert [row["symbol"] for row in data["our_crossups"]] == ["OURS", "ABDL"]
    assert data["confluence"] == ["ABDL"]
    assert len(data["open_positions"]) == 3
    assert data["run_log"]["run_id"] == "run-2"


def test_get_phase9_morning_data_returns_error_dict_when_db_missing(monkeypatch):
    missing = _ARTIFACT_DIR / "does_not_exist_phase9.db"
    monkeypatch.setattr(p9, "_DB_PATH", str(missing))
    data = p9.get_phase9_morning_data()
    assert data["vivek_signals"] == []
    assert data["our_crossups"] == []
    assert data["open_positions"] == []
    assert data["run_log"] is None
    assert data["error"] == "phase9.db not found"


def _make_run_log_only_db(path, rows):
    """Minimal phase9.db with only p9_run_log populated (regression fixture)."""
    conn = sqlite3.connect(str(path))
    conn.executescript(
        """
        CREATE TABLE p9_vivek_positions (
            id INTEGER PRIMARY KEY, run_id TEXT, symbol TEXT, signal_date TEXT,
            signal_timestamp TEXT, status TEXT
        );
        CREATE TABLE p9_our_shadow (
            id INTEGER PRIMARY KEY, run_id TEXT, symbol TEXT, signal_date TEXT,
            signal_timestamp TEXT, our_crossup INTEGER
        );
        CREATE TABLE p9_run_log (
            id INTEGER PRIMARY KEY, run_id TEXT, run_timestamp TEXT,
            data_source TEXT, data_fresh INTEGER, symbols_processed INTEGER
        );
        """
    )
    conn.executemany(
        "INSERT INTO p9_run_log "
        "(run_id, run_timestamp, data_source, data_fresh, symbols_processed) "
        "VALUES (?, ?, ?, ?, ?)",
        rows,
    )
    conn.commit()
    conn.close()


def test_get_phase9_morning_data_picks_latest_run_by_date_not_time_of_day(monkeypatch):
    # Regression: run_timestamp is a time-of-day-only string ("HH:MM:SS IST")
    # with no date. An older run at 10:09 must NOT outrank a newer run at 09:25.
    # Insertion order is deliberately reversed so id DESC alone is not the driver.
    path = _ARTIFACT_DIR / ("phase9_reg_{0}.db".format(uuid.uuid4().hex))
    _ARTIFACT_DIR.mkdir(exist_ok=True)
    _make_run_log_only_db(
        path,
        [
            # newer date, earlier time-of-day, fresh live run
            ("2026-08-20", "09:25:04 IST", "market_data", 1, 42),
            # older date, later time-of-day, stale row (data_fresh NULL)
            ("2026-08-11", "10:09:24 IST", "Angel One", None, 19),
        ],
    )
    monkeypatch.setattr(p9, "_DB_PATH", str(path))
    try:
        data = p9.get_phase9_morning_data()
        run_log = data["run_log"]
        assert run_log["run_id"] == "2026-08-20"
        assert run_log["data_source"] == "market_data"
        assert run_log["symbols_processed"] == 42
        # freshness must reflect the latest run, not the stale older one
        assert p9.get_vivek_primary_action(data)["stale"] is False
    finally:
        if path.exists():
            path.unlink()


def test_tag_opportunities_returns_confluence_for_symbol_in_both_lists(sample_p9_data):
    tagged = p9.tag_opportunities([{"symbol": "ABDL"}], sample_p9_data)
    assert tagged[0]["strategy_tier"] == "CONFLUENCE"


def test_tag_opportunities_returns_vivek_only_for_symbol_only_in_vivek_signals(sample_p9_data):
    tagged = p9.tag_opportunities([{"symbol": "VIVK"}], sample_p9_data)
    assert tagged[0]["strategy_tier"] == "VIVEK ONLY"


def test_tag_opportunities_returns_our_only_for_symbol_only_in_our_crossups(sample_p9_data):
    tagged = p9.tag_opportunities([{"symbol": "OURS"}], sample_p9_data)
    assert tagged[0]["strategy_tier"] == "OUR ONLY"


def test_tag_opportunities_returns_none_tier_for_unmatched_symbol(sample_p9_data):
    tagged = p9.tag_opportunities([{"symbol": "MISS"}], sample_p9_data)
    assert tagged[0]["strategy_tier"] is None
    assert tagged[0]["strategy_tag"] is None


def test_tag_opportunities_sorts_confluence_first(sample_p9_data):
    opportunities = [
        {"symbol": "MISS"},
        {"symbol": "OURS"},
        {"symbol": "VIVK"},
        {"symbol": "ABDL"},
    ]
    tagged = p9.tag_opportunities(opportunities, sample_p9_data)
    assert [row["symbol"] for row in tagged] == ["ABDL", "VIVK", "OURS", "MISS"]


def test_tag_opportunities_does_not_mutate_input(sample_p9_data):
    opportunities = [{"symbol": "ABDL"}, {"symbol": "MISS"}]
    original = [dict(row) for row in opportunities]
    tagged = p9.tag_opportunities(opportunities, sample_p9_data)
    assert opportunities == original
    assert all("strategy_tier" not in row for row in opportunities)
    assert tagged[0] is not opportunities[0]


def test_format_phase9_morning_html_returns_empty_string_on_empty_p9_data():
    assert p9.format_phase9_morning_html({}) == ""


def test_format_phase9_morning_html_contains_confluence_symbol(sample_p9_data):
    html = p9.format_phase9_morning_html(sample_p9_data)
    assert "ABDL" in html
    assert "CONFLUENCE" in html


def test_format_phase9_morning_text_contains_phase9_header(sample_p9_data):
    text = p9.format_phase9_morning_text(sample_p9_data)
    assert "STRATEGY DECISION" in text


def test_format_phase9_morning_text_handles_empty_data_gracefully():
    text = p9.format_phase9_morning_text({})
    assert "No Phase 9 data available." in text


def test_get_phase9_morning_data_filters_crossups_and_builds_confluence(phase9_db_path, monkeypatch):
    monkeypatch.setattr(p9, "_DB_PATH", str(phase9_db_path))
    data = p9.get_phase9_morning_data()
    assert [row["symbol"] for row in data["our_crossups"]] == ["OURS", "ABDL"]
    assert data["confluence"] == ["ABDL"]
    assert len(data["open_positions"]) == 3
    assert data["run_log"]["symbols_processed"] == 19
