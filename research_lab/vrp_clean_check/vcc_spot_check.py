"""
vcc_spot_check.py -- is the gate's RV leg contaminated?  For 2021-23 the underlying_panel
close is a put-call-parity RECONSTRUCTION from option settles (close_source='pcp'), so a bad
option print could in principle also corrupt spot -> 20d RV -> the VRP gate.

ai_assisted: true

Check: compare daily log-returns of the panel close with daily log-returns of the
near-month index future (same contract on both days; settle = last-30-min VWAP, an
independent exchange print).  Report the return-difference distribution, the days where
they disagree by > 0.5%, and the 20d RV computed both ways on the original's entry days.
Run: HOME=/root/Bismoy_new/bismoy <venv python> -B vcc_spot_check.py > vcc_spot_check.out
"""
import os
import glob
import math

import numpy as np
import pandas as pd

P = os.path.expanduser("~/gamma_lab_data/parquet")
HERE = os.path.dirname(os.path.abspath(__file__))
pd.set_option("display.width", 220)

fut = []
for f in sorted(glob.glob(os.path.join(P, "futures", "*.parquet"))):
    x = pd.read_parquet(f, columns=["trade_date", "symbol", "expiry", "settle", "close"])
    x = x[x.symbol.isin(["NIFTY", "BANKNIFTY"])]
    fut.append(x)
fut = pd.concat(fut, ignore_index=True)
fut["d"] = fut.trade_date.astype(str).str[:10]
fut["e"] = fut.expiry.astype(str).str[:10]
u = pd.read_parquet(os.path.join(P, "underlying_panel.parquet"), columns=["trade_date", "symbol", "close", "close_source"])
u["d"] = u.trade_date.astype(str).str[:10]

for sym in ("BANKNIFTY", "NIFTY"):
    s = u[u.symbol == sym].drop_duplicates("d").set_index("d").sort_index()
    f = fut[(fut.symbol == sym) & (fut.e > fut.d)]
    piv = f.pivot_table(index="d", columns="e", values="settle", aggfunc="first").sort_index()
    dates = [d for d in s.index if d in piv.index]
    rows = []
    for i in range(1, len(dates)):
        d0, d1 = dates[i - 1], dates[i]
        # nearest contract alive on both days
        ex = [e for e in piv.columns if e > d1 and np.isfinite(piv.at[d0, e]) and np.isfinite(piv.at[d1, e])]
        if not ex:
            continue
        e = min(ex)
        rf = math.log(piv.at[d1, e] / piv.at[d0, e])
        rs = math.log(s.at[d1, "close"] / s.at[d0, "close"])
        rows.append(dict(d=d1, src=s.at[d1, "close_source"], r_spot=rs, r_fut=rf, diff=100 * (rs - rf)))
    r = pd.DataFrame(rows).set_index("d")
    r["yr"] = r.index.str[:4]
    print(f"\n===== {sym}: panel-close return minus near-future return (pct pts)")
    print(r.groupby("yr")["diff"].describe(percentiles=[.01, .5, .99]).round(3).to_string())
    big = r[r["diff"].abs() > 0.5]
    print(f"  days with |diff| > 0.5%: {len(big)}  (IS pcp: {(big.src == 'pcp').sum()}, OOS published: {(big.src == 'published').sum()})")
    if len(big):
        print(big.round(4).to_string())
    rv_s = r["r_spot"].rolling(20).std() * math.sqrt(252)
    rv_f = r["r_fut"].rolling(20).std() * math.sqrt(252)
    dd = (100 * (rv_s - rv_f)).dropna()
    dd_y = dd.groupby(dd.index.str[:4]).describe(percentiles=[.05, .5, .95]).round(2)
    print("  20d RV(panel) - RV(future), vol pts, by year:")
    print(dd_y.to_string())
    aud = os.path.join(HERE, f"badprint_audit_{sym}.csv")
    if os.path.exists(aud):
        a = pd.read_csv(aud)
        x = dd.reindex(a.entry_date)
        print(f"  on the {len(a)} original entry days: RV(panel)-RV(future) mean {x.mean():.2f}, "
              f"min {x.min():.2f}, max {x.max():.2f} vol pts; entries whose VRP would fall below 5 pts "
              f"with futures-based RV: {int(((a.vrp_orig - x.reindex(a.entry_date).values / 100 * -1) < 0.05).sum())}")
