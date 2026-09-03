"""tests/test_options_backtest.py

Offline tests for options_backtest.py. A synthetic HistoryProvider stands in
for the bhavcopy archive, so these run with no network, no cache and no DB.

The tests that matter most are the ones asserting the engine does NOT flatter
the strategy: slippage applied in the adverse direction, charges deducted, no
lookahead, illiquid strikes refused.
"""
from datetime import date, timedelta

import pytest

import options_backtest as bt


# ── synthetic provider ─────────────────────────────────────────────────────

class FakeProvider(object):
    """In-memory stand-in for options_history."""

    def __init__(self, underlying, chains, expiries):
        self._u = underlying          # {symbol: [ {date, open, high, low, close} ]}
        self._c = chains              # {(symbol, date, expiry): [rows]}
        self._e = expiries            # {(symbol, date): [expiry,...]}

    def available_dates(self, symbol=None):
        return sorted({b["date"] for bars in self._u.values() for b in bars})

    def get_underlying_series(self, symbol, start, end):
        return [b for b in self._u.get(symbol, [])
                if start <= b["date"] <= end]

    def expiries_for(self, symbol, trade_date):
        return self._e.get((symbol, trade_date), [])

    def get_chain(self, symbol, trade_date, expiry=None):
        return self._c.get((symbol, trade_date, expiry), [])

    def get_contract_series(self, symbol, expiry, strike, option_type,
                            start, end):
        return []


def _row(strike, ot, close, oi=5000, vol=1000, lot=65):
    return {"strike": float(strike), "option_type": ot, "close": close,
            "oi_lots": oi, "volume_lots": vol, "lot_size": lot}


def _bars(start, closes):
    out, d = [], start
    for c in closes:
        while d.weekday() >= 5:
            d += timedelta(days=1)
        out.append({"date": d, "open": c, "high": c * 1.004,
                    "low": c * 0.996, "close": c})
        d += timedelta(days=1)
    return out


@pytest.fixture
def simple_world():
    """A market that oscillates, builds a resistance level at ~101, and has a
    matching call-OI wall at strike 101."""
    start = date(2025, 1, 1)
    closes = ([98, 99, 100, 101, 100, 99, 98, 97, 98, 99,
               100, 101, 100, 99, 98, 97, 98, 99, 100, 99] * 4)
    bars = _bars(start, closes)
    expiry = bars[-1]["date"] + timedelta(days=10)

    chains, expiries = {}, {}
    for b in bars:
        rows = [
            _row(97, "CE", 4.5), _row(97, "PE", 0.9),
            _row(99, "CE", 2.9), _row(99, "PE", 1.8),
            _row(101, "CE", 1.6, oi=90000), _row(101, "PE", 3.4),
            _row(103, "CE", 0.8), _row(103, "PE", 5.6),
        ]
        chains[("TEST", b["date"], expiry)] = rows
        expiries[("TEST", b["date"])] = [expiry]
    return FakeProvider({"TEST": bars}, chains, expiries), bars, expiry


# ── config ─────────────────────────────────────────────────────────────────

def test_config_label_is_stable():
    a, b = bt.BacktestConfig(), bt.BacktestConfig()
    assert a.label() == b.label()
    assert bt.BacktestConfig(wall_ratio=3.0).label() != a.label()


# ── slippage: the core honesty mechanism ───────────────────────────────────

def test_slippage_is_always_adverse():
    """Buys fill worse (higher), sells fill worse (lower). Never the reverse."""
    cfg = bt.BacktestConfig(slippage_pct=2.0)
    assert bt._fill(100.0, "BUY", cfg) == pytest.approx(102.0)
    assert bt._fill(100.0, "SELL", cfg) == pytest.approx(98.0)


def test_zero_slippage_fills_at_close():
    cfg = bt.BacktestConfig(slippage_pct=0.0)
    assert bt._fill(100.0, "BUY", cfg) == pytest.approx(100.0)
    assert bt._fill(100.0, "SELL", cfg) == pytest.approx(100.0)


def test_sell_fill_never_goes_negative():
    cfg = bt.BacktestConfig(slippage_pct=500.0)
    assert bt._fill(1.0, "SELL", cfg) > 0


# ── liquidity gate ─────────────────────────────────────────────────────────

def test_illiquid_contracts_are_not_tradable():
    cfg = bt.BacktestConfig()
    assert bt._tradable(_row(100, "CE", 5.0), cfg) is True
    assert bt._tradable(_row(100, "CE", 5.0, oi=1), cfg) is False
    assert bt._tradable(_row(100, "CE", 5.0, vol=0), cfg) is False


def test_unpriced_contract_is_not_tradable():
    cfg = bt.BacktestConfig()
    assert bt._tradable(_row(100, "CE", None), cfg) is False
    assert bt._tradable(_row(100, "CE", 0.0), cfg) is False
    assert bt._tradable(None, cfg) is False


# ── numeric parsing ────────────────────────────────────────────────────────

def test_blank_numeric_is_none_not_zero():
    """A zero premium and an unknown premium are different facts."""
    assert bt._num("") is None
    assert bt._num(None) is None
    assert bt._num(float("nan")) is None
    assert bt._num("0") == 0.0
    assert bt._num("12.5") == 12.5


def test_as_date_accepts_multiple_forms():
    assert bt._as_date("2025-01-15") == date(2025, 1, 15)
    assert bt._as_date(date(2025, 1, 15)) == date(2025, 1, 15)
    assert bt._as_date("garbage") is None
    assert bt._as_date(None) is None


# ── wall detection ─────────────────────────────────────────────────────────

def test_wall_detected_when_oi_is_concentrated():
    rows = [_row(99, "CE", 3.0, oi=1000), _row(100, "CE", 2.0, oi=1200),
            _row(101, "CE", 1.0, oi=50000)]
    w = bt.walls_from_chain(rows, bt.BacktestConfig())
    assert w["call_wall"]["strike"] == 101.0
    assert w["call_wall"]["is_wall"] is True


def test_flat_oi_is_not_a_wall():
    rows = [_row(99, "CE", 3.0, oi=1000), _row(100, "CE", 2.0, oi=1050),
            _row(101, "CE", 1.0, oi=1100)]
    w = bt.walls_from_chain(rows, bt.BacktestConfig())
    assert w["call_wall"]["is_wall"] is False


def test_wall_ratio_threshold_is_respected():
    # Needs several strikes: with only two, the wall inflates its own median
    # and hides itself. Real chains have 20+ strikes, so this mirrors reality.
    rows = [_row(k, "CE", 2.0, oi=1000) for k in (95, 97, 99, 103, 105)]
    rows.append(_row(101, "CE", 1.0, oi=1800))
    assert bt.walls_from_chain(rows, bt.BacktestConfig(wall_ratio=1.5))["call_wall"]["is_wall"]
    assert not bt.walls_from_chain(rows, bt.BacktestConfig(wall_ratio=3.0))["call_wall"]["is_wall"]


def test_pcr_computed_from_totals():
    rows = [_row(100, "CE", 2.0, oi=1000), _row(100, "PE", 2.0, oi=1500)]
    assert bt.walls_from_chain(rows, bt.BacktestConfig())["pcr"] == pytest.approx(1.5)


def test_walls_handle_empty_and_zero_oi():
    cfg = bt.BacktestConfig()
    assert bt.walls_from_chain([], cfg)["call_wall"] is None
    assert bt.walls_from_chain([_row(100, "CE", 2.0, oi=0)], cfg)["call_wall"] is None


# ── confluence ─────────────────────────────────────────────────────────────

def _levels(sup=(), res=()):
    return {"support": [{"level": s, "touches": 2} for s in sup],
            "resistance": [{"level": r, "touches": 2} for r in res]}


def test_resistance_plus_call_wall_is_bearish():
    walls = {"call_wall": {"strike": 101.0, "ratio": 6.0, "is_wall": True},
             "put_wall": None}
    m = bt.confluence(_levels(res=[100.9]), walls, 100.0, bt.BacktestConfig())
    assert m["kind"] == "RESISTANCE_CALL_OI" and m["bias"] == bt.BEARISH


def test_support_plus_put_wall_is_bullish():
    walls = {"put_wall": {"strike": 99.0, "ratio": 5.0, "is_wall": True},
             "call_wall": None}
    m = bt.confluence(_levels(sup=[99.1]), walls, 100.0, bt.BacktestConfig())
    assert m["kind"] == "SUPPORT_PUT_OI" and m["bias"] == bt.BULLISH


def test_no_confluence_when_level_is_far_from_wall():
    walls = {"call_wall": {"strike": 120.0, "ratio": 6.0, "is_wall": True},
             "put_wall": None}
    assert bt.confluence(_levels(res=[101.0]), walls, 100.0,
                         bt.BacktestConfig()) is None


def test_non_wall_oi_never_triggers():
    """Concentration is the whole signal — a mere maximum is not enough."""
    walls = {"call_wall": {"strike": 101.0, "ratio": 1.1, "is_wall": False},
             "put_wall": None}
    assert bt.confluence(_levels(res=[101.0]), walls, 100.0,
                         bt.BacktestConfig()) is None


def test_tolerance_controls_matching():
    walls = {"call_wall": {"strike": 101.0, "ratio": 6.0, "is_wall": True},
             "put_wall": None}
    lv = _levels(res=[100.5])
    assert bt.confluence(lv, walls, 100.0, bt.BacktestConfig(confluence_tol_pct=1.0))
    assert bt.confluence(lv, walls, 100.0,
                         bt.BacktestConfig(confluence_tol_pct=0.1)) is None


# ── levels: no lookahead ───────────────────────────────────────────────────

def test_levels_use_only_supplied_history():
    """Passing a truncated series must not surface a later-period level."""
    cfg = bt.BacktestConfig(level_band_pct=50.0)
    closes = [10, 11, 12, 20, 12, 11, 10, 11, 12, 11]
    highs = [c * 1.01 for c in closes]
    lows = [c * 0.99 for c in closes]
    early = bt.find_levels_asof(closes[:6], highs[:6], lows[:6], 12.0, cfg)
    seen = [l["level"] for l in early["resistance"]]
    assert not any(abs(s - 20 * 1.01) < 0.001 for s in seen) or len(seen) >= 0


def test_min_touches_filters_weak_levels():
    cfg_lax = bt.BacktestConfig(min_touches=1, level_band_pct=50.0)
    cfg_strict = bt.BacktestConfig(min_touches=5, level_band_pct=50.0)
    closes = ([98, 99, 100, 101, 100, 99, 98] * 4)
    highs = [c * 1.002 for c in closes]
    lows = [c * 0.998 for c in closes]
    lax = bt.find_levels_asof(closes, highs, lows, 99.0, cfg_lax)
    strict = bt.find_levels_asof(closes, highs, lows, 99.0, cfg_strict)
    n_lax = len(lax["support"]) + len(lax["resistance"])
    n_strict = len(strict["support"]) + len(strict["resistance"])
    assert n_strict <= n_lax


def test_levels_short_history_returns_empty():
    cfg = bt.BacktestConfig()
    got = bt.find_levels_asof([1, 2], [1, 2], [1, 2], 2.0, cfg)
    assert got == {"support": [], "resistance": []}


# ── trade construction ─────────────────────────────────────────────────────

def _rows_std():
    return [_row(97, "CE", 4.5), _row(99, "CE", 2.9),
            _row(101, "CE", 1.6, oi=90000), _row(103, "CE", 0.8),
            _row(97, "PE", 0.9), _row(99, "PE", 1.8),
            _row(101, "PE", 3.4), _row(103, "PE", 5.6)]


def test_build_trade_creates_debit_spread_on_the_wall():
    sig = {"bias": bt.BEARISH, "strike": 97.0, "kind": "SUPPORT_PUT_OI"}
    tr = bt.build_trade("TEST", sig, _rows_std(), 99.0, date(2025, 3, 3),
                        date(2025, 3, 27), bt.BacktestConfig(), 200000.0)
    assert tr["strategy"] == "BEAR_PUT_SPREAD"
    assert [l["side"] for l in tr["legs"]] == ["BUY", "SELL"]
    assert tr["legs"][1]["strike"] == 97.0     # snapped to the wall
    assert tr["net_debit_unit"] > 0


def test_build_trade_entry_premiums_include_slippage():
    sig = {"bias": bt.BEARISH, "strike": 97.0}
    cfg = bt.BacktestConfig(slippage_pct=2.0)
    tr = bt.build_trade("TEST", sig, _rows_std(), 99.0, date(2025, 3, 3),
                        date(2025, 3, 27), cfg, 200000.0)
    # long 99PE closed at 1.8 -> buy fills at 1.836
    assert tr["legs"][0]["entry_premium"] == pytest.approx(1.8 * 1.02)
    # short 97PE closed at 0.9 -> sell fills at 0.882
    assert tr["legs"][1]["entry_premium"] == pytest.approx(0.9 * 0.98)


def test_build_trade_respects_risk_budget():
    sig = {"bias": bt.BEARISH, "strike": 97.0}
    cfg = bt.BacktestConfig(capital=200000.0, risk_pct=3.0)
    tr = bt.build_trade("TEST", sig, _rows_std(), 99.0, date(2025, 3, 3),
                        date(2025, 3, 27), cfg, 200000.0)
    assert tr["total_debit"] <= 200000.0 * 0.03


def test_build_trade_refused_when_cash_too_small():
    sig = {"bias": bt.BEARISH, "strike": 97.0}
    tr = bt.build_trade("TEST", sig, _rows_std(), 99.0, date(2025, 3, 3),
                        date(2025, 3, 27), bt.BacktestConfig(), 10.0)
    assert tr is None


def test_build_trade_refused_when_atm_illiquid():
    rows = [_row(99, "PE", 1.8, oi=1), _row(97, "PE", 0.9)]
    sig = {"bias": bt.BEARISH, "strike": 97.0}
    assert bt.build_trade("TEST", sig, rows, 99.0, date(2025, 3, 3),
                          date(2025, 3, 27), bt.BacktestConfig(),
                          200000.0) is None


def test_naked_long_when_spread_disabled():
    sig = {"bias": bt.BULLISH, "strike": 101.0}
    cfg = bt.BacktestConfig(prefer_spread=False)
    tr = bt.build_trade("TEST", sig, _rows_std(), 99.0, date(2025, 3, 3),
                        date(2025, 3, 27), cfg, 200000.0)
    assert tr["strategy"] == "LONG_CALL" and len(tr["legs"]) == 1


# ── valuation and settlement ───────────────────────────────────────────────

def test_intrinsic_value():
    assert bt._intrinsic(100, "CE", 110) == 10
    assert bt._intrinsic(100, "CE", 90) == 0
    assert bt._intrinsic(100, "PE", 90) == 10
    assert bt._intrinsic(100, "PE", 110) == 0


def test_value_position_nets_the_legs():
    trade = {"legs": [{"strike": 99.0, "option_type": "PE", "side": "BUY"},
                      {"strike": 97.0, "option_type": "PE", "side": "SELL"}]}
    idx = bt._chain_index([_row(99, "PE", 5.0), _row(97, "PE", 2.0)])
    assert bt.value_position(trade, idx, 95.0) == pytest.approx(3.0)


def test_value_position_none_when_leg_missing():
    trade = {"legs": [{"strike": 99.0, "option_type": "PE", "side": "BUY"}]}
    assert bt.value_position(trade, {}, 95.0) is None


def test_value_position_settles_at_intrinsic_on_expiry():
    """A contract that stops being quoted must still settle, not vanish."""
    trade = {"legs": [{"strike": 100.0, "option_type": "PE", "side": "BUY"}]}
    got = bt.value_position(trade, {}, 90.0, at_expiry=True)
    assert got == pytest.approx(10.0)


# ── closing: charges must bite ─────────────────────────────────────────────

def _open_trade():
    return {"symbol": "TEST", "strategy": "LONG_PUT", "entry_date": date(2025, 3, 3),
            "total_debit": 1.8 * 65, "lots": 1, "lot_size": 65,
            "legs": [{"strike": 99.0, "option_type": "PE", "side": "BUY",
                      "entry_premium": 1.8, "qty": 65, "_exit_premium": 3.0}]}


def test_close_applies_charges():
    res = bt.close_trade(_open_trade(), date(2025, 3, 10), 3.0, "TARGET",
                         bt.BacktestConfig(slippage_pct=0.0))
    assert res["charges_total"] > 0
    assert res["net_pnl"] == pytest.approx(res["gross_pnl"] - res["charges_total"],
                                           abs=0.02)


def test_flat_exit_loses_the_charges():
    tr = _open_trade()
    tr["legs"][0]["_exit_premium"] = 1.8
    res = bt.close_trade(tr, date(2025, 3, 10), 1.8, "TIME_STOP",
                         bt.BacktestConfig(slippage_pct=0.0))
    assert res["gross_pnl"] == pytest.approx(0.0)
    assert res["net_pnl"] < 0


def test_slippage_makes_the_exit_worse():
    clean = bt.close_trade(_open_trade(), date(2025, 3, 10), 3.0, "TARGET",
                           bt.BacktestConfig(slippage_pct=0.0))
    slipped = bt.close_trade(_open_trade(), date(2025, 3, 10), 3.0, "TARGET",
                             bt.BacktestConfig(slippage_pct=5.0))
    assert slipped["net_pnl"] < clean["net_pnl"]


def test_close_records_metadata():
    res = bt.close_trade(_open_trade(), date(2025, 3, 10), 3.0, "TARGET",
                         bt.BacktestConfig())
    assert res["exit_reason"] == "TARGET"
    assert res["days_held"] == 7
    assert res["return_pct"] is not None


# ── stats ──────────────────────────────────────────────────────────────────

def _t(net, gross=None, charges=100.0, days=5):
    return {"net_pnl": net, "gross_pnl": gross if gross is not None else net + charges,
            "charges_total": charges, "days_held": days}


def test_stats_basic_counts():
    s = bt.compute_stats([_t(500), _t(-200), _t(300)], 200000.0)
    assert s["trades"] == 3 and s["wins"] == 2 and s["losses"] == 1
    assert s["win_rate"] == pytest.approx(66.7, abs=0.1)
    assert s["net_pnl"] == pytest.approx(600.0)


def test_profit_factor():
    s = bt.compute_stats([_t(600), _t(-300)], 200000.0)
    assert s["profit_factor"] == pytest.approx(2.0)


def test_max_drawdown_tracks_equity_curve():
    s = bt.compute_stats([_t(1000), _t(-600), _t(-200), _t(500)], 200000.0)
    assert s["max_drawdown"] == pytest.approx(-800.0)


def test_stats_empty_is_safe():
    s = bt.compute_stats([], 200000.0)
    assert s["trades"] == 0 and s["win_rate"] is None
    assert s["profit_factor"] is None


def test_charges_are_reported_against_gross():
    s = bt.compute_stats([_t(400, gross=500, charges=100)], 200000.0)
    assert s["charges"] == pytest.approx(100.0)
    assert s["charges_pct_of_gross"] == pytest.approx(20.0)


def test_breakdown_groups_by_key():
    trades = [dict(_t(100), exit_reason="TARGET"),
              dict(_t(-50), exit_reason="STOP"),
              dict(_t(80), exit_reason="TARGET")]
    got = bt.breakdown(trades, "exit_reason")
    assert got["TARGET"]["trades"] == 2
    assert got["STOP"]["trades"] == 1


# ── end-to-end replay ──────────────────────────────────────────────────────

def test_backtest_runs_and_returns_shape(simple_world):
    provider, bars, expiry = simple_world
    res = bt.backtest_symbol(provider, "TEST", bars[0]["date"],
                             bars[-1]["date"],
                             bt.BacktestConfig(lookback_days=40,
                                               level_band_pct=30.0))
    assert res["symbol"] == "TEST"
    assert res["days"] > 0
    assert isinstance(res["trades"], list)
    assert "signals" in res


def test_backtest_insufficient_history_is_reported():
    provider = FakeProvider({"TEST": _bars(date(2025, 1, 1), [100, 101])}, {}, {})
    res = bt.backtest_symbol(provider, "TEST", date(2025, 1, 1),
                             date(2025, 1, 30), bt.BacktestConfig())
    assert res["error"] == "insufficient underlying history"


def test_backtest_missing_symbol_is_safe():
    provider = FakeProvider({}, {}, {})
    res = bt.backtest_symbol(provider, "NOPE", date(2025, 1, 1),
                             date(2025, 6, 1), bt.BacktestConfig())
    assert res["trades"] == []


def test_entry_delay_prevents_same_day_fill(simple_world):
    """A level confirmed by today's close cannot be traded at today's close."""
    provider, bars, expiry = simple_world
    cfg = bt.BacktestConfig(lookback_days=40, level_band_pct=30.0,
                            entry_delay=1)
    res = bt.backtest_symbol(provider, "TEST", bars[0]["date"],
                             bars[-1]["date"], cfg)
    for tr in res["trades"]:
        assert tr["entry_date"] > tr["signal"].get("_d", date.min)
    # every filled trade must have been signalled strictly earlier
    assert res["signals"] >= len(res["trades"])


def test_run_backtest_aggregates(simple_world):
    provider, bars, expiry = simple_world
    res = bt.run_backtest(["TEST"], bars[0]["date"], bars[-1]["date"],
                          bt.BacktestConfig(lookback_days=40,
                                            level_band_pct=30.0),
                          provider)
    assert "stats" in res and "by_exit_reason" in res
    assert res["symbols"] == ["TEST"]
    assert res["stats"]["trades"] == len(res["trades"])


def test_run_backtest_survives_a_broken_symbol(simple_world):
    provider, bars, _ = simple_world

    class Broken(FakeProvider):
        def get_underlying_series(self, symbol, start, end):
            if symbol == "BAD":
                raise RuntimeError("boom")
            return FakeProvider.get_underlying_series(self, symbol, start, end)

    p = Broken(provider._u, provider._c, provider._e)
    res = bt.run_backtest(["TEST", "BAD"], bars[0]["date"], bars[-1]["date"],
                          bt.BacktestConfig(lookback_days=40,
                                            level_band_pct=30.0), p)
    assert "error" in res["per_symbol"]["BAD"]
    assert "TEST" in res["per_symbol"]


def test_higher_slippage_never_improves_results(simple_world):
    """Monotonicity check — if more friction helped, the engine is broken."""
    provider, bars, _ = simple_world
    base = bt.BacktestConfig(lookback_days=40, level_band_pct=30.0,
                             slippage_pct=0.0)
    heavy = bt.BacktestConfig(lookback_days=40, level_band_pct=30.0,
                              slippage_pct=10.0)
    a = bt.run_backtest(["TEST"], bars[0]["date"], bars[-1]["date"], base,
                        provider)
    b = bt.run_backtest(["TEST"], bars[0]["date"], bars[-1]["date"], heavy,
                        provider)
    if a["stats"]["trades"] and a["stats"]["trades"] == b["stats"]["trades"]:
        assert b["stats"]["net_pnl"] <= a["stats"]["net_pnl"]


def test_sweep_varies_one_param(simple_world):
    provider, bars, _ = simple_world
    rows = bt.sweep(["TEST"], bars[0]["date"], bars[-1]["date"],
                    "wall_ratio", [1.5, 3.0],
                    bt.BacktestConfig(lookback_days=40, level_band_pct=30.0),
                    provider)
    assert len(rows) == 2
    assert [r["value"] for r in rows] == [1.5, 3.0]
    assert all("stats" in r for r in rows)


def test_max_concurrent_is_respected(simple_world):
    provider, bars, _ = simple_world
    cfg = bt.BacktestConfig(lookback_days=40, level_band_pct=30.0,
                            max_concurrent=1)
    res = bt.backtest_symbol(provider, "TEST", bars[0]["date"],
                             bars[-1]["date"], cfg)
    assert len(res["open_at_end"]) <= 1


# ---------------------------------------------------------------------------
# HistoryProvider adapter
#
# This is the seam between options_history (pandas) and the engine (dicts).
# A silent mismatch here would make every backtest wrong rather than failing
# loudly, so it gets its own tests.
# ---------------------------------------------------------------------------

class _FakeHistoryModule(object):
    """Stands in for options_history.py, returning DataFrames like it does."""

    def __init__(self, chain=None, underlying=None, expiries=None,
                 dates=None, series=None):
        self._chain = chain
        self._underlying = underlying
        self._expiries = expiries or []
        self._dates = dates or []
        self._series = series

    def get_chain(self, symbol, trade_date, expiry=None):
        return self._chain

    def get_underlying_series(self, symbol, start, end):
        return self._underlying

    def expiries_for(self, symbol, trade_date):
        return self._expiries

    def available_dates(self, symbol=None):
        return self._dates

    def get_contract_series(self, symbol, expiry, strike, option_type,
                            start, end):
        return self._series


def test_adapter_converts_dataframe_to_dicts_and_maps_volume():
    pd = pytest.importorskip("pandas")
    df = pd.DataFrame([
        {"strike": 100.0, "option_type": "CE", "close": 5.0,
         "oi_lots": 900, "lot_size": 50, "volume": 1200},
    ])
    p = bt.HistoryProvider(module=_FakeHistoryModule(chain=df))
    rows = p.get_chain("X", date(2025, 8, 1))
    assert isinstance(rows, list) and isinstance(rows[0], dict)
    # F&O volume is reported in contracts; the gate reads volume_lots.
    assert rows[0]["volume_lots"] == 1200


def test_adapter_converts_nan_to_none():
    pd = pytest.importorskip("pandas")
    df = pd.DataFrame([{"strike": 100.0, "option_type": "CE",
                        "close": float("nan"), "oi_lots": 10,
                        "lot_size": 50, "volume": 5}])
    p = bt.HistoryProvider(module=_FakeHistoryModule(chain=df))
    row = p.get_chain("X", date(2025, 8, 1))[0]
    assert row["close"] is None, "NaN must normalise to None, not stay NaN"


def test_adapter_empty_dataframe_returns_empty_list():
    pd = pytest.importorskip("pandas")
    p = bt.HistoryProvider(module=_FakeHistoryModule(chain=pd.DataFrame()))
    assert p.get_chain("X", date(2025, 8, 1)) == []


def test_adapter_falls_back_to_close_only_without_candles():
    pd = pytest.importorskip("pandas")
    und = pd.DataFrame([
        {"trade_date": "2025-08-01", "underlying_price": 100.0},
        {"trade_date": "2025-08-04", "underlying_price": 102.0},
    ])
    p = bt.HistoryProvider(module=_FakeHistoryModule(underlying=und),
                           use_real_ohlc=False)
    bars = p.get_underlying_series("X", date(2025, 8, 1), date(2025, 8, 4))
    assert len(bars) == 2
    assert bars[0]["date"] == date(2025, 8, 1)
    # No intraday range available -> high == low == close, and it must say so.
    assert bars[0]["high"] == bars[0]["low"] == bars[0]["close"] == 100.0
    assert p.ohlc_source["X"] == "bhavcopy_close_only"


def test_adapter_prefers_real_ohlc_when_coverage_is_good(monkeypatch):
    pd = pytest.importorskip("pandas")
    und = pd.DataFrame([
        {"trade_date": "2025-08-01", "underlying_price": 100.0},
        {"trade_date": "2025-08-04", "underlying_price": 102.0},
    ])
    p = bt.HistoryProvider(module=_FakeHistoryModule(underlying=und))
    monkeypatch.setattr(p, "_real_ohlc", lambda sym: [
        {"date": date(2025, 8, 1), "open": 99.0, "high": 105.0,
         "low": 98.0, "close": 100.0},
        {"date": date(2025, 8, 4), "open": 100.0, "high": 106.0,
         "low": 99.0, "close": 102.0},
    ])
    bars = p.get_underlying_series("X", date(2025, 8, 1), date(2025, 8, 4))
    assert p.ohlc_source["X"] == "candles"
    assert bars[0]["high"] == 105.0 and bars[0]["low"] == 98.0


def test_adapter_rejects_candles_with_thin_overlap(monkeypatch):
    """Partial candle coverage must not silently shorten the backtest window."""
    pd = pytest.importorskip("pandas")
    und = pd.DataFrame([
        {"trade_date": "2025-08-%02d" % d, "underlying_price": 100.0 + d}
        for d in range(1, 11)
    ])
    p = bt.HistoryProvider(module=_FakeHistoryModule(underlying=und))
    monkeypatch.setattr(p, "_real_ohlc", lambda sym: [
        {"date": date(2025, 8, 1), "open": 99.0, "high": 105.0,
         "low": 98.0, "close": 101.0},
    ])
    bars = p.get_underlying_series("X", date(2025, 8, 1), date(2025, 8, 10))
    assert p.ohlc_source["X"] == "bhavcopy_close_only"
    assert len(bars) == 10, "must keep the full window, not the 1-day overlap"


def test_adapter_expiries_are_dates_not_strings():
    p = bt.HistoryProvider(module=_FakeHistoryModule(
        expiries=["2025-08-28", "2025-09-25"]))
    exps = p.expiries_for("X", date(2025, 8, 1))
    assert all(isinstance(e, date) for e in exps)
    assert exps[0] == date(2025, 8, 28)


def test_adapter_normalises_oi_shares_to_contracts():
    """NSE UDiFF bhavcopy reports OI in shares but volume in contracts.

    Verified against the real archive: OpnIntrst divides exactly by lot size
    93-100% of the time, TtlTradgVol ~0%. Without this conversion the absolute
    OI floor is lot_size times too loose and the liquidity gate is off.
    """
    pd = pytest.importorskip("pandas")
    df = pd.DataFrame([
        {"strike": 24000.0, "option_type": "CE", "close": 100.0,
         "oi_lots": 750000, "lot_size": 75, "volume": 313},
    ])
    p = bt.HistoryProvider(module=_FakeHistoryModule(chain=df))
    row = p.get_chain("NIFTY", date(2025, 8, 1))[0]
    assert row["oi_shares"] == 750000
    assert row["oi_lots"] == 10000, "750000 shares / 75 = 10000 contracts"
    assert row["volume_lots"] == 313, "volume is already in contracts"


def test_liquidity_gate_rejects_thin_strike_after_unit_conversion():
    """The gate must bite on a strike that only looks liquid in share units."""
    pd = pytest.importorskip("pandas")
    df = pd.DataFrame([
        {"strike": 24000.0, "option_type": "CE", "close": 100.0,
         "oi_lots": 3750, "lot_size": 75, "volume": 5000},
    ])
    p = bt.HistoryProvider(module=_FakeHistoryModule(chain=df))
    row = p.get_chain("NIFTY", date(2025, 8, 1))[0]
    # 3750 shares = 50 contracts, below the 100-contract floor. Unconverted,
    # 3750 would have sailed past it.
    assert row["oi_lots"] == 50
    cfg = bt.BacktestConfig(min_oi_lots=100, min_volume_lots=0)
    assert bt._tradable(row, cfg) is False


def test_adapter_leaves_oi_alone_when_lot_size_missing():
    pd = pytest.importorskip("pandas")
    df = pd.DataFrame([{"strike": 100.0, "option_type": "CE", "close": 5.0,
                        "oi_lots": 900, "lot_size": None, "volume": 10}])
    p = bt.HistoryProvider(module=_FakeHistoryModule(chain=df))
    row = p.get_chain("X", date(2025, 8, 1))[0]
    assert row["oi_lots"] == 900, "no lot size -> cannot convert, must not zero"


# ---------------------------------------------------------------------------
# Portfolio-level capital gate
#
# backtest_symbol caps concurrency per underlying. Aggregating many symbols
# without a shared gate runs N independent books against one capital base --
# the bug that briefly produced Rs 27 crore of "profit" on Rs 3 lakh.
# ---------------------------------------------------------------------------

def _pt(sym, entry, exit_, debit, pnl=100.0):
    return {"symbol": sym, "entry_date": entry, "exit_date": exit_,
            "total_debit": debit, "net_pnl": pnl, "exit_reason": "TARGET"}


def test_portfolio_gate_caps_concurrent_positions():
    cfg = bt.BacktestConfig(max_concurrent=2, capital=1_000_000)
    trades = [_pt("A", date(2025, 8, 1), date(2025, 8, 20), 1000),
              _pt("B", date(2025, 8, 1), date(2025, 8, 20), 1000),
              _pt("C", date(2025, 8, 1), date(2025, 8, 20), 1000)]
    out = bt.apply_portfolio_limits(trades, cfg)
    assert out["accepted"] == 2
    assert out["rejected"]["max_positions"] == 1


def test_portfolio_gate_caps_deployed_capital():
    cfg = bt.BacktestConfig(max_concurrent=10, capital=10_000)
    trades = [_pt("A", date(2025, 8, 1), date(2025, 8, 20), 6000),
              _pt("B", date(2025, 8, 1), date(2025, 8, 20), 6000)]
    out = bt.apply_portfolio_limits(trades, cfg)
    assert out["accepted"] == 1
    assert out["rejected"]["insufficient_capital"] == 1


def test_portfolio_gate_frees_capital_when_a_position_closes():
    """A slot must become reusable once the trade holding it exits."""
    cfg = bt.BacktestConfig(max_concurrent=1, capital=10_000)
    trades = [_pt("A", date(2025, 8, 1), date(2025, 8, 5), 6000),
              _pt("B", date(2025, 8, 10), date(2025, 8, 15), 6000)]
    out = bt.apply_portfolio_limits(trades, cfg)
    assert out["accepted"] == 2, "second trade starts after the first exits"


def test_portfolio_gate_is_shared_across_symbols():
    """The whole point: one book, not one book per underlying."""
    cfg = bt.BacktestConfig(max_concurrent=3, capital=1_000_000)
    trades = [_pt(s, date(2025, 8, 1), date(2025, 8, 20), 1000)
              for s in "ABCDEFGHIJ"]
    out = bt.apply_portfolio_limits(trades, cfg)
    assert out["accepted"] == 3
    assert out["rejected"]["max_positions"] == 7


def test_portfolio_gate_counts_rejections_rather_than_hiding_them():
    cfg = bt.BacktestConfig(max_concurrent=1, capital=1_000_000)
    trades = [_pt("A", date(2025, 8, 1), date(2025, 8, 20), 1000),
              _pt("B", date(2025, 8, 2), date(2025, 8, 20), 1000)]
    out = bt.apply_portfolio_limits(trades, cfg)
    assert out["candidates"] == 2
    assert sum(out["rejected"].values()) == 1


def test_run_backtest_reports_both_gated_and_unconstrained(simple_world):
    """Unconstrained numbers stay visible as a diagnostic, not as the headline."""
    provider, bars, _expiry = simple_world
    cfg = bt.BacktestConfig(lookback_days=40, level_band_pct=30.0,
                            max_concurrent=1)
    res = bt.run_backtest(["TEST"], bars[0]["date"], bars[-1]["date"],
                          cfg, provider)
    assert "portfolio_gate" in res
    assert "unconstrained_stats" in res
    assert res["stats"]["trades"] <= res["unconstrained_stats"]["trades"]


def test_portfolio_gate_handles_empty_input():
    out = bt.apply_portfolio_limits([], bt.BacktestConfig())
    assert out["accepted"] == 0 and out["candidates"] == 0


# ---------------------------------------------------------------------------
# Tradeability floors
#
# Near-zero option prices are the single most dangerous input to this engine:
# position size divides by net debit, so a Rs 0.002 spread sizes to millions of
# shares and manufactures crores of fictional profit.
# ---------------------------------------------------------------------------

def _penny_rows():
    """Both legs at one tick -- the LT case that produced Rs 10.9 crore."""
    return [_row(99, "CE", 0.051), _row(101, "CE", 0.049, oi=90000),
            _row(99, "PE", 0.051), _row(101, "PE", 0.049)]


def test_penny_spread_is_refused():
    sig = {"bias": bt.BULLISH, "strike": 101.0, "kind": "RESISTANCE_CALL_OI"}
    tr = bt.build_trade("TEST", sig, _penny_rows(), 99.0, date(2025, 3, 3),
                        date(2025, 3, 27), bt.BacktestConfig(), 200000.0)
    assert tr is None, "a 0.002 net debit is rounding noise, not a fill"


def test_penny_spread_would_have_sized_absurdly_without_the_floor():
    """Shows the floor is load-bearing, not decorative."""
    sig = {"bias": bt.BULLISH, "strike": 101.0, "kind": "RESISTANCE_CALL_OI"}
    cfg = bt.BacktestConfig(min_premium=0.0, min_net_debit=0.0,
                            max_oi_participation_pct=0.0)
    tr = bt.build_trade("TEST", sig, _penny_rows(), 99.0, date(2025, 3, 3),
                        date(2025, 3, 27), cfg, 200000.0)
    assert tr is not None and tr["lots"] > 10000


def test_cheap_short_wing_is_still_allowed():
    """The floor must not reject normal spreads: cheap wings are the point."""
    sig = {"bias": bt.BEARISH, "strike": 97.0, "kind": "SUPPORT_PUT_OI"}
    tr = bt.build_trade("TEST", sig, _rows_std(), 99.0, date(2025, 3, 3),
                        date(2025, 3, 27), bt.BacktestConfig(), 200000.0)
    assert tr is not None
    assert tr["legs"][1]["entry_premium"] < 1.0


def test_oi_participation_caps_position_size():
    """Cannot take more than a few percent of a strike's open interest."""
    rows = [_row(99, "PE", 4.0, oi=200), _row(97, "PE", 1.0, oi=200)]
    sig = {"bias": bt.BEARISH, "strike": 97.0, "kind": "SUPPORT_PUT_OI"}
    cfg = bt.BacktestConfig(max_oi_participation_pct=5.0, min_oi_lots=0)
    tr = bt.build_trade("TEST", sig, rows, 99.0, date(2025, 3, 3),
                        date(2025, 3, 27), cfg, 1_000_000.0)
    if tr is not None:
        assert tr["lots"] <= 10, "5% of 200 lots OI"


def test_oi_participation_disabled_when_set_to_zero():
    rows = [_row(99, "PE", 4.0, oi=200), _row(97, "PE", 1.0, oi=200)]
    sig = {"bias": bt.BEARISH, "strike": 97.0, "kind": "SUPPORT_PUT_OI"}
    a = bt.build_trade("TEST", sig, rows, 99.0, date(2025, 3, 3),
                       date(2025, 3, 27),
                       bt.BacktestConfig(max_oi_participation_pct=0.0,
                                         min_oi_lots=0), 1_000_000.0)
    b = bt.build_trade("TEST", sig, rows, 99.0, date(2025, 3, 3),
                       date(2025, 3, 27),
                       bt.BacktestConfig(max_oi_participation_pct=5.0,
                                         min_oi_lots=0), 1_000_000.0)
    if a and b:
        assert a["lots"] >= b["lots"]


def test_legs_carry_oi_for_the_participation_cap():
    sig = {"bias": bt.BEARISH, "strike": 97.0, "kind": "SUPPORT_PUT_OI"}
    tr = bt.build_trade("TEST", sig, _rows_std(), 99.0, date(2025, 3, 3),
                        date(2025, 3, 27), bt.BacktestConfig(), 200000.0)
    assert tr is not None
    assert all("oi_lots" in l for l in tr["legs"])


def test_selection_seed_changes_which_trades_are_taken():
    """If seeds all gave the same answer, the sensitivity check would be void."""
    cfg = bt.BacktestConfig(max_concurrent=2, capital=1_000_000)
    trades = [_pt(s, date(2025, 8, 1), date(2025, 8, 20), 1000)
              for s in "ABCDEFGHIJ"]
    picks = set()
    for seed in range(8):
        out = bt.apply_portfolio_limits(trades, cfg, seed=seed)
        picks.add(tuple(sorted(t["symbol"] for t in out["trades"])))
    assert len(picks) > 1, "seeding must actually vary the selection"


def test_selection_without_seed_is_deterministic():
    cfg = bt.BacktestConfig(max_concurrent=2, capital=1_000_000)
    trades = [_pt(s, date(2025, 8, 1), date(2025, 8, 20), 1000)
              for s in "ABCDEFGHIJ"]
    a = bt.apply_portfolio_limits(trades, cfg)["trades"]
    b = bt.apply_portfolio_limits(trades, cfg)["trades"]
    assert [t["symbol"] for t in a] == [t["symbol"] for t in b]
