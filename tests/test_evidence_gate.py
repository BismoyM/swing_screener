"""
tests/test_evidence_gate.py — the Multibagger evidence gate.

Pure/deterministic — no network. Verifies the label gate that separates a
"good company" from a "transformation candidate" using TS (transformation_count)
as a minimum-evidence gate, recognises market-cap scale constraints, and marks
data-incomplete profiles for review. The gate computes NO score and NEVER
mutates the Conviction V2 score.
"""

import os
import sys
from types import SimpleNamespace as NS

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from research.evidence_gate import (
    evaluate, evaluate_profile,
    scale_band, is_scale_constrained,
    TIER_RESEARCH_CANDIDATE, TIER_MULTIBAGGER_WATCH,
    TIER_HIGH_POTENTIAL, TIER_DATA_INCOMPLETE,
    MEGA_CAP_CR, LARGE_CAP_CR,
)


# ── TS minimum-evidence gate ────────────────────────────────────────────────────
def test_ts_0_and_1_are_research_candidate():
    for ts in (0, 1):
        g = evaluate(ts, 80, 3000)
        assert g.tier == TIER_RESEARCH_CANDIDATE
        assert g.is_multibagger_labelable is False


def test_ts_2_and_3_are_multibagger_watch():
    for ts in (2, 3):
        g = evaluate(ts, 80, 3000)
        assert g.tier == TIER_MULTIBAGGER_WATCH
        assert g.is_multibagger_labelable is True


def test_ts_4_and_5_are_high_potential():
    for ts in (4, 5):
        g = evaluate(ts, 80, 3000)
        assert g.tier == TIER_HIGH_POTENTIAL
        assert g.is_multibagger_labelable is True


def test_tier_rank_is_monotonic_in_ts():
    ranks = [evaluate(ts, 80, 3000).rank for ts in (0, 1, 2, 3, 4, 5)]
    assert ranks == [1, 1, 2, 2, 3, 3]


# ── Data-completeness gate ──────────────────────────────────────────────────────
def test_low_completeness_is_data_incomplete():
    g = evaluate(5, 20, 3000)                       # strong TS, but 20% complete
    assert g.tier == TIER_DATA_INCOMPLETE
    assert g.data_incomplete is True
    assert g.is_multibagger_labelable is False


def test_missing_market_cap_is_data_incomplete():
    g = evaluate(5, 80, None)
    assert g.tier == TIER_DATA_INCOMPLETE
    assert g.data_incomplete is True


def test_missing_conviction_is_data_incomplete():
    g = evaluate(5, 80, 3000, has_conviction=False)
    assert g.tier == TIER_DATA_INCOMPLETE
    assert g.data_incomplete is True


def test_unknown_completeness_alone_is_not_incomplete():
    # None completeness (with mcap + conviction present) must remain rankable —
    # keeps profiles built before this layer, and lean test doubles, rankable.
    g = evaluate(3, None, 3000)
    assert g.data_incomplete is False
    assert g.tier == TIER_MULTIBAGGER_WATCH


# ── Scale bands / scale-constraint ──────────────────────────────────────────────
def test_scale_band_buckets():
    assert scale_band(None) == "UNKNOWN"
    assert scale_band(0) == "UNKNOWN"
    assert scale_band(MEGA_CAP_CR + 1) == "MEGA"
    assert scale_band(LARGE_CAP_CR + 1) == "LARGE"
    assert scale_band(25_000) == "MID"
    assert scale_band(3_000) == "SMALL"
    assert scale_band(500) == "MICRO"


def test_mega_and_large_caps_are_scale_constrained():
    assert is_scale_constrained(1_240_000) is True     # Bharti-like mega-cap
    assert is_scale_constrained(60_000) is True         # large-cap
    assert is_scale_constrained(42_246) is False        # Navinfluor-like mid-cap
    assert is_scale_constrained(3_000) is False
    assert is_scale_constrained(None) is False


def test_scale_constrained_label_is_annotated():
    g = evaluate(4, 80, 1_240_000)                      # mega-cap TS4
    assert g.scale_constrained is True
    assert "scale-constrained" in g.label
    # Displayed tier stays TS-truthful (still HIGH_POTENTIAL), only ordering demotes.
    assert g.tier == TIER_HIGH_POTENTIAL


# ── order_rank (ordering, not labelling) ────────────────────────────────────────
def test_order_rank_matches_rank_when_not_constrained():
    for ts in (0, 2, 4):
        g = evaluate(ts, 80, 3000)
        assert g.order_rank == g.rank


def test_scale_constrained_demotes_one_band_for_ordering():
    mega_ts4 = evaluate(4, 80, MEGA_CAP_CR * 5)         # rank 3 -> order 2
    small_ts3 = evaluate(3, 80, 3000)                   # rank 2 -> order 2
    small_ts4 = evaluate(4, 80, 3000)                   # rank 3 -> order 3
    assert mega_ts4.order_rank == 2
    assert small_ts3.order_rank == 2
    assert small_ts4.order_rank == 3
    # A genuine small-cap TS4 must order above a mega-cap TS4.
    assert small_ts4.order_rank > mega_ts4.order_rank


def test_data_incomplete_order_rank_is_negative():
    g = evaluate(5, 10, 3000)
    assert g.order_rank == -1


def test_scale_constrained_never_demoted_below_one():
    g = evaluate(0, 80, MEGA_CAP_CR * 3)                # research (rank 1), constrained
    assert g.order_rank == 1


# ── evaluate_profile wrapper ────────────────────────────────────────────────────
def test_evaluate_profile_reads_object_fields():
    prof = NS(transformation_count=4, data_completeness_pct=80,
              market_cap_cr=3000, multibagger_radar_score=70)
    g = evaluate_profile(prof)
    assert g.tier == TIER_HIGH_POTENTIAL
    assert g.ts == 4


def test_evaluate_profile_tolerates_missing_attrs():
    # Lean double: only a score + mcap. TS absent -> research; still rankable.
    prof = NS(multibagger_radar_score=65, market_cap_cr=1500)
    g = evaluate_profile(prof)
    assert g.data_incomplete is False
    assert g.tier == TIER_RESEARCH_CANDIDATE
    assert g.ts == 0


def test_evaluate_profile_zero_score_is_incomplete():
    prof = NS(transformation_count=3, data_completeness_pct=80,
              market_cap_cr=3000, multibagger_radar_score=0)
    g = evaluate_profile(prof)
    assert g.data_incomplete is True


# ── The motivating example: TS-0 high conviction must not "win" the label ───────
def test_high_conviction_ts0_is_only_research_candidate():
    # CHENNPETRO-like: strong Conviction, zero structural transformation.
    g = evaluate(0, 90, 20_000)
    assert g.tier == TIER_RESEARCH_CANDIDATE
    assert g.is_multibagger_labelable is False
    # A modest-Conviction TS5 name outranks it by evidence tier.
    strong = evaluate(5, 90, 3000)
    assert strong.order_rank > g.order_rank
