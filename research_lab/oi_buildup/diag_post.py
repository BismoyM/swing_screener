"""
diag_post.py -- POST-SELECTION diagnostics (reported, never used to re-select).

 a) rebalance-phase sensitivity of the locked LS config (start offsets 0/5/10/15 days)
 b) raw rank-IC persistence IS vs OOS for the short-term (k=1) and medium-term (k=60) OI signals
 c) overlap: correlation of the locked LS daily returns with a same-construction 60-day
    PRICE-momentum LS book and with NIFTY
 d) concentration of the locked LS book's gross P&L (top trades / legs / symbols)

  HOME=/root/Bismoy_new/bismoy /root/Bismoy_new/bismoy/swing_screener/venv/bin/python3 diag_post.py
"""
import numpy as np
import pandas as pd

import oi_backtest as bt
from explore_is import nw_t
from explore_is2 import rank_ic
from oi_panel import load_panel


def main():
    P = load_panel()
    dates = P["dates"]
    sc = bt.make_score(P, "oi_mom", 60)
    print("a) locked LS oi_mom k=60 R=20 N=15, rebalance phase sensitivity")
    for off in (0, 5, 10, 15):
        start = dates[int(np.searchsorted(dates, pd.Timestamp(bt.START))) + off]
        nav, tr, turn = bt.backtest(P, sc, 20, 15, "LS", start=str(start.date()))
        mi, mo = bt.metrics(nav, *bt.IS), bt.metrics(nav, *bt.OOS)
        print(f"  offset {off:2d}: IS cagr {mi['cagr']:6.2f} sh {mi['sharpe']:5.2f} dd {mi['maxdd']:6.2f} | "
              f"OOS cagr {mo['cagr']:6.2f} sh {mo['sharpe']:5.2f} dd {mo['maxdd']:6.2f}")

    print("\nb) daily rank IC x100 (forward open->open excess), NW t; IS vs OOS")
    lcc = np.log(P["CC"]); loi = np.log(P["OIR"]); lon = np.log(P["ON"])
    univ = bt.universe(P, "LS")
    L = lcc.fillna(0).cumsum(); V = lcc.notna().astype(int).cumsum()
    for k, h in ((1, 1), (1, 5), (60, 20)):
        f = (L.shift(-h) - L) - lon.shift(-1) + lon.shift(-1 - h)
        f = f.where(((V.shift(-h) - V) == h) & univ)
        o = loi.rolling(k, min_periods=k).sum()
        ic = rank_ic(o, f)
        for tag, (a, b) in (("IS", bt.IS), ("OOS", bt.OOS)):
            x = ic[(ic.index >= a) & (ic.index <= b)]
            print(f"  OI change k={k:2d} -> fwd h={h:2d}  {tag}: IC {x.mean()*100:6.2f}  t {nw_t(x, h):6.2f}  "
                  f"days {x.notna().sum()}")

    print("\nc) overlap of the locked LS book")
    nav_oi, _, _ = bt.backtest(P, sc, 20, 15, "LS")
    pm = np.log(P["CC"]).rolling(60, min_periods=60).sum()
    nav_pm, _, _ = bt.backtest(P, pm, 20, 15, "LS")
    r_oi, r_pm = nav_oi.pct_change(), nav_pm.pct_change()
    r_n = P["NIFTY"].reindex(nav_oi.index).pct_change()
    for tag, (a, b) in (("IS", bt.IS), ("OOS", bt.OOS)):
        m = (r_oi.index >= a) & (r_oi.index <= b)
        print(f"  {tag}: corr(oi_mom LS, 60d price-mom LS) {r_oi[m].corr(r_pm[m]):.2f}   "
              f"corr(oi_mom LS, NIFTY) {r_oi[m].corr(r_n[m]):.2f}   "
              f"price-mom LS: {bt.metrics(nav_pm, a, b)}")


def concentration():
    P = load_panel()
    nav, tr, _ = bt.backtest(P, bt.make_score(P, "oi_mom", 60), 20, 15, "LS")
    print("\nd) concentration of the locked LS book (gross P&L in NAV units)")
    for tag, (a, b) in (("IS", bt.IS), ("OOS", bt.OOS)):
        t = tr[(tr.entry >= a) & (tr.entry <= b)]
        tot = t.pnl.sum()
        top = t.pnl.sort_values(ascending=False)
        leg = t.groupby(np.sign(t.w)).pnl.sum()
        bysym = t.groupby("symbol").pnl.sum().sort_values(ascending=False)
        print(f"  {tag}: trades {len(t)}, gross {tot:.3f} (long leg {leg.get(1.0, 0):.3f}, short leg "
              f"{leg.get(-1.0, 0):.3f}); top-1 {top.iloc[0]/tot:.1%}, top-5 {top.iloc[:5].sum()/tot:.1%}, "
              f"top-10 {top.iloc[:10].sum()/tot:.1%}; gross ex top-10 {tot - top.iloc[:10].sum():.3f}; "
              f"top-3 symbols {[(s, round(v, 3)) for s, v in bysym.iloc[:3].items()]}")


if __name__ == "__main__":
    main()
    concentration()
