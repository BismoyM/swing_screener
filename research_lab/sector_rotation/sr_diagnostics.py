"""
sr_diagnostics.py -- is there a sector-MOMENTUM effect at all, separate from the
equal-weight tilt and the NIFTY 200-day regime filter?

  1. sanity: daily equity endpoint == compounded period returns (chosen config)
  2. equal-weight baselines WITH the regime filter (fair yardstick for *_reg configs)
  3. long-only winners minus losers: top-K vs bottom-K sector monthly spread,
     per lookback, IS and OOS (no regime filter, gross of costs -> pure signal)
  4. live mom12: which months differ between raw-panel and adjusted closes

  HOME=/root/Bismoy_new/bismoy venv/bin/python3 research_lab/sector_rotation/sr_diagnostics.py
"""
import os
import sys
import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import sector_rotation_backtest as S          # noqa: E402  (puts HERE first on sys.path)
import momentum_backtest as mb                # noqa: E402


def main():
    pd.set_option("display.width", 220)
    D = S.build_prices()
    stocks, nifty = D["stocks"], D["nifty"]
    pn = S.Panel(stocks, nifty, S.assign_sectors(stocks.columns, D["hint"]))
    n_cfg = 0

    # 1 sanity
    res, eq, _ = S.run(pn, 9, 4, False)
    print(f"[1] sanity L09_K4_noreg: daily-equity end {eq.iloc[-1]:.6f} vs prod(1+net) "
          f"{(1 + res['net']).prod():.6f}")

    # 2 EW baselines with regime filter
    print("\n[2] equal-weight baselines with the NIFTY 200d regime filter:")
    for label, w in (("EW all sectors", "sector_ew"), ("EW all stocks", "stock_ew")):
        r_, e_, _ = S.run(pn, 1, 99, True, weighting=w, universe_baseline=True)
        print("   " + S.fmt_row(S.summarize(f"baseline {label}, regime=True", r_, e_, nifty)))
        n_cfg += 1

    # 3 winners minus losers, gross, no regime
    print("\n[3] top-K minus bottom-K sector spread (gross, no regime), mean monthly % [t-stat]:")
    rows = []
    for L in S.GRID_L:
        for K in (2, 3, 4):
            top, _, _ = S.run(pn, L, K, False, pick="top")
            bot, _, _ = S.run(pn, L, K, False, pick="bottom")
            sp = top["gross"] - bot["gross"]
            row = dict(L=L, K=K)
            for tag, (a, b) in {"IS": (S.IS_START, S.OOS_START),
                                "OOS": (S.OOS_START, pd.Timestamp("2100-01-01"))}.items():
                x = sp[(sp.index >= a) & (sp.index < b)]
                row[f"{tag}_spread%"] = round(x.mean() * 100, 2)
                row[f"{tag}_t"] = round(x.mean() / x.std() * np.sqrt(len(x)), 2)
                row[f"{tag}_win%"] = round((x > 0).mean() * 100)
            rows.append(row)
            n_cfg += 1          # bottom-K portfolios are extra evaluations
    print(pd.DataFrame(rows).to_string(index=False))

    # 4 live mom12 raw vs adjusted
    raw_stocks, raw_nifty = mb.load()
    a = mb.run(raw_stocks, raw_nifty, lookback=12, skip=0, top=10, regime=True)
    b = mb.run(stocks, raw_nifty, lookback=12, skip=0, top=10, regime=True)
    d = pd.concat([a["strat"].rename("raw"), b["strat"].rename("adjusted")], axis=1)
    d["diff"] = d["adjusted"] - d["raw"]
    print("\n[4] live mom12 monthly returns, raw panel vs adjusted closes -- largest gaps:")
    print(d.reindex(d["diff"].abs().sort_values(ascending=False).index).head(10).round(4).to_string())
    # which held stocks drive the top gap month: re-derive holdings of raw run for that month
    me_dates = raw_stocks.groupby(raw_stocks.index.to_period("M")).apply(lambda g: g.index[-1])
    top_gap = d["diff"].abs().idxmax()
    k = list(me_dates).index(top_gap)
    dd, dn = me_dates.iloc[k - 1], me_dates.iloc[k]
    mom = raw_stocks.loc[dd] / raw_stocks.loc[me_dates.iloc[k - 13]] - 1
    live = raw_stocks.loc[dd].notna() & raw_stocks.loc[dn].notna()
    hold = mom[live].dropna().nlargest(10).index
    rr = (raw_stocks.loc[dn, hold] / raw_stocks.loc[dd, hold] - 1).round(3)
    print(f"   raw-run holdings for {dn.date()} and their RAW monthly returns:\n   {rr.to_dict()}")
    print(f"\nextra evaluations in this script: {n_cfg}")


if __name__ == "__main__":
    main()
