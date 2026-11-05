"""
tests_optkit.py -- pytest suite for optkit (research_lab/options_r5/kit).

ai_assisted: true

Run:
  cd /root/Bismoy_new/bismoy/swing_screener && HOME=/root/Bismoy_new/bismoy nice -n 10 \
      venv/bin/python3 -B -m pytest -q research_lab/options_r5/kit/tests_optkit.py -p no:cacheprovider
Unit tests use synthetic chains on the real NSE session calendar; data tests use the cached
chains/features when they exist (skipped otherwise); the round-3 reproduction test is marked slow
(~40 s) and runs by default.
"""
import math
import os
import sys

import numpy as np
import pandas as pd
import pytest

KIT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, KIT)
import optkit as ok                                          # noqa: E402


# ---------------------------------------------------------------------------------------- helpers
def make_chain(rows):
    """rows: dicts with d, e, K, o and optional settle/vol/oi_lots/lot/mark/trade/trade_loose/s_pcp."""
    recs = []
    for r in rows:
        x = dict(d=r["d"], e=r["e"], e_raw=r["e"], K=float(r["K"]), o=np.int8(r["o"]), settle=float(r["settle"]),
                 close=float(r["settle"]), high=float(r["settle"]), low=float(r["settle"]),
                 vol=float(r.get("vol", 1000.0)), oi_lots=float(r.get("oi_lots", 1000.0)),
                 lot=float(r.get("lot", 100.0)), lot_raw=float(r.get("lot", 100.0)),
                 nsess=np.int16(ok.n_sessions(r["d"], r["e"])), dte=np.int16(ok.dte(r["d"], r["e"])),
                 fwd=float(r.get("s_pcp", 1000.0)), s_pcp=float(r.get("s_pcp", 1000.0)),
                 noarb=True, pcp_ok=True, has_pair=True, pcp_dev=0.0, in_range=True, stale=False,
                 iv_ref=True, iv_ok=True, mark=bool(r.get("mark", True)), trade=bool(r.get("trade", True)),
                 trade_loose=bool(r.get("trade_loose", r.get("trade", True))), iv=0.2, delta=0.3,
                 monthly=True, ca=False)
        recs.append(x)
    return pd.DataFrame(recs)[ok.CHAIN_COLUMNS]


def spread_rows(dates, e, short_px, long_px, Ks=(950.0, 900.0), o=1, **kw):
    """bull put spread quotes: short K[0], long K[1] with per-date settles"""
    rows = []
    for d, sp, lp in zip(dates, short_px, long_px):
        rows.append(dict(d=d, e=e, K=Ks[0], o=o, settle=sp, **kw))
        rows.append(dict(d=d, e=e, K=Ks[1], o=o, settle=lp, **kw))
    return rows


def meta_for(dates, monthly, fsp=None, ca=None, spot=1000.0, profile="kit"):
    return dict(profile=profile, dates=list(dates), monthly=list(monthly), fsp=fsp or {},
                contracts=[dict(e=e, ca_dates=(ca or {}).get(e, []), lot_revisions=[]) for e in monthly],
                spot={d: spot for d in dates})


MAR = ["2024-03-11", "2024-03-12", "2024-03-13", "2024-03-14", "2024-03-15", "2024-03-18", "2024-03-19",
       "2024-03-20", "2024-03-21", "2024-03-22", "2024-03-26", "2024-03-27"]
E_MAR = "2024-03-28"
PUT_SPREAD = [(E_MAR, 950.0, "PE", -1), (E_MAR, 900.0, "PE", +1)]


# ---------------------------------------------------------------------------------------- calendar
def test_sessions_include_yahoo_only_days():
    s = set(ok.sessions())
    assert "2021-03-30" in s and "2025-02-01" in s          # missing from the bhavcopy set
    assert "2024-03-25" not in s and "2024-03-29" not in s  # Holi, Good Friday


def test_n_sessions_and_shift():
    assert ok.n_sessions("2024-03-21", E_MAR) == 4          # 22, 26, 27, 28 (25 Holi)
    assert ok.n_sessions(E_MAR, E_MAR) == 0
    assert ok.shift_session(E_MAR, -4) == "2024-03-21"
    v = ok.n_sessions(np.array(["2024-03-20", "2024-03-21"]), np.array([E_MAR, E_MAR]))
    assert list(v) == [5, 4]
    assert abs(float(ok.trading_T("2024-03-21", E_MAR)) - 4 / 252) < 1e-12


# ---------------------------------------------------------------------------------------- pricing
def test_ndtr_matches_math_erfc():
    x = np.linspace(-37, 37, 20001)
    ref = np.array([0.5 * math.erfc(-v / math.sqrt(2)) for v in x])
    got = ok.ndtr(x)
    m = ref > 1e-300
    assert np.max(np.abs(got[m] - ref[m]) / ref[m]) < 1e-12


def test_black76_put_call_parity_and_bounds():
    F, K, T, s, dc = 1000.0, np.array([800.0, 1000.0, 1300.0]), 21 / 252, 0.3, math.exp(-0.065 * 30 / 365)
    c = ok.b76_price(F, K, T, s, dc, True)
    p = ok.b76_price(F, K, T, s, dc, False)
    assert np.allclose(c - p, dc * (F - K), atol=1e-9)
    assert np.all(ok.b76_price(F, K, T, 0.0, dc, True) == dc * np.maximum(F - K, 0))


@pytest.mark.parametrize("ns", [1, 2, 3, 5, 21, 63])
def test_iv_round_trip_grid_including_deep_otm(ns):
    T = ns / 252.0
    dc = math.exp(-0.065 * ns * 365 / 252 / 365)
    F = 1000.0
    sig = np.repeat([0.08, 0.2, 0.5, 1.0, 2.0], 41)
    sd = sig * math.sqrt(T)
    z = np.tile(np.linspace(-4.0, 4.0, 41), 5)               # strikes out to +/- 4 SD (deep OTM)
    K = F * np.exp(z * sd)
    for is_call in (True, False):
        p = ok.b76_price(F, K, T, sig, dc, is_call)
        iv = ok.b76_iv(p, F, K, T, dc, is_call)
        tv = p - dc * np.maximum((F - K) if is_call else (K - F), 0)
        m = tv > 1e-9 * F                                    # time value above ~1e-9 of the forward
        assert np.isnan(iv[m]).sum() == 0
        assert np.nanmax(np.abs(iv[m] - sig[m])) < 1e-6


def test_iv_nan_outside_bounds_and_spot_equivalence():
    F, K, T, dc = 1000.0, 900.0, 5 / 252, 0.999
    intr = dc * (F - K)
    assert np.isnan(ok.b76_iv(intr - 0.01, F, K, T, dc, True))          # below intrinsic
    assert np.isnan(ok.b76_iv(dc * F + 1, F, K, T, dc, True))           # above the upper bound
    assert np.isnan(ok.b76_iv(-1.0, F, K, T, dc, True))
    S, r, Tc = 1000.0, 0.065, 10 / 365
    px = ok.b76_price(S * math.exp(r * Tc), 1020.0, Tc, 0.25, math.exp(-r * Tc), True)
    assert abs(float(ok.bs_iv_spot(px, S, 1020.0, Tc, r, True)) - 0.25) < 1e-8


# ---------------------------------------------------------------------------------------- costs
def _manual_order(price, units, d, side):
    r = ok.gl_costs.rates_for(d)
    val = price * units
    exch, sebi = r["exch"] * val, r["sebi"] * val
    stt = r["stt_sell"] * val if side == "SELL" else 0.0
    if side == "SELL" and d >= "2026-04-01":
        stt = 0.0015 * val
    stamp = r["stamp_buy"] * val if side == "BUY" else 0.0
    return 20.0 + exch + sebi + stt + stamp + 0.18 * (20.0 + exch + sebi)


@pytest.mark.parametrize("d", ["2022-06-01", "2023-06-01", "2024-06-01", "2025-06-01", "2026-06-01"])
@pytest.mark.parametrize("side", ["BUY", "SELL"])
def test_order_charges_schedule(d, side):
    assert abs(ok.order_charges(123.45, 750, d, side) - _manual_order(123.45, 750, d, side)) < 0.01


def test_exercise_stt_and_slippage():
    assert ok.exercise_stt(100.0, 75, "2025-01-30") == pytest.approx(0.00125 * 7500)
    assert ok.exercise_stt(100.0, 75, "2026-05-26") == pytest.approx(0.0015 * 7500)
    assert ok.exercise_stt(0.0, 75, "2025-01-30") == 0.0
    assert ok.slip_fill(10.0, "BUY", "index") == pytest.approx(10.10)
    assert ok.slip_fill(2.0, "SELL", "index") == pytest.approx(1.95)            # floor Rs0.05
    assert ok.slip_fill(10.0, "SELL", "stock") == pytest.approx(9.70)
    assert ok.slip_fill(2.0, "BUY", "stock") == pytest.approx(2.10)             # floor Rs0.10
    assert ok.slip_fill(2.0, "BUY", "stock", mult=2.0) == pytest.approx(2.20)
    assert ok.slip_fill(0.05, "SELL", "stock") == 0.0


# ---------------------------------------------------------------------------------------- data helpers
def test_redate_and_monthly():
    first = {"2023-06-29": "2023-04-03", "2023-06-28": "2023-06-28", "2023-07-27": "2023-04-28"}
    last = {"2023-06-29": "2023-06-27", "2023-06-28": "2023-06-28", "2023-07-27": "2023-07-27"}
    td = ["2023-06-26", "2023-06-27", "2023-06-28", "2023-07-27"]
    m = ok.redate_map(first, last, "2023-07-27", td)
    assert m == {"2023-06-29": "2023-06-28"}
    mon = ok.monthly_expiries({"2024-01-25": "2023-10-27", "2024-01-18": "2024-01-05", "2024-02-29": "2023-11-30"})
    assert mon == ["2024-01-25", "2024-02-29"]


def test_greedy_noarb_removes_bad_print():
    K = np.array([900, 950, 1000, 1050, 1100.0])
    X = np.array([110.0, 70.0, 95.0, 20.0, 8.0])            # 1000 call is a bad print (non-monotone)
    ok_ = ok._greedy_noarb(K, X, np.ones(5), np.ones(5, dtype=bool), 0.999, 1.0, 1.0, 0.05)
    assert list(ok_) == [True, True, False, True, True]


def test_structure_risk():
    condor = ok._norm_legs([("e", 1100, "CE", -1), ("e", 900, "PE", -1), ("e", 1200, "CE", 1), ("e", 850, "PE", 1)])
    pmin, pmax, ml, w = ok.structure_risk(condor, 30.0)
    assert (pmin, pmax, ml, w) == (-100.0, 0.0, 70.0, 100.0)
    debit = ok._norm_legs([("e", 1000, "CE", 1), ("e", 1050, "CE", -1)])
    pmin, pmax, ml, w = ok.structure_risk(debit, -20.0)
    assert (pmin, pmax, ml, w) == (0.0, 50.0, 20.0, 0.0)
    longcall = ok._norm_legs([("e", 1000, "CE", 1)])
    assert ok.structure_risk(longcall, -10.0)[1] == math.inf


def test_repair_lots_kit_thin_days_and_mixing():
    cd = pd.DataFrame({"e": ["X"] * 8, "d": [f"2022-01-{i:02d}" for i in range(3, 11)],
                       "lot_rep": [3000, 1500, 1500, 1500, 3000, 1500, 50, 1500.0],
                       "n_oi": [2, 30, 30, 30, 30, 30, 30, 30], "src": [0] * 8})
    out = ok._repair_lots_kit(cd, {})
    assert list(out) == [1500.0] * 8          # thin first day, 1-day blip, gcd-mixing day all repaired


def test_detect_restrike_and_remap():
    cd = pd.DataFrame({"e": ["E"] * 3, "d": ["2022-07-26", "2022-07-27", "2022-07-28"], "oi": [100.0, 110.0, 1100.0],
                       "chg": [10.0, 10.0, 1100.0], "e_raw": ["E"] * 3})
    r = ok._detect_restrike(cd)
    assert list(r["d"]) == ["2022-07-28"]
    v = pd.DataFrame({"e": ["E"] * 6, "d": ["2022-07-27"] * 3 + ["2022-07-28"] * 3, "o": [0] * 6,
                      "K": [600.0, 620.0, 640.0, 60.0, 62.0, 64.0], "OI": [5.0, 10.0, 5.0, 50.0, 100.0, 50.0]})
    rm = ok._detect_remap(v)
    assert list(rm["d"]) == ["2022-07-28"]


# ---------------------------------------------------------------------------------------- simulator
def stock_chain(short_px, long_px, dates=MAR[:9], **kw):
    rows = spread_rows(dates, E_MAR, short_px, long_px, **kw)
    return ok.Chain("TESTSTOCK", make_chain(rows), meta_for(dates, [E_MAR], **({} if "ca" not in kw else {})))


def test_stock_forced_exit_four_sessions_before_expiry():
    ch = stock_chain([20.0] * 9, [8.0] * 9)
    s = ok.simulate(ch, [dict(entry_date="2024-03-11", legs=PUT_SPREAD)], dict(end_date="2026-09-18"))[0]
    assert s["ok"] and s["exit_reason"] == "forced" and s["exit_date"] == "2024-03-21"
    fills_in = [lg["entry_fill"] for lg in s["legs"]]
    assert fills_in == [pytest.approx(19.4), pytest.approx(8.24)]        # 3% adverse, stock
    assert s["credit"] == pytest.approx(19.4 - 8.24)
    assert s["max_loss_unit"] == pytest.approx(50 - (19.4 - 8.24))
    assert s["margin_unit"] == pytest.approx(50 + 0.035 * 1000.0)        # width + 3.5% of notional


def test_stop_checked_at_close_never_on_entry_day():
    short = [20, 60, 20, 45, 45, 45, 45, 45, 45.0]   # entry-day marks irrelevant; day-2 loss < 2x? see below
    long_ = [8, 9, 8, 10, 10, 10, 10, 10, 10.0]
    ch = stock_chain(short, long_)
    s = ok.simulate(ch, [dict(entry_date="2024-03-11", legs=PUT_SPREAD)], dict(stop_mult=2.0))[0]
    credit = s["credit"]
    # 2024-03-12: cost to close 60 - 9 = 51 -> loss 51 - credit >= 2 credit -> stop
    assert 51 - credit >= 2 * credit
    assert s["exit_reason"] == "stop" and s["exit_date"] == "2024-03-12"
    exit_short = [lg for lg in s["legs"] if lg["side"] < 0][0]["exit_fill"]
    assert exit_short == pytest.approx(60 * 1.03)


def test_profit_take_and_missing_marks_skip_checks():
    short = [20, 12, 6, 6, 6, 6, 6, 6, 6.0]
    long_ = [8, 6, 2, 2, 2, 2, 2, 2, 2.0]
    rows = spread_rows(MAR[:9], E_MAR, short, long_)
    for r in rows:                                    # long leg not markable on 03-13 -> no check that day
        if r["d"] == "2024-03-13" and r["K"] == 900.0:
            r["mark"] = False
    ch = ok.Chain("TESTSTOCK", make_chain(rows), meta_for(MAR[:9], [E_MAR]))
    s = ok.simulate(ch, [dict(entry_date="2024-03-11", legs=PUT_SPREAD)], dict(pt=0.5))[0]
    assert s["exit_reason"] == "pt" and s["exit_date"] == "2024-03-14"
    assert s["missing_marks"] == 1


def test_entry_rejects():
    ch = stock_chain([20.0] * 9, [8.0] * 9, vol=10.0)
    assert ok.simulate(ch, [dict(entry_date="2024-03-11", legs=PUT_SPREAD)])[0]["reason"] == "volume"
    ch = stock_chain([20.0] * 9, [8.0] * 9, oi_lots=10.0)
    assert ok.simulate(ch, [dict(entry_date="2024-03-11", legs=PUT_SPREAD)])[0]["reason"] == "open_interest"
    ch = stock_chain([20.0] * 9, [8.0] * 9, trade_loose=False)
    assert ok.simulate(ch, [dict(entry_date="2024-03-11", legs=PUT_SPREAD)])[0]["reason"] == "price_screen"
    rows = spread_rows(MAR[:9], E_MAR, [20.0] * 9, [8.0] * 9)
    ch = ok.Chain("TESTSTOCK", make_chain(rows), meta_for(MAR[:9], [E_MAR], ca={E_MAR: ["2024-03-15"]}))
    assert ok.simulate(ch, [dict(entry_date="2024-03-11", legs=PUT_SPREAD)])[0]["reason"] == "corporate_action"
    ch = stock_chain([20.0] * 12, [8.0] * 12, dates=MAR)
    assert ok.simulate(ch, [dict(entry_date="2024-03-21", legs=PUT_SPREAD)])[0]["reason"] == "inside_forced_exit_window"
    assert ok.simulate(ch, [dict(entry_date="2024-03-20", legs=PUT_SPREAD)])[0]["exit_date"] == "2024-03-21"
    naked = [(E_MAR, 950.0, "CE", -1)]
    rows = [dict(d=d, e=E_MAR, K=950.0, o=0, settle=5.0) for d in MAR[:9]]
    ch = ok.Chain("TESTSTOCK", make_chain(rows), meta_for(MAR[:9], [E_MAR]))
    assert ok.simulate(ch, [dict(entry_date="2024-03-11", legs=naked)])[0]["reason"] == "undefined_risk_net_short_calls"


def test_index_fsp_settlement_and_exercise_stt():
    dates = ["2024-03-26", "2024-03-27", E_MAR]
    rows = []
    for d in dates[:2]:
        rows += [dict(d=d, e=E_MAR, K=22000.0, o=0, settle=60.0, s_pcp=21900.0),
                 dict(d=d, e=E_MAR, K=22100.0, o=0, settle=30.0, s_pcp=21900.0)]
    meta = meta_for(dates, [E_MAR], fsp={E_MAR: 22050.0}, spot=21900.0)
    ch = ok.Chain("NIFTY", make_chain(rows), meta)
    legs = [(E_MAR, 22000.0, "CE", +1), (E_MAR, 22100.0, "CE", -1)]          # bull call debit spread
    s = ok.simulate(ch, [dict(entry_date="2024-03-26", legs=legs)], dict(end_date="2024-12-31"))[0]
    assert s["exit_reason"] == "expiry" and s["exit_date"] == E_MAR
    assert [lg["exit_fill"] for lg in s["legs"]] == [50.0, 0.0]               # intrinsic at FSP, no slippage
    assert s["exit_orders"] == [] and s["exercise"] == [(50.0, E_MAR, 1)]
    assert ok.trade_charges(s, 50) == pytest.approx(
        ok.order_charges(60.6, 50, "2024-03-26", "BUY") + ok.order_charges(29.7, 50, "2024-03-26", "SELL")
        + 0.00125 * 50 * 50)


def test_window_end_close():
    ch = stock_chain([20.0] * 9, [8.0] * 9)
    s = ok.simulate(ch, [dict(entry_date="2024-03-11", legs=PUT_SPREAD)], dict(end_date="2024-03-14"))[0]
    assert s["exit_reason"] == "end" and s["exit_date"] == "2024-03-14"


# ---------------------------------------------------------------------------------------- allocator
def _sim(sym, d0, d1, gross_unit, ml_unit=10.0, margin_unit=50.0, lot=100.0, prio=0.0, path=None):
    pd_ = [d0] + ([] if path is None else [p[0] for p in path]) + [d1]
    pv = [-0.1] + ([] if path is None else [p[1] for p in path]) + [gross_unit]
    return dict(ok=True, symbol=sym, kind="stock", entry_date=d0, exit_date=d1, exit_reason="forced", expiry=E_MAR,
                legs=[dict(e=E_MAR, K=950.0, o=1, side=-1, qty=1, entry_px=10.0, entry_fill=9.7, exit_px=5.0,
                           exit_fill=5.15)],
                lot=lot, credit=5.0, exit_cost=1.0, gross_unit=gross_unit, max_loss_unit=ml_unit,
                width_unit=15.0, margin_unit=margin_unit, max_profit_unit=5.0, payoff_min=-15.0, spot_entry=1000.0,
                nsess_entry=10, dte_entry=14, last_hold=d1, path_d=pd_, path_v=pv,
                entry_orders=[(9.7, "SELL", d0, 1)], exit_orders=[(5.15, "BUY", d1, 1)], exercise=[],
                checks=3, missing_marks=0, priority=prio, group=None, tag=None, lots_hint=None, meta={})


def test_allocator_priority_one_per_underlying_and_caps():
    s1 = _sim("AAA", "2024-03-11", "2024-03-15", 2.0, prio=2.0)
    s2 = _sim("AAA", "2024-03-11", "2024-03-14", 3.0, prio=1.0)      # better priority, same underlying
    s3 = _sim("BBB", "2024-03-11", "2024-03-15", 1.0, ml_unit=200.0)  # 1 lot = Rs20k > Rs15k cap -> skip
    tr, daily, log = ok.allocate([s1, s2, s3], calendar=MAR[:6])
    assert list(tr["symbol"]) == ["AAA"] and tr.iloc[0]["exit_date"] == "2024-03-14"
    assert log["one_per_underlying"] == 1 and log["one_lot_over_max_loss"] == 1
    assert tr.iloc[0]["lots"] == 15                                   # floor(15000 / (10 x 100))
    s4 = _sim("CCC", "2024-03-11", "2024-03-15", 1.0, ml_unit=1.0, margin_unit=1000.0)
    tr, daily, log = ok.allocate([s4], calendar=MAR[:6], margin_cap=180_000)
    assert tr.iloc[0]["lots"] == 1                                    # margin 1 lot = Rs1L; 2 lots > Rs1.8L


def test_allocator_equity_path_and_net():
    s = _sim("AAA", "2024-03-11", "2024-03-14", 4.0, path=[("2024-03-12", -1.0), ("2024-03-13", 2.0)])
    tr, daily, log = ok.allocate([s], calendar=MAR[:6], sizing="fixed")
    assert tr.empty                                                   # sizing fixed without lots -> skipped
    s["lots_hint"] = 2
    tr, daily, log = ok.allocate([s], calendar=MAR[:6], sizing="fixed")
    units = 200
    ent = ok.order_charges(9.7, units, "2024-03-11", "SELL")
    tot = ent + ok.order_charges(5.15, units, "2024-03-14", "BUY")
    assert tr.iloc[0]["net"] == pytest.approx(4.0 * units - tot, abs=0.01)
    eq = daily.set_index("date")["equity"]
    assert eq["2024-03-12"] == pytest.approx(200_000 - 1.0 * units - ent, abs=0.01)
    assert eq["2024-03-14"] == pytest.approx(200_000 + 4.0 * units - tot, abs=0.01)
    assert eq["2024-03-15"] == eq["2024-03-14"]


# ---------------------------------------------------------------------------------------- report
def test_report_tables_and_stats():
    tr = pd.DataFrame({"entry_date": ["2023-12-01", "2024-01-10", "2024-02-01", "2025-03-01"],
                       "exit_date": ["2023-12-20", "2024-01-25", "2024-02-20", "2025-03-20"],
                       "net": [1000.0, -500.0, 2000.0, 300.0], "exit_reason": ["pt", "stop", "pt", "forced"]})
    days = ok.data_dates("2023-11-01", "2025-03-31")
    daily = pd.DataFrame({"date": days, "equity": 200_000.0})
    y = ok.yearly(tr, daily)
    assert list(y["year"]) == ["2023", "2024", "2025"]
    assert list(y["net"]) == [1000.0, 1500.0, 300.0] and list(y["end_value"]) == [201000.0, 201500.0, 200300.0]
    m = ok.monthly_last3y(tr, "2023-11", "2024-02")
    assert list(m["running_value"]) == [200000.0, 201000.0, 200500.0, 202500.0]
    assert m["running_value_compounded"].iloc[-1] == pytest.approx(200000 * 1.005 * 0.9975 * 1.01)
    st = ok.stats(tr, daily, "2024-01-01", "2025-12-31")
    assert st["trades"] == 3 and st["wins"] == 2 and st["pf"] == pytest.approx(4.6)
    assert st["top3_share"] == pytest.approx(1.0)


def test_max_drawdown_and_spearman():
    assert ok.max_drawdown([100, 120, 90, 130, 125], 100) == -30
    assert ok.max_drawdown([100, 95, 99], 100) == -5
    assert ok.spearman([1, 2, 3, 4], [10, 20, 30, 40]) == pytest.approx(1.0)
    assert ok.spearman([1, 2, 3, 4], [4, 3, 2, 1]) == pytest.approx(-1.0)
    assert ok.spearman([1, 2, 2, 3], [1, 3, 2, 4]) == pytest.approx(pd.Series([1, 2, 2, 3]).rank().corr(
        pd.Series([1, 3, 2, 4]).rank()))


def test_sector_map_static():
    sm = ok.sector_map()
    assert sm["SBIN"] == "Banking" and sm["TCS"] == "IT" and sm["NIFTY"] == "Index"
    assert sm.get("CADILAHC") == sm.get("ZYDUSLIFE") and sm["HDFC"] == "NBFC"


# ---------------------------------------------------------------------------------------- data (cached)
need_cache = pytest.mark.skipif(not os.path.exists(ok.chain_path("SBIN")), reason="kit cache not built")


@need_cache
def test_cached_chain_and_features_schema():
    c = ok.clean_chain("SBIN")
    assert list(c.columns) == ok.CHAIN_COLUMNS
    assert (c["d"] < c["e"]).all()                                       # expiry-day FSP rows excluded
    assert c.loc[c["trade"], "pcp_ok"].all() and c.loc[c["trade"], "vol"].gt(0).all()
    f = ok.load_features("SBIN")
    assert list(f.columns) == ok.FEATURE_COLUMNS
    assert (f["front"] > f["date"]).all() and (f["nsess_front"] >= 1).all()
    assert f["iv_front"].notna().mean() > 0.95


@need_cache
def test_liquid_universe_point_in_time():
    if not os.path.exists(ok.TURNOVER_CACHE):
        pytest.skip("turnover panel not built")
    d = "2024-06-03"
    u = ok.liquid_universe(d, n=20)
    assert len(u) == 20 and not set(u["symbol"]) & set(ok.INDICES)
    t = ok._turnover_frame()
    win = t[t.index < d].iloc[-60:]
    sym = u.iloc[0]["symbol"]
    assert u.iloc[0]["turnover60"] == pytest.approx(win[sym].fillna(0).mean())


@pytest.mark.skipif(not os.path.exists(ok.chain_path("RELIANCE")), reason="RELIANCE cache not built")
def test_reliance_bonus_and_demerger_detected():
    ct = ok.contracts("RELIANCE").set_index("e")
    for e in ("2024-10-31", "2024-11-28", "2024-12-26"):
        assert "2024-10-28" in ct.loc[e, "ca_dates"]
    for e in ("2023-07-27", "2023-08-31", "2023-09-28"):
        assert "2023-07-20" in ct.loc[e, "ca_dates"]
    assert not ct.loc["2024-01-25", "ca_dates"]


@pytest.mark.skipif(not (os.path.exists(ok.chain_path("RELIANCE")) and os.path.exists(ok.chain_path("SBIN"))),
                    reason="caches not built")
def test_real_chain_mechanics_dates_and_rejects_only():
    """mechanics on real chains -- asserts dates / reasons only (no P&L is inspected)"""
    ch = ok.Chain("RELIANCE")
    d0, e = "2024-10-21", "2024-11-28"
    day = ch.day(d0, e)
    sp = ok.pick_strike(day, 1, target_delta=0.25, kind="stock")
    lp = ok.pick_strike(day, 1, target_strike=sp["K"] * 0.95, kind="stock", beyond=sp["K"], direction=-1)
    r = ok.simulate(ch, [dict(entry_date=d0, legs=[(e, sp["K"], "PE", -1), (e, lp["K"], "PE", +1)])])[0]
    assert r["ok"] is False and r["reason"] == "corporate_action" and r["ca_date"] == "2024-10-28"
    del ch
    ch = ok.Chain("SBIN")
    e = "2025-06-26"
    d0 = ok.shift_session(e, -15)
    day = ch.day(d0, e)
    sp = ok.pick_strike(day, 1, target_delta=0.25, kind="stock")
    lp = ok.pick_strike(day, 1, target_strike=sp["K"] * 0.95, kind="stock", beyond=sp["K"], direction=-1)
    r = ok.simulate(ch, [dict(entry_date=d0, legs=[(e, sp["K"], "PE", -1), (e, lp["K"], "PE", +1)])])[0]
    assert r["ok"] and r["exit_reason"] in ("forced", "forced_unclean")
    assert r["exit_date"] >= ok.shift_session(e, -4) and ok.n_sessions(r["exit_date"], e) <= 4
    assert ok.n_sessions(r["exit_date"], e) >= 1


# ---------------------------------------------------------------------------------------- round 3
@pytest.mark.slow
def test_round3_reproduction():
    import validate_round3 as v
    v.main()
    txt = open(os.path.join(v.OUT, "round3_repro.txt")).read()
    assert "RESULT: REPRODUCED" in txt
