"""Regression tests for the consecutive-loss risk guard (broker_safety).

Focus: involuntary REGIME (bear-regime flatten-to-cash) exits must NOT inflate the
consecutive-loss streak that pauses new buys, while genuine strategy losses still do.
The counting logic is unit-tested in isolation via the pure helper, so no live paper
DB is required.
"""
from broker_safety import DailyRiskLimits, INVOLUNTARY_EXIT_REASONS


def _count(rows):
    return DailyRiskLimits._count_consecutive_losses(rows)


def test_involuntary_set_contains_regime():
    assert "REGIME" in INVOLUNTARY_EXIT_REASONS


def test_regime_flatten_excluded_from_streak():
    # Real production scenario (2026-08 shadow->VIVEK v1 switch): a bear-regime flush
    # booked 6 REGIME exits at once, preceded by 2 genuine STOP losses, then a T1 win.
    # Only the 2 STOP losses are a real strategy streak -> guard (limit 3) must clear.
    rows = (
        [(-296.0, "REGIME"), (-3072.0, "REGIME"), (-1461.0, "REGIME"),
         (-5515.0, "REGIME"), (-4323.0, "REGIME"), (-262.0, "REGIME")]
        + [(-5394.0, "STOP"), (-7540.0, "STOP")]
        + [(834.0, "T1")]
    )
    assert _count(rows) == 2


def test_genuine_stop_losses_counted():
    rows = [(-100.0, "STOP"), (-200.0, "STOP"), (-300.0, "STOP"), (500.0, "T1")]
    assert _count(rows) == 3


def test_winner_breaks_streak():
    rows = [(-100.0, "STOP"), (500.0, "T1"), (-200.0, "STOP")]
    assert _count(rows) == 1


def test_regime_is_transparent_not_a_reset():
    # A REGIME exit sitting between two genuine STOP losses must neither count nor
    # reset — counting continues through it.
    rows = [(-100.0, "STOP"), (-50.0, "REGIME"), (-200.0, "STOP"), (300.0, "T1")]
    assert _count(rows) == 2


def test_all_regime_yields_zero():
    rows = [(-100.0, "REGIME"), (-200.0, "REGIME"), (-300.0, "REGIME")]
    assert _count(rows) == 0


def test_empty_rows():
    assert _count([]) == 0


def test_regime_case_insensitive_and_none_reason_counts():
    # lower-case 'regime' is still involuntary (skipped); a None/blank reason is a
    # genuine loss and is counted.
    rows = [(-10.0, "regime"), (-20.0, None), (500.0, "T1")]
    assert _count(rows) == 1
