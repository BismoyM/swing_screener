"""
midmonth.py -- does letting the momentum book BUY mid-month (as soon as NIFTY recovers above its 200-DMA)
beat waiting for the next month-end decision?  ai_assisted: true

PRE-REGISTERED (2026-11-10, before any run):
  base   = live rule: month-end decision only (12m return, top 10, buffer 10, NIFTY>SMA200, next-close fills, 0.2%/side)
  variant= same, but in a month whose decision was RISK_OFF, check every close; on the first day where NIFTY has closed
           above SMA200 * (1+band) for `confirm` consecutive days, pick the top 10 by 12m return AS OF THAT DAY and buy
           at the NEXT close; hold until the next month-end decision (which may sell everything again).
  grid   = confirm in {1, 3, 5} x band in {0, 1%}  (6 variants)
  cash   = 6%/yr on uninvested cash for base and variants alike (the live book earns it)
  judge  = OOS 2024-01..2026-09 CAGR, max drawdown, Sharpe vs base; IS 2021-23 also shown.
  adopt only if: OOS CAGR >= base AND OOS maxDD no worse than base by > 1 pt AND IS CAGR >= base - 1 pt,
           and at least 4 of 6 variants are not worse than base OOS (plateau).
  cd research_lab/momentum_midmonth && HOME=/root/Bismoy_new/bismoy ../../venv/bin/python3 -B midmonth.py
"""
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "momentum_enhance"))
import mom_enhance as me  # noqa: E402

COST, CASH_Y = me.COST, 0.06
SIG, TOP, BUF, L = ("ret", 252), 10, 10, 200


def run(D, confirm=None, band=0.0):
    n = len(D.dates)
    cash_d = (1 + CASH_Y) ** (1 / 252) - 1
    nif, sma = D.nifty.values, D.sma[L].values
    dec = D.dec_idx
    daily = np.zeros(n)
    invested = np.zeros(n, dtype=bool)
    w, prev, trades = {}, [], 0          # w = current weights (drifted), {} = cash

    def rebalance(i_sig, i_fill, names):
        nonlocal w, prev, trades
        w_new = {s: 1.0 / len(names) for s in names} if names else {}
        turn = sum(abs(w_new.get(s, 0) - w.get(s, 0)) for s in set(w_new) | set(w))
        trades += sum(1 for s in w_new if s not in w)
        daily[i_fill] = (1 + daily[i_fill]) * (1 - turn * COST) - 1
        w, prev = w_new, names

    for k, i_dec in enumerate(dec):
        i_end = dec[k + 1] + 1 if k + 1 < len(dec) else n - 1      # next decision's fill row
        on = nif[i_dec] > sma[i_dec]
        names = me.select(D.score(i_dec, SIG), prev, TOP, BUF) if on else []
        rebalance(i_dec, i_dec + 1, names)
        entered = bool(names)
        run_len = 0
        for t in range(i_dec + 1, i_end):
            # 1) P&L of day t+1 from holdings held at close t
            if w:
                p0 = D.Pf.iloc[t][list(w)].values
                p1 = D.Pf.iloc[t + 1][list(w)].values
                rel = p1 / p0
                val = np.array(list(w.values()))
                gross = float(val @ rel)
                daily[t + 1] = (1 + daily[t + 1]) * gross - 1
                w = {s: val[j] * rel[j] / gross for j, s in enumerate(w)}
                invested[t + 1] = True
            else:
                daily[t + 1] = (1 + daily[t + 1]) * (1 + cash_d) - 1
            # 2) mid-month entry check on close t (fill at close t+1 is applied by the NEXT loop step's cost)
            if confirm and not entered and t + 1 < i_end:
                run_len = run_len + 1 if nif[t] > sma[t] * (1 + band) else 0
                if run_len >= confirm:
                    nm = me.select(D.score(t, SIG), prev, TOP, BUF)
                    if nm:
                        rebalance(t, t + 1, nm)
                        entered = True
    first = dec[0] + 1
    return pd.Series(daily[first:], index=D.dates[first:]), trades, invested[first:].mean()


def stats(r):
    if len(r) < 20:
        return dict(cagr=np.nan, maxdd=np.nan, sharpe=np.nan)
    eq = (1 + r).cumprod()
    yrs = len(r) / 247.0
    return dict(cagr=100 * (eq.iloc[-1] ** (1 / yrs) - 1), maxdd=100 * (eq / eq.cummax() - 1).min(),
                sharpe=r.mean() / r.std() * np.sqrt(247) if r.std() > 0 else np.nan)


def main():
    D = me.Data(adjusted=True)
    rows = []
    cfgs = [("base", None, 0.0)] + [(f"confirm{c}_band{int(b * 100)}", c, b) for c in (1, 3, 5) for b in (0.0, 0.01)]
    for name, c, b in cfgs:
        r, tr, inv = run(D, c, b)
        row = dict(config=name, trades=tr, invested_pct=round(100 * inv, 1))
        for tag, (a, z) in (("IS", me.IS), ("OOS", me.OOS)):
            s = stats(r.loc[a:z])
            row.update({f"{tag}_{k}": round(v, 2) for k, v in s.items()})
        yr = (1 + r).groupby(r.index.year).prod() - 1
        row.update({f"y{y}": round(100 * v, 1) for y, v in yr.items()})
        rows.append(row)
        print(row, flush=True)
    df = pd.DataFrame(rows)
    df.to_csv(os.path.join(HERE, "results.csv"), index=False)
    base = df.iloc[0]
    v = df.iloc[1:]
    ok = v[(v.OOS_cagr >= base.OOS_cagr) & (v.OOS_maxdd >= base.OOS_maxdd - 1)]
    print("\nvariants not worse than base OOS:", len(ok), "of", len(v))
    pd.set_option("display.width", 250)
    print(df.to_string(index=False))


if __name__ == "__main__":
    main()
