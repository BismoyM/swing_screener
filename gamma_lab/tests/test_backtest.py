"""Backtest-engine tests: entry timing, stops, exits, sizing, look-ahead.

The look-ahead tests are the important ones. A backtest that quietly uses
information from the future is worse than no backtest, because it produces a
confident wrong answer.
"""
import numpy as np
import pandas as pd
import pytest
from dataclasses import replace

import backtest as B
from config import GammaConfig


SESSIONS = [f"2024-01-{i:02d}" for i in range(1, 21)]


def _contract(dates, o, h, l, c, expiry="2024-01-25", strike=100.0,
              otype="CE", lot=50):
    return pd.DataFrame({
        "trade_date": dates, "open": o, "high": h, "low": l, "close": c,
        "expiry": [expiry] * len(dates), "strike": [strike] * len(dates),
        "option_type": [otype] * len(dates), "lot_size": [lot] * len(dates),
        "volume_lots": [5000] * len(dates), "oi_lots": [5000] * len(dates)})


def _signal(sig_date, entry_date, entry_open, sig_close=100.0,
            expiry="2024-01-25", strike=100.0, otype="CE", lot=50,
            vol=100000.0):
    return {"symbol": "TEST", "signal_date": sig_date, "option_type": otype,
            "expiry": expiry, "strike": strike, "dte": 10, "level": 100.0,
            "spot": 100.0, "spot_move_pct": 1.0, "oi_lots": 5000.0,
            "oi_change_pct": -20.0, "wall_ratio": 2.0, "volume_lots": vol,
            "volume_mult": 3.0, "signal_close": sig_close, "lot_size": lot,
            "entry_date": entry_date, "entry_open": entry_open}


# ── entry timing / look-ahead ──────────────────────────────────────────────
def test_entry_is_next_session_open_not_signal_close():
    """THE central honesty test: EOD OI cannot trade on the same session."""
    cfg = GammaConfig(slippage_pct=0.0)
    dates = SESSIONS[:5]
    ser = _contract(dates, [50, 60, 70, 80, 90], [55, 65, 75, 85, 95],
                    [45, 55, 65, 75, 85], [52, 62, 72, 82, 92])
    sig = _signal(dates[1], dates[2], 70.0, sig_close=62.0)
    tr = B.simulate_trades([sig], {("2024-01-25", 100.0, "CE"): ser}, cfg, SESSIONS)
    assert len(tr) == 1
    assert tr[0]["entry_date"] == dates[2]
    assert tr[0]["entry_price"] == pytest.approx(70.0)


def test_lookahead_probe_fills_at_signal_close():
    """The deliberate-bias switch must actually change the fill."""
    cfg = GammaConfig(slippage_pct=0.0, lookahead_probe=True)
    dates = SESSIONS[:5]
    ser = _contract(dates, [50, 60, 70, 80, 90], [55, 65, 75, 85, 95],
                    [45, 55, 65, 75, 85], [52, 62, 72, 82, 92])
    sig = _signal(dates[1], dates[2], 70.0, sig_close=62.0)
    tr = B.simulate_trades([sig], {("2024-01-25", 100.0, "CE"): ser}, cfg, SESSIONS)
    assert tr[0]["entry_date"] == dates[1]
    assert tr[0]["entry_price"] == pytest.approx(62.0)


def test_entry_skipped_when_next_session_is_not_consecutive():
    """A contract that did not trade the very next session cannot be entered."""
    cfg = GammaConfig(slippage_pct=0.0)
    dates = [SESSIONS[1], SESSIONS[5]]
    ser = _contract(dates, [60, 70], [65, 75], [55, 65], [62, 72])
    sig = _signal(SESSIONS[1], SESSIONS[5], 70.0)
    assert B.simulate_trades([sig], {("2024-01-25", 100.0, "CE"): ser},
                             cfg, SESSIONS) == []


def test_future_bars_do_not_change_entry_or_stop():
    """Mutating bars after entry must leave entry price and stop untouched."""
    cfg = GammaConfig(slippage_pct=0.0, stop_swing_k=1, stop_swing_lookback=10)
    dates = SESSIONS[:8]
    ser = _contract(dates, [50, 40, 45, 55, 60, 65, 70, 75],
                    [55, 45, 50, 60, 65, 70, 75, 80],
                    [48, 30, 43, 52, 58, 62, 68, 72],
                    [52, 42, 48, 58, 62, 68, 72, 78])
    sig = _signal(dates[3], dates[4], 60.0)
    a = B.simulate_trades([sig], {("2024-01-25", 100.0, "CE"): ser},
                          cfg, SESSIONS)[0]
    ser2 = ser.copy()
    ser2.loc[5:, ["open", "high", "low", "close"]] = 9999.0
    b = B.simulate_trades([sig], {("2024-01-25", 100.0, "CE"): ser2},
                          cfg, SESSIONS)[0]
    assert a["entry_price"] == pytest.approx(b["entry_price"])
    assert a["stop"] == pytest.approx(b["stop"])


# ── stop behaviour ─────────────────────────────────────────────────────────
def test_stop_triggers_on_bar_low():
    cfg = GammaConfig(slippage_pct=0.0, stop_trigger="low", stop_swing_k=1,
                      stop_swing_lookback=10, skip_if_stop_above_entry=False)
    dates = SESSIONS[:6]
    ser = _contract(dates, [50, 40, 45, 60, 60, 60], [55, 45, 50, 65, 62, 62],
                    [48, 30, 43, 55, 10, 10], [52, 42, 48, 60, 12, 12])
    sig = _signal(dates[2], dates[3], 60.0)
    tr = B.simulate_trades([sig], {("2024-01-25", 100.0, "CE"): ser},
                           cfg, SESSIONS)[0]
    assert tr["exit_reason"] == "stop"
    assert tr["exit_price"] == pytest.approx(tr["stop"])


def test_close_trigger_survives_an_intraday_wick():
    """The two stop triggers must genuinely bracket intrabar uncertainty."""
    dates = SESSIONS[:6]
    ser = _contract(dates, [50, 40, 45, 60, 60, 60], [55, 45, 50, 65, 80, 90],
                    [48, 30, 43, 55, 10, 70], [52, 42, 48, 60, 78, 88])
    sig = _signal(dates[2], dates[3], 60.0)
    kw = dict(slippage_pct=0.0, stop_swing_k=1, stop_swing_lookback=10,
              skip_if_stop_above_entry=False)
    low = B.simulate_trades([sig], {("2024-01-25", 100.0, "CE"): ser},
                            GammaConfig(stop_trigger="low", **kw), SESSIONS)[0]
    close = B.simulate_trades([sig], {("2024-01-25", 100.0, "CE"): ser},
                              GammaConfig(stop_trigger="close", **kw), SESSIONS)[0]
    assert low["exit_reason"] == "stop"
    assert close["exit_reason"] != "stop"
    assert close["exit_price"] > low["exit_price"]


def test_trade_skipped_when_option_below_its_prior_swing_low():
    """Source's stop level has already broken -> the setup is void."""
    cfg = GammaConfig(slippage_pct=0.0, stop_swing_k=1, stop_swing_lookback=10,
                      skip_if_stop_above_entry=True)
    dates = SESSIONS[:6]
    ser = _contract(dates, [100, 90, 95, 20, 20, 20], [105, 95, 100, 25, 25, 25],
                    [98, 80, 93, 18, 18, 18], [102, 92, 98, 22, 22, 22])
    sig = _signal(dates[2], dates[3], 20.0)
    assert B.simulate_trades([sig], {("2024-01-25", 100.0, "CE"): ser},
                             cfg, SESSIONS) == []


def test_stop_is_bounded_by_max_pct():
    cfg = GammaConfig(slippage_pct=0.0, stop_max_pct=50.0, stop_swing_k=1,
                      stop_swing_lookback=10, skip_if_stop_above_entry=False)
    dates = SESSIONS[:6]
    ser = _contract(dates, [50, 40, 45, 100, 100, 100],
                    [55, 45, 50, 105, 105, 105], [48, 1, 43, 95, 95, 95],
                    [52, 42, 48, 100, 100, 100])
    sig = _signal(dates[2], dates[3], 100.0)
    tr = B.simulate_trades([sig], {("2024-01-25", 100.0, "CE"): ser},
                           cfg, SESSIONS)[0]
    assert tr["stop"] >= 100.0 * 0.5 - 1e-9


# ── time exits ─────────────────────────────────────────────────────────────
@pytest.mark.parametrize("variant,hold", [("stop_1d", 1), ("stop_2d", 2)])
def test_time_exit_variants_hold_expected_sessions(variant, hold):
    cfg = GammaConfig(slippage_pct=0.0, exit_variant=variant, stop_swing_k=1,
                      stop_swing_lookback=10, skip_if_stop_above_entry=False,
                      stop_max_pct=90.0)
    dates = SESSIONS[:10]
    n = len(dates)
    ser = _contract(dates, [50] * n, [200] * n, [49] * n, [100] * n)
    sig = _signal(dates[2], dates[3], 50.0)
    tr = B.simulate_trades([sig], {("2024-01-25", 100.0, "CE"): ser},
                           cfg, SESSIONS)[0]
    assert tr["exit_reason"] == "time_%dd" % hold
    # The ENTRY session counts as the first session held, so an N-session hold
    # exits on the (N-1)th session after entry: stop_1d exits on the entry bar
    # itself, stop_2d on the following session. The previous assertion here
    # encoded an off-by-one (exit one session too late) and was the reason the
    # bug survived; see GAMMA_INDEPENDENT_AUDIT.md finding 4.
    assert tr["exit_date"] == dates[3 + hold - 1]


def test_stop_only_variant_ignores_time_limit():
    """stop_only must exit on the stop or at expiry, never on a clock."""
    cfg = GammaConfig(slippage_pct=0.0, exit_variant="stop_only", stop_swing_k=1,
                      stop_swing_lookback=10, skip_if_stop_above_entry=False,
                      stop_max_pct=90.0)
    dates = SESSIONS[:10]
    n = len(dates)
    ser = _contract(dates, [50] * n, [200] * n, [49] * n, [100] * n)
    sig = _signal(dates[2], dates[3], 50.0)
    tr = B.simulate_trades([sig], {("2024-01-25", 100.0, "CE"): ser},
                           cfg, SESSIONS)[0]
    assert not str(tr["exit_reason"]).startswith("time_")


def test_expiry_settles_at_intrinsic_not_stale_close():
    """A stale expiry-day close must not be used as the exit price."""
    dates = SESSIONS[:6]
    n = len(dates)
    # close is a stale Rs 80 premium; true intrinsic is spot 1010 - strike 1000
    ser = _contract(dates, [50] * n, [200] * n, [49] * n, [80] * n)
    ser["expiry"] = dates[4]
    sig = _signal(dates[2], dates[3], 50.0)
    sig["expiry"] = dates[4]
    sig["strike"] = 1000.0
    und = {d: 1010.0 for d in dates}
    common = dict(slippage_pct=0.0, exit_variant="stop_only", stop_swing_k=1,
                  stop_swing_lookback=10, skip_if_stop_above_entry=False,
                  stop_max_pct=90.0)
    key = (dates[4], 1000.0, "CE")
    intr = B.simulate_trades([sig], {key: ser},
                             GammaConfig(expiry_settle_mode="intrinsic", **common),
                             SESSIONS, und_close=und)[0]
    stale = B.simulate_trades([sig], {key: ser},
                              GammaConfig(expiry_settle_mode="close", **common),
                              SESSIONS, und_close=und)[0]
    assert intr["exit_reason"] == "expiry"
    assert intr["exit_price"] == pytest.approx(10.0)
    assert stale["exit_price"] == pytest.approx(80.0)


def test_expiry_takes_priority_over_time_exit():
    """When both fall on one bar, expiry settlement must win."""
    dates = SESSIONS[:6]
    n = len(dates)
    ser = _contract(dates, [50] * n, [200] * n, [49] * n, [80] * n)
    ser["expiry"] = dates[4]
    sig = _signal(dates[2], dates[3], 50.0)
    sig["expiry"] = dates[4]
    sig["strike"] = 1000.0
    cfg = GammaConfig(slippage_pct=0.0, exit_variant="stop_2d", stop_swing_k=1,
                      stop_swing_lookback=10, skip_if_stop_above_entry=False,
                      stop_max_pct=90.0, max_hold_days=10)
    tr = B.simulate_trades([sig], {(dates[4], 1000.0, "CE"): ser}, cfg,
                           SESSIONS, und_close={d: 1010.0 for d in dates})[0]
    assert tr["exit_date"] <= dates[4]


def test_position_never_carried_past_expiry():
    cfg = GammaConfig(slippage_pct=0.0, exit_variant="stop_2d", stop_swing_k=1,
                      stop_swing_lookback=10, skip_if_stop_above_entry=False,
                      stop_max_pct=90.0)
    dates = SESSIONS[:8]
    n = len(dates)
    exp = dates[4]
    ser = _contract(dates, [50] * n, [200] * n, [49] * n, [100] * n, expiry=exp)
    sig = _signal(dates[2], dates[3], 50.0, expiry=exp)
    tr = B.simulate_trades([sig], {(exp, 100.0, "CE"): ser}, cfg, SESSIONS)[0]
    assert tr["exit_date"] <= exp
    assert tr["exit_reason"] == "expiry"


# ── slippage ───────────────────────────────────────────────────────────────
def test_slippage_is_adverse_on_both_legs():
    dates = SESSIONS[:8]
    n = len(dates)
    ser = _contract(dates, [50] * n, [200] * n, [49] * n, [100] * n)
    sig = _signal(dates[2], dates[3], 50.0)
    kw = dict(exit_variant="stop_1d", stop_swing_k=1, stop_swing_lookback=10,
              skip_if_stop_above_entry=False, stop_max_pct=90.0)
    clean = B.simulate_trades([sig], {("2024-01-25", 100.0, "CE"): ser},
                              GammaConfig(slippage_pct=0.0, **kw), SESSIONS)[0]
    slipped = B.simulate_trades([sig], {("2024-01-25", 100.0, "CE"): ser},
                                GammaConfig(slippage_pct=5.0, **kw), SESSIONS)[0]
    assert slipped["entry_price"] > clean["entry_price"]
    assert slipped["exit_price"] < clean["exit_price"]


# ── sizing / portfolio ─────────────────────────────────────────────────────
def _cand(entry_date, entry=100.0, stop=80.0, exit_p=120.0, lot=50,
          vol=100000.0, sym="TEST"):
    return {"symbol": sym, "signal_date": entry_date, "option_type": "CE",
            "expiry": "2024-01-25", "strike": 100.0, "dte": 10, "level": 100.0,
            "spot": 100.0, "oi_lots": 5000.0, "oi_change_pct": -20.0,
            "wall_ratio": 2.0, "volume_lots": vol, "volume_mult": 3.0,
            "spot_move_pct": 1.0, "entry_date": entry_date,
            "exit_date": entry_date, "entry_price": entry, "exit_price": exit_p,
            "raw_entry": entry, "stop": stop, "risk_per_unit": entry - stop,
            "lot_size": lot, "exit_reason": "time_1d", "mae_pct": -5.0,
            "mfe_pct": 20.0, "signal_volume_lots": vol}


def test_fixed_risk_sizing_respects_risk_budget():
    cfg = GammaConfig(sizing="fixed_risk", risk_pct=2.0,
                      starting_capital=1000000.0, apply_costs=False)
    df, _, _nav = B.run_portfolio([_cand("2024-01-05")], cfg)
    # risk/lot = (100-80)*50 = 1000; budget = 2% of 10L = 20000 -> 20 lots
    assert int(df["lots"].iloc[0]) == 20


def test_fixed_capital_sizing_ignores_equity():
    cfg = GammaConfig(sizing="fixed_capital", fixed_notional=20000.0,
                      starting_capital=1000000.0, apply_costs=False)
    df, _, _nav = B.run_portfolio([_cand("2024-01-05")], cfg)
    assert int(df["lots"].iloc[0]) == 4        # 20000 // (100*50)


def test_compounding_sizing_grows_with_equity():
    cfg = GammaConfig(sizing="compounding", max_position_pct=25.0,
                      starting_capital=100000.0, apply_costs=False,
                      max_trades_per_day=10, max_concurrent=10)
    cands = [_cand("2024-01-%02d" % d) for d in range(5, 12)]
    df, _, _nav = B.run_portfolio(cands, cfg)
    assert df["lots"].iloc[-1] > df["lots"].iloc[0]
    assert df["equity_after"].is_monotonic_increasing


def test_single_lot_allowed_when_affordable():
    cfg = GammaConfig(sizing="fixed_risk", risk_pct=0.01,
                      starting_capital=100000.0, allow_single_lot=True,
                      apply_costs=False)
    df, _, _nav = B.run_portfolio([_cand("2024-01-05")], cfg)
    assert int(df["lots"].iloc[0]) == 1


def test_unaffordable_lot_is_rejected_not_silently_resized():
    cfg = GammaConfig(sizing="fixed_risk", starting_capital=5000.0,
                      allow_single_lot=True, max_trade_risk_pct=5.0,
                      apply_costs=False)
    df, rej, _nav = B.run_portfolio([_cand("2024-01-05")], cfg)
    assert df.empty
    assert rej.get("lot_unaffordable") == 1


def test_volume_participation_caps_position():
    cfg = GammaConfig(sizing="compounding", starting_capital=100000000.0,
                      max_volume_participation=2.0, apply_costs=False)
    df, _, _nav = B.run_portfolio([_cand("2024-01-05", vol=1000.0)], cfg)
    assert int(df["lots"].iloc[0]) == 20       # 2% of 1000 lots


def test_illiquid_contract_rejected_by_volume_cap():
    cfg = GammaConfig(max_volume_participation=2.0, apply_costs=False)
    df, rej, _nav = B.run_portfolio([_cand("2024-01-05", vol=10.0)], cfg)
    assert df.empty
    assert rej.get("illiquid_vol_cap") == 1


def test_max_trades_per_day_enforced():
    cfg = GammaConfig(max_trades_per_day=2, max_concurrent=10,
                      starting_capital=10000000.0, apply_costs=False)
    cands = [_cand("2024-01-05", sym=f"S{i}") for i in range(5)]
    df, rej, _nav = B.run_portfolio(cands, cfg)
    assert len(df) == 2
    assert rej.get("max_trades_per_day") == 3


def test_costs_reduce_net_pnl():
    kw = dict(sizing="fixed_capital", fixed_notional=50000.0,
              starting_capital=1000000.0)
    gross, _, _nav = B.run_portfolio([_cand("2024-01-05")],
                               GammaConfig(apply_costs=False, **kw))
    net, _, _nav = B.run_portfolio([_cand("2024-01-05")],
                             GammaConfig(apply_costs=True, **kw))
    assert net["net_pnl"].iloc[0] < gross["net_pnl"].iloc[0]
    assert net["charges"].iloc[0] > 0


def test_equity_is_path_dependent_and_recorded():
    cfg = GammaConfig(sizing="fixed_capital", fixed_notional=20000.0,
                      starting_capital=100000.0, apply_costs=False,
                      max_trades_per_day=10, max_concurrent=10)
    cands = [_cand("2024-01-%02d" % d) for d in range(5, 9)]
    df, _, _nav = B.run_portfolio(cands, cfg)
    assert df["equity_after"].iloc[-1] == pytest.approx(
        cfg.starting_capital + df["net_pnl"].sum())


def test_signal_fingerprint_ignores_sizing_but_tracks_thresholds():
    """Cache key must separate signal params from portfolio params."""
    a = GammaConfig(sizing="fixed_risk")
    b = GammaConfig(sizing="compounding")
    c = GammaConfig(sizing="fixed_risk", oi_decline_pct=25.0)
    assert B.signal_fingerprint(a) == B.signal_fingerprint(b)
    assert B.signal_fingerprint(a) != B.signal_fingerprint(c)


def test_unit_sizing_is_path_independent():
    """Unit sizing must not let the equity path change which trades fill."""
    cfg = GammaConfig(sizing="unit", starting_capital=100000.0,
                      apply_costs=False, max_trades_per_day=10,
                      max_concurrent=10)
    win = [_cand("2024-01-%02d" % d, exit_p=120.0) for d in range(5, 10)]
    lose = [_cand("2024-01-%02d" % d, exit_p=1.0) for d in range(5, 10)]
    a, _, _nav = B.run_portfolio(lose + win, cfg)
    b, _, _nav = B.run_portfolio(win + lose, cfg)
    assert len(a) == len(b) == 10
    assert set(a["lots"]) == {1}


def test_unit_sizing_is_not_truncated_by_ruin():
    """A capital-bound run stops at ruin; the signal view must not."""
    cands = [_cand("2024-01-%02d" % d, entry=1000.0, exit_p=1.0, lot=500)
             for d in range(5, 12)]
    unit, _, _nav = B.run_portfolio(cands, GammaConfig(
        sizing="unit", starting_capital=100000.0, apply_costs=False,
        max_trades_per_day=10, max_concurrent=10))
    bound, rej, _nav = B.run_portfolio(cands, GammaConfig(
        sizing="compounding", starting_capital=100000.0, apply_costs=False,
        max_trades_per_day=10, max_concurrent=10))
    assert len(unit) == 7
    assert len(bound) < 7


def test_drawdown_uses_recorded_equity_path():
    import metrics as M
    cfg = GammaConfig(sizing="unit", starting_capital=100000.0,
                      apply_costs=False, max_trades_per_day=10,
                      max_concurrent=10)
    cands = [_cand("2024-01-05", exit_p=50.0), _cand("2024-01-06", exit_p=200.0)]
    df, _, _nav = B.run_portfolio(cands, cfg)
    s = M.summarise(df, cfg.starting_capital)
    assert s["max_dd_pct"] < 0


# ── event-driven portfolio engine (independent audit fixes) ────────────────
def _c2(entry, exit_d, entry_p=100.0, exit_p=120.0, lot=50, sym="TEST",
        vol=100000.0, stop=80.0):
    c = _cand(entry, entry=entry_p, stop=stop, exit_p=exit_p, lot=lot,
              vol=vol, sym=sym)
    c["exit_date"] = exit_d
    c["mtm"] = [(entry, entry_p), (exit_d, exit_p)]
    return c


def test_sizing_never_uses_future_exit_pnl():
    """AUDIT FINDING 1. A trade that has not yet closed must not fund the next.

    Trade A enters 01-05 and exits 01-10 with a huge profit. Trade B enters
    01-08, while A is still open. B must be sized from the pre-A-exit account,
    so its size must equal the size it would get if A had never existed.
    """
    cfg = GammaConfig(sizing="fixed_risk", slippage_pct=0.0, apply_costs=False,
                      starting_capital=100000.0, risk_pct=2.0,
                      allow_single_lot=False, max_position_pct=100.0)
    a = _c2("2024-01-05", "2024-01-10", entry_p=10.0, exit_p=5000.0, sym="AAA", stop=8.0)
    b = _c2("2024-01-08", "2024-01-09", entry_p=10.0, exit_p=12.0, sym="BBB", stop=8.0)
    both, _, _ = B.run_portfolio([a, b], cfg)
    alone, _, _ = B.run_portfolio([b], cfg)
    lots_b = int(both[both["symbol"] == "BBB"]["lots"].iloc[0])
    assert lots_b == int(alone["lots"].iloc[0])


def test_position_exiting_today_still_occupies_a_slot():
    """A position exiting at today's CLOSE is open at today's OPEN."""
    cfg = GammaConfig(sizing="unit", max_concurrent=1, max_trades_per_day=9,
                      slippage_pct=0.0, apply_costs=False)
    a = _c2("2024-01-05", "2024-01-08", sym="AAA")
    b = _c2("2024-01-08", "2024-01-09", sym="BBB")
    df, rej, _ = B.run_portfolio([a, b], cfg)
    assert len(df) == 1
    assert rej.get("max_concurrent") == 1


def test_premium_is_paid_from_cash_at_entry():
    """Long premium must be debited at entry, not netted at exit."""
    cfg = GammaConfig(sizing="unit", starting_capital=6000.0,
                      slippage_pct=0.0, apply_costs=False,
                      max_concurrent=9, max_trades_per_day=9)
    _, _, nav = B.run_portfolio(
        [_c2("2024-01-05", "2024-01-09", entry_p=100.0, exit_p=100.0, lot=50)],
        cfg)
    day1 = nav[nav["date"] == "2024-01-05"].iloc[0]
    assert day1["cash"] == pytest.approx(1000.0)      # 6000 - 100*50
    assert day1["nav"] == pytest.approx(6000.0)       # cash + mark


def test_cash_constraint_blocks_unaffordable_premium():
    cfg = GammaConfig(sizing="fixed_risk", starting_capital=1000.0,
                      slippage_pct=0.0, apply_costs=False,
                      allow_single_lot=True, max_trade_risk_pct=100.0,
                      max_position_pct=100.0)
    df, rej, _ = B.run_portfolio(
        [_c2("2024-01-05", "2024-01-08", entry_p=500.0, lot=50)], cfg)
    assert df.empty
    assert rej.get("insufficient_cash") or rej.get("lot_unaffordable")


def test_nav_series_marks_open_positions_daily():
    """Drawdown must see a position losing value while still open."""
    cfg = GammaConfig(sizing="unit", starting_capital=100000.0,
                      slippage_pct=0.0, apply_costs=False)
    c = _c2("2024-01-05", "2024-01-09", entry_p=100.0, exit_p=100.0, lot=50, stop=80.0)
    c["mtm"] = [("2024-01-05", 100.0), ("2024-01-08", 10.0),
                ("2024-01-09", 100.0)]
    _, _, nav = B.run_portfolio([c], cfg)
    mid = nav[nav["date"] == "2024-01-08"].iloc[0]
    assert mid["nav"] < 100000.0            # the open loss is visible
    assert mid["open_positions"] == 1


def test_entry_rank_changes_which_candidate_survives_a_cap():
    """AUDIT FINDING 2: capacity ties are broken economically, not by name."""
    cfg = GammaConfig(sizing="unit", max_trades_per_day=1, entry_rank="volume",
                      slippage_pct=0.0, apply_costs=False)
    z = _c2("2024-01-05", "2024-01-08", sym="ZZZ", vol=900000.0)
    a = _c2("2024-01-05", "2024-01-08", sym="AAA", vol=1000.0)
    df, _, _ = B.run_portfolio([a, z], cfg)
    assert list(df["symbol"]) == ["ZZZ"]
    alpha, _, _ = B.run_portfolio([a, z], replace(cfg, entry_rank="symbol"))
    assert list(alpha["symbol"]) == ["AAA"]


def test_strict_fixed_risk_never_exceeds_risk_budget():
    """AUDIT FINDING 3: allow_single_lot=False must honour risk_pct exactly."""
    cfg = GammaConfig(sizing="fixed_risk", starting_capital=100000.0,
                      risk_pct=2.0, allow_single_lot=False,
                      slippage_pct=0.0, apply_costs=False,
                      max_position_pct=100.0)
    # one lot risks (300-100)*50 = 10,000 = 10% of equity -> must be rejected
    df, rej, _ = B.run_portfolio(
        [_c2("2024-01-05", "2024-01-08", entry_p=300.0, stop=100.0, lot=50)],
        cfg)
    assert df.empty and rej.get("lot_unaffordable") == 1
    loose, _, _ = B.run_portfolio(
        [_c2("2024-01-05", "2024-01-08", entry_p=300.0, stop=100.0, lot=50)],
        replace(cfg, allow_single_lot=True, max_trade_risk_pct=15.0))
    assert len(loose) == 1 and bool(loose["over_risk_budget"].iloc[0])


def test_equity_after_follows_exit_chronology():
    """AUDIT FINDING 6: realised equity accrues at EXIT, not at entry."""
    cfg = GammaConfig(sizing="unit", slippage_pct=0.0, apply_costs=False,
                      max_concurrent=9, max_trades_per_day=9)
    slow_win = _c2("2024-01-05", "2024-01-15", entry_p=10.0, exit_p=60.0,
                   sym="AAA", stop=8.0)
    fast_loss = _c2("2024-01-08", "2024-01-09", entry_p=10.0, exit_p=1.0,
                    sym="BBB", stop=8.0)
    df, _, _ = B.run_portfolio([slow_win, fast_loss], cfg)
    assert list(df["exit_date"]) == sorted(df["exit_date"])
    assert df["equity_after"].iloc[0] < cfg.starting_capital
