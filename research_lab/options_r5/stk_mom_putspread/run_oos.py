"""run_oos.py -- ONE OOS pass for the IS pick (written to oos_pick.json first), then post-pick diagnostics:
whole grid on OOS, controls in both periods, neighbours, 2x slippage, IS-vs-OOS rank correlation; writes the
deliverable CSVs.   ai_assisted: true"""
import json, os, pickle, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np, pandas as pd
import msp_lib as L
ok = L.ok
H = lambda f: os.path.join(L.HERE, f)
sel = json.load(open(H("selection.json")))
pick = sel["pick"]
cfg = next(c for c in L.CONFIGS if c["id"] == pick)
IS, OOS = ok.IS_RANGE, ok.OOS_RANGE
s_is = pickle.load(open(H("sims_IS_x1.pkl"), "rb"))
s_oos = pickle.load(open(H("sims_OOS_x1.pkl"), "rb"))
# ---- 1. the single OOS pass of the pick
assert not os.path.exists(H("oos_pick.json")), "OOS pass already run"
tr_o, dl_o, log_o = L.run_config(s_oos, cfg, *OOS)
st_o = ok.stats(tr_o, dl_o, *OOS)
json.dump(dict(pick=pick, stats=st_o, skips=log_o), open(H("oos_pick.json"), "w"), indent=1, default=str)
print("OOS PICK", pick, json.dumps(st_o, default=str))
# ---- 2. deliverables for the pick
tr_i, dl_i, log_i = L.run_config(s_is, cfg, *IS)
st_i = ok.stats(tr_i, dl_i, *IS)
off = float(dl_i["equity"].iloc[-1]) - ok.CAPITAL
dl_o2 = dl_o.copy(); dl_o2["equity"] += off
trades = pd.concat([tr_i.assign(period="IS"), tr_o.assign(period="OOS")], ignore_index=True)
daily = pd.concat([dl_i, dl_o2], ignore_index=True)
trades.to_csv(H("trades.csv"), index=False)
daily.to_csv(H("equity_pick.csv"), index=False)
yr = ok.yearly(trades, daily); yr.to_csv(H("yearly.csv"), index=False)
ok.monthly_last3y(trades, "2023-11", "2026-09").to_csv(H("monthly_last3y.csv"), index=False)
# ---- 3. post-pick diagnostics
s_oos2 = pickle.load(open(H("sims_OOS_x2.pkl"), "rb"))
tr2, dl2, _ = L.run_config(s_oos2, cfg, *OOS)
st2 = ok.stats(tr2, dl2, *OOS)
tr2.to_csv(H("trades_oos_2x_postpick.csv"), index=False)
isr = pd.read_csv(H("is_results.csv")).set_index("id")
plan = pd.read_csv(H("month_plan.csv"))
rand = [L.random_ranks(plan, s) for s in range(L.N_RANDOM)]
rows = []
for c in L.CONFIGS:
    t, d, _ = L.run_config(s_oos, c, *OOS)
    st = ok.stats(t, d, *OOS)
    bot = ok.stats(*L.run_config(s_oos, c, *OOS, rank_key="mom_rank_bottom")[:2], *OOS)
    rs = [ok.stats(*L.run_config(s_oos, c, *OOS, rank_map=r)[:2], *OOS) for r in rand]
    rows.append(dict(id=c["id"], is_net=isr.loc[c["id"], "net"], is_win=isr.loc[c["id"], "win_pct"],
                     oos_trades=st["trades"], oos_win=st["win_pct"], oos_net=st["net"], oos_pct_yr=st["pct_per_year"],
                     oos_dd=st["max_dd"], oos_tpy=st["trades_per_year"], bottom_net=bot["net"], bottom_win=bot["win_pct"],
                     random_net_median=float(np.median([r["net"] for r in rs])),
                     random_win_median=float(np.median([r["win_pct"] for r in rs])),
                     mom_beats_random_share=float(np.mean([st["net"] > r["net"] for r in rs]))))
G = pd.DataFrame(rows); G.to_csv(H("oos_grid_postpick.csv"), index=False)
rc = ok.spearman(G["is_net"], G["oos_net"])
nb = L.neighbours(pick)
nbr = G[G["id"].isin(nb)]
yrs = {str(y): v for y, v in zip(yr["year"], yr["net"])}
crit = {
    1: (st_i["win_pct"] >= 70 and st_o["win_pct"] >= 70, f"IS {st_i['win_pct']}% / OOS {st_o['win_pct']}%"),
    2: (st_i["pct_per_year"] >= 10 and st_o["pct_per_year"] >= 10, f"IS {st_i['pct_per_year']}%/yr / OOS {st_o['pct_per_year']}%/yr"),
    3: (sum(1 for y in map(str, range(2021, 2027)) if yrs.get(y, 0) > 0) >= 5, "years net: " + ", ".join(f"{y} {yrs.get(y, 0):.0f}" for y in map(str, range(2021, 2027)))),
    4: (all(s["max_dd"] >= -40000 and min(s["worst_month_mtm"], s["worst_month_realized"]) >= -20000 for s in (st_i, st_o)),
        f"maxDD IS {st_i['max_dd']} OOS {st_o['max_dd']}; worst month (min of MTM/realized) IS {min(st_i['worst_month_mtm'], st_i['worst_month_realized'])} OOS {min(st_o['worst_month_mtm'], st_o['worst_month_realized'])}"),
    5: (st_i["trades_per_year"] >= 20 and st_o["trades_per_year"] >= 20, f"IS {st_i['trades_per_year']}/yr OOS {st_o['trades_per_year']}/yr"),
    6: (st2["net"] > 0 and (nbr["oos_net"] > 0).sum() > len(nbr) / 2, f"OOS 2x slip net {st2['net']}; neighbours OOS net>0 {(nbr['oos_net']>0).sum()}/{len(nbr)}"),
}
if all(v[0] for v in crit.values()):
    verdict = "PASS"
elif crit[1][0] and st_i["net"] > 0 and st_o["net"] > 0:
    verdict = "NEAR_MISS"
else:
    verdict = "FAIL"
# controls for the pick in both periods
ctl = {}
for nm, sims, rng in (("IS", s_is, IS), ("OOS", s_oos, OOS)):
    bot = ok.stats(*L.run_config(sims, cfg, *rng, rank_key="mom_rank_bottom")[:2], *rng)
    rs = [ok.stats(*L.run_config(sims, cfg, *rng, rank_map=r)[:2], *rng) for r in rand]
    ctl[nm] = dict(bottom_net=bot["net"], bottom_win=bot["win_pct"], bottom_trades=bot["trades"],
                   random_nets=[r["net"] for r in rs], random_net_median=float(np.median([r["net"] for r in rs])),
                   random_win_median=float(np.median([r["win_pct"] for r in rs])))
out = dict(pick=pick, verdict=verdict, criteria={k: dict(passed=bool(v[0]), detail=v[1]) for k, v in crit.items()},
           IS=st_i, OOS=st_o, OOS_2x=st2, rank_corr_is_oos=rc, neighbours=nbr.to_dict("records"), controls=ctl,
           skips_is=log_i, skips_oos=log_o)
json.dump(out, open(H("verdict.json"), "w"), indent=1, default=str)
pd.set_option("display.width", 250)
print(G.to_string()); print("rank corr", rc); print(yr.to_string())
print(json.dumps({k: v for k, v in out.items() if k not in ("neighbours",)}, indent=1, default=str))
