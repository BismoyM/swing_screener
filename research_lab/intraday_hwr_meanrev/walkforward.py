"""
walkforward.py -- is the `ropen+` survivor real, or is it market drift plus luck?

Eight configurations cleared ">=70% win AND net>0" in both the search and test windows.
All eight are the same family: buy the strongest-from-open name around 10:10, scale out.
That is the same thesis intraday_v2 already trades, which is mildly encouraging, but
four things have to be ruled out before it means anything:

  1. BETA. A long-only strategy makes money in a rising sample with no skill at all.
     The control is the equal-weight return of every tradeable name over the identical
     holding window. Edge is strategy MINUS benchmark, not strategy alone.
  2. LUCK OF THE DRAW. n is 79 and 42 trades with t < 1.5. A day-level block bootstrap
     gives an honest confidence interval.
  3. A FEW GOOD DAYS. If dropping the best 3 sessions destroys it, it is not tradeable.
  4. A PARAMETER SPIKE. A real effect has a broad plateau; an artefact is a single cell.

Parameters are FIXED across every fold. Nothing is re-selected per fold, so these are
genuine out-of-sample reads rather than a fifth round of searching.
"""
import os

import numpy as np
import pandas as pd

from common import Data, SQ_SLOT
from final import run_cfg, summ
from scan import features

HERE = os.path.dirname(os.path.abspath(__file__))
RNG = np.random.default_rng(20260918)

SURVIVORS = [
    dict(slot=11, sig="ropen", dir=1, side=1, k=1, notional=200_000.0,
         t1=0.25, stop=0.8, frac=0.5, name="s11_ropen_k1_t0.25_st0.8_f0.5"),
    dict(slot=11, sig="ropen", dir=1, side=1, k=1, notional=200_000.0,
         t1=0.25, stop=0.8, frac=0.67, name="s11_ropen_k1_t0.25_st0.8_f0.67"),
    dict(slot=11, sig="ropen", dir=1, side=1, k=1, notional=200_000.0,
         t1=0.15, stop=0.8, frac=0.67, name="s11_ropen_k1_t0.15_st0.8_f0.67"),
    dict(slot=11, sig="ropen", dir=1, side=1, k=2, notional=100_000.0,
         t1=0.15, stop=0.8, frac=0.67, name="s11_ropen_k2_t0.15_st0.8_f0.67"),
    dict(slot=23, sig="ropen", dir=1, side=1, k=1, notional=200_000.0,
         t1=0.15, stop=0.5, frac=0.5, name="s23_ropen_k1_t0.15_st0.5_f0.5"),
    dict(slot=23, sig="ropen", dir=1, side=1, k=1, notional=200_000.0,
         t1=0.15, stop=0.5, frac=0.67, name="s23_ropen_k1_t0.15_st0.5_f0.67"),
]


def benchmark_bps(d, days, slot):
    """Equal-weight gross return of every tradeable name, slot -> square-off.

    This is what a monkey earns holding the market over the identical window, and it
    is the bar the strategy's gross return has to clear before anything is 'edge'.
    """
    out = {}
    for day in days:
        idx, _ = features(d, day, slot)
        if len(idx) == 0:
            continue
        px = d.C[day, slot, idx]
        sq = d.C[day, SQ_SLOT, idx]
        r = sq / px - 1.0
        r = r[~np.isnan(r)]
        if len(r):
            out[d.dates[day]] = 1e4 * float(r.mean())
    return out


def day_net(df):
    return df.groupby("date")["net"].sum()


def bootstrap(daily, n=10_000):
    """Resample whole sessions with replacement; sessions are the independent unit."""
    v = daily.values
    if len(v) < 5:
        return float("nan"), float("nan")
    draws = RNG.choice(v, size=(n, len(v)), replace=True).sum(axis=1)
    return float(np.percentile(draws, 2.5)), float(np.percentile(draws, 97.5))


def main():
    d = Data()
    alld = list(range(len(d.dates)))
    print(f"full sample: {len(alld)} sessions  {d.dates[0]} .. {d.dates[-1]}\n")

    bm = {s: benchmark_bps(d, alld, s) for s in (11, 23)}
    for s in (11, 23):
        v = np.array(list(bm[s].values()))
        print(f"  benchmark (equal-weight, slot {s} -> close): mean {v.mean():+.1f} bps,"
              f"  {100*(v>0).mean():.0f}% of sessions positive")
    print("\n" + "=" * 78)

    summary = []
    for c in SURVIVORS:
        df = run_cfg(d, alld, c)
        s = summ(df)
        daily = day_net(df)
        lo, hi = bootstrap(daily)
        b = np.array([bm[c["slot"]].get(dt, np.nan) for dt in df["date"]])
        alpha = float(np.nanmean(df["bps"].values - b))

        print(f"\n### {c['name']}   (slot {c['slot']}, k={c['k']})")
        print(f"  full sample : n={s['n']:4d}  win={s['win']:5.2f}%  "
              f"net={s['net']:>10,.0f}  gross={s['bps']:+6.1f} bps  t={s['t']:+.2f}")
        print(f"  benchmark   : {np.nanmean(b):+6.1f} bps   -> ALPHA = {alpha:+.1f} bps")
        print(f"  95% CI on total net (day bootstrap): "
              f"[{lo:>11,.0f} , {hi:>11,.0f} ]  {'EXCLUDES 0' if lo > 0 else 'INCLUDES 0'}")

        folds = []
        for fi in range(5):
            dd = alld[fi * 25:(fi + 1) * 25]
            fs = summ(run_cfg(d, dd, c))
            folds.append(fs)
            print(f"    fold {fi+1} ({d.dates[dd[0]]}..{d.dates[dd[-1]]}): "
                  f"n={fs['n']:3d} win={fs['win']:5.1f}% net={fs['net']:>9,.0f}")
        pos = sum(1 for f in folds if f["net"] > 0)
        print(f"    folds profitable: {pos}/5")

        srt = daily.sort_values(ascending=False)
        for k in (1, 3, 5):
            print(f"    drop best {k} session(s): net = {srt.iloc[k:].sum():>10,.0f}")

        summary.append(dict(name=c["name"], n=s["n"], win=s["win"], net=s["net"],
                            bps=s["bps"], t=s["t"], alpha=round(alpha, 1),
                            ci_lo=round(lo), ci_hi=round(hi), folds_pos=pos,
                            drop3=round(float(srt.iloc[3:].sum()))))

    out = pd.DataFrame(summary)
    out.to_csv(os.path.join(HERE, "walkforward.csv"), index=False)

    print("\n\n" + "=" * 78)
    print("PARAMETER PLATEAU -- is slot 11 / ropen+ a broad effect or one lucky cell?")
    print("=" * 78)
    rows = []
    for slot in (5, 11, 17, 23, 29, 35):
        for k, notional in ((1, 200_000.0), (2, 100_000.0), (3, 66_000.0)):
            for t1 in (0.15, 0.25):
                for stop in (0.5, 0.8):
                    c = dict(slot=slot, sig="ropen", dir=1, side=1, k=k,
                             notional=notional, t1=t1, stop=stop, frac=0.5, name="x")
                    s = summ(run_cfg(d, alld, c))
                    rows.append(dict(slot=slot, k=k, t1=t1, stop=stop, n=s["n"],
                                     win=s["win"], net=s["net"], bps=s["bps"],
                                     t=s["t"]))
    pl = pd.DataFrame(rows)
    pl.to_csv(os.path.join(HERE, "plateau.csv"), index=False)
    print(f"\n  {len(pl)} cells, full sample, fixed signal (ropen+ long)")
    print(f"  net>0 in {int((pl['net']>0).sum())}/{len(pl)} cells   "
          f"win>=70% in {int((pl['win']>=70).sum())}/{len(pl)}   "
          f"both in {int(((pl['net']>0)&(pl['win']>=70)).sum())}/{len(pl)}")
    print("\n  by slot (mean across k/t1/stop):")
    print(pl.groupby("slot")[["n", "win", "net", "bps", "t"]].mean()
          .round(1).to_string())
    print("\n  top 12 cells by net:")
    print(pl.nlargest(12, "net").to_string(index=False))


if __name__ == "__main__":
    main()
