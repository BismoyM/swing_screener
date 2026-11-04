"""
data_verify_timing.py -- skeptic data/timing checks on the LOCKED selective-strength trades.
  1. NIFTY trading-day gaps (a missing NIFTY day would make 'prior close' two sessions old)
  2. Angel vs Yahoo per-field agreement on the overlap (Open matters: entries fill at the open)
     and per stock-day last-bar close agreement (the prior close used for RS)
  3. per trade: decision bar / entry bar / exit bar sanity (exists, frozen H==L, volume),
     prior-close bar time, entry open vs decision close
  4. corporate-action contamination of RVOL (overnight |gap| > 15% within 10 sessions before)
Read-only on inputs.
"""
import os
import glob
import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = "/root/Bismoy_new/bismoy/swing_screener/backtest_stockfi/cache_5m/"
Y = pd.read_pickle("/root/Bismoy_new/bismoy/swing_screener/research_lab/intraday_early_strength/fresh_oos/yahoo_5m.pkl")


def sess(df):
    t = df.index.hour * 60 + df.index.minute
    df = df[(t >= 555) & (t <= 925) & (df.index.minute % 5 == 0)]
    return df[~df.index.duplicated(keep="last")]


_ac = {}


def angel(s):
    if s not in _ac:
        df = pd.read_pickle(CACHE + s + ".pkl").copy()
        df.index = df.index.tz_convert("Asia/Kolkata").tz_localize(None)
        _ac[s] = sess(df)
    return _ac[s]


def yahoo(s):
    return sess(Y[s])


# ---------------------------------------------------------------- 1. trading-day gaps
syms = sorted(os.path.basename(p)[:-4] for p in glob.glob(CACHE + "*.pkl") if not os.path.basename(p).startswith("__"))
na = angel("__NIFTY50__")
nd = set(na.index.normalize())
cnt = {}
for s in syms:
    for d in set(angel(s).index.normalize()):
        cnt[d] = cnt.get(d, 0) + 1
stock_days = {d for d, c in cnt.items() if c >= 50}
print("1. IS: stock days (>=50 names) not in NIFTY:", sorted(str(d.date()) for d in stock_days - nd))
print("   IS: NIFTY days with <400 names:", sorted((str(d.date()), cnt.get(d, 0)) for d in nd if cnt.get(d, 0) < 400))
ny = yahoo("__NIFTY__")
nyd = set(ny.index.normalize())
cnty = {}
for s in [k for k in Y if k != "__NIFTY__"]:
    for d in set(yahoo(s).index.normalize()):
        cnty[d] = cnty.get(d, 0) + 1
print("   FRESH: stock days (>=50 names) not in NIFTY:", sorted(str(d.date()) for d, c in cnty.items() if c >= 50 and d not in nyd))
print("   FRESH: NIFTY days with <400 names:", sorted((str(d.date()), cnty.get(d, 0)) for d in nyd if cnty.get(d, 0) < 400))
wk = [str(d.date()) for d in (nd | nyd) if d.weekday() >= 5]
print("   weekend sessions:", wk)
bars = ny.groupby(ny.index.normalize()).size()
print("   FRESH NIFTY short days:", {str(k.date()): int(v) for k, v in bars.items() if v < 75 and k >= pd.Timestamp("2026-09-18")})

# ---------------------------------------------------------------- 2. Angel vs Yahoo on the overlap
ov = ("2026-08-07", "2026-09-18")
fd, lc, lt = {k: [] for k in "Open High Low Close Volume".split()}, [], []
for s in syms:
    if s not in Y:
        continue
    A = angel(s)
    A = A[(A.index >= ov[0]) & (A.index < ov[1])]
    B = yahoo(s)
    B = B[(B.index >= ov[0]) & (B.index < ov[1])]
    j = A.join(B, rsuffix="_y", how="inner")
    if len(j) < 200:
        continue
    for k in "Open High Low Close".split():
        fd[k].append(np.median(np.abs(j[k] / j[k + "_y"] - 1)))
        fd[k].append(np.mean(np.abs(j[k] / j[k + "_y"] - 1) > 0.002))
    fd["Volume"].append(np.median(j["Volume_y"] / j["Volume"].replace(0, np.nan)))
    ga = A.groupby(A.index.normalize()).agg(c=("Close", "last"))
    ga["t"] = A.index.to_series().groupby(A.index.normalize()).max().dt.strftime("%H:%M")
    gb = B.groupby(B.index.normalize()).agg(c=("Close", "last"))
    gb["t"] = B.index.to_series().groupby(B.index.normalize()).max().dt.strftime("%H:%M")
    g = ga.join(gb, rsuffix="_y", how="inner")
    lc.extend(list(np.abs(g.c / g.c_y - 1)))
    lt.extend(list(g.t != g.t_y))
for k in "Open High Low Close".split():
    v = np.array(fd[k]).reshape(-1, 2)
    print(f"2. overlap {k:5s}: median-of-median |A/Y-1| = {1e4*np.median(v[:,0]):.2f} bps; "
          f"median frac of bars differing > 20bps = {np.median(v[:,1]):.4f}")
print(f"   Volume Y/A median ratio (median over names) = {np.median(fd['Volume']):.3f}")
lc = np.array(lc)
print(f"   last-bar (prior) close: n={len(lc)} stock-days; frac |A/Y-1|>0.5% = {np.mean(lc>0.005):.4f}; "
      f">0.1% = {np.mean(lc>0.001):.4f}; last-bar time differs = {np.mean(lt):.4f}")

# ---------------------------------------------------------------- 3. per-trade bar sanity
def bar(df, ts):
    return df.loc[ts] if ts in df.index else None


for tag, path, src in (("IS", "trades_IS_t1030_rs4_rv3_k2_atr3_up.csv", angel),
                       ("FRESH", "trades_FRESH_t1030_rs4_rv3_k2_atr3_up.csv", yahoo)):
    tr = pd.read_csv(os.path.join(HERE, path))
    probs, gaps, pc_t, ca = [], [], [], []
    for _, r in tr.iterrows():
        df = src(r.sym)
        d = pd.Timestamp(r.date)
        dec, ent, ex = bar(df, d + pd.Timedelta("10:25:00")), bar(df, d + pd.Timedelta("10:30:00")), bar(df, d + pd.Timedelta("15:10:00"))
        if dec is None or ent is None:
            probs.append((r.date, r.sym, "missing dec/entry bar"))
            continue
        if ent.High == ent.Low:
            probs.append((r.date, r.sym, "entry bar frozen H==L"))
        if ent.Volume <= 0:
            probs.append((r.date, r.sym, "entry bar zero volume"))
        if abs(ent.Open / r.entry - 1) > 1e-4:
            probs.append((r.date, r.sym, f"entry {r.entry} != bar open {ent.Open}"))
        if r.reason == "eod":
            if ex is None:
                probs.append((r.date, r.sym, "no 15:10 bar; exit from earlier bar"))
            else:
                if abs(ex.Close / r.exit - 1) > 1e-4:
                    probs.append((r.date, r.sym, f"exit {r.exit} != 15:10 close {ex.Close}"))
                if ex.High == ex.Low:
                    probs.append((r.date, r.sym, "exit bar frozen H==L"))
        gaps.append(1e4 * (ent.Open / dec.Close - 1))
        prev = df[df.index.normalize() < d]
        pc_t.append(prev.index[-1].strftime("%H:%M"))
        # corporate action: an overnight |gap| > 15% in the 12 sessions before d
        dd = df[df.index.normalize() <= d]
        g = dd.groupby(dd.index.normalize()).agg(o=("Open", "first"), c=("Close", "last"))
        g["gap"] = g.o / g.c.shift(1) - 1
        recent = g.iloc[-13:-1] if len(g) > 13 else g.iloc[:-1]
        if (recent.gap.abs() > 0.15).any():
            ca.append((r.date, r.sym, recent.gap[recent.gap.abs() > 0.15].round(3).to_dict()))
    gaps = np.array(gaps)
    print(f"3. {tag}: trades={len(tr)} problems={len(probs)}")
    for p in probs:
        print("     ", p)
    print(f"   entry open vs decision close: mean {gaps.mean():+.1f} bps, median {np.median(gaps):+.1f} bps, "
          f"frac entry<dec close {np.mean(gaps<0):.2f}")
    print(f"   prior-close bar times: {pd.Series(pc_t).value_counts().to_dict()}")
    print(f"4. {tag}: trades with an overnight |gap|>15% in prior 12 sessions (possible unadjusted CA): {ca}")
