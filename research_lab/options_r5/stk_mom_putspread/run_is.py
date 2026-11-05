"""run_is.py -- IS evaluation of all 16 configs + controls (bottom-momentum, 20 random draws); applies the
pre-registered selection rule and writes selection.json.   ai_assisted: true"""
import json, os, pickle, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np, pandas as pd
import msp_lib as L
ok = L.ok
assert os.path.exists(os.path.join(L.HERE, "prereg.json"))
assert not os.path.exists(os.path.join(L.HERE, "selection.json")), "selection already made"
sims = pickle.load(open(os.path.join(L.HERE, "sims_IS_x1.pkl"), "rb"))
plan = pd.read_csv(os.path.join(L.HERE, "month_plan.csv"))
rand = [L.random_ranks(plan, s) for s in range(L.N_RANDOM)]
a, b = ok.IS_RANGE
rows, alltr = [], []
for c in L.CONFIGS:
    tr, dl, log = L.run_config(sims, c, a, b)
    st = ok.stats(tr, dl, a, b)
    y = ok.yearly(tr, dl)
    yp = int((y["net"] > 0).sum()) if len(y) else 0
    bot = ok.stats(*L.run_config(sims, c, a, b, rank_key="mom_rank_bottom")[:2], a, b)
    rs = [ok.stats(*L.run_config(sims, c, a, b, rank_map=r)[:2], a, b) for r in rand]
    crit = dict(c1=st["win_pct"] >= 70, c2=st["pct_per_year"] >= 10, c3=yp >= 2,
                c4=st["max_dd"] >= -40000 and min(st["worst_month_mtm"], st["worst_month_realized"]) >= -20000,
                c5=st["trades_per_year"] >= 20)
    rows.append(dict(id=c["id"], **{k: c[k] for k in ("K", "sd", "pt", "wing")}, trades=st["trades"],
                     win_pct=st["win_pct"], net=st["net"], pct_per_year=st["pct_per_year"], max_dd=st["max_dd"],
                     worst_month_mtm=st["worst_month_mtm"], worst_month_real=st["worst_month_realized"],
                     trades_per_year=st["trades_per_year"], pf=st["pf"], avg_win=st["avg_win"], avg_loss=st["avg_loss"],
                     years_profitable=yp, n_crit=sum(crit.values()), **crit,
                     bottom_net=bot["net"], bottom_win=bot["win_pct"],
                     random_net_median=float(np.median([r["net"] for r in rs])),
                     random_win_median=float(np.median([r["win_pct"] for r in rs])),
                     mom_beats_random_share=float(np.mean([st["net"] > r["net"] for r in rs])),
                     skips=json.dumps(log)))
    if len(tr):
        alltr.append(tr.assign(config=c["id"]))
R = pd.DataFrame(rows)
R.to_csv(os.path.join(L.HERE, "is_results.csv"), index=False)
pd.concat(alltr).to_csv(os.path.join(L.HERE, "is_trades_all.csv.gz"), index=False)
Rs = R.sort_values(["n_crit", "net", "id"], ascending=[False, False, True])
pick = Rs.iloc[0]["id"]
json.dump(dict(pick=pick, rule="max IS criteria met (c1 win>=70, c2 >=10%/yr, c3 >=2 of 3 IS years profitable, "
               "c4 DD/worst month, c5 >=20 trades/yr), tie-break max IS net, then id", is_row=Rs.iloc[0].to_dict()),
          open(os.path.join(L.HERE, "selection.json"), "w"), indent=1, default=str)
pd.set_option("display.width", 250)
print(R.drop(columns=["skips"]).to_string())
print("PICK", pick)
