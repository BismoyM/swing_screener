"""pc_check.py -- how far is the lab's 'prior close' (close of the last 5-min bar) from the
official NSE close that the live code uses (Angel quote 'close')?  The daily yfinance cache
is dividend-adjusted, so the official close is reconstructed scale-free as
    official_close ~= 5m 09:15 open * (daily Close / daily Open)   [same session]
Writes pc_official.pkl (date, sym) -> implied official close, for the rerun."""
import os, glob, warnings
import numpy as np, pandas as pd
warnings.simplefilter("ignore")
HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = "/root/Bismoy_new/bismoy/swing_screener/backtest_stockfi/cache_5m"
daily = pd.read_pickle("/root/Bismoy_new/bismoy/swing_screener/ohlcv_cache/ohlcv_450d_1d_2026-11-02.pkl")
rows = []
for f in sorted(glob.glob(os.path.join(CACHE, "*.pkl"))):
    s = os.path.basename(f)[:-4]
    key = "^NSEI" if s == "__NIFTY50__" else s
    if key not in daily:
        continue
    dd = daily[key].copy()
    dd.index = pd.DatetimeIndex(dd.index).tz_localize(None).normalize() if getattr(dd.index, "tz", None) else pd.DatetimeIndex(dd.index).normalize()
    df = pd.read_pickle(f)
    df.index = df.index.tz_convert("Asia/Kolkata").tz_localize(None)
    t = df.index.time
    for d, g in df.groupby(df.index.normalize()):
        if d not in dd.index:
            continue
        o, c = float(dd.at[d, "Open"]), float(dd.at[d, "Close"])
        if not (o > 0 and c > 0):
            continue
        g = g[(g.index.time >= pd.Timestamp("09:15").time()) & (g.index.time <= pd.Timestamp("15:25").time())]
        if g.empty or g.index[0].time() != pd.Timestamp("09:15").time():
            continue
        o5 = float(g["Open"].iloc[0])
        off = o5 * c / o
        last = float(g["Close"].iloc[-1])
        rows.append((d, s, last, off, abs(o5 / o - 1) < 0.002))
r = pd.DataFrame(rows, columns=["date", "sym", "pc_lab", "pc_off", "open_match"])
r.to_pickle(os.path.join(HERE, "pc_official.pkl"))
r["dev_bps"] = 1e4 * (r.pc_lab / r.pc_off - 1)
r["era"] = np.where(r.date >= pd.Timestamp("2026-08-03"), "auction(>=08-03)", "pre-08-03")
st = r[r.sym != "__NIFTY50__"]
print("stock-days:", len(st), " open within 0.2% of daily open:", round(st.open_match.mean(), 3))
print(st.groupby("era")["dev_bps"].describe(percentiles=[.05, .25, .5, .75, .95]).round(1).to_string())
print("abs dev median by era:", st.assign(a=st.dev_bps.abs()).groupby("era")["a"].median().round(1).to_dict())
n = r[r.sym == "__NIFTY50__"]
print("NIFTY:", n.groupby("era")["dev_bps"].describe().round(1).to_string())
