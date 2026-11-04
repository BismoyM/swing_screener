"""Unit tests for gamma_lab signal construction.

These cover the parts of the strategy where a subtle error would silently
inflate results: pivot confirmation lag, OI-wall selection, the confirmation
triad, and the option swing-low stop.
"""
import numpy as np
import pandas as pd
import pytest

import signals as S
from config import GammaConfig


@pytest.fixture
def cfg():
    return GammaConfig()


# ── support / resistance ───────────────────────────────────────────────────
def test_swing_levels_finds_obvious_peak_and_trough():
    high = [10, 11, 12, 20, 12, 11, 10]
    low = [9, 8, 7, 6, 7, 8, 9]
    hi, lo = S.swing_levels(high, low, k=3)
    assert 3 in hi
    assert 3 in lo


def test_swing_levels_needs_k_bars_on_both_sides():
    """A peak in the last k bars is not yet a confirmed fractal."""
    high = [1, 2, 9, 2, 1]
    low = [1, 1, 1, 1, 1]
    hi, _ = S.swing_levels(high, low, k=3)
    assert hi == []          # only 5 bars, k=3 needs 7


def test_swing_levels_empty_for_short_series():
    assert S.swing_levels([1, 2], [1, 2], k=3) == ([], [])


def test_pivot_confirmation_lag_excludes_unconfirmed_peak(cfg):
    """THE look-ahead test: a peak cannot be a level until k bars later.

    Bar 20 is the highest bar. With k=3 it is only knowable at bar 23, so a
    decision taken at bar 21 must not see it.
    """
    n = 40
    close = np.full(n, 100.0)
    high = np.full(n, 101.0)
    low = np.full(n, 99.0)
    high[20] = 130.0
    und = pd.DataFrame({"trade_date": [f"2024-01-{i+1:02d}" for i in range(n)],
                        "open": close, "high": high, "low": low, "close": close})
    c = GammaConfig(pivot_k=3, level_lookback=40, level_min_touches=1,
                    level_band_pct=60.0)

    early = S.levels_asof(und, 21, c)
    late = S.levels_asof(und, 30, c)
    assert not any(abs(r["level"] - 130.0) < 1.0 for r in early["resistance"])
    assert any(abs(r["level"] - 130.0) < 1.0 for r in late["resistance"])


def test_levels_asof_never_reads_future_bars(cfg):
    """Mutating bars after idx must not change the levels computed at idx."""
    n = 60
    rng = np.random.default_rng(0)
    close = 100 + np.cumsum(rng.normal(0, 1, n))
    und = pd.DataFrame({"trade_date": [f"d{i}" for i in range(n)],
                        "open": close, "high": close + 1,
                        "low": close - 1, "close": close})
    a = S.levels_asof(und, 40, cfg)
    und2 = und.copy()
    und2.loc[41:, ["high", "close"]] = 9999.0
    und2.loc[41:, "low"] = 9000.0
    b = S.levels_asof(und2, 40, cfg)
    assert a == b


def test_cluster_merges_nearby_levels():
    out = S._cluster([100.0, 100.3, 100.5, 120.0], tol_pct=1.0)
    assert len(out) == 2
    assert out[0]["touches"] == 3
    assert out[1]["touches"] == 1


def test_resistance_is_above_and_support_below_spot(cfg):
    n = 80
    base = np.concatenate([np.linspace(100, 120, 40), np.linspace(120, 100, 40)])
    und = pd.DataFrame({"trade_date": [f"d{i}" for i in range(n)],
                        "open": base, "high": base + 2,
                        "low": base - 2, "close": base})
    c = GammaConfig(pivot_k=2, level_lookback=80, level_min_touches=1,
                    level_band_pct=50.0)
    lv = S.levels_asof(und, n - 1, c)
    spot = lv["spot"]
    assert all(r["level"] >= spot for r in lv["resistance"])
    assert all(r["level"] <= spot for r in lv["support"])


# ── OI walls ───────────────────────────────────────────────────────────────
def _chain(strikes, oi_prev, otype="CE", oi=None):
    return pd.DataFrame({
        "strike": strikes, "option_type": [otype] * len(strikes),
        "oi_prev": oi_prev, "oi_lots": oi if oi is not None else oi_prev,
        "volume_lots": [100] * len(strikes), "close": [10.0] * len(strikes)})


def test_oi_wall_detected_above_ratio(cfg):
    ch = _chain([100, 105, 110, 115], [100, 100, 1000, 100])
    w = S.oi_walls(ch, "CE", cfg, around=110.0)
    assert len(w) == 1
    assert w[0]["strike"] == 110


def test_oi_wall_uses_previous_day_oi_not_today(cfg):
    """The wall must be identified BEFORE it unwinds, else the wall test and
    the unwind test contradict each other."""
    ch = _chain([100, 105, 110], oi_prev=[100, 100, 1000], oi=[100, 100, 50])
    w = S.oi_walls(ch, "CE", cfg, around=110.0)
    assert [x["strike"] for x in w] == [110]


def test_oi_wall_respects_around_window(cfg):
    ch = _chain([100, 200], [100, 5000])
    assert S.oi_walls(ch, "CE", cfg, around=100.0) == []


def test_oi_wall_allows_neighbouring_strikes(cfg):
    """Source: the important OI is AROUND the level, not one exact strike."""
    c = GammaConfig(wall_search_pct=5.0)
    ch = _chain([90, 92, 94, 96, 98, 100, 102, 104, 110, 120],
                [100, 100, 100, 100, 100, 100, 900, 800, 100, 100])
    w = S.oi_walls(ch, "CE", c, around=100.0)
    assert {x["strike"] for x in w} == {102, 104}


def test_oi_wall_empty_chain(cfg):
    assert S.oi_walls(_chain([], []), "CE", cfg) == []


def test_oi_wall_ignores_other_option_type(cfg):
    ch = _chain([100, 105], [100, 5000], otype="PE")
    assert S.oi_walls(ch, "CE", cfg, around=105.0) == []


# ── confirmation triad ─────────────────────────────────────────────────────
def test_oi_decline_passes_when_unwinding(cfg):
    ok, chg = S.confirm_oi_decline(800.0, 1000.0, cfg)
    assert ok and chg == pytest.approx(-20.0)


def test_oi_decline_rejects_buildup(cfg):
    ok, chg = S.confirm_oi_decline(1200.0, 1000.0, cfg)
    assert not ok and chg > 0


def test_oi_decline_rejects_small_decline(cfg):
    assert not S.confirm_oi_decline(950.0, 1000.0, cfg)[0]


def test_oi_decline_handles_missing_data(cfg):
    assert not S.confirm_oi_decline(np.nan, 1000.0, cfg)[0]
    assert not S.confirm_oi_decline(800.0, np.nan, cfg)[0]
    assert not S.confirm_oi_decline(800.0, 0.0, cfg)[0]


def test_volume_confirmation_threshold(cfg):
    assert S.confirm_volume_vs_baseline(250.0, 100.0, cfg)[0]
    assert not S.confirm_volume_vs_baseline(150.0, 100.0, cfg)[0]


def test_volume_confirmation_missing_history(cfg):
    assert not S.confirm_volume(500.0, [10.0], cfg)[0]
    assert not S.confirm_volume(np.nan, [10, 10, 10], cfg)[0]
    assert not S.confirm_volume_vs_baseline(np.nan, 100.0, cfg)[0]


def test_volume_confirmation_zero_baseline(cfg):
    ok, mult = S.confirm_volume_vs_baseline(5.0, 0.0, cfg)
    assert ok and np.isinf(mult)


def test_price_confirmation_direction(cfg):
    assert S.confirm_price(101.0, 100.0, "CE", cfg)[0]
    assert not S.confirm_price(99.0, 100.0, "CE", cfg)[0]
    assert S.confirm_price(99.0, 100.0, "PE", cfg)[0]
    assert not S.confirm_price(101.0, 100.0, "PE", cfg)[0]


def test_price_confirmation_flat_is_rejected(cfg):
    assert not S.confirm_price(100.0, 100.0, "CE", cfg)[0]
    assert not S.confirm_price(100.0, 100.0, "PE", cfg)[0]


# ── option swing-low stop ──────────────────────────────────────────────────
def _opt(lows, highs=None):
    n = len(lows)
    return pd.DataFrame({"trade_date": [f"d{i}" for i in range(n)],
                         "high": highs if highs else [x + 5 for x in lows],
                         "low": lows, "close": [x + 2 for x in lows]})


def test_option_swing_low_finds_confirmed_trough(cfg):
    c = GammaConfig(stop_swing_k=2, stop_swing_lookback=10)
    ser = _opt([20, 18, 10, 18, 20, 22, 24, 26])
    assert S.option_swing_low(ser, c) == 10.0


def test_option_swing_low_falls_back_to_window_min(cfg):
    c = GammaConfig(stop_swing_k=2, stop_swing_lookback=10)
    ser = _opt([20, 19, 18])
    assert S.option_swing_low(ser, c) == 18.0


def test_option_swing_low_none_for_empty(cfg):
    assert S.option_swing_low(pd.DataFrame(), cfg) is None
    assert S.option_swing_low(None, cfg) is None


def test_option_swing_low_uses_only_supplied_history(cfg):
    """Caller passes bars strictly before entry; a later low must not leak."""
    c = GammaConfig(stop_swing_k=2, stop_swing_lookback=20)
    full = _opt([20, 18, 10, 18, 20, 22, 1, 1, 1])
    prior = full.iloc[:6]
    assert S.option_swing_low(prior, c) == 10.0
