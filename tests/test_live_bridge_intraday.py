"""Offline tests for the Trading AI Terminal's intraday feed (nse-ai-terminal/backend/live_bridge.py)."""
import json
import os
import sqlite3
import sys
from datetime import date, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "nse-ai-terminal", "backend"))
import live_bridge as lb  # noqa: E402


def _runner(tmp_path, value):
    d = tmp_path / "ss"
    d.mkdir(exist_ok=True)
    (d / "intraday_paper_runner.py").write_text(f"X = 1\nENTRIES_ENABLED = {value}         # owner switch\n")
    return d


def test_entries_switch_is_read_from_the_runner_source(tmp_path, monkeypatch):
    monkeypatch.setattr(lb, "SS_DIR", _runner(tmp_path, "False"))
    assert lb._v2_entries_enabled() is False
    monkeypatch.setattr(lb, "SS_DIR", _runner(tmp_path, "True"))
    assert lb._v2_entries_enabled() is True
    monkeypatch.setattr(lb, "SS_DIR", tmp_path / "missing")
    assert lb._v2_entries_enabled() is None


def test_paused_page_shows_the_last_decision_s_fills_not_fresh_picks(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setattr(lb, "LIVE_ENABLED", True)
    monkeypatch.setattr(lb, "SS_DIR", _runner(tmp_path, "False"))
    yday = (date.today() - timedelta(days=1)).isoformat()
    rec = {"date": yday, "at": yday + "T10:30:16", "nifty_ret": 0.0002, "gate_ok": True, "qualifying": [
        {"symbol": "BHEL", "rs": 0.055, "ret": 0.055, "rvol": 3.5, "close": 422.15},
        {"symbol": "KFINTECH", "rs": 0.05, "ret": 0.05, "rvol": 3.8, "close": 904.65},
        {"symbol": "THIRD", "rs": 0.045, "ret": 0.046, "rvol": 3.1, "close": 100.0}]}
    (home / "intraday_v2_decisions.jsonl").write_text(json.dumps(rec) + "\n")
    con = sqlite3.connect(home / "intraday_paper_trading.db")
    con.execute("CREATE TABLE id_positions (id INTEGER PRIMARY KEY, symbol, status, entry_price, shares, stop_loss, "
                "entry_time, entry_date, setup_type, exit_price, exit_reason, net_pnl)")
    con.execute("INSERT INTO id_positions (symbol, status, entry_price, shares, stop_loss, entry_date, setup_type, "
                "exit_price, exit_reason, net_pnl) VALUES ('BHEL', 'CLOSED', 421.85, 200, 414.68, ?, "
                "'V2:selective_strength', 424.0, 'squareoff_eod', 352.0)", (yday,))
    con.commit()
    con.close()
    out = lb.get_intraday_live()
    assert out["status"] == "paused" and "paused" in out["message"] and out["stale"] is True
    by = {c["symbol"]: c for c in out["candidates"]}
    assert by["BHEL"]["decision"] == "BOUGHT" and by["BHEL"]["position"]["net_pnl"] == 352.0
    assert by["KFINTECH"]["decision"] == "OLD PICK"                 # picked, never filled: not a fresh pick
    assert by["THIRD"]["decision"] == "QUALIFIED"
