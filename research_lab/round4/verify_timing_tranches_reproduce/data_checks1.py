"""data_checks1.py -- Yahoo open quality by year, universe breadth by year, PIT rank timing."""
import os, sys
import numpy as np, pandas as pd
sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import vlib as V
Y = V.load_yahoo()
C, O, H, L, Vo = Y["close"], Y["open"], Y["high"], Y["low"], Y["volume"]
yr = C.index.year
pc = C.ffill(limit=3).shift(1)
ok = O.notna() & C.notna()
stats = pd.DataFrame({
    "cells": ok.groupby(yr).sum().sum(axis=1),
    "open==prevclose%": ((O == pc) & ok).groupby(yr).sum().sum(axis=1),
    "open==close%": ((O == C) & ok).groupby(yr).sum().sum(axis=1),
    "open==high==low%": ((O == H) & (O == L) & ok).groupby(yr).sum().sum(axis=1),
    "open<low or >high%": (((O < L * (1 - 1e-6)) | (O > H * (1 + 1e-6))) & ok).groupby(yr).sum().sum(axis=1),
    "|open/close-1|>15%": (((O / C - 1).abs() > 0.15) & ok).groupby(yr).sum().sum(axis=1),
})
for c in stats.columns[1:]:
    if c.endswith("%"):
        stats[c] = (100 * stats[c] / stats["cells"]).round(3)
print(stats.to_string())
# overnight gap distribution: open/prevclose
g = np.log(O / pc).where(ok)
print("\nmedian |log(open/prevclose)| by year (bp):", (1e4 * g.abs().groupby(yr).median().median(axis=1)).round(1).to_dict())
# universe breadth
LR = V.liq_rank(C, Vo)
nvalid = LR.notna().sum(axis=1)
px = C.ffill(limit=3)
cnt = px.notna().rolling(253).sum()
elig = (cnt >= 0.95 * 253) & px.notna()
print("\nby year (Jan-end sample): names with a close | names with a liquidity rank | eligible (95% of 253) | eligible & top150 | eligible & top100")
for y in range(2010, 2027):
    d = C.index[(C.index.year == y)][0:25][-1]
    print(y, int(C.loc[d].notna().sum()), int(nvalid.loc[d]), int(elig.loc[d].sum()), int((elig.loc[d] & (LR.loc[d] <= 150)).sum()), int((elig.loc[d] & (LR.loc[d] <= 100)).sum()))
# names in raw file with no data before 2015 etc.
first = C.apply(lambda s: s.first_valid_index())
print("\nfirst valid close: before 2010", int((first < "2010-01-01").sum()), "| 2010-14", int(((first >= "2010-01-01") & (first < "2015-01-01")).sum()),
      "| 2015-19", int(((first >= "2015-01-01") & (first < "2020-01-01")).sum()), "| 2020+", int((first >= "2020-01-01").sum()))
last = C.apply(lambda s: s.last_valid_index())
print("names whose last valid close is before 2026-10-01:", sorted([(c, str(d.date())) for c, d in last.items() if d < pd.Timestamp("2026-10-01")]))
print("missing from Yahoo download:", Y["raw"]["missing"])
