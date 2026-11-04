"""
diagnose.py -- does the backtest have any predictive power at all?

Five separate searches produced in-sample winners that all failed forward. That could
mean the search was unlucky, or it could mean there is no stable edge to find. This
distinguishes the two by running EVERY configuration on both windows and asking
whether search-window performance predicts test-window performance.

If the rank correlation is ~0, then no amount of in-sample tuning can select a
profitable configuration, and the honest answer to "backtest until profitable" is
that the data does not support the goal -- not that the search was insufficient.
"""
import os

import numpy as np
import pandas as pd

from common import Data, TRAIN_RANGE, VAL_RANGE, TEST_RANGE, NOTIONAL, SLIP, vec_charges
from final import grid, run_cfg, summ

HERE = os.path.dirname(os.path.abspath(__file__))


def spearman(a, b):
    """Rank correlation plus a normal-approximation p-value (avoids a scipy dep)."""
    a, b = np.asarray(a, float), np.asarray(b, float)
    n = len(a)
    ra = pd.Series(a).rank().values
    rb = pd.Series(b).rank().values
    r = float(np.corrcoef(ra, rb)[0, 1])
    if n > 3 and abs(r) < 1:
        t = r * np.sqrt((n - 2) / (1 - r * r))
        z = abs(t)
        p = 2 * 0.5 * np.exp(-0.717 * z - 0.416 * z * z)   # Karagiannidis-Lioumpas Q(z)
    else:
        p = float("nan")
    return r, p


def main():
    d = Data()
    search = d.day_range(TRAIN_RANGE) + d.day_range(VAL_RANGE)
    test = d.day_range(TEST_RANGE)
    cfgs = grid()
    print(f"running all {len(cfgs)} configs on SEARCH ({len(search)}d) "
          f"and TEST ({len(test)}d)\n")

    rows = []
    for i, c in enumerate(cfgs):
        s = summ(run_cfg(d, search, c))
        if s["n"] < 60:
            continue
        t = summ(run_cfg(d, test, c))
        rows.append(dict(name=c["name"], side=c["side"], k=c["k"], sig=c["sig"],
                         S_n=s["n"], S_win=s["win"], S_net=s["net"], S_bps=s["bps"],
                         S_t=s["t"], T_n=t["n"], T_win=t["win"], T_net=t["net"],
                         T_bps=t["bps"], T_t=t["t"]))
        if (i + 1) % 400 == 0:
            print(f"  ... {i+1}/{len(cfgs)}")
    df = pd.DataFrame(rows)
    df.to_csv(os.path.join(HERE, "diagnose_all.csv"), index=False)
    print(f"\nconfigs evaluated: {len(df)}")

    print("\n================ 1. does in-sample predict out-of-sample? ================")
    for a, b in (("S_net", "T_net"), ("S_bps", "T_bps"), ("S_win", "T_win")):
        r, p = spearman(df[a], df[b])
        print(f"  spearman({a:6s}, {b:6s}) = {r:+.3f}   p = {p:.3g}")
    top = df.nlargest(50, "S_net")
    print(f"\n  top 50 configs by SEARCH net:")
    print(f"     mean SEARCH net = {top['S_net'].mean():>10,.0f}")
    print(f"     mean TEST   net = {top['T_net'].mean():>10,.0f}")
    print(f"     fraction profitable on TEST = {100*(top['T_net']>0).mean():.1f}%")
    print(f"  all configs: fraction profitable on TEST = "
          f"{100*(df['T_net']>0).mean():.1f}%")

    print("\n================ 2. the 70% win-rate frontier ================")
    for lbl, w in (("SEARCH", "S_win"), ("TEST", "T_win")):
        hi = df[df[w] >= 70.0]
        print(f"  {lbl}: {len(hi)} configs reach >=70% win; "
              f"of those {100*(hi[('S_net' if lbl=='SEARCH' else 'T_net')]>0).mean() if len(hi) else 0:.1f}% "
              f"are net-positive in the same window")
    both = df[(df["S_win"] >= 70) & (df["S_net"] > 0)
              & (df["T_win"] >= 70) & (df["T_net"] > 0)]
    print(f"  configs with >=70% win AND net>0 in BOTH windows: {len(both)}")
    if not both.empty:
        print(both.to_string(index=False))

    print("\n================ 3. any profitable config on TEST? ================")
    tp = df[df["T_net"] > 0].nlargest(10, "T_net")
    print(tp[["name", "S_win", "S_net", "T_n", "T_win", "T_net", "T_bps", "T_t"]]
          .to_string(index=False))

    print("\n================ 4. the cost arithmetic ================")
    for notional in (66_000.0, 100_000.0, 200_000.0):
        sh = np.floor(notional / 500.0)
        ch = float(vec_charges(500.0, 500.0, sh))
        hurdle = 1e4 * (ch + 2 * SLIP * notional) / notional
        print(f"  notional Rs{notional:>9,.0f}: charges {1e4*ch/notional:5.1f} bps "
              f"+ slippage {2e4*SLIP:4.1f} bps = hurdle {hurdle:5.1f} bps")
    print(f"\n  median SEARCH gross edge across configs: {df['S_bps'].median():.1f} bps")
    print(f"  median TEST   gross edge across configs: {df['T_bps'].median():.1f} bps")
    print(f"  best   TEST   gross edge:                {df['T_bps'].max():.1f} bps")
    print(f"  configs whose TEST gross edge clears 16.7 bps: "
          f"{int((df['T_bps'] > 16.7).sum())} of {len(df)}")


if __name__ == "__main__":
    main()
