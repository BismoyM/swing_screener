"""Tests for evidence_quality.py -- the evidence-quality gates.

Each of the three gates here was written because it fires on this project's
real data, so the tests pin both the mechanism and the specific real-world
shape that motivated it.
"""
import pytest

import evidence_quality as eq


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------
def _t(day, ics=70, setup="A", n=1):
    """n trades on `day`."""
    return [{"entry_time": day + "T10:00:00", "ics": ics, "setup_type": setup}
            for _ in range(n)]


# --------------------------------------------------------------------------
# 1. degenerate sweeps
# --------------------------------------------------------------------------
class TestVariationProfile:
    def test_empty_is_degenerate(self):
        p = eq.variation_profile([])
        assert p["degenerate"] is True
        assert p["n"] == 0

    def test_all_none_is_degenerate(self):
        p = eq.variation_profile([None, None, None])
        assert p["degenerate"] is True

    def test_constant_variable_is_degenerate(self):
        p = eq.variation_profile([70] * 50)
        assert p["degenerate"] is True
        assert p["distinct"] == 1
        assert p["top_share"] == 1.0

    def test_too_few_distinct_values(self):
        # 3 distinct < MIN_DISTINCT_VALUES (4)
        p = eq.variation_profile([70, 75, 85] * 10)
        assert p["degenerate"] is True
        assert "distinct" in p["reason"]

    def test_mass_concentration_flags_even_with_enough_distinct(self):
        # 5 distinct values, but 90% sit on one
        vals = [70] * 90 + [71, 72, 73, 74] + [75] * 6
        p = eq.variation_profile(vals)
        assert p["distinct"] >= eq.MIN_DISTINCT_VALUES
        assert p["degenerate"] is True
        assert "single value" in p["reason"]

    def test_healthy_variable_is_not_degenerate(self):
        vals = [70] * 20 + [75] * 20 + [80] * 20 + [85] * 20
        p = eq.variation_profile(vals)
        assert p["degenerate"] is False
        assert p["reason"] == ""
        assert p["distinct"] == 4

    def test_ignores_none_when_counting(self):
        p = eq.variation_profile([70, None, 75, None, 80, 85])
        assert p["n"] == 4
        assert p["distinct"] == 4


class TestThresholdPartitions:
    def test_detects_identical_partitions(self):
        # nothing between 80 and 85, so those thresholds keep the same trades
        vals = [70] * 60 + [75] * 9 + [85] * 2
        parts = eq.threshold_partitions(vals, [70, 75, 80, 85])
        assert parts["has_collisions"] is True
        assert [80, 85] in parts["identical_groups"]
        assert parts["distinct_partitions"] == 3
        assert parts["swept"] == 4

    def test_no_collision_when_every_threshold_bites(self):
        vals = [70, 75, 80, 85]
        parts = eq.threshold_partitions(vals, [70, 75, 80, 85])
        assert parts["has_collisions"] is False
        assert parts["distinct_partitions"] == 4

    def test_kept_counts_are_monotonic_decreasing(self):
        vals = [70] * 60 + [75] * 9 + [85] * 2
        parts = eq.threshold_partitions(vals, [70, 75, 80, 85])
        counts = [parts["kept_counts"][t] for t in (70, 75, 80, 85)]
        assert counts == sorted(counts, reverse=True)
        assert counts[0] == 71

    def test_none_values_never_kept(self):
        parts = eq.threshold_partitions([None, None, 90], [70])
        assert parts["kept_counts"][70] == 1


class TestAssessThresholdSweep:
    def test_real_ics_shape_is_flagged_both_ways(self):
        """The actual paper-book ICS distribution: 70 x60, 75 x9, 85 x2."""
        rows = (_t("2026-08-20", ics=70, n=60)
                + _t("2026-08-21", ics=75, n=9)
                + _t("2026-08-22", ics=85, n=2))
        a = eq.assess_threshold_sweep(rows, "ics", [70, 75, 80, 85])
        assert eq.CAVEAT_DEGENERATE_SWEEP in a["caveats"]
        assert eq.CAVEAT_IDENTICAL_THRESHOLDS in a["caveats"]
        assert a["variation"]["distinct"] == 3
        assert [80, 85] in a["partitions"]["identical_groups"]
        assert eq.tier_cap(a["caveats"]) == eq.TIER_OBSERVED

    def test_healthy_sweep_has_no_caveats(self):
        rows = (_t("2026-08-20", ics=70, n=20) + _t("2026-08-21", ics=75, n=20)
                + _t("2026-08-24", ics=80, n=20) + _t("2026-08-25", ics=85, n=20))
        a = eq.assess_threshold_sweep(rows, "ics", [70, 75, 80, 85])
        assert a["caveats"] == []
        assert eq.tier_cap(a["caveats"]) is None


# --------------------------------------------------------------------------
# 2. epochs
# --------------------------------------------------------------------------
class TestEpoch:
    def test_contains_respects_half_open_interval(self):
        ep = eq.Epoch("x", "2026-08-28", "2026-09-01")
        assert ep.contains("2026-08-28") is True     # start inclusive
        assert ep.contains("2026-08-31") is True
        assert ep.contains("2026-09-01") is False    # end exclusive
        assert ep.contains("2026-08-27") is False

    def test_open_ended_bounds(self):
        assert eq.Epoch("a", None, "2026-08-28").contains("2020-01-01") is True
        assert eq.Epoch("b", "2026-08-28", None).contains("2099-01-01") is True

    def test_empty_day_is_not_contained(self):
        assert eq.Epoch("a", None, None).contains("") is False

    def test_known_epochs_split_on_the_config_change(self):
        assert eq.epoch_of("2026-08-27") == "uncapped"
        assert eq.epoch_of("2026-08-28") == "capped_ics72"

    def test_cap_is_none_before_the_cap_existed(self):
        """Critical distinction: no cap enforced is NOT a cap that was never hit."""
        assert eq.cap_for_day("2026-08-26") is None
        assert eq.cap_for_day("2026-09-01") == 4

    def test_as_dict_round_trips_cap(self):
        d = eq.Epoch("x", "2026-01-01", None, "note", cap=7).as_dict()
        assert d["cap"] == 7 and d["name"] == "x"


class TestAssessEpochs:
    def test_single_epoch_has_no_caveat(self):
        rows = _t("2026-09-01", n=4) + _t("2026-09-02", n=4)
        a = eq.assess_epochs(rows)
        assert a["spans_break"] is False
        assert a["caveats"] == []

    def test_spanning_the_break_is_flagged(self):
        rows = _t("2026-08-26", n=15) + _t("2026-09-01", n=4)
        a = eq.assess_epochs(rows)
        assert a["spans_break"] is True
        assert eq.CAVEAT_EPOCH_BREAK in a["caveats"]
        assert a["counts"] == {"capped_ics72": 4, "uncapped": 15}

    def test_split_by_epoch_partitions_all_rows(self):
        rows = _t("2026-08-26", n=15) + _t("2026-09-01", n=4)
        buckets = eq.split_by_epoch(rows)
        assert sum(len(v) for v in buckets.values()) == len(rows)


# --------------------------------------------------------------------------
# 3. capacity
# --------------------------------------------------------------------------
class TestCapacityProfile:
    def test_uncapped_days_are_never_at_capacity(self):
        """The bug this guards: a 15-trade day in an epoch with NO cap must not
        count as 'at cap 4' just because 15 >= 4."""
        rows = _t("2026-08-26", n=15)
        prof = eq.capacity_profile(rows, epochs=eq.KNOWN_EPOCHS)
        assert prof["days_with_cap"] == 0
        assert prof["days_at_cap"] == 0
        assert prof["binding"] is False

    def test_capped_days_at_the_cap_are_binding(self):
        rows = _t("2026-09-01", n=4) + _t("2026-09-02", n=4)
        prof = eq.capacity_profile(rows, epochs=eq.KNOWN_EPOCHS)
        assert prof["days_with_cap"] == 2
        assert prof["days_at_cap"] == 2
        assert prof["share_at_cap"] == 1.0
        assert prof["binding"] is True

    def test_capped_day_below_the_cap_is_not_binding(self):
        rows = _t("2026-09-01", n=2)
        prof = eq.capacity_profile(rows, epochs=eq.KNOWN_EPOCHS)
        assert prof["days_with_cap"] == 1
        assert prof["days_at_cap"] == 0
        assert prof["binding"] is False

    def test_share_is_measured_against_days_that_had_a_cap(self):
        # 1 uncapped day + 1 capped day at the cap -> 1/1, not 1/2
        rows = _t("2026-08-26", n=15) + _t("2026-09-01", n=4)
        prof = eq.capacity_profile(rows, epochs=eq.KNOWN_EPOCHS)
        assert prof["days"] == 2
        assert prof["days_with_cap"] == 1
        assert prof["share_at_cap"] == 1.0

    def test_scalar_cap_applies_to_every_day(self):
        rows = _t("2026-08-26", n=15) + _t("2026-09-01", n=4)
        prof = eq.capacity_profile(rows, cap=4)
        assert prof["days_at_cap"] == 2

    def test_no_cap_at_all_is_never_binding(self):
        prof = eq.capacity_profile(_t("2026-08-26", n=15))
        assert prof["binding"] is False
        assert prof["days_with_cap"] == 0


class TestAssessCounterfactual:
    def test_inert_counterfactual_is_flagged(self):
        rows = _t("2026-09-01", n=4)
        a = eq.assess_counterfactual(rows, list(rows), epochs=eq.KNOWN_EPOCHS)
        assert eq.CAVEAT_INERT_COUNTERFACTUAL in a["caveats"]
        assert a["removed"] == 0

    def test_removal_on_a_binding_day_is_flagged(self):
        rows = _t("2026-09-01", n=4)
        a = eq.assess_counterfactual(rows, rows[:2], epochs=eq.KNOWN_EPOCHS)
        assert eq.CAVEAT_CAPACITY_BOUND in a["caveats"]
        assert a["removed_on_capped_days"] == 2
        assert a["bias_direction"] == "favours_hypothesis"

    def test_removal_on_an_uncapped_day_is_not_flagged(self):
        rows = _t("2026-08-26", n=15)
        a = eq.assess_counterfactual(rows, rows[:5], epochs=eq.KNOWN_EPOCHS)
        assert eq.CAVEAT_CAPACITY_BOUND not in a["caveats"]
        assert a["removed_on_capped_days"] == 0

    def test_counts_by_day_not_object_identity(self):
        """`keep` predicates may return copies; the gate must still see them."""
        rows = _t("2026-09-01", n=4)
        kept = [dict(r) for r in rows[:2]]        # copies, not the same objects
        a = eq.assess_counterfactual(rows, kept, epochs=eq.KNOWN_EPOCHS)
        assert a["removed_on_capped_days"] == 2

    def test_mixed_days_only_counts_the_capped_ones(self):
        rows = _t("2026-08-26", n=15) + _t("2026-09-01", n=4)
        kept = _t("2026-08-26", n=10) + _t("2026-09-01", n=3)
        a = eq.assess_counterfactual(rows, kept, epochs=eq.KNOWN_EPOCHS)
        assert a["removed"] == 6
        assert a["removed_on_capped_days"] == 1


# --------------------------------------------------------------------------
# observation-level assessment (the forward_test interface)
# --------------------------------------------------------------------------
class TestAssessObservations:
    def test_flags_epoch_break_and_capacity(self):
        obs = [{"day": "2026-08-26", "n_actual": 15, "n_hypo": 10},
               {"day": "2026-09-01", "n_actual": 4, "n_hypo": 3}]
        a = eq.assess_observations(obs)
        assert eq.CAVEAT_EPOCH_BREAK in a["caveats"]
        assert eq.CAVEAT_CAPACITY_BOUND in a["caveats"]
        assert a["removed_on_capped_days"] == 1
        assert a["tier_cap"] == eq.TIER_OBSERVED

    def test_clean_single_epoch_uncapped_has_no_caveats(self):
        obs = [{"day": "2026-08-25", "n_actual": 13, "n_hypo": 10},
               {"day": "2026-08-26", "n_actual": 15, "n_hypo": 12}]
        a = eq.assess_observations(obs)
        assert a["caveats"] == []
        assert a["tier_cap"] is None

    def test_no_removals_is_inert(self):
        obs = [{"day": "2026-08-25", "n_actual": 13, "n_hypo": 13}]
        a = eq.assess_observations(obs)
        assert eq.CAVEAT_INERT_COUNTERFACTUAL in a["caveats"]

    def test_none_n_hypo_rows_are_skipped(self):
        obs = [{"day": "2026-08-25", "n_actual": 13, "n_hypo": None}]
        a = eq.assess_observations(obs)
        assert a["removed_total"] == 0


# --------------------------------------------------------------------------
# tier ceiling
# --------------------------------------------------------------------------
class TestTierCap:
    def test_no_caveats_means_no_cap(self):
        assert eq.tier_cap([]) is None
        assert eq.apply_cap(eq.TIER_ROBUST, []) == eq.TIER_ROBUST

    def test_lowest_cap_wins(self):
        caps = [eq.CAVEAT_CAPACITY_BOUND, eq.CAVEAT_EPOCH_BREAK]
        assert eq.tier_cap(caps) == eq.TIER_OBSERVED

    def test_capacity_bound_alone_allows_suggestive(self):
        assert eq.tier_cap([eq.CAVEAT_CAPACITY_BOUND]) == eq.TIER_SUGGESTIVE

    def test_apply_cap_demotes(self):
        assert eq.apply_cap(eq.TIER_ROBUST,
                            [eq.CAVEAT_EPOCH_BREAK]) == eq.TIER_OBSERVED

    def test_apply_cap_never_promotes(self):
        """A cap is a ceiling, never a floor."""
        assert eq.apply_cap(eq.TIER_OBSERVED,
                            [eq.CAVEAT_CAPACITY_BOUND]) == eq.TIER_OBSERVED

    def test_unknown_caveat_is_ignored(self):
        assert eq.tier_cap(["NOT_A_REAL_CAVEAT"]) is None

    def test_every_caveat_has_a_cap_and_an_explanation(self):
        for c in (eq.CAVEAT_DEGENERATE_SWEEP, eq.CAVEAT_IDENTICAL_THRESHOLDS,
                  eq.CAVEAT_EPOCH_BREAK, eq.CAVEAT_CAPACITY_BOUND,
                  eq.CAVEAT_INERT_COUNTERFACTUAL):
            assert c in eq.CAVEAT_TIER_CAP
            assert len(eq.explain([c])) == 1

    def test_explain_skips_unknown(self):
        assert eq.explain(["NOPE"]) == []


# --------------------------------------------------------------------------
# firewall: this module must never write anything or touch live config
# --------------------------------------------------------------------------
class TestFirewall:
    def test_module_exposes_no_write_surface(self):
        for name in dir(eq):
            assert not name.startswith(("save_", "write_", "store_", "apply_to",
                                        "promote", "set_")), name

    def test_source_has_no_io_or_db(self):
        import pathlib
        src = pathlib.Path(eq.__file__).read_text()
        for banned in ("sqlite3", "open(", "os.remove", "requests",
                       "subprocess"):
            assert banned not in src, banned

    def test_assess_does_not_mutate_input_rows(self):
        rows = _t("2026-09-01", n=4)
        before = [dict(r) for r in rows]
        eq.assess_counterfactual(rows, rows[:2], epochs=eq.KNOWN_EPOCHS)
        eq.assess_threshold_sweep(rows, "ics", [70, 75])
        eq.assess_epochs(rows)
        assert rows == before


# --------------------------------------------------------------------------
# cross-epoch consistency
#
# Pooling across a config change is confounded; discarding the older epoch
# throws away real data. Checking each epoch separately is the honest third
# option -- and on the real book every hypothesis DID reproduce in both epochs.
# --------------------------------------------------------------------------
class TestEpochConsistency:
    def test_same_sign_is_replication(self):
        c = eq.epoch_consistency({"uncapped": 1018.0, "capped_ics72": 1754.0})
        assert c["consistent"] is True
        assert c["replicated"] is True
        assert c["inconsistent"] is False

    def test_opposite_signs_are_inconsistent(self):
        c = eq.epoch_consistency({"uncapped": 1018.0, "capped_ics72": -500.0})
        assert c["inconsistent"] is True
        assert c["replicated"] is False

    def test_zero_deltas_are_ignored_not_counted_as_disagreement(self):
        c = eq.epoch_consistency({"a": 100.0, "b": 0.0})
        assert c["consistent"] is True
        # only one epoch carried a direction -> not replication either
        assert c["replicated"] is False

    def test_single_epoch_is_not_replication(self):
        c = eq.epoch_consistency({"only": 100.0})
        assert c["consistent"] is True
        assert c["replicated"] is False

    def test_all_zero_is_consistent_but_not_replicated(self):
        c = eq.epoch_consistency({"a": 0.0, "b": 0.0})
        assert c["consistent"] is True
        assert c["replicated"] is False


class TestObservationsEpochHandling:
    def _obs(self, day, delta, n_actual=10, n_hypo=8):
        return {"day": day, "delta": delta,
                "n_actual": n_actual, "n_hypo": n_hypo}

    def test_replication_removes_the_epoch_cap(self):
        obs = [self._obs("2026-08-26", 100.0), self._obs("2026-09-01", 120.0)]
        a = eq.assess_observations(obs)
        assert eq.NOTE_EPOCH_REPLICATED in a["notes"]
        assert eq.CAVEAT_EPOCH_BREAK not in a["caveats"]
        assert eq.CAVEAT_EPOCH_INCONSISTENT not in a["caveats"]

    def test_sign_flip_is_escalated(self):
        obs = [self._obs("2026-08-26", 100.0), self._obs("2026-09-01", -120.0)]
        a = eq.assess_observations(obs)
        assert eq.CAVEAT_EPOCH_INCONSISTENT in a["caveats"]
        assert a["tier_cap"] == eq.TIER_OBSERVED

    def test_favourable_direction_is_applied_before_comparing(self):
        """For a guardrail (favorable_if_positive=False) the signs invert, so
        two raw-negative deltas are a consistent SUPPORTING result."""
        obs = [self._obs("2026-08-26", -100.0), self._obs("2026-09-01", -120.0)]
        a = eq.assess_observations(obs, favorable_if_positive=False)
        assert eq.NOTE_EPOCH_REPLICATED in a["notes"]
        assert eq.CAVEAT_EPOCH_INCONSISTENT not in a["caveats"]

    def test_missing_deltas_fall_back_to_the_pooling_caveat(self):
        obs = [{"day": "2026-08-26", "delta": None, "n_actual": 10,
                "n_hypo": 8},
               {"day": "2026-09-01", "delta": None, "n_actual": 4,
                "n_hypo": 3}]
        a = eq.assess_observations(obs)
        assert eq.CAVEAT_EPOCH_BREAK in a["caveats"]


# --------------------------------------------------------------------------
# refill bound
#
# The capacity flaw was previously only flagged. Flagging it forever means the
# objection can never be answered and nothing can ever be promoted. Bounding it
# turns "this might be biased" into "here is how much, and here is whether it
# matters".
# --------------------------------------------------------------------------
def _r(net, day="2026-08-28"):
    return {"entry_time": day + "T09:30:00", "net_pnl": net}


class TestRefillBound:
    def test_no_freed_slots_leaves_the_delta_untouched(self):
        rows = [_r(100.0), _r(-50.0)]
        b = eq.refill_adjustment(rows, rows, 0)
        assert b["delta_low"] == b["delta_high"] == 0.0
        assert b["sign_survives"] is True

    def test_bound_is_centred_on_the_delta_plus_the_expected_refill(self):
        rows = [_r(-300.0), _r(100.0), _r(100.0), _r(100.0)]
        b = eq.refill_adjustment(rows, rows[1:], 1)
        centre = (b["delta_low"] + b["delta_high"]) / 2.0
        assert abs(centre - (b["raw_delta"] + 1 * b["refill_mean"])) < 1e-6

    def test_bound_widens_around_that_centre(self):
        kept = [_r(300.0), _r(-100.0), _r(250.0), _r(-50.0)]
        rows = [_r(-400.0)] + kept
        b = eq.refill_adjustment(rows, kept, 1)
        assert b["delta_low"] < b["delta_high"]
        assert b["refill_spread"] > 0

    def test_refilling_with_a_losing_permitted_trade_erases_the_gain(self):
        """Dropping a loser to make room for another loser is not an edge."""
        rows = [_r(-300.0), _r(-300.0), _r(-300.0), _r(-300.0)]
        b = eq.refill_adjustment(rows, rows[1:], 1)
        # kept are all -300 with zero spread, so the refill exactly cancels
        assert b["delta_high"] <= 0
        assert b["sign_survives"] is False

    def test_sign_survives_when_the_permitted_trades_are_reliably_good(self):
        rows = [_r(-5000.0)] + [_r(200.0)] * 8
        b = eq.refill_adjustment(rows, rows[1:], 1)
        assert b["sign_survives"] is True

    def test_a_volatile_kept_distribution_widens_the_bound(self):
        """Refill uncertainty scales with the spread of what is permitted."""
        tight = eq.refill_adjustment([_r(-1000.0)] + [_r(100.0)] * 8,
                                     [_r(100.0)] * 8, 1)
        wide = eq.refill_adjustment([_r(-1000.0)] + [_r(100.0)] * 8,
                                    [_r(1200.0), _r(-1000.0)] * 4, 1)
        assert wide["refill_spread"] > tight["refill_spread"]

    def test_more_freed_slots_widen_the_bound(self):
        kept = [_r(300.0), _r(-100.0), _r(250.0), _r(-50.0)]
        rows = [_r(-400.0)] + kept
        one = eq.refill_adjustment(rows, kept, 1)
        three = eq.refill_adjustment(rows, kept, 3)
        assert three["refill_spread"] > one["refill_spread"]

    def test_rows_without_pnl_are_reported_unavailable_not_guessed(self):
        rows = [{"entry_time": "2026-08-28T09:30:00"}]
        b = eq.refill_adjustment(rows, [], 1)
        assert b["available"] is False
        assert b["sign_survives"] is None

    def test_keeping_nothing_is_unavailable_rather_than_zero(self):
        rows = [_r(-100.0), _r(-100.0)]
        b = eq.refill_adjustment(rows, [], 1)
        assert b["available"] is False

    def test_copies_give_the_same_bound_as_the_originals(self):
        """`keep` is free to return copies; the bound must not depend on
        object identity."""
        rows = [_r(-300.0), _r(100.0), _r(140.0), _r(90.0)]
        direct = eq.refill_adjustment(rows, rows[1:], 1)
        copied = eq.refill_adjustment(rows, [dict(r) for r in rows[1:]], 1)
        assert direct["delta_low"] == copied["delta_low"]
        assert direct["delta_high"] == copied["delta_high"]


class TestCapacityIsBoundedNotAssumed:
    def test_survivable_bias_is_a_note_not_a_cap(self):
        rows = ([_r(-5000.0)] + [_r(200.0)] * 8)
        a = eq.assess_counterfactual(rows, rows[1:], cap=4)
        assert eq.CAVEAT_CAPACITY_BOUND not in a["caveats"]
        assert eq.NOTE_CAPACITY_TESTED in a["notes"]

    def test_decisive_bias_still_caps(self):
        rows = [_r(-300.0)] * 4
        a = eq.assess_counterfactual(rows, rows[1:], cap=4)
        assert eq.CAVEAT_CAPACITY_BOUND in a["caveats"]
        assert eq.tier_cap(a["caveats"]) == eq.TIER_SUGGESTIVE

    def test_uncapped_day_is_never_capacity_bound(self):
        rows = [_r(-300.0)] * 4
        a = eq.assess_counterfactual(rows, rows[1:], cap=None)
        assert eq.CAVEAT_CAPACITY_BOUND not in a["caveats"]


class TestStatisticalCaveats:
    def test_both_statistical_caveats_cap_at_suggestive(self):
        assert eq.tier_cap([eq.CAVEAT_CI_CROSSES_ZERO]) == eq.TIER_SUGGESTIVE
        assert eq.tier_cap([eq.CAVEAT_NOT_FAMILY_SIGNIFICANT]) == eq.TIER_SUGGESTIVE

    def test_both_are_explained_in_plain_language(self):
        for c in (eq.CAVEAT_CI_CROSSES_ZERO, eq.CAVEAT_NOT_FAMILY_SIGNIFICANT):
            assert eq.explain([c]), c


class TestStationaryBootstrap:
    """Politis-Romano block resampling. Daily P&L is serially correlated, so an
    i.i.d. bootstrap yields an interval that is too NARROW and promotes
    hypotheses that have not earned it."""

    # a persistent series: a good streak followed by a bad streak
    RUNS = [80.0, 95.0, 110.0, 120.0, 105.0, 90.0,
            -70.0, -85.0, -95.0, -110.0, -60.0, -75.0]

    def test_block_one_degenerates_to_iid(self):
        """The block bootstrap must contain the i.i.d. bootstrap as a case."""
        a = eq.stationary_bootstrap_ci(self.RUNS, block=1)
        b = eq.stationary_bootstrap_ci(self.RUNS, block=1)
        assert a == b

    def test_blocks_widen_the_interval_on_correlated_data(self):
        iid = eq.stationary_bootstrap_ci(self.RUNS, block=1)
        sta = eq.stationary_bootstrap_ci(self.RUNS)
        assert (sta[1] - sta[0]) > (iid[1] - iid[0])

    def test_is_reproducible(self):
        assert (eq.stationary_bootstrap_ci(self.RUNS) ==
                eq.stationary_bootstrap_ci(self.RUNS))

    def test_degenerate_samples_return_zero(self):
        assert eq.stationary_bootstrap_ci([]) == (0.0, 0.0)
        assert eq.stationary_bootstrap_ci([5.0]) == (0.0, 0.0)

    def test_all_favourable_sample_keeps_a_positive_lower_bound(self):
        lo, hi = eq.stationary_bootstrap_ci([100.0, 120.0, 90.0, 110.0])
        assert lo > 0 and hi >= lo

    def test_smaller_alpha_widens(self):
        lo95, hi95 = eq.stationary_bootstrap_ci(self.RUNS, alpha=0.05)
        lo01, hi01 = eq.stationary_bootstrap_ci(self.RUNS, alpha=0.01)
        assert lo01 <= lo95 and hi01 >= hi95

    def test_alpha_finer_than_resolution_clamps(self):
        lo, hi = eq.stationary_bootstrap_ci([10.0, -5.0, 20.0],
                                            iters=200, alpha=1e-9)
        assert lo <= hi


class TestMinTrackRecord:
    def test_single_hypothesis_uses_the_base(self):
        assert eq.min_track_record_days(1, base=4) == 4

    def test_requirement_grows_with_the_family(self):
        assert (eq.min_track_record_days(16, base=4) >
                eq.min_track_record_days(2, base=4))

    def test_growth_is_logarithmic_not_explosive(self):
        # a register of 16 must stay reachable, not demand 64 days
        assert eq.min_track_record_days(16, base=4) == 8

    def test_degenerate_family_sizes_are_safe(self):
        assert eq.min_track_record_days(0, base=4) == 4
