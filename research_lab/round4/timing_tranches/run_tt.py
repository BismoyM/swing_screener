"""
run_tt.py -- every config pre-registered in prereg.json: 22 single schedules (forward offsets 1..21 + live L)
x 5 universes x 2 costs, and 26 tranche aggregations per universe x cost. Writes offsets.csv, tranches.csv,
yearly_2L.csv, results.pkl, run_tt.out (report.py turns results.pkl into report.txt).

  cd research_lab/round4/timing_tranches
  PYTHONDONTWRITEBYTECODE=1 HOME=/root/Bismoy_new/bismoy ../../../venv/bin/python3 run_tt.py
"""
import os
import pickle
import sys
import time

import numpy as np
import pandas as pd

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import tt_lib as tl  # noqa: E402

T0_ = time.time()
LOG = []


def say(*a):
    s = f"[{time.time() - T0_:6.1f}s] " + " ".join(str(x) for x in a)
    print(s, flush=True)
    LOG.append(s)


FWD = list(range(1, 22))
SCHED = FWD + ["L"]
COSTS = [0.002, 0.0025]
CANON = {"K2": [11, "L"], "K3": [7, 14, "L"], "K4": [5, 11, 16, "L"]}
PHASE = {"K2": (10, [0, 11]), "K3": (7, [0, 7, 14]), "K4": (5, [0, 5, 11, 16])}


def tranche_configs():
    cfg = [(f"{k} canonical", k, v) for k, v in CANON.items()]
    for k, (np_, base) in PHASE.items():
        for p in range(1, np_ + 1):
            cfg.append((f"{k} phase p={p}", k, [p + b for b in base]))
    cfg.append(("K21 all offsets", "K21", FWD))
    return cfg


# ----------------------------------------------------------------------------------------------- data
Y = tl.load_yahoo()
LR = tl.liquidity_rank(Y)
yidx = Y["close"].index
say("yahoo", len(yidx), yidx[0].date(), "..", yidx[-1].date(), "| tickers", Y["close"].shape[1])
MK_Y = tl.Market(Y["close"], Y["open"], Y["nifty"], None, "yahoo")
UNIV_Y = {f"pit_top{k}": (LR <= k).reindex(index=yidx, columns=MK_Y.cols).fillna(False).values.astype(bool)
          for k in (100, 150, 200)}
pc, po, plog = tl.load_panel(Y, fix=False)
pcf, pof, plogf = tl.load_panel(Y, fix=True)
say("panel", len(pc), pc.index[0].date(), "..", pc.index[-1].date(), "| names", pc.shape[1],
    "| split adjustments", len(plog["splits"]), "| artefact fixes (fix variant)", len(plogf["fixes"]))
for f in plogf["fixes"]:
    say("   fix", f)
MK_P = tl.Market(pc, po, Y["nifty"], None, "fo_panel")
MK_PF = tl.Market(pcf, pof, Y["nifty"], None, "fo_panel_fix")


def last_session(idx, month):
    m = idx[idx.to_period("M") == pd.Period(month, "M")]
    return idx.get_loc(m[-1])


UNIVERSES = {
    "pit_top100": dict(mk=MK_Y, univ=UNIV_Y["pit_top100"], t0=last_session(yidx, "2010-02"), t1=last_session(yidx, "2026-10")),
    "pit_top150": dict(mk=MK_Y, univ=UNIV_Y["pit_top150"], t0=last_session(yidx, "2010-02"), t1=last_session(yidx, "2026-10")),
    "pit_top200": dict(mk=MK_Y, univ=UNIV_Y["pit_top200"], t0=last_session(yidx, "2010-02"), t1=last_session(yidx, "2026-10")),
    "fo_panel": dict(mk=MK_P, univ=None, t0=last_session(MK_P.idx, "2022-02"), t1=last_session(MK_P.idx, "2026-08")),
    "fo_panel_fix": dict(mk=MK_PF, univ=None, t0=last_session(MK_PF.idx, "2022-02"), t1=last_session(MK_PF.idx, "2026-08")),
}
SUBS_Y = {"p1_2010_20": ("2010-02-26", "2020-12-31"), "p2_2021_26": ("2020-12-31", "2026-10-31")}

# ------------------------------------------------------------------------------------ single schedules
RUNS = {}            # (u, cost, sched) -> dict(e=Series, flows=dict, picks, big, exec_audit, first_rank)
ROWS = []
MONTHLY = {}         # (u, cost, sched) -> monthly returns Series
BENCH = {}           # u -> (nifty Series, tr Series, monthly nifty, monthly tr)
for u, U in UNIVERSES.items():
    mk = U["mk"]
    mk.univ = U["univ"]
    t0, t1 = U["t0"], U["t1"]
    idx = mk.idx
    nif = mk.nifty.iloc[t0:t1 + 1]
    assert nif.notna().all(), u
    tr_ = tl.tr_series(nif, idx[t0])
    subs = SUBS_Y if u.startswith("pit") else None
    for cost in COSTS:
        for s in SCHED:
            locs = tl.schedule(idx, s)
            first = int(locs[locs >= tl.LOOKBACK][0])
            assert first < t0, (u, s, first, t0)          # every schedule has ranked before T0 (steady state)
            res = tl.simulate(mk, locs, cost, audit_big=(cost == 0.002 and u.startswith("fo_")),
                              audit_exec=(cost == 0.002))
            eq = res["eq"]
            base = eq[t0]
            e = pd.Series(eq[t0:t1 + 1] / base, index=idx[t0:t1 + 1])
            flows = dict(traded=res["traded"][t0:t1 + 1] / base, paid=res["paid"][t0:t1 + 1] / base,
                         nsell=res["nsell"][t0:t1 + 1].astype(float), nbuy=res["nbuy"][t0:t1 + 1].astype(float))
            m, rm, rn, rt = tl.window_metrics(e, nif, tr_, flows, covid=u.startswith("pit"), subs=subs)
            row = dict(universe=u, cost=cost, schedule=str(s), window=f"{idx[t0].date()}..{idx[t1].date()}")
            row.update(m)
            ROWS.append(row)
            MONTHLY[(u, cost, str(s))] = rm
            BENCH[u] = (nif, tr_, rn, rt)
            RUNS[(u, cost, str(s))] = dict(e=e, flows=flows, picks=res["picks"], big=res["big"],
                                          exec_audit=res["exec_audit"], first_rank=str(idx[first].date()))
        say(f"{u} cost {cost}: singles done")
OFF = pd.DataFrame(ROWS)
# rank of each schedule's CAGR inside the 21 forward offsets (1 = best); L ranked against the 21 forwards
OFF["cagr_rank_among_21"] = np.nan
for (u, c), g in OFF.groupby(["universe", "cost"]):
    fwd = g[g.schedule != "L"]
    for i, r in g.iterrows():
        OFF.at[i, "cagr_rank_among_21"] = int((fwd.cagr > r.cagr).sum() + 1)
OFF.to_csv(os.path.join(HERE, "offsets.csv"), index=False, float_format="%.6f")
say("offsets.csv rows", len(OFF))

# ------------------------------------------------------------------------------------------- tranches
TROWS = []
TR_E = {}
for u, U in UNIVERSES.items():
    idx = U["mk"].idx
    t0, t1 = U["t0"], U["t1"]
    nif, tr_, _, _ = BENCH[u]
    subs = SUBS_Y if u.startswith("pit") else None
    for cost in COSTS:
        for label, K, offs in tranche_configs():
            parts = [RUNS[(u, cost, str(o))] for o in offs]
            E = sum(p["e"] for p in parts) / len(parts)
            flows = dict(traded=sum(p["flows"]["traded"] for p in parts) / len(parts),
                         paid=sum(p["flows"]["paid"] for p in parts) / len(parts),
                         nsell=sum(p["flows"]["nsell"] for p in parts),
                         nbuy=sum(p["flows"]["nbuy"] for p in parts))
            m, rm, _, _ = tl.window_metrics(E, nif, tr_, flows, covid=u.startswith("pit"), subs=subs)
            # secondary accounting: sub-books re-equalised at each calendar-year start
            yr = pd.concat([tl.yearly_returns(p["e"]) for p in parts], axis=1).mean(axis=1)
            yrs = (E.index[-1] - E.index[0]).days / 365.25
            m["cagr_reequal_yearly"] = float((1 + yr).prod() ** (1 / yrs) - 1)
            fin = np.array([p["e"].iloc[-1] for p in parts])
            m["final_max_tranche_weight"] = float(fin.max() / fin.sum())
            row = dict(universe=u, cost=cost, row_type="config", config=label, K=K,
                       offsets=";".join(str(o) for o in offs), window=f"{idx[t0].date()}..{idx[t1].date()}")
            row.update(m)
            TROWS.append(row)
            TR_E[(u, cost, label)] = E
            MONTHLY[(u, cost, label)] = rm
        say(f"{u} cost {cost}: tranches done")
TRA = pd.DataFrame(TROWS)

# summary rows (not portfolios): the live L alone and the median / worst / best of the 21 single offsets
SUMROWS = []
mcols = [c for c in OFF.columns if c not in ("universe", "cost", "schedule", "window", "cagr_rank_among_21")]
for (u, c), g in OFF.groupby(["universe", "cost"]):
    fwd = g[g.schedule != "L"]
    L = g[g.schedule == "L"].iloc[0]
    r = dict(universe=u, cost=c, row_type="config", config="K1 live month-end (L)", K="K1", offsets="L", window=L.window)
    r.update({k: L[k] for k in mcols})
    SUMROWS.append(r)
    for stat, fn in (("median", "median"), ("worst", "min"), ("best", "max")):
        r = dict(universe=u, cost=c, row_type="summary", config=f"K1 {stat} of 21 single offsets (per metric)",
                 K="K1", offsets="1..21", window=L.window)
        r.update({k: getattr(fwd[k], fn)() for k in mcols if pd.api.types.is_numeric_dtype(fwd[k])})
        SUMROWS.append(r)
TRA = pd.concat([pd.DataFrame(SUMROWS), TRA], ignore_index=True)
TRA.to_csv(os.path.join(HERE, "tranches.csv"), index=False, float_format="%.6f")
say("tranches.csv rows", len(TRA), "(configs", int((TRA.row_type == "config").sum()), ")")

# -------------------------------------------------------------------------------------- decision rule
DEC = {}
for (u, c), g in OFF.groupby(["universe", "cost"]):
    fwd = g[g.schedule != "L"]
    L = g[g.schedule == "L"].iloc[0]
    k4 = TRA[(TRA.universe == u) & (TRA.cost == c) & (TRA.config == "K4 canonical")].iloc[0]
    ph = TRA[(TRA.universe == u) & (TRA.cost == c) & TRA.config.str.startswith("K4 phase")]
    med_ex, med_dd = float(fwd.ex_nifty_tr.median()), float(fwd.maxdd_daily.median())
    DEC[(u, c)] = dict(median_single_ex_tr=med_ex, median_single_maxdd=med_dd,
                       k4_ex_tr=float(k4.ex_nifty_tr), k4_maxdd=float(k4.maxdd_daily),
                       cond1=bool(k4.ex_nifty_tr >= med_ex), cond2=bool(k4.maxdd_daily >= med_dd),
                       L_ex_tr=float(L.ex_nifty_tr), L_maxdd=float(L.maxdd_daily),
                       k4_dd_vs_L=bool(k4.maxdd_daily >= L.maxdd_daily),
                       k4_phase_ex_min=float(ph.ex_nifty_tr.min()), k4_phase_ex_med=float(ph.ex_nifty_tr.median()),
                       k4_phase_dd_min=float(ph.maxdd_daily.min()), k4_phase_dd_med=float(ph.maxdd_daily.median()),
                       k4_phase_pass=int(((ph.ex_nifty_tr >= med_ex) & (ph.maxdd_daily >= med_dd)).sum()),
                       k4_phase_n=int(len(ph)))
    DEC[(u, c)]["pass"] = DEC[(u, c)]["cond1"] and DEC[(u, c)]["cond2"]
    say("DECISION", u, c, {k: (round(v, 4) if isinstance(v, float) else v) for k, v in DEC[(u, c)].items()})

# ---------------------------------------------------------------------------------------- yearly Rs2L
YROWS = []
for u in ("pit_top150", "fo_panel", "fo_panel_fix"):
    c = 0.002
    nif, tr_, _, _ = BENCH[u]
    yr = {str(s): tl.yearly_returns(RUNS[(u, c, str(s))]["e"]) for s in SCHED}
    fwd = pd.DataFrame({s: yr[str(s)] for s in FWD})
    k4p = [str(o) for o in CANON["K4"]]
    k4 = pd.concat([yr[o] for o in k4p], axis=1).mean(axis=1)
    k4_drift = tl.yearly_returns(TR_E[(u, c, "K4 canonical")])
    yn, yt = tl.yearly_returns(nif), tl.yearly_returns(tr_)
    mk4 = MONTHLY[(u, c, "K4 canonical")]
    mL = MONTHLY[(u, c, "L")]
    e0 = RUNS[(u, c, "L")]["e"]
    for y in k4.index:
        first, last = e0[e0.index.year == y].index[[0, -1]]
        span = f"{(first if y != e0.index[0].year else e0.index[1]).strftime('%b')}-{last.strftime('%b')}"
        YROWS.append(dict(universe=u, year=str(y), months=span,
                          k4_end_value_on_2L=round(tl.CAPITAL * (1 + k4[y]), 0),
                          k4_return=round(float(k4[y]), 4),
                          k4_pos_months=f"{int((mk4[mk4.index.year == y] > 0).sum())}/{int((mk4.index.year == y).sum())}",
                          k4_drifted_end_value_on_2L=round(tl.CAPITAL * (1 + k4_drift[y]), 0),
                          live_L_end_value_on_2L=round(tl.CAPITAL * (1 + yr["L"][y]), 0),
                          live_L_pos_months=f"{int((mL[mL.index.year == y] > 0).sum())}/{int((mL.index.year == y).sum())}",
                          single_median_end_value_on_2L=round(tl.CAPITAL * (1 + fwd.loc[y].median()), 0),
                          single_worst_end_value_on_2L=round(tl.CAPITAL * (1 + fwd.loc[y].min()), 0),
                          single_best_end_value_on_2L=round(tl.CAPITAL * (1 + fwd.loc[y].max()), 0),
                          worst_offset=str(fwd.loc[y].idxmin()), best_offset=str(fwd.loc[y].idxmax()),
                          nifty_end_value_on_2L=round(tl.CAPITAL * (1 + yn[y]), 0),
                          nifty_tr_end_value_on_2L=round(tl.CAPITAL * (1 + yt[y]), 0)))
YR = pd.DataFrame(YROWS)
YR.to_csv(os.path.join(HERE, "yearly_2L.csv"), index=False)
say("yearly_2L.csv rows", len(YR))

# ------------------------------------------------------------------------------ luck decomposition (L)
LUCK = {}
for u in UNIVERSES:
    c = 0.002
    M = pd.DataFrame({s: MONTHLY[(u, c, str(s))] for s in FWD})
    d = MONTHLY[(u, c, "L")] - M.median(axis=1)
    k4d = MONTHLY[(u, c, "K4 canonical")] - M.median(axis=1)
    LUCK[u] = dict(L_minus_median=d.sort_values(), k4_minus_median=k4d.sort_values(),
                   cross_offset_month_spread=(M.max(axis=1) - M.min(axis=1)).sort_values())

# ------------------------------------------------------------------------ Rs2L practicality (today)
last_close = Y["close"].ffill().iloc[-1]          # last valid close per name (the 2026-11-03 row has gaps)
live_uni = [x.strip() for x in open(os.path.join(HERE, "..", "..", "..", "momentum_lab", "fo_universe.txt")) if x.strip()]
fo_now = [s for s in live_uni if s in last_close.index and np.isfinite(last_close[s])]
px_now = last_close[fo_now]
PRACT = dict(asof=str(Y["close"].index[-1].date()), n_live_universe=len(live_uni), n_fo=len(fo_now),
             over_20k=sorted(px_now[px_now > 20000].index.tolist()),
             over_10k=int((px_now > 10000).sum()), over_6667=int((px_now > 200000 / 30).sum()),
             over_5k=sorted(px_now[px_now > 5000].index.tolist()),
             median_price=float(px_now.median()))
say("practicality", {k: (v if not isinstance(v, list) else f"{len(v)} names") for k, v in PRACT.items()})

# ------------------------------------------------------------------------------------- audits / save
EXA, BIG = [], []
for (u, c, s), r in RUNS.items():
    if c != 0.002:
        continue
    for a in r["exec_audit"]:
        EXA.append((u, s) + a)
    for b in r["big"]:
        BIG.append((u, s) + b)
EXA = pd.DataFrame(EXA, columns=["universe", "schedule", "date", "symbol", "side", "open", "close"])
BIG = pd.DataFrame(BIG, columns=["universe", "schedule", "date", "symbol", "move", "approx_book_weight"])
say("exec audit rows (|open/close-1|>15% on a traded name)", len(EXA), "| big-move rows in held panel names", len(BIG))
with open(os.path.join(HERE, "results.pkl"), "wb") as f:
    pickle.dump(dict(OFF=OFF, TRA=TRA, YR=YR, DEC=DEC, LUCK=LUCK, PRACT=PRACT, EXA=EXA, BIG=BIG,
                     MONTHLY=MONTHLY, BENCH={u: (b[2], b[3]) for u, b in BENCH.items()},
                     E={k: v["e"] for k, v in RUNS.items() if k[1] == 0.002},
                     TR_E={k: v for k, v in TR_E.items() if k[1] == 0.002},
                     FLOWS={k: v["flows"] for k, v in RUNS.items() if k[1] == 0.002},
                     PICKS={k: v["picks"] for k, v in RUNS.items() if k[1] == 0.002},
                     FIRST={k: v["first_rank"] for k, v in RUNS.items()},
                     PLOG=plog, PLOGF=plogf, CFG=tranche_configs(),
                     md5=dict(momlib=tl.md5(os.path.join(tl.ML_DIR, "momlib.py")),
                              yahoo=tl.md5(os.path.join(tl.R3, "yahoo_daily.pkl")))), f)
open(os.path.join(HERE, "run_tt.out"), "w").write("\n".join(LOG) + "\n")
say("done")
