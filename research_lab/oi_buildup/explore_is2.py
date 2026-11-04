"""
explore_is2.py -- IN-SAMPLE ONLY: daily cross-sectional rank ICs of OI-change signals vs
forward open->open excess returns, per IS year, to judge stability before any portfolio.

Signals (k-day windows):
  oi      : rank of k-day aggregate-OI log change
  oi|up   : same, computed only among stocks with r_k > 0 (LB vs SC)
  oi|dn   : same, among r_k < 0 (SB vs LU)
  oi_res  : OI change residualised on price change (cross-sectional OLS each day)
  px      : rank of k-day price change (reference: momentum / reversal)
  buildup : sign(r_k) * rank(o_k)  -- "bullish build-up" score (LB high, SB low)

  HOME=/root/Bismoy_new/bismoy /root/Bismoy_new/bismoy/swing_screener/venv/bin/python3 explore_is2.py
"""
import numpy as np
import pandas as pd

from oi_panel import load_panel
from explore_is import nw_t

IS_END = pd.Timestamp("2023-12-31")


def rank_ic(sig, fwd):
    s = sig.where(fwd.notna())
    f = fwd.where(s.notna())
    rs = s.rank(axis=1)
    rf = f.rank(axis=1)
    rs = rs.sub(rs.mean(axis=1), axis=0)
    rf = rf.sub(rf.mean(axis=1), axis=0)
    num = (rs * rf).sum(axis=1)
    den = np.sqrt((rs ** 2).sum(axis=1) * (rf ** 2).sum(axis=1))
    ic = num / den
    ic[s.notna().sum(axis=1) < 30] = np.nan
    return ic


def main():
    P = load_panel()
    dates = P["dates"]
    lcc = np.log(P["CC"]); loi = np.log(P["OIR"]); lon = np.log(P["ON"])
    univ = P["OI"].notna() & P["CC"].notna() & ~P["NEW"] & ~P["PHASE"]
    L = lcc.fillna(0).cumsum(); V = lcc.notna().astype(int).cumsum()
    rows = []
    for h in (1, 5, 10, 20):
        f = (L.shift(-h) - L) - lon.shift(-1) + lon.shift(-1 - h)
        f = f.where(((V.shift(-h) - V) == h) & univ)
        idx = np.arange(len(dates))
        end_ok = pd.Series([(i + 1 + h) < len(dates) and dates[i + 1 + h] <= IS_END for i in idx], index=dates)
        f = f[end_ok]
        for k in (1, 5, 10, 20, 40):
            r = lcc.rolling(k, min_periods=k).sum().reindex(f.index)
            o = loi.rolling(k, min_periods=k).sum().reindex(f.index)
            ro = o.rank(axis=1, pct=True) - 0.5
            # residualise o on r each day
            rc = r.sub(r.mean(axis=1), axis=0).where(o.notna())
            oc = o.sub(o.mean(axis=1), axis=0).where(r.notna())
            beta = (rc * oc).sum(axis=1) / (rc ** 2).sum(axis=1)
            ores = oc - rc.mul(beta, axis=0)
            sigs = {"oi": o, "oi|up": o.where(r > 0), "oi|dn": o.where(r < 0), "oi_res": ores,
                    "px": r, "buildup": np.sign(r) * (ro + 0.5)}
            for name, s in sigs.items():
                ic = rank_ic(s, f)
                row = dict(h=h, k=k, sig=name, IC=round(ic.mean() * 100, 2), t=round(nw_t(ic, h), 2))
                for y in (2021, 2022, 2023):
                    row[str(y)] = round(ic[ic.index.year == y].mean() * 100, 2)
                rows.append(row)
    t = pd.DataFrame(rows)
    pd.set_option("display.width", 200)
    pd.set_option("display.max_rows", 500)
    print("IS daily rank IC (x100) of signal vs forward open->open excess return; NW t (lag h)")
    print(t.to_string(index=False))


if __name__ == "__main__":
    main()
