"""robust.py -- statistics + robustness analyses on grid_runs.pkl (no new simulations).

A  sub-periods 2010-14 / 2015-19 / 2020-26 (+IS/OOS/FULL) at month-end, all universes, cost 0.20 / 0.40
B  timing distribution (21 offsets) per sub-period: paired gaps vs 'none'
C  remove-best-3-months tests
D  paired block bootstrap of CAGR and maxDD differences (monthly and daily blocks)
E  selection-procedure stability (the pre-registered rule applied in every cell)
F  real F&O list 2021-26 across offsets
G  stress episodes across offsets (ma200 vs none)
Writes robust_*.csv in this folder."""
import os
import pickle
import sys

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

D = pickle.load(open(os.path.join(HERE, "grid_runs.pkl"), "rb"))
RUNS, META = D["runs"], D["meta"]
OVS = ["none", "ma200", "ma100", "sma10m", "absmom", "breadth", "voltarget", "stop15"]
PER = {"IS": ("2010-02", "2018-12"), "OOS": ("2019-01", "2026-10"), "FULL": ("2010-02", "2026-10"),
       "P1_2010_14": ("2010-02", "2014-12"), "P2_2015_19": ("2015-01", "2019-12"), "P3_2020_26": ("2020-01", "2026-10")}
pd.set_option("display.width", 250)
pd.set_option("display.max_columns", 50)
pd.set_option("display.max_rows", 500)


def met(run, a, b):
    mon = run["monthly"]
    pa, pb = pd.Period(a, "M"), pd.Period(b, "M")
    t = mon[(mon.index >= pa) & (mon.index <= pb)]
    r = t.ret.values.astype(float)
    n = len(r)
    eqm = np.r_[mon.loc[pa - 1, "eq"], t["eq"].values]
    ddm = float((eqm / np.maximum.accumulate(eqm) - 1).min())
    r0, r1 = int(mon.loc[pa - 1, "last_row"]), int(t.last_row.iloc[-1])
    d = run["eq"][r0:r1 + 1]
    ddd = float((d / np.maximum.accumulate(d) - 1).min())
    cagr = float(np.prod(1 + r) ** (12 / n) - 1)
    roll = pd.Series(1 + r).rolling(12).apply(np.prod, raw=True) - 1
    return dict(cagr=cagr, dd=ddd, ddm=ddm, w12=float(roll.min()) if n >= 12 else np.nan,
                score=cagr / abs(ddd) if ddd < 0 else np.inf, pos=float((r > 0).mean()), expo=float(t.expo.mean()),
                n=n)


def rets(run, a, b):
    mon = run["monthly"]
    pa, pb = pd.Period(a, "M"), pd.Period(b, "M")
    return mon[(mon.index >= pa) & (mon.index <= pb)].ret.astype(float)


# ------------------------------------------------------------------------------------------------ metrics table
rows = []
for (tag, uni, cost, cash, off, ov), run in RUNS.items():
    pers = PER if tag == "yahoo" else {"REF_2021_26": ("2021-02", "2026-10")}
    for p, (a, b) in pers.items():
        rows.append(dict(tag=tag, uni=uni, cost=cost, cash=cash, off=off, ov=ov, per=p, **met(run, a, b)))
T = pd.DataFrame(rows)
key = ["tag", "uni", "cost", "cash", "off", "per"]
base = T[T.ov == "none"].set_index(key)[["cagr", "dd", "ddm", "score", "w12"]].add_suffix("_none")
T = T.join(base, on=key)
T["gap_cagr"] = T.cagr - T.cagr_none
T["gap_dd"] = T.dd - T.dd_none                       # >0 = shallower drawdown than none
T["gap_ddm"] = T.ddm - T.ddm_none
T["elig"] = T.gap_cagr >= -0.02 - 1e-12
T["beats"] = T.elig & (T.score > T.score_none)
T.to_csv(os.path.join(HERE, "robust_metrics.csv"), index=False, float_format="%.6f")

# reproduction anchor
a0 = T[(T.tag == "yahoo") & (T.uni == "pit150") & (T.cost == 0.002) & (T.cash == 0) & (T.off == 0)]
print("ANCHOR (top-150, 0.20%, month-end): CAGR / maxDD daily")
print((a0.pivot(index="ov", columns="per", values="cagr").loc[OVS] * 100).round(2).to_string())
print((a0.pivot(index="ov", columns="per", values="dd").loc[OVS] * 100).round(2).to_string())

# ------------------------------------------------------------------------------------------------ A
print("\n=== A. MONTH-END, gap vs none: CAGR pts / maxDD-daily pts (+ = shallower) by sub-period, universe, cost ===")
A = T[(T.tag == "yahoo") & (T.cash == 0) & (T.off == 0) & (T.ov != "none")]
for cost in (0.002, 0.004):
    for uni in ("pit100", "pit150", "pit200"):
        g = A[(A.uni == uni) & (A.cost == cost)]
        pc = (g.pivot(index="ov", columns="per", values="gap_cagr") * 100).round(1)
        pdd = (g.pivot(index="ov", columns="per", values="gap_dd") * 100).round(1)
        cols = ["P1_2010_14", "P2_2015_19", "P3_2020_26", "IS", "OOS", "FULL"]
        comb = pc[cols].astype(str) + " / " + pdd[cols].astype(str)
        nn = T[(T.tag == "yahoo") & (T.cash == 0) & (T.off == 0) & (T.ov == "none") & (T.uni == uni) & (T.cost == cost)]
        nn = nn.set_index("per")
        print(f"\n{uni} cost {cost*100:.1f}%/side   none CAGR/maxDD: " +
              "  ".join(f"{c}: {nn.loc[c, 'cagr']*100:.1f}/{nn.loc[c, 'dd']*100:.1f}" for c in cols))
        print(comb.loc[[o for o in OVS if o != "none"]].to_string())

# ------------------------------------------------------------------------------------------------ B
print("\n=== B. TIMING (21 offsets), paired gap vs none, median [min..max]; share of offsets: CAGR gap>=-2pts | maxDD shallower | beats on score ===")
B = T[(T.tag == "yahoo") & (T.cash == 0) & (T.ov != "none")]
brow = []
for (uni, cost, per, ov), g in B.groupby(["uni", "cost", "per", "ov"]):
    brow.append(dict(uni=uni, cost=cost, per=per, ov=ov, gc_med=g.gap_cagr.median() * 100, gc_min=g.gap_cagr.min() * 100,
                     gc_max=g.gap_cagr.max() * 100, gd_med=g.gap_dd.median() * 100, gd_min=g.gap_dd.min() * 100,
                     gd_max=g.gap_dd.max() * 100, sh_elig=g.elig.mean(), sh_dd=(g.gap_dd > 0).mean(),
                     sh_beats=g.beats.mean(), cagr_med=g.cagr.median() * 100, dd_med=g.dd.median() * 100,
                     cagr_none_med=g.cagr_none.median() * 100, dd_none_med=g.dd_none.median() * 100))
BB = pd.DataFrame(brow)
BB.to_csv(os.path.join(HERE, "robust_timing.csv"), index=False, float_format="%.4f")
for uni in ("pit150", "pit100", "pit200"):
    for cost in (0.002,):
        g = BB[(BB.uni == uni) & (BB.cost == cost)]
        for per in ("P1_2010_14", "P2_2015_19", "P3_2020_26", "IS", "OOS", "FULL"):
            h = g[g.per == per].set_index("ov").loc[[o for o in OVS if o != "none"]]
            print(f"\n{uni} {cost*100:.1f}% {per}: none median CAGR {h.cagr_none_med.iloc[0]:.1f}% maxDD {h.dd_none_med.iloc[0]:.1f}%")
            print(h[["gc_med", "gc_min", "gc_max", "gd_med", "gd_min", "gd_max", "sh_elig", "sh_dd", "sh_beats"]].round(2).to_string())
# 0.40% cost condensed
print("\n0.40%/side, FULL and OOS, timing medians:")
g = BB[(BB.cost == 0.004) & BB.per.isin(["FULL", "OOS", "IS"])]
print(g.pivot_table(index=["uni", "ov"], columns="per", values=["gc_med", "gd_med", "sh_beats"]).round(2).to_string())

# ------------------------------------------------------------------------------------------------ C
print("\n=== C. REMOVE BEST 3 MONTHS (month-end, 0.20%) ===")
crow = []
for uni in ("pit100", "pit150", "pit200"):
    for per in ("IS", "OOS", "FULL", "P1_2010_14", "P2_2015_19", "P3_2020_26"):
        a, b = PER[per]
        rn = rets(RUNS[("yahoo", uni, 0.002, 0.0, 0, "none")], a, b)
        best_none = rn.nlargest(3).index
        for ov in OVS:
            if ov == "none":
                continue
            ro = rets(RUNS[("yahoo", uni, 0.002, 0.0, 0, ov)], a, b)
            cg = lambda x: float(np.prod(1 + x.values) ** (12 / len(x)) - 1)  # noqa: E731
            own = cg(ro.drop(ro.nlargest(3).index)) - cg(rn.drop(rn.nlargest(3).index))
            sym = cg(ro.drop(best_none)) - cg(rn.drop(best_none))
            dif = rn - ro
            top_d = dif.nlargest(3).index             # months that most favour none
            bot_d = dif.nsmallest(3).index            # months that most favour the overlay
            drop_favour_none = cg(ro.drop(top_d)) - cg(rn.drop(top_d))
            drop_favour_ov = cg(ro.drop(bot_d)) - cg(rn.drop(bot_d))
            # how many 'none-favouring' months must go before the overlay matches none?
            k_flip = np.nan
            srt = dif.sort_values(ascending=False).index
            base_gap = cg(ro) - cg(rn)
            if base_gap < 0:
                for k in range(1, len(srt)):
                    if cg(ro.drop(srt[:k])) - cg(rn.drop(srt[:k])) >= 0:
                        k_flip = k
                        break
            crow.append(dict(uni=uni, per=per, ov=ov, gap=base_gap * 100, gap_own_best3_removed=own * 100,
                             gap_none_best3_removed_both=sym * 100, gap_drop3_most_favouring_none=drop_favour_none * 100,
                             gap_drop3_most_favouring_overlay=drop_favour_ov * 100, k_months_to_erase_gap=k_flip,
                             months=len(rn)))
C = pd.DataFrame(crow)
C.to_csv(os.path.join(HERE, "robust_drop3.csv"), index=False, float_format="%.4f")
for uni in ("pit150", "pit100", "pit200"):
    print(f"\n{uni}")
    print(C[(C.uni == uni) & C.per.isin(["IS", "OOS", "FULL"])].drop(columns="uni").round(2).to_string(index=False))
print("\nsub-periods, top-150:")
print(C[(C.uni == "pit150") & C.per.str.startswith("P")].drop(columns="uni").round(2).to_string(index=False))

# none vs NIFTY TR after removing the 3 best strategy months (owner's 'excess' claim)
print("\nnone and ma200 vs NIFTY TR proxy, drop 3 best months of each series (month-end, 0.20%):")
for uni in ("pit100", "pit150", "pit200"):
    for per in ("IS", "OOS", "FULL"):
        a, b = PER[per]
        for ov in ("none", "ma200", "stop15"):
            run = RUNS[("yahoo", uni, 0.002, 0.0, 0, ov)]
            mon = run["monthly"]
            t = mon[(mon.index >= pd.Period(a, "M")) & (mon.index <= pd.Period(b, "M"))]
            r, tri = t.ret.astype(float), t.tri.astype(float)
            cg = lambda x: float(np.prod(1 + x.values) ** (12 / len(x)) - 1)  # noqa: E731
            print(f"  {uni} {per:4s} {ov:6s} CAGR {cg(r)*100:5.1f}  drop3 {cg(r.drop(r.nlargest(3).index))*100:5.1f}   "
                  f"TRI {cg(tri)*100:5.1f} drop3 {cg(tri.drop(tri.nlargest(3).index))*100:5.1f}")
