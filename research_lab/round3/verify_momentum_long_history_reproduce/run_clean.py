import sys, time
sys.path.insert(0, ".")
import pandas as pd
import vsim, vclean
t = time.time()
D = vsim.load()
cc, info = vclean.clean_all(D)
print("stale cells", info["stale"], "spikes", info["spikes"])
pd.to_pickle(cc, "clean_close.pkl")
for et in ("raw", "ffill"):
    res = vsim.simulate(D, D["fo"], eligible_today=et, px_close=cc)
    r = vsim.monthly_returns(res, "post_to_post")
    oos = r[(r.index >= pd.Period("2010-02", "M")) & (r.index <= pd.Period("2020-12", "M"))]
    ins = r[(r.index >= pd.Period("2021-01", "M")) & (r.index <= pd.Period("2026-10", "M"))]
    so, si = vsim.stats(oos), vsim.stats(ins)
    print(et, "OOS", {k: round(float(v), 4) for k, v in so.items()}, "\n      IS", {k: round(float(v), 4) for k, v in si.items()})
    pk = vsim.pick_returns(res, D, D["fo"])
    pk["hm"] = pd.PeriodIndex(pk["next"], freq="M")
    po = pk[(pk.hm >= pd.Period("2010-02", "M")) & (pk.hm <= pd.Period("2020-12", "M"))]
    pi = pk[(pk.hm >= pd.Period("2021-01", "M")) & (pk.hm <= pd.Period("2026-10", "M"))]
    print("   picks OOS", len(po), round(100*(po.ret > 0).mean(), 1), " IS", len(pi), round(100*(pi.ret > 0).mean(), 1))
    if et == "raw":
        y = vsim.yearly(r, pk)
        print(y.to_string())
        res["monthly"].to_csv("v_monthly_fo.csv")
        pk.to_csv("v_picks_fo.csv", index=False)
        r.to_csv("v_monthly_returns_fo.csv")
        pd.to_pickle(res["trades"], "v_trades_fo.pkl")
print("time", round(time.time() - t, 1))
