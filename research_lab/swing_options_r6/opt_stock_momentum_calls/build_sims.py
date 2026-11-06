"""build_sims.py -- simulate every (symbol, month, structure) call debit spread for regime-on months.
ai_assisted: true.  Outcome-agnostic: selection happens in analyze.py.
Run: cd /root/Bismoy_new/bismoy/swing_screener && HOME=/root/Bismoy_new/bismoy nice -n 10 venv/bin/python3 -B \
     research_lab/swing_options_r6/opt_stock_momentum_calls/build_sims.py
"""
import os, sys, gc, itertools
import numpy as np, pandas as pd
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "options_r5", "kit"))
import optkit as ok

px = pd.read_parquet(ok.ADJ_CLOSE)
nifty = px["NIFTY"]
sma = nifty.rolling(200).mean()
stocks = px.drop(columns=[c for c in px.columns if c in ok.INDICES + ok.SKIP_SYMBOLS])
dates = px.index
mom = stocks / stocks.shift(252) - 1.0

months = pd.Series(dates, index=dates).groupby(dates.to_period("M")).first()
decisions = []
for D in months.values:
    i = dates.get_loc(D)
    if i < 253:
        continue
    prev = dates[i - 1]
    if not (nifty.iloc[i - 1] > sma.iloc[i - 1]):
        continue
    d = pd.Timestamp(D).strftime("%Y-%m-%d")
    if d > "2026-09-10":
        continue
    m = mom.iloc[i - 1].dropna()
    decisions.append((d, m))
print("regime-on decision months:", len(decisions), flush=True)

STRUCT = list(itertools.product([0.0, 0.03], [0.05, 0.10], [None, 0.5, 0.75], [1.0, 2.0]))
rows = []
syms = [s for s in stocks.columns if os.path.exists(ok.chain_path(s))]
for n, s in enumerate(syms):
    ch = ok.Chain(s)
    for d, m in decisions:
        if s not in m.index or d not in ch.date_set:
            continue
        end = ok.IS_RANGE[1] if d <= ok.IS_RANGE[1] else ok.OOS_RANGE[1]
        e = ch.front(d)
        if e is None:
            continue
        if ok.n_sessions(d, e) <= ok.STOCK_FORCED_EXIT:
            e = ch.next_monthly(d)
            if e is None:
                continue
        day = ch.day(d, e)
        if day.empty:
            continue
        calls = day[day["o"].values == 0]
        S = float(np.nanmedian(calls["s_pcp"].values)) if len(calls) else np.nan
        if not np.isfinite(S):
            continue
        for (ml, w, pt, sm) in STRUCT:
            lo = ok.pick_strike(day, 0, target_strike=S * (1 + ml))
            if lo is None:
                continue
            hi = ok.pick_strike(day, 0, target_strike=S * (1 + ml + w), beyond=float(lo["K"]), direction=1)
            if hi is None:
                continue
            cand = dict(entry_date=d, symbol=s, legs=[(e, float(lo["K"]), "CE", 1), (e, float(hi["K"]), "CE", -1)])
            r = ok.simulate(ch, [cand], dict(pt=pt, slip_mult=sm, end_date=end))[0]
            if not r["ok"]:
                continue
            lot = r["lot"]
            rows.append(dict(symbol=s, d=d, ml=ml, w=w, pt=-1 if pt is None else pt, slip=sm,
                             mom=float(m[s]), lot=lot, exit_date=r["exit_date"], exit_reason=r["exit_reason"],
                             debit=-r["credit"] * lot, max_loss=r["max_loss_unit"] * lot,
                             gross=r["gross_unit"] * lot, charges=ok.trade_charges(r, lot),
                             spot=S))
    del ch
    gc.collect()
    if n % 20 == 0:
        print(n, s, len(rows), flush=True)
df = pd.DataFrame(rows)
df["net"] = df["gross"] - df["charges"]
df.to_parquet(os.path.join(HERE, "sims.parquet"))
print("done", len(df))
