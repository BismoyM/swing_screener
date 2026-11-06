from bt import *
r = pd.read_csv("is_grid.csv"); G = {"B": [20, 40], "P": [20, 35], "V": [1.5, 2.0], "ex": ["dma10", "atr2", "atr3"]}
def nbrs(row):
    out = []
    for k, vals in G.items():
        for v in vals:
            if v != row[k]:
                m = r.copy()
                for kk in G: m = m[m[kk] == (v if kk == k else row[kk])]
                out.append(m.index[0])
    return out
r["nb_is"] = [r.loc[nbrs(x), "pct_yr"].mean() for _, x in r.iterrows()]
c = r[r.pf >= 1.1].sort_values("pct_yr", ascending=False)
top = c[c.pct_yr >= c.pct_yr.iloc[0] - 1.0]          # near-ties within 1%/yr -> plateau centre
pick = top.sort_values("nb_is", ascending=False).iloc[0]; print("candidates\n", top, "\nPICK", dict(pick))
OOS = ("2024-01-01", "2026-09-18"); IS = ("2021-01-01", "2023-12-31")
res = {}
for i in [pick.name] + nbrs(pick):
    x = r.loc[i]; sig, sc = signals(int(x.B), int(x.P), float(x.V)); tr_, eq, op = sim(sig, sc, x.ex)
    res[i] = stats(tr_, eq, *OOS)
    if i == pick.name:
        best = (tr_, eq, op, sig, sc); res["oos_03"] = stats(sim(sig, sc, x.ex, cost=0.003)[0], eq, *OOS)
        res["is_03"] = stats(sim(sig, sc, x.ex, cost=0.003)[0], eq, *IS)
tr_, eq, op, sig, sc = best
print("OOS pick", res[pick.name], "\n@0.3%", res["oos_03"], "IS@0.3", res["is_03"])
nb = [res[i] for i in nbrs(pick)]; plateau = 100 * np.mean([n["pct_yr"] > 0 for n in nb]); print("neighbours", nb, "plateau", plateau)
o = tr_[(tr_.entry >= OOS[0])]; print("OOS monthly\n", o.groupby(o.exit.dt.to_period("M")).pnl.sum().round().to_string())
from collections import Counter
kday = Counter(op); real = res[pick.name]["rs_yr"]; rng = np.random.default_rng(7); draws = []
for _ in range(200):
    rt, re_, _ = sim(None, None, pick.ex, rand=kday, rng=rng); draws.append(stats(rt, re_, *OOS)["rs_yr"])
p = (1 + sum(x >= real for x in draws)) / 201; print("random mean", np.mean(draws), "p", p)
json.dump(dict(pick=dict(pick.astype(str)), oos=res[pick.name], oos03=res["oos_03"], is03=res["is_03"], nb=nb, plateau=plateau,
               rand_mean=float(np.mean(draws)), rand_p=p), open("oos_result.json", "w"), indent=1, default=str)
tr_.to_csv("trades_pick.csv", index=False)
