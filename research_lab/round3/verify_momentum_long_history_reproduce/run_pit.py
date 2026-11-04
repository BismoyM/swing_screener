import sys, time
sys.path.insert(0, ".")
import numpy as np, pandas as pd
import vsim
t = time.time()
D = vsim.load()
cc = pd.read_pickle("clean_close.pkl")
full = D["full"]
v = D["volume"][full]
tv = (D["close"][full] * v)            # traded value from (adjusted) close x volume
tv126 = tv.rolling(126, min_periods=100).mean()   # trailing, inclusive of decision day
idx = cc.index
def mk(k, base=None):
    def f(T, i):
        row = tv126.iloc[i]
        ok = cc[full].iloc[i].notna()
        row = row[ok & row.notna()]
        if base is not None:
            row = row[row.index.isin(base)]
        return list(row.nlargest(k).index)
    return f
def per(r, a, b):
    return r[(r.index >= pd.Period(a, "M")) & (r.index <= pd.Period(b, "M"))]
out = {}
for name, uni, fn in [("fo", D["fo"], None), ("full", full, None),
                      ("pit100", full, mk(100)), ("pit150", full, mk(150)), ("pit200", full, mk(200)),
                      ("fo&top150", D["fo"], mk(150)), ("fo&top200", D["fo"], mk(200))]:
    res = vsim.simulate(D, uni, px_close=cc, universe_fn=fn)
    r = vsim.monthly_returns(res, "post_to_post")
    so, si = vsim.stats(per(r, "2010-02", "2020-12")), vsim.stats(per(r, "2021-01", "2026-10"))
    pk = vsim.pick_returns(res, D, uni); pk["hm"] = pd.PeriodIndex(pk["next"], freq="M")
    po = pk[(pk.hm >= pd.Period("2010-02", "M")) & (pk.hm <= pd.Period("2020-12", "M"))]
    print(f"{name:10s} OOS cagr {so['cagr']:.4f} tot {so['total']:.3f} dd {so['maxdd']:.3f} pos {so['pos']:.3f} pf {so['pf']:.2f} worst {so['worst']:.3f} picks {len(po)} win {(po.ret>0).mean():.3f} | IS cagr {si['cagr']:.4f} dd {si['maxdd']:.3f}")
    out[name] = dict(r=r, pk=pk, res_monthly=res["monthly"])
    y = vsim.yearly(r, pk)
    y.to_csv(f"v_yearly_{name.replace('&','_')}.csv", index=False)
pd.to_pickle({k: (v["r"], v["pk"], v["res_monthly"]) for k, v in out.items()}, "v_universes.pkl")
# NIFTY benchmark on same months
nif = D["nifty"].reindex(idx).ffill()
me = vsim.month_ends(idx, "2010-01-01")
nm = nif.reindex(me)
nr = nm.pct_change().iloc[1:]; nr.index = pd.PeriodIndex(nr.index, freq="M")
for a, b in (("2010-02", "2020-12"), ("2021-01", "2026-10")):
    s = vsim.stats(per(nr, a, b)); print("NIFTY", a, b, round(s["cagr"], 4), round(s["maxdd"], 4))
print("time", round(time.time() - t, 1))
