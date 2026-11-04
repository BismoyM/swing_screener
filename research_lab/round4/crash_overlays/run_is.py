"""run_is.py -- IN-SAMPLE selection, holding months 2010-02..2018-12 (data truncated at 2018-12-31).

All 8 pre-registered overlays: primary (PIT top-150, next-open fills, 0.20%/side, cash 0%), universe robustness
(top-100/200), sensitivities (0.25%/side, cash 6%/yr, fills at the signal close) and timing offsets 1..20.
Applies the pre-registered selection rule on the primary top-150 rows and freezes the pick in pick.json.
Writes overlays_is.csv, pick.json, is_yearly.csv, is_runs.pkl. Nothing after 2018-12-31 is loaded into the
simulation."""
import json
import os
import pickle
import sys
import time

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import engine as E  # noqa: E402

A, B = "2010-02", "2018-12"
T0 = time.time()
Y = E.load_yahoo(end="2018-12-31")
assert Y["close"].index[-1] <= pd.Timestamp("2018-12-31")
M = E.Market(Y["close"], Y["open"], Y["nifty"], E.pit_universes(Y, (100, 150, 200)))
print(f"IS data: {M.idx[0].date()}..{M.idx[-1].date()} rows {M.T} names {M.N}", flush=True)


def activity(res):
    ex = res["execs"]
    ex = ex[(ex.month >= pd.Period(A, "M")) & (ex.month <= pd.Period(B, "M"))]
    return dict(n_exec=len(ex), off_rebalances=int((ex.expo_target <= 0).sum()),
                avg_expo_target=float(ex.expo_target.mean()), binding_stops=int(ex.n_stopped.sum()))


rows, keep = [], {}


def run_group(group, uni, offset=0, fill="open", cost=E.COST, cash=0.0, store=False):
    none = E.simulate(M, "none", uni, offset=offset, fill=fill, cost=cost, cash_rate=cash)
    for ov in E.OVERLAYS:
        res = none if ov == "none" else E.simulate(M, ov, uni, offset=offset, fill=fill, cost=cost,
                                                  cash_rate=cash, none_res=none)
        m = E.metrics(res, A, B)
        m.update(activity(res))
        rows.append(dict(group=group, overlay=ov, universe=uni, fill=fill, cost=cost, cash_rate=cash, offset=offset, **m))
        if store:
            keep[(group, uni, ov)] = dict(monthly=res["monthly"], execs=res["execs"], eq=res["eq"], inv=res["inv"])


# 1. primary + universe robustness
for uni in ("pit150", "pit100", "pit200"):
    run_group("primary" if uni == "pit150" else "universe", uni, store=True)
print(f"primary/universe done [{time.time() - T0:.0f}s]", flush=True)
# 2. sensitivities (top-150)
run_group("sens_cost0.25", "pit150", cost=0.0025)
run_group("sens_cash6", "pit150", cash=0.06)
run_group("sens_closefill", "pit150", fill="close", store=True)
print(f"sensitivities done [{time.time() - T0:.0f}s]", flush=True)
# 3. timing offsets (top-150)
for off in range(1, 21):
    run_group("offset", "pit150", offset=off)
print(f"offsets done [{time.time() - T0:.0f}s]", flush=True)

R = pd.DataFrame(rows)
# eligibility vs the 'none' of the same group/universe/assumptions/offset
key = ["group", "universe", "fill", "cost", "cash_rate", "offset"]
base = R[R.overlay == "none"].set_index(key)["cagr"].rename("cagr_none")
R = R.join(base, on=key)
R["eligible"] = R.cagr >= R.cagr_none - 0.02 - 1e-12
R["best_in_set"] = False
for _, g in R.groupby(key):
    el = g[g.eligible]
    R.loc[el.score.idxmax(), "best_in_set"] = True
R["pick"] = (R.group == "primary") & R.best_in_set

# ---------------------------------------------------------------------------------------- selection
P = R[R.group == "primary"].set_index("overlay")
pick = P.index[P.pick.values][0]
print("\nPRIMARY IS TABLE (PIT top-150, next-open fills, 0.20%/side, cash 0%), months", A, "..", B)
cols = ["cagr", "maxdd_daily", "maxdd_m", "worst12", "pos_m", "neg_m", "worst_m", "avg_expo", "months_invested",
        "excess_tr", "t_nw", "turnover_yr", "cost_yr", "score", "eligible"]
pd.set_option("display.width", 250)
print(P[cols].round(4).to_string())
print(f"\nCAGR(none) = {P.loc['none', 'cagr']:.4f}; eligibility bar = {P.loc['none', 'cagr'] - 0.02:.4f}")
print("PICK:", pick)

# robustness views (report only)
for uni in ("pit100", "pit200"):
    g = R[(R.group == "universe") & (R.universe == uni)].set_index("overlay")
    print(f"\n{uni}: best by the same rule = {g.index[g.best_in_set.values][0]}")
    print(g[cols].round(4).to_string())
for grp in ("sens_cost0.25", "sens_cash6", "sens_closefill"):
    g = R[R.group == grp].set_index("overlay")
    print(f"\n{grp}: best by the same rule = {g.index[g.best_in_set.values][0]}")
    print(g[cols].round(4).to_string())
off = R[R.group.isin(["primary", "offset"]) & (R.universe == "pit150") & (R.fill == "open") & (R.cost == E.COST)
        & (R.cash_rate == 0.0)]
print("\nTIMING OFFSETS 0..20 (top-150): median [min..max] and share of offsets eligible & beating 'none' on score")
none_score = off[off.overlay == "none"].set_index("offset").score
summ = []
for ov in E.OVERLAYS:
    g = off[off.overlay == ov].set_index("offset")
    beats = (g.eligible & (g.score > none_score.reindex(g.index))).mean() if ov != "none" else np.nan
    summ.append(dict(overlay=ov, cagr_med=g.cagr.median(), cagr_min=g.cagr.min(), cagr_max=g.cagr.max(),
                     dd_med=g.maxdd_daily.median(), dd_worst=g.maxdd_daily.min(), dd_best=g.maxdd_daily.max(),
                     score_med=g.score.median(), eligible_share=g.eligible.mean(), beats_none_share=beats,
                     best_in_set_share=g.best_in_set.mean()))
S = pd.DataFrame(summ).set_index("overlay")
print(S.round(3).to_string())

R.to_csv(os.path.join(HERE, "overlays_is.csv"), index=False, float_format="%.6f")
yrs = []
for ov in E.OVERLAYS:
    k = keep[("primary", "pit150", ov)]
    y = E.yearly(dict(monthly=k["monthly"], eq=k["eq"]), A, B)
    y.insert(0, "overlay", ov)
    yrs.append(y)
YR = pd.concat(yrs)
YR.to_csv(os.path.join(HERE, "is_yearly.csv"), index=False, float_format="%.6f")
print("\nIS calendar years, Rs2L afresh each year (PIT top-150 primary):")
print(YR.pivot(index="year", columns="overlay", values="end_value_2L")[E.OVERLAYS].to_string())
print(YR.pivot(index="year", columns="overlay", values="maxdd_daily")[E.OVERLAYS].round(3).to_string())

pj = dict(frozen_at=pd.Timestamp.now().strftime("%Y-%m-%d %H:%M:%S"), rule="eligible: CAGR >= CAGR(none) - 2.00 pts; "
          "pick: highest CAGR/|maxDD daily| among eligible (none competes); IS 2010-02..2018-12, PIT top-150, primary",
          pick=pick, cagr_none=float(P.loc["none", "cagr"]),
          table={ov: {c: (float(P.loc[ov, c]) if c != "eligible" else bool(P.loc[ov, c])) for c in
                      ["cagr", "maxdd_daily", "maxdd_m", "worst12", "pos_m", "score", "eligible"]} for ov in E.OVERLAYS},
          robustness_best={"pit100": R[(R.group == "universe") & (R.universe == "pit100") & R.best_in_set].overlay.iloc[0],
                           "pit200": R[(R.group == "universe") & (R.universe == "pit200") & R.best_in_set].overlay.iloc[0],
                           "cost0.25": R[(R.group == "sens_cost0.25") & R.best_in_set].overlay.iloc[0],
                           "cash6": R[(R.group == "sens_cash6") & R.best_in_set].overlay.iloc[0],
                           "closefill": R[(R.group == "sens_closefill") & R.best_in_set].overlay.iloc[0],
                           "offsets_best_counts": off[off.best_in_set].overlay.value_counts().to_dict()},
          oos_overlays=list(dict.fromkeys([pick, "ma200", "none"])))
json.dump(pj, open(os.path.join(HERE, "pick.json"), "w"), indent=1)
with open(os.path.join(HERE, "is_runs.pkl"), "wb") as f:
    pickle.dump(dict(keep=keep, offsets_summary=S), f)
print(f"\nconfigs run: {len(R)}  [{time.time() - T0:.0f}s]")
