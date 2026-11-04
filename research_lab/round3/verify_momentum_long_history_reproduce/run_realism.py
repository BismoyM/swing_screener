import sys, time
sys.path.insert(0, ".")
import numpy as np, pandas as pd
import vsim, vsim2
t0 = time.time()
D = vsim.load()
cc = pd.read_pickle("clean_close.pkl")
full = D["full"]
vol = D["volume"][full]
# PIT definition A (researcher's wording): avg traded value over trailing 126 sessions, zero-volume days excluded,
# ranked among all names with a value that day
tvA = (cc[full] * vol).where(vol > 0).rolling(126, min_periods=100).mean()
rankA = tvA.rank(axis=1, ascending=False)
# PIT definition B (verifier's first try): zero-volume days count as 0, raw close, must have a close today
tvB = (D["close"][full] * vol).rolling(126, min_periods=100).mean()
def pitA(k, base=None):
    def f(T, i):
        r = rankA.iloc[i]; s = set(r[r <= k].index)
        return s & set(base) if base is not None else s
    return f
def pitB(k):
    def f(T, i):
        row = tvB.iloc[i]; ok = cc[full].iloc[i].notna(); row = row[ok & row.notna()]
        return list(row.nlargest(k).index)
    return f
realistic = lambda d: 0.0035 if d < pd.Timestamp("2015-01-01") else 0.0025
pess = lambda d: 0.004
res_all = {}
def run(name, uni, fn=None, **kw):
    res = vsim2.simulate2(D, uni, cc, universe_fn=fn, **kw)
    so = vsim2.summary(res, "2010-02", "2020-12"); si = vsim2.summary(res, "2021-01", "2026-10")
    mon = res["monthly"]
    m_oos = mon[(mon.index > "2010-01-01") & (mon.index < "2020-12-01")]
    inv = m_oos[m_oos.n > 0]
    print(f"{name:34s} OOS cagr {so['cagr']*100:5.1f}% dd_m {so['maxdd']*100:5.1f} dd_d {so.get('maxdd_daily',np.nan)*100:5.1f} w12 {so['worst12']*100:5.1f} pos {so['pos']*100:4.1f} pf {so['pf']:.2f} worst {so['worst']*100:5.1f} | IS cagr {si['cagr']*100:5.1f}% | chg/inv-month {inv.changed.mean():.2f}", flush=True)
    res_all[name] = res
    return res
fo = D["fo"]
run("fo close 0.20%", fo)
run("fo next-open 0.20%", fo, fill="next_open", daily=False)
run("fo close realistic(0.35/0.25)", fo, cost_fn=realistic)
run("fo close 0.40%", fo, cost_fn=pess)
run("fo close 0.20% + STCG tax", fo, tax=True)
run("fo close realistic + tax", fo, cost_fn=realistic, tax=True)
run("fo integer Rs2L 0.20%", fo, capital=200000, integer=True)
for k in (100, 150, 200):
    run(f"pitA{k} close 0.20%", full, pitA(k))
    run(f"pitB{k} close 0.20%", full, pitB(k), daily=False)
    run(f"pitA{k} next-open 0.20%", full, pitA(k), fill="next_open", daily=False)
    run(f"pitA{k} realistic", full, pitA(k), cost_fn=realistic)
    run(f"pitA{k} realistic + tax", full, pitA(k), cost_fn=realistic, tax=True)
run("fo&pitA150 close 0.20%", fo, pitA(150, fo))
run("fo&pitA200 close 0.20%", fo, pitA(200, fo))
run("fo&pitA150 realistic", fo, pitA(150, fo), cost_fn=realistic)
run("fo&pitA200 realistic", fo, pitA(200, fo), cost_fn=realistic)
run("pitA150 no-filter 0.20%", full, pitA(150), filter_on=False)
run("pitA150 integer Rs2L realistic", full, pitA(150), capital=200000, integer=True, cost_fn=realistic)
pd.to_pickle({k: (v["r"], v["monthly"], v["tax"]) for k, v in res_all.items()}, "v_realism.pkl")
print("time", round(time.time() - t0, 1))
