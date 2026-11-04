"""Check 5: selection bias / strength of HOLDOUT evidence."""
import json, math, os, sys
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vcore as v, kit
HERE = os.path.dirname(os.path.abspath(__file__))
rng = np.random.default_rng(7)
tr = pd.read_csv(os.path.join(HERE, "my_final_trades.csv"))
h = tr[tr.period == "HOLDOUT"]["net_0.0003"].values
n = len(h)
print(f"HOLDOUT: n={n} mean/trade={h.mean():.0f} sd={h.std(ddof=1):.0f} t={h.mean()/(h.std(ddof=1)/math.sqrt(n)):.2f}")
B = 20000
bm = np.array([rng.choice(h, n).mean() for _ in range(B)])
print("bootstrap 95%% CI of mean net/trade: [%.0f, %.0f]; P(mean<=0)=%.3f" % (np.percentile(bm, 2.5), np.percentile(bm, 97.5), (bm <= 0).mean()))
# probability that a ZERO-edge rule with the same trade distribution passes the bar (net>0 & PF>1.05)
h0 = h - h.mean()
passes = 0; win60 = 0
for _ in range(B):
    x = rng.choice(h0, n)
    pos, neg = x[x > 0].sum(), -x[x < 0].sum()
    if x.sum() > 0 and pos / neg > 1.05:
        passes += 1
print("P(pass net>0 & PF>1.05 | zero edge, same dispersion) = %.3f" % (passes / B))
# one-sided p-value of the observed HOLDOUT under zero edge
print("P(net >= observed | zero edge) = %.3f" % (np.mean([rng.choice(h0, n).sum() >= h.sum() for _ in range(B)])))
# expected max DEV t across ~53 correlated configs: show how unusual DEV t=3.07 is not, vs HOLDOUT t
grid = pd.read_csv("/root/Bismoy_new/bismoy/swing_screener/research_lab/intraday_3y/agents/weakness_short/dev_grid.csv")
print("DEV grid: configs", len(grid), "| t_day >= 2:", int((grid.t_day >= 2).sum()), "| max t", grid.t_day.max())
print("Bonferroni 5%% one-sided threshold for 53 tests: z=%.2f" % 2.90)
# random-pick benchmark: same gated days, random universe name (guards only, no rel/RVOL filter) and random
# name among names with rel <= -1%, same exits (2 ATR stop, 1 ATR target, 15:15), same size
dt = v.data()
K = 11
def universe(d, relmax=None):
    npc, nck = float(dt.npc[d]), float(dt.NC[d, K])
    if not (np.isfinite(npc) and np.isfinite(nck)) or not (nck / npc - 1 < 0):
        return None
    n_ret = nck / npc - 1
    C = np.asarray(dt.C[d, K], float); pc = np.asarray(dt.pc[d], float); O0 = np.asarray(dt.O[d, 0], float)
    H = np.asarray(dt.H[d, K], float); L = np.asarray(dt.L[d, K], float); mto = np.asarray(dt.med_to[d], float)
    with np.errstate(all="ignore"):
        r = C / pc - 1; rel = r - n_ret
        ok = (np.isfinite(C) & np.isfinite(pc) & np.isfinite(O0) & (pc > 100) & (mto >= 50e5)
              & (np.abs(O0 / pc - 1) < 0.2) & (r > -0.18) & (H > L))
        if relmax is not None:
            ok &= rel <= relmax
    return np.where(ok)[0]
res = {}
for label, relmax in (("random universe name", None), ("random name with rel<=-1%", -0.01)):
    for p in ("DEV", "HOLDOUT", "SEEN"):
        # traded days of the rule only (same days, same count), random symbol instead of the pick
        days = [kit.days(dt, p)[0]] and [d for d in kit.days(dt, p) if dt.dates[d] in set(tr[tr.period == p]["date"])]
        U = {d: universe(d, relmax) for d in days}
        sims = []
        cache = {}
        for it in range(200):
            net, wins, cnt = 0.0, 0, 0
            for d in days:
                u = U[d]
                if u is None or len(u) == 0:
                    continue
                s = int(rng.choice(u))
                key = (d, s)
                if key not in cache:
                    t, why = v.trade(d, s, k=K, katr=2.0, tgt=1.0)
                    cache[key] = t
                t = cache[key]
                if t is None:
                    continue
                net += t["net_0.0003"]; wins += t["net_0.0003"] > 0; cnt += 1
            sims.append((net, 100 * wins / max(cnt, 1), cnt))
        a = np.array(sims)
        obs = tr[tr.period == p]["net_0.0003"].sum()
        res[(label, p)] = dict(mean_net=a[:, 0].mean(), p5=np.percentile(a[:, 0], 5), p95=np.percentile(a[:, 0], 95),
                               mean_win=a[:, 1].mean(), share_ge_obs=(a[:, 0] >= obs).mean(), obs=obs)
        print(f"{label:28s} {p:8s} random-pick net mean {a[:,0].mean():9.0f} [5%,95%]=[{np.percentile(a[:,0],5):8.0f},{np.percentile(a[:,0],95):8.0f}] "
              f"win {a[:,1].mean():5.1f}% | rule {obs:8.0f} | share random >= rule {(a[:,0] >= obs).mean():.3f}")
