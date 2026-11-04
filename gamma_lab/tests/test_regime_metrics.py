"""Regime (Supertrend) and performance-metric tests."""
import numpy as np
import pandas as pd
import pytest

import metrics as M
import regime as R


def _ohlc(close):
    c = np.asarray(close, dtype=float)
    return pd.DataFrame({
        "trade_date": [f"d{i:04d}" for i in range(len(c))],
        "symbol": ["NIFTY"] * len(c),
        "open": c, "high": c * 1.01, "low": c * 0.99, "close": c})


# ── Supertrend ─────────────────────────────────────────────────────────────
def test_supertrend_is_up_in_a_sustained_uptrend():
    st = R.supertrend(_ohlc(np.linspace(100, 200, 120)))
    assert st["dir"].iloc[-1] == 1


def test_supertrend_is_down_in_a_sustained_downtrend():
    st = R.supertrend(_ohlc(np.linspace(200, 100, 120)))
    assert st["dir"].iloc[-1] == -1


def test_supertrend_flips_after_a_reversal():
    up = np.linspace(100, 200, 80)
    down = np.linspace(200, 120, 80)
    st = R.supertrend(_ohlc(np.concatenate([up, down])))
    assert st["dir"].iloc[79] == 1
    assert st["dir"].iloc[-1] == -1


def test_supertrend_is_causal():
    """Bars after t must not change the value at t."""
    c = np.concatenate([np.linspace(100, 150, 60), np.linspace(150, 90, 60)])
    a = R.supertrend(_ohlc(c))
    b = R.supertrend(_ohlc(np.concatenate([c[:80], c[80:] * 3])))
    assert a["dir"].iloc[:80].tolist() == b["dir"].iloc[:80].tolist()


def test_atr_is_positive_and_finite():
    a = R.atr(_ohlc(np.linspace(100, 200, 60)))
    assert a.dropna().gt(0).all()


# ── regime classification ──────────────────────────────────────────────────
def test_classify_labels_uptrend_bull():
    lab = R.classify(_ohlc(np.linspace(100, 250, 150)))
    assert lab["regime"].iloc[-1] == "BULL"


def test_classify_labels_downtrend_bear():
    lab = R.classify(_ohlc(np.linspace(250, 100, 150)))
    assert lab["regime"].iloc[-1] == "BEAR"


def test_classify_emits_only_known_labels():
    rng = np.random.default_rng(3)
    c = 100 + np.cumsum(rng.normal(0, 2, 400))
    lab = R.classify(_ohlc(np.abs(c) + 50))
    assert set(lab["regime"]).issubset({"BULL", "BEAR", "SIDEWAYS"})


def test_build_regime_map_keys_are_dates():
    m = R.build_regime_map(_ohlc(np.linspace(100, 200, 150)), "NIFTY")
    assert len(m) == 150
    assert all(isinstance(k, str) for k in m)


def test_build_regime_map_empty_for_unknown_symbol():
    assert R.build_regime_map(_ohlc(np.linspace(100, 200, 50)), "NOPE") == {}


# ── alignment rule ─────────────────────────────────────────────────────────
@pytest.mark.parametrize("regime,otype,expected", [
    ("BULL", "CE", True), ("BULL", "PE", False),
    ("BEAR", "CE", False), ("BEAR", "PE", True),
    ("SIDEWAYS", "CE", True), ("SIDEWAYS", "PE", True),
])
def test_alignment_rule(regime, otype, expected):
    assert R.aligned(regime, otype) is expected


def test_alignment_permissive_when_regime_unknown():
    assert R.aligned(None, "CE")
    assert R.aligned("UNKNOWN", "PE")


# ── metrics ────────────────────────────────────────────────────────────────
def _trades(pnls, start="2024-01-01"):
    d = pd.date_range(start, periods=len(pnls), freq="D").strftime("%Y-%m-%d")
    return pd.DataFrame({
        "entry_date": d, "exit_date": d, "net_pnl": pnls,
        "gross_pnl": [p + 50 for p in pnls], "charges": [50.0] * len(pnls),
        "option_type": ["CE", "PE"] * (len(pnls) // 2) + ["CE"] * (len(pnls) % 2)})


def test_summarise_basic_counts():
    s = M.summarise(_trades([100.0, -50.0, 200.0, -30.0]), 100000.0)
    assert s["trades"] == 4
    assert s["wins"] == 2 and s["losses"] == 2
    assert s["win_rate"] == pytest.approx(50.0)
    assert s["net_pnl"] == pytest.approx(220.0)
    assert s["ending_capital"] == pytest.approx(100220.0)


def test_profit_factor_matches_definition():
    s = M.summarise(_trades([300.0, -100.0]), 100000.0)
    assert s["profit_factor"] == pytest.approx(3.0)


def test_profit_factor_infinite_is_flagged():
    s = M.summarise(_trades([100.0, 200.0]), 100000.0)
    assert np.isinf(s["profit_factor"])
    assert s["profit_factor_is_inf"] is True


def test_max_drawdown_is_measured_on_equity_curve():
    s = M.summarise(_trades([1000.0, -500.0, -300.0, 200.0]), 10000.0)
    # peak 11000 -> trough 10200 = -7.27%
    assert s["max_dd_pct"] == pytest.approx(-7.2727, abs=1e-3)


def test_drawdown_zero_for_monotonic_growth():
    assert M.drawdown([100, 110, 120, 130])["max_dd_pct"] == pytest.approx(0.0)


def test_streaks_counted_correctly():
    s = M.summarise(_trades([-1.0, -1.0, -1.0, 5.0, 5.0, -1.0]), 100000.0)
    assert s["max_consecutive_losses"] == 3
    assert s["max_consecutive_wins"] == 2


def test_empty_trades_returns_neutral_block():
    s = M.summarise(pd.DataFrame(), 100000.0)
    assert s["trades"] == 0
    assert s["ending_capital"] == pytest.approx(100000.0)
    assert s["roi_pct"] == pytest.approx(0.0)


def test_expectancy_is_mean_pnl():
    s = M.summarise(_trades([100.0, -50.0, 200.0, -30.0]), 100000.0)
    assert s["expectancy"] == pytest.approx(55.0)


def test_bootstrap_ci_brackets_point_estimate():
    rng = np.random.default_rng(11)
    pnl = rng.normal(20, 100, 400)
    ci = M.bootstrap_ci(pnl)
    wr = 100.0 * (pnl > 0).mean()
    assert ci["win_rate_ci"][0] <= wr <= ci["win_rate_ci"][1]


def test_bootstrap_ci_nan_for_tiny_sample():
    assert np.isnan(M.bootstrap_ci([1.0, -1.0])["win_rate_ci"][0])


def test_equity_curve_ends_at_final_capital():
    t = _trades([100.0, -50.0, 200.0])
    eq = M.equity_curve(t, 1000.0)
    assert eq["equity"].iloc[-1] == pytest.approx(1250.0)


def test_by_period_splits_years():
    t = pd.concat([_trades([100.0, 50.0], "2023-01-01"),
                   _trades([-20.0], "2024-01-01")], ignore_index=True)
    out = M.by_period(t, "Y")
    assert len(out) == 2
    assert set(out["period"]) == {2023, 2024}


def test_cagr_reflects_elapsed_time_not_trade_count():
    """Same total profit earned over a longer span must give a lower CAGR."""
    short = _trades([1000.0] * 10, "2024-01-01")
    long = short.copy()
    long["exit_date"] = pd.date_range("2024-01-01", periods=10,
                                      freq="200D").strftime("%Y-%m-%d")
    long["entry_date"] = long["exit_date"]
    a = M.summarise(short, 100000.0)
    b = M.summarise(long, 100000.0)
    assert a["net_pnl"] == pytest.approx(b["net_pnl"])
    assert b["cagr_pct"] < a["cagr_pct"]


def test_unit_mode_suppresses_meaningless_capital_metrics():
    """With 1-lot sizing the account never binds, so ROI/DD%% are nonsense."""
    s = M.summarise(_trades([100.0, -50.0, 200.0]), 100000.0,
                    capital_bound=False)
    assert s["ending_capital"] is None
    assert s["roi_pct"] is None
    assert s["cagr_pct"] is None
    assert s["max_dd_pct"] is None
    assert s["win_rate"] == pytest.approx(200.0 / 3.0)
    assert s["net_pnl"] == pytest.approx(250.0)
    assert s["max_dd_abs"] <= 0


def test_capital_bound_mode_still_reports_roi():
    s = M.summarise(_trades([100.0, -50.0, 200.0]), 100000.0)
    assert s["ending_capital"] == pytest.approx(100250.0)
    assert s["roi_pct"] is not None
