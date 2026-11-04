import sys
sys.path.insert(0, ".")
import numpy as np, pandas as pd
import vsim
D = vsim.load()
cc = pd.read_pickle("clean_close.pkl")
R = pd.read_pickle("v_realism.pkl")
rawc = cc
dr = cc.ffill().pct_change()
for nm in ("fo close 0.20%", "pitA150 close 0.20%"):
    mon = R[nm][1]
    dates = list(mon.index)
    buys, sells, stale_b, stale_s = [], [], 0, 0
    prev = set()
    for T in dates:
        tg = set(mon.loc[T, "targets"].split(",")) if mon.loc[T, "targets"] else set()
        for s in tg - prev:
            buys.append(dr.at[T, s]); stale_b += int(pd.isna(rawc.at[T, s]))
        for s in prev - tg:
            sells.append(dr.at[T, s]); stale_s += int(pd.isna(rawc.at[T, s]))
        prev = tg
    b, s_ = pd.Series(buys), pd.Series(sells)
    oos_b = len(b)
    print(f"{nm}: new buys {len(b)}  buy-day move >=+9.5% {int((b>=0.095).sum())} ({(b>=0.095).mean():.1%}), >=+4.8% {int((b>=0.048).sum())} ({(b>=0.048).mean():.1%}) | sells {len(s_)} sell-day <=-9.5% {int((s_<=-0.095).sum())}, <=-4.8% {int((s_<=-0.048).sum())} | no actual close on day: buys {stale_b}, sells {stale_s}")
