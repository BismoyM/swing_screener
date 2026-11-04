"""
explore_is.py -- IN-SAMPLE ONLY diagnostics for OI build-up signals (2021-01-01..2023-12-31).

For every F&O stock-day t (universe: futures present, not a new entrant, not in exclusion
run-off) classify on k-day windows (k = 1, 5, 20):
    price  r_k = log change of the continuous front future over k days
    OI     o_k = log change of chain-linked aggregate OI (all expiries) over k days
    LB: r>0,o>0   SB: r<0,o>0   SC: r>0,o<0   LU: r<0,o<0
Forward return = open(t+1) -> open(t+1+h) of the continuous front future, h = 1,5,10,20,
demeaned cross-sectionally (equal-weight universe mean that day).  Only forward windows that
END inside IS are used.  t-stats: Newey-West (lag h) on the daily series of group means.

  HOME=/root/Bismoy_new/bismoy /root/Bismoy_new/bismoy/swing_screener/venv/bin/python3 explore_is.py
"""
import sys

import numpy as np
import pandas as pd

from oi_panel import load_panel

IS_END = pd.Timestamp("2023-12-31")
KS = (1, 5, 20)
HS = (1, 5, 10, 20)


def nw_t(x, lag):
    x = pd.Series(x).dropna().values
    n = len(x)
    if n < 30:
        return np.nan
    m = x.mean()
    e = x - m
    v = e @ e / n
    for L in range(1, lag + 1):
        w = 1 - L / (lag + 1)
        v += 2 * w * (e[L:] @ e[:-L]) / n
    return m / np.sqrt(v / n) if v > 0 else np.nan


def features(P):
    lcc = np.log(P["CC"])
    loi = np.log(P["OIR"])
    lon = np.log(P["ON"])
    univ = P["OI"].notna() & P["CC"].notna() & ~P["NEW"] & ~P["PHASE"]
    R = {k: lcc.rolling(k, min_periods=k).sum() for k in KS}
    O = {k: loi.rolling(k, min_periods=k).sum() for k in KS}
    # forward open->open log returns
    L = lcc.fillna(0).cumsum()
    V = lcc.notna().astype(int).cumsum()
    F = {}
    for h in HS:
        f = (L.shift(-h) - L) - lon.shift(-1) + lon.shift(-1 - h)
        ok = (V.shift(-h) - V) == h
        F[h] = f.where(ok)
    return univ, R, O, F


def main():
    P = load_panel()
    univ, R, O, F = features(P)
    dates = P["dates"]
    is_mask = pd.Series(dates <= IS_END, index=dates)
    out = []
    for h in HS:
        f = F[h].where(univ)
        # forward window must end in IS: t + 1 + h <= last IS date
        last_ok = dates[dates <= IS_END][-1]
        pos = pd.Series(np.arange(len(dates)), index=dates)
        end_ok = pd.Series([(i + 1 + h) < len(dates) and dates[min(i + 1 + h, len(dates) - 1)] <= last_ok
                            for i in range(len(dates))], index=dates)
        f = f[end_ok & is_mask]
        fx = f.sub(f.mean(axis=1), axis=0)          # cross-sectional excess
        for k in KS:
            r, o = R[k].reindex(fx.index), O[k].reindex(fx.index)
            grp = {"LB": (r > 0) & (o > 0), "SB": (r < 0) & (o > 0),
                   "SC": (r > 0) & (o < 0), "LU": (r < 0) & (o < 0)}
            daily = {g: fx.where(m).mean(axis=1) for g, m in grp.items()}
            share = {g: m.where(fx.notna()).sum().sum() / fx.notna().sum().sum() for g, m in grp.items()}
            row = dict(k=k, h=h)
            for g in grp:
                row[f"{g}_bp"] = round(daily[g].mean() * 1e4, 1)
                row[f"{g}_t"] = round(nw_t(daily[g], h), 2)
            for a, b in (("LB", "SB"), ("LB", "SC"), ("SB", "LU"), ("SC", "LU")):
                d = daily[a] - daily[b]
                row[f"{a}-{b}_bp"] = round(d.mean() * 1e4, 1)
                row[f"{a}-{b}_t"] = round(nw_t(d, h), 2)
            row["shares"] = "/".join(f"{share[g]*100:.0f}" for g in grp)
            out.append(row)
    t = pd.DataFrame(out)
    pd.set_option("display.width", 250)
    pd.set_option("display.max_columns", 40)
    print("IS quadrant forward excess returns (bp per holding period), NW t-stats")
    print(t.to_string(index=False))

    # 3x3 terciles of price change x OI change (k=5, k=20), forward h=5,10,20
    print("\nIS 3x3 sorts: rows = price-change tercile (1 low..3 high), cols = OI-change tercile")
    for k in (1, 5, 20):
        for h in (5, 20):
            f = F[h].where(univ)
            end_ok = pd.Series([(i + 1 + h) < len(dates) and dates[min(i + 1 + h, len(dates) - 1)] <= IS_END
                                for i in range(len(dates))], index=dates)
            f = f[end_ok]
            fx = f.sub(f.mean(axis=1), axis=0)
            r = R[k].reindex(fx.index).where(fx.notna())
            o = O[k].reindex(fx.index).where(fx.notna())
            rq = r.rank(axis=1, pct=True)
            oq = o.rank(axis=1, pct=True)
            tab = np.zeros((3, 3)); tt = np.zeros((3, 3))
            for i in range(3):
                for j in range(3):
                    m = (rq > i / 3) & (rq <= (i + 1) / 3) & (oq > j / 3) & (oq <= (j + 1) / 3)
                    d = fx.where(m).mean(axis=1)
                    tab[i, j] = d.mean() * 1e4
                    tt[i, j] = nw_t(d, h)
            print(f"k={k} h={h}  bp:\n{np.round(tab,1)}\n  t:\n{np.round(tt,2)}")


if __name__ == "__main__":
    sys.exit(main())
