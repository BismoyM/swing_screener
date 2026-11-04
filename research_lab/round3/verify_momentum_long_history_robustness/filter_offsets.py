"""filter_offsets.py -- does the 200-dma filter 'cap the drawdown' on every rebalance day, or only on the
month-end calendar? regime on/off x offsets 0..20, fo list and PIT top-150. Writes filter_offsets.csv."""
import os
import sys

import numpy as np
import pandas as pd

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import eng  # noqa: E402

Y = eng.load(clean=True)
P = eng.Panel(Y["close"], Y["nifty"])
LR = eng.liquidity_rank(Y)
rows = []
for uname, uni in (("fo", Y["fo"]), ("pit150", eng.top_liquid(LR, 150))):
    for regime in (True, False):
        for off in range(21):
            R = eng.run(P, universe=uni, offset=off, regime=regime, daily=True)
            mon, dly = R["mon"], R["dly"]
            t = mon[(mon.index >= "2010-01") & (mon.index <= "2020-12")]
            dd = dly[(dly.index >= t.start.iloc[0]) & (dly.index <= t.end.iloc[-1])]
            dd = dd / dd.iloc[0]
            w12 = float((1 + t.ret).rolling(12).apply(np.prod, raw=True).min() - 1)
            rows.append(dict(universe=uname, regime=regime, offset=off, oos_cagr=eng.cagr_dates(mon, "2010-01", "2020-12"),
                             maxdd_m=eng.maxdd(t.ret), maxdd_d=float((dd / dd.cummax() - 1).min()),
                             worst_m=float(t.ret.min()), worst12=w12))
F = pd.DataFrame(rows)
F.to_csv(os.path.join(HERE, "filter_offsets.csv"), index=False, float_format="%.5f")
g = F.groupby(["universe", "regime"])
print(pd.DataFrame({"cagr_med": g.oos_cagr.median(), "cagr_min": g.oos_cagr.min(), "cagr_max": g.oos_cagr.max(),
                    "maxdd_d_med": g.maxdd_d.median(), "maxdd_d_worst": g.maxdd_d.min(),
                    "maxdd_m_med": g.maxdd_m.median(), "worst_m_med": g.worst_m.median(), "worst_m_min": g.worst_m.min(),
                    "worst12_med": g.worst12.median(), "worst12_min": g.worst12.min()}).round(3).to_string())
piv = F.pivot_table(index="offset", columns=["universe", "regime"], values="maxdd_d")
print(piv.round(3).to_string())
