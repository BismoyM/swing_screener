"""
theta_share_review0.py -- reviewer (ai_assisted: true).  Is the retest's "first night earns
1.65x a uniform accrual" evidence of fast signal decay, or the normal theta profile of an
OTM condor?  For each variant-2 trade: value the 4 legs with Black-Scholes at their own entry
IVs, spot unchanged, at entry T and at the next session's T; the theta share of the first night
= (V_entry - V_next) / V_entry.  Under a constant VRP, expected edge accrues in proportion to
theta, so share * (first_night + rest) is the neutral benchmark (vs the retest's calendar-uniform
gap/dte).  Read-only; stdout only.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import numpy as np                      # noqa: E402
import pandas as pd                     # noqa: E402
import vcc_lib_review0 as L             # noqa: E402
from options_chain import implied_vol, bs_price   # noqa: E402

D = L.Data("BANKNIFTY")
rows = []
for sp in ("IS", "OOS"):
    a, z = L.SPLITS[sp]
    tr, daily, det = L.simulate(D, dict(gate_src="clean", leg_src="clean", settle_src="fsp"), a, z, record=True)
    for dd in det:
        pos, rec = dd["pos"], dd["rec"]
        path = pos["path"]
        if len(path) < 2:
            continue
        d, e = pos["entry_date"], pos["expiry"]
        S = float(D.spot[d])
        n = L.dte(d, e)
        gap = L.dte(d, path[1][0])
        T0 = max(n, 1) / 365.0
        T1 = max(n - gap, 0) / 365.0
        v0 = v1 = 0.0
        for k, o, s, px in pos["legs"]:
            ot = "CE" if o == 0 else "PE"
            iv = implied_vol(px, S, k, T0, L.RATE, ot)
            if iv is None:
                iv = 0.0
            v0 += -s * bs_price(S, k, T0, L.RATE, iv, ot)
            v1 += -s * (bs_price(S, k, T1, L.RATE, iv, ot) if T1 > 0 else max((S - k) if o == 0 else (k - S), 0.0))
        share = (v0 - v1) / v0 if v0 > 0 else np.nan
        tot = path[1][1] + sum(x for _, x in path[2:])
        rows.append(dict(split=sp, entry=d, dte=n, gap=gap, theta_share=share, uniform_share=min(gap, n) / n,
                         first_night=path[1][1], total_post=tot))
x = pd.DataFrame(rows)
x["bench_theta"] = x.theta_share * x.total_post
x["bench_uniform"] = x.uniform_share * x.total_post
print(x.groupby("split")[["first_night", "bench_uniform", "bench_theta", "total_post"]].sum().round(0).to_string())
print(x.groupby("split")[["theta_share", "uniform_share"]].mean().round(3).to_string())
print(x.groupby(["split", "dte"])[["theta_share", "uniform_share"]].agg(["count", "mean"]).round(3).to_string())
