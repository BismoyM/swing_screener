"""analyze.py -- grid on IS, choose config, OOS once, controls.  ai_assisted: true."""
import os, sys, json, itertools
import numpy as np, pandas as pd
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "options_r5", "kit"))
import optkit as ok

CAP = 200_000.0
S = pd.read_parquet(os.path.join(HERE, "sims.parquet"))
px = pd.read_parquet(ok.ADJ_CLOSE)
stocks = px.drop(columns=[c for c in px.columns if c in ok.INDICES + ok.SKIP_SYMBOLS])
mom = stocks / stocks.shift(252) - 1.0
# full-universe rank at D-1
rank = {}
for d in S["d"].unique():
    i = px.index.get_loc(pd.Timestamp(d))
    rank[d] = mom.iloc[i - 1].dropna().rank(ascending=False, method="first")
S["rank"] = [rank[d].get(s, np.nan) for d, s in zip(S["d"], S["symbol"])]
S["win"] = np.where(S["d"] <= ok.IS_RANGE[1], "IS", "OOS")
YRS = {"IS": (pd.Timestamp("2023-12-31") - pd.Timestamp(S[S.win == "IS"]["d"].min())).days / 365.25 + 1 / 12,
       "OOS": (pd.Timestamp("2026-09-18") - pd.Timestamp("2024-01-01")).days / 365.25}


def pick(sub, N):
    sub = sub[(sub["max_loss"] <= 15000) & (sub["rank"] <= 3 * N)].sort_values(["d", "rank"])
    out = []
    for d, g in sub.groupby("d"):
        g = g.head(N)
        g = g[g["debit"].cumsum() <= CAP]
        out.append(g)
    return pd.concat(out) if out else sub.iloc[0:0]


def stats(t, w):
    t = t[t["win"] == w]
    if t.empty:
        return dict(trades=0, net=0, pct_yr=0, pf=0, win_pct=0, max_dd=0, worst_month=0)
    net = t["net"].sum()
    gw, gl = t.loc[t.net > 0, "net"].sum(), -t.loc[t.net <= 0, "net"].sum()
    mo = t.groupby(t["d"].str[:7])["net"].sum()
    eq = CAP + mo.cumsum()
    dd = ((eq.cummax() - eq) / eq.cummax()).max()
    return dict(trades=len(t), net=round(net), rs_yr=round(net / YRS[w]), pct_yr=round(100 * net / YRS[w] / CAP, 2),
                pf=round(gw / gl, 3) if gl > 0 else 99, win_pct=round(100 * (t.net > 0).mean(), 1),
                max_dd=round(100 * dd, 2), worst_month=round(mo.min()), months=len(mo))


def stock_bench(t, N, cost):
    r = []
    for _, x in t.iterrows():
        p0 = px.at[pd.Timestamp(x.d), x.symbol]; p1 = px.at[pd.Timestamp(x.exit_date), x.symbol]
        r.append(CAP / N * (p1 / p0 - 1 - 2 * cost))
    b = t[["d", "win"]].copy(); b["net"] = r
    return b


GRID = list(itertools.product([0.0, 0.03], [0.05, 0.10], [-1, 0.5, 0.75], [5, 10]))
res = {}
for g in GRID:
    ml, w, pt, N = g
    sub = S[(S.ml == ml) & (S.w == w) & (S.pt == pt) & (S.slip == 1.0)]
    t = pick(sub, N)
    res[g] = dict(IS=stats(t, "IS"), OOS=stats(t, "OOS"))
tab = pd.DataFrame([dict(ml=g[0], w=g[1], pt=g[2], N=g[3], **{f"IS_{k}": v for k, v in r["IS"].items()})
                    for g, r in res.items()])
print(tab.sort_values("IS_net", ascending=False).to_string())


def neigh(g):
    vals = [[0.0, 0.03], [0.05, 0.10], [-1, 0.5, 0.75], [5, 10]]
    out = []
    for k in range(4):
        for v in vals[k]:
            if v != g[k]:
                h = list(g); h[k] = v; out.append(tuple(h))
    return out


elig = [g for g in GRID if res[g]["IS"]["pf"] >= 1.1 and res[g]["IS"]["trades"] >= 20]
top3 = sorted(elig, key=lambda g: -res[g]["IS"]["net"])[:3]
chosen = max(top3, key=lambda g: np.mean([res[h]["IS"]["net"] for h in neigh(g)])) if top3 else \
    max(GRID, key=lambda g: res[g]["IS"]["net"])
print("top3", top3, "CHOSEN", chosen, flush=True)

# ---------------- OOS (once) + controls
ml, w, pt, N = chosen
sub = S[(S.ml == ml) & (S.w == w) & (S.pt == pt) & (S.slip == 1.0)]
t = pick(sub, N)
out = dict(chosen=dict(ml=ml, w=w, pt=pt, N=N), IS=res[chosen]["IS"], OOS=res[chosen]["OOS"])
sub2 = S[(S.ml == ml) & (S.w == w) & (S.pt == pt) & (S.slip == 2.0)]
out["OOS_slip2"] = stats(pick(sub2, N), "OOS"); out["IS_slip2"] = stats(pick(sub2, N), "IS")
nb = neigh(chosen)
out["plateau"] = dict(neighbours={str(h): res[h]["OOS"]["net"] for h in nb},
                      pct_pos=round(100 * np.mean([res[h]["OOS"]["net"] > 0 for h in nb]), 1))
out["grid_oos_positive_pct"] = round(100 * np.mean([res[g]["OOS"]["net"] > 0 for g in GRID]), 1)
# random entry
rng = np.random.default_rng(7)
pool = sub[(sub["max_loss"] <= 15000)]
po = pool[pool.win == "OOS"]; pi = pool[pool.win == "IS"]
groups_o = [g for _, g in po.groupby("d")]; groups_i = [g for _, g in pi.groupby("d")]
ro, ri = [], []
for _ in range(500):
    ro.append(sum(g.iloc[rng.choice(len(g), min(N, len(g)), replace=False)]["net"].sum() for g in groups_o))
    ri.append(sum(g.iloc[rng.choice(len(g), min(N, len(g)), replace=False)]["net"].sum() for g in groups_i))
ro, ri = np.array(ro), np.array(ri)
out["random"] = dict(OOS_p=float((ro >= out["OOS"]["net"]).mean()), OOS_median=float(np.median(ro)),
                     IS_p=float((ri >= out["IS"]["net"]).mean()), IS_median=float(np.median(ri)))
for c in (0.002, 0.003):
    b = stock_bench(t, N, c)
    out[f"stock_{c}"] = dict(IS=stats(b, "IS"), OOS=stats(b, "OOS"))
out["yearly"] = {y: round(v) for y, v in t.groupby(t["d"].str[:4])["net"].sum().items()}
out["exit_reasons_OOS"] = t[t.win == "OOS"]["exit_reason"].value_counts().to_dict()
out["avg_debit_OOS"] = round(t[t.win == "OOS"]["debit"].mean())
out["avg_total_debit_per_month_OOS"] = round(t[t.win == "OOS"].groupby("d")["debit"].sum().mean())
out["grid"] = {str(g): r for g, r in res.items()}
t.to_csv(os.path.join(HERE, "chosen_trades.csv"), index=False)
json.dump(out, open(os.path.join(HERE, "results.json"), "w"), indent=1, default=str)
print(json.dumps({k: v for k, v in out.items() if k != "grid"}, indent=1, default=str))
