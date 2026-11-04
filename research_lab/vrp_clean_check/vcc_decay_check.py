"""
vcc_decay_check.py -- robustness of the 'fast-decaying signal' reading.

ai_assisted: true

Calendar-day IV on weeklies moves mechanically from one weekday to the next (weekend inside
or outside the remaining window), and VRP-gated days are not spread evenly over weekdays.
So compare the next-session change in CLEAN ATM IV (same expiry, 1-calendar-day gaps only)
for gated vs ungated days WITHIN each weekday / DTE cell, and report the cell-weighted gap.
Run: HOME=/root/Bismoy_new/bismoy <venv python> -B vcc_decay_check.py > vcc_decay_check.out
"""
import os
import sys
import math

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import numpy as np                      # noqa: E402
import pandas as pd                     # noqa: E402
import vcc_lib as L                     # noqa: E402

pd.set_option("display.width", 220)

for sym in ("BANKNIFTY", "NIFTY"):
    D = L.Data(sym)
    recs = []
    for i in range(len(D.dates) - 1):
        d, d1 = D.dates[i], D.dates[i + 1]
        if L.dte(d, d1) != 1 or not ("2021-01-01" <= d < "2026-09-19"):
            continue
        cands = sorted((e for e in D.exp_by_d.get(d, []) if 2 <= L.dte(d, e) <= 8), key=lambda e: L.dte(d, e))
        if not cands:
            continue
        e = cands[0]
        a0 = D.atm_clean(d, e, D.spot[d], max(L.dte(d, e), 1) / 365.0)
        a1 = D.atm_clean(d1, e, D.spot[d1], max(L.dte(d1, e), 1) / 365.0)
        rv = D.rvd.get(d, np.nan)
        if a0 is None or a1 is None or not np.isfinite(rv):
            continue
        recs.append(dict(split="IS" if d < "2024-01-01" else "OOS", dow=pd.Timestamp(d).day_name()[:3],
                         dte=L.dte(d, e), gated=(a0[0] - rv) >= 0.05, div=100 * (a1[0] - a0[0]),
                         absret=100 * abs(math.log(D.spot[d1] / D.spot[d]))))
    x = pd.DataFrame(recs)
    print(f"\n===== {sym}: next-session change in clean ATM IV (vol pts), 1-day gaps, by weekday x DTE cell")
    for sp in ("IS", "OOS"):
        g = x[x.split == sp].groupby(["dow", "dte", "gated"])["div"].agg(["count", "mean"]).unstack("gated")
        g = g.dropna()
        g.columns = [f"{a}_{'gated' if b else 'ungated'}" for a, b in g.columns]
        g = g[(g["count_gated"] >= 3) & (g["count_ungated"] >= 3)]
        g["diff"] = g["mean_gated"] - g["mean_ungated"]
        w = g["count_gated"]
        print(f"--- {sp}: cells with >=3 obs each side")
        print(g.round(2).to_string())
        print(f"    gated-day-weighted mean (gated - ungated) within cell: {np.average(g['diff'], weights=w):+.2f} vol pts "
              f"over {int(w.sum())} gated days; cells with negative diff: {(g['diff'] < 0).sum()}/{len(g)}")
        gg = x[x.split == sp]
        print(f"    next-day |index return| gated {gg[gg.gated].absret.mean():.2f}% vs ungated {gg[~gg.gated].absret.mean():.2f}%")
