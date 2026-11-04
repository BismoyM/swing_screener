"""a5_multiple_testing.py -- (1) Deflated Sharpe of the IS selection over the 25 configs actually
tried (selection_log.txt); (2) CSCV probability of backtest overfitting (PBO) on the researcher's
25-config search space and on a 75-config neighbourhood grid, using all 121 days; (3) day-clustered
test of the cross-sectional (relative-to-eligible-universe) edge; (4) OOS t of a 27-config ensemble."""
import itertools, math
from statistics import NormalDist
import numpy as np
import pandas as pd
import vlib as V
from vlib import L

N01 = NormalDist()
D = V.data()

SEARCH = (
    [V.cfg(t=t, win=w, mkt=m, k=3, stop="none", trail="none")
     for t in ["0945", "1015", "1045"] for w in ["open", "pc"] for m in ["all", "up"]]          # stage A
    + [V.cfg(t="1000", stop="none", trail="none"), V.cfg(t="1030", stop="none", trail="none"),
       V.cfg(k=1, stop="none", trail="none"), V.cfg(k=2, stop="none", trail="none")]              # B1
    + [V.cfg(stop="daylow", trail="none"), V.cfg(stop="atr3", trail="none"), V.cfg(),
       V.cfg(stop="atr3", trail="chand3")]                                                       # B2
    + [V.cfg(t="1000"), V.cfg(t="1030"), V.cfg(k=2), V.cfg(stop="atr2"), V.cfg(stop="atr4")]      # B3
)
assert len(SEARCH) == 25


def daily_matrix(cfgs, split):
    cols = {}
    for c in cfgs:
        tr = V.run(c, split)
        cols[V.name(c)] = V.daily_series(tr, split)
    return pd.DataFrame(cols)


IS = daily_matrix(SEARCH, "IS")
OOS = daily_matrix(SEARCH, "OOS")
chosen = "t1015_pc_all_k3_atr3_ratchet"
print("IS nets of the 25 searched configs reproduce selection_log:",
      IS.sum().round(0).loc[[chosen, "t1000_pc_all_k3_atr3_ratchet", "t0945_open_all_k3_none"]].to_dict())

# ---------------- (1) Deflated Sharpe Ratio (Bailey & Lopez de Prado 2014)
sr = IS.mean() / IS.std(ddof=1)                       # per-day Sharpe of each trial
T = len(IS)
x = IS[chosen].values
sr_hat = sr[chosen]
skew = ((x - x.mean()) ** 3).mean() / x.std() ** 3
kurt = ((x - x.mean()) ** 4).mean() / x.std() ** 4
corr = IS.corr().values
rho_bar = (corr.sum() - len(corr)) / (len(corr) * (len(corr) - 1))
gamma = 0.5772156649
for N in (25, max(2, int(round(rho_bar + (1 - rho_bar) * 25)))):
    sr0 = math.sqrt(sr.var(ddof=1)) * ((1 - gamma) * N01.inv_cdf(1 - 1 / N) + gamma * N01.inv_cdf(1 - 1 / (N * math.e)))
    z = (sr_hat - sr0) * math.sqrt(T - 1) / math.sqrt(1 - skew * sr_hat + (kurt - 1) / 4 * sr_hat ** 2)
    print(f"DSR with N={N:2d} trials: SR_hat/day={sr_hat:.3f} (ann {sr_hat*math.sqrt(250):.2f}), "
          f"E[max SR | null]={sr0:.3f}/day (ann {sr0*math.sqrt(250):.2f}) -> DSR={N01.cdf(z):.2f}")
psr0 = N01.cdf(sr_hat * math.sqrt(T - 1) / math.sqrt(1 - skew * sr_hat + (kurt - 1) / 4 * sr_hat ** 2))
print(f"PSR(SR>0) for the chosen config alone, no multiple-testing haircut: {psr0:.2f}  "
      f"(avg pairwise corr of the 25 trials {rho_bar:.2f})")

# ---------------- (2) CSCV / PBO
def pbo(M, S=10, label=""):
    M = M.values
    n = len(M)
    blocks = np.array_split(np.arange(n), S)
    logits, below = [], 0
    combos = list(itertools.combinations(range(S), S // 2))
    for comb in combos:
        is_idx = np.concatenate([blocks[i] for i in comb])
        oos_idx = np.concatenate([blocks[i] for i in range(S) if i not in comb])
        is_perf = M[is_idx].sum(0)
        oos_perf = M[oos_idx].sum(0)
        best = int(np.argmax(is_perf))
        r = (oos_perf < oos_perf[best]).sum() + 0.5 * ((oos_perf == oos_perf[best]).sum() - 1)
        w = (r + 0.5) / M.shape[1]             # relative rank in (0,1)
        logits.append(math.log(w / (1 - w)))
        below += w < 0.5
    logits = np.array(logits)
    print(f"PBO[{label}] configs={M.shape[1]} days={n} splits={len(combos)}: P(IS-best is below OOS median) = "
          f"{below/len(combos):.2f}; median OOS relative rank of IS-best = {np.median(1/(1+np.exp(-logits))):.2f}")


FULL25 = pd.concat([IS, OOS])
pbo(FULL25, label="researcher's 25-config search space")
grid = [V.cfg(t=t, k=k, stop=f"atr{a}") for t in ["0945", "1000", "1015", "1030", "1045"]
        for k in [1, 2, 3, 4, 5] for a in [2, 3, 4]]
FULL75 = pd.concat([daily_matrix(grid, "IS"), daily_matrix(grid, "OOS")])
pbo(FULL75, label="75-config t x K x ATR neighbourhood")

# ---------------- (3) day-clustered cross-sectional edge vs the eligible universe (same exits)
print()
c = V.cfg()
e = L.DEC_SLOTS["1015"] + 1
for split in ("IS", "OOS"):
    ex_g, ex_n = [], []
    for d in V.days(split):
        picks = L.pick(D, d, c)
        if not picks:
            continue
        # eligible universe as in pick() but without the ranking / rel>0 requirement
        dec = L.DEC_SLOTS["1015"]
        with np.errstate(all="ignore"):
            Cd, O0, pc, Oe = D.C[d, dec], D.O[d, 0], D.pc[d], D.O[d, e]
            ok = (~np.isnan(Cd)) & (~np.isnan(O0)) & (~np.isnan(pc)) & (~np.isnan(Oe)) & (pc > L.MIN_PRICE)
            ok &= (D.med_to[d] >= L.MIN_MED_TURNOVER) & (np.abs(O0 / pc - 1) < L.MAX_ABS_GAP)
            ok &= (Cd / pc - 1 < L.MAX_UP_FROM_PC) & (D.H[d, dec] > D.L[d, dec])
        univ = [V.sim(D, d, s, c) for s in np.where(ok)[0]]
        univ = [u for u in univ if u is not None]
        strat = [V.sim(D, d, s, c) for s in picks]
        strat = [u for u in strat if u is not None]
        ex_g.append(np.mean([u["ret_gross_bps"] for u in strat]) - np.mean([u["ret_gross_bps"] for u in univ]))
        ex_n.append(np.mean([u["net"] for u in strat]) - np.mean([u["net"] for u in univ]))
    ex_g, ex_n = np.array(ex_g), np.array(ex_n)
    t = ex_g.mean() / (ex_g.std(ddof=1) / math.sqrt(len(ex_g)))
    print(f"{split}: picks minus eligible-universe average (same exits): {ex_g.mean():.1f} bps/trade/day, "
          f"day-clustered t={t:.2f}, days with positive excess {int((ex_g>0).sum())}/{len(ex_g)}")

# ---------------- (4) 27-config ensemble OOS
cube = [V.cfg(t=t, k=k, stop=f"atr{a}") for t in ["1000", "1015", "1030"] for k in [2, 3, 4] for a in [2, 3, 4]]
for split in ("IS", "OOS"):
    M = daily_matrix(cube, split)
    ens = M.mean(1)
    print(f"{split}: equal-weight ensemble of the 27-config cube: total {ens.sum():,.0f}/config-equivalent, "
          f"per-day t={ens.mean()/(ens.std(ddof=1)/math.sqrt(len(ens))):.2f}")
