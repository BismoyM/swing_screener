"""
factor_lab.py -- test cross-sectional stock strategies on the 2021-26 F&O close panel.

Every strategy: at each rebalance date rank the live F&O universe by a score,
hold the top N equal-weight until the next rebalance, optional "cash when NIFTY
< 200d avg" filter, COST_PCT per side on traded fraction. Reports IS/OOS CAGR,
max DD, Sharpe next to NIFTY, so a strategy only counts if it beats NIFTY in both.

  HOME=/root/Bismoy_new/bismoy venv/bin/python3 momentum_lab/factor_lab.py
"""
import os, itertools
import numpy as np
import pandas as pd
from momentum_backtest import load, stats, SPLITS

COST_PCT = 0.20


def rebalance_dates(idx, freq):
    s = pd.Series(idx, index=idx)
    return list(s.groupby(idx.to_period(freq)).last())


def score_fn(name, px, d, lb):
    hist = px.loc[:d]
    if len(hist) < max(lb, 260):
        return None
    if name == "lowvol":          # lowest daily-return volatility over lb days -> highest score
        return -hist.iloc[-lb:].pct_change().std()
    if name == "hi52":            # closeness to 52-week high
        return hist.iloc[-1] / hist.iloc[-252:].max()
    if name == "reversal":        # biggest losers over lb days
        return -(hist.iloc[-1] / hist.iloc[-1 - lb] - 1)
    if name == "mom12":
        return hist.iloc[-1] / hist.iloc[-253] - 1
    if name == "lowvol_mom":      # momentum among the calmer half
        vol = hist.iloc[-60:].pct_change().std()
        mom = hist.iloc[-1] / hist.iloc[-253] - 1
        return mom.where(vol <= vol.median())
    raise ValueError(name)


def run(px, nifty, name, lb, top, freq, regime):
    dates = rebalance_dates(px.index, freq)
    ma = nifty.rolling(200).mean()
    prev, rows = set(), []
    for d, dn in zip(dates[:-1], dates[1:]):
        sc = score_fn(name, px, d, lb)
        if sc is None:
            continue
        live = px.loc[d].notna() & px.loc[dn].notna()
        sc = sc[live].dropna()
        on = (not regime) or nifty.loc[d] > ma.loc[d]
        hold = set(sc.nlargest(top).index) if on and len(sc) >= top else set()
        turn = len(hold ^ prev) / top
        g = (px.loc[dn, list(hold)] / px.loc[d, list(hold)] - 1).mean() if hold else 0.0
        rows.append((dn, g - turn * COST_PCT / 100, nifty.loc[dn] / nifty.loc[d] - 1))
        prev = hold
    return pd.DataFrame(rows, columns=["date", "strat", "nifty"]).set_index("date")


def annualize_stats(r, per_year):
    if r.empty:
        return dict(cagr=np.nan, maxdd=np.nan, sharpe=np.nan)
    eq = (1 + r).cumprod()
    yrs = len(r) / per_year
    return dict(cagr=round((eq.iloc[-1] ** (1 / yrs) - 1) * 100, 1),
                maxdd=round((eq / eq.cummax() - 1).min() * 100, 1),
                sharpe=round(r.mean() / r.std() * np.sqrt(per_year), 2) if r.std() > 0 else 0)


def main():
    px, nifty = load()
    configs = []
    for lb in (60, 120, 250):
        for top in (10, 20):
            for reg in (True, False):
                configs.append(("lowvol", lb, top, "M", reg))
    for top in (10, 20):
        for reg in (True, False):
            configs.append(("hi52", 0, top, "M", reg))
            configs.append(("lowvol_mom", 0, top, "M", reg))
            configs.append(("mom12", 0, top, "M", reg))
    for lb in (5, 10):
        for top in (10, 20):
            for reg in (True, False):
                configs.append(("reversal", lb, top, "W", reg))
    out = []
    for name, lb, top, freq, reg in configs:
        r = run(px, nifty, name, lb, top, freq, reg)
        py = 12 if freq == "M" else 52
        row = dict(strategy=name, lb=lb, top=top, freq=freq, regime=reg)
        for sp, (a, b) in SPLITS.items():
            s = annualize_stats(r.loc[a:b, "strat"], py)
            n = annualize_stats(r.loc[a:b, "nifty"], py)
            row[f"{sp} CAGR"] = s["cagr"]; row[f"{sp} DD"] = s["maxdd"]
            row[f"{sp} Shp"] = s["sharpe"]; row[f"{sp} NIFTY"] = n["cagr"]
        row["beats_both"] = (row["IS 2021-23 CAGR"] > row["IS 2021-23 NIFTY"]) and \
                            (row["OOS 2024-26 CAGR"] > row["OOS 2024-26 NIFTY"])
        out.append(row)
        print(row, flush=True)
    t = pd.DataFrame(out)
    t.to_csv(os.path.join(os.path.dirname(os.path.abspath(__file__)), "factor_grid.csv"), index=False)
    pd.set_option("display.width", 250)
    print("\n", t.sort_values(["strategy", "OOS 2024-26 Shp"], ascending=[True, False]).to_string(index=False))


if __name__ == "__main__":
    main()
