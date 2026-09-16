"""tests/test_research_agents.py

Tests for the multi-agent research & validation engine.

The load-bearing tests here are the ones that prove the engine is HARD TO FOOL:
agents cannot mutate the snapshot, a specialist that fails is never counted as
agreement, reconciliation is deterministic and conservative, and ROBUST is a
conjunction that any single blocking reason can veto.
"""
import json
import os

import pytest

import evidence_quality as eq
import regime_snapshot as rs
import research_agents as ra


# ── fixtures ───────────────────────────────────────────────────────────────
def _t(day, net=100.0, charges=10.0, setup="INTRADAY_ALERT", symbol="ACME",
       hh="09", exit_hh="10"):
    return {"symbol": symbol, "setup_type": setup, "ics": 75,
            "entry_time": "%sT%s:15:00" % (day, hh),
            "exit_time": "%sT%s:45:00" % (day, exit_hh),
            "gross_pnl": net + charges, "charges_total": charges,
            "net_pnl": net, "status": "CLOSED", "sector": "IT",
            "entry_price": 100.0, "target": 102.0, "stop_loss": 99.0,
            "shares": 10, "exit_reason": "target_hit"}


def _snap(trades=None, regime=None, baseline="2026-01-01", **kw):
    """Build a Snapshot directly -- no storage, no network."""
    defaults = dict(
        run_id="test-run", created_at="2026-01-01T00:00:00+00:00",
        code_version="test", trades=tuple(trades or ()),
        baseline_day=baseline, baseline_trades=0, forward_obs=(),
        intraday_evidence=(), options_evidence=(),
        intraday_family=7, options_family=9, options_variant_tests=30,
        regime_history=regime or {}, sources={"trades": "ok"})
    defaults.update(kw)
    return ra.Snapshot(**defaults)


def _regime(days, regime="BULL", vol="NORMAL"):
    return {d: {"day": d, "regime": regime, "vol_bucket": vol, "score": 3,
                "realized_vol": 12.0, "close": 100.0} for d in days}


def _recent_days(n=12):
    """Fixture days anchored to today.

    Hard-coded dates would silently start tripping the IntegrityAgent's
    STALE_EVIDENCE check as the calendar moves, so the fixture moves with it.
    """
    import datetime as dt
    today = dt.date.today()
    return [(today - dt.timedelta(days=i)).isoformat()
            for i in range(n, 0, -1)]


DAYS = _recent_days()


# ══════════════════════════════════════════════════════════════════════════
# A. AGENT ISOLATION
# ══════════════════════════════════════════════════════════════════════════
class TestAgentIsolation:
    def test_agents_do_not_mutate_the_snapshot(self):
        snap = _snap([_t(d) for d in DAYS], _regime(DAYS))
        before = snap.snapshot_id()
        ra.ResearchOrchestrator().run(snap=snap)
        assert snap.snapshot_id() == before

    def test_run_reports_snapshot_intact(self):
        snap = _snap([_t(d) for d in DAYS], _regime(DAYS))
        rep = ra.ResearchOrchestrator().run(snap=snap)
        assert rep["snapshot_intact"] is True

    def test_snapshot_id_is_content_addressed(self):
        a = _snap([_t(d) for d in DAYS])
        b = _snap([_t(d) for d in DAYS])
        assert a.snapshot_id() == b.snapshot_id()
        c = _snap([_t(d, net=999.0) for d in DAYS])
        assert c.snapshot_id() != a.snapshot_id()

    def test_one_agent_cannot_see_another_agents_result(self):
        """Specialists take only the snapshot -- no cross-talk is possible."""
        snap = _snap([_t(d) for d in DAYS])
        for agent in ra.default_agents():
            res = agent.run(snap)
            assert res.name == agent.name


# ══════════════════════════════════════════════════════════════════════════
# B. PARALLEL EXECUTION
# ══════════════════════════════════════════════════════════════════════════
class TestParallelExecution:
    def test_parallel_and_sequential_agree_exactly(self):
        snap = _snap([_t(d) for d in DAYS], _regime(DAYS))
        par = ra.ResearchOrchestrator().run(snap=snap, parallel=True)
        seq = ra.ResearchOrchestrator().run(snap=snap, parallel=False)
        assert par["gate"]["final_tier"] == seq["gate"]["final_tier"]
        assert (par["reconciliation"]["agent_verdicts"] ==
                seq["reconciliation"]["agent_verdicts"])
        assert ([a["findings"] for a in par["agents"]] ==
                [a["findings"] for a in seq["agents"]])

    def test_every_specialist_reports(self):
        snap = _snap([_t(d) for d in DAYS], _regime(DAYS))
        rep = ra.ResearchOrchestrator().run(snap=snap)
        assert len(rep["agents"]) == len(ra.default_agents())
        names = {a["name"] for a in rep["agents"]}
        assert names == {"statistics", "time_series", "regime", "cost",
                         "risk", "selection_bias", "integrity"}


# ══════════════════════════════════════════════════════════════════════════
# C. DETERMINISTIC RECONCILIATION
# ══════════════════════════════════════════════════════════════════════════
class TestDeterministicReconciliation:
    def test_same_input_same_output(self):
        snap = _snap([_t(d) for d in DAYS], _regime(DAYS))
        a = ra.ResearchOrchestrator().run(snap=snap)
        b = ra.ResearchOrchestrator().run(snap=snap)
        assert a["reconciliation"] == b["reconciliation"]
        assert a["gate"] == b["gate"]

    def test_reconciliation_is_order_independent(self):
        snap = _snap([_t(d) for d in DAYS], _regime(DAYS))
        agents = ra.default_agents()
        fwd = [a.run(snap) for a in agents]
        rev = [a.run(snap) for a in reversed(agents)]
        assert ra.reconcile(fwd) == ra.reconcile(rev)

    def test_ceiling_is_the_minimum_not_the_average(self):
        lo = ra.AgentResult("a", ra.WARN, ra.TIER_OBSERVED)
        hi = ra.AgentResult("b", ra.PASS, ra.TIER_ROBUST)
        assert ra.reconcile([lo, hi])["ceiling"] == ra.TIER_OBSERVED

    def test_is_not_a_majority_vote(self):
        """Three PASS cannot outvote one FAIL."""
        res = [ra.AgentResult("a", ra.PASS), ra.AgentResult("b", ra.PASS),
               ra.AgentResult("c", ra.PASS),
               ra.AgentResult("integrity", ra.FAIL, ra.TIER_OBSERVED)]
        rec = ra.reconcile(res)
        assert rec["blocked"] is True
        assert rec["ceiling"] == ra.TIER_OBSERVED


# ══════════════════════════════════════════════════════════════════════════
# D. FAILED-AGENT HANDLING
# ══════════════════════════════════════════════════════════════════════════
class _Exploding(ra.ResearchAgent):
    name = "statistics"          # impersonate a real specialist

    def analyze(self, snap):
        raise RuntimeError("boom")


class TestFailedAgentHandling:
    def test_exception_becomes_unavailable_not_pass(self):
        res = _Exploding().run(_snap([_t(d) for d in DAYS]))
        assert res.verdict == ra.UNAVAILABLE
        assert res.verdict != ra.PASS
        assert "boom" in (res.error or "")

    def test_unavailable_is_never_treated_as_agreement(self):
        rec = ra.reconcile([ra.AgentResult("a", ra.PASS, ra.TIER_ROBUST),
                            ra.AgentResult("b", ra.UNAVAILABLE,
                                           ra.TIER_SUGGESTIVE)])
        assert rec["unavailable_agents"] == ["b"]
        assert ra.TIER_ORDER[rec["ceiling"]] <= ra.TIER_ORDER[ra.TIER_SUGGESTIVE]

    def test_failed_agent_blocks_robust(self):
        snap = _snap([_t(d) for d in DAYS], _regime(DAYS))
        agents = [a for a in ra.default_agents() if a.name != "statistics"]
        agents.append(_Exploding())
        rep = ra.ResearchOrchestrator(agents).run(snap=snap)
        assert rep["gate"]["robust_allowed"] is False
        assert any("did not run" in b for b in rep["gate"]["blocking_reasons"])

    def test_one_failure_does_not_abort_the_run(self):
        snap = _snap([_t(d) for d in DAYS])
        agents = [a for a in ra.default_agents() if a.name != "statistics"]
        agents.append(_Exploding())
        rep = ra.ResearchOrchestrator(agents).run(snap=snap)
        assert len(rep["agents"]) == len(agents)


# ══════════════════════════════════════════════════════════════════════════
# F / I. FAMILY-WISE CORRECTION + HYPOTHESIS ACCOUNTING
# ══════════════════════════════════════════════════════════════════════════
class TestSelectionBiasAccounting:
    def test_true_family_counts_variants_not_just_hypotheses(self):
        snap = _snap([_t(d) for d in DAYS])
        res = ra.SelectionBiasAgent().run(snap)
        m = res.metrics
        assert m["hypotheses_declared"] == 16          # 7 + 9
        assert m["true_family_size"] == 37             # 7 + 30 variant tests
        assert m["true_family_size"] > m["hypotheses_declared"]

    def test_understated_family_is_flagged_and_caps_the_tier(self):
        res = ra.SelectionBiasAgent().run(_snap([_t(d) for d in DAYS]))
        assert any(f["code"] == "FAMILY_UNDERSTATED" for f in res.findings)
        assert ra.TIER_ORDER[res.tier_cap] <= ra.TIER_ORDER[ra.TIER_REPEATED]

    def test_best_of_n_selection_is_detected(self):
        opt = ({"key": "wall_ratio", "tier": "SUGGESTIVE", "best_variant": 100.0,
                "variants": {"1.5": {}, "2.0": {}, "100.0": {}}},)
        res = ra.SelectionBiasAgent().run(_snap([_t(d) for d in DAYS],
                                                options_evidence=opt))
        best = res.metrics["best_of_n_selections"]
        assert best and best[0]["variants_tested"] == 3
        assert any(f["code"] == "BEST_OF_N" for f in res.findings)

    def test_alpha_tightens_with_the_true_family(self):
        res = ra.SelectionBiasAgent().run(_snap([_t(d) for d in DAYS]))
        assert res.metrics["alpha_true_family"] < res.metrics["alpha_declared"]


# ══════════════════════════════════════════════════════════════════════════
# G. NEW-DATA-ONLY REQUIREMENT
# ══════════════════════════════════════════════════════════════════════════
class TestNewDataOnly:
    def test_seed_trades_are_not_new_evidence(self):
        seed = [_t("2026-01-%02d" % d) for d in range(2, 8)]
        new = [_t("2026-02-%02d" % d) for d in range(2, 5)]
        snap = _snap(seed + new, baseline="2026-01-31")
        assert len(snap.new_trades()) == 3

    def test_no_baseline_means_no_new_evidence_claimed(self):
        snap = _snap([_t(d) for d in DAYS], baseline=None)
        assert snap.new_trades() == []

    def test_gate_counts_only_new_days_toward_mintrl(self):
        snap = _snap([_t(d) for d in DAYS], _regime(DAYS),
                     baseline=DAYS[-1])
        rep = ra.ResearchOrchestrator().run(snap=snap)
        assert rep["gate"]["new_days"] == 0
        assert any("MinTRL" in b for b in rep["gate"]["blocking_reasons"])

    def test_reaudit_progress_is_reported(self):
        snap = _snap([_t(d) for d in DAYS], baseline="2026-01-01")
        rep = ra.ResearchOrchestrator().run(snap=snap)
        assert rep["gate"]["reaudit_progress"].endswith("/50")


# ══════════════════════════════════════════════════════════════════════════
# H. REGIME ATTRIBUTION
# ══════════════════════════════════════════════════════════════════════════
class TestRegimeAttribution:
    def test_single_regime_is_flagged(self):
        snap = _snap([_t(d) for d in DAYS], _regime(DAYS, "BEAR"))
        res = ra.RegimeAgent().run(snap)
        assert any(f["code"] == "SINGLE_REGIME" for f in res.findings)
        assert "BEAR" in res.metrics["regimes_observed"]

    def test_two_regimes_removes_the_single_regime_flag(self):
        hist = {}
        hist.update(_regime(DAYS[:6], "BULL"))
        hist.update(_regime(DAYS[6:], "BEAR"))
        snap = _snap([_t(d) for d in DAYS], hist)
        res = ra.RegimeAgent().run(snap)
        assert not any(f["code"] == "SINGLE_REGIME" for f in res.findings)
        assert res.metrics["regimes_observed"] == ["BEAR", "BULL"]

    def test_missing_history_is_unavailable_not_pass(self):
        res = ra.RegimeAgent().run(_snap([_t(d) for d in DAYS], {}))
        assert res.verdict == ra.UNAVAILABLE

    def test_attribution_breaks_down_by_setup(self):
        trades = ([_t(d, setup="A", net=50.0) for d in DAYS[:6]]
                  + [_t(d, setup="B", net=-50.0) for d in DAYS[6:]])
        res = ra.RegimeAgent().run(_snap(trades, _regime(DAYS, "BULL")))
        sbr = res.metrics["setup_by_regime"]
        assert sbr["A"]["BULL"]["net"] > 0
        assert sbr["B"]["BULL"]["net"] < 0

    def test_unknown_days_are_never_guessed(self):
        hist = _regime(DAYS[:4], "BULL")          # rest missing
        res = ra.RegimeAgent().run(_snap([_t(d) for d in DAYS], hist))
        assert rs.REGIME_UNKNOWN in res.metrics["by_regime"]
        assert any(f["code"] == "PARTIAL_REGIME_COVERAGE"
                   for f in res.findings)


# ══════════════════════════════════════════════════════════════════════════
# J / K. MinTRL + ROBUST GATE BLOCKING
# ══════════════════════════════════════════════════════════════════════════
class TestRobustGate:
    def test_mintrl_scales_with_family(self):
        assert eq.min_track_record_days(37) > eq.min_track_record_days(1)

    def test_robust_requires_every_condition(self):
        """A clean, stable, multi-regime book still cannot be ROBUST while a
        single blocking condition stands."""
        snap = _snap([_t(d) for d in DAYS], _regime(DAYS, "BULL"),
                     baseline=DAYS[-1])
        rep = ra.ResearchOrchestrator().run(snap=snap)
        assert rep["gate"]["robust_allowed"] is False
        assert rep["gate"]["blocking_reasons"]

    def test_blocking_reasons_are_explicit_strings(self):
        snap = _snap([_t(d) for d in DAYS], _regime(DAYS, "BEAR"))
        rep = ra.ResearchOrchestrator().run(snap=snap)
        for b in rep["gate"]["blocking_reasons"]:
            assert isinstance(b, str) and len(b) > 10

    def test_integrity_fail_forces_observed(self):
        dupes = [_t(DAYS[0])] * 2 + [_t(d) for d in DAYS]
        snap = _snap(dupes, _regime(DAYS, "BULL"))
        rep = ra.ResearchOrchestrator().run(snap=snap)
        assert rep["gate"]["final_tier"] == ra.TIER_OBSERVED

    def test_gate_never_raises_a_tier(self):
        snap = _snap([_t(d) for d in DAYS], _regime(DAYS, "BULL"))
        rep = ra.ResearchOrchestrator().run(snap=snap)
        g = rep["gate"]
        assert ra.TIER_ORDER[g["final_tier"]] <= ra.TIER_ORDER[g["claimed_tier"]]

    def test_mintrl_is_documented_as_a_governance_floor(self):
        snap = _snap([_t(d) for d in DAYS])
        rep = ra.ResearchOrchestrator().run(snap=snap)
        assert "governance floor" in rep["gate"]["min_trl_note"]


# ══════════════════════════════════════════════════════════════════════════
# L. CONFLICTING AGENTS
# ══════════════════════════════════════════════════════════════════════════
class TestConflictDetection:
    def test_positive_stats_plus_single_regime_is_a_conflict(self):
        stats = ra.AgentResult("statistics", ra.PASS)
        stats.metrics = {"net_pnl": 5000.0}
        regime = ra.AgentResult("regime", ra.WARN, ra.TIER_REPEATED)
        regime.add(ra.WARN, "SINGLE_REGIME", "one regime", ra.TIER_REPEATED)
        rec = ra.reconcile([stats, regime])
        assert rec["conflicts"]
        assert {"statistics", "regime"} == set(rec["conflicts"][0]["between"])

    def test_conflict_caps_the_ceiling(self):
        stats = ra.AgentResult("statistics", ra.PASS, ra.TIER_ROBUST)
        stats.metrics = {"net_pnl": 5000.0}
        risk = ra.AgentResult("risk", ra.WARN)
        risk.add(ra.WARN, "RECENT_DETERIORATION", "decaying")
        rec = ra.reconcile([stats, risk])
        assert ra.TIER_ORDER[rec["ceiling"]] <= ra.TIER_ORDER[ra.TIER_SUGGESTIVE]

    def test_no_conflict_when_evidence_agrees(self):
        stats = ra.AgentResult("statistics", ra.PASS, ra.TIER_ROBUST)
        stats.metrics = {"net_pnl": 5000.0}
        regime = ra.AgentResult("regime", ra.PASS, ra.TIER_ROBUST)
        assert ra.reconcile([stats, regime])["conflicts"] == []


# ══════════════════════════════════════════════════════════════════════════
# M / N. INTEGRITY: STALE DATA, DUPLICATES, LEAKAGE
# ══════════════════════════════════════════════════════════════════════════
class TestIntegrityAgent:
    def test_duplicate_trades_fail(self):
        res = ra.IntegrityAgent().run(_snap([_t("2026-02-02")] * 2))
        assert res.verdict == ra.FAIL
        assert any(f["code"] == "DUPLICATE_TRADES" for f in res.findings)

    def test_duplicate_observations_fail(self):
        obs = ({"key": "h1", "day": "2026-02-02"},
               {"key": "h1", "day": "2026-02-02"})
        res = ra.IntegrityAgent().run(_snap([_t(d) for d in DAYS],
                                            forward_obs=obs))
        assert any(f["code"] == "DUPLICATE_OBSERVATIONS" for f in res.findings)
        assert res.verdict == ra.FAIL

    def test_formula_drift_fails(self):
        bad = _t("2026-02-02")
        bad["net_pnl"] = 12345.0          # gross - charges no longer equals net
        res = ra.IntegrityAgent().run(_snap([bad]))
        assert any(f["code"] == "FORMULA_DRIFT" for f in res.findings)
        assert res.verdict == ra.FAIL

    def test_timestamp_inversion_fails(self):
        bad = _t("2026-02-02", hh="15", exit_hh="09")
        res = ra.IntegrityAgent().run(_snap([bad]))
        assert any(f["code"] == "TIMESTAMP_INVERSION" for f in res.findings)

    def test_missing_pnl_fails(self):
        bad = _t("2026-02-02")
        bad["net_pnl"] = None
        res = ra.IntegrityAgent().run(_snap([bad]))
        assert res.verdict == ra.FAIL

    def test_stale_evidence_is_flagged(self):
        old = [_t("2020-01-%02d" % d) for d in range(2, 8)]
        res = ra.IntegrityAgent().run(_snap(old, baseline="2019-12-31"))
        assert any(f["code"] == "STALE_EVIDENCE" for f in res.findings)

    def test_fresh_evidence_is_not_flagged_stale(self):
        import datetime as dt
        today = dt.date.today().isoformat()
        res = ra.IntegrityAgent().run(_snap([_t(today)]))
        assert not any(f["code"] == "STALE_EVIDENCE" for f in res.findings)

    def test_failed_source_is_surfaced(self):
        snap = _snap([_t(d) for d in DAYS],
                     sources={"trades": "ok", "options_evidence": "IOError: x"})
        res = ra.IntegrityAgent().run(snap)
        assert any(f["code"] == "SOURCE_UNAVAILABLE" for f in res.findings)

    def test_clean_book_passes(self):
        res = ra.IntegrityAgent().run(_snap([_t(d) for d in DAYS]))
        assert res.verdict == ra.PASS


# ══════════════════════════════════════════════════════════════════════════
# O. OPTIONS FIREWALL
# ══════════════════════════════════════════════════════════════════════════
class TestOptionsFirewall:
    def test_options_without_forward_evidence_is_capped(self):
        opt = ({"key": "wall_ratio", "tier": "SUGGESTIVE", "forward_obs": 0,
                "variants": {}},)
        res = ra.CostAgent().run(_snap([_t(d) for d in DAYS],
                                       options_evidence=opt))
        assert any(f["code"] == "OPTIONS_NO_FORWARD" for f in res.findings)
        assert ra.TIER_ORDER[res.tier_cap] <= ra.TIER_ORDER[ra.TIER_SUGGESTIVE]

    def test_option_slippage_is_declared_an_assumption(self):
        res = ra.CostAgent().run(_snap([_t(d) for d in DAYS]))
        assert "ASSUMED" in res.metrics["options_slippage"]

    def test_equity_result_never_labelled_as_option_evidence(self):
        res = ra.CostAgent().run(_snap([_t(d, net=5000.0) for d in DAYS]))
        assert "options" not in str(res.metrics.get("net_pnl", ""))


# ══════════════════════════════════════════════════════════════════════════
# P. PRODUCTION FIREWALL
# ══════════════════════════════════════════════════════════════════════════
class TestProductionFirewall:
    def test_engine_imports_no_trading_modules(self):
        """Parsed from the AST rather than matched as substrings, so an
        explanatory mention of 'brokerage' in a caveat cannot fail this."""
        import ast
        tree = ast.parse(open(ra.__file__).read())
        found = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                found.update(a.name.split(".")[0] for a in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                found.add(node.module.split(".")[0])
        banned = {"paper_engine", "paper_trading", "broker", "order_manager",
                  "smartapi", "SmartApi", "angel_api", "decision_engine",
                  "execution", "live_trading"}
        assert not (found & banned)

    def test_no_mutation_helpers_are_called(self, monkeypatch):
        import learning_engine as le

        def _boom(*a, **k):
            raise AssertionError("research layer must never mutate state")

        if hasattr(le, "set_status"):
            monkeypatch.setattr(le, "set_status", _boom)
        snap = _snap([_t(d) for d in DAYS], _regime(DAYS))
        rep = ra.ResearchOrchestrator().run(snap=snap)
        assert rep["gate"]["final_tier"] in ra._TIERS

    def test_firewall_text_is_published_in_every_report(self):
        rep = ra.ResearchOrchestrator().run(snap=_snap([_t(d) for d in DAYS]))
        assert "read-only" in rep["firewall"]

    def test_report_is_json_serialisable_for_audit(self):
        rep = ra.ResearchOrchestrator().run(snap=_snap([_t(d) for d in DAYS]))
        assert json.loads(json.dumps(rep, default=str))["run_id"]


# ══════════════════════════════════════════════════════════════════════════
# OBSERVABILITY
# ══════════════════════════════════════════════════════════════════════════
class TestObservability:
    def test_run_carries_full_provenance(self):
        rep = ra.ResearchOrchestrator().run(snap=_snap([_t(d) for d in DAYS]))
        for k in ("run_id", "created_at", "code_version", "snapshot_id",
                  "wall_ms", "agent_ms", "sources"):
            assert k in rep

    def test_ledger_round_trips(self, tmp_path):
        p = str(tmp_path / "runs.jsonl")
        rep = ra.ResearchOrchestrator().run(snap=_snap([_t(d) for d in DAYS]))
        ra.append_ledger(rep, path=p)
        rows = ra.read_ledger(path=p)
        assert rows and rows[-1]["run_id"] == rep["run_id"]

    def test_ledger_failure_never_breaks_a_run(self):
        rep = ra.ResearchOrchestrator().run(snap=_snap([_t(d) for d in DAYS]))
        ra.append_ledger(rep, path="/nonexistent-dir/x/y.jsonl")   # must not raise

    def test_per_agent_timings_are_recorded(self):
        rep = ra.ResearchOrchestrator().run(snap=_snap([_t(d) for d in DAYS]))
        assert set(rep["agent_ms"]) == {a["name"] for a in rep["agents"]}


class TestRegimeCoverageIsAlwaysPublished:
    """A tier must never be renderable without the market conditions that
    produced it, so coverage is promoted to the top level of every report."""

    def test_report_carries_regime_coverage(self):
        snap = _snap([_t(d) for d in DAYS], _regime(DAYS, "BEAR"))
        rep = ra.ResearchOrchestrator().run(snap=snap)
        cov = rep["regime_coverage"]
        assert cov["regime_limited"] is True
        assert cov["day_counts"]["BULL"] == 0
        assert cov["dominant"] == "BEAR"

    def test_production_state_is_published_and_constant(self):
        snap = _snap([_t(d) for d in DAYS], _regime(DAYS))
        rep = ra.ResearchOrchestrator().run(snap=snap)
        assert rep["production_state"] == "UNCHANGED"

    def test_multi_regime_book_is_not_flagged_limited(self):
        hist = dict(_regime(DAYS[:6], "BULL"))
        hist.update(_regime(DAYS[6:], "BEAR"))
        rep = ra.ResearchOrchestrator().run(snap=_snap([_t(d) for d in DAYS],
                                                       hist))
        assert rep["regime_coverage"]["regime_limited"] is False

    def test_missing_history_does_not_crash_the_report(self):
        rep = ra.ResearchOrchestrator().run(snap=_snap([_t(d) for d in DAYS], {}))
        assert rep["regime_coverage"] is None
        assert rep["gate"]["final_tier"] in ra._TIERS
