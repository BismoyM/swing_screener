"""a6b_first_bar.py -- how much of the picks' gross return accrues in the first 5 minutes after the fill
(10:15 bar open -> close), i.e. how latency-sensitive the edge is."""
import numpy as np, pandas as pd, vlib as V
from vlib import L
D = V.data(); c = V.cfg(); e = 12
for split in ("IS", "OOS"):
    tr = V.run(c, split)
    fb = []
    for _, t in tr.iterrows():
        d = D.dates.index(t.date); s = D.syms.index(t.sym)
        fb.append(1e4 * (D.C[d, e, s] / D.O[d, e, s] - 1))
    fb = np.array(fb)
    print(f"{split}: picks' first-5-min return (10:15 open->close): mean {fb.mean():+.1f} bps (median {np.median(fb):+.1f}); "
          f"whole-trade gross mean {tr.ret_gross_bps.mean():+.1f} bps -> first 5 min = {100*fb.mean()/tr.ret_gross_bps.mean():.0f}% of gross; "
          f"t(first-bar)={fb.mean()/(fb.std(ddof=1)/np.sqrt(len(fb))):.2f}")
