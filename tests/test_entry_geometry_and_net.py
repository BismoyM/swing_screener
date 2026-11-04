"""
tests/test_entry_geometry_and_net.py

Regression tests for two classes of bug found on 2026-09-22:

1. Entry-time geometry was re-derived from mutable globals instead of stored.
   `stop_loss` is overwritten by the trailing ratchet, and R was reconstructed as
   (target - entry) / TARGET_RR. Because TARGET_RR was retuned 1.5 -> 2.2, any
   position opened under the old value had its R understated by ~32%. The fix is
   the persisted `initial_stop_loss` column.

2. Outbound DNS preferred IPv6 to endpoints that only answer over IPv4, hanging
   Python (but not curl) until timeout. The fix is net_compat.prefer_ipv4().

All tests are pure-function: no DB, no network.
"""
import os
import socket
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import net_compat
import intraday_paper_runner as runner


# ─── Entry geometry: R must not depend on a tunable global ────────────────────

def _pos(**kw):
    base = {"id": 1, "symbol": "TESTSYM", "entry_price": 100.0,
            "initial_stop_loss": 99.0, "stop_loss": 99.0, "target": 102.2}
    base.update(kw)
    return base


def _trail(pos, px):
    return runner._apply_trailing_stop(dict(pos), px, True, {})


def test_R_is_independent_of_TARGET_RR_when_initial_stop_stored():
    """The core regression: retuning TARGET_RR must not move the trail trigger."""
    original = runner.TARGET_RR
    try:
        runner.TARGET_RR = 2.2
        at_22 = _trail(_pos(), 101.0)
        runner.TARGET_RR = 1.5
        at_15 = _trail(_pos(), 101.0)
        assert at_22 == at_15, (
            "trailing stop changed when TARGET_RR was retuned; R is still being "
            "derived from the global instead of initial_stop_loss"
        )
    finally:
        runner.TARGET_RR = original


def test_breakeven_triggers_at_one_R_from_entry_stop():
    """entry 100, initial stop 99 -> R = 1.0, so +1.0R = 101.0 moves stop to BE."""
    assert _trail(_pos(), 100.9) == 99.0      # below +1.0R: unchanged
    assert _trail(_pos(), 101.0) == 100.0     # at +1.0R: breakeven


def test_lock_in_profit_at_one_point_six_R():
    """At +1.6R the stop locks +0.8R -> 100 + 0.8 = 100.8."""
    assert _trail(_pos(), 101.6) == 100.8


def test_trailed_stop_does_not_corrupt_R():
    """A position already trailed to breakeven still measures R from entry."""
    already = _pos(stop_loss=100.0)
    assert _trail(already, 101.6) == 100.8


def test_legacy_row_without_initial_stop_falls_back_to_target():
    """Rows written before the column existed must still trail, via TARGET_RR."""
    legacy = _pos(initial_stop_loss=None)
    original = runner.TARGET_RR
    try:
        runner.TARGET_RR = 2.2
        assert _trail(legacy, 101.0) == 100.0   # R = (102.2-100)/2.2 = 1.0
    finally:
        runner.TARGET_RR = original


def test_no_geometry_at_all_is_safe():
    """Missing both target and initial stop must return the stop untouched."""
    blank = _pos(initial_stop_loss=None, target=None)
    assert _trail(blank, 140.0) == 99.0


def test_zero_or_negative_R_is_rejected():
    """A stop at/above entry yields no usable R and must not trail."""
    bad = _pos(initial_stop_loss=100.0, target=None)
    assert _trail(bad, 140.0) == 99.0


def test_min_stop_pct_excludes_sub_noise_stops():
    """Stops tighter than 1.0% were net-negative in both halves of the sample."""
    assert runner.MIN_STOP_PCT >= 0.010
    assert runner.MIN_STOP_PCT < runner.MAX_STOP_PCT


# ─── Wrong-HOME guard ─────────────────────────────────────────────────────────

def test_home_guard_silent_when_db_present(tmp_path):
    import intraday_paper_engine as engine
    real = engine.DB_PATH
    db = tmp_path / "intraday_paper_trading.db"
    db.write_text("")
    try:
        engine.DB_PATH = str(db)
        assert engine._warn_if_db_path_looks_wrong() is None
    finally:
        engine.DB_PATH = real


def test_home_guard_warns_when_db_missing_but_exists_beside_repo(tmp_path, capsys):
    """The exact failure that produced a stray empty DB under /root."""
    import intraday_paper_engine as engine
    real, real_fn = engine.DB_PATH, engine._expected_db_beside_repo
    sibling = tmp_path / "intraday_paper_trading.db"
    sibling.write_text("")
    try:
        engine.DB_PATH = str(tmp_path / "elsewhere" / "intraday_paper_trading.db")
        engine._expected_db_beside_repo = lambda: str(sibling)
        msg = engine._warn_if_db_path_looks_wrong()
        assert msg is not None and "WRONG HOME" in msg
        assert "WARNING" in capsys.readouterr().err
    finally:
        engine.DB_PATH, engine._expected_db_beside_repo = real, real_fn


def test_home_guard_silent_on_genuine_first_run(tmp_path):
    """No DB anywhere yet must NOT produce a false positive."""
    import intraday_paper_engine as engine
    real, real_fn = engine.DB_PATH, engine._expected_db_beside_repo
    try:
        engine.DB_PATH = str(tmp_path / "intraday_paper_trading.db")
        engine._expected_db_beside_repo = lambda: str(tmp_path / "absent.db")
        assert engine._warn_if_db_path_looks_wrong() is None
    finally:
        engine.DB_PATH, engine._expected_db_beside_repo = real, real_fn


def test_initial_stop_survives_trailing(tmp_path):
    """End-to-end: the entry-time stop must not be rewritten by update_stop."""
    import sqlite3
    import intraday_paper_engine as engine
    real, real_init = engine.DB_PATH, engine._DB_INITIALIZED
    try:
        engine.DB_PATH = str(tmp_path / "t.db")
        engine._DB_INITIALIZED = False
        engine.ensure_db()
        pid = engine.open_position("TESTSYM", entry_price=100.0, shares=10,
                                   stop_loss=98.7, target=102.86, ics=70)
        conn = sqlite3.connect(engine.DB_PATH)
        conn.row_factory = sqlite3.Row
        engine.update_stop(pid, 100.0)
        row = conn.execute("SELECT * FROM id_positions WHERE id=?", (pid,)).fetchone()
        assert row["initial_stop_loss"] == 98.7, "entry-time risk was destroyed"
        assert row["stop_loss"] == 100.0, "trailing stop did not apply"
        conn.close()
    finally:
        engine.DB_PATH, engine._DB_INITIALIZED = real, real_init


# ─── net_compat: IPv4 preference ──────────────────────────────────────────────

def test_prefer_ipv4_is_idempotent():
    net_compat.prefer_ipv4()
    assert net_compat.ipv4_preferred()
    assert net_compat.prefer_ipv4() is False  # second call is a no-op


def test_ipv4_sorts_before_ipv6_without_dropping_v6():
    mixed = [
        (socket.AF_INET6, 1, 6, "", ("::1", 443, 0, 0)),
        (socket.AF_INET, 1, 6, "", ("1.1.1.1", 443)),
        (socket.AF_INET6, 1, 6, "", ("::2", 443, 0, 0)),
        (socket.AF_INET, 1, 6, "", ("2.2.2.2", 443)),
    ]
    net_compat.restore()               # drop any existing shim
    real = socket.getaddrinfo
    socket.getaddrinfo = lambda *a, **k: list(mixed)
    try:
        net_compat.prefer_ipv4()       # wraps the fake resolver
        out = socket.getaddrinfo("example.invalid", 443)
    finally:
        net_compat.restore()
        socket.getaddrinfo = real
        net_compat.prefer_ipv4()       # leave the process patched

    families = [r[0] for r in out]
    assert families[0] == socket.AF_INET, "IPv4 must be attempted first"
    assert socket.AF_INET6 in families, "IPv6 must remain available as fallback"
    assert len(out) == len(mixed), "no address may be dropped"
    # stable sort keeps within-family order
    assert [r[4][0] for r in out if r[0] == socket.AF_INET] == ["1.1.1.1", "2.2.2.2"]


def test_prefer_ipv4_respects_env_opt_out():
    net_compat.restore()
    prev = os.environ.get("SWING_PREFER_IPV4")
    os.environ["SWING_PREFER_IPV4"] = "0"
    try:
        assert net_compat.prefer_ipv4() is False
        assert not net_compat.ipv4_preferred()
    finally:
        if prev is None:
            os.environ.pop("SWING_PREFER_IPV4", None)
        else:
            os.environ["SWING_PREFER_IPV4"] = prev
        net_compat.prefer_ipv4()


def test_restore_uninstalls_shim():
    net_compat.prefer_ipv4()
    assert net_compat.restore() is True
    assert not net_compat.ipv4_preferred()
    net_compat.prefer_ipv4()  # leave the process in the patched state


# ── learning_engine must survive a pre-migration DB ──────────────────────────
# Regression: load_closed_trades() opens the book read-only, so it cannot run
# the `initial_stop_loss` migration itself. Naming the column unconditionally
# raised OperationalError, which the broad handler converted into "no trades" --
# the learning engine would have gone silently blind on any un-migrated DB
# instead of losing one optional field.

def _book(path, with_initial):
    import sqlite3
    extra = ", initial_stop_loss REAL" if with_initial else ""
    conn = sqlite3.connect(path)
    conn.execute(
        "CREATE TABLE id_positions (symbol TEXT, sector TEXT, setup_type TEXT,"
        " ics REAL, entry_time TEXT, exit_time TEXT, exit_reason TEXT,"
        " net_pnl REAL, gross_pnl REAL, charges_total REAL, status TEXT,"
        " entry_price REAL, target REAL, stop_loss REAL, shares INTEGER%s)" % extra)
    cols = ("symbol, setup_type, entry_time, net_pnl, status, entry_price,"
            " target, stop_loss, shares")
    vals = "('X', 'S', '2026-08-01T10:00:00', 100.0, 'CLOSED', 100.0, 104.4, 98.0, 10)"
    conn.execute("INSERT INTO id_positions (%s) VALUES %s" % (cols, vals))
    conn.commit()
    conn.close()


def test_load_closed_trades_reads_initial_stop_when_present(tmp_path):
    import learning_engine
    p = str(tmp_path / "with.db")
    _book(p, with_initial=True)
    rows = learning_engine.load_closed_trades(p)
    assert len(rows) == 1
    assert "initial_stop_loss" in rows[0]


def test_load_closed_trades_degrades_on_premigration_db(tmp_path):
    import learning_engine
    p = str(tmp_path / "without.db")
    _book(p, with_initial=False)
    rows = learning_engine.load_closed_trades(p)
    assert len(rows) == 1, "must not go blind when the column is absent"
    assert rows[0]["initial_stop_loss"] is None
    assert rows[0]["net_pnl"] == 100.0
