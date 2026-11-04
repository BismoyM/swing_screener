"""
rv_leg_review0.py -- reviewer (ai_assisted: true).  Sensitivity of the clean same-day result to
the RV leg: replace the panel-close 20d RV (PCP-reconstructed spot 2021-23) with a 20d RV from
near-month index FUTURES returns (same contract on both days, as vcc_spot_check.py), and rerun
the reviewer's independent engine (good v>=1, FSP settle, same-day).  Also counts, by split,
the original entries whose VRP falls below 5 pts with futures RV.  Read-only; stdout only.
"""
import os
import sys
import glob
import math

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import numpy as np                      # noqa: E402
import pandas as pd                     # noqa: E402
import indep_engine_review0 as IE       # noqa: E402

P = os.path.expanduser("~/gamma_lab_data/parquet")
fut = pd.concat([pd.read_parquet(f, columns=["trade_date", "symbol", "expiry", "settle"])
                 for f in sorted(glob.glob(os.path.join(P, "futures", "*.parquet")))], ignore_index=True)
fut["d"] = fut.trade_date.astype(str).str[:10]
fut["e"] = fut.expiry.astype(str).str[:10]

for sym in ("BANKNIFTY", "NIFTY"):
    B = IE.Book(sym)
    f = fut[(fut.symbol == sym) & (fut.e > fut.d)]
    piv = f.pivot_table(index="d", columns="e", values="settle", aggfunc="first").sort_index()
    ds = [d for d in sorted(B.spot) if d in piv.index]
    r = {}
    for i in range(1, len(ds)):
        d0, d1 = ds[i - 1], ds[i]
        ex = [e for e in piv.columns if e > d1 and np.isfinite(piv.at[d0, e]) and np.isfinite(piv.at[d1, e])]
        if ex:
            e = min(ex)
            r[d1] = math.log(piv.at[d1, e] / piv.at[d0, e])
    rs = pd.Series(r).sort_index()
    rvf = (rs.rolling(20).std() * math.sqrt(252)).to_dict()
    base = {sp: IE.run(B, sp, mode="good", settle="fsp", minv=1) for sp in ("IS", "OOS")}
    orig = {sp: IE.run(B, sp) for sp in ("IS", "OOS")}
    rv_panel = B.rv
    B.rv = rvf
    alt = {sp: IE.run(B, sp, mode="good", settle="fsp", minv=1) for sp in ("IS", "OOS")}
    B.rv = rv_panel
    print(f"\n===== {sym}")
    for sp in ("IS", "OOS"):
        o = orig[sp]
        flips = sum(1 for d, v in zip(o.signal, o.vrp)
                    if np.isfinite(rvf.get(d, np.nan)) and (v + rv_panel[d] - rvf[d]) < 0.05)
        print(f"  {sp}: original entries {len(o)}, VRP<5 with futures RV: {flips}")
        print(f"  {sp}: clean/FSP same-day, panel RV : n={len(base[sp])} PF={IE.pf(base[sp])} net={int(base[sp].net.sum()):,}")
        print(f"  {sp}: clean/FSP same-day, futures RV: n={len(alt[sp])} PF={IE.pf(alt[sp])} net={int(alt[sp].net.sum()):,}")
