"""
tests/test_shadow_book.py

Tests for the counterfactual lane: recording declined candidates, scoring them
honestly, and letting an exclusion earn its way back.

The bugs these guard against are subtle and one-directional -- every one of them
would make shadow trades look BETTER than they were, which would cause the brain
to restore setups it should have left excluded. So most of these tests assert
pessimism, not accuracy.
"""
import os
import sqlite3
import sys
from datetime import datetime, timedelta

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import shadow_book as sb
import apply_engine as ae
import intraday_overrides as ovr

pd = pytest.importorskip("pandas")


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(sb, "DB_PATH", str(tmp_path / "shadow.db"))
    monkeypatch.setattr(ovr, "OVERRIDES_PATH", str(tmp_path / "ovr.json"))
    monkeypatch.setattr(ovr, "AUDIT_PATH", str(tmp_path / "audit.jsonl"))
    monkeypatch.setattr(ae, "STATE_PATH", str(tmp_path / "state.json"))
    sb.ensure_db()
    return tmp_path


def _bars(rows, day="2026-09-22"):
    idx = pd.to_datetime(["%s %s" % (day, t) for t, *_ in rows])
    return pd.DataFrame(
        {"Open": [r[1] for r in rows], "High": [r[2] for r in rows],
         "Low": [r[3] for r in rows], "Close": [r[4] for r in rows],
         "Volume": [1] * len(rows)}, index=idx)


def _candidate(at="2026-09-22T10:00:00", **kw):
    row = {"at": at, "symbol": "TEST", "setup_type": "Momentum Swing", "ics": 72,
           "reason": "setup_deprioritised", "reason_detail": "Momentum Swing",
           "entry_price": 100.0, "stop_loss": 99.0, "target": 102.2, "shares": 100}
    row.update(kw)
    return row


# ─── Recording ───────────────────────────────────────────────────────────────

def test_record_persists_a_scoreable_plan():
    assert sb.record([_candidate()]) == 1
    row = sb._rows()[0]
    assert row["entry_price"] == 100.0 and row["stop_loss"] == 99.0
    assert row["target"] == 102.2 and row["shares"] == 100
    assert row["scored"] == 0


def test_record_is_idempotent():
    sb.record([_candidate()])
    sb.record([_candidate()])
    assert len(sb._rows()) == 1


def test_record_never_raises_on_garbage():
    assert sb.record([{"symbol": None}]) >= 0
    assert sb.record([]) == 0


# ─── Honesty: no look-ahead ──────────────────────────────────────────────────

def test_decision_bar_is_excluded():
    """The bar the decision was made on must not be used -- its low/high were
    not knowable at decision time."""
    sb.record([_candidate(at="2026-09-22T10:00:00")])
    # 10:00 bar would have hit the stop; later bars hit target
    df = _bars([("10:00:00", 100, 105, 95, 100),
                ("10:15:00", 100, 101, 99.5, 100.5),
                ("10:30:00", 100, 103, 100, 102.5)])
    sb.score_day("2026-09-22", candles_fn=lambda *a, **k: df)
    assert sb._rows()[0]["exit_reason"] == "target"


def test_no_bars_after_decision_is_not_scored():
    sb.record([_candidate(at="2026-09-22T15:10:00")])
    df = _bars([("10:00:00", 100, 105, 95, 100)])
    out = sb.score_day("2026-09-22", candles_fn=lambda *a, **k: df)
    assert out["scored"] == 0
    assert sb._rows()[0]["scored"] == 0


# ─── Honesty: pessimism ──────────────────────────────────────────────────────

def test_straddled_bar_resolves_as_stop_not_target():
    """A bar containing BOTH stop and target must be scored as a LOSS.

    Intraday order is unknowable from OHLC. Resolving it favourably would
    manufacture wins and could restore a setup that never deserved it.
    """
    sb.record([_candidate()])
    df = _bars([("10:15:00", 100, 103.0, 98.0, 101.0)])   # hits 102.2 AND 99.0
    sb.score_day("2026-09-22", candles_fn=lambda *a, **k: df)
    row = sb._rows()[0]
    assert row["exit_reason"] == "stop_loss"
    assert row["net_pnl"] < 0


def test_square_off_cutoff_is_respected():
    sb.record([_candidate()])
    df = _bars([("14:45:00", 100, 101, 99.5, 100.4),
                ("15:30:00", 100, 110, 100, 109)])       # after 15:15 -- ignored
    sb.score_day("2026-09-22", candles_fn=lambda *a, **k: df)
    row = sb._rows()[0]
    assert row["exit_reason"] == "square_off"
    assert row["exit_price"] == 100.4


def test_costs_are_applied():
    sb.record([_candidate()])
    df = _bars([("10:15:00", 100, 103, 100, 102.5)])
    sb.score_day("2026-09-22", candles_fn=lambda *a, **k: df)
    row = sb._rows()[0]
    assert row["gross_pnl"] > 0
    assert row["charges_total"] > 0
    assert row["net_pnl"] == pytest.approx(row["gross_pnl"] - row["charges_total"], abs=0.02)


def test_scoring_is_not_repeated():
    sb.record([_candidate()])
    df = _bars([("10:15:00", 100, 103, 100, 102.5)])
    assert sb.score_day("2026-09-22", candles_fn=lambda *a, **k: df)["scored"] == 1
    assert sb.score_day("2026-09-22", candles_fn=lambda *a, **k: df)["scored"] == 0


def test_missing_candles_does_not_crash():
    sb.record([_candidate()])
    out = sb.score_day("2026-09-22", candles_fn=lambda *a, **k: None)
    assert out["skipped"] == 1 and out["scored"] == 0


# ─── Timezone normalisation ──────────────────────────────────────────────────
# The live feed stamps 15m bars in UTC: 09:15 IST arrives as 03:45+00:00.
# Decision timestamps are naive IST. Dropping the offset without converting
# makes every bar of the session compare as pre-decision, so nothing scores.

def _bars_utc(rows, day="2026-09-22"):
    """Mirror the real feed: same session, stamped UTC (IST minus 5h30m)."""
    idx = pd.to_datetime(["%s %s" % (day, t) for t, *_ in rows], utc=True) \
        - pd.Timedelta(hours=5, minutes=30)
    return pd.DataFrame(
        {"Open": [r[1] for r in rows], "High": [r[2] for r in rows],
         "Low": [r[3] for r in rows], "Close": [r[4] for r in rows],
         "Volume": [1] * len(rows)}, index=idx)


def test_utc_stamped_bars_are_scored():
    sb.record([_candidate(at="2026-09-22T10:00:00")])
    df = _bars_utc([("10:15:00", 100, 103, 100, 102.5)])
    out = sb.score_day("2026-09-22", candles_fn=lambda *a, **k: df)
    assert out["scored"] == 1, "UTC-stamped bars must normalise to IST"


def test_utc_decision_bar_is_still_excluded():
    sb.record([_candidate(at="2026-09-22T10:15:00")])
    df = _bars_utc([("10:15:00", 100, 103, 95, 102.5),
                    ("10:30:00", 100, 100.5, 99.8, 100.2)])
    sb.score_day("2026-09-22", candles_fn=lambda *a, **k: df)
    row = sb._rows("1=1", (), None)[0]
    assert row["exit_reason"] == "square_off", "decision bar must not fill"


def test_utc_square_off_cutoff_uses_ist():
    sb.record([_candidate(at="2026-09-22T14:40:00")])
    df = _bars_utc([("14:45:00", 100, 101, 99.5, 100.4),
                    ("15:30:00", 100, 110, 100, 109)])
    sb.score_day("2026-09-22", candles_fn=lambda *a, **k: df)
    row = sb._rows("1=1", (), None)[0]
    assert row["exit_price"] == 100.4, "post-15:15 IST bar must be ignored"


# ─── Proposals ───────────────────────────────────────────────────────────────

def _seed_shadow(setup, n, net_first, net_second):
    rows = [_candidate(at=(datetime(2026, 8, 1) + timedelta(days=i)).isoformat(
        timespec="seconds"), symbol="S%d" % i, setup_type=setup) for i in range(n)]
    sb.record(rows)
    conn = sqlite3.connect(sb.DB_PATH)
    ids = [r[0] for r in conn.execute(
        "SELECT id FROM shadow_candidates WHERE setup_type=? ORDER BY at", (setup,))]
    half = len(ids) // 2
    for i, _id in enumerate(ids):
        net = net_first if i < half else net_second
        conn.execute("UPDATE shadow_candidates SET scored=1, net_pnl=?, "
                     "exit_reason='target' WHERE id=?", (net, _id))
    conn.commit()
    conn.close()


def test_propose_requires_profit_in_both_halves():
    _seed_shadow("Flipper", 24, 500.0, -500.0)
    assert sb.propose(min_n=20) == []


def test_propose_requires_min_sample():
    _seed_shadow("Tiny", 10, 500.0, 500.0)
    assert sb.propose(min_n=20) == []


def test_propose_fires_on_consistent_profit():
    _seed_shadow("Good Setup", 24, 500.0, 500.0)
    props = sb.propose(min_n=20)
    assert len(props) == 1
    assert props[0]["key"] == "intraday.setup.restore.good_setup"
    assert props[0]["detail"]["both_halves_positive"] is True


# ─── The restore lane ────────────────────────────────────────────────────────

def _restore_prop(setup, n=24, both=True):
    return {"key": "intraday.setup.restore.x", "param": "whitelist: '%s'" % setup,
            "evidence_tier": "SHADOW", "sample_size": n, "status": "PROPOSED",
            "detail": {"both_halves_positive": both,
                       "first_half_net": 100.0,
                       "second_half_net": 100.0 if both else -100.0}}


def test_restore_undoes_an_automated_exclusion():
    ovr.set_override("DEPRIORITISED_SETUPS", ["Experimental"], "auto de-risk")
    actions = ae.plan([], [_restore_prop("Experimental")], {"changes": {}, "history": []})
    assert len(actions) == 1
    assert actions[0].kind == ae.ACTION_RESTORE
    assert actions[0].eligible, actions[0].blocked_by
    assert actions[0].new_value == []


def test_restore_cannot_touch_the_human_baseline():
    """The hard ceiling: a source-level exclusion is unreachable by automation,
    no matter how strong the evidence."""
    import intraday_paper_runner as runner
    human = sorted(runner.DEPRIORITISED_SETUPS)[0]
    prop = _restore_prop(human, n=99999)
    assert ae.translate(prop) is None


def test_restore_blocked_when_shadow_flips_sign():
    ovr.set_override("DEPRIORITISED_SETUPS", ["Experimental"], "auto de-risk")
    actions = ae.plan([], [_restore_prop("Experimental", both=False)],
                      {"changes": {}, "history": []})
    assert any("not profitable in both halves" in b for b in actions[0].blocked_by)


def test_restore_blocked_below_min_sample():
    ovr.set_override("DEPRIORITISED_SETUPS", ["Experimental"], "auto de-risk")
    actions = ae.plan([], [_restore_prop("Experimental", n=5)],
                      {"changes": {}, "history": []})
    assert any("n=5" in b for b in actions[0].blocked_by)


def test_restore_does_not_require_robust_tier():
    """Requiring ROBUST would be incoherent: an excluded setup takes no live
    trades, so it can never earn a live tier. That is the ratchet."""
    ovr.set_override("DEPRIORITISED_SETUPS", ["Experimental"], "auto de-risk")
    actions = ae.plan([], [_restore_prop("Experimental")], {"changes": {}, "history": []})
    assert not any("tier" in b for b in actions[0].blocked_by)


def test_restore_preserves_other_automated_exclusions():
    ovr.set_override("DEPRIORITISED_SETUPS", ["KeepMe", "DropMe"], "auto de-risk")
    actions = ae.plan([], [_restore_prop("DropMe")], {"changes": {}, "history": []})
    assert actions[0].new_value == ["KeepMe"]


def test_runner_record_declined_never_raises():
    import intraday_paper_runner as runner
    runner._record_declined([({"symbol": None}, "setup_deprioritised", "x")])
    runner._record_declined([])


def test_dry_run_leaves_no_shadow_rows():
    """A dry run must not inflate the counterfactual sample."""
    import intraday_paper_runner as runner
    before = len(sb._rows("1=1", (), None))
    runner._record_declined(
        [({"symbol": "TEST", "price": 100.0, "setup_type": "X"},
          "setup_deprioritised", "X")], dry_run=True)
    assert len(sb._rows("1=1", (), None)) == before


# ─── Market-regime gate ──────────────────────────────────────────────────────

def test_regime_gate_uses_only_days_before_today(monkeypatch):
    """Today's regime is close-derived, so using it would be look-ahead."""
    import intraday_paper_runner as runner
    import regime_snapshot
    today = runner._now().date().isoformat()
    yday = (runner._now().date() - timedelta(days=1)).isoformat()
    monkeypatch.setattr(regime_snapshot, "load_history",
                        lambda *a, **k: {today: {"regime": "BULL"},
                                         yday: {"regime": "BEAR"}})
    assert runner._market_regime() == "BEAR", "must ignore today's own row"


def test_regime_gate_fails_open_on_stale_history(monkeypatch):
    """A dead collector must not silently halt trading."""
    import intraday_paper_runner as runner
    import regime_snapshot
    old = (runner._now().date() - timedelta(days=60)).isoformat()
    monkeypatch.setattr(regime_snapshot, "load_history",
                        lambda *a, **k: {old: {"regime": "BEAR"}})
    assert runner._market_regime() is None


def test_regime_gate_fails_open_on_empty_history(monkeypatch):
    import intraday_paper_runner as runner
    import regime_snapshot
    monkeypatch.setattr(regime_snapshot, "load_history", lambda *a, **k: {})
    assert runner._market_regime() is None


def test_regime_gate_never_raises(monkeypatch):
    import intraday_paper_runner as runner
    import regime_snapshot

    def boom(*a, **k):
        raise RuntimeError("db gone")

    monkeypatch.setattr(regime_snapshot, "load_history", boom)
    assert runner._market_regime() is None


def test_regime_blocked_is_overridable():
    """The brain must be able to reverse the gate on shadow evidence."""
    assert "REGIME_BLOCKED" in ovr.ALLOWED_PARAMS
    assert ovr._clamp("REGIME_BLOCKED", ["BEAR"]) == ["BEAR"]
    assert ovr._clamp("REGIME_BLOCKED", "notalist") is None


# ─── Rollback metric ─────────────────────────────────────────────────────────

def _t(day, net):
    return {"entry_time": "%sT10:00:00" % day, "net_pnl": net}


def _days(n, start="2026-09-12"):
    """n consecutive valid calendar dates (September has 30 days)."""
    d0 = datetime.strptime(start, "%Y-%m-%d").date()
    return [(d0 + timedelta(days=i)).isoformat() for i in range(n)]


def test_net_per_session_is_trade_count_invariant():
    """Two books with the same daily P&L but different trade counts match."""
    few = [_t("2026-09-01", 100), _t("2026-09-02", 100)]
    many = [_t("2026-09-01", 50), _t("2026-09-01", 50),
            _t("2026-09-02", 50), _t("2026-09-02", 50)]
    assert ae._net_per_session(few) == ae._net_per_session(many) == 100.0


def test_net_per_session_handles_empty():
    assert ae._net_per_session([]) == 0.0


def test_rollback_prefers_per_session_over_per_trade(monkeypatch, tmp_path):
    """A cap that halves trade count must not be reverted for that alone.

    Baseline: 4 trades/day at +25 = +100/session.
    After:    2 trades/day at +45 = +90/session  (per-TRADE avg rose 25 -> 45,
              per-SESSION fell only 10, inside ROLLBACK_MARGIN).
    """
    state = {"changes": {"MAX_TRADES_PER_DAY": {
        "applied_at": "2026-09-10T00:00:00",
        "baseline_avg_net": 25.0,
        "baseline_net_per_session": 100.0,
    }}}
    after = []
    for day in _days(ae.ROLLBACK_MIN_TRADES):
        after.append(_t(day, 45))
        after.append(_t(day, 45))
    out = ae.check_rollbacks(trades=after, state=state, dry_run=True)
    assert out and out[0]["verdict"] != "reverted"


def test_rollback_still_fires_on_real_per_session_decay():
    state = {"changes": {"MAX_TRADES_PER_DAY": {
        "applied_at": "2026-09-10T00:00:00",
        "baseline_avg_net": 25.0,
        "baseline_net_per_session": 100.0,
    }}}
    after = [_t(day, -500) for day in _days(ae.ROLLBACK_MIN_TRADES)]
    out = ae.check_rollbacks(trades=after, state=state, dry_run=True)
    assert out and out[0]["verdict"] == "reverted"


def test_rollback_falls_back_for_legacy_state():
    """Records written before the per-session metric must still resolve."""
    state = {"changes": {"MAX_TRADES_PER_DAY": {
        "applied_at": "2026-09-10T00:00:00",
        "baseline_avg_net": 100.0,
    }}}
    after = [_t(day, -500) for day in _days(ae.ROLLBACK_MIN_TRADES)]
    out = ae.check_rollbacks(trades=after, state=state, dry_run=True)
    assert out and out[0]["verdict"] == "reverted"
