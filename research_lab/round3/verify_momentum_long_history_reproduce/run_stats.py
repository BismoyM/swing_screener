import sys
sys.path.insert(0, ".")
import numpy as np, pandas as pd
import vsim, vsim2
D = vsim.load()
R = pd.read_pickle("v_realism.pkl")
m = pd.read_csv("../momentum_long_history/monthly.csv")
inv = m[m.picks > 0]
o = inv[(inv.month >= "2010-02") & (inv.month <= "2020-12")]
print("researcher monthly.csv invested OOS months", len(o), "mean new", round(o.new.mean(), 2), "mean dropped", round(o.dropped.mean(), 2), "mean cost/month", round(o.cost.mean()*100, 3), "%")
allm = m[(m.month >= "2010-02") & (m.month <= "2020-12")]
print("  all OOS months: mean new", round(allm.new.mean(), 2), "dropped", round(allm.dropped.mean(), 2), " cost/yr ~", round(allm.cost.mean()*12*100, 2), "%")
# NIFTY monthly on the same labels
cc = pd.read_pickle("clean_close.pkl")
idx = cc.index
nif = D["nifty"].reindex(idx).ffill()
me = vsim.month_ends(idx, "2010-01-01")
nr = nif.reindex(me).pct_change().iloc[1:]; nr.index = pd.PeriodIndex(nr.index, freq="M")
tri = nr + 0.013 / 12
rng = np.random.default_rng(11)
def edge(name, a="2010-02", b="2020-12"):
    r = vsim2.per(R[name][0], a, b); n_ = vsim2.per(tri, a, b).reindex(r.index)
    d = r - n_
    t = d.mean() / d.std(ddof=1) * np.sqrt(len(d))
    cg = (1 + r).prod() ** (12 / len(r)) - 1; cn = (1 + n_).prod() ** (12 / len(n_)) - 1
    # stationary-ish block bootstrap of CAGR difference (12-month blocks)
    L = 12; N = len(r); diffs = []
    rv, nv = r.values, n_.values
    for _ in range(4000):
        starts = rng.integers(0, N - L + 1, size=int(np.ceil(N / L)))
        ii = np.concatenate([np.arange(s, s + L) for s in starts])[:N]
        diffs.append(((1 + rv[ii]).prod() ** (12 / N) - 1) - ((1 + nv[ii]).prod() ** (12 / N) - 1))
    lo, hi = np.percentile(diffs, [5, 95])
    print(f"{name:32s} {a}..{b} cagr {cg*100:5.1f} vs NIFTY-TRIproxy {cn*100:5.1f} | edge {100*(cg-cn):+5.1f} pts  mean-diff t {t:4.2f}  boot 90% CI [{lo*100:+.1f}, {hi*100:+.1f}]  P(edge<=0) {np.mean(np.array(diffs)<=0):.2f}")
for nm in ["fo close 0.20%", "fo close realistic(0.35/0.25)", "pitA100 close 0.20%", "pitA150 close 0.20%", "pitA200 close 0.20%",
           "pitA100 realistic", "pitA150 realistic", "pitA200 realistic", "fo&pitA150 realistic", "fo&pitA200 realistic"]:
    edge(nm)
