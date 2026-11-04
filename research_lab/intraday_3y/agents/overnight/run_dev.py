"""Stage DEV: the 54 pre-registered configs on DEV only, eligibility + plateau, the pick (written to pick.json)."""
import json, resource
import numpy as np, pandas as pd
import overnight_lib as ol
kit = ol.kit
data = kit.load()
F = ol.build_features(data)
rows, trades = [], {}
for c in ol.grid():
    tr = ol.period_run(data, F, c, "DEV")
    s = ol.stats(tr); h = ol.halves(tr)
    cid = ol.cfg_id(c)
    trades[cid] = tr
    rows.append({"id": cid, **c, **s, **h})
g = pd.DataFrame(rows).set_index("id")
net = g["net"].to_dict()
elig, plateau = [], []
for cid, r in g.iterrows():
    c = {k: r[k] for k in ("exit", "mkt", "clv_min", "rv_min", "rel_min", "k")}
    nb = ol.neighbours(c)
    pos = sum(net[ol.cfg_id(x)] > 0 for x in nb)
    p_ok = pos >= 0.75 * len(nb)
    plateau.append(f"{pos}/{len(nb)}")
    elig.append(bool(r["n"] >= 150 and r["net"] > 0 and r["net_2x"] > 0 and r["pf"] >= 1.10
                     and r["H1"] > 0 and r["H2"] > 0 and p_ok))
g["plateau"] = plateau; g["eligible"] = elig
g.to_csv("grid_dev.csv")
cols = ["n", "days", "win", "net", "net_2x", "per_year", "pf", "t_day", "months_pos", "worst_month", "gross_bps", "cost_bps", "H1", "H2", "plateau", "eligible"]
pd.set_option("display.width", 250)
print(g[cols].sort_values("net", ascending=False).to_string())
E = g[g["eligible"]]
if len(E):
    pick = E.sort_values(["net", "t_day"], ascending=False).index[0]; status = "eligible"
else:
    pick = g.sort_values(["net", "t_day"], ascending=False).index[0]; status = "NONE eligible -> family fails DEV; best DEV net run on HOLDOUT for the record"
pr = g.loc[pick]
cfg = {k: (pr[k].item() if hasattr(pr[k], "item") else pr[k]) for k in ("exit", "mkt", "clv_min", "rv_min", "rel_min", "k")}
json.dump({"pick": pick, "status": status, "cfg": cfg, "n_eligible": int(len(E)),
           "dev": {k: (pr[k].item() if hasattr(pr[k], "item") else pr[k]) for k in cols}}, open("pick.json", "w"), indent=1, default=str)
print("\nELIGIBLE:", len(E), list(E.index))
print("PICK:", pick, status)
# descriptive baseline: ALL base-universe names, equal weight, per exit (no selection)
for ex in ("X0915", "X0930", "X1030"):
    vals = []
    for d in kit.days(data, "DEV"):
        if d + 1 >= data.D or F["nifty_bars"][d + 1] < 60: continue
        for s in np.where(F["base"][d] == 1)[0]:
            e, _ = ol.entry_fill(F, d, s)
            if e is None: continue
            x, xe, _ = ol.exit_fill(F, d, s, ex, data.D)
            if x is None or data.dates[xe] > kit.PERIODS["DEV"][1]: continue
            vals.append(1e4 * (x / e - 1))
    v = np.array(vals)
    print(f"baseline ALL liquid names DEV {ex}: n={len(v)} mean gross {v.mean():.1f} bps, median {np.median(v):.1f}, share>34.6bps {100*(v>34.6).mean():.1f}%")
# win-rate frontier on DEV
g["wband"] = (g["win"] // 5 * 5).astype(int)
print("\nDEV frontier (best net per 5-pt win band):")
print(g.sort_values("net", ascending=False).groupby("wband").head(1).sort_values("wband")[["wband", "win", "n", "net", "pf", "t_day"]].to_string())
print("max RSS MB: %.0f" % (resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024))
