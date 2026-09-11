"""tests/test_strategy_rotation.py

Tests for the recommend-only strategy rotation layer.

The rotation layer is the piece closest to touching money, so these tests
concentrate on what it must REFUSE to do: act on thin evidence, act while
integrity is in doubt, or use a day's own outcome to decide how that day
should have been weighted.
"""
import datetime as dt

import pytest

import research_agents as ra
import strategy_rotation as sr


# ── firewall helper ────────────────────────────────────────────────────────
_EXECUTION_MODULES = {
    "paper_engine", "paper_trading", "broker", "brokers", "order_manager",
    "orders", "smartapi", "SmartApi", "angel_api", "angel_client",
    "decision_engine", "execution", "live_trading",
}


def _imports(path):
    """Top-level module names imported by a file, via AST -- no substrings."""
    import ast
    tree = ast.parse(open(path).read())
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            found.add(node.module.split(".")[0])
    return found


# ── fixtures ───────────────────────────────────────────────────────────────
def _days(n, end_offset=1):
    today = dt.date.today()
    return [(today - dt.timedelta(days=i)).isoformat()
            for i in range(n + end_offset - 1, end_offset - 1, -1)]


def _t(day, net=100.0, setup="S", charges=10.0):
    return {"symbol": "ACME", "setup_type": setup, "ics": 75,
            "entry_time": "%sT09:20:00" % day, "exit_time": "%sT10:20:00" % day,
            "gross_pnl": net + charges, "charges_total": charges,
            "net_pnl": net, "status": "CLOSED"}


def _snap(trades, regime=None, baseline=None):
    return ra.Snapshot(
        run_id="rot-test", created_at="2026-01-01T00:00:00+00:00",
        code_version="test", trades=tuple(trades), baseline_day=baseline,
        baseline_trades=0, forward_obs=(), intraday_evidence=(),
        options_evidence=(), intraday_family=7, options_family=9,
        options_variant_tests=30, regime_history=regime or {},
        sources={"trades": "ok"})


def _regime(days, regime="BULL"):
    return {d: {"day": d, "regime": regime, "vol_bucket": "NORMAL",
                "score": 3, "realized_vol": 12.0, "close": 100.0}
            for d in days}


def _ev(tier=ra.TIER_ROBUST, net=5000.0, n=20, stable=True, caveats=None,
        expectancy=None):
    """A hand-built evidence dict, so the gate can be tested in isolation."""
    return {"strategy": "S", "sample_size": n, "days": n, "net_pnl": net,
            "gross_pnl": net, "charges": 0.0,
            "net_expectancy": expectancy if expectancy is not None else net / n,
            "win_rate": 60.0, "first_half": net / 2, "second_half": net / 2,
            "stable": stable, "ci_low": 1.0, "ci_high": 2.0,
            "ci_family_low": 1.0, "ci_family_high": 2.0, "rotation_family": 5,
            "new_days": 10, "by_regime": {}, "regimes_observed": ["BULL"],
            "regime": "BULL", "evidence_tier": tier,
            "blocking_caveats": list(caveats or []), "as_of": None}


# ══════════════════════════════════════════════════════════════════════════
# TIER GATE  -- the core safety property
# ══════════════════════════════════════════════════════════════════════════
class TestTierGate:
    def test_observed_permits_no_rotation(self):
        r = sr.recommend_for(_ev(ra.TIER_OBSERVED, net=9999.0, n=3))
        assert r["permission"] == sr.ACT_NONE
        assert r["changed"] is False
        assert r["recommended_status"] == sr.NORMAL

    def test_suggestive_is_monitor_only_even_when_very_positive(self):
        r = sr.recommend_for(_ev(ra.TIER_SUGGESTIVE, net=500000.0))
        assert r["permission"] == sr.ACT_MONITOR
        assert r["changed"] is False
        assert "monitoring only" in r["reason"]

    def test_suggestive_is_monitor_only_even_when_very_negative(self):
        r = sr.recommend_for(_ev(ra.TIER_SUGGESTIVE, net=-500000.0))
        assert r["changed"] is False
        assert r["recommended_status"] == sr.NORMAL

    def test_repeated_moves_one_step_only(self):
        r = sr.recommend_for(_ev(ra.TIER_REPEATED, net=5000.0),
                             current_status=sr.NORMAL)
        assert r["recommended_status"] == sr.PRIORITISE
        assert r["permission"] == sr.ACT_CAUTIOUS

    def test_repeated_can_never_reach_pause(self):
        r = sr.recommend_for(_ev(ra.TIER_REPEATED, net=-9999.0),
                             current_status=sr.DEPRIORITISE)
        assert r["recommended_status"] != sr.PAUSE_CANDIDATE
        assert r["recommended_status"] == sr.DEPRIORITISE

    def test_repeated_cannot_jump_two_steps(self):
        r = sr.recommend_for(_ev(ra.TIER_REPEATED, net=5000.0),
                             current_status=sr.DEPRIORITISE)
        assert r["recommended_status"] == sr.NORMAL

    def test_robust_positive_prioritises(self):
        r = sr.recommend_for(_ev(ra.TIER_ROBUST, net=5000.0))
        assert r["recommended_status"] == sr.PRIORITISE
        assert r["permission"] == sr.ACT_ALLOWED

    def test_robust_stable_negative_may_reach_pause_candidate(self):
        r = sr.recommend_for(_ev(ra.TIER_ROBUST, net=-5000.0, stable=True))
        assert r["recommended_status"] == sr.PAUSE_CANDIDATE

    def test_robust_unstable_negative_only_deprioritises(self):
        r = sr.recommend_for(_ev(ra.TIER_ROBUST, net=-5000.0, stable=False))
        assert r["recommended_status"] == sr.DEPRIORITISE

    def test_flat_evidence_never_moves_anything(self):
        r = sr.recommend_for(_ev(ra.TIER_ROBUST, net=0.0, expectancy=0.0))
        assert r["recommended_status"] == sr.NORMAL

    def test_permission_ladder_is_monotonic(self):
        ranks = [sr._tier_rank(t) for t in
                 (ra.TIER_OBSERVED, ra.TIER_SUGGESTIVE,
                  ra.TIER_REPEATED, ra.TIER_ROBUST)]
        assert ranks == sorted(ranks)


class TestConfidenceReporting:
    def test_caveats_downgrade_confidence(self):
        clean = sr.recommend_for(_ev(ra.TIER_ROBUST))
        dirty = sr.recommend_for(_ev(ra.TIER_ROBUST,
                                     caveats=["SINGLE_REGIME: BEAR"]))
        assert dirty["confidence"] != clean["confidence"]

    def test_global_caveats_are_attached(self):
        r = sr.recommend_for(_ev(), global_caveats=["cost/COST_DRAG"])
        assert "cost/COST_DRAG" in r["blocking_caveats"]

    def test_observed_confidence_is_none(self):
        assert sr.recommend_for(_ev(ra.TIER_OBSERVED))["confidence"] == "NONE"

    def test_every_recommendation_states_a_reason(self):
        for tier in (ra.TIER_OBSERVED, ra.TIER_SUGGESTIVE,
                     ra.TIER_REPEATED, ra.TIER_ROBUST):
            r = sr.recommend_for(_ev(tier))
            assert len(r["reason"]) > 20


# ══════════════════════════════════════════════════════════════════════════
# EVIDENCE BUILDER
# ══════════════════════════════════════════════════════════════════════════
class TestStrategyEvidence:
    def test_consistent_winner_reaches_robust(self):
        days = _days(12)
        ev = sr.strategy_evidence([_t(d, 100.0) for d in days],
                                  _regime(days), baseline_day=days[0])
        assert ev["S"]["evidence_tier"] == ra.TIER_ROBUST

    def test_thin_sample_stays_observed(self):
        days = _days(3)
        ev = sr.strategy_evidence([_t(d) for d in days], _regime(days),
                                  baseline_day=days[0])
        assert ev["S"]["evidence_tier"] == ra.TIER_OBSERVED
        assert any("THIN_SAMPLE" in c for c in ev["S"]["blocking_caveats"])

    def test_no_forward_days_cannot_exceed_suggestive(self):
        days = _days(12)
        ev = sr.strategy_evidence([_t(d) for d in days], _regime(days),
                                  baseline_day=days[-1])
        assert ev["S"]["evidence_tier"] == ra.TIER_SUGGESTIVE
        assert any("INSUFFICIENT_FORWARD" in c
                   for c in ev["S"]["blocking_caveats"])

    def test_sign_flip_blocks_promotion(self):
        days = _days(12)
        trades = ([_t(d, 300.0) for d in days[:6]]
                  + [_t(d, -200.0) for d in days[6:]])
        ev = sr.strategy_evidence(trades, _regime(days), baseline_day=days[0])
        assert ev["S"]["stable"] is False
        assert ev["S"]["evidence_tier"] == ra.TIER_SUGGESTIVE

    def test_single_regime_is_recorded_as_a_caveat(self):
        days = _days(12)
        ev = sr.strategy_evidence([_t(d) for d in days], _regime(days, "BEAR"),
                                  baseline_day=days[0])
        assert any("SINGLE_REGIME" in c for c in ev["S"]["blocking_caveats"])
        assert ev["S"]["regime"] == "BEAR"

    def test_two_regimes_clear_the_single_regime_caveat(self):
        days = _days(12)
        hist = dict(_regime(days[:6], "BULL"))
        hist.update(_regime(days[6:], "BEAR"))
        ev = sr.strategy_evidence([_t(d) for d in days], hist,
                                  baseline_day=days[0])
        assert not any("SINGLE_REGIME" in c
                       for c in ev["S"]["blocking_caveats"])
        assert ev["S"]["regime"] == "MIXED"

    def test_regime_attribution_splits_pnl(self):
        days = _days(12)
        hist = dict(_regime(days[:6], "BULL"))
        hist.update(_regime(days[6:], "BEAR"))
        trades = ([_t(d, 200.0) for d in days[:6]]
                  + [_t(d, -50.0) for d in days[6:]])
        ev = sr.strategy_evidence(trades, hist, baseline_day=days[0])
        by = ev["S"]["by_regime"]
        assert by["BULL"]["net"] == 1200.0
        assert by["BEAR"]["net"] == -300.0

    def test_missing_regime_is_unknown_not_guessed(self):
        days = _days(12)
        ev = sr.strategy_evidence([_t(d) for d in days], {},
                                  baseline_day=days[0])
        assert ev["S"]["regimes_observed"] == []
        assert any("SINGLE_REGIME" in c for c in ev["S"]["blocking_caveats"])

    def test_family_correction_widens_the_interval(self):
        days = _days(12)
        trades = [_t(d, 100.0 + 40 * (i % 3)) for i, d in enumerate(days)]
        ev = sr.strategy_evidence(trades, _regime(days), baseline_day=days[0],
                                  family=200)["S"]
        assert ev["ci_family_low"] <= ev["ci_low"]
        assert ev["ci_family_high"] >= ev["ci_high"]

    def test_family_defaults_to_the_number_of_strategies_ranked(self):
        days = _days(12)
        trades = ([_t(d, 100.0, setup="A") for d in days]
                  + [_t(d, 90.0, setup="B") for d in days]
                  + [_t(d, 80.0, setup="C") for d in days])
        ev = sr.strategy_evidence(trades, _regime(days), baseline_day=days[0])
        assert ev["A"]["rotation_family"] == 3

    def test_charges_are_carried_not_ignored(self):
        days = _days(12)
        ev = sr.strategy_evidence([_t(d, 100.0, charges=25.0) for d in days],
                                  _regime(days), baseline_day=days[0])["S"]
        assert ev["charges"] == 300.0
        assert ev["gross_pnl"] > ev["net_pnl"]


# ══════════════════════════════════════════════════════════════════════════
# NO LOOK-AHEAD  -- the property that makes the simulator honest
# ══════════════════════════════════════════════════════════════════════════
class TestNoLookAhead:
    def test_as_of_excludes_the_day_itself(self):
        days = _days(12)
        ev = sr.strategy_evidence([_t(d) for d in days], _regime(days),
                                  as_of=days[5])
        assert ev["S"]["sample_size"] == 5

    def test_future_trades_cannot_change_a_past_recommendation(self):
        days = _days(12)
        base = [_t(d, 100.0) for d in days]
        contaminated = base + [_t(days[5], 999999.0), _t(days[9], -999999.0)]
        a = sr.strategy_evidence(base, _regime(days), as_of=days[5])
        b = sr.strategy_evidence(contaminated, _regime(days), as_of=days[5])
        assert a == b

    def test_as_of_none_uses_everything(self):
        days = _days(12)
        ev = sr.strategy_evidence([_t(d) for d in days], _regime(days))
        assert ev["S"]["sample_size"] == 12


# ══════════════════════════════════════════════════════════════════════════
# COORDINATOR
# ══════════════════════════════════════════════════════════════════════════
class _Exploding(ra.ResearchAgent):
    name = "integrity"

    def analyze(self, snap):
        raise RuntimeError("boom")


class TestRotationCoordinator:
    def test_integrity_fail_freezes_all_rotation(self):
        days = _days(12)
        dupes = [_t(days[0], 100.0)] * 2
        snap = _snap([_t(d, 100.0) for d in days] + dupes,
                     _regime(days), baseline=days[0])
        out = sr.RotationCoordinator().run(snap=snap)
        assert out["frozen"] is True
        assert out["any_change_recommended"] is False
        for r in out["recommendations"]:
            assert "integrity:FAIL" in r["blocking_caveats"]
            assert r["confidence"] == "NONE"

    def test_healthy_book_is_not_frozen(self):
        days = _days(12)
        snap = _snap([_t(d, 100.0) for d in days], _regime(days),
                     baseline=days[0])
        assert sr.RotationCoordinator().run(snap=snap)["frozen"] is False

    def test_global_caveats_reach_every_recommendation(self):
        days = _days(12)
        snap = _snap([_t(d, 100.0, setup="A") for d in days]
                     + [_t(d, 90.0, setup="B") for d in days],
                     _regime(days, "BEAR"), baseline=days[0])
        out = sr.RotationCoordinator().run(snap=snap)
        assert any("SINGLE_REGIME" in c for c in out["global_caveats"])
        for r in out["recommendations"]:
            assert r["blocking_caveats"]

    def test_unavailable_agent_does_not_silently_pass(self):
        days = _days(12)
        agents = [a for a in ra.default_agents() if a.name != "integrity"]
        agents.append(_Exploding())
        snap = _snap([_t(d, 100.0) for d in days], _regime(days),
                     baseline=days[0])
        out = sr.RotationCoordinator(agents).run(snap=snap)
        assert out["gate"]["blocking_reasons"]

    def test_output_reports_the_permission_actually_in_force(self):
        days = _days(12)
        snap = _snap([_t(d, 100.0) for d in days], _regime(days),
                     baseline=days[0])
        out = sr.RotationCoordinator().run(snap=snap)
        assert out["permission"] == sr.TIER_PERMISSION[out["best_tier"]]

    def test_recommendations_are_deterministic(self):
        days = _days(12)
        snap = _snap([_t(d, 100.0) for d in days], _regime(days),
                     baseline=days[0])
        a = sr.RotationCoordinator().run(snap=snap)
        b = sr.RotationCoordinator().run(snap=snap)
        assert a["recommendations"] == b["recommendations"]

    def test_snapshot_is_not_mutated(self):
        days = _days(12)
        snap = _snap([_t(d, 100.0) for d in days], _regime(days),
                     baseline=days[0])
        before = snap.snapshot_id()
        sr.RotationCoordinator().run(snap=snap)
        assert snap.snapshot_id() == before

    def test_current_status_is_respected_as_the_starting_point(self):
        days = _days(3)
        snap = _snap([_t(d) for d in days], _regime(days), baseline=days[0])
        out = sr.RotationCoordinator().run(
            snap=snap, current={"S": sr.DEPRIORITISE})
        rec = out["recommendations"][0]
        assert rec["current_status"] == sr.DEPRIORITISE
        assert rec["recommended_status"] == sr.DEPRIORITISE


# ══════════════════════════════════════════════════════════════════════════
# SHADOW SIMULATOR
# ══════════════════════════════════════════════════════════════════════════
class TestSimulator:
    def test_requires_a_baseline_to_isolate_new_data(self):
        days = _days(12)
        out = sr.simulate(_snap([_t(d) for d in days], _regime(days)))
        assert "error" in out

    def test_no_new_days_means_no_simulation(self):
        days = _days(12)
        snap = _snap([_t(d) for d in days], _regime(days), baseline=days[-1])
        out = sr.simulate(snap)
        assert out["new_days"] == 0
        assert out["fixed_net"] == 0.0

    def test_weak_evidence_produces_no_divergence(self):
        days = _days(6)
        snap = _snap([_t(d, 100.0) for d in days], _regime(days),
                     baseline=days[0])
        out = sr.simulate(snap)
        assert out["delta"] == 0.0
        assert out["verdict"] == "rotation changed nothing"

    def test_mechanism_can_diverge_once_evidence_is_robust(self):
        """A consistently losing book must eventually be down-weighted --
        otherwise the simulator would be incapable of ever showing anything."""
        days = _days(16)
        snap = _snap([_t(d, -100.0) for d in days], _regime(days),
                     baseline=days[0])
        out = sr.simulate(snap)
        assert out["status_changes"]
        assert out["delta"] > 0
        assert out["rotation_net"] > out["fixed_net"]

    def test_simulator_never_invents_trades(self):
        days = _days(16)
        trades = [_t(d, 100.0) for d in days]
        snap = _snap(trades, _regime(days), baseline=days[0])
        out = sr.simulate(snap)
        assert out["new_trades"] == len(days) - 1
        assert sum(d["trades"] for d in out["per_day"]) == out["new_trades"]

    def test_fixed_mix_equals_the_real_book(self):
        days = _days(16)
        snap = _snap([_t(d, 137.0) for d in days], _regime(days),
                     baseline=days[0])
        out = sr.simulate(snap)
        assert out["fixed_net"] == pytest.approx(137.0 * (len(days) - 1))

    def test_assumptions_are_published_with_the_result(self):
        days = _days(8)
        out = sr.simulate(_snap([_t(d) for d in days], _regime(days),
                                baseline=days[0]))
        assert out["assumptions"] == sr.SIM_ASSUMPTIONS
        assert any("no look-ahead" in a for a in out["assumptions"])

    def test_result_is_labelled_as_a_sanity_check_not_proof(self):
        days = _days(8)
        out = sr.simulate(_snap([_t(d) for d in days], _regime(days),
                                baseline=days[0]))
        assert "not evidence that rotation works" in out["note"]

    def test_simulation_is_deterministic(self):
        days = _days(16)
        snap = _snap([_t(d, -100.0) for d in days], _regime(days),
                     baseline=days[0])
        assert sr.simulate(snap)["delta"] == sr.simulate(snap)["delta"]


# ══════════════════════════════════════════════════════════════════════════
# FIREWALL
# ══════════════════════════════════════════════════════════════════════════
class TestRotationFirewall:
    def test_module_touches_no_execution_code(self):
        """Checked by parsing imports, not by substring search -- the word
        'brokerage' in a cost caveat must not read as a broker import."""
        assert not (_imports(sr.__file__) & _EXECUTION_MODULES)

    def test_firewall_text_is_published(self):
        days = _days(6)
        snap = _snap([_t(d) for d in days], _regime(days), baseline=days[0])
        out = sr.RotationCoordinator().run(snap=snap)
        assert "recommend-only" in out["firewall"]
        assert "never enables or disables" in out["firewall"]

    def test_output_is_advice_only_and_carries_no_apply_hook(self):
        days = _days(6)
        snap = _snap([_t(d) for d in days], _regime(days), baseline=days[0])
        out = sr.RotationCoordinator().run(snap=snap)
        for key in ("apply", "applied", "execute", "commit"):
            assert key not in out
        assert not hasattr(sr, "apply_rotation")

    def test_no_writer_functions_are_exported(self):
        for name in dir(sr):
            assert not name.startswith(("write_", "save_", "update_",
                                        "set_status", "persist_"))


# ══════════════════════════════════════════════════════════════════════════
# "WHY NOT ROTATE" CRITERIA + the EVIDENCE / ACTION / PRODUCTION separation
# ══════════════════════════════════════════════════════════════════════════
class TestCriteria:
    def test_every_recommendation_explains_each_criterion(self):
        crit = sr.recommend_for(_ev())["criteria"]
        assert {c["code"] for c in crit} == {
            "SAMPLE", "DIRECTION", "STABILITY", "FAMILY_ADJUSTED",
            "CROSS_REGIME", "FORWARD"}
        for c in crit:
            assert isinstance(c["met"], bool)
            assert len(c["label"]) > 5

    def test_unmet_criteria_say_why_not(self):
        ev = _ev(ra.TIER_SUGGESTIVE, n=3, stable=False)
        ev["regimes_observed"] = ["BEAR"]
        ev["new_days"] = 0
        ev["ci_family_low"], ev["ci_family_high"] = -10.0, 10.0
        by = {c["code"]: c for c in sr.recommend_for(ev)["criteria"]}
        assert by["SAMPLE"]["met"] is False
        assert by["STABILITY"]["met"] is False
        assert by["FAMILY_ADJUSTED"]["met"] is False
        assert by["CROSS_REGIME"]["met"] is False
        assert by["FORWARD"]["met"] is False
        assert "only BEAR regime observed" in by["CROSS_REGIME"]["label"]

    def test_cross_regime_is_met_only_with_two_regimes(self):
        ev = _ev()
        ev["regimes_observed"] = ["BEAR", "BULL"]
        by = {c["code"]: c for c in sr.recommend_for(ev)["criteria"]}
        assert by["CROSS_REGIME"]["met"] is True

    def test_criteria_are_reported_even_when_no_change_is_recommended(self):
        r = sr.recommend_for(_ev(ra.TIER_OBSERVED, n=2))
        assert r["changed"] is False
        assert len(r["criteria"]) == 6

    def test_criteria_do_not_alter_the_decision(self):
        """Presentation only -- the gate is unchanged by the checklist."""
        for tier in (ra.TIER_OBSERVED, ra.TIER_SUGGESTIVE,
                     ra.TIER_REPEATED, ra.TIER_ROBUST):
            r = sr.recommend_for(_ev(tier))
            assert r["permission"] == sr.TIER_PERMISSION[tier]


class TestStateSeparation:
    def test_production_effect_is_always_none(self):
        for tier in (ra.TIER_OBSERVED, ra.TIER_SUGGESTIVE,
                     ra.TIER_REPEATED, ra.TIER_ROBUST):
            assert sr.recommend_for(_ev(tier))["production_effect"] == "NONE"

    def test_even_a_robust_prioritise_changes_nothing_in_production(self):
        r = sr.recommend_for(_ev(ra.TIER_ROBUST, net=99999.0))
        assert r["recommended_status"] == sr.PRIORITISE
        assert r["production_effect"] == "NONE"

    def test_coordinator_publishes_all_three_states(self):
        days = _days(12)
        snap = _snap([_t(d, 100.0) for d in days], _regime(days),
                     baseline=days[0])
        out = sr.RotationCoordinator().run(snap=snap)
        assert out["best_tier"] in ("OBSERVED", "SUGGESTIVE", "REPEATED",
                                    "ROBUST")
        assert out["permission"] in ("NO_ROTATION", "MONITOR_ONLY", "CAUTIOUS",
                                     "ALLOWED")
        assert out["production_effect"] == "NONE"

    def test_regime_coverage_travels_with_the_recommendation(self):
        days = _days(12)
        snap = _snap([_t(d, 100.0) for d in days], _regime(days, "BEAR"),
                     baseline=days[0])
        cov = sr.RotationCoordinator().run(snap=snap)["regime_coverage"]
        assert cov["regime_limited"] is True
        assert cov["day_counts"]["BULL"] == 0
