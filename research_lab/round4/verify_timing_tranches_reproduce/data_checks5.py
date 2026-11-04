"""data_checks5.py -- decision table (both costs) from the verifier's runs; benchmark stats; warm-up check; Rs2L practicality."""
import os, sys
import numpy as np, pandas as pd
sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import vlib as V
OFFV = pd.read_csv(os.path.join(HERE, "v_offsets.csv")); OFFV["schedule"] = OFFV.schedule.astype(str)
TRV = pd.read_csv(os.path.join(HERE, "v_tranches.csv"))
print("DECISION TABLE (verifier)")
for (u, c), g in OFFV.groupby(["universe", "cost"]):
    f = g[g.schedule != "L"]; L = g[g.schedule == "L"].iloc[0]
    t = TRV[(TRV.universe == u) & (TRV.cost == c)]
    k4 = t[t.config == "K4 canonical"].iloc[0]
    ph = t[t.config.str.startswith("K4 phase")]
    me, md = f.ex_tr.median(), f.mdd.median()
    npass = int(((ph.ex_tr >= me) & (ph.mdd >= md)).sum())
    k2 = t[t.config == "K2 canonical"].iloc[0]; k3 = t[t.config == "K3 canonical"].iloc[0]
    print(f"{u:11s} {c:.4f} med exTR {100*me:+.2f} K4 {100*k4.ex_tr:+.2f} c1 {'pass' if k4.ex_tr >= me else 'FAIL'} ({100*(k4.ex_tr-me):+.2f}) | med mdd {100*md:.1f} K4 {100*k4.mdd:.1f} "
          f"c2 {'pass' if k4.mdd >= md else 'FAIL'} | K4 phases pass {npass}/5 | K2 {100*k2.ex_tr:+.2f} K3 {100*k3.ex_tr:+.2f}")
Y = V.load_yahoo(); idx = Y["close"].index
def win(ix, a, b):
    return np.flatnonzero(ix.to_period("M") == pd.Period(a, "M"))[-1], np.flatnonzero(ix.to_period("M") == pd.Period(b, "M"))[-1]
for lab, ix, a_, b_ in (("yahoo", idx, "2010-02", "2026-10"),):
    a, z = win(ix, a_, b_)
    n = Y["nifty"].iloc[a:z + 1]
    me = n.groupby(n.index.to_period("M")).last()
    print(f"NIFTY {n.index[0].date()}..{n.index[-1].date()} cagr {100*V.cagr(n):.2f} TR {100*((1+V.cagr(n))*1.013-1):.2f}~ mdd {100*V.mdd(n):.1f} pos months {100*(me.pct_change().iloc[1:] > 0).mean():.1f}")
PC, PO, ev, _, _ = V.load_panel()
a, z = win(PC.index, "2022-02", "2026-08")
n = Y["nifty"].reindex(PC.index).ffill(limit=3).iloc[a:z + 1]
me = n.groupby(n.index.to_period("M")).last()
print(f"NIFTY panel window {n.index[0].date()}..{n.index[-1].date()} cagr {100*V.cagr(n):.2f} mdd {100*V.mdd(n):.1f} pos months {100*(me.pct_change().iloc[1:] > 0).mean():.1f}")
# warm-up: first ranking per schedule vs T0
for lab, ix, t0 in (("yahoo", idx, "2010-02-26"), ("panel", PC.index, "2022-02-28")):
    fr = {s: ix[[d for d in V.rank_days(ix, s) if d >= V.LB][0]].date() for s in [str(i) for i in range(1, 22)] + ["L"]}
    late = {s: str(d) for s, d in fr.items() if pd.Timestamp(d) >= pd.Timestamp(t0)}
    print(lab, "first ranking range", min(fr.values()), "..", max(fr.values()), "| schedules first ranking on/after T0:", late)
# Rs2L practicality
live = [x.strip() for x in open("/root/Bismoy_new/bismoy/swing_screener/momentum_lab/fo_universe.txt") if x.strip()]
lastc = Y["raw"]["close"].iloc[:-1].ffill().iloc[-1]
p = lastc.reindex(live)
print("live universe", len(live), "with price", int(p.notna().sum()), "| >5000:", int((p > 5000).sum()), "| >20000:", int((p > 20000).sum()), sorted(p[p > 20000].index))
