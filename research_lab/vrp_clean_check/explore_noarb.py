"""explore_noarb.py -- EXPLORATORY ONLY: calibrate no-arbitrage tolerances on the raw chain.
ai_assisted: true

For near-expiry chains (DTE 2-8) measure, by liquidity bucket:
  * PCP-implied spot deviation |C - P + K*exp(-rT)| / S - 1
  * monotonicity / vertical-spread / butterfly (convexity) residuals between ADJACENT strikes
so that the no-arb tolerance in vcc_lib.py flags real bad prints, not 30-minute-VWAP
asynchrony between strikes.
Run: HOME=/root/Bismoy_new/bismoy <venv python> explore_noarb.py
"""
import os
import sys
import math
from datetime import date

import numpy as np
import pandas as pd

P = os.path.expanduser("~/gamma_lab_data/parquet")
RATE = 0.065
pd.set_option("display.width", 220)


def iso(x):
    return str(x)[:10]


for sym in ("BANKNIFTY", "NIFTY"):
    df = pd.read_parquet(os.path.join(P, "by_symbol", f"{sym}.parquet"),
                         columns=["trade_date", "expiry", "strike", "option_type", "settle",
                                  "volume_lots", "oi_shares"])
    df = df[df.option_type.isin(["CE", "PE"])].copy()
    df["d"] = df.trade_date.astype(str).str[:10]
    df["e"] = df.expiry.astype(str).str[:10]
    df["oi_shares"] = df.oi_shares.fillna(0)
    df = df[(df.settle > 0) & (df.oi_shares > 0) & (df.d < df.e)]
    df["dte"] = (pd.to_datetime(df.e) - pd.to_datetime(df.d)).dt.days
    df = df[(df.dte >= 2) & (df.dte <= 8)]
    u = pd.read_parquet(os.path.join(P, "underlying_panel.parquet"), columns=["trade_date", "symbol", "close"])
    u = u[u.symbol == sym]
    spot = dict(zip(u.trade_date.astype(str).str[:10], u.close.astype(float)))
    df["S"] = df.d.map(spot)
    df = df[df.S.notna()]
    df["T"] = df.dte.clip(lower=1) / 365.0
    df["disc"] = np.exp(-RATE * df["T"])

    # ---- PCP deviation by min(volume CE, PE)
    ce = df[df.option_type == "CE"].set_index(["d", "e", "strike"])
    pe = df[df.option_type == "PE"].set_index(["d", "e", "strike"])
    j = ce[["settle", "volume_lots", "S", "disc"]].join(pe[["settle", "volume_lots"]], rsuffix="_p", how="inner")
    j = j.reset_index()
    j["simp"] = j.settle - j.settle_p + j.strike * j.disc
    j["dev"] = 100 * (j.simp / j.S - 1)
    j["mny"] = 100 * (j.strike / j.S - 1)
    j["vmin"] = np.minimum(j.volume_lots, j.volume_lots_p)
    near = j[j.mny.abs() <= 3]
    near["vb"] = pd.cut(near.vmin, [-1, 0, 10, 100, 1000, 1e12], labels=["0", "1-10", "11-100", "101-1k", ">1k"])
    print(f"\n===== {sym}: PCP deviation (% of spot) for strikes within 3% of spot, by min(vol CE,PE)")
    print(near.groupby("vb").dev.describe(percentiles=[.01, .05, .5, .95, .99]).round(3))
    print(" share |dev|>1%:", near.groupby("vb").dev.apply(lambda s: round(100 * (s.abs() > 1).mean(), 2)).to_dict())
    print(" yearly share |dev|>1% (within 3%):", near.groupby(near.d.str[:4]).dev.apply(lambda s: round(100 * (s.abs() > 1).mean(), 2)).to_dict())

    # ---- adjacent-strike residuals (per d,e,type)
    rows = []
    for (d, e, ot), g in df.groupby(["d", "e", "option_type"], sort=False):
        g = g.sort_values("strike")
        K = g.strike.to_numpy(); C = g.settle.to_numpy(); V = g.volume_lots.to_numpy()
        S = g.S.iloc[0]; disc = g.disc.iloc[0]
        if len(K) < 3:
            continue
        sgn = 1.0 if ot == "CE" else -1.0
        dK = np.diff(K)
        dC = np.diff(C)
        # monotonic: calls non-increasing -> dC <= 0 ; puts non-decreasing -> dC >= 0
        mono = sgn * dC                       # >0 is a violation
        slope = -sgn * dC - dK * disc         # >0 is a violation
        w = (K[2:] - K[1:-1]) / (K[2:] - K[:-2])
        conv = C[1:-1] - (w * C[:-2] + (1 - w) * C[2:])   # >0 violation
        mny = (K[1:-1] / S - 1) * 100
        for i in range(len(conv)):
            rows.append((ot, mny[i], C[1 + i], V[1 + i], min(V[i], V[i + 1], V[i + 2]), conv[i],
                         max(mono[i], mono[i + 1]), max(slope[i], slope[i + 1])))
    r = pd.DataFrame(rows, columns=["ot", "mny", "px", "vol", "vmin3", "conv", "mono", "slope"])
    r = r[r.mny.abs() <= 6]
    r["vb"] = pd.cut(r.vmin3, [-1, 0, 10, 100, 1000, 1e12], labels=["0", "1-10", "11-100", "101-1k", ">1k"])
    r["conv_rel"] = r.conv / r.px
    print(f"\n===== {sym}: butterfly residual (pts; >0 = convexity violation), strikes within 6% of spot")
    print(r.groupby("vb").conv.describe(percentiles=[.5, .9, .99, .999]).round(2))
    for tol_abs, tol_rel in ((0.10, 0.0), (0.5, 0.01), (1.0, 0.02), (2.0, 0.03), (1.0, 0.05), (2.0, 0.05)):
        f = r.conv > (tol_abs + tol_rel * r.px)
        print(f"  conv viol share at tol={tol_abs}+{tol_rel}*px:",
              r.assign(f=f).groupby("vb").f.mean().mul(100).round(2).to_dict())
    for tol_abs, tol_rel in ((0.10, 0.0), (0.5, 0.01), (1.0, 0.02), (1.0, 0.05), (2.0, 0.05)):
        f = (r.mono > (tol_abs + tol_rel * r.px)) | (r.slope > (tol_abs + tol_rel * r.px))
        print(f"  mono/slope viol share at tol={tol_abs}+{tol_rel}*px:",
              r.assign(f=f).groupby("vb").f.mean().mul(100).round(2).to_dict())
