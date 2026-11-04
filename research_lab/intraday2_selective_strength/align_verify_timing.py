"""align_verify_timing.py -- skeptic check (timing lens): bar alignment Angel vs Yahoo on the
overlap window, lag test for NIFTY and stocks; NIFTY prior-close / 10:30 gate agreement.
Read-only on all inputs."""
import sys, numpy as np, pandas as pd
CACHE = "/root/Bismoy_new/bismoy/swing_screener/backtest_stockfi/cache_5m/"
Y = pd.read_pickle("/root/Bismoy_new/bismoy/swing_screener/research_lab/intraday_early_strength/fresh_oos/yahoo_5m.pkl")

def angel(s):
    df = pd.read_pickle(CACHE + s + ".pkl").copy()
    df.index = df.index.tz_convert("Asia/Kolkata").tz_localize(None)
    return df

def sess(df):
    t = df.index.hour * 60 + df.index.minute
    return df[(t >= 555) & (t <= 925)]

ov0, ov1 = "2026-08-07", "2026-09-17"
a = sess(angel("__NIFTY50__")); y = sess(Y["__NIFTY__"])
a = a[(a.index >= ov0) & (a.index < "2026-09-18")]; y = y[(y.index >= ov0) & (y.index < "2026-09-18")]
print("NIFTY overlap bars angel", len(a), "yahoo", len(y))
for lag in (-2, -1, 0, 1, 2):
    ys = y["Close"].copy(); ys.index = ys.index + pd.Timedelta(minutes=5 * lag)
    j = pd.concat([a["Close"], ys], axis=1, keys=["a", "y"]).dropna()
    d = (j.a / j.y - 1).abs()
    print(f"  NIFTY lag {lag:+d} bars: n={len(j)} median|diff|={1e4*d.median():.2f}bps  frac<0.5bp={np.mean(d<5e-5):.3f}")
# per-bar OHLC exact compare at lag 0
j = a.join(y, rsuffix="_y", how="inner")
for k in "Open High Low Close".split():
    d = (j[k] / j[k + "_y"] - 1).abs()
    print(f"  NIFTY {k}: median|diff|={1e4*d.median():.3f}bps p95={1e4*d.quantile(.95):.2f}bps max={1e4*d.max():.1f}bps")
# NIFTY prior close and 10:25-bar close per day, and gate sign agreement
def daily(df):
    g = df.groupby(df.index.normalize())
    last = g["Close"].last()
    c1025 = df[(df.index.hour == 10) & (df.index.minute == 25)]["Close"]; c1025.index = c1025.index.normalize()
    return pd.DataFrame({"last": last, "c1025": c1025})
da, dy = daily(a), daily(y)
da["ret"] = da.c1025 / da["last"].shift(1) - 1; dy["ret"] = dy.c1025 / dy["last"].shift(1) - 1
jj = da.join(dy, lsuffix="_a", rsuffix="_y", how="inner").dropna()
print("NIFTY daily: last close median|diff| bps", round(1e4 * (jj.last_a / jj.last_y - 1).abs().median(), 2),
      " max", round(1e4 * (jj.last_a / jj.last_y - 1).abs().max(), 2))
print("NIFTY gate (ret@10:30>0) sign agreement:", int(((jj.ret_a > 0) == (jj.ret_y > 0)).sum()), "/", len(jj))
print(jj[["last_a", "last_y", "ret_a", "ret_y"]].round(5).to_string())

# stocks: lag test on a sample of liquid names
rng = np.random.default_rng(0)
names = [s for s in sorted(Y) if s != "__NIFTY__"]
samp = list(rng.choice(names, 40, replace=False))
res = {lag: [] for lag in (-1, 0, 1)}
vres = {lag: [] for lag in (-1, 0, 1)}
for s in samp:
    try:
        A = sess(angel(s))
    except Exception:
        continue
    A = A[(A.index >= ov0) & (A.index < "2026-09-18")]
    B = sess(Y[s]); B = B[(B.index >= ov0) & (B.index < "2026-09-18")]
    for lag in (-1, 0, 1):
        bs = B.copy(); bs.index = bs.index + pd.Timedelta(minutes=5 * lag)
        j = A.join(bs, rsuffix="_y", how="inner")
        if len(j) < 100:
            continue
        res[lag].append(np.median(np.abs(j.Close / j.Close_y - 1)))
        vres[lag].append(np.corrcoef(np.log1p(j.Volume), np.log1p(j.Volume_y))[0, 1])
for lag in (-1, 0, 1):
    print(f"stocks lag {lag:+d}: names={len(res[lag])} median of median|close diff|={1e4*np.median(res[lag]):.2f}bps "
          f"median vol corr={np.median(vres[lag]):.3f}")
