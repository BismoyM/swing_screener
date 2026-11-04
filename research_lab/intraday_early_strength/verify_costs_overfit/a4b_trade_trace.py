"""a4b_trade_trace.py -- trace the biggest OOS/IS winners bar by bar to show where the live
ratchet-vs-running-low rule would exit them (sanity check of a4's model)."""
import numpy as np, pandas as pd
import vlib as V
from vlib import L
D = V.data(); c = V.cfg()
for split in ("IS", "OOS"):
    tr = V.run(c, split).sort_values("net").tail(3)
    for _, t in tr.iterrows():
        d = D.dates.index(t.date); s = D.syms.index(t.sym)
        e = 12; entry = D.O[d, e, s]; stop0 = t.stop0; R = entry - stop0
        print(f"\n{split} {t.date} {t.sym} entry {entry:.2f} stop0 {stop0:.2f} R {R:.2f} backtest exit {t.exit:.2f} ({t.reason}) net {t.net:,.0f}")
        runlow = np.inf; stop = stop0; done = False
        for j in range(e, L.SQ_SLOT + 1):
            lo, cl = D.L[d, j, s], D.C[d, j, s]
            if np.isnan(cl): continue
            if j >= 15: runlow = min(runlow, lo)
            hh, mm = divmod(9 * 60 + 15 + 5 * j, 60)
            if stop >= entry and runlow <= stop and not done:
                print(f"   {hh:02d}:{mm:02d} LIVE would exit at {stop:.2f}: running low since 10:30 = {runlow:.2f} <= ratcheted stop {stop:.2f} (this bar low {lo:.2f})")
                done = True
            if cl >= entry + 1.6 * R and stop < entry + 0.8 * R:
                stop = entry + 0.8 * R; print(f"   {hh:02d}:{mm:02d} close {cl:.2f} >= +1.6R -> stop {stop:.2f}")
            elif cl >= entry + R and stop < entry:
                stop = entry; print(f"   {hh:02d}:{mm:02d} close {cl:.2f} >= +1R -> stop {stop:.2f} (running low so far {runlow:.2f})")
