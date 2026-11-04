"""
lo_check.py -- post-selection checks for the locked LONG-ONLY pick (LO oi_mom k=40 R=20 N=20).
No re-selection happens here.

 1. plateau: one-step neighbours (k 20/60, N 10/30, R 10/40), IS and OOS vs NIFTY
 2. attribution: same engine/costs holding the WHOLE eligible universe equal-weight
    (score = constant) -> does the OI ranking add anything over an equal-weight F&O tilt?
 3. concentration: share of gross P&L from the top trades / top symbols; result without top-10
 4. per-year table vs NIFTY

  HOME=/root/Bismoy_new/bismoy /root/Bismoy_new/bismoy/swing_screener/venv/bin/python3 lo_check.py
"""
import numpy as np
import pandas as pd

import oi_backtest as bt
from oi_panel import load_panel

LOCKED = ("LO", "oi_mom", 40, 20, 20)
NEIGH = [("LO", "oi_mom", 20, 20, 20), ("LO", "oi_mom", 60, 20, 20), ("LO", "oi_mom", 40, 20, 10),
         ("LO", "oi_mom", 40, 20, 30), ("LO", "oi_mom", 40, 10, 20), ("LO", "oi_mom", 40, 40, 20)]


def row_for(P, cfg, score=None, label=None):
    mode, kind, k, R, N = cfg
    sc = bt.make_score(P, kind, k) if score is None else score
    nav, tr, turn = bt.backtest(P, sc, R, N, mode)
    r = dict(cfg=label or str(cfg), turn=round(turn, 2))
    for tag, (a, b) in (("IS", bt.IS), ("OOS", bt.OOS)):
        m = bt.metrics(nav, a, b, P["NIFTY"])
        r.update({f"{tag}_{x}": m[x] for x in ("cagr", "sharpe", "maxdd", "bench_cagr", "excess")})
    return r, nav, tr


def main():
    P = load_panel()
    pd.set_option("display.width", 250)
    rows = []
    base, nav0, tr0 = row_for(P, LOCKED)
    rows.append(base)
    for cfg in NEIGH:
        rows.append(row_for(P, cfg)[0])
    # equal-weight eligible universe, same universe filter as k=40 signal, same costs
    ones = bt.make_score(P, "oi_mom", 40) * 0 + 1.0     # same eligibility as the k=40 signal
    ew_rows = []
    for R in (20,):
        r, navew, _ = row_for(P, ("LO", "oi_mom", 40, R, 0), score=ones, label=f"EW eligible universe R={R}")
        ew_rows.append(r)
    # random 20-name portfolios from the same eligible set: distribution of excess
    rng = np.random.default_rng(7)
    rand = []
    for s in range(20):
        sc = ones * pd.DataFrame(rng.standard_normal(ones.shape), index=ones.index, columns=ones.columns)
        r, _, _ = row_for(P, ("LO", "oi_mom", 40, 20, 20), score=sc, label=f"random20 #{s}")
        rand.append(r)
    rd = pd.DataFrame(rand)
    print("random 20-name (same eligibility, R=20, same costs), 20 draws:")
    print(rd[["IS_cagr", "IS_excess", "OOS_cagr", "OOS_excess"]].describe().round(2).to_string())
    t = pd.DataFrame(rows + ew_rows)
    print("LO plateau + equal-weight attribution (IS = 2021-04..2023, OOS = 2024..2026-09)")
    print(t.to_string(index=False))

    # concentration of the locked pick
    for tag, (a, b) in (("IS", bt.IS), ("OOS", bt.OOS)):
        tr = tr0[(tr0.entry >= a) & (tr0.entry <= b)]
        tot = tr.pnl.sum()
        top = tr.pnl.sort_values(ascending=False)
        bysym = tr.groupby("symbol").pnl.sum().sort_values(ascending=False)
        print(f"\n{tag}: trades {len(tr)}, gross pnl (NAV units) {tot:.3f}, win rate {(tr.ret > 0).mean():.2%}")
        print(f"  top-1 trade share {top.iloc[0] / tot:.1%}, top-5 {top.iloc[:5].sum() / tot:.1%}, "
              f"top-10 {top.iloc[:10].sum() / tot:.1%}")
        print(f"  gross pnl excluding top-10 trades: {tot - top.iloc[:10].sum():.3f}")
        print(f"  top-5 symbols: {[(s, round(v, 3)) for s, v in bysym.iloc[:5].items()]}  "
              f"share {bysym.iloc[:5].sum() / tot:.1%}")
    print("\nper-year locked LO vs NIFTY:")
    for y in range(2021, 2027):
        m = bt.metrics(nav0, f"{y}-01-01", f"{y}-12-31", P["NIFTY"])
        print(y, {x: m.get(x) for x in ("cagr", "sharpe", "maxdd", "bench_cagr", "excess")})


if __name__ == "__main__":
    main()
