"""spot_check.py -- independent re-derivation of one day's picks/fills straight from raw pickles."""
import os, glob, numpy as np, pandas as pd, warnings
from datetime import time as T
def at(df, hh, mm):
    return df[df.index.time == T(hh, mm)]
warnings.simplefilter("ignore")
CACHE = "/root/Bismoy_new/bismoy/swing_screener/backtest_stockfi/cache_5m"
DAY, PREV = pd.Timestamp("2026-05-29").date(), pd.Timestamp("2026-05-28").date()
def ist(df):
    df = df.copy(); df.index = df.index.tz_convert("Asia/Kolkata"); return df
n = ist(pd.read_pickle(os.path.join(CACHE, "__NIFTY50__.pkl")))
PREV = max(x for x in set(n.index.date) if x < DAY); print("prev session:", PREV)
nd = n[n.index.date == DAY]; npv = n[n.index.date == PREV]
n_ret = at(nd, 10, 10)["Close"].iloc[0] / npv["Close"].iloc[-1] - 1
rows = []
for f in glob.glob(os.path.join(CACHE, "*.pkl")):
    s = os.path.basename(f)[:-4]
    if s == "__NIFTY50__": continue
    d = ist(pd.read_pickle(f))
    d = d[(d.index.hour * 60 + d.index.minute >= 555) & (d.index.hour * 60 + d.index.minute <= 925)]
    today = d[d.index.date == DAY]; prev = d[d.index.date == PREV]
    past_days = sorted(set(d.index.date[d.index.date < DAY]))[-10:]
    hist = d[np.isin(d.index.date, past_days)]
    if today.empty or prev.empty: continue
    dec = at(today, 10, 10); ent = at(today, 10, 15); sq = at(today, 15, 10)
    if dec.empty or ent.empty: continue
    pc = prev["Close"].iloc[-1]
    med_to = np.median(hist["Close"] * hist["Volume"])
    r_pc = dec["Close"].iloc[0] / pc - 1
    if pc > 100 and med_to >= 50e5 and r_pc < 0.18 and abs(today["Open"].iloc[0] / pc - 1) < 0.2 and dec["High"].iloc[0] > dec["Low"].iloc[0]:
        rows.append((s, r_pc - n_ret, ent["Open"].iloc[0], sq["Close"].iloc[0] if not sq.empty else np.nan))
r = pd.DataFrame(rows, columns=["sym", "rel_pc", "entry_open_1015", "close_1510"]).sort_values("rel_pc", ascending=False)
print("NIFTY ret vs pc at 10:15:", round(n_ret, 4)); print(r.head(5).to_string(index=False))
