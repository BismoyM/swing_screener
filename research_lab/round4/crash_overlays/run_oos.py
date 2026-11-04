"""run_oos.py -- CONFIRMATION, calendar months 2019-01..2026-10, run once for the frozen IS pick, the live ma200
and 'none' (pick.json). Primary PIT top-150; top-100/200 robustness; report-only extras: 0.25%/side, cash 6%/yr,
fills at the close, timing offsets 1..20, survivorship-free 2021-26 references (R4) and the no-look-ahead check
(R5). Writes overlays_oos.csv, oos_yearly.csv, oos_runs.pkl."""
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

PJ = json.load(open(os.path.join(HERE, "pick.json")))
OVS = PJ["oos_overlays"]
print("frozen pick:", PJ["pick"], "frozen at", PJ["frozen_at"], "-> OOS overlays", OVS, flush=True)
A, B = "2019-01", "2026-10"
FULL = ("2010-02", "2026-10")
T0 = time.time()
Y = E.load_yahoo()
M = E.Market(Y["close"], Y["open"], Y["nifty"], E.pit_universes(Y, (100, 150, 200)))
print(f"data {M.idx[0].date()}..{M.idx[-1].date()} rows {M.T}", flush=True)

rows, keep = [], {}


def activity(res, a, b):
    ex = res["execs"]
    ex = ex[(ex.month >= pd.Period(a, "M")) & (ex.month <= pd.Period(b, "M"))]
    return dict(n_exec=len(ex), off_rebalances=int((ex.expo_target <= 0).sum()),
                avg_expo_target=float(ex.expo_target.mean()), binding_stops=int(ex.n_stopped.sum()))


def run_group(group, Mk, uni, periods, offset=0, fill="open", cost=E.COST, cash=0.0, store=False):
    none = E.simulate(Mk, "none", uni, offset=offset, fill=fill, cost=cost, cash_rate=cash)
    for ov in OVS:
        res = none if ov == "none" else E.simulate(Mk, ov, uni, offset=offset, fill=fill, cost=cost,
                                                  cash_rate=cash, none_res=none)
        for pname, (a, b) in periods.items():
            m = E.metrics(res, a, b)
            m.update(activity(res, a, b))
            rows.append(dict(group=group, period=pname, months_span=f"{a}..{b}", overlay=ov, universe=uni, fill=fill,
                             cost=cost, cash_rate=cash, offset=offset, **m))
        if store:
            keep[(group, uni, ov)] = dict(monthly=res["monthly"], execs=res["execs"], eq=res["eq"], inv=res["inv"],
                                          idx=Mk.idx)


PER = {"OOS": (A, B), "FULL_2010_2026": FULL}
for uni in ("pit150", "pit100", "pit200"):
    run_group("primary" if uni == "pit150" else "universe", M, uni, PER, store=True)
print(f"primary/universe done [{time.time() - T0:.0f}s]", flush=True)
run_group("sens_cost0.25", M, "pit150", {"OOS": (A, B)}, cost=0.0025)   # D1 fix: cost was not passed in attempt 1
run_group("sens_cash6", M, "pit150", {"OOS": (A, B)}, cash=0.06)        # D1 fix: cash rate was not passed in attempt 1
run_group("sens_closefill", M, "pit150", {"OOS": (A, B)}, fill="close")
for off in range(1, 21):
    run_group("offset", M, "pit150", {"OOS": (A, B)}, offset=off)
print(f"sensitivities/offsets done [{time.time() - T0:.0f}s]", flush=True)

# R4 (a) Yahoo + real month-by-month F&O membership (dead names from adj_close), next-open fills
c, o, n, U = E.fo_reference(Y)
Ma = E.Market(c, o, n, U)
run_group("ref_fo_real", Ma, "fo_real", {"REF_2021_26": ("2021-02", "2026-10")}, store=True)
# same months on the Yahoo PIT top-150 primary (context; no extra simulation needed)
for ov in OVS:
    k = keep[("primary", "pit150", ov)]
    m = E.metrics(dict(monthly=k["monthly"], eq=k["eq"], execs=k["execs"], idx=k["idx"]), "2021-02", "2026-10")
    rows.append(dict(group="ref_context_pit150", period="REF_2021_26", months_span="2021-02..2026-10", overlay=ov,
                     universe="pit150", fill="open", cost=E.COST, cash_rate=0.0, offset=0, **m))
# R4 (b) survivorship-free panel, split_adjust, fills at the signal close
pc, po, pn, PU, made = E.panel_reference()
Mb = E.Market(pc, po, pn, PU)
run_group("ref_panel", Mb, "panel", {"REF_2022_26": ("2022-02", "2026-08")}, fill="close", store=True)
for ov in OVS:
    k = keep[("primary", "pit150", ov)]
    m = E.metrics(dict(monthly=k["monthly"], eq=k["eq"], execs=k["execs"], idx=k["idx"]), "2022-02", "2026-08")
    rows.append(dict(group="ref_context_pit150", period="REF_2022_26", months_span="2022-02..2026-08", overlay=ov,
                     universe="pit150", fill="open", cost=E.COST, cash_rate=0.0, offset=0, **m))
print(f"survivorship-free references done [{time.time() - T0:.0f}s]  (panel split adjustments: {len(made)})", flush=True)

R = pd.DataFrame(rows)
key = ["group", "period", "universe", "fill", "cost", "cash_rate", "offset"]
base = R[R.overlay == "none"].set_index(key)[["cagr", "maxdd_daily", "score"]].add_suffix("_none")
R = R.join(base, on=key)
R["within_2pts"] = R.cagr >= R.cagr_none - 0.02 - 1e-12
R["dd_cut_pts"] = (R.maxdd_daily - R.maxdd_daily_none) * 100
R["beats_none_score"] = R.score > R.score_none
R.to_csv(os.path.join(HERE, "overlays_oos.csv"), index=False, float_format="%.6f")

# R5 part 2: IS months of the continuous run == the truncated IS run
ISK = pickle.load(open(os.path.join(HERE, "is_runs.pkl"), "rb"))["keep"]
mx = 0.0
for ov in OVS:
    for uni, grp in (("pit150", "primary"), ("pit100", "universe"), ("pit200", "universe")):
        a = ISK[(grp, uni, ov)]["monthly"]["ret"].loc["2010-02":"2018-12"]
        b = keep[(grp, uni, ov)]["monthly"]["ret"].loc["2010-02":"2018-12"]
        mx = max(mx, float((a - b).abs().max()))
print(f"R5 no-look-ahead check: max |IS monthly return, truncated run - continuous run| = {mx:.2e}")

pd.set_option("display.width", 250)
cols = ["cagr", "maxdd_daily", "maxdd_m", "dd_peak", "dd_trough", "worst12", "worst12_end", "pos_m", "neg_m",
        "worst_m", "avg_expo", "months_invested", "excess_tr", "t_nw", "nifty_tr_cagr", "score", "binding_stops",
        "end_value_2L"]
for grp, per in (("primary", "OOS"), ("universe", "OOS"), ("primary", "FULL_2010_2026"), ("universe", "FULL_2010_2026"),
                 ("sens_cost0.25", "OOS"), ("sens_cash6", "OOS"), ("sens_closefill", "OOS"),
                 ("ref_fo_real", "REF_2021_26"), ("ref_context_pit150", "REF_2021_26"),
                 ("ref_panel", "REF_2022_26"), ("ref_context_pit150", "REF_2022_26")):
    g = R[(R.group == grp) & (R.period == per)]
    print(f"\n{grp} / {per}")
    print(g.set_index(["universe", "overlay"])[cols].round(4).to_string())
off = R[R.group.isin(["primary", "offset"]) & (R.period == "OOS") & (R.universe == "pit150") & (R.fill == "open")
        & (R.cost == E.COST) & (R.cash_rate == 0.0)]
print("\nOOS TIMING OFFSETS 0..20 (top-150)")
summ = []
for ov in OVS:
    g = off[off.overlay == ov]
    summ.append(dict(overlay=ov, cagr_med=g.cagr.median(), cagr_min=g.cagr.min(), cagr_max=g.cagr.max(),
                     dd_med=g.maxdd_daily.median(), dd_worst=g.maxdd_daily.min(), dd_best=g.maxdd_daily.max(),
                     w12_med=g.worst12.median(), score_med=g.score.median(),
                     within2_share=g.within_2pts.mean(), beats_none_share=g.beats_none_score.mean() if ov != "none" else np.nan))
S = pd.DataFrame(summ).set_index("overlay")
print(S.round(3).to_string())

yrs = []
for (grp, uni, ov), k in keep.items():
    span = {"pit150": FULL, "pit100": FULL, "pit200": FULL, "fo_real": ("2021-02", "2026-10"),
            "panel": ("2022-02", "2026-08")}[uni]
    y = E.yearly(dict(monthly=k["monthly"], eq=k["eq"]), *span)
    y.insert(0, "universe", uni)
    y.insert(0, "overlay", ov)
    yrs.append(y)
YR = pd.concat(yrs)
YR.to_csv(os.path.join(HERE, "oos_yearly.csv"), index=False, float_format="%.6f")
print("\nCalendar years, Rs2L afresh each year, PIT top-150 primary (2019+ = OOS):")
p = YR[YR.universe == "pit150"]
print(pd.concat([p.pivot(index="year", columns="overlay", values="end_value_2L")[OVS].add_prefix("2L_"),
                 p.pivot(index="year", columns="overlay", values="maxdd_daily")[OVS].round(3).add_prefix("dd_"),
                 p[p.overlay == "none"].set_index("year").nifty_tr.round(3).rename("nifty_tr")], axis=1).to_string())
with open(os.path.join(HERE, "oos_runs.pkl"), "wb") as f:
    pickle.dump(dict(keep={k: {kk: vv for kk, vv in v.items() if kk != "idx"} for k, v in keep.items()},
                     offsets_summary=S, panel_adjustments=made), f)
print(f"\nconfigs run: {len(R[R.period.isin(['OOS', 'REF_2021_26', 'REF_2022_26']) & (R.group != 'ref_context_pit150')])}"
      f"  [{time.time() - T0:.0f}s]")
