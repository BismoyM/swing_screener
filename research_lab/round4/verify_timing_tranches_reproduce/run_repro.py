"""run_repro.py -- verifier re-run of every single schedule (21 forward offsets + L) on PIT top-100/150/200 and
the F&O panel at 0.20%/0.25% per side, plus the K=2/3/4 canonical + phase tranches and K=21, with the verifier's
own engine (vlib.py). Compares with the researcher's offsets.csv / tranches.csv. Writes v_offsets.csv,
v_tranches.csv, v_eq.pkl, run_repro.out."""
import os
import pickle
import sys
import time

import numpy as np
import pandas as pd

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import vlib as V  # noqa: E402

RES = os.path.join(HERE, "..", "timing_tranches")
t0 = time.time()
OUT = []


def say(*a):
    s = " ".join(str(x) for x in a)
    print(s, flush=True)
    OUT.append(s)


Y = V.load_yahoo()
say("yahoo rows", len(Y["close"]), "dropped", Y["info"]["dropped"], "stale", Y["info"]["stale"],
    "spikes", Y["info"]["spikes"])
say("shifts", Y["info"]["shifts"])
LR = V.liq_rank(Y["close"], Y["volume"])
yidx = Y["close"].index
PC, PO, PEV, _, _ = V.load_panel()
say("panel", PC.shape, "split events", len(PEV))


def last_loc(idx, ym):
    m = np.flatnonzero(idx.to_period("M") == pd.Period(ym, "M"))
    return int(m[-1])


UNI = {}
for k in (100, 150, 200):
    UNI[f"pit_top{k}"] = dict(book=V.Book(Y["close"], Y["open"], Y["nifty"], LR <= k),
                             t0=last_loc(yidx, "2010-02"), t1=last_loc(yidx, "2026-10"))
UNI["fo_panel"] = dict(book=V.Book(PC, PO, Y["nifty"], None), t0=last_loc(PC.index, "2022-02"),
                       t1=last_loc(PC.index, "2026-08"))
SCHED = [str(i) for i in range(1, 22)] + ["L"]
ROWS, EQ, MON, FL = [], {}, {}, {}
for u, D in UNI.items():
    b = D["book"]
    a, z = D["t0"], D["t1"]
    idx = b.idx
    nif = b.nifty.iloc[a:z + 1]
    assert nif.notna().all()
    yrs = (idx[a:z + 1] - idx[a]).days / 365.25
    tr = nif / nif.iloc[0] * (1 + V.TR_YIELD) ** np.asarray(yrs)
    for cost in (0.002, 0.0025):
        for s in SCHED:
            days = V.rank_days(idx, s)
            r = V.run(b, days, cost)
            e = pd.Series(r["eq"][a:z + 1] / r["eq"][a], index=idx[a:z + 1])
            m, rm = V.metrics(e, nif, tr)
            ww = e.shift(1).values[1:]
            m["turn"] = float(np.nansum(r["tv"][a + 1:z + 1] / r["eq"][a] / ww) / ((idx[z] - idx[a]).days / 365.25))
            m["sells_pa"] = float(r["nsell"][a + 1:z + 1].sum() / ((idx[z] - idx[a]).days / 365.25))
            m.update(universe=u, cost=cost, schedule=s)
            ROWS.append(m)
            EQ[(u, cost, s)] = e
            MON[(u, cost, s)] = rm
            FL[(u, cost, s)] = r["log"]
        say(f"{u} {cost} done {time.time() - t0:.0f}s")
OFFV = pd.DataFrame(ROWS)
OFFV.to_csv(os.path.join(HERE, "v_offsets.csv"), index=False, float_format="%.6f")

# tranches
CANON = {"K2 canonical": ["11", "L"], "K3 canonical": ["7", "14", "L"], "K4 canonical": ["5", "11", "16", "L"]}
PH = {"K2": (10, [0, 11]), "K3": (7, [0, 7, 14]), "K4": (5, [0, 5, 11, 16])}
CFG = dict(CANON)
for k, (n, base) in PH.items():
    for p in range(1, n + 1):
        CFG[f"{k} phase p={p}"] = [str(p + x) for x in base]
CFG["K21 all offsets"] = [str(i) for i in range(1, 22)]
TROWS = []
for u, D in UNI.items():
    b = D["book"]
    a, z = D["t0"], D["t1"]
    nif = b.nifty.iloc[a:z + 1]
    yrs = (b.idx[a:z + 1] - b.idx[a]).days / 365.25
    tr = nif / nif.iloc[0] * (1 + V.TR_YIELD) ** np.asarray(yrs)
    for cost in (0.002, 0.0025):
        for lab, offs in CFG.items():
            E = sum(EQ[(u, cost, o)] for o in offs) / len(offs)
            m, rm = V.metrics(E, nif, tr)
            m.update(universe=u, cost=cost, config=lab)
            TROWS.append(m)
            EQ[(u, cost, lab)] = E
            MON[(u, cost, lab)] = rm
TRV = pd.DataFrame(TROWS)
TRV.to_csv(os.path.join(HERE, "v_tranches.csv"), index=False, float_format="%.6f")

# ------------------------------------------------------------------ compare with researcher
OFF = pd.read_csv(os.path.join(RES, "offsets.csv"))
OFF["schedule"] = OFF["schedule"].astype(str)
TRA = pd.read_csv(os.path.join(RES, "tranches.csv"))
mp = {"cagr": "cagr", "ex_tr": "ex_nifty_tr", "mdd": "maxdd_daily", "mdd_m": "maxdd_month", "pos": "pos_months_pct",
      "t": "t_nw_ex_tr"}
j = OFFV.merge(OFF, on=["universe", "cost", "schedule"], suffixes=("", "_r"))
say("\nSINGLE SCHEDULES: rows matched", len(j), "of", len(OFFV))
for mine, theirs in mp.items():
    d = (j[mine] - j[theirs]).abs()
    say(f"  {mine:6s} vs {theirs:14s}: max |diff| {d.max():.2e}  (mean {d.mean():.2e})")
jt = TRV.merge(TRA[TRA.row_type == "config"], on=["universe", "cost", "config"], suffixes=("", "_r"))
say("TRANCHES: rows matched", len(jt), "of", len(TRV))
for mine, theirs in mp.items():
    d = (jt[mine] - jt[theirs]).abs()
    say(f"  {mine:6s} vs {theirs:14s}: max |diff| {d.max():.2e}")

# headline block
say("\nHEADLINE (cost 0.20%)")
for u in UNI:
    g = OFFV[(OFFV.universe == u) & (OFFV.cost == 0.002)]
    f = g[g.schedule != "L"]
    L = g[g.schedule == "L"].iloc[0]
    t = TRV[(TRV.universe == u) & (TRV.cost == 0.002)]
    k4 = t[t.config == "K4 canonical"].iloc[0]
    k21 = t[t.config == "K21 all offsets"].iloc[0]
    ph = t[t.config.str.startswith("K4 phase")]
    rank = int((f.cagr > L.cagr).sum() + 1)
    say(f"{u:11s} L cagr {L.cagr:.4f} exTR {L.ex_tr:+.4f} mdd {L.mdd:.3f} pos {L.pos:.3f} t {L.t:.2f} rank {rank}/21")
    say(f"{'':11s} median cagr {f.cagr.median():.4f} exTR {f.ex_tr.median():+.4f} mdd {f.mdd.median():.3f} "
        f"pos {f.pos.median():.3f} t {f.t.median():.2f} | worst cagr {f.cagr.min():.4f} mdd {f.mdd.min():.3f} "
        f"| best cagr {f.cagr.max():.4f} mdd {f.mdd.max():.3f}")
    say(f"{'':11s} luck share (L-med)/L = {(L.ex_tr - f.ex_tr.median()) / L.ex_tr:.3f} | (L-K21)/L = "
        f"{(L.ex_tr - k21.ex_tr) / L.ex_tr:.3f} | (L-meanday)/L = {(L.ex_tr - f.ex_tr.mean()) / L.ex_tr:.3f}")
    say(f"{'':11s} K4 cagr {k4.cagr:.4f} exTR {k4.ex_tr:+.4f} mdd {k4.mdd:.3f} pos {k4.pos:.3f} t {k4.t:.2f} | "
        f"cond1 {k4.ex_tr - f.ex_tr.median():+.4f} cond2 {k4.mdd - f.mdd.median():+.4f}")
    say(f"{'':11s} K21 cagr {k21.cagr:.4f} mdd {k21.mdd:.3f} | K4 phases cagr min/med/max {ph.cagr.min():.4f}/"
        f"{ph.cagr.median():.4f}/{ph.cagr.max():.4f} mdd med {ph.mdd.median():.3f}")
    say(f"{'':11s} SD cagr single (ddof1) {f.cagr.std():.4f} (ddof0 {f.cagr.std(ddof=0):.4f}) | K4 phases SD "
        f"{ph.cagr.std():.4f} (ddof0 {ph.cagr.std(ddof=0):.4f})")
    say(f"{'':11s} NIFTY cagr {V.cagr(UNI[u]['book'].nifty.iloc[UNI[u]['t0']:UNI[u]['t1'] + 1]):.4f}")

pickle.dump(dict(EQ={k: v for k, v in EQ.items() if k[1] == 0.002}, MON=MON, FL={k: v for k, v in FL.items() if k[1] == 0.002}),
            open(os.path.join(HERE, "v_eq.pkl"), "wb"))
open(os.path.join(HERE, "run_repro.out"), "w").write("\n".join(OUT) + "\n")
say(f"done {time.time() - t0:.0f}s")
