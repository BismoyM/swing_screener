"""pc_check2.py -- robust official-close reconstruction: per-stock yfinance adjustment factor =
rolling (centred, 9-session) median of 5m 09:15 open / daily open; official = daily Close * factor.
Validated where the lab's prior close should BE the official close (closing-auction print at 15:25,
2026-08-03 onward). Then reruns the chosen config with prior close = reconstructed official close."""
import os, sys, glob, warnings
from datetime import time as T
import numpy as np, pandas as pd
warnings.simplefilter("ignore")
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
from rederive import build, pick, simulate, metrics, split, day_groups
daily = pd.read_pickle("/root/Bismoy_new/bismoy/swing_screener/ohlcv_cache/ohlcv_450d_1d_2026-11-02.pkl")
nifty, stocks, cal = build()
allst = dict(stocks); allst["__NIFTY50__"] = nifty
rows = []
for s, df in allst.items():
    key = "^NSEI" if s == "__NIFTY50__" else s
    if key not in daily:
        continue
    dd = daily[key].copy(); dd.index = pd.DatetimeIndex(dd.index).normalize()
    g = {d: x for d, x in df.groupby(df.index.normalize())}
    recs = []
    for d, x in g.items():
        if d not in dd.index or x.index[0].time() != T(9, 15):
            continue
        o, c = float(dd.at[d, "Open"]), float(dd.at[d, "Close"])
        if o > 0 and c > 0:
            recs.append((d, float(x["Open"].iloc[0]) / o, c, float(x["Close"].iloc[-1]), x.index[-1].time() == T(15, 25)))
    if not recs:
        continue
    r = pd.DataFrame(recs, columns=["date", "ratio", "dclose", "pc_lab", "has1525"]).sort_values("date")
    r["factor"] = r["ratio"].rolling(9, center=True, min_periods=3).median()
    r["pc_off"] = r.dclose * r.factor
    r["sym"] = s
    rows.append(r)
R = pd.concat(rows)
R["dev_bps"] = 1e4 * (R.pc_lab / R.pc_off - 1)
st = R[R.sym != "__NIFTY50__"]
au = st[(st.date >= pd.Timestamp("2026-08-03")) & st.has1525]
pre = st[st.date < pd.Timestamp("2026-08-03")]
print("validation, auction era with 15:25 print (should be ~0): |dev| median %.1f bps, 90th pct %.1f bps, n=%d"
      % (au.dev_bps.abs().median(), au.dev_bps.abs().quantile(.9), len(au)))
print("pre-08-03 (lab uses last trade, live uses official close): |dev| median %.1f bps, 90th pct %.1f, n=%d"
      % (pre.dev_bps.abs().median(), pre.dev_bps.abs().quantile(.9), len(pre)))
R[["date", "sym", "pc_lab", "pc_off"]].to_pickle(os.path.join(HERE, "pc_official2.pkl"))
# rerun with prior close = reconstructed official close (stocks and NIFTY)
feat = pd.read_pickle(os.path.join(HERE, "feat_base.pkl"))
prev = {cal[i]: cal[i - 1] for i in range(1, len(cal))}
pm = {(d, s): v for d, s, v in zip(R.date, R.sym, R.pc_off)}
nl = {d: float(x["Close"].iloc[-1]) for d, x in day_groups(nifty).items()}
f2 = feat.copy(); f2["prev"] = f2.date.map(prev)
off = np.array([pm.get((p, s), np.nan) for p, s in zip(f2.prev, f2.sym)])
npo = np.array([pm.get((p, "__NIFTY50__"), np.nan) for p in f2.prev]); npl = f2.prev.map(nl).values
print("coverage:", round(np.isfinite(off).mean(), 3))
f2["pc"] = np.where(np.isfinite(off), off, f2.pc)
f2["n_ret"] = (1 + f2.n_ret) * npl / np.where(np.isfinite(npo), npo, npl) - 1
p0, p2 = pick(feat), pick(f2)
print("picks shared with base:", len(p0.merge(p2, on=["date", "sym"])), "/", len(p0))
tr = simulate(p2, stocks)
for nm, t in zip(("IS", "OOS"), split(tr)):
    print("prior close = official close (robust reconstruction)", nm, metrics(t))
# same but only switch the pre-auction era (after 08-03 the lab's pc already is the official close)
f3 = f2.copy(); post = f3.date > pd.Timestamp("2026-08-03")
f3.loc[post, ["pc", "n_ret"]] = feat.loc[post, ["pc", "n_ret"]]
tr3 = simulate(pick(f3), stocks)
for nm, t in zip(("IS", "OOS"), split(tr3)):
    print("official close pre-08-03 only", nm, metrics(t))
