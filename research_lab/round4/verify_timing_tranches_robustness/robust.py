"""
robust.py -- statistics + robustness checks on round4/timing_tranches, using rerun.pkl (this folder).

  A. headline numbers at 0.20 / 0.25 / 0.40 %/side (decision rule re-evaluated at 0.40)
  B. sub-periods 2010-03..2014-12 / 2015-01..2019-12 / 2020-01..2026-10 (+ panel halves), K=4 fresh-split
  C. remove-best-3-months variants (own best 3, common calendar months)
  D. joint circular block bootstrap of the 22 schedules (L-minus-median, K4-minus-median, edge CI)
  E. persistence of the day ranking (Spearman) + turn-of-month vs mid-month with bootstrap CI
  F. regime OFF: is most of the cross-day dispersion created by the 200-DMA check?
  G. all C(22,4) four-day tranches + all 21 cyclic rotations of the K=4 stagger (dispersion, canonical rank)
Writes robust.out and CSVs in this folder only.
"""
import itertools
import os
import pickle
import sys

sys.dont_write_bytecode = True
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402


def spearmanr(a, b):
    ra, rb = pd.Series(a).rank().values, pd.Series(b).rank().values
    return (float(np.corrcoef(ra, rb)[0, 1]), None)

HERE = os.path.dirname(os.path.abspath(__file__))
D = pickle.load(open(os.path.join(HERE, "rerun.pkl"), "rb"))
RUNS, BENCH = D["RUNS"], D["BENCH"]
FWD = [str(i) for i in range(1, 22)]
ALL = FWD + ["L"]
CANON = ["5", "11", "16", "L"]
UNIS = ["pit_top100", "pit_top150", "pit_top200", "fo_panel", "fo_panel_fix"]
OUT = []


def say(*a):
    s = " ".join(str(x) for x in a)
    print(s, flush=True)
    OUT.append(s)


def cagr(e):
    yrs = (e.index[-1] - e.index[0]).days / 365.25
    return float((e.iloc[-1] / e.iloc[0]) ** (1 / yrs) - 1)


def mdd(e):
    return float((e / e.cummax() - 1).min())


def me_vals(e):
    return e.groupby(e.index.to_period("M")).last()


def mret(e):
    return me_vals(e).pct_change().iloc[1:]


def eq(u, s, cost=0.002, regime=True):
    return RUNS[(u, regime, cost, s)]["e"]


def tranche(u, offs, cost=0.002, regime=True, a=None, b=None):
    parts = []
    for o in offs:
        e = eq(u, o, cost, regime)
        if a is not None:
            e = e[(e.index >= a) & (e.index <= b)]
        parts.append(e / e.iloc[0])
    return sum(parts) / len(parts)


def window(e, a, b):
    w = e[(e.index >= a) & (e.index <= b)]
    return w / w.iloc[0]


def pct(x):
    return f"{100 * x:+.2f}"


# ================================================================================ A. headline at 3 costs
say("=" * 110)
say("A. HEADLINE NUMBERS AND THE PRE-REGISTERED DECISION AT 0.20 / 0.25 / 0.40 %/side (full windows)")
say("=" * 110)
rowsA = []
for u in UNIS:
    nif, tr_ = BENCH[u]
    trc = cagr(tr_)
    for cost in (0.002, 0.0025, 0.004):
        c = {s: cagr(eq(u, s, cost)) for s in ALL}
        dd = {s: mdd(eq(u, s, cost)) for s in ALL}
        k4 = tranche(u, CANON, cost)
        k21 = tranche(u, FWD, cost)
        med_c = float(np.median([c[s] for s in FWD]))
        med_dd = float(np.median([dd[s] for s in FWD]))
        rank_L = 1 + sum(c[s] > c["L"] for s in FWD)
        k4c, k4dd = cagr(k4), mdd(k4)
        ph = [[str(p + d) for d in (0, 5, 11, 16)] for p in range(1, 6)]
        ph_c = [cagr(tranche(u, x, cost)) for x in ph]
        r = dict(universe=u, cost=cost, L=c["L"], L_rank=rank_L, median=med_c, worst=min(c[s] for s in FWD),
                 best=max(c[s] for s in FWD), sd21=float(np.std([c[s] for s in FWD], ddof=1)), K4=k4c, K21=cagr(k21),
                 K4_ph_med=float(np.median(ph_c)), sdK4ph=float(np.std(ph_c, ddof=1)), tr=trc,
                 L_dd=dd["L"], med_dd=med_dd, K4_dd=k4dd, cond1=(k4c - trc) >= (med_c - trc), cond2=k4dd >= med_dd,
                 margin1=k4c - med_c, luck_share=(c["L"] - med_c) / (c["L"] - trc))
        rowsA.append(r)
        say(f"{u:13s} cost {cost:.4f}: L {100*c['L']:.2f}% (rank {rank_L}/21) | median day {100*med_c:.2f}% "
            f"[{100*r['worst']:.1f}..{100*r['best']:.1f}, SD {100*r['sd21']:.2f}] | K4 canon {100*k4c:.2f}% | "
            f"K4 phases med {100*r['K4_ph_med']:.2f}% (SD {100*r['sdK4ph']:.2f}) | K21 {100*r['K21']:.2f}% | TR {100*trc:.2f}%")
        say(f"{'':13s}   maxDD: L {100*dd['L']:.1f}% median-day {100*med_dd:.1f}% K4 {100*k4dd:.1f}% | "
            f"cond1 {'pass' if r['cond1'] else 'FAIL'} (K4-median {pct(r['margin1'])} pt) cond2 "
            f"{'pass' if r['cond2'] else 'FAIL'} | luck share of L's edge {100*r['luck_share']:.0f}%")
pd.DataFrame(rowsA).to_csv(os.path.join(HERE, "A_costs.csv"), index=False, float_format="%.6f")

# ================================================================================ B. sub-periods
say("")
say("=" * 110)
say("B. SUB-PERIODS (each window on its own; K4 / K21 = fresh equal split at the window start)")
say("=" * 110)
SUBS = {"pit": [("2010-03..2014-12", "2010-02-26", "2014-12-31"), ("2015-01..2019-12", "2014-12-31", "2019-12-31"),
                ("2020-01..2026-10", "2019-12-31", "2026-10-31"), ("2020-01..2026-10 ex Feb-Apr20", None, None),
                ("2021-01..2026-10", "2020-12-31", "2026-10-31")],
        "fo": [("2022-03..2024-06", "2022-02-28", "2024-06-30"), ("2024-07..2026-08", "2024-06-30", "2026-08-31")]}
rowsB = []


def sub_eq(e, a, b):
    # window starts at the LAST session on/before a
    st = e.index[e.index <= pd.Timestamp(a)][-1]
    w = e[(e.index >= st) & (e.index <= b)]
    return w / w.iloc[0]


for u in UNIS:
    nif, tr_ = BENCH[u]
    fam = "pit" if u.startswith("pit") else "fo"
    for cost in (0.002, 0.004):
        for name, a, b in SUBS[fam]:
            if a is None:   # 2020-26 excluding Feb-Apr 2020: drop those 3 calendar months from monthly returns
                def mr(e):
                    r = mret(sub_eq(e, "2019-12-31", "2026-10-31"))
                    return r[~r.index.isin(pd.period_range("2020-02", "2020-04", freq="M"))]
                tr_m = mr(tr_)
                ex = lambda r: float((1 + r).prod() ** (12 / len(r)) - 1)  # noqa: E731
                c = {s: ex(mr(eq(u, s, cost))) for s in ALL}
                parts = [mr(eq(u, s, cost)) for s in CANON]
                # fresh split K4 on the monthly path (approx: re-equalised monthly)
                k4r = sum(parts) / 4
                k4c = ex(k4r)
                k21c = ex(sum(mr(eq(u, s, cost)) for s in FWD) / 21)
                trc = ex(tr_m)
                dd = {s: np.nan for s in ALL}
                k4dd = np.nan
            else:
                trc = cagr(sub_eq(tr_, a, b))
                c, dd = {}, {}
                for s in ALL:
                    w = sub_eq(eq(u, s, cost), a, b)
                    c[s], dd[s] = cagr(w), mdd(w)
                k4 = sum(sub_eq(eq(u, s, cost), a, b) for s in CANON) / 4
                k21 = sum(sub_eq(eq(u, s, cost), a, b) for s in FWD) / 21
                k4c, k4dd, k21c = cagr(k4), mdd(k4), cagr(k21)
            med_c = float(np.median([c[s] for s in FWD]))
            med_dd = float(np.nanmedian([dd[s] for s in FWD])) if a is not None else np.nan
            rank_L = 1 + sum(c[s] > c["L"] for s in FWD)
            r = dict(universe=u, cost=cost, period=name, tr=trc, L=c["L"], L_rank=rank_L, median=med_c, K4=k4c,
                     K21=k21c, L_minus_med=c["L"] - med_c, K4_minus_med=k4c - med_c, K4_minus_L=k4c - c["L"],
                     med_ex_tr=med_c - trc, L_dd=dd["L"], med_dd=med_dd, K4_dd=k4dd,
                     cond1=k4c >= med_c, cond2=(k4dd >= med_dd) if a is not None else None)
            rowsB.append(r)
B = pd.DataFrame(rowsB)
B.to_csv(os.path.join(HERE, "B_subperiods.csv"), index=False, float_format="%.6f")
for cost in (0.002, 0.004):
    say(f"-- cost {cost:.3%}/side.  columns: CAGR of L (rank of 21) | median day | K4 {{5,11,16,L}} | K21 | NIFTY TR || "
        "median-day ex TR | L-median | K4-median | maxDD L / median / K4 | decision cond1, cond2")
    for _, r in B[B.cost == cost].iterrows():
        ddtxt = (f"{100*r.L_dd:5.1f}/{100*r.med_dd:5.1f}/{100*r.K4_dd:5.1f}" if np.isfinite(r.L_dd) else "      n/a        ")
        say(f"  {r.universe:12s} {r.period:28s} L {100*r.L:6.1f}% ({int(r.L_rank):2d}) med {100*r['median']:6.1f}% "
            f"K4 {100*r.K4:6.1f}% K21 {100*r.K21:6.1f}% TR {100*r.tr:5.1f}% || exTR {pct(r.med_ex_tr):>6} "
            f"L-med {pct(r.L_minus_med):>6} K4-med {pct(r.K4_minus_med):>6} || DD {ddtxt} | "
            f"{'pass' if r.cond1 else 'FAIL'} {'' if r.cond2 is None else ('pass' if r.cond2 else 'FAIL')}")

# ================================================================================ C. remove best 3 months
say("")
say("=" * 110)
say("C. REMOVE-THE-BEST-3-MONTHS VARIANTS (full window, monthly returns; CAGR of the remaining months)")
say("=" * 110)


def cg_m(r):
    return float((1 + r).prod() ** (12 / len(r)) - 1)


def mdd_m(r):
    e = (1 + r).cumprod()
    e = pd.concat([pd.Series([1.0]), e.reset_index(drop=True)])
    return float((e / e.cummax() - 1).min())


rowsC = []
for u in UNIS:
    nif, tr_ = BENCH[u]
    for cost in (0.002, 0.004):
        M = pd.DataFrame({s: mret(eq(u, s, cost)) for s in ALL})
        K4m = mret(tranche(u, CANON, cost))       # the drifting K4 book's monthly returns (as in the study)
        K21m = mret(tranche(u, FWD, cost))
        TRm = mret(tr_)
        NFm = mret(nif)
        med_m = M[FWD].median(axis=1)
        variants = {
            "none": [],
            "3 best NIFTY months": list(NFm.nlargest(3).index),
            "3 months L beat median most": list((M["L"] - med_m).nlargest(3).index),
            "3 months K4 beat median most": list((K4m - med_m).nlargest(3).index),
            "3 months K4 lagged median most": list((K4m - med_m).nsmallest(3).index),
            "3 widest cross-day spread": list((M[FWD].max(axis=1) - M[FWD].min(axis=1)).nlargest(3).index),
            "3 best median-day months": list(med_m.nlargest(3).index),
        }
        for vn, drop in variants.items():
            keep = ~M.index.isin(drop)
            c = {s: cg_m(M.loc[keep, s]) for s in ALL}
            med_c = float(np.median([c[s] for s in FWD]))
            r = dict(universe=u, cost=cost, variant=vn, dropped=";".join(str(x) for x in drop), L=c["L"],
                     L_rank=1 + sum(c[s] > c["L"] for s in FWD), median=med_c, K4=cg_m(K4m[keep]), K21=cg_m(K21m[keep]),
                     tr=cg_m(TRm[keep]))
            r["med_ex_tr"] = r["median"] - r["tr"]
            r["L_ex_tr"] = r["L"] - r["tr"]
            r["cond1"] = r["K4"] >= r["median"]
            rowsC.append(r)
        # own-best-3 (each series drops ITS OWN 3 best months; benchmark drops its own 3 best)
        own = {s: cg_m(M[s].drop(M[s].nlargest(3).index)) for s in ALL}
        med_c = float(np.median([own[s] for s in FWD]))
        r = dict(universe=u, cost=cost, variant="own 3 best months (each series)", dropped="own", L=own["L"],
                 L_rank=1 + sum(own[s] > own["L"] for s in FWD), median=med_c,
                 K4=cg_m(K4m.drop(K4m.nlargest(3).index)), K21=cg_m(K21m.drop(K21m.nlargest(3).index)),
                 tr=cg_m(TRm.drop(TRm.nlargest(3).index)))
        r["med_ex_tr"] = r["median"] - r["tr"]
        r["L_ex_tr"] = r["L"] - r["tr"]
        r["cond1"] = r["K4"] >= r["median"]
        rowsC.append(r)
C = pd.DataFrame(rowsC)
C.to_csv(os.path.join(HERE, "C_drop_best3.csv"), index=False, float_format="%.6f")
for cost in (0.002, 0.004):
    say(f"-- cost {cost:.3%}/side.  L (rank) | median day | K4 canon | K21 | NIFTY TR || median-day ex TR | L ex TR | K4>=median?")
    for _, r in C[C.cost == cost].iterrows():
        say(f"  {r.universe:12s} {r.variant:34s} L {100*r.L:6.2f}% ({int(r.L_rank):2d}) med {100*r['median']:6.2f}% "
            f"K4 {100*r.K4:6.2f}% K21 {100*r.K21:6.2f}% TR {100*r.tr:6.2f}% || {pct(r.med_ex_tr):>6} {pct(r.L_ex_tr):>6} "
            f"{'yes' if r.cond1 else 'NO'}  [{r.dropped}]")

# ================================================================================ D. block bootstrap
say("")
say("=" * 110)
say("D. JOINT CIRCULAR BLOCK BOOTSTRAP OF CALENDAR MONTHS (all schedules resampled together; 5000 draws)")
say("=" * 110)
rowsD = []
rng = np.random.default_rng(20261104)
for u in UNIS:
    nif, tr_ = BENCH[u]
    cost = 0.002
    M = pd.DataFrame({s: mret(eq(u, s, cost)) for s in ALL})
    K4m = mret(tranche(u, CANON, cost)).values
    K21m = mret(tranche(u, FWD, cost)).values
    TRm = mret(tr_).values
    X = M[FWD].values
    Lm = M["L"].values
    T = len(TRm)
    for block in (6, 12):
        nb = int(np.ceil(T / block))
        n = 5000
        res = np.empty((n, 8))
        for k in range(n):
            st = rng.integers(0, T, nb)
            ii = ((st[:, None] + np.arange(block)[None, :]).ravel()[:T]) % T
            g = lambda r: np.prod(1 + r[ii], axis=0) ** (12 / T) - 1  # noqa: E731
            cx = g(X)
            med = np.median(cx)
            cL, c4, c21, ct = g(Lm), g(K4m), g(K21m), g(TRm)
            res[k] = [cL - med, c4 - med, c4 - cL, c21 - med, med - ct, cL - ct, 1 + np.sum(cx > cL), c4 - ct]
        q = lambda j, p: float(np.quantile(res[:, j], p))  # noqa: E731
        r = dict(universe=u, block=block,
                 L_minus_med_p05=q(0, .05), L_minus_med_p50=q(0, .5), L_minus_med_p95=q(0, .95),
                 P_L_gt_med=float((res[:, 0] > 0).mean()),
                 K4_minus_med_p05=q(1, .05), K4_minus_med_p50=q(1, .5), K4_minus_med_p95=q(1, .95),
                 P_K4_ge_med=float((res[:, 1] >= 0).mean()),
                 K4_minus_L_p05=q(2, .05), K4_minus_L_p50=q(2, .5), K4_minus_L_p95=q(2, .95),
                 P_K4_ge_L=float((res[:, 2] >= 0).mean()),
                 med_ex_tr_p05=q(4, .05), med_ex_tr_p50=q(4, .5), med_ex_tr_p95=q(4, .95),
                 P_med_ex_le0=float((res[:, 4] <= 0).mean()),
                 L_ex_tr_p05=q(5, .05), L_ex_tr_p95=q(5, .95), P_L_ex_le0=float((res[:, 5] <= 0).mean()),
                 K4_ex_tr_p05=q(7, .05), K4_ex_tr_p95=q(7, .95), P_K4_ex_le0=float((res[:, 7] <= 0).mean()),
                 L_rank_mean=float(res[:, 6].mean()), P_L_rank_le5=float((res[:, 6] <= 5).mean()))
        rowsD.append(r)
        say(f"{u:13s} block {block:2d}: L-median {pct(r['L_minus_med_p05'])}..{pct(r['L_minus_med_p95'])} "
            f"(P>0 {r['P_L_gt_med']:.2f}) | K4-median {pct(r['K4_minus_med_p05'])}..{pct(r['K4_minus_med_p95'])} "
            f"(P>=0 {r['P_K4_ge_med']:.2f}) | K4-L {pct(r['K4_minus_L_p05'])}..{pct(r['K4_minus_L_p95'])} "
            f"(P>=0 {r['P_K4_ge_L']:.2f})")
        say(f"{'':13s}           median-day ex TR 90% CI {pct(r['med_ex_tr_p05'])}..{pct(r['med_ex_tr_p95'])} "
            f"P(<=0) {r['P_med_ex_le0']:.2f} | L ex TR {pct(r['L_ex_tr_p05'])}..{pct(r['L_ex_tr_p95'])} "
            f"P(<=0) {r['P_L_ex_le0']:.2f} | K4 ex TR {pct(r['K4_ex_tr_p05'])}..{pct(r['K4_ex_tr_p95'])} "
            f"P(<=0) {r['P_K4_ex_le0']:.2f}")
pd.DataFrame(rowsD).to_csv(os.path.join(HERE, "D_bootstrap.csv"), index=False, float_format="%.5f")

# ================================================================================ E. persistence
say("")
say("=" * 110)
say("E. PERSISTENCE OF THE DAY RANKING, TURN-OF-MONTH vs MID-MONTH")
say("=" * 110)
TOM = [str(x) for x in (17, 18, 19, 20, 21, 1, 2, 3)]
MID = [str(x) for x in range(6, 17)]
P3 = [("2010-14", "2010-02-26", "2014-12-31"), ("2015-19", "2014-12-31", "2019-12-31"),
      ("2020-26", "2019-12-31", "2026-10-31")]
rowsE = []
for u in UNIS[:3]:
    cc = {}
    for name, a, b in P3:
        cc[name] = np.array([cagr(sub_eq(eq(u, s), a, b)) for s in FWD])
    rho = {f"{x} vs {y}": spearmanr(cc[x], cc[y])[0] for x, y in
           (("2010-14", "2015-19"), ("2015-19", "2020-26"), ("2010-14", "2020-26"))}
    say(f"{u:12s} Spearman of the 21 days' CAGRs: " + " | ".join(f"{k} {v:+.2f}" for k, v in rho.items()))
    for name, a, b in P3:
        c = dict(zip(FWD, cc[name]))
        tom = float(np.mean([c[s] for s in TOM]))
        mid = float(np.mean([c[s] for s in MID]))
        say(f"{'':12s}   {name}: turn-of-month mean {100*tom:5.1f}% vs mid-month mean {100*mid:5.1f}% -> {pct(tom-mid)} pt")
        rowsE.append(dict(universe=u, period=name, tom=tom, mid=mid, diff=tom - mid))
    # whole-window TOM-mid with a block bootstrap, with and without Feb-Apr 2020
    M = pd.DataFrame({s: mret(eq(u, s)) for s in FWD})
    for excl in (False, True):
        MM = M[~M.index.isin(pd.period_range("2020-02", "2020-04", freq="M"))] if excl else M
        X = MM.values
        T = len(X)
        ti = [FWD.index(s) for s in TOM]
        mi = [FWD.index(s) for s in MID]
        g = lambda ii: np.prod(1 + X[ii], axis=0) ** (12 / T) - 1  # noqa: E731
        base = g(np.arange(T))
        d0 = base[ti].mean() - base[mi].mean()
        bs = []
        for k in range(4000):
            st = rng.integers(0, T, int(np.ceil(T / 12)))
            ii = ((st[:, None] + np.arange(12)[None, :]).ravel()[:T]) % T
            cx = g(ii)
            bs.append(cx[ti].mean() - cx[mi].mean())
        bs = np.array(bs)
        say(f"{'':12s}   whole window{' ex Feb-Apr 2020' if excl else ''}: TOM-mid {pct(d0)} pt, 12m-block bootstrap 90% CI "
            f"{pct(np.quantile(bs, .05))}..{pct(np.quantile(bs, .95))}, P(<=0) {np.mean(bs <= 0):.2f}")
pd.DataFrame(rowsE).to_csv(os.path.join(HERE, "E_tom_mid.csv"), index=False, float_format="%.6f")

# ================================================================================ F. regime off
say("")
say("=" * 110)
say("F. REGIME OFF (always invested, same everything else) -- does the 200-DMA check create most of the luck?")
say("=" * 110)
rowsF = []
for u in UNIS:
    for regime in (True, False):
        c = {s: cagr(eq(u, s, 0.002, regime)) for s in ALL}
        dd = {s: mdd(eq(u, s, 0.002, regime)) for s in ALL}
        v = np.array([c[s] for s in FWD])
        med = float(np.median(v))
        k4 = tranche(u, CANON, 0.002, regime)
        ph = [cagr(tranche(u, [str(p + d) for d in (0, 5, 11, 16)], 0.002, regime)) for p in range(1, 6)]
        r = dict(universe=u, regime=regime, sd21=float(v.std(ddof=1)), range21=float(v.max() - v.min()), median=med,
                 L=c["L"], L_rank=1 + int((v > c["L"]).sum()), L_minus_med=c["L"] - med, K4=cagr(k4),
                 K4_minus_med=cagr(k4) - med, sdK4ph=float(np.std(ph, ddof=1)),
                 med_dd=float(np.median([dd[s] for s in FWD])), K4_dd=mdd(k4))
        rowsF.append(r)
        say(f"{u:13s} regime {'ON ' if regime else 'OFF'}: SD of 21 day-CAGRs {100*r['sd21']:.2f} pt, range "
            f"{100*r['range21']:.1f} pt | median {100*med:.1f}% L {100*c['L']:.1f}% (rank {r['L_rank']}) L-med "
            f"{pct(r['L_minus_med'])} | K4 {100*r['K4']:.1f}% K4-med {pct(r['K4_minus_med'])} | K4-phase SD "
            f"{100*r['sdK4ph']:.2f} | maxDD med {100*r['med_dd']:.1f}% K4 {100*r['K4_dd']:.1f}%")
F = pd.DataFrame(rowsF)
F.to_csv(os.path.join(HERE, "F_regime_off.csv"), index=False, float_format="%.6f")

# ================================================================================ G. all 4-day tranches
say("")
say("=" * 110)
say("G. EVERY 4-DAY TRANCHE: all C(22,4)=7315 subsets of {1..21, L}; 21 cyclic rotations of the {p,p+5,p+11,p+16} stagger")
say("=" * 110)
rowsG = []
for u in UNIS:
    for cost in (0.002, 0.004):
        E = np.vstack([eq(u, s, cost).values for s in ALL])            # 22 x T, each normalised at T0
        idx = eq(u, "L", cost).index
        yrs = (idx[-1] - idx[0]).days / 365.25
        single_c = E[:21, -1] ** (1 / yrs) - 1
        single_dd = (E[:21] / np.maximum.accumulate(E[:21], axis=1) - 1).min(axis=1)
        med_c, med_dd = np.median(single_c), np.median(single_dd)
        combos = list(itertools.combinations(range(22), 4))
        cg, dd = np.empty(len(combos)), np.empty(len(combos))
        for i0 in range(0, len(combos), 800):
            cb = np.array(combos[i0:i0 + 800])
            P = E[cb].mean(axis=1)
            cg[i0:i0 + 800] = P[:, -1] ** (1 / yrs) - 1
            dd[i0:i0 + 800] = (P / np.maximum.accumulate(P, axis=1) - 1).min(axis=1)
        canon_i = combos.index(tuple(sorted(ALL.index(s) for s in CANON)))
        rot = []
        for p in range(1, 22):
            days = sorted({((p + d - 1) % 21) + 1 for d in (0, 5, 11, 16)})
            rot.append(combos.index(tuple(sorted(FWD.index(str(x)) for x in days))))
        rot = np.array(rot)
        hasL = np.array([21 in cbx for cbx in combos])
        r = dict(universe=u, cost=cost, n=len(combos), single_sd=float(np.std(single_c, ddof=1)),
                 all_sd=float(cg.std(ddof=1)), all_p05=float(np.quantile(cg, .05)), all_p95=float(np.quantile(cg, .95)),
                 all_med=float(np.median(cg)), rot_sd=float(cg[rot].std(ddof=1)), rot_min=float(cg[rot].min()),
                 rot_max=float(cg[rot].max()), rot_med=float(np.median(cg[rot])),
                 canon=float(cg[canon_i]), canon_pct=float((cg < cg[canon_i]).mean()),
                 frac_all_cond1=float((cg >= med_c).mean()), frac_all_both=float(((cg >= med_c) & (dd >= med_dd)).mean()),
                 frac_rot_cond1=float((cg[rot] >= med_c).mean()),
                 frac_rot_both=float(((cg[rot] >= med_c) & (dd[rot] >= med_dd)).mean()),
                 frac_withL_cond1=float((cg[hasL] >= med_c).mean()),
                 frac_all_cond2=float((dd >= med_dd).mean()), med_single=float(med_c), med_single_dd=float(med_dd),
                 rot_dd_med=float(np.median(dd[rot])), rot_dd_worst=float(dd[rot].min()), all_dd_med=float(np.median(dd)))
        rowsG.append(r)
        say(f"{u:13s} cost {cost:.4f}: single-day SD {100*r['single_sd']:.2f} | 21 cyclic K4 rotations SD "
            f"{100*r['rot_sd']:.2f} ({100*r['rot_min']:.1f}..{100*r['rot_max']:.1f}, med {100*r['rot_med']:.1f}) | all 7315 "
            f"4-subsets SD {100*r['all_sd']:.2f} (5-95% {100*r['all_p05']:.1f}..{100*r['all_p95']:.1f})")
        say(f"{'':13s}   median single day {100*med_c:.2f}% / DD {100*med_dd:.1f}% | canonical {{5,11,16,L}} {100*r['canon']:.2f}% "
            f"= {100*r['canon_pct']:.0f}th pct of all subsets | cond1 passes in {100*r['frac_all_cond1']:.0f}% of all "
            f"subsets, {100*r['frac_rot_cond1']:.0f}% of rotations; both conds {100*r['frac_all_both']:.0f}% / "
            f"{100*r['frac_rot_both']:.0f}%; cond2 alone {100*r['frac_all_cond2']:.0f}% of all subsets | rotation DD med "
            f"{100*r['rot_dd_med']:.1f}% worst {100*r['rot_dd_worst']:.1f}%")
pd.DataFrame(rowsG).to_csv(os.path.join(HERE, "G_all_k4.csv"), index=False, float_format="%.6f")

open(os.path.join(HERE, "robust.out"), "w").write("\n".join(OUT) + "\n")
print("written robust.out")
