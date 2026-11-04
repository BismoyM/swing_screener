"""
tests/test_apply_engine.py

Tests for loop 5 (apply_engine) and its bounded override layer.

The point of loop 5 is that it ACTS on learned evidence without a human. So the
tests here are mostly about what it REFUSES to do: the guardrails are the
feature. Every test is hermetic -- tmp paths, synthetic trades, no network, no
real DB.
"""
import json
import os
import sys
from datetime import datetime, timedelta

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import intraday_overrides as ovr
import apply_engine as ae


# ─── Helpers ──────────────────────────────────────────────────────────────────

def _trade(day, hour, net, setup="Trend Continuation (strong ADX)", ics=70, seq=0):
    dt = datetime(2026, 8, 1) + timedelta(days=day, hours=hour - 0, minutes=seq)
    return {"entry_time": dt.replace(hour=hour).isoformat(timespec="seconds"),
            "net_pnl": net, "setup_type": setup, "ics": ics, "status": "CLOSED"}


def _losing_setup_trades(name, n=40):
    """n trades of `name`, losing in BOTH halves."""
    return [_trade(day=i, hour=10, net=-100.0, setup=name) for i in range(n)]


@pytest.fixture(autouse=True)
def paths(tmp_path, monkeypatch):
    """Autouse on purpose.

    An earlier version of this file isolated paths only in tests that asked for
    it, while the modules took `path=CONST` as a *default argument* -- frozen at
    definition time, so monkeypatching the module attribute did nothing and the
    suite wrote test fixtures ('A', 'B', 'BadA', RISK_PCT=0.005) straight into
    the live ~/intraday_overrides.json. Isolating every test by default means a
    future test cannot reintroduce that.
    """
    o = tmp_path / "ovr.json"
    a = tmp_path / "audit.jsonl"
    s = tmp_path / "state.json"
    monkeypatch.setattr(ovr, "OVERRIDES_PATH", str(o))
    monkeypatch.setattr(ovr, "AUDIT_PATH", str(a))
    monkeypatch.setattr(ae, "STATE_PATH", str(s))
    monkeypatch.setenv("BRAIN_AUTOPILOT", "1")
    return {"ovr": str(o), "audit": str(a), "state": str(s)}


def test_live_override_file_is_never_touched_by_tests(paths):
    """Guard the guard: the fixture must actually redirect writes to tmp."""
    real = os.path.join(os.path.expanduser("~"), "intraday_overrides.json")
    assert ovr.OVERRIDES_PATH != real
    ovr.set_override("MAX_TRADES_PER_DAY", 2, "t")
    assert os.path.exists(paths["ovr"])
    assert ovr.OVERRIDES_PATH.startswith("/tmp")


# ─── Override layer: bounds are not negotiable ───────────────────────────────

def test_numeric_override_is_clamped_to_bound(paths):
    assert ovr.set_override("RISK_PCT", 0.9, "test") == 0.015
    assert ovr.set_override("RISK_PCT", 0.0, "test") == 0.005
    assert ovr.load()["RISK_PCT"] == 0.005


def test_unknown_param_is_refused(paths):
    assert ovr.set_override("CAPITAL", 10 ** 9, "test") is None
    assert ovr.set_override("RR_T1", 99, "test") is None
    assert ovr.load() == {}


def test_production_params_are_unreachable_by_construction():
    """The firewall: swing/production knobs are simply not in the whitelist."""
    for forbidden in ("CAPITAL", "RISK_PER_TRADE_PCT", "MAX_POSITIONS",
                      "ATR_STOP_MULTIPLIER", "RR_T1", "RR_T2", "RR_T3"):
        assert forbidden not in ovr.ALLOWED_PARAMS


def test_malformed_file_is_ignored_entirely(paths, capsys):
    with open(paths["ovr"], "w") as fh:
        fh.write("{not json at all")
    assert ovr.load() == {}
    assert "ignoring unreadable" in capsys.readouterr().out


def test_set_params_coerce_and_dedupe(paths):
    assert ovr.set_override("BLOCKED_HOURS", [11, 11, "12", 99, -1, "x"], "t") == [11, 12]
    assert ovr.set_override("DEPRIORITISED_SETUPS", ["A", " A ", "", "B"], "t") == ["A", "B"]


def test_clear_restores_baseline(paths):
    ovr.set_override("MAX_TRADES_PER_DAY", 2, "test")
    assert ovr.load()["MAX_TRADES_PER_DAY"] == 2
    assert ovr.clear_override("MAX_TRADES_PER_DAY", "test") is True
    assert "MAX_TRADES_PER_DAY" not in ovr.load()
    assert ovr.clear_override("MAX_TRADES_PER_DAY", "test") is False


def test_audit_trail_records_every_mutation(paths):
    ovr.set_override("MAX_TRADES_PER_DAY", 3, "because")
    ovr.clear_override("MAX_TRADES_PER_DAY", "undo")
    trail = ovr.audit_trail()
    assert [e["action"] for e in trail] == ["set", "clear"]
    assert trail[0]["reason"] == "because"


def test_apply_to_module_sets_attributes(paths):
    class Fake:
        MAX_TRADES_PER_DAY = 4
        BLOCKED_HOURS = set()
    ovr.set_override("MAX_TRADES_PER_DAY", 3, "t")
    ovr.set_override("BLOCKED_HOURS", [11], "t")
    applied = ovr.apply_to(Fake)
    assert Fake.MAX_TRADES_PER_DAY == 3
    assert Fake.BLOCKED_HOURS == {11}          # container type preserved
    assert set(applied) == {"MAX_TRADES_PER_DAY", "BLOCKED_HOURS"}


def test_apply_to_ignores_params_module_does_not_have(paths):
    class Fake:
        MAX_TRADES_PER_DAY = 4
    ovr.set_override("TARGET_RR", 2.5, "t")
    ovr.apply_to(Fake)
    assert not hasattr(Fake, "TARGET_RR")


# ─── Both-halves stability: the gate that makes SUGGESTIVE actionable ────────

def test_both_halves_requires_loss_in_each_half():
    trades = _losing_setup_trades("Bad", 40)
    out = ae.both_halves_consistent(ae._sel_setup("Bad"), trades)
    assert out["passed"] is True
    assert out["first_half_net"] < 0 and out["second_half_net"] < 0


def test_both_halves_rejects_sign_flip():
    """The real hour-11 case: lost in H1, made money in H2 -> must be refused."""
    trades = ([_trade(day=i, hour=11, net=-200.0) for i in range(20)] +
              [_trade(day=20 + i, hour=11, net=+200.0) for i in range(20)])
    out = ae.both_halves_consistent(ae._sel_hour(11), trades)
    assert out["passed"] is False


def test_both_halves_rejects_when_one_half_empty():
    trades = [_trade(day=i, hour=10, net=-100.0, setup="Only") for i in range(4)]
    trades += [_trade(day=10 + i, hour=10, net=-100.0, setup="Other") for i in range(20)]
    out = ae.both_halves_consistent(ae._sel_setup("Only"), trades)
    assert out["passed"] is False


def test_beyond_daily_cap_selector_picks_only_late_entries():
    trades = [_trade(day=0, hour=10, net=-50.0, seq=i) for i in range(6)]
    picked = ae._sel_beyond_daily_cap(3)(trades)
    assert len(picked) == 3


# ─── Guardrails on planning ──────────────────────────────────────────────────

def _proposal(key, tier="SUGGESTIVE", n=40, status="PROPOSED", **kw):
    base = {"key": key, "evidence_tier": tier, "sample_size": n,
            "status": status, "param": "", "suggested": "", "title": ""}
    base.update(kw)
    return base


def test_derisk_applies_on_suggestive_with_stability(paths):
    trades = _losing_setup_trades("Bad", 40)
    props = [_proposal("intraday.setup.disable.bad", param="whitelist: 'Bad'")]
    actions = ae.plan(trades, props, {"changes": {}, "history": []})
    assert len(actions) == 1
    assert actions[0].eligible, actions[0].blocked_by
    assert actions[0].kind == ae.ACTION_DERISK


def test_derisk_blocked_below_min_sample(paths):
    trades = _losing_setup_trades("Bad", 20)
    props = [_proposal("intraday.setup.disable.bad", n=20, param="whitelist: 'Bad'")]
    actions = ae.plan(trades, props, {"changes": {}, "history": []})
    assert any("n=20" in b for b in actions[0].blocked_by)


def test_derisk_blocked_below_min_tier(paths):
    trades = _losing_setup_trades("Bad", 40)
    props = [_proposal("intraday.setup.disable.bad", tier="OBSERVED",
                       param="whitelist: 'Bad'")]
    actions = ae.plan(trades, props, {"changes": {}, "history": []})
    assert any("tier OBSERVED" in b for b in actions[0].blocked_by)


def test_human_rejection_is_never_overridden(paths):
    trades = _losing_setup_trades("Bad", 40)
    props = [_proposal("intraday.setup.disable.bad", status="REJECTED",
                       param="whitelist: 'Bad'")]
    actions = ae.plan(trades, props, {"changes": {}, "history": []})
    assert any("human set status=REJECTED" in b for b in actions[0].blocked_by)


def test_never_auto_apply_list_is_honoured(paths):
    """Pausing the whole book is a strategy call, not a tunable."""
    assert "intraday.overall_ev" in ae.NEVER_AUTO_APPLY


def test_unknown_proposal_key_fails_closed(paths):
    props = [_proposal("intraday.something.brand.new")]
    assert ae.plan([], props, {"changes": {}, "history": []}) == []


def test_cooldown_blocks_repeat_change(paths):
    trades = _losing_setup_trades("Bad", 40)
    props = [_proposal("intraday.setup.disable.bad", param="whitelist: 'Bad'")]
    state = {"changes": {"DEPRIORITISED_SETUPS": {
        "applied_at": datetime.now().isoformat(timespec="seconds")}},
        "history": []}
    actions = ae.plan(trades, props, state)
    assert any("cooldown" in b for b in actions[0].blocked_by)


def test_cooldown_expires(paths):
    trades = _losing_setup_trades("Bad", 40)
    props = [_proposal("intraday.setup.disable.bad", param="whitelist: 'Bad'")]
    old = (datetime.now() - timedelta(days=ae.COOLDOWN_DAYS + 1)).isoformat(timespec="seconds")
    state = {"changes": {"DEPRIORITISED_SETUPS": {"applied_at": old}}, "history": []}
    actions = ae.plan(trades, props, state)
    assert not any("cooldown" in b for b in actions[0].blocked_by)


def test_only_one_change_per_run(paths):
    trades = (_losing_setup_trades("BadA", 40) + _losing_setup_trades("BadB", 40))
    props = [_proposal("intraday.setup.disable.bada", param="whitelist: 'BadA'"),
             _proposal("intraday.setup.disable.badb", param="whitelist: 'BadB'")]
    state = {"changes": {}, "history": []}
    actions = ae.plan(trades, props, state)
    eligible = [a for a in actions if a.eligible]
    assert len(eligible) >= 2, "fixture should offer two eligible changes"
    applied = ae.apply_actions(actions, trades, state)
    assert sum(1 for a in applied if a.get("applied")) == ae.MAX_CHANGES_PER_RUN == 1


def test_expansion_requires_robust_tier():
    """Asymmetry: expansion cannot ride on suggestive evidence."""
    assert ae.TIER_ORDER[ae.MIN_TIER_EXPAND] > ae.TIER_ORDER[ae.MIN_TIER_DERISK]
    assert ae.MIN_N_EXPAND > ae.MIN_N_DERISK


# ─── Kill switch ─────────────────────────────────────────────────────────────

def test_kill_switch_makes_it_report_only(paths, monkeypatch):
    monkeypatch.setenv("BRAIN_AUTOPILOT", "0")
    assert ae.autopilot_enabled() is False
    result = ae.run()
    assert result["applied"] == []
    assert result["autopilot_enabled"] is False


def test_dry_run_changes_nothing(paths):
    trades = _losing_setup_trades("Bad", 40)
    state = {"changes": {}, "history": []}
    props = [_proposal("intraday.setup.disable.bad", param="whitelist: 'Bad'")]
    actions = ae.plan(trades, props, state)
    applied = ae.apply_actions(actions, trades, state, dry_run=True)
    assert all(not a.get("applied") for a in applied)
    assert ovr.load() == {}


# ─── Rollback ────────────────────────────────────────────────────────────────

def test_rollback_waits_for_enough_trades(paths):
    ovr.set_override("MAX_TRADES_PER_DAY", 3, "t")
    state = {"changes": {"MAX_TRADES_PER_DAY": {
        "applied_at": datetime(2026, 8, 1).isoformat(timespec="seconds"),
        "baseline_avg_net": 10.0}}, "history": []}
    trades = [_trade(day=i, hour=10, net=-500.0) for i in range(5)]
    out = ae.check_rollbacks(trades, state)
    assert out[0]["verdict"] == "watching"
    assert "MAX_TRADES_PER_DAY" in ovr.load(), "must not revert on noise"


def test_rollback_reverts_on_degradation(paths):
    ovr.set_override("MAX_TRADES_PER_DAY", 3, "t")
    state = {"changes": {"MAX_TRADES_PER_DAY": {
        "applied_at": datetime(2026, 8, 1).isoformat(timespec="seconds"),
        "baseline_avg_net": 100.0}}, "history": []}
    trades = [_trade(day=i, hour=10, net=-500.0) for i in range(ae.ROLLBACK_MIN_TRADES)]
    out = ae.check_rollbacks(trades, state)
    assert out[0]["verdict"] == "reverted"
    assert "MAX_TRADES_PER_DAY" not in ovr.load()


def test_rollback_holds_when_performance_improves(paths):
    ovr.set_override("MAX_TRADES_PER_DAY", 3, "t")
    state = {"changes": {"MAX_TRADES_PER_DAY": {
        "applied_at": datetime(2026, 8, 1).isoformat(timespec="seconds"),
        "baseline_avg_net": -100.0}}, "history": []}
    trades = [_trade(day=i, hour=10, net=+200.0) for i in range(ae.ROLLBACK_MIN_TRADES)]
    out = ae.check_rollbacks(trades, state)
    assert out[0]["verdict"] == "holding"
    assert ovr.load()["MAX_TRADES_PER_DAY"] == 3


def test_rollback_tolerates_small_regression(paths):
    """A change must not be reverted for noise-level underperformance."""
    ovr.set_override("MAX_TRADES_PER_DAY", 3, "t")
    state = {"changes": {"MAX_TRADES_PER_DAY": {
        "applied_at": datetime(2026, 8, 1).isoformat(timespec="seconds"),
        "baseline_avg_net": 0.0}}, "history": []}
    small = -(ae.ROLLBACK_MARGIN / 2.0)
    trades = [_trade(day=i, hour=10, net=small) for i in range(ae.ROLLBACK_MIN_TRADES)]
    out = ae.check_rollbacks(trades, state)
    assert out[0]["verdict"] == "holding"


# ─── Integration with the runner + loop 4 ────────────────────────────────────

def test_runner_honours_blocked_hours(paths):
    import intraday_paper_runner as runner
    original = set(runner.BLOCKED_HOURS)
    try:
        runner.BLOCKED_HOURS = {11}
        assert runner._entries_allowed(datetime(2026, 9, 22, 11, 30)) is False
        assert runner._entries_allowed(datetime(2026, 9, 22, 10, 30)) is True
    finally:
        runner.BLOCKED_HOURS = original


def test_self_engine_reports_act_loop():
    import self_engine
    out = self_engine.gather_apply()
    assert out["ok"] is True
    assert "active_overrides" in out


# ─── De-risk sets may only grow ──────────────────────────────────────────────
# Regression: _baseline_set() returned the override INSTEAD of the source, so an
# auto-applied value silently dropped a human-authored entry -- `Breakout Watch`
# briefly vanished from DEPRIORITISED_SETUPS. These sets are de-risk lists, so
# an override must only ever be able to ADD.

def test_apply_to_cannot_drop_a_human_entry(paths):
    class Fake:
        DEPRIORITISED_SETUPS = {"Momentum Swing", "Breakout Watch (near resistance)"}
    ovr.set_override("DEPRIORITISED_SETUPS", ["Something Else"], "t")
    ovr.apply_to(Fake)
    assert "Breakout Watch (near resistance)" in Fake.DEPRIORITISED_SETUPS
    assert "Momentum Swing" in Fake.DEPRIORITISED_SETUPS
    assert "Something Else" in Fake.DEPRIORITISED_SETUPS


def test_baseline_set_unions_source_and_override(paths):
    import intraday_paper_runner as runner
    source = set(runner.DEPRIORITISED_SETUPS)
    assert source, "fixture expects a non-empty source baseline"
    ovr.set_override("DEPRIORITISED_SETUPS", ["Zzz Extra"], "t")
    eff = ae._baseline_set("DEPRIORITISED_SETUPS")
    assert source <= eff and "Zzz Extra" in eff


def test_already_baseline_setup_is_not_reapplied(paths):
    """A setup already deprioritised in source must not be 'applied' again."""
    import intraday_paper_runner as runner
    existing = sorted(runner.DEPRIORITISED_SETUPS)[0]
    trades = _losing_setup_trades(existing, 40)
    props = [_proposal("intraday.setup.disable.x", param="whitelist: '%s'" % existing)]
    actions = ae.plan(trades, props, {"changes": {}, "history": []})
    assert any("already the baseline" in b for b in actions[0].blocked_by)


# ─── Surfacing: the brain must report, but must not become noise ─────────────

def test_status_exposes_recent_changes_window(paths):
    ovr.set_override("MAX_TRADES_PER_DAY", 3, "t")
    st = {"changes": {}, "history": [
        {"action": "apply", "param": "MAX_TRADES_PER_DAY", "value": 3,
         "reason": "r", "at": datetime.now().isoformat(timespec="seconds")},
        {"action": "apply", "param": "OLD", "value": 1, "reason": "r",
         "at": (datetime.now() - timedelta(days=5)).isoformat(timespec="seconds")},
        {"action": "state_cleanup", "param": "X"},          # no timestamp
    ]}
    ae._save_state(st)
    out = ae.status()
    params = [c["param"] for c in out["recent_changes"]]
    assert params == ["MAX_TRADES_PER_DAY"], "stale + malformed entries excluded"


def test_notifier_is_silent_when_nothing_changed(monkeypatch):
    import self_engine
    monkeypatch.setattr(self_engine, "_print_digest", lambda d: None)
    d = {"at": "now", "verdict": "HEALTHY",
         "loops": {"act": {"recent_changes": [], "active_overrides": {},
                           "actionable_now": 0}}}
    assert self_engine.notify_if_noteworthy(d) is None


def test_notifier_speaks_on_apply(monkeypatch):
    import self_engine, notify
    sent = {}
    def _fake(m):
        sent["msg"] = m
        return "ok"
    monkeypatch.setattr(notify, "send_telegram", _fake)
    d = {"at": "now", "verdict": "HEALTHY", "loops": {"act": {
        "recent_changes": [{"action": "apply", "param": "MAX_TRADES_PER_DAY",
                            "value": 3, "reason": "loses in both halves"}],
        "active_overrides": {"MAX_TRADES_PER_DAY": 3}, "actionable_now": 0}}}
    assert self_engine.notify_if_noteworthy(d) == "ok"
    assert "MAX_TRADES_PER_DAY" in sent["msg"]
    assert "loses in both halves" in sent["msg"]


def test_notifier_speaks_on_rollback_and_bad_verdict(monkeypatch):
    import self_engine, notify
    sent = {}
    def _fake(m):
        sent["msg"] = m
        return "ok"
    monkeypatch.setattr(notify, "send_telegram", _fake)
    d = {"at": "now", "verdict": "CRITICAL", "loops": {"act": {
        "recent_changes": [{"action": "rollback", "param": "MAX_TRADES_PER_DAY",
                            "after_avg_net": -80.0, "baseline_avg_net": 20.0,
                            "trades": 22}],
        "active_overrides": {}, "actionable_now": 0}}}
    assert self_engine.notify_if_noteworthy(d) == "ok"
    assert "reverted" in sent["msg"] and "CRITICAL" in sent["msg"]


def test_notifier_never_raises(monkeypatch):
    import self_engine
    out = self_engine.notify_if_noteworthy({"loops": {"act": None}}, force=True)
    assert out is None or isinstance(out, str)


# ── measurement-epoch guard ──────────────────────────────────────────────────
# Changing how the book resolves stops (intraday_paper_runner.REALISTIC_FILLS)
# moved booked P&L by ~Rs.71/trade for accounting reasons alone. A baseline
# captured before that change is not comparable with trades booked after it,
# and this lane must not read the discontinuity as a failed change.

def _epoch_state(applied_at):
    return {"changes": {"MAX_TRADES_PER_DAY": {
        "applied_at": applied_at.isoformat(timespec="seconds"),
        "baseline_avg_net": 100.0,
        "baseline_net_per_session": 100.0}}, "history": []}


def test_rollback_refuses_to_compare_across_measurement_epoch(paths, monkeypatch):
    import intraday_paper_runner as runner
    epoch = datetime(2026, 8, 10)
    monkeypatch.setattr(runner, "MEASUREMENT_EPOCH", epoch.isoformat(timespec="seconds"))
    ovr.set_override("MAX_TRADES_PER_DAY", 3, "t")
    # Baseline predates the epoch; the trades judging it come after.
    trades = [_trade(day=20 + i, hour=10, net=-500.0)
              for i in range(ae.ROLLBACK_MIN_TRADES)]
    out = ae.check_rollbacks(trades, _epoch_state(datetime(2026, 8, 1)))
    assert out[0]["verdict"] == "baseline_stale"
    assert "MAX_TRADES_PER_DAY" in ovr.load(), "must not revert on an accounting change"


def test_rollback_still_reverts_within_a_single_epoch(paths, monkeypatch):
    """The guard must not become a blanket excuse to never roll anything back."""
    import intraday_paper_runner as runner
    monkeypatch.setattr(runner, "MEASUREMENT_EPOCH",
                        datetime(2026, 7, 1).isoformat(timespec="seconds"))
    ovr.set_override("MAX_TRADES_PER_DAY", 3, "t")
    trades = [_trade(day=i, hour=10, net=-500.0) for i in range(ae.ROLLBACK_MIN_TRADES)]
    out = ae.check_rollbacks(trades, _epoch_state(datetime(2026, 8, 1)))
    assert out[0]["verdict"] == "reverted"


def test_rollback_unaffected_when_no_trades_cross_the_epoch(paths, monkeypatch):
    import intraday_paper_runner as runner
    monkeypatch.setattr(runner, "MEASUREMENT_EPOCH",
                        datetime(2027, 1, 1).isoformat(timespec="seconds"))
    ovr.set_override("MAX_TRADES_PER_DAY", 3, "t")
    trades = [_trade(day=i, hour=10, net=-500.0) for i in range(ae.ROLLBACK_MIN_TRADES)]
    out = ae.check_rollbacks(trades, _epoch_state(datetime(2026, 8, 1)))
    assert out[0]["verdict"] == "reverted"


def test_measurement_epoch_survives_a_missing_constant(paths, monkeypatch):
    """This lane must keep working if the runner changes or is unavailable."""
    import intraday_paper_runner as runner
    monkeypatch.delattr(runner, "MEASUREMENT_EPOCH", raising=False)
    assert ae._measurement_epoch() is None
    monkeypatch.setattr(runner, "MEASUREMENT_EPOCH", "not-a-timestamp", raising=False)
    assert ae._measurement_epoch() is None


def test_live_measurement_epoch_is_parseable():
    assert ae._measurement_epoch() is not None, "the shipped constant must parse"
