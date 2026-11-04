"""a2_grid.py -- perturbation grid around the chosen config, IS and OOS, at 0.03% and 0.06%/side.
t in {0945,1000,1015,1030,1045} x K in {1..5} x ATR mult in {2,3,4} (ratchet; pc; all)."""
import itertools
import numpy as np
import pandas as pd
import vlib as V

rows = []
for t, k, a in itertools.product(["0945", "1000", "1015", "1030", "1045"], [1, 2, 3, 4, 5], [2, 3, 4]):
    c = V.cfg(t=t, k=k, stop=f"atr{a}")
    for sl in (0.0003, 0.0006):
        r = dict(name=V.name(c), t=t, k=k, atr=a, slip=sl)
        for split in ("IS", "OOS"):
            m = V.stats(V.run(c, split, slip=sl), split)
            for key in ("n", "net", "pf", "t_day", "ex3"):
                r[f"{split}_{key}"] = m[key]
        rows.append(r)
df = pd.DataFrame(rows)
df.to_csv("a2_grid.csv", index=False)

pd.set_option("display.width", 220)
chosen = "t1015_pc_all_k3_atr3_ratchet"
for sl in (0.0003, 0.0006):
    g = df[df.slip == sl]
    print(f"\n===== slippage {100*sl:.2f}%/side")
    print("-- one-at-a-time perturbations of the chosen config")
    one = ["t1015_pc_all_k3_atr3_ratchet", "t1000_pc_all_k3_atr3_ratchet", "t1030_pc_all_k3_atr3_ratchet",
           "t0945_pc_all_k3_atr3_ratchet", "t1045_pc_all_k3_atr3_ratchet",
           "t1015_pc_all_k2_atr3_ratchet", "t1015_pc_all_k4_atr3_ratchet",
           "t1015_pc_all_k1_atr3_ratchet", "t1015_pc_all_k5_atr3_ratchet",
           "t1015_pc_all_k3_atr2_ratchet", "t1015_pc_all_k3_atr4_ratchet"]
    print(g.set_index("name").loc[one, ["IS_n", "IS_net", "IS_pf", "IS_t_day", "OOS_n", "OOS_net", "OOS_pf",
                                         "OOS_t_day", "OOS_ex3"]].round(2).to_string())
    cube = g[g.t.isin(["1000", "1015", "1030"]) & g.k.isin([2, 3, 4])]
    print(f"-- 3x3x3 cube (t 10:00/10:15/10:30 x K 2/3/4 x ATR 2/3/4): {len(cube)} configs")
    print(f"   IS  net>0: {(cube.IS_net > 0).sum()}/{len(cube)}  median IS net {cube.IS_net.median():,.0f}")
    print(f"   OOS net>0: {(cube.OOS_net > 0).sum()}/{len(cube)}  median OOS net {cube.OOS_net.median():,.0f}  "
          f"min {cube.OOS_net.min():,.0f}  max {cube.OOS_net.max():,.0f}")
    print(f"   OOS t_day: median {cube.OOS_t_day.median():.2f}  max {cube.OOS_t_day.max():.2f}  "
          f"count t>2: {(cube.OOS_t_day > 2).sum()}")
    print(f"   OOS ex-top3 > 0: {(cube.OOS_ex3 > 0).sum()}/{len(cube)}")
    print(f"-- full 75-config grid: OOS net>0 {(g.OOS_net > 0).sum()}/75; OOS t>2: {(g.OOS_t_day > 2).sum()}; "
          f"IS t>2: {(g.IS_t_day > 2).sum()}")
    rho = g.IS_net.rank().corr(g.OOS_net.rank())
    rng = np.random.default_rng(0)
    ri, ro = g.IS_net.rank().values, g.OOS_net.rank().values
    perm = np.array([np.corrcoef(ri, rng.permutation(ro))[0, 1] for _ in range(5000)])
    p = (np.abs(perm) >= abs(rho)).mean()
    print(f"-- IS-vs-OOS rank correlation across all 75 configs: Spearman {rho:.2f} (naive perm p={p:.3f}; configs overlap so p is optimistic)")
    for tt in ["0945", "1000", "1015", "1030", "1045"]:
        sub = g[g.t == tt]
        print(f"   t{tt}: IS net median {sub.IS_net.median():>8,.0f} | OOS net median {sub.OOS_net.median():>8,.0f}")
    rank_is = g.IS_net.rank(ascending=False)
    rank_oos = g.OOS_net.rank(ascending=False)
    ci = g.index[g.name == chosen][0]
    print(f"-- chosen config rank: IS {rank_is[ci]:.0f}/75, OOS {rank_oos[ci]:.0f}/75")
    best_is = g.loc[g.IS_net.idxmax()]
    print(f"-- best IS config in this grid: {best_is['name']} IS {best_is.IS_net:,.0f} -> OOS {best_is.OOS_net:,.0f}")
    print("-- by K (median over t x ATR):")
    print(g.groupby("k")[["IS_net", "OOS_net"]].median().round(0).to_string())
    print("-- by ATR mult (median over t x K):")
    print(g.groupby("atr")[["IS_net", "OOS_net"]].median().round(0).to_string())
