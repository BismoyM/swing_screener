"""data_checks4.py -- F&O panel data: synthetic opens vs Yahoo on execution name-days (buys vs sells), panel
membership over time, pcp-close noise vs Yahoo, and rerun of panel schedules with Yahoo-gap-based opens."""
import os, sys, pickle
import numpy as np, pandas as pd
sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import vlib as V
RENAME = {"AMARAJABAT": "ARE&M", "CADILAHC": "ZYDUSLIFE", "GMRINFRA": "GMRAIRPORT", "IBULHSGFIN": "SAMMAANCAP",
          "L&TFH": "LTF", "LTI": "LTM", "LTIM": "LTM", "MCDOWELL-N": "UNITDSPR", "MOTHERSUMI": "MOTHERSON",
          "PVR": "PVRINOX", "SRTRANSFIN": "SHRIRAMFIN", "TATAMOTORS": "TMPV", "ZOMATO": "ETERNAL"}   # ticker renames (data facts)
Y = V.load_yahoo()
PC, PO, ev, rawC, rawO = V.load_panel()
pidx = PC.index
print("panel names with a price, by Jan of year:", {y: int(PC[PC.index.year == y].iloc[0].notna().sum()) for y in range(2021, 2027)})
print("panel dates not in Yahoo calendar:", [str(d.date()) for d in pidx.difference(Y["close"].index)][:20])
yC = Y["close"].reindex(pidx); yO = Y["open"].reindex(pidx)
def ycol(s):
    t = RENAME.get(s, s)
    return t if t in yC.columns else None
# close-to-close return agreement by year (noise of pcp closes)
agree = []
for s in PC.columns:
    t = ycol(s)
    if t is None:
        continue
    pr = PC[s].pct_change(fill_method=None); yr_ = yC[t].pct_change(fill_method=None)
    d = (pr - yr_).dropna()
    agree.append(d)
A = pd.concat(agree)
print("|panel - yahoo| daily close return, median by year (bp):", (1e4 * A.abs().groupby(A.index.year).median()).round(1).to_dict())
print("   90th pct by year (bp):", (1e4 * A.abs().groupby(A.index.year).quantile(0.9)).round(0).to_dict())
# execution name-days of the panel runs
R = pickle.load(open(os.path.join(HERE, "v_eq.pkl"), "rb"))
rows = []
for (u, c, s), log in R["FL"].items():
    if u != "fo_panel":
        continue
    prev = set()
    for d, x, names in log:
        cur = set(names)
        for nm in cur ^ prev:
            rows.append((s, pidx[x], nm, "BUY" if nm in cur else "SELL"))
        prev = cur
X = pd.DataFrame(rows, columns=["sched", "date", "sym", "side"])
X = X[(X.date > "2022-02-28") & (X.date <= "2026-08-31")]
res = []
for _, e in X.iterrows():
    t = ycol(e.sym)
    if t is None:
        continue
    po, pc_ = PO.at[e.date, e.sym], PC.at[e.date, e.sym]
    yo, yc = yO.at[e.date, t], yC.at[e.date, t]
    if not all(np.isfinite([po, pc_, yo, yc])):
        continue
    res.append((e.side, e.date.year, np.log(po / pc_) - np.log(yo / yc)))
Rz = pd.DataFrame(res, columns=["side", "year", "d"])
print("\nexecution name-days (panel runs, all 22 schedules): log(panel open/close) - log(yahoo open/close), bp")
print((1e4 * Rz.groupby(["side"]).d.agg(["count", "mean", "median"])).round(1).to_string())
print((1e4 * Rz.groupby(["year", "side"]).d.agg(["mean", "median"])).round(1).unstack().to_string())
print("-> a buy executed at an open that is X bp lower than Yahoo's (relative to the close) earns X bp; sells the opposite.")
