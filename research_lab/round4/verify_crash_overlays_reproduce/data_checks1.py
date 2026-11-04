"""data_checks1.py -- open-price sanity at the actual fills, NIFTY sanity, calendar (weekend/Muhurat rows),
execution fallbacks, and coverage of the Yahoo universe by year."""
import os, sys
sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import numpy as np, pandas as pd
import vdata, vengine as V
D = vdata.load()
c, o, v, nif = D["close"], D["open"], D["volume"], D["nifty"]
idx = c.index
LR = vdata.liq_rank(c, v)
unis = {"pit150": (np.nan_to_num(LR.values, nan=np.inf) <= 150)}
M = V.Mkt(c, o, nif, unis)
# 1. calendar: weekend rows and month-ends that fall on a weekend
wk = idx[idx.dayofweek >= 5]
print("weekend rows kept:", [str(x.date()) for x in wk])
me = idx[M.mlast]
print("month-end signal rows on a weekend:", [str(x.date()) for x in me[me.dayofweek >= 5]])
cov = c.notna().sum(axis=1)
print("lowest-coverage kept rows:", cov.sort_values().head(8).to_dict())
print("coverage at month-end rows (min):", int(cov.iloc[M.mlast].min()), "date", str(idx[M.mlast][np.argmin(cov.iloc[M.mlast].values)].date()))
# 2. open vs previous close / same-day close, all cells and at the fills of the live-like 'none' run
r = V.run(M, "none", "pit150")
lg = r["log"]
pc = c.shift(1)
gap = (o / pc - 1)
oc = (o / c - 1)
print("\nALL cells: share open==prev close (|diff|<1e-6):", float(((o - pc).abs() < 1e-6 * pc).sum().sum() / o.notna().sum().sum()))
for y0, y1 in ((2009, 2012), (2013, 2016), (2017, 2020), (2021, 2026)):
    sl = (idx.year >= y0) & (idx.year <= y1)
    oo, pp, cc = o[sl], pc[sl], c[sl]
    n = oo.notna().sum().sum()
    eq_prev = ((oo - pp).abs() < 1e-6 * pp).sum().sum() / n
    eq_close = ((oo - cc).abs() < 1e-6 * cc).sum().sum() / n
    miss = (cc.notna() & oo.isna()).sum().sum() / cc.notna().sum().sum()
    print(f"  {y0}-{y1}: open==prev close {eq_prev:.3%}, open==same close {eq_close:.3%}, open missing where close present {miss:.3%}")
# at fills
rows = []
held_prev = set()
for _, e in lg.iterrows():
    names = set(e.names.split(";")) if e.names else set()
    x, i = e.x_row, e.sig_row
    for s in (names - held_prev) | (held_prev - names):
        j = np.where(M.cols == s)[0][0]
        rows.append(dict(date=idx[x], sym=s, side="buy" if s in names else "sell", open=o.iat[x, j], close_x=c.iat[x, j],
                         close_sig=c.iat[i, j], val_sig=M.val[i, j], used=M.xopen[x, j]))
    held_prev = names
F = pd.DataFrame(rows)
F["gap"] = F.used / F.val_sig - 1
F["src"] = np.where(F.open.notna(), "open", np.where(F.close_x.notna(), "close_x", "last_close"))
print("\nfills (none, pit150, 2010-2026):", len(F), F.src.value_counts().to_dict())
print("fill gap vs signal close: quantiles", F.gap.quantile([0, .01, .05, .5, .95, .99, 1]).round(4).to_dict())
print("fills with |gap| > 10%:"); print(F[F.gap.abs() > 0.10].to_string())
print("share of fills where open == signal close exactly:", float(((F.open - F.val_sig).abs() < 1e-6 * F.val_sig).mean()))
# 3. NIFTY sanity
nr = nif.pct_change(fill_method=None)
print("\nNIFTY NaN rows after ffill<=3:", int(nif.isna().sum()), "| biggest daily moves:", nr.abs().sort_values(ascending=False).head(6).round(4).to_dict())
raw = pd.read_pickle(vdata.PKL)["nifty"]
miss = idx.difference(raw.index)
print("stock-calendar rows with no raw NIFTY print:", len(miss), [str(x.date()) for x in miss[:15]])
# 4. Yahoo universe coverage by year (names with data / names in pit150 with data)
yrs = {}
for y in (2009, 2010, 2012, 2014, 2016, 2018, 2020, 2022, 2024, 2026):
    sl = idx.year == y
    yrs[y] = int(c[sl].notna().any().sum())
print("\nnames with any price by year:", yrs)
# minimum rank-150 traded value vs that of names: how far down the list does top-150 reach?
for d in ("2010-01-29", "2012-12-31", "2015-12-31", "2018-12-31", "2022-12-30", "2026-10-30"):
    row = LR.loc[d]
    print(d, "names ranked:", int(row.notna().sum()))
