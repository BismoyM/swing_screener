"""INFORMATION ONLY (after lock.json) -- diagnostics of the frozen rule X15_TL_Satr3_Rrsi on the design panel.
1 touch-fill sensitivity (limit must be penetrated by 0.1%)   2 loss anatomy   3 market filter off
4 random-entry control (same limit entry / stop / exits, random uptrend names)   5 market-filter coverage
6 ranking check on real data (every filled entry was inside the top-(free slots) by RSI2)
None of this can change the frozen rule."""
import copy
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import sp_core as sp  # noqa: E402

A_END, B_START = "2024-10-31", "2024-11-01"


def ab(tr, label):
    A, B = tr[tr.entry_date <= A_END], tr[tr.entry_date >= B_START]
    out = {}
    for nm, t in (("A", A), ("B", B)):
        s = sp.kit.summary(t)
        out[nm] = s
        print(f"  {label:34s} {nm}: n={s['n']:4d} win={s['win']:5.1f} net={s['net']:8d} net2x={s['net_2x']:8d} pf={s['pf']:5.2f} "
              f"mpos={s['months_pos']:5.1f} t={s['t_day']:5.2f} gross_bps={t.ret_bps.mean() if len(t) else 0:6.1f}")
    return out


def main():
    data = sp.kit.load()
    pre = sp.load_pre(os.path.join(HERE, "pre_design.npz"))
    ind = sp.indicators(pre, "O")
    run = lambda ind_, **k: sp.simulate(data, pre, ind_, k.pop("X", 15), "L", k.pop("S", 3), k.pop("R", "rsi"), K=5, start="2022-11-01", **k)
    base = run(ind)
    print("FROZEN")
    ab(base, "frozen X15_TL_Satr3_Rrsi")

    # 1. touch-fill sensitivity
    orig = sp.limit_scan

    def strict(data_, d, s, limit):
        o, lo, c = sp._bars(data_, d, s, 0, sp.LAST_SLOT)
        for k in range(len(c)):
            if np.isfinite(c[k]) and np.isfinite(lo[k]) and np.isfinite(o[k]) and lo[k] <= limit * (1 - 0.001):
                return float(min(limit, o[k])), k
        return None
    sp.limit_scan = strict
    print("\n1. limit must trade 0.1% THROUGH the limit to fill")
    ab(run(ind), "strict fills")
    sp.limit_scan = orig

    # 2. loss anatomy
    print("\n2. loss anatomy (net @0.03%/side)")
    for nm, t in (("A", base[base.entry_date <= A_END]), ("B", base[base.entry_date >= B_START])):
        g = t.groupby("reason")["net_0.0003"].agg(["count", "sum", "mean"]).round(0)
        w, l = t[t["net_0.0003"] > 0]["net_0.0003"], t[t["net_0.0003"] <= 0]["net_0.0003"]
        print(f"  {nm}: avg win {w.mean():.0f}  avg loss {l.mean():.0f}  payoff {w.mean()/-l.mean():.2f}  "
              f"breakeven win% {100*(-l.mean())/(w.mean()-l.mean()):.1f}")
        print("   ", g.to_dict("index"))
        print("    worst 5:", t.nsmallest(5, "net_0.0003")[["sym", "entry_date", "date", "reason", "ret_bps", "net_0.0003"]].round(0).to_dict("records"))

    # 3. market filter off
    ind_m = copy.copy(ind)
    ind_m.market = np.ones_like(ind.market)
    print("\n3. market filter OFF")
    ab(run(ind_m), "no NIFTY>SMA200 filter")

    # 4. random-entry control: random rank among ALL eligible uptrend names (any RSI2), same entry/stop/exits
    print("\n4. random-entry control (10 seeds; X=101 so every eligible uptrend name qualifies, random rank)")
    resA, resB = [], []
    for seed in range(10):
        rng = np.random.default_rng(seed)
        ind_r = copy.copy(ind)
        ind_r.rsi = rng.uniform(0, 100, size=ind.rsi.shape)
        tr = run(ind_r, X=101)
        A, B = tr[tr.entry_date <= A_END], tr[tr.entry_date >= B_START]
        resA.append((len(A), 100 * (A["net_0.0003"] > 0).mean(), A["net_0.0003"].sum(), A.ret_bps.mean()))
        resB.append((len(B), 100 * (B["net_0.0003"] > 0).mean(), B["net_0.0003"].sum(), B.ret_bps.mean()))
    for nm, r in (("A", resA), ("B", resB)):
        r = np.array(r)
        print(f"  random {nm}: n={r[:,0].mean():.0f} win={r[:,1].mean():.1f}% net mean={r[:,2].mean():.0f} "
              f"[min {r[:,2].min():.0f}, max {r[:,2].max():.0f}] gross_bps={r[:,3].mean():.1f}")

    # 5. market-filter coverage
    dts = np.array(pre.dates)
    for nm, a, b in (("A", "2023-07-25", A_END), ("B", B_START, "2026-11-03")):
        m = (dts >= a) & (dts <= b)
        print(f"\n5. NIFTY > SMA200 on {100*np.mean(ind.market[m]):.1f}% of sessions in {nm} ({a}..{b})")
    off = np.where(~ind.market & (dts >= "2023-07-25"))[0]
    if len(off):
        runs, st = [], off[0]
        for i, j in zip(off[:-1], off[1:]):
            if j != i + 1:
                runs.append((pre.dates[st], pre.dates[i], i - st + 1)); st = j
        runs.append((pre.dates[st], pre.dates[off[-1]], off[-1] - st + 1))
        print("   filter-off stretches (>=5 sessions):", [r for r in runs if r[2] >= 5])

    # 6. ranking check on real data
    di = {x: i for i, x in enumerate(pre.dates)}
    si = {x: i for i, x in enumerate(pre.syms)}
    tr = base.copy()
    tr["e"] = tr.entry_date.map(di); tr["x"] = tr.date.map(di); tr["dd"] = tr.decision_date.map(di); tr["s"] = tr.sym.map(si)
    bad = 0
    for x, grp in tr.groupby("dd"):
        occ = tr[(tr.e <= x) & (((tr.reason == "stop") & (tr.x > x)) | ((tr.reason.isin(["sma5", "time"])) & (tr.x - 1 > x))
                                | (tr.reason == "end"))]
        pend = tr[(tr.reason.isin(["sma5", "time"])) & (tr.x - 1 == x) & (tr.e <= x)]
        free = 5 - len(occ)
        excl = set(occ.s) | set(pend.s)
        cand = [i for i in np.where(ind.elig[x] & (ind.rsi[x] < 15) & ind.market[x])[0] if i not in excl]
        cand = sorted(cand, key=lambda i: (ind.rsi[x, i], i))[:free]
        if not set(grp.s) <= set(cand):
            bad += 1
            print("   RANK MISMATCH", pre.dates[x], list(grp.sym), [pre.syms[i] for i in cand], free)
    print(f"\n6. ranking check: {tr.dd.nunique()} decision days with fills, mismatches {bad}")


if __name__ == "__main__":
    main()
