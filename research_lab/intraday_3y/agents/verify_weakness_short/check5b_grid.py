"""Check 5b: replicate the 53-config DEV grid + pre-registered selection; HOLDOUT of every config (verifier only)."""
import json, os, sys
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vcore as v, kit
HERE = os.path.dirname(os.path.abspath(__file__))
rows = []
def rec(stage, t, X, Y, katr, tgt, top):
    k = kit.close_slot(t)
    r = dict(stage=stage, cfg=f"t{t}_X{int(X*100)}_Y{Y:g}_k{katr:g}_tgt{('none' if tgt is None else f'{tgt:g}')}_top{top}",
             t=t, X=X, Y=Y, katr=katr, tgt=tgt, top=top)
    for p in ("DEV", "HOLDOUT", "SEEN"):
        tr = v.run(v.period(p), k=k, X=X, Y=float(Y), katr=float(katr), tgt=tgt, top=top)
        s = kit.summary(tr)
        r.update({f"{p}_{m}": s[m] for m in ("n", "win", "net", "net_2x", "pf", "t_day")})
    return r
for t in ("1015", "1030", "1045", "1100"):
    for X in (0.02, 0.03, 0.04):
        for Y in (2, 3):
            rows.append(rec("S1", t, X, Y, 3, None, 2))
g1 = pd.DataFrame(rows)
T = ["1015", "1030", "1045", "1100"]; XS = [0.02, 0.03, 0.04]
def nbrs(r):
    out = []
    i = T.index(r.t); j = XS.index(r.X)
    for ii in (i - 1, i + 1):
        if 0 <= ii < 4: out.append((T[ii], r.X, r.Y))
    for jj in (j - 1, j + 1):
        if 0 <= jj < 3: out.append((r.t, XS[jj], r.Y))
    out.append((r.t, r.X, 5 - r.Y))
    return out
look = {(r.t, r.X, r.Y): r.DEV_net for r in g1.itertuples()}
g1["all_nb_pos"] = [all(look[n] > 0 for n in nbrs(r)) for r in g1.itertuples()]
elig1 = g1[(g1.DEV_n >= 80) & g1.all_nb_pos]
estar = elig1.sort_values("DEV_net", ascending=False).iloc[0]
print("E* =", estar.cfg, "DEV net", estar.DEV_net)
rows2 = []
for katr in (2, 3, 4):
    for tgt in (1.0, 1.5, 2.0, 3.0, None):
        for top in (1, 2):
            rows2.append(rec("S2", estar.t, estar.X, estar.Y, katr, tgt, top))
g2 = pd.DataFrame(rows2)
TG = [1.0, 1.5, 2.0, 3.0, None]; KA = [2, 3, 4]
lk2 = {(r.katr, r.tgt if r.tgt == r.tgt else None, r.top): r.DEV_net for r in g2.itertuples()}
def nb2(r):
    tg = r.tgt if r.tgt == r.tgt else None
    i = KA.index(r.katr); j = TG.index(tg); out = []
    for ii in (i - 1, i + 1):
        if 0 <= ii < 3: out.append((KA[ii], tg, r.top))
    for jj in (j - 1, j + 1):
        if 0 <= jj < 5: out.append((r.katr, TG[jj], r.top))
    return out
g2["all_nb_pos"] = [all(lk2[n] > 0 for n in nb2(r)) for r in g2.itertuples()]
g2["eligible"] = (g2.DEV_n >= 80) & (g2.DEV_net > 0) & (g2.DEV_net_2x > 0) & (g2.DEV_pf >= 1.10) & g2.all_nb_pos
e = g2[g2.eligible]
hi = e[e.DEV_win >= 60]
pick = (hi if len(hi) else e).sort_values("DEV_net", ascending=False).iloc[0]
print("eligible:", int(g2.eligible.sum()), "| with win>=60:", len(hi), "| FINAL =", pick.cfg)
g = pd.concat([g1, g2], ignore_index=True)
g.to_csv(os.path.join(HERE, "check5b_grid_all_periods.csv"), index=False)
theirs = pd.read_csv("/root/Bismoy_new/bismoy/swing_screener/research_lab/intraday_3y/agents/weakness_short/dev_grid.csv")
m = g.drop_duplicates("cfg").merge(theirs[["cfg", "n", "net"]], on="cfg", how="outer", indicator=True)
print("grid merge:", m["_merge"].value_counts().to_dict(), "| DEV n/net mismatches:",
      int(((m.DEV_n != m.n) | ((m.DEV_net - m.net).abs() > 1)).sum()))
cols = ["cfg", "DEV_n", "DEV_win", "DEV_net", "DEV_t_day", "HOLDOUT_n", "HOLDOUT_win", "HOLDOUT_net", "HOLDOUT_net_2x", "HOLDOUT_pf", "HOLDOUT_t_day", "SEEN_net"]
pd.set_option("display.width", 250)
print(g[cols].to_string())
s2 = g2
print("\nStage-2 (30 exit variants on E*): HOLDOUT net>0:", int((s2.HOLDOUT_net > 0).sum()), "/30; >0 at 0.06%:",
      int((s2.HOLDOUT_net_2x > 0).sum()), "/30; median HOLDOUT net", float(s2.HOLDOUT_net.median()),
      "; median HOLDOUT t", float(s2.HOLDOUT_t_day.median()))
print("Stage-1 (24 entry configs): HOLDOUT net>0:", int((g1.HOLDOUT_net > 0).sum()), "/24; median", float(g1.HOLDOUT_net.median()))
print("Rank corr DEV net vs HOLDOUT net (all 54 rows): %.2f" % g[["DEV_net", "HOLDOUT_net"]].corr(method="spearman").iloc[0, 1])
