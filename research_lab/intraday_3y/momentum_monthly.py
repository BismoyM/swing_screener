"""
momentum_monthly.py -- the monthly momentum rotation (momentum_lab/momentum_paper.py rules: rank by 12-month
return, hold the top 10 equal-weight for a month, cash when NIFTY is below its 200-day average, 0.20% per side
on what is traded) month by month on Rs2L: picks, winning picks, return, value.

Two independent data sources, because each has a known weakness:
  F&O  = gamma_lab underlying_panel (F&O names incl. ones that later left F&O -> no survivorship bias), 2021-26
  ADJ  = the 4-year split-adjusted Angel 5-minute panel's daily closes (today's NIFTY 500 list -> survivorship
         bias in favour of momentum), 2022-10..2026-11, F&O names only for comparability
  HOME=/root/Bismoy_new/bismoy ../../venv/bin/python3 momentum_monthly.py
"""
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "momentum_lab"))
sys.path.insert(0, HERE)
import momentum_backtest as mb                                 # noqa: E402

TOP, LOOKBACK, MA, COST = 10, 252, 200, 0.0020
CAPITAL = 200_000.0


def split_adjust(px):
    """Back-adjust one-day drops that match a clean split/bonus ratio (1:2, 1:3, 1:4, 1:5, 1:10 within 6%) --
    the raw F&O closes are unadjusted (MCX's 1:5 split in Jan 2026 showed as -80% in a day). Returns the adjusted
    panel and the list of adjustments made."""
    px = px.sort_index().copy()
    made = []
    for sym in px.columns:
        s = px[sym]
        r = s / s.ffill().shift(1)
        for day in r.index[(r < 0.6).fillna(False)]:
            ratio = float(r.loc[day])
            for k in (2, 3, 4, 5, 10):
                if abs(ratio * k - 1) <= 0.06:
                    px.loc[px.index < day, sym] = px.loc[px.index < day, sym] / k
                    made.append((sym, str(day.date()), f"1:{k}", round(ratio, 3)))
                    break
    return px, made


def rotate(px, nifty):
    """px: daily closes (date x symbol). Month-end rebalance on the last trading day of each month."""
    px = px.sort_index()
    me = px.groupby(px.index.to_period("M")).apply(lambda g: g.index[-1])
    ma = nifty.rolling(MA).mean()
    rows, hold = [], set()
    for i in range(len(me) - 1):
        d, nxt = me.iloc[i], me.iloc[i + 1]
        loc = px.index.get_loc(d)
        if loc < LOOKBACK:
            continue
        mom = (px.iloc[loc] / px.iloc[loc - LOOKBACK] - 1)
        live = px.loc[d].notna() & px.loc[nxt].notna()
        mom = mom[live].dropna()
        risk_on = bool(nifty.loc[d] > ma.loc[d]) if np.isfinite(ma.loc[d]) else False
        new = set(mom.nlargest(TOP).index) if risk_on and len(mom) >= TOP else set()
        traded = len(new ^ hold) / TOP
        r = (px.loc[nxt, list(new)] / px.loc[d, list(new)] - 1) if new else pd.Series(dtype=float)
        gross = float(r.mean()) if len(r) else 0.0
        net = gross - traded * COST
        rows.append(dict(month=str(nxt.to_period("M")), picks=len(new), winners=int((r > 0).sum()),
                         changed=len(new - hold), ret=net, nifty=float(nifty.loc[nxt] / nifty.loc[d] - 1),
                         risk_on=risk_on))
        hold = new
    t = pd.DataFrame(rows).set_index("month")
    t["value_on_2L"] = (CAPITAL * (1 + t["ret"]).cumprod()).round(0)
    return t


def yearly(t):
    y = t.index.str[:4]
    g = t.groupby(y)
    out = pd.DataFrame({"months": g.size(), "months_invested": g["picks"].apply(lambda s: int((s > 0).sum())),
                        "picks": g["picks"].sum(), "win_picks%": (100 * g["winners"].sum() / g["picks"].sum().clip(lower=1)).round(1),
                        "pos_months": g["ret"].apply(lambda s: int((s > 0).sum())),
                        "return%": (100 * g["ret"].apply(lambda s: (1 + s).prod() - 1)).round(1),
                        "nifty%": (100 * g["nifty"].apply(lambda s: (1 + s).prod() - 1)).round(1)})
    out["2L_becomes"] = (CAPITAL * (1 + out["return%"] / 100)).round(0)
    return out


def adj_panel_closes():
    import kit
    data = kit.load()
    last = np.full((data.D, data.S), np.nan, dtype=np.float64)
    for d in range(data.D):
        c = np.asarray(data.C[d], dtype=np.float64)
        ok = ~np.isnan(c)
        idx = np.where(ok.any(0), c.shape[0] - 1 - np.argmax(ok[::-1], axis=0), -1)
        last[d] = np.where(idx >= 0, c[np.clip(idx, 0, c.shape[0] - 1), np.arange(data.S)], np.nan)
    px = pd.DataFrame(last, index=pd.to_datetime(data.dates), columns=data.syms)
    nc = np.array([np.asarray(data.NC[d])[~np.isnan(data.NC[d])][-1] if (~np.isnan(data.NC[d])).any() else np.nan
                   for d in range(data.D)])
    return px, pd.Series(nc, index=px.index)


if __name__ == "__main__":
    pd.set_option("display.width", 200)
    stocks, nifty = mb.load()
    stocks, made = split_adjust(stocks)
    print(f"split/bonus adjustments ({len(made)}):", made)
    t = rotate(stocks, nifty)
    t.to_csv(os.path.join(HERE, "momentum_monthly_fo.csv"))
    print("F&O panel (no survivorship bias)", stocks.index.min().date(), "..", stocks.index.max().date())
    print(t.to_string())
    print(yearly(t).to_string())
    fo = set(stocks.columns)
    px, n2 = adj_panel_closes()
    px = px[[c for c in px.columns if c in fo]]
    t2 = rotate(px, n2)
    t2.to_csv(os.path.join(HERE, "momentum_monthly_adj.csv"))
    print("\nADJ panel (split-adjusted Angel data, F&O names on today's NIFTY 500 list)", px.index.min().date(), "..", px.index.max().date())
    print(yearly(t2).to_string())
    both = t[["ret"]].join(t2[["ret"]], lsuffix="_fo", rsuffix="_adj", how="inner")
    print("\noverlap months:", len(both), "| corr of monthly returns:", round(both.corr().iloc[0, 1], 3),
          "| mean abs gap:", round((both.ret_fo - both.ret_adj).abs().mean() * 100, 2), "pts")
