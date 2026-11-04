import sys, time
sys.path.insert(0, ".")
import pandas as pd
import vsim
t = time.time()
D = vsim.load()
print("rows", len(D["close"]), D["close"].index.min().date(), D["close"].index.max().date(), "dropped", D["dropped"], "fo", len(D["fo"]))
for et in ("raw", "ffill"):
    res = vsim.simulate(D, D["fo"], eligible_today=et)
    for conv in ("post_to_post", "post_to_pre", "pre_to_pre"):
        r = vsim.monthly_returns(res, conv)
        oos = r[(r.index >= pd.Period("2010-02", "M")) & (r.index <= pd.Period("2020-12", "M"))]
        ins = r[(r.index >= pd.Period("2021-01", "M")) & (r.index <= pd.Period("2026-10", "M"))]
        so, si = vsim.stats(oos), vsim.stats(ins)
        print(et, conv, "OOS", {k: round(v, 4) for k, v in so.items()}, "\n      IS", {k: round(v, 4) for k, v in si.items()})
print("time", round(time.time() - t, 1))
