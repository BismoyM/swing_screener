"""universe_checks.py -- does the PIT top-150 construction leak future information, and does it matter?

U0  researcher's definition: mean(cleaned adj close x volume) over 126 sessions ending ON the signal day
U1  window ending the session BEFORE the signal day (strictly before)
U2  traded value from the Yahoo close BEFORE the level-shift rescaling (level shifts rescale all earlier closes by
    0.2-0.8 using a later corporate action -> pre-shift liquidity understated 1.3x-5x)
U3  U2 + approximate removal of Yahoo's dividend back-adjustment (auto_adjust=True: every earlier close is scaled
    by the product of FUTURE dividend factors). Per-name dividend drift estimated 2021-26 from Yahoo adj close vs the
    split/demerger-only adjusted momentum_enhance/adj_close.parquet; extrapolated as a constant yield to 2009;
    names without an estimate get the cross-sectional median.
For each: overlap of membership with U0, and IS/OOS/FULL metrics of none / ma200 / stop15 (+ the 8 overlays IS)
with the IS selection rule re-applied.
"""
import os
import sys

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import vdata  # noqa: E402
import vengine as V  # noqa: E402

D = vdata.load()
c, o, v, nif = D["close"], D["open"], D["volume"], D["nifty"]
idx = c.index
Dn = vdata.load(shifts=False)                     # identical cleaning except no level-shift rescaling
assert (Dn["close"].index == idx).all()


def topk(LR, k=150):
    return np.nan_to_num(LR.values, nan=np.inf) <= k


U = {}
U["U0"] = topk(vdata.liq_rank(c, v))
U["U1"] = topk(vdata.liq_rank(c, v, lag=1))
U["U2"] = topk(vdata.liq_rank(Dn["close"], v))

# ---- dividend drift estimate
a = pd.read_parquet(vdata.ADJ)
a.index = pd.to_datetime(a.index)
a = a.sort_index()
yy = {}
for s in a.columns:
    if s not in c.columns:
        continue
    r = (Dn["close"][s] / a[s].reindex(idx)).dropna()
    r = r[(r.index >= "2021-01-01") & (r.index <= "2026-09-18")]
    if len(r) < 500:
        continue
    lr = np.log(r.values)
    tt = (r.index - r.index[-1]).days.values / 365.25
    # robust slope: Yahoo adj / raw-split-adjusted rises toward today as dividends accrue
    k = np.polyfit(tt, lr - lr[-1], 1)[0]
    yy[s] = k
ys = pd.Series(yy)
ys_c = ys.clip(lower=0.0, upper=0.15)
med = float(ys_c.median())
print(f"dividend drift estimated for {len(ys)} names: median {med:.4f}/yr, q90 {ys_c.quantile(.9):.4f}, max {ys_c.max():.4f}")
print("highest:", ys_c.sort_values(ascending=False).head(12).round(3).to_dict())
yv = np.array([ys_c.get(s, med) for s in c.columns])
tend = idx[-1]
age = ((tend - idx).days.values / 365.25)[:, None]
F = np.exp(-yv[None, :] * age)                  # approximate cumulative future-dividend factor
craw = Dn["close"] / F
U["U3"] = topk(vdata.liq_rank(craw, v))

base = U["U0"]
for kname, u in U.items():
    me = np.unique(np.r_[[0], np.nonzero(np.diff(idx.month) != 0)[0]])
    rows = [i for i in range(len(idx)) if i + 1 < len(idx) and idx[i + 1].month != idx[i].month and idx[i].year >= 2010]
    ov = [(u[i] & base[i]).sum() / max(base[i].sum(), 1) for i in rows]
    ser = pd.Series(ov, index=idx[rows])
    print(f"{kname}: membership overlap with U0 at month-ends: mean {ser.mean():.3f}, min {ser.min():.3f} "
          f"({ser.idxmin().date()}); 2010-13 mean {ser[:'2013'].mean():.3f}; 2019-26 mean {ser['2019':].mean():.3f}")

M = V.Mkt(c, o, nif, U)
out = []
for kname in U:
    none = V.run(M, "none", kname)
    res = {"none": none}
    for ov in V.OVERLAYS[1:]:
        res[ov] = V.run(M, ov, kname, none_run=none)
    for ov, r in res.items():
        for p, (a_, b_) in (("IS", ("2010-02", "2018-12")), ("OOS", ("2019-01", "2026-10")),
                            ("FULL", ("2010-02", "2026-10"))):
            m = V.metrics(r, a_, b_)
            out.append(dict(universe=kname, overlay=ov, period=p, **m))
R = pd.DataFrame(out)
R.to_csv(os.path.join(HERE, "universe_checks.csv"), index=False, float_format="%.6f")
pd.set_option("display.width", 220)
for p in ("IS", "OOS", "FULL"):
    t = R[R.period == p].pivot(index="overlay", columns="universe", values="cagr").reindex(V.OVERLAYS)
    d = R[R.period == p].pivot(index="overlay", columns="universe", values="maxdd_d").reindex(V.OVERLAYS)
    print(f"\n{p}: CAGR | maxDD daily")
    print(pd.concat([t.add_suffix("_cagr"), d.add_suffix("_dd")], axis=1).round(4).to_string())
for kname in U:
    t = R[(R.period == "IS") & (R.universe == kname)].set_index("overlay")
    el = t[t.cagr >= t.loc["none", "cagr"] - 0.02 - 1e-12]
    print(f"IS rule on {kname}: eligible {list(el.index)} -> pick {el.score.idxmax()}")
