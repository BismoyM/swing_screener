"""Synthetic mechanics tests for sp_core (no real data). Each assertion is checked against hand-built paths.
Run: HOME=/root/Bismoy_new/bismoy ../../../../venv/bin/python3 test_mechanics.py"""
import os
import sys
from types import SimpleNamespace

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import sp_core as sp  # noqa: E402

D0 = 240


def make(paths_close, gap_open=None, nifty_up=True, med=1e7):
    """paths_close: (D, S) daily closes. Each session: open = previous close (or gap_open[d,s]); 75 bars on a
    straight line from open to close; bar t: O=q_t, C=q_{t+1}, H=max, L=min."""
    D, S = paths_close.shape
    O = np.zeros((D, 75, S), np.float32); C = np.zeros_like(O); H = np.zeros_like(O); L = np.zeros_like(O)
    for d in range(D):
        for s in range(S):
            op = paths_close[d - 1, s] if d > 0 else paths_close[0, s]
            if gap_open is not None and np.isfinite(gap_open[d, s]):
                op = gap_open[d, s]
            q = np.linspace(op, paths_close[d, s], 76)
            O[d, :, s], C[d, :, s] = q[:-1], q[1:]
            H[d, :, s], L[d, :, s] = np.maximum(q[:-1], q[1:]), np.minimum(q[:-1], q[1:])
    nc = 10000 * (1.001 ** np.arange(D)) if nifty_up else 10000 * (0.999 ** np.arange(D))
    NC = np.repeat(nc[:, None], 75, axis=1).astype(np.float32)
    dates = [str(np.datetime64("2023-01-02") + i) for i in range(D)]
    return SimpleNamespace(O=O, H=H, L=L, C=C, V=np.ones_like(O), NC=NC, NO=NC, NH=NC, NL=NC,
                           med_to=np.full((D, S), med, np.float32), dates=dates,
                           syms=[f"S{i}" for i in range(S)], D=D, S=S)


def base_path(D=D0, drop_at=220, drops=(-0.03, -0.03, -0.03), after=0.025, p0=200.0):
    c = np.empty(D)
    c[0] = p0
    for d in range(1, D):
        if drop_at <= d < drop_at + len(drops):
            c[d] = c[d - 1] * (1 + drops[d - drop_at])
        elif d >= drop_at + len(drops):
            c[d] = c[d - 1] * (1 + after)
        else:
            c[d] = c[d - 1] * 1.002 if d % 3 else c[d - 1] * 0.999
    return c


def run(data, **kw):
    pre = sp.precompute(data)
    ind = sp.indicators(pre, kw.pop("timing_ind", kw["timing"]))
    tr = sp.simulate(data, pre, ind, kw.pop("X"), kw.pop("timing"), kw.pop("stop_mult", 0), kw.pop("rank", "rsi"), **kw)
    return pre, ind, tr


def rsi2_ref(c):
    """Independent Wilder RSI(2) on a 1-D close series."""
    out = np.full(len(c), np.nan); ag = al = None
    for i in range(1, len(c)):
        ch = c[i] - c[i - 1]; g, l = max(ch, 0), max(-ch, 0)
        if ag is None:
            ag, al = g, l
        else:
            ag, al = (ag + g) / 2, (al + l) / 2
        out[i] = 100.0 if al == 0 and ag > 0 else (50.0 if al == 0 else 100 - 100 / (1 + ag / al))
    return out


def test_indicators():
    c = base_path()
    data = make(c[:, None])
    pre = sp.precompute(data)
    indO = sp.indicators(pre, "O")
    ref = rsi2_ref(c)
    assert np.allclose(indO.rsi[1:, 0], ref[1:], atol=1e-3), "RSI2 full-close mismatch"
    # SMA200 at d=230 (full)
    assert abs(indO.sma200[230, 0] - c[31:231].mean()) < 1e-3 * c[230]
    assert np.isnan(indO.sma200[198, 0]) and np.isfinite(indO.sma200[199, 0])
    # timing C: decision price = close of bar 71 = q_72 ; RSI uses it in place of today's close
    indC = sp.indicators(pre, "C")
    d = 225
    q = np.linspace(c[d - 1], c[d], 76)
    assert abs(indC.P[d, 0] - q[72]) < 1e-3
    c2 = c[: d + 1].copy(); c2[d] = q[72]
    assert abs(indC.rsi[d, 0] - rsi2_ref(c2)[d]) < 1e-2, (indC.rsi[d, 0], rsi2_ref(c2)[d])
    assert abs(indC.sma200[d, 0] - c2[d - 199: d + 1].mean()) < 1e-3 * c[d]
    assert abs(indC.sma5[d, 0] - c2[d - 4: d + 1].mean()) < 1e-3 * c[d]
    # ATR: completed sessions only for C (d-14..d-1), d-13..d for O
    tr = np.array([max(max(c[j - 1], c[j]), c[j - 1]) - min(min(c[j - 1], c[j]), c[j - 1]) for j in range(1, len(c))]) / c[:-1]
    tr = np.r_[np.nan, tr]
    assert abs(indO.atr[d, 0] - tr[d - 13: d + 1].mean()) < 1e-6
    assert abs(indC.atr[d, 0] - tr[d - 14: d].mean()) < 1e-6
    print("indicators ok")


def test_timing_C_entry_exit():
    c = base_path()
    data = make(c[:, None])
    pre, ind, tr = run(data, X=5, timing="C", K=5)
    assert len(tr) == 1, tr
    t = tr.iloc[0]
    # first decision day with RSI2(15:10) < 5
    dsig = int(np.where(ind.rsi[:, 0] < 5)[0][0])
    assert t.entry_date == data.dates[dsig]
    q = np.linspace(c[dsig - 1], c[dsig], 76)
    assert abs(t.entry - round(q[72], 2)) < 0.011 and t.entry_slot == 72
    # exit: first later day where P71 > SMA5(P71 version), filled at that day's bar-72 open
    e = next(e for e in range(dsig + 1, D0) if ind.P[e, 0] > ind.sma5[e, 0])
    qe = np.linspace(c[e - 1], c[e], 76)
    assert t.date == data.dates[e] and abs(t.exit - round(qe[72], 2)) < 0.011 and t.reason == "sma5"
    # costs: net equals kit._nets on these raw prices
    n = sp.kit._nets("long", float(q[72]), float(qe[72]), int(t.shares), overnight=True)
    assert abs(n["net_0.0003"] - t["net_0.0003"]) < 0.05 and abs(n["net_0.0006"] - t["net_0.0006"]) < 0.05
    assert t.shares == int((sp.kit.DEPLOY / 5) // q[72])
    print("timing C entry/exit ok", t.entry_date, t.date, t.reason)


def test_timing_O_entry_exit_and_lookahead():
    c = base_path()
    data = make(c[:, None])
    pre, ind, tr = run(data, X=5, timing="O", K=5)
    assert len(tr) == 1
    t = tr.iloc[0]
    dsig = int(np.where(ind.rsi[:, 0] < 5)[0][0])
    assert t.decision_date == data.dates[dsig] and t.entry_date == data.dates[dsig + 1]
    assert abs(t.entry - round(c[dsig], 2)) < 0.011          # next open = previous close in this path
    e = next(e for e in range(dsig + 1, D0) if c[e] > c[e - 4: e + 1].mean())
    assert t.date == data.dates[e + 1] and abs(t.exit - round(c[e], 2)) < 0.011
    # look-ahead: change everything AFTER the decision close of dsig -> decision must not change
    c2 = c.copy(); c2[dsig + 1:] = c2[dsig + 1:] * 1.5
    data2 = make(c2[:, None])
    _, _, tr2 = run(data2, X=5, timing="O", K=5)
    assert tr2.iloc[0].decision_date == t.decision_date and tr2.iloc[0].entry_date == t.entry_date
    print("timing O entry/exit + look-ahead ok")


def test_C_lookahead_after_1515():
    c = base_path()
    data = make(c[:, None])
    _, ind, tr = run(data, X=5, timing="C", K=5)
    dsig = int(np.where(ind.rsi[:, 0] < 5)[0][0])
    # wreck the bars AFTER the decision bar on the signal day (73, 74) and the day close: decision unchanged
    data.C[dsig, 72:, 0] = data.C[dsig, 72:, 0] * 0.8
    data.L[dsig, 73:, 0] = data.L[dsig, 73:, 0] * 0.8
    data.O[dsig, 73:, 0] = data.O[dsig, 73:, 0] * 0.8
    _, ind2, tr2 = run(data, X=5, timing="C", K=5)
    assert abs(ind2.rsi[dsig, 0] - ind.rsi[dsig, 0]) < 1e-9
    assert tr2.iloc[0].entry_date == tr.iloc[0].entry_date and abs(tr2.iloc[0].entry - tr.iloc[0].entry) < 1e-9
    print("timing C no look-ahead past 15:15 ok")


def test_limit_L():
    c = base_path()
    data = make(c[:, None])
    pre, ind, tr = run(data, X=5, timing="L", K=5)
    dsig = int(np.where(ind.rsi[:, 0] < 5)[0][0])
    lim = c[dsig] * (1 - 0.5 * ind.atr[dsig, 0])
    t = tr.iloc[0]
    assert t.decision_date == data.dates[dsig] and t.entry_date == data.dates[dsig + 1]
    assert abs(t.entry - round(lim, 2)) < 0.011, (t.entry, lim)
    q = np.linspace(c[dsig], c[dsig + 1], 76)
    j = int(np.argmax(np.minimum(q[:-1], q[1:]) <= lim))
    assert t.entry_slot == j
    # if the next session never trades down to the limit, no trade from that signal
    c3 = c.copy()
    c3[dsig + 1:] = c3[dsig] * (1.03 ** np.arange(1, len(c3) - dsig))   # rally straight up from the open
    data3 = make(c3[:, None])
    _, ind3, tr3 = run(data3, X=5, timing="L", K=5)
    assert all(x != data3.dates[dsig + 1] for x in tr3.get("entry_date", [])), tr3
    # gap below the limit: fill at the open
    g = np.full((D0, 1), np.nan); g[dsig + 1, 0] = lim * 0.99
    data4 = make(c[:, None], gap_open=g)
    _, _, tr4 = run(data4, X=5, timing="L", K=5)
    assert abs(tr4.iloc[0].entry - round(lim * 0.99, 2)) < 0.011 and tr4.iloc[0].entry_slot == 0
    print("limit L ok")


def test_stops():
    c = base_path(drops=(-0.03, -0.03, -0.03, -0.03, -0.03))
    data = make(c[:, None])
    pre, ind, tr = run(data, X=5, timing="C", K=5, stop_mult=3)
    t = tr.iloc[0]
    dsig = int(np.where(ind.rsi[:, 0] < 5)[0][0])
    entry = np.linspace(c[dsig - 1], c[dsig], 76)[72]
    stop = entry * (1 - 3 * ind.atr[dsig, 0])
    assert abs(t.stop - round(stop, 2)) < 0.011
    # continuous path -> filled exactly at the stop on the first day it trades through
    e = next(e for e in range(dsig, D0) if c[e] <= stop or (e > dsig and min(c[e], c[e - 1]) <= stop))
    assert t.reason == "stop" and abs(t.exit - round(stop, 2)) < 0.011 and t.date == data.dates[e], (t, e)
    # gap through the stop at the next open: filled at the open
    g = np.full((D0, 1), np.nan); g[dsig + 1, 0] = stop * 0.97
    data2 = make(c[:, None], gap_open=g)
    _, _, tr2 = run(data2, X=5, timing="C", K=5, stop_mult=3)
    t2 = tr2.iloc[0]
    assert t2.reason == "stop" and abs(t2.exit - round(stop * 0.97, 2)) < 0.011 and t2.exit_slot == 0
    assert t2.date == data2.dates[dsig + 1]
    # timing O: stop counts in the fill bar at the stop price
    _, indO, trO = run(data, X=5, timing="O", K=5, stop_mult=3)
    tO = trO.iloc[0]
    assert tO.reason == "stop" and abs(tO.exit - tO.stop) < 0.011
    print("stops ok")


def test_max_hold_and_slots_and_market():
    # slow bleed after the selloff: never closes above SMA5 -> forced exit at the 10th opportunity
    c = base_path(after=-0.002)
    data = make(c[:, None])
    _, ind, tr = run(data, X=5, timing="C", K=5)
    t = tr.iloc[0]
    f = data.dates.index(t.entry_date)
    assert t.reason == "time" and t.date == data.dates[f + 10] and t.hold == 10, t
    _, _, trO = run(data, X=5, timing="O", K=5)
    tO = trO.iloc[0]
    fO = data.dates.index(tO.entry_date)
    assert tO.reason == "time" and tO.date == data.dates[fO + 10] and tO.hold == 10, tO
    # slots: two names signal the same day, K=1 -> only the one with the lower score (rank rsi)
    c1 = base_path(drops=(-0.03, -0.03, -0.03))
    c2 = base_path(drops=(-0.01, -0.05, -0.04))
    data2 = make(np.c_[c1, c2])
    pre2, ind2, tr2 = run(data2, X=50, timing="C", K=1)
    first = tr2.sort_values("entry_date").iloc[0]
    dd = data2.dates.index(first.entry_date)
    cands = [s for s in (0, 1) if ind2.rsi[dd, s] < 50 and ind2.elig[dd, s]]
    best = min(cands, key=lambda s: (ind2.rsi[dd, s], s))
    assert first.sym == f"S{best}"
    # never more than K open at once
    for K in (1, 2):
        _, _, trk = run(data2, X=50, timing="O", K=K)
        ev = []
        for _, r in trk.iterrows():
            ev += [(r.entry_date, 1), (r.date, -1)]
        ev.sort(key=lambda x: (x[0], x[1]))
        cur = mx = 0
        for _, k in ev:
            cur += k; mx = max(mx, cur)
        assert mx <= K, (K, mx)
    # market filter: NIFTY falling -> no trades
    data3 = make(c[:, None], nifty_up=False)
    _, _, tr3 = run(data3, X=5, timing="C", K=5)
    assert len(tr3) == 0
    # liquidity: med_to below Rs50 lakh -> no trades
    data4 = make(c[:, None], med=4e6)
    _, _, tr4 = run(data4, X=5, timing="O", K=5)
    assert len(tr4) == 0
    print("max hold, slots, market and liquidity filters ok")


if __name__ == "__main__":
    test_indicators()
    test_timing_C_entry_exit()
    test_timing_O_entry_exit_and_lookahead()
    test_C_lookahead_after_1515()
    test_limit_L()
    test_stops()
    test_max_hold_and_slots_and_market()
    print("ALL MECHANICS TESTS PASSED")
