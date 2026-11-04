"""Quick data-quality probe for the gap-reversal study (read-only on cache)."""
import glob, os
import numpy as np, pandas as pd
from datetime import time as dtime

CACHE = "/root/Bismoy_new/bismoy/swing_screener/backtest_stockfi/cache_5m"
files = sorted(f for f in glob.glob(os.path.join(CACHE, "*.pkl")) if not f.endswith("__NIFTY50__.pkl"))
print("files", len(files))
gaps = []
lastbar_jumps = []
bars_per_day = []
for f in files[::10]:
    d = pd.read_pickle(f)
    idx = d.index.tz_convert("Asia/Kolkata")
    d = d.copy(); d["date"] = idx.date; d["t"] = idx.time
    d = d[(d["t"] >= dtime(9, 15)) & (d["t"] <= dtime(15, 30))]
    g = d.groupby("date")
    first = g.first(); last = g.last()
    bars_per_day.extend(g.size().tolist())
    pc = last["Close"].shift(1)
    gp = first["Open"] / pc - 1
    gaps.extend(gp.dropna().tolist())
    # jump of last bar vs previous bar close (within day)
    for dt, dd in g:
        if len(dd) < 3: continue
        j = dd["Open"].iloc[-1] / dd["Close"].iloc[-2] - 1
        lastbar_jumps.append((os.path.basename(f)[:-4], dt, dd["t"].iloc[-1], j))
gaps = np.array(gaps)
print("gap obs", len(gaps))
for x in [0.01, 0.015, 0.025, 0.04, 0.08, 0.12, 0.2]:
    print(f"gap <= -{x:.3f}: {np.mean(gaps <= -x)*100:.2f}%  n={np.sum(gaps <= -x)}")
print("bars/day distribution", pd.Series(bars_per_day).describe())
lj = pd.DataFrame(lastbar_jumps, columns=["sym", "date", "t", "jump"])
print("last-bar |jump|>1%:", (lj["jump"].abs() > 0.01).mean(), (lj["jump"].abs() > 0.01).sum())
print(lj[lj["jump"].abs() > 0.01].head(20))
print(lj["t"].value_counts().head())
