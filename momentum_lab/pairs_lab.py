"""
pairs_lab.py -- same-sector pairs mean reversion on F&O stocks (2021-26 close panel).

Each January: within every config.SECTOR_MAP sector, rank F&O pairs by the
correlation of daily returns over the PREVIOUS 250 sessions; keep the top K.
Trade that calendar year: z = (log ratio - 60d mean) / 60d std. Enter when
|z| >= ENTRY (short the rich leg, long the cheap leg, equal rupees), exit when
z crosses 0 or after MAX_HOLD days. Cost COST_PCT per leg per side (futures).
Portfolio = K equal slots; daily return = average slot return (idle slot = 0).
"""
import os, sys, itertools
import numpy as np
import pandas as pd
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from momentum_backtest import load, SPLITS
import config

COST_PCT = 0.10


def pick_pairs(px, start, k):
    hist = px.loc[:start].iloc[-251:-1]
    rets = hist.pct_change().dropna(how="all")
    out = []
    for sector, names in config.SECTOR_MAP.items():
        names = [n for n in names if n in px.columns and hist[n].notna().all()]
        for a, b in itertools.combinations(names, 2):
            out.append((rets[a].corr(rets[b]), a, b))
    out.sort(reverse=True)
    return [(a, b) for c, a, b in out[:k] if c == c]


def trade_pair(px, a, b, start, end, entry, win, max_hold):
    lr = np.log(px[a] / px[b])
    z = (lr - lr.rolling(win).mean()) / lr.rolling(win).std()
    ra, rb = px[a].pct_change(), px[b].pct_change()
    days = px.loc[start:end].index
    pos, held, rets = 0, 0, pd.Series(0.0, index=days)
    for i, d in enumerate(days):
        if pos != 0:                         # P&L of position held from yesterday
            rets[d] += pos * (ra[d] - rb[d]) / 2
            held += 1
        zd = z.get(d, np.nan)
        # each leg is half the slot, so entering (or exiting) both legs costs COST_PCT of the slot
        if pos != 0 and (held >= max_hold or (pos == -1 and zd <= 0) or (pos == 1 and zd >= 0)):
            rets[d] -= COST_PCT / 100
            pos, held = 0, 0
        elif pos == 0 and zd == zd and abs(zd) >= entry:
            pos = -int(np.sign(zd))          # z>0: a is rich -> short a, long b
            rets[d] -= COST_PCT / 100
            held = 0
    return rets


def run(px, k, entry, win, max_hold):
    years = range(2021, 2027)
    parts = []
    for y in years:
        start, end = pd.Timestamp(f"{y}-01-01"), pd.Timestamp(f"{y}-12-31")
        if len(px.loc[:start]) < 260:
            continue
        pairs = pick_pairs(px, start, k)
        sl = [trade_pair(px, a, b, start, end, entry, win, max_hold) for a, b in pairs]
        parts.append(pd.concat(sl, axis=1).fillna(0).mean(axis=1))
    return pd.concat(parts)


def st(r):
    if r.empty:
        return "-"
    eq = (1 + r).cumprod(); yrs = len(r) / 252
    cagr = eq.iloc[-1] ** (1 / yrs) - 1; dd = (eq / eq.cummax() - 1).min()
    sh = r.mean() / r.std() * np.sqrt(252) if r.std() > 0 else 0
    return f"CAGR {cagr*100:5.1f}%  DD {dd*100:6.1f}%  Sharpe {sh:5.2f}"


def main():
    px, _ = load()
    print("trading starts 2022 (2021 is the first formation year)")
    for k, entry, win, mh in itertools.product((10, 20), (1.5, 2.0, 2.5), (20, 60), (10, 20)):
        r = run(px, k, entry, win, mh)
        print(f"K={k:2} entry={entry} win={win} hold={mh:2} | "
              f"IS(2022-23) {st(r.loc['2022':'2023'])} | OOS(2024-26) {st(r.loc['2024':])}", flush=True)


if __name__ == "__main__":
    main()
