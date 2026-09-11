"""tests/test_multibagger_overlay_experiment.py

Tests for the READ-ONLY multibagger overlay shadow experiment.

The experiment's whole purpose is to test third-party thresholds WITHOUT
letting them affect production, so most of these tests are governance tests:
they assert the experiment stays advisory, keeps missing data separate from
rejection, and never promotes a hypothesis into a fact.
"""
import ast
import os

import pytest

import multibagger_overlay_experiment as ox
import outcome_store as store


HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MODULE = os.path.join(HERE, "multibagger_overlay_experiment.py")

# Live cohorts this experiment must never disturb.
LIVE_COHORTS = {"control", "morning_engine", "radar_top10", "radar_selection_v2"}


def _good_fundamentals():
    return {"roe_effective": 22.0, "roce": 18.0, "debt_to_equity_ratio": 0.3,
            "revenue_cagr_3y": 24.0, "profit_cagr_3y": 19.0}


def _good_fundamentals_without_cagr():
    """Excellent quality metrics but no multi-year history -- the symbol's own
    data is missing, so the fundamental arm must exclude it as
    insufficient_data rather than admit it on ROE/ROCE/leverage alone."""
    return {"roe_effective": 22.0, "roce": 18.0, "debt_to_equity_ratio": 0.3}


_UNCOMPUTABLE_PROBE = (
    ox.ThresholdHypothesis(
        key="probe_metric", field="probe_metric", op=">=", value=1.0,
        source="test", rationale="synthetic gate used to prove the "
        "uncomputable-threshold machinery still works",
        computable=False,
        unavailable_reason="synthetic: this repo does not compute probe_metric"),
)


def _good_trend():
    return {"price_over_sma50_pct": 5.0, "price_over_sma150_pct": 8.0,
            "price_over_sma200_pct": 12.0, "sma150_over_sma200_pct": 4.0,
            "sma50_over_sma150_pct": 3.0, "sma200_slope_pct": 2.0,
            "pct_above_52w_low": 60.0, "pct_below_52w_high": 8.0,
            "rs_percentile": 85.0}


# ── governance / firewall ──────────────────────────────────────────────────
class TestAdvisoryFirewall:
    def test_declares_itself_advisory_with_no_production_effect(self):
        assert ox.ADVISORY_ONLY is True
        assert ox.PRODUCTION_EFFECT == "NONE"

    def test_does_not_import_any_production_decision_module(self):
        """AST-parsed, not substring-matched: the experiment must not reach into
        the live decision path. (Substring matching is unsafe here -- e.g.
        'multibagger_overlay_experiment' itself contains 'multibagger'.)"""
        banned = {"decision_engine", "intraday_entry", "broker", "broker_auth",
                  "intraday_paper_engine", "config", "entry_report",
                  "intraday_weights", "exit_signals", "automate"}
        with open(MODULE, "r", encoding="utf-8") as fh:
            tree = ast.parse(fh.read())
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.update(a.name.split(".")[0] for a in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module.split(".")[0])
        assert not (imported & banned), "experiment imports production: %s" % (
            imported & banned)

    def test_exposes_no_apply_or_execution_entry_point(self):
        for banned in ("apply", "apply_overlay", "execute", "place_order",
                       "set_universe", "write_config", "promote"):
            assert not hasattr(ox, banned)

    def test_recording_is_dry_run_by_default(self):
        """A stray call must not be able to write into the live outcome DB."""
        verdicts = {"AAA": ox.assign_arms("AAA", fundamentals=_good_fundamentals(),
                                          trend=_good_trend())}
        out = ox.record_arm_snapshots(snapshot_date="2026-09-08",
                                      verdicts_by_symbol=verdicts)
        assert out["dry_run"] is True
        assert "inserted" not in out

    def test_arm_cohorts_never_collide_with_live_cohorts(self):
        assert not (set(ox.ARMS) & LIVE_COHORTS)

    def test_live_cohorts_are_untouched_by_a_dry_run(self):
        before = _cohort_counts()
        ox.record_arm_snapshots(
            snapshot_date="2026-09-08",
            verdicts_by_symbol={"ZZZ": ox.assign_arms(
                "ZZZ", fundamentals=_good_fundamentals(), trend=_good_trend())})
        assert _cohort_counts() == before


def _cohort_counts():
    try:
        with store.connect() as c:
            return dict(c.execute(
                "SELECT cohort, COUNT(*) FROM snapshots GROUP BY cohort"))
    except Exception:                                          # noqa: BLE001
        return {}


# ── thresholds are hypotheses, never facts ─────────────────────────────────
class TestThresholdsAreHypotheses:
    def test_no_threshold_is_ever_marked_validated(self):
        assert all(not h["validated"] for h in ox.unvalidated_hypotheses())

    def test_validated_cannot_be_set_to_true(self):
        """`validated` is a read-only property, so no caller can flip it."""
        h = ox.FUNDAMENTAL_HYPOTHESES[0]
        with pytest.raises(AttributeError):
            h.validated = True

    def test_hypotheses_are_immutable(self):
        h = ox.FUNDAMENTAL_HYPOTHESES[0]
        with pytest.raises(Exception):
            h.value = 0.0

    def test_every_threshold_carries_provenance(self):
        for h in ox.unvalidated_hypotheses():
            assert h["source"], "threshold %s has no source" % h["key"]
            assert h["rationale"]

    def test_uncomputable_thresholds_are_named_with_a_reason(self):
        """Whatever is uncomputable must say why. As of 2026-09-10 nothing is:
        the 3-year CAGRs became computable once `fetch._compute_growth_cagr`
        landed. The invariant is asserted generically so it keeps holding if a
        future uncomputable gate is added."""
        for h in ox.uncomputable_hypotheses():
            assert h["unavailable_reason"], \
                "uncomputable threshold %s has no reason" % h["key"]

    def test_cagr_gates_are_now_computable(self):
        """Regression guard for the unblocking of arm B: these two gates were
        uncomputable until real multi-year statements were wired in."""
        by_key = {h.key: h for h in ox.FUNDAMENTAL_HYPOTHESES}
        assert by_key["revenue_cagr_3y"].computable is True
        assert by_key["profit_cagr_3y"].computable is True
        assert {"revenue_cagr_3y", "profit_cagr_3y"}.isdisjoint(
            {h["key"] for h in ox.uncomputable_hypotheses()})

    def test_uncomputable_machinery_still_works(self):
        """The handling of an uncomputable gate must survive having no real
        instance, so a future one is still blocked rather than silently
        passed."""
        v = ox.apply_hypotheses("X", {"probe_metric": 99.0},
                                _UNCOMPUTABLE_PROBE, ox.ARM_B)
        assert not v.included
        assert v.insufficient_data is True

    def test_gemini_proposed_values_are_recorded_verbatim(self):
        by_key = {h.key: h for h in ox.FUNDAMENTAL_HYPOTHESES}
        assert by_key["roe"].value == 15.0
        assert by_key["roce"].value == 15.0
        assert by_key["debt_to_equity"].value == 0.54
        assert by_key["debt_to_equity"].op == "<="

    def test_leverage_gate_reads_the_ratio_not_the_percentage(self):
        """yfinance's raw `debtToEquity` is a PERCENTAGE (TITAN 195.0 = 1.95x),
        verified against the balance sheet. The 0.54 threshold is a ratio, so
        the gate must read `debt_to_equity_ratio`. Pointing it back at
        `debt_to_equity` would silently reject almost every symbol on a units
        error while looking like a genuine leverage rejection."""
        by_key = {h.key: h for h in ox.FUNDAMENTAL_HYPOTHESES}
        assert by_key["debt_to_equity"].field == "debt_to_equity_ratio"

    def test_percentage_scale_leverage_would_be_rejected(self):
        """A symbol whose true leverage passes (0.1052) must not be failed just
        because the percentage-scaled value (10.52) was supplied instead."""
        good = dict(_good_fundamentals(), debt_to_equity_ratio=0.1052)
        assert ox.apply_hypotheses("X", good, ox.FUNDAMENTAL_HYPOTHESES,
                                   ox.ARM_B).included is True
        # the same company expressed on the wrong scale must FAIL, not pass
        wrong = dict(_good_fundamentals(), debt_to_equity_ratio=10.52)
        v = ox.apply_hypotheses("X", wrong, ox.FUNDAMENTAL_HYPOTHESES, ox.ARM_B)
        assert not v.included
        assert "debt_to_equity" in v.failed_keys


# ── three-valued logic: UNKNOWN is not a pass ──────────────────────────────
class TestUnknownIsNotAPass:
    def test_missing_field_is_unknown_not_pass(self):
        v = ox.apply_hypotheses("X", {}, ox.FUNDAMENTAL_COMPUTABLE_SUBSET,
                                ox.ARM_B)
        assert not v.included
        assert v.unknown_count == len(ox.FUNDAMENTAL_COMPUTABLE_SUBSET)
        assert v.failed_keys == []

    def test_uncomputable_gate_blocks_even_perfect_fundamentals(self):
        """A symbol with excellent ROE/ROCE/leverage but no multi-year history
        is still excluded, because the CAGR gates read UNKNOWN for it. Quality
        metrics never stand in for missing compounding evidence."""
        v = ox.apply_hypotheses("X", _good_fundamentals_without_cagr(),
                                ox.FUNDAMENTAL_HYPOTHESES, ox.ARM_B)
        assert not v.included
        assert v.insufficient_data is True

    def test_strict_arm_admits_a_genuine_compounder(self):
        """The counterpart: once real CAGR data exists the full proposal can
        admit a symbol. Before 2026-09-10 this was impossible for everyone."""
        v = ox.apply_hypotheses("X", _good_fundamentals(),
                                ox.FUNDAMENTAL_HYPOTHESES, ox.ARM_B)
        assert v.included
        assert v.insufficient_data is False

    def test_missing_data_exclusion_is_distinguished_from_rejection(self):
        missing = ox.apply_hypotheses("X", {}, ox.FUNDAMENTAL_COMPUTABLE_SUBSET,
                                      ox.ARM_B)
        rejected = ox.apply_hypotheses(
            "Y", {"roe_effective": 1.0, "roce": 1.0,
                  "debt_to_equity_ratio": 9.0,
                  "revenue_cagr_3y": 1.0, "profit_cagr_3y": 1.0},
            ox.FUNDAMENTAL_COMPUTABLE_SUBSET, ox.ARM_B)
        assert missing.insufficient_data is True
        assert rejected.insufficient_data is False
        assert rejected.failed_keys

    def test_nan_and_garbage_are_unknown(self):
        for bad in (float("nan"), "n/a", None, object()):
            v = ox.apply_hypotheses("X", {"roe_effective": bad, "roce": 20.0,
                                          "debt_to_equity_ratio": 0.2,
                                          "revenue_cagr_3y": 20.0,
                                          "profit_cagr_3y": 20.0},
                                    ox.FUNDAMENTAL_COMPUTABLE_SUBSET, ox.ARM_B)
            assert not v.included
            assert "roe" not in v.failed_keys

    def test_rs_percentile_none_stays_none(self):
        """A symbol with no RS must not be ranked last -- that would invent a
        pessimistic value and silently reject it."""
        out = ox.rs_percentiles({"A": 1.2, "B": None, "C": 0.8})
        assert out["B"] is None
        assert out["C"] < out["A"]

    def test_rs_percentiles_on_empty_input(self):
        assert ox.rs_percentiles({"A": None}) == {"A": None}


# ── arm assignment ─────────────────────────────────────────────────────────
class TestArmAssignment:
    def test_baseline_arm_keeps_everything(self):
        arms = ox.assign_arms("X")
        assert arms[ox.ARM_A].included is True

    def test_baseline_keeps_a_symbol_all_overlays_reject(self):
        arms = ox.assign_arms("X", fundamentals={"roe_effective": 0.1,
                                                 "roce": 0.1,
                                                 "debt_to_equity_ratio": 5.0,
                                                 "revenue_cagr_3y": 0.1,
                                                 "profit_cagr_3y": 0.1},
                              trend={})
        assert arms[ox.ARM_A].included is True
        assert not arms[ox.ARM_B].included
        assert not arms[ox.ARM_C].included

    def test_arm_d_requires_arm_c(self):
        arms = ox.assign_arms("X", trend={}, vcp=None)
        assert not arms[ox.ARM_D].included
        assert "trend template not met" in arms[ox.ARM_D].reason

    def test_arm_d_without_vcp_evaluation_is_not_included(self):
        arms = ox.assign_arms("X", trend=_good_trend(), vcp=None)
        assert arms[ox.ARM_C].included is True
        assert not arms[ox.ARM_D].included
        assert "VCP not evaluated" in arms[ox.ARM_D].reason

    def test_arm_d_included_when_trend_and_vcp_pass(self):
        vcp = ox.OverlayVerdict("X", "vcp", True, [], "VCP detected")
        arms = ox.assign_arms("X", trend=_good_trend(), vcp=vcp)
        assert arms[ox.ARM_D].included is True

    def test_unknown_fundamental_mode_is_rejected(self):
        with pytest.raises(ValueError):
            ox.assign_arms("X", fundamental_mode="lenient")

    def test_mode_is_recorded_on_the_verdict(self):
        for mode in ("strict", "computable_subset"):
            arms = ox.assign_arms("X", fundamentals=_good_fundamentals(),
                                  fundamental_mode=mode)
            assert arms[ox.ARM_B].reason.startswith("[%s]" % mode)

    def test_degraded_subset_is_labelled_as_not_the_proposal(self):
        """The subset must never be mistaken for the proposal. Right now the
        two are identical, so the note must say exactly that instead of
        claiming a degradation that is not happening."""
        note = ox.fundamental_mode_note("computable_subset")
        if len(ox.FUNDAMENTAL_COMPUTABLE_SUBSET) == len(ox.FUNDAMENTAL_HYPOTHESES):
            assert "identical to strict" in note
            assert "DEGRADED" not in note
        else:
            assert "DEGRADED" in note and "NOT the proposed overlay" in note

    def test_strict_note_does_not_claim_a_block_that_is_over(self):
        note = ox.fundamental_mode_note("strict")
        assert "excludes everything" not in note
        assert "all are computable" in note


# ── coverage accounting ────────────────────────────────────────────────────
class TestCoverage:
    def test_separates_genuine_rejection_from_missing_data(self):
        verdicts = {
            "GOOD": ox.assign_arms("GOOD", fundamentals=_good_fundamentals(),
                                   trend=_good_trend(),
                                   fundamental_mode="computable_subset"),
            "BAD": ox.assign_arms("BAD", fundamentals={"roe_effective": 1.0, "roce": 1.0,
                                                       "debt_to_equity_ratio": 9.0,
                                                       "revenue_cagr_3y": 1.0,
                                                       "profit_cagr_3y": 1.0},
                                  trend=_good_trend(),
                                  fundamental_mode="computable_subset"),
            "NODATA": ox.assign_arms("NODATA", fundamentals={},
                                     trend=_good_trend(),
                                     fundamental_mode="computable_subset"),
        }
        cov = ox.coverage(verdicts)
        b = cov["arms"][ox.ARM_B]
        assert cov["universe"] == 3
        assert b["retained"] == 1
        assert b["excluded_genuine"] == 1
        assert b["excluded_insufficient_data"] == 1

    def test_baseline_coverage_is_always_total(self):
        verdicts = {s: ox.assign_arms(s) for s in ("A", "B", "C")}
        assert ox.coverage(verdicts)["arms"][ox.ARM_A]["coverage_pct"] == 100.0


# ── false negatives: the experiment's most important output ────────────────
class TestFalseNegatives:
    def test_counts_winners_the_overlay_discarded(self, tmp_path, monkeypatch):
        db = str(tmp_path / "fn.db")
        store.init_db(db)
        _seed(db, ox.ARM_A, {"W1": 150.0, "W2": 45.0, "L1": -20.0})
        _seed(db, ox.ARM_C, {"W2": 45.0})          # overlay dropped W1 and L1

        fn = ox.false_negatives(db, horizon_days=90, overlay_arm=ox.ARM_C)
        assert fn["baseline_n"] == 3 and fn["overlay_n"] == 1
        assert fn["dropped_n"] == 2
        t100 = fn["per_threshold"][100]
        assert t100["baseline_winners"] == 1
        assert t100["missed_by_overlay"] == 1       # discarded the only 100%+ name
        assert t100["miss_rate_pct"] == 100.0
        assert "W1" in t100["missed_symbols"]

    def test_perfect_overlay_misses_nothing(self, tmp_path):
        db = str(tmp_path / "fn2.db")
        store.init_db(db)
        _seed(db, ox.ARM_A, {"W1": 150.0, "L1": -20.0})
        _seed(db, ox.ARM_C, {"W1": 150.0})
        fn = ox.false_negatives(db, horizon_days=90, overlay_arm=ox.ARM_C)
        assert fn["per_threshold"][100]["missed_by_overlay"] == 0
        assert fn["per_threshold"][100]["miss_rate_pct"] == 0.0

    def test_reports_median_of_discarded_names(self, tmp_path):
        """An overlay that throws away better stocks than it keeps must be
        visible, even if its own hit rate looks good."""
        db = str(tmp_path / "fn3.db")
        store.init_db(db)
        _seed(db, ox.ARM_A, {"A": 200.0, "B": 180.0, "C": 5.0})
        _seed(db, ox.ARM_C, {"C": 5.0})
        fn = ox.false_negatives(db, horizon_days=90, overlay_arm=ox.ARM_C)
        assert fn["dropped_median_return"] == 190.0
        assert fn["kept_median_return"] == 5.0
        assert fn["dropped_median_return"] > fn["kept_median_return"]

    def test_no_baseline_winners_yields_none_rate(self, tmp_path):
        db = str(tmp_path / "fn4.db")
        store.init_db(db)
        _seed(db, ox.ARM_A, {"L1": -5.0})
        _seed(db, ox.ARM_C, {})
        fn = ox.false_negatives(db, horizon_days=90, overlay_arm=ox.ARM_C)
        assert fn["per_threshold"][100]["miss_rate_pct"] is None


def _seed(db, cohort, returns, horizon=90, snapshot_date="2026-01-01"):
    for sym, ret in returns.items():
        sid = store.insert_snapshot(db, snapshot_date=snapshot_date, symbol=sym,
                                    cohort=cohort, entry_price=100.0)
        store.upsert_outcome(db, snapshot_id=sid, horizon_days=horizon,
                             return_pct=ret, status="complete",
                             target_date="2026-04-01", as_of_date="2026-04-01")


def _seed_multi(db, cohort, series, snapshot_date="2026-01-01"):
    """series: {symbol: {horizon_days: return_pct}} — for time-to-outcome."""
    for sym, points in series.items():
        sid = store.insert_snapshot(db, snapshot_date=snapshot_date, symbol=sym,
                                    cohort=cohort, entry_price=100.0)
        for hz, ret in points.items():
            store.upsert_outcome(db, snapshot_id=sid, horizon_days=hz,
                                 return_pct=ret, status="complete",
                                 target_date="2026-04-01",
                                 as_of_date="2026-04-01")


# ── time to outcome ────────────────────────────────────────────────────────
class TestTimeToOutcome:
    def test_reports_earliest_horizon_that_cleared_the_threshold(self, tmp_path):
        db = str(tmp_path / "tto.db")
        store.init_db(db)
        # FAST clears +30% by day 30; SLOW only by day 180
        _seed_multi(db, ox.ARM_A, {
            "FAST": {30: 35.0, 90: 60.0, 180: 80.0},
            "SLOW": {30: 5.0, 90: 12.0, 180: 45.0},
        })
        t = ox.time_to_outcome(db, cohort=ox.ARM_A)["per_threshold"][30]
        assert t["n_hit"] == 2
        assert t["fastest_days"] == 30
        assert t["slowest_days"] == 180
        assert t["median_days_to_hit"] == 105.0

    def test_names_that_never_hit_are_counted_not_averaged(self, tmp_path):
        """A never-hitting name must not silently improve the median."""
        db = str(tmp_path / "tto2.db")
        store.init_db(db)
        _seed_multi(db, ox.ARM_A, {
            "HIT": {30: 40.0, 90: 40.0},
            "NEVER": {30: 1.0, 90: 2.0},
        })
        t = ox.time_to_outcome(db, cohort=ox.ARM_A)["per_threshold"][30]
        assert t["n_hit"] == 1
        assert t["never_hit"] == 1
        assert t["median_days_to_hit"] == 30

    def test_no_hits_yields_none(self, tmp_path):
        db = str(tmp_path / "tto3.db")
        store.init_db(db)
        _seed_multi(db, ox.ARM_A, {"L": {30: -5.0, 90: -8.0}})
        t = ox.time_to_outcome(db, cohort=ox.ARM_A)["per_threshold"][100]
        assert t["median_days_to_hit"] is None and t["never_hit"] == 1

    def test_covers_every_ladder_threshold(self, tmp_path):
        db = str(tmp_path / "tto4.db")
        store.init_db(db)
        _seed_multi(db, ox.ARM_A, {"X": {30: 350.0}})
        per = ox.time_to_outcome(db, cohort=ox.ARM_A)["per_threshold"]
        assert set(per) == set(ox.LADDER)
        assert per[300]["n_hit"] == 1


# ── universe coverage from the store ───────────────────────────────────────
class TestDbCoverage:
    def test_measures_realised_coverage_against_baseline(self, tmp_path):
        db = str(tmp_path / "cov.db")
        store.init_db(db)
        _seed(db, ox.ARM_A, {"A": 10.0, "B": 20.0, "C": 30.0, "D": 40.0})
        _seed(db, ox.ARM_C, {"A": 10.0})
        cov = ox.db_coverage(db, horizon_days=90)
        assert cov["baseline_n"] == 4
        assert cov["arms"][ox.ARM_C]["retained"] == 1
        assert cov["arms"][ox.ARM_C]["dropped_vs_baseline"] == 3
        assert cov["arms"][ox.ARM_C]["coverage_pct"] == 25.0

    def test_baseline_is_always_full_coverage(self, tmp_path):
        db = str(tmp_path / "cov2.db")
        store.init_db(db)
        _seed(db, ox.ARM_A, {"A": 1.0, "B": 2.0})
        cov = ox.db_coverage(db, horizon_days=90)
        assert cov["arms"][ox.ARM_A]["coverage_pct"] == 100.0

    def test_empty_baseline_is_none_not_a_crash(self, tmp_path):
        db = str(tmp_path / "cov3.db")
        store.init_db(db)
        assert ox.db_coverage(db, horizon_days=90)["arms"][ox.ARM_A][
            "coverage_pct"] is None


# ── every metric the brief asked for is actually surfaced ──────────────────
class TestRequestedMetricsArePresent:
    def test_hit_rates_are_scaled_from_fractions_not_printed_raw(self, tmp_path):
        """Regression: `outcome_report._rate` returns a FRACTION (0.75) while
        `return_pct` is already a percentage. Formatting a fraction with the
        percentage formatter under-reported every hit rate by 100x."""
        db = str(tmp_path / "units.db")
        store.init_db(db)
        # 3 of 4 names clear +30% -> the ladder must read 75.0%, not 0.8%
        _seed(db, ox.ARM_A, {"W1": 210.0, "W2": 130.0, "W3": 55.0, "L": -12.0})
        cmp = ox.compare_arms(db, horizon_days=90)
        assert cmp["arms"][ox.ARM_A]["rate_30"] == 0.75      # stored fraction
        assert "75.0%" in ox.format_comparison(cmp)          # displayed percent

    def test_rate_and_pct_formatters_are_not_interchangeable(self):
        assert ox._rate(0.75) == "75.0%"
        assert ox._pct(75.0) == "75.0%"
        assert ox._rate(None) == "n/a" and ox._pct(None) == "n/a"

    def test_all_requested_metrics_appear_in_the_report(self, tmp_path):
        db = str(tmp_path / "full.db")
        store.init_db(db)
        _seed_multi(db, ox.ARM_A, {"W": {30: 120.0, 90: 250.0},
                                   "L": {30: -5.0, 90: 45.0}})
        _seed_multi(db, ox.ARM_C, {"L": {30: -5.0, 90: 45.0}})
        text = ox.format_comparison(ox.compare_arms(db, horizon_days=90))
        for token in (">=30", ">=40", ">=50", ">=100", ">=200",
                      "median", "DD", "COVERAGE", "TIME TO OUTCOME",
                      "FALSE NEGATIVES"):
            assert token in text, "report is missing %r" % token

    def test_compare_arms_exposes_each_metric_family(self, tmp_path):
        db = str(tmp_path / "full2.db")
        store.init_db(db)
        _seed_multi(db, ox.ARM_A, {"W": {90: 120.0}})
        cmp = ox.compare_arms(db, horizon_days=90)
        for key in ("arms", "coverage", "time_to_outcome", "false_negatives"):
            assert key in cmp
        s = cmp["arms"][ox.ARM_A]
        for key in ("rate_30", "rate_40", "rate_50", "rate_100", "rate_200",
                    "median_return", "avg_max_drawdown", "worst_max_drawdown"):
            assert key in s


# ── trend feature math ─────────────────────────────────────────────────────
class TestTrendFeatures:
    def test_returns_empty_on_short_history(self):
        pd = pytest.importorskip("pandas")
        df = pd.DataFrame({"Close": range(50)})
        assert ox.trend_features(df) == {}

    def test_computes_expected_keys_on_an_uptrend(self):
        pd = pytest.importorskip("pandas")
        df = pd.DataFrame({"Close": [100 + i * 0.5 for i in range(300)]})
        f = ox.trend_features(df, rs_percentile=90.0)
        assert f["price_over_sma200_pct"] > 0
        assert f["sma150_over_sma200_pct"] > 0
        assert f["sma200_slope_pct"] > 0
        assert f["pct_below_52w_high"] == 0.0
        assert f["rs_percentile"] == 90.0

    def test_uptrend_passes_the_trend_template(self):
        pd = pytest.importorskip("pandas")
        df = pd.DataFrame({"Close": [100 + i * 0.5 for i in range(300)]})
        f = ox.trend_features(df, rs_percentile=90.0)
        assert ox.apply_hypotheses("X", f, ox.TREND_HYPOTHESES,
                                   ox.ARM_C).included is True

    def test_downtrend_fails_the_trend_template(self):
        pd = pytest.importorskip("pandas")
        df = pd.DataFrame({"Close": [300 - i * 0.5 for i in range(300)]})
        f = ox.trend_features(df, rs_percentile=10.0)
        v = ox.apply_hypotheses("X", f, ox.TREND_HYPOTHESES, ox.ARM_C)
        assert not v.included and v.failed_keys

    def test_no_division_by_zero_on_flat_series(self):
        pd = pytest.importorskip("pandas")
        df = pd.DataFrame({"Close": [100.0] * 300})
        f = ox.trend_features(df)
        assert f["pct_above_52w_low"] == 0.0


# ── comparison output ──────────────────────────────────────────────────────
class TestComparison:
    def test_compare_reports_shadow_only(self, tmp_path):
        db = str(tmp_path / "cmp.db")
        store.init_db(db)
        _seed(db, ox.ARM_A, {"W1": 150.0, "L1": -10.0})
        _seed(db, ox.ARM_C, {"W1": 150.0})
        cmp = ox.compare_arms(db, horizon_days=90)
        assert cmp["production_effect"] == "NONE"
        assert cmp["advisory_only"] is True
        assert "SHADOW_ONLY" in cmp["verdict"]
        assert cmp["thresholds_uncomputable"] == []

    def test_report_names_uncomputable_thresholds(self, tmp_path):
        """The report must name uncomputable gates when there are any, and must
        not fabricate the section when there are none."""
        db = str(tmp_path / "cmp2.db")
        store.init_db(db)
        _seed(db, ox.ARM_A, {"W1": 150.0})
        _seed(db, ox.ARM_C, {"W1": 150.0})
        cmp = ox.compare_arms(db, horizon_days=90)
        text = ox.format_comparison(cmp)
        if cmp["thresholds_uncomputable"]:
            assert "NOT COMPUTABLE" in text
            for key in cmp["thresholds_uncomputable"]:
                assert key in text
        else:
            assert "NOT COMPUTABLE" not in text
        assert "PRODUCTION : NONE" in text
        assert "HYPOTHESES" in text

    def test_report_renders_uncomputable_section_when_present(self, tmp_path):
        """Directly exercises the rendering branch that no longer has a real
        instance, so it cannot silently rot."""
        db = str(tmp_path / "cmp3.db")
        store.init_db(db)
        _seed(db, ox.ARM_A, {"W1": 150.0})
        cmp = ox.compare_arms(db, horizon_days=90)
        cmp["thresholds_uncomputable"] = ["probe_metric"]
        text = ox.format_comparison(cmp)
        assert "NOT COMPUTABLE" in text
        assert "probe_metric" in text

    def test_report_shows_false_negatives(self, tmp_path):
        db = str(tmp_path / "cmp3.db")
        store.init_db(db)
        _seed(db, ox.ARM_A, {"W1": 150.0, "W2": 120.0})
        _seed(db, ox.ARM_C, {"W1": 150.0})
        text = ox.format_comparison(ox.compare_arms(db, horizon_days=90))
        assert "FALSE NEGATIVES" in text

    def test_report_survives_empty_cohorts(self, tmp_path):
        db = str(tmp_path / "cmp4.db")
        store.init_db(db)
        text = ox.format_comparison(ox.compare_arms(db, horizon_days=90))
        assert "SHADOW EXPERIMENT" in text
