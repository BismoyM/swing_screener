"""
rerun.py -- verifier (statistics + robustness lens) for round4/timing_tranches.

Imports the researcher's tt_lib READ-ONLY (no bytecode written anywhere) and re-runs every single schedule
(21 forward offsets + L) on pit_top100/150/200, fo_panel, fo_panel_fix at costs 0.20%, 0.25% (reproduction)
and 0.40% (new sensitivity), plus a regime-OFF variant (always invested) at 0.20% to test the claim that
"most of the luck enters through the once-a-month NIFTY-vs-200-DMA check".
Saves daily equity curves (normalised at T0) + flows to rerun.pkl in THIS folder only.

  PYTHONDONTWRITEBYTECODE=1 HOME=/root/Bismoy_new/bismoy ../../../venv/bin/python3 rerun.py
"""
import os
import sys

sys.dont_write_bytecode = True
import pickle  # noqa: E402
import time  # noqa: E402

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.abspath(os.path.join(HERE, "..", "timing_tranches"))
sys.path.insert(0, SRC)
import tt_lib as tl  # noqa: E402

T00 = time.time()


def say(*a):
    print(f"[{time.time() - T00:6.1f}s]", *a, flush=True)


FWD = list(range(1, 22))
SCHED = FWD + ["L"]

Y = tl.load_yahoo()
LR = tl.liquidity_rank(Y)
yidx = Y["close"].index
MK_Y = tl.Market(Y["close"], Y["open"], Y["nifty"], None, "yahoo")
UNIV_Y = {f"pit_top{k}": (LR <= k).reindex(index=yidx, columns=MK_Y.cols).fillna(False).values.astype(bool)
          for k in (100, 150, 200)}
pc, po, _ = tl.load_panel(Y, fix=False)
pcf, pof, _ = tl.load_panel(Y, fix=True)
MK_P = tl.Market(pc, po, Y["nifty"], None, "fo_panel")
MK_PF = tl.Market(pcf, pof, Y["nifty"], None, "fo_panel_fix")


def last_session(idx, month):
    m = idx[idx.to_period("M") == pd.Period(month, "M")]
    return idx.get_loc(m[-1])


U = {
    "pit_top100": (MK_Y, UNIV_Y["pit_top100"], last_session(yidx, "2010-02"), last_session(yidx, "2026-10")),
    "pit_top150": (MK_Y, UNIV_Y["pit_top150"], last_session(yidx, "2010-02"), last_session(yidx, "2026-10")),
    "pit_top200": (MK_Y, UNIV_Y["pit_top200"], last_session(yidx, "2010-02"), last_session(yidx, "2026-10")),
    "fo_panel": (MK_P, None, last_session(MK_P.idx, "2022-02"), last_session(MK_P.idx, "2026-08")),
    "fo_panel_fix": (MK_PF, None, last_session(MK_PF.idx, "2022-02"), last_session(MK_PF.idx, "2026-08")),
}

RUNS = {}
BENCH = {}
for u, (mk, univ, t0, t1) in U.items():
    mk.univ = univ
    idx = mk.idx
    nif = mk.nifty.iloc[t0:t1 + 1]
    BENCH[u] = (nif, tl.tr_series(nif, idx[t0]))
    risk_on_orig = mk.risk_on.copy()
    for regime in (True, False):
        mk.risk_on = risk_on_orig if regime else np.ones_like(risk_on_orig, dtype=bool)
        costs = [0.002, 0.0025, 0.004] if regime else [0.002]
        for cost in costs:
            for s in SCHED:
                locs = tl.schedule(idx, s)
                res = tl.simulate(mk, locs, cost)
                eq = res["eq"]
                base = eq[t0]
                e = pd.Series(eq[t0:t1 + 1] / base, index=idx[t0:t1 + 1])
                fl = dict(traded=res["traded"][t0:t1 + 1] / base, paid=res["paid"][t0:t1 + 1] / base,
                          nsell=res["nsell"][t0:t1 + 1].astype(float), nbuy=res["nbuy"][t0:t1 + 1].astype(float))
                RUNS[(u, regime, cost, str(s))] = dict(e=e, flows=fl,
                                                       picks=[(p[0], p[1], p[2]) for p in res["picks"]]
                                                       if (cost == 0.002 and regime) else None)
            say(u, "regime" if regime else "NO-regime", cost, "done")
    mk.risk_on = risk_on_orig

with open(os.path.join(HERE, "rerun.pkl"), "wb") as f:
    pickle.dump(dict(RUNS=RUNS, BENCH=BENCH, T=dict((u, (str(U[u][0].idx[U[u][2]].date()),
                                                          str(U[u][0].idx[U[u][3]].date()))) for u in U)), f)
say("saved rerun.pkl", len(RUNS), "runs")

# ---- reproduction check against the researcher's offsets.csv (cost 0.20% and 0.25%)
OFF = pd.read_csv(os.path.join(SRC, "offsets.csv"))
rows = []
for _, r in OFF.iterrows():
    key = (r.universe, True, round(float(r.cost), 4), str(r.schedule))
    e = RUNS[key]["e"]
    nif, tr_ = BENCH[r.universe]
    m, *_ = tl.window_metrics(e, nif, tr_, None, covid=False)
    rows.append(dict(universe=r.universe, cost=r.cost, schedule=r.schedule, cagr_res=r.cagr, cagr_mine=m["cagr"],
                     dd_res=r.maxdd_daily, dd_mine=m["maxdd_daily"], ex_res=r.ex_nifty_tr, ex_mine=m["ex_nifty_tr"]))
R = pd.DataFrame(rows)
R["d_cagr"] = (R.cagr_res - R.cagr_mine).abs()
R["d_dd"] = (R.dd_res - R.dd_mine).abs()
R["d_ex"] = (R.ex_res - R.ex_mine).abs()
say("reproduction vs offsets.csv: rows", len(R), "max |dCAGR|", R.d_cagr.max(), "max |dDD|", R.d_dd.max(),
    "max |dEx|", R.d_ex.max())
R.to_csv(os.path.join(HERE, "repro_check.csv"), index=False, float_format="%.7f")
