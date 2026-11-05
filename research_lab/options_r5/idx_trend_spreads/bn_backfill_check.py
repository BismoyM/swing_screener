"""
bn_backfill_check.py -- validates the BANKNIFTY 2019-06..2020-12 back-fill used for the trend
states (no option prices, no P&L).

ai_assisted: true

The local BANKNIFTY series starts 2021-01-01, so a 200-DMA would only exist from ~2021-10.
its_lib back-fills 2019-06..2020-12 with a 13-bank basket (Yahoo closes, NNLS weights fitted on
2021 daily log returns of the panel close).  This script checks the basket OUT of the fit window
(2022-01..2023-06; after 2023-07 the HDFC merger changes index weights, so it is reported
separately): daily-return correlation / tracking error, and how often the trend states computed
on a basket-only level series agree with the states computed on the real panel series.
Also prints the NIFTY official-close vs panel agreement of the states (2021-23, where the panel
is a put-call-parity reconstruction) as a yardstick for 'reconstruction noise'.
"""
import math

import numpy as np
import pandas as pd

import its_lib as L

mkt = L.Market()
w = mkt.bn_weights
print("BANKNIFTY basket weights (NNLS on 2021 daily log returns), sum = %.3f" % w.sum())
print(w.round(4).to_string())

y = pd.read_pickle(L.YAHOO)
bank_px = y["close"][L.BANKS].copy()
bank_px.index = pd.to_datetime(bank_px.index).strftime("%Y-%m-%d")
panel = pd.Series(mkt.D["BANKNIFTY"].spot, dtype=float).sort_index()
cal = mkt.cal
px = bank_px.sort_index().reindex(cal).ffill(limit=3)
rs = np.log(px / px.shift(1))
syn = pd.Series(rs.fillna(0.0).to_numpy(float) @ w.to_numpy(float), index=cal)
pb = panel.reindex(cal)
rb = np.log(pb / pb.shift(1))

for lab, a, b in (("fit 2021", "2021-01-01", "2021-12-31"),
                  ("out 2022-01..2023-06", "2022-01-01", "2023-06-30"),
                  ("out 2023-07..2023-12 (HDFC merger)", "2023-07-01", "2023-12-31"),
                  ("out 2024-01..2026-09", "2024-01-01", "2026-09-18")):
    m = (rb.index >= a) & (rb.index <= b) & np.isfinite(rb.values) & np.isfinite(syn.values)
    x, z = syn[m], rb[m]
    print(f"{lab:38s} n={m.sum():4d}  corr={np.corrcoef(x, z)[0, 1]:.4f}  "
          f"tracking sd={np.std(x - z) * 100:.3f}%/day  beta={np.polyfit(z, x, 1)[0]:.3f}")

# basket-only level series, chained to the panel on 2021-01-01, over the whole calendar
first = panel.index[0]
lvl = pd.Series(np.exp(syn.cumsum()), index=cal)
lvl = lvl / lvl[first] * panel.iloc[0]
f_basket = L.features(lvl)
f_real = mkt.feat["BANKNIFTY"]
for lab, a, b in (("2022-01..2023-06", "2022-01-01", "2023-06-30"),
                  ("2023-07..2023-12", "2023-07-01", "2023-12-31"),
                  ("2024-01..2026-09", "2024-01-01", "2026-09-18")):
    idx = [d for d in f_real.index if a <= d <= b and d in f_basket.index]
    msg = []
    for k in ("T200", "S50", "BOTH"):
        agree = (f_real.loc[idx, k] == f_basket.loc[idx, k]).mean()
        msg.append(f"{k} {agree * 100:.1f}%")
    print(f"basket-only vs real states agreement {lab}: " + ", ".join(msg))

# how much of the 2021 BANKNIFTY 200-DMA window is back-filled
f = mkt.feat["BANKNIFTY"]
for d in ("2021-01-01", "2021-04-01", "2021-07-01", "2021-10-01"):
    i = list(f.index).index(d) if d in f.index else None
    if i is None:
        continue
    win = f.index[i - 199:i + 1]
    share = np.mean([x < first for x in win])
    print(f"{d}: share of the 200-session window that is back-filled = {share:.2f}")

# yardstick: NIFTY official close vs panel (PCP reconstruction 2021-23) state agreement
pn = pd.Series(mkt.D["NIFTY"].spot, dtype=float).sort_index()
ny = mkt.tclose["NIFTY"]
mix = pd.concat([ny[ny.index < pn.index[0]], pn]).sort_index()
f_off = mkt.feat["NIFTY"]
f_pan = L.features(mix)
idx = [d for d in f_off.index if "2021-01-01" <= d <= "2023-12-31" and d in f_pan.index]
print("NIFTY official vs panel-close states 2021-23: " + ", ".join(
    f"{k} {(f_off.loc[idx, k] == f_pan.loc[idx, k]).mean() * 100:.1f}%" for k in ("T200", "S50", "BOTH")))

# state shares by year (structural, no outcomes)
for s in L.SYMS:
    f = mkt.feat[s]
    f = f[(f.index >= "2021-01-01") & (f.index <= "2026-09-18")]
    g = f.groupby(f.index.str[:4])
    tab = pd.DataFrame({k + "_up": g[k].apply(lambda v: (v == 1).mean()) for k in ("T200", "S50", "BOTH")})
    for k in ("T200", "S50", "BOTH"):
        tab[k + "_dn"] = g[k].apply(lambda v: (v == -1).mean())
    print(f"\n{s}: share of sessions by trend state and year")
    print(tab.round(2).to_string())
    flips = {k: int((f[k].diff().fillna(0) != 0).sum()) for k in ("T200", "S50", "BOTH")}
    print(f"{s}: state changes 2021-01..2026-09: {flips}")
