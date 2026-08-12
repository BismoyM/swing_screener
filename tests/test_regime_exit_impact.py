import os
import sys

import pytest

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from regime_exit_impact import (
    VARIANTS,
    classify_regime_from_score,
    count_regime_actions,
    evaluate_regime_exit_signal,
)


def test_score_minus_one_bear_under_a_sideways_under_c():
    assert classify_regime_from_score(-1, VARIANTS["A"].bear_threshold) == "BEAR"
    assert classify_regime_from_score(-1, VARIANTS["C"].bear_threshold) == "SIDEWAYS"


def test_score_minus_three_bear_under_both_a_and_c():
    assert classify_regime_from_score(-3, VARIANTS["A"].bear_threshold) == "BEAR"
    assert classify_regime_from_score(-3, VARIANTS["C"].bear_threshold) == "BEAR"


def test_score_minus_two_bear_under_a_sideways_under_c():
    assert classify_regime_from_score(-2, VARIANTS["A"].bear_threshold) == "BEAR"
    assert classify_regime_from_score(-2, VARIANTS["C"].bear_threshold) == "SIDEWAYS"


def test_score_plus_two_sideways_under_all_variants():
    for variant in VARIANTS.values():
        assert classify_regime_from_score(2, variant.bear_threshold) == "SIDEWAYS"


def test_score_plus_three_bull_under_all_variants():
    for variant in VARIANTS.values():
        assert classify_regime_from_score(3, variant.bear_threshold) == "BULL"


def test_force_close_fires_for_negative_unrealised_under_variant_a():
    assert evaluate_regime_exit_signal(-1, -1.0, VARIANTS["A"]) == "REGIME"


def test_force_close_does_not_fire_under_variants_b_and_c():
    assert evaluate_regime_exit_signal(-1, -1.0, VARIANTS["B"]) == "REGIME_WATCH"
    assert evaluate_regime_exit_signal(-3, -1.0, VARIANTS["C"]) == "REGIME_WATCH"


def test_regime_watch_generated_not_regime_under_b_and_c():
    assert evaluate_regime_exit_signal(-1, -0.25, VARIANTS["B"]) == "REGIME_WATCH"
    assert evaluate_regime_exit_signal(-3, -0.25, VARIANTS["C"]) == "REGIME_WATCH"


def test_today_specific_scenario_variant_a_closes_six_variant_c_closes_none():
    unrealised_pcts = [-0.4, -4.21, -5.41, -1.38, -3.17, -0.18]
    a_counts = count_regime_actions(-1, unrealised_pcts, VARIANTS["A"])
    c_counts = count_regime_actions(-1, unrealised_pcts, VARIANTS["C"])

    assert a_counts["REGIME"] == 6
    assert a_counts["REGIME_WATCH"] == 0
    assert c_counts["REGIME"] == 0
    assert c_counts["REGIME_WATCH"] == 0
    assert c_counts["NONE"] == 6


# ── Variant B implementation tests ───────────────────────────────────────────

import paper_risk as pr

def _make_pos(unrealised_pct: float = -2.0, t1_hit: bool = False) -> dict:
    entry = 1000.0
    current = round(entry * (1 + unrealised_pct / 100), 2)
    return {
        "symbol":        "TESTCO",
        "entry_price":   entry,
        "stop_loss":     850.0,
        "trailing_stop": None,
        "target_1":      1150.0,
        "target_2":      1250.0,
        "target_3":      0.0,
        "shares_open":   10,
        "hold_days":     3,
        "t1_hit":        t1_hit,
        "t2_hit":        False,
    }


def test_bear_regime_does_not_force_close_existing_position():
    """Variant B: BEAR must NOT produce a REGIME (force-close) exit."""
    pos = _make_pos(unrealised_pct=-2.0)
    exits = pr.check_exit_conditions(pos, current_price=980.0, market_regime="BEAR")
    types = [e["type"] for e in exits]
    assert "REGIME" not in types, f"Force-close must not fire under Variant B, got: {types}"


def test_bear_regime_emits_regime_watch_not_force_close():
    """BEAR must produce REGIME_WATCH (advisory only, shares=0)."""
    pos = _make_pos(unrealised_pct=-2.0)
    exits = pr.check_exit_conditions(pos, current_price=980.0, market_regime="BEAR")
    watch = [e for e in exits if e["type"] == "REGIME_WATCH"]
    assert watch, "REGIME_WATCH should be emitted for BEAR"
    assert watch[0]["shares"] == 0, "REGIME_WATCH must not close any shares"


def test_bear_regime_watch_profitable_position():
    """REGIME_WATCH fires even when position is profitable during BEAR."""
    pos = _make_pos(unrealised_pct=+3.0)
    exits = pr.check_exit_conditions(pos, current_price=1030.0, market_regime="BEAR")
    types = [e["type"] for e in exits]
    assert "REGIME" not in types
    assert "REGIME_WATCH" in types


def test_stop_still_exits_in_bear_regime():
    """Existing stop-loss logic must still fire when price hits stop in BEAR."""
    pos = _make_pos(unrealised_pct=-16.0)   # below stop_loss=850
    exits = pr.check_exit_conditions(pos, current_price=840.0, market_regime="BEAR")
    types = [e["type"] for e in exits]
    assert "STOP" in types, "Stop-loss must still trigger in BEAR regime"


def test_target1_still_exits_in_bear_regime():
    """T1 exit must still fire when price hits target in BEAR regime."""
    pos = _make_pos(unrealised_pct=+15.5)   # above target_1=1150
    exits = pr.check_exit_conditions(pos, current_price=1155.0, market_regime="BEAR")
    types = [e["type"] for e in exits]
    assert "T1" in types, "T1 exit must still trigger in BEAR regime"


def test_bull_sideways_unchanged():
    """BULL and SIDEWAYS must produce zero REGIME / REGIME_WATCH exits."""
    pos = _make_pos(unrealised_pct=-2.0)
    for regime in ("BULL", "SIDEWAYS"):
        exits = pr.check_exit_conditions(pos, current_price=980.0, market_regime=regime)
        types = [e["type"] for e in exits]
        assert "REGIME" not in types,       f"No REGIME exit expected for {regime}"
        assert "REGIME_WATCH" not in types, f"No REGIME_WATCH expected for {regime}"


def test_validate_entry_still_blocks_new_entry_in_bear():
    """New entries must still be blocked when regime is BEAR."""
    opp = {
        "symbol":      "NEWCO",
        "score":       50,
        "confidence":  50,
        "entry_high":  100.0,
        "stop":        85.0,
        "target_2":    135.0,
        "sector":      "IT",
    }
    ok, reason = pr.validate_entry(opp, market_regime="BEAR")
    assert not ok, "validate_entry must block new entries in BEAR"
    assert "BEAR" in reason.upper()
