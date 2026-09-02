"""Offline tests for learning_engine.py (shadow-mode self-learning).

Everything runs against a synthetic temp intraday DB and a temp shadow ledger --
no real DB, no network. We assert that the analyzers turn known outcomes into
the right recommendations, that ranking puts CRIT first, and -- most important
for the firewall -- that a human's ACCEPTED/REJECTED status survives a
re-generation and that --no-store writes nothing.
"""
import sqlite3

import pytest

import learning_engine as le

GATES = {"ICS_ENTRY": 70, "TARGET_RR": 2.2, "MAX_TRADES_PER_DAY": 4}


@pytest.fixture(autouse=True)
def _small_min(monkeypatch):
    # keep the synthetic samples small but still "actionable"
    monkeypatch.setattr(le, "MIN_ACTIONABLE_N", 3)
    yield


def _make_db(path, trades):
    conn = sqlite3.connect(str(path))
    conn.execute("""CREATE TABLE id_positions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        symbol TEXT, sector TEXT, setup_type TEXT, ics INTEGER,
        entry_time TEXT, exit_time TEXT, exit_reason TEXT,
        net_pnl REAL, gross_pnl REAL, charges_total REAL, status TEXT)""")
    for t in trades:
        conn.execute(
            """INSERT INTO id_positions
               (symbol, sector, setup_type, ics, entry_time, exit_time,
                exit_reason, net_pnl, gross_pnl, charges_total, status)
               VALUES (:symbol,:sector,:setup_type,:ics,:entry_time,:exit_time,
                       :exit_reason,:net_pnl,:gross_pnl,:charges_total,:status)""",
            {**{k: None for k in ("symbol", "sector", "setup_type", "ics",
                                  "entry_time", "exit_time", "exit_reason",
                                  "net_pnl", "gross_pnl", "charges_total")},
             "status": "CLOSED", **t})
    conn.commit()
    conn.close()
    return str(path)


def _trade(setup="X", ics=70, hour=10, net=100.0, gross=None, charges=10.0,
           status="CLOSED"):
    return {"setup_type": setup, "ics": ics,
            "entry_time": f"2026-08-17T{hour:02d}:30:00",
            "exit_time": f"2026-08-17T15:15:00", "exit_reason": "squareoff",
            "net_pnl": net, "gross_pnl": (net if gross is None else gross),
            "charges_total": charges, "status": status}


# --------------------------------------------------------------------------
def test_load_only_closed_with_pnl(tmp_path):
    db = _make_db(tmp_path / "id.db", [
        _trade(net=100.0),
        _trade(net=None),                 # no pnl -> excluded
        _trade(net=50.0, status="OPEN"),  # not closed -> excluded
    ])
    rows = le.load_closed_trades(db)
    assert len(rows) == 1 and rows[0]["net_pnl"] == 100.0


def test_setup_disable_and_prioritize(tmp_path):
    trades = ([_trade(setup="Loser", net=-200.0) for _ in range(5)]
              + [_trade(setup="Winner", net=+150.0) for _ in range(5)])
    rows = le.load_closed_trades(_make_db(tmp_path / "id.db", trades))
    recs = le.analyze_setups(rows, GATES)
    keys = {r.key: r for r in recs}
    assert "intraday.setup.disable.loser" in keys
    assert keys["intraday.setup.disable.loser"].severity == "WARN"
    assert "intraday.setup.prioritize.winner" in keys
    assert keys["intraday.setup.prioritize.winner"].severity == "INFO"


def test_setup_small_sample_ignored(tmp_path):
    trades = [_trade(setup="Tiny", net=-500.0) for _ in range(2)]  # < MIN(3)
    rows = le.load_closed_trades(_make_db(tmp_path / "id.db", trades))
    assert le.analyze_setups(rows, GATES) == []


def test_block_losing_hour(tmp_path):
    trades = [_trade(hour=11, net=-120.0) for _ in range(4)]
    rows = le.load_closed_trades(_make_db(tmp_path / "id.db", trades))
    recs = le.analyze_time_of_day(rows, GATES)
    assert any(r.key == "intraday.block_hour.11" for r in recs)


def test_ics_bucket_negative_flagged(tmp_path):
    trades = [_trade(ics=80, net=-300.0) for _ in range(4)]
    rows = le.load_closed_trades(_make_db(tmp_path / "id.db", trades))
    recs = le.analyze_ics_buckets(rows, GATES)
    assert any(r.key == "intraday.ics_bucket.75_84" for r in recs)


def test_cost_drag_flagged(tmp_path):
    # gross small, charges large -> charges > 50% of |gross|
    trades = [_trade(net=-90.0, gross=10.0, charges=100.0) for _ in range(4)]
    rows = le.load_closed_trades(_make_db(tmp_path / "id.db", trades))
    recs = le.analyze_costs(rows, GATES)
    assert len(recs) == 1 and recs[0].key == "intraday.cost_drag"


def test_overall_negative_is_crit(tmp_path):
    trades = [_trade(net=-100.0) for _ in range(5)]
    rows = le.load_closed_trades(_make_db(tmp_path / "id.db", trades))
    recs = le.analyze_overall(rows, GATES)
    assert len(recs) == 1
    assert recs[0].key == "intraday.overall_ev" and recs[0].severity == "CRIT"


def test_generate_ranks_crit_first(tmp_path):
    trades = ([_trade(setup="Loser", hour=11, net=-200.0) for _ in range(6)]
              + [_trade(setup="Winner", hour=10, net=+150.0) for _ in range(4)])
    db = _make_db(tmp_path / "id.db", trades)
    recs = le.generate(db_path=db, store_path=str(tmp_path / "shadow.db"),
                       persist=False)
    assert recs and recs[0].severity == "CRIT"
    # severity is non-increasing
    order = [le.SEV_ORDER[r.severity] for r in recs]
    assert order == sorted(order, reverse=True)


def test_no_store_writes_nothing(tmp_path):
    db = _make_db(tmp_path / "id.db",
                  [_trade(setup="Loser", net=-200.0) for _ in range(5)])
    shadow = tmp_path / "shadow.db"
    le.generate(db_path=db, store_path=str(shadow), persist=False)
    assert not shadow.exists()


def test_store_upsert_preserves_human_status(tmp_path):
    shadow = str(tmp_path / "shadow.db")
    rec = le.Recommendation(
        key="intraday.setup.disable.loser", title="t", param="p",
        current="c", suggested="s", evidence="old evidence",
        expected_impact="-1000", confidence="MEDIUM", sample_size=5,
        severity="WARN")
    le.store_recommendations([rec], shadow)
    assert le.set_status("intraday.setup.disable.loser", "ACCEPTED", shadow)

    # re-store with refreshed evidence -> status must remain ACCEPTED
    rec.evidence = "new evidence"
    le.store_recommendations([rec], shadow)
    allrecs = {r["key"]: r for r in le.list_recommendations(None, shadow)}
    row = allrecs["intraday.setup.disable.loser"]
    assert row["status"] == "ACCEPTED"
    assert row["evidence"] == "new evidence"
    # excluded from the open list
    open_keys = [r["key"] for r in le.list_recommendations("PROPOSED", shadow)]
    assert "intraday.setup.disable.loser" not in open_keys


def test_list_orders_by_severity(tmp_path):
    shadow = str(tmp_path / "shadow.db")
    mk = lambda k, sev: le.Recommendation(
        key=k, title=k, param="", current="", suggested="", evidence="",
        expected_impact="0", confidence="LOW", sample_size=1, severity=sev)
    le.store_recommendations([mk("a", "INFO"), mk("b", "CRIT"),
                              mk("c", "WARN")], shadow)
    rows = le.list_recommendations(None, shadow)
    assert [r["severity"] for r in rows] == ["CRIT", "WARN", "INFO"]


def test_empty_db_no_recs(tmp_path):
    db = _make_db(tmp_path / "id.db", [])
    assert le.generate(db_path=db, store_path=str(tmp_path / "s.db"),
                       persist=False) == []


def test_confidence_thresholds(monkeypatch):
    monkeypatch.setattr(le, "MIN_ACTIONABLE_N", 8)
    assert le._confidence(25) == "HIGH"
    assert le._confidence(10) == "MEDIUM"
    assert le._confidence(3) == "LOW"


def test_slug():
    assert le._slug("Breakout Watch (near resistance)") == \
        "breakout_watch_near_resistance"


def test_cli_no_store_runs(capsys, tmp_path, monkeypatch):
    rows = le.load_closed_trades(_make_db(
        tmp_path / "id.db",
        [_trade(setup="Loser", net=-200.0) for _ in range(5)]))
    # generate() -> load_closed_trades(INTRADAY_DB); patch it to our rows
    monkeypatch.setattr(le, "load_closed_trades", lambda *a, **k: rows)
    rc = le.main(["--no-store", "--json"])
    assert rc == 0
    assert "intraday" in capsys.readouterr().out
