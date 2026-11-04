"""
research.py -- the checks that have to pass before this strategy goes anywhere near live.

walkforward.py and placebo.py established that the signal carries information. That is
necessary, not sufficient. A backtest can be statistically immaculate and still be
untradeable. Four things are tested here, in descending order of how badly they could
invalidate the result:

  1. CAPACITY. The strategy buys the single most-extended name of the session. That is
     by construction an unusual stock on an unusual day. If Rs2,00,000 is a large
     fraction of the 5-minute bar being traded, the backtest's fill price is fiction.
  2. SLIPPAGE TOLERANCE. 0.03%/side was an assumption, not a measurement. The honest
     question is not "does it work at 0.03%" but "at what slippage does it die".
  3. CONCENTRATION. If the P&L comes from five repeat names, it is a story about those
     names, not a strategy.
  4. DRAWDOWN AND REGIME. Position sizing needs the worst historical run, and a
     long-only momentum rule needs checking against down markets specifically.
"""
import os

import numpy as np
import pandas as pd

import final
from common import Data, SQ_SLOT
from final import run_cfg, summ
from scan import features

HERE = os.path.dirname(os.path.abspath(__file__))

CFG = dict(slot=11, sig="ropen", dir=1, side=1, k=1, notional=200_000.0,
           t1=0.25, stop=0.8, frac=0.5, name="k1_200k")
CFG_K2 = dict(CFG, k=2, notional=100_000.0, name="k2_100k")


def picks_with_context(d, days, c):
    """Re-run the selection and record liquidity context for every chosen trade."""
    rows = []
    for day in days:
        idx, f = features(d, day, c["slot"])
        if len(idx) == 0:
            continue
        sc = f[c["sig"]] * c["dir"]
        good = ~np.isnan(sc)
        idx, sc = idx[good], sc[good]
        if len(idx) == 0:
            continue
        pick = idx[np.argsort(-sc)[: c["k"]]]
        for s in pick:
            px = d.C[day, c["slot"], s]
            bar_turn = px * d.V[day, c["slot"], s]
            rows.append(dict(
                date=d.dates[day], sym=d.syms[s], px=float(px),
                ropen_pct=float(100 * f["ropen"][list(idx).index(s)])
                if s in idx else np.nan,
                bar_turnover=float(bar_turn),
                med_5m_turnover=float(d.medTurn[day, s]),
                cum_turnover=float(px * d.cumV[day, c["slot"], s])))
    return pd.DataFrame(rows)


def section(t):
    print(f"\n{'='*78}\n{t}\n{'='*78}")


def main():
    d = Data()
    alld = list(range(len(d.dates)))

    # ---------------------------------------------------------------- 1. capacity
    section("1. CAPACITY -- can Rs2,00,000 actually be filled at 10:10?")
    pc = picks_with_context(d, alld, CFG)
    pc["pct_of_bar"] = 100 * CFG["notional"] / pc["bar_turnover"]
    pc["pct_of_cum"] = 100 * CFG["notional"] / pc["cum_turnover"]
    pc.to_csv(os.path.join(HERE, "capacity.csv"), index=False)
    q = pc["pct_of_bar"].quantile([0.5, 0.75, 0.9, 0.95, 1.0])
    print(f"  trades: {len(pc)}")
    print(f"  entry-bar turnover (Rs):  median {pc['bar_turnover'].median():>12,.0f}   "
          f"p10 {pc['bar_turnover'].quantile(0.1):>12,.0f}")
    print(f"  Rs2L as % of the 5-min entry bar:")
    for k, v in q.items():
        print(f"      p{int(k*100):<3d} : {v:7.2f}%")
    for thr in (1.0, 2.0, 5.0):
        print(f"  trades where Rs2L > {thr:.0f}% of the entry bar: "
              f"{int((pc['pct_of_bar']>thr).sum()):3d} / {len(pc)} "
              f"({100*(pc['pct_of_bar']>thr).mean():.1f}%)")
    print(f"\n  share price: median Rs{pc['px'].median():,.0f}, "
          f"min Rs{pc['px'].min():,.0f}  (universe floor Rs100)")
    print("  rule of thumb: taking <1-2% of a 5-min bar is normally absorbed without")
    print("  moving the price; above ~5% the modelled fill stops being credible.")

    # ------------------------------------------------------------- 2. slippage
    section("2. SLIPPAGE TOLERANCE -- at what cost does the edge die?")
    base = final.SLIP
    print(f"  {'slip/side':>10} {'hurdle':>8} {'n':>5} {'win%':>7} {'net':>12} {'bps':>7}")
    srows = []
    try:
        for sl in (0.0000, 0.0003, 0.0005, 0.0008, 0.0010, 0.0015, 0.0020):
            final.SLIP = sl
            s = summ(run_cfg(d, alld, CFG))
            hurdle = 6.0 + 2e4 * sl
            srows.append(dict(slip=sl, hurdle_bps=hurdle, n=s["n"], win=s["win"],
                              net=s["net"], bps=s["bps"]))
            flag = "" if s["net"] > 0 else "   <-- unprofitable"
            print(f"  {100*sl:9.2f}% {hurdle:7.1f}b {s['n']:5d} {s['win']:7.2f} "
                  f"{s['net']:12,.0f} {s['bps']:7.1f}{flag}")
    finally:
        final.SLIP = base
    sdf = pd.DataFrame(srows)
    sdf.to_csv(os.path.join(HERE, "slippage.csv"), index=False)
    dead = sdf[sdf["net"] <= 0]["slip"].min()
    print(f"\n  breakeven slippage: "
          f"{'>0.20%/side (survives the whole sweep)' if pd.isna(dead) else f'{100*dead:.2f}%/side'}")
    print(f"  assumed 0.03%/side leaves "
          f"{sdf.loc[sdf['slip']==0.0003,'bps'].iloc[0]:.1f} bps of gross edge.")

    # --------------------------------------------------------- 3. concentration
    section("3. CONCENTRATION -- is this five lucky names?")
    df = run_cfg(d, alld, CFG)
    bysym = df.groupby("sym")["net"].agg(["count", "sum"]).sort_values(
        "sum", ascending=False)
    tot = df["net"].sum()
    print(f"  distinct names traded: {len(bysym)} over {len(df)} trades")
    print(f"  top 5 names contribute Rs{bysym['sum'].head(5).sum():,.0f} "
          f"of Rs{tot:,.0f}  ({100*bysym['sum'].head(5).sum()/tot:.1f}%)")
    print(f"  most-traded name appears {int(bysym['count'].max())} times "
          f"({100*bysym['count'].max()/len(df):.1f}% of trades)")
    print("\n  top 5 by P&L:")
    print(bysym.head(5).to_string())
    print("\n  worst 3 by P&L:")
    print(bysym.tail(3).to_string())

    # ------------------------------------------------ 4. drawdown + regime
    section("4. DRAWDOWN AND REGIME")
    daily = df.groupby("date")["net"].sum().sort_index()
    eq = daily.cumsum()
    dd = eq - eq.cummax()
    print(f"  total net        Rs{eq.iloc[-1]:>12,.0f}")
    print(f"  max drawdown     Rs{dd.min():>12,.0f}   "
          f"({100*dd.min()/CFG['notional']:.1f}% of one position's notional)")
    print(f"  worst session    Rs{daily.min():>12,.0f}")
    print(f"  best session     Rs{daily.max():>12,.0f}")
    print(f"  longest losing streak: {max_streak(daily)} sessions")

    nif = {}
    for day in alld:
        o, c = d.NC[day, CFG["slot"]], d.NC[day, SQ_SLOT]
        if not (np.isnan(o) or np.isnan(c)):
            nif[d.dates[day]] = c / o - 1.0
    df["nifty"] = df["date"].map(nif)
    up = df[df["nifty"] > 0]
    dn = df[df["nifty"] <= 0]
    print(f"\n  NIFTY rising 10:10->close : n={len(up):3d}  "
          f"win={100*(up['net']>0).mean():5.1f}%  net=Rs{up['net'].sum():>10,.0f}")
    print(f"  NIFTY falling 10:10->close: n={len(dn):3d}  "
          f"win={100*(dn['net']>0).mean():5.1f}%  net=Rs{dn['net'].sum():>10,.0f}")
    print("  (a long-only momentum rule that only works in up-markets is a beta bet)")

    # ------------------------------------------------------------- k=2 compare
    section("5. k=2 SIZING (2 x Rs1,00,000) -- the practical alternative")
    s2 = summ(run_cfg(d, alld, CFG_K2))
    df2 = run_cfg(d, alld, CFG_K2)
    dd2 = (df2.groupby("date")["net"].sum().sort_index().cumsum()
           .pipe(lambda e: e - e.cummax()))
    print(f"  n={s2['n']}  win={s2['win']}%  net=Rs{s2['net']:,.0f}  "
          f"bps={s2['bps']}  t={s2['t']}")
    print(f"  max drawdown Rs{dd2.min():,.0f}  (vs Rs{dd.min():,.0f} at k=1)")
    pc2 = picks_with_context(d, alld, CFG_K2)
    pc2["pct_of_bar"] = 100 * CFG_K2["notional"] / pc2["bar_turnover"]
    print(f"  Rs1L as % of entry bar: median {pc2['pct_of_bar'].median():.2f}%, "
          f"p95 {pc2['pct_of_bar'].quantile(0.95):.2f}%")


def max_streak(daily):
    best = cur = 0
    for v in daily.values:
        cur = cur + 1 if v < 0 else 0
        best = max(best, cur)
    return best


if __name__ == "__main__":
    main()
