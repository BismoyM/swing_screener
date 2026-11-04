"""explore_gate.py -- IS-only distribution of the VRP gate variable at decision days.
ai_assisted: true"""
import os, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np, pandas as pd
import putwrite_lib as L

t0 = time.time()
for sym in ["NIFTY", "BANKNIFTY"]:
    b = L.Book(sym)
    print(f"{sym}: load {time.time()-t0:.1f}s dates {b.dates[0]}..{b.dates[-1]} n={len(b.dates)} "
          f"expiries={len(b.expiries_all)} monthly={len(b.expiries_monthly)} "
          f"fsp={len(b.fsp)} fsp_nonunique={b.fsp_nonunique} missing_expiry_days={b.missing_expiry_days[:5]}")
    for cyc in (["W", "M"] if sym == "NIFTY" else ["W", "M"]):
        exp_list = b.expiries_all if cyc == "W" else b.expiries_monthly
        mind = 2 if cyc == "W" else 14
        rows = []
        for t in exp_list:
            if t > L.IS_RANGE[1]:
                break
            x = b.next_day(t)
            c = [e for e in exp_list if e > x and L.dte(x, e) >= mind]
            if not c:
                continue
            e = c[0]
            iv = b.atm_iv(t, e)
            rv = b.rv20.get(t, np.nan)
            rows.append((t, e, L.dte(x, e), iv, rv))
        df = pd.DataFrame(rows, columns=["t", "e", "dte", "iv", "rv"])
        df["vrp"] = df["iv"] - df["rv"]
        q = df["vrp"].quantile([.1, .25, .5, .75, .9]).round(4).to_dict()
        print(f"  {sym}-{cyc} IS decisions={len(df)} dte_med={df.dte.median()} iv_med={df.iv.median():.3f} "
              f"rv_med={df.rv.median():.3f} iv_none={df.iv.isna().sum()} vrp quantiles={q} "
              f"frac>=0:{(df.vrp>=0).mean():.2f} >=0.02:{(df.vrp>=0.02).mean():.2f} "
              f">=0.03:{(df.vrp>=0.03).mean():.2f} >=0.05:{(df.vrp>=0.05).mean():.2f}")
print(f"done {time.time()-t0:.1f}s")
