"""pclose_verify_timing.py -- where do Angel and Yahoo prior closes disagree? Read-only."""
import glob, os, numpy as np, pandas as pd
CACHE = "/root/Bismoy_new/bismoy/swing_screener/backtest_stockfi/cache_5m/"
Y = pd.read_pickle("/root/Bismoy_new/bismoy/swing_screener/research_lab/intraday_early_strength/fresh_oos/yahoo_5m.pkl")
def sess(df):
    t = df.index.hour * 60 + df.index.minute
    df = df[(t >= 555) & (t <= 925) & (df.index.minute % 5 == 0)]
    return df[~df.index.duplicated(keep="last")]
def angel(s):
    df = pd.read_pickle(CACHE + s + ".pkl").copy()
    df.index = df.index.tz_convert("Asia/Kolkata").tz_localize(None)
    return sess(df)
syms = sorted(os.path.basename(p)[:-4] for p in glob.glob(CACHE + "*.pkl") if not os.path.basename(p).startswith("__"))
rows = []
miss_a = {m: 0 for m in ("15:10", "15:15", "15:20", "15:25")}; miss_y = dict(miss_a); tot = 0
for s in syms:
    if s not in Y: continue
    A = angel(s); A = A[(A.index >= "2026-08-07") & (A.index < "2026-09-18")]
    B = sess(Y[s]); B = B[(B.index >= "2026-08-07") & (B.index < "2026-09-18")]
    for d, a in A.groupby(A.index.normalize()):
        b = B[B.index.normalize() == d]
        if len(b) == 0: continue
        tot += 1
        for m in miss_a:
            ts = d + pd.Timedelta(m + ":00")
            miss_a[m] += ts not in a.index; miss_y[m] += ts not in b.index
        ts25 = d + pd.Timedelta("15:25:00")
        rows.append(dict(sym=s, d=d, ta=a.index[-1].strftime("%H:%M"), tb=b.index[-1].strftime("%H:%M"),
                         ca=a.Close.iloc[-1], cb=b.Close.iloc[-1],
                         a25=a.Close.get(ts25, np.nan), b25=b.Close.get(ts25, np.nan)))
r = pd.DataFrame(rows)
print("stock-days", tot)
print("missing-bar fraction Angel:", {k: round(v / tot, 4) for k, v in miss_a.items()})
print("missing-bar fraction Yahoo:", {k: round(v / tot, 4) for k, v in miss_y.items()})
print("last-bar time Angel:", r.ta.value_counts().head(5).to_dict())
print("last-bar time Yahoo:", r.tb.value_counts().head(5).to_dict())
both = r.dropna(subset=["a25", "b25"])
d25 = (both.a25 / both.b25 - 1).abs()
print(f"both have 15:25 bar: n={len(both)}  frac |diff|>0.1%={np.mean(d25>0.001):.4f} >0.5%={np.mean(d25>0.005):.4f}")
same = r[r.ta == r.tb]; dd = (same.ca / same.cb - 1).abs()
print(f"same last-bar time: n={len(same)}  frac |diff|>0.1%={np.mean(dd>0.001):.4f} >0.5%={np.mean(dd>0.005):.4f}")
diff = r[r.ta != r.tb]; dd2 = (diff.ca / diff.cb - 1).abs()
print(f"different last-bar time: n={len(diff)}  frac |diff|>0.5%={np.mean(dd2>0.005):.4f}")
print(diff.groupby(["ta", "tb"]).size().sort_values(ascending=False).head(8).to_dict())
# by date: is it concentrated on particular days (a cache/feed problem)?
bd = r.assign(x=(r.ca / r.cb - 1).abs() > 0.005).groupby("d").x.mean()
print("frac >0.5% by date (top):", {str(k.date()): round(v, 3) for k, v in bd.sort_values(ascending=False).head(10).items()})
