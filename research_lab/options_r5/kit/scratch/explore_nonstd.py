"""explore_nonstd.py -- find first dates of non-round strikes per contract + oi_change semantics (no P&L). ai_assisted: true"""
import os, glob, sys
import numpy as np, pandas as pd
P = os.path.expanduser('~/gamma_lab_data/parquet/by_symbol')
out = []
for f in sorted(glob.glob(P + '/*.parquet')):
    sym = os.path.basename(f)[:-8]
    df = pd.read_parquet(f, columns=['trade_date', 'expiry', 'strike', 'oi_shares', 'oi_change_shares'])
    frac = np.abs(df.strike * 2 - np.round(df.strike * 2))   # not a multiple of 0.5
    ns = df[frac > 1e-6]
    if len(ns):
        g = ns.groupby('expiry').trade_date.min()
        for e, d in g.items():
            day = df[(df.expiry == e) & (df.trade_date == d)]
            tot = day.oi_shares.sum(); chg = day.oi_change_shares.sum()
            out.append((sym, e, d, len(ns[ns.expiry == e]), round(chg / tot, 3) if tot else np.nan))
r = pd.DataFrame(out, columns=['sym', 'expiry', 'first_nonround', 'n_rows_nonround', 'chg_over_oi_that_day'])
pd.set_option('display.width', 200); pd.set_option('display.max_rows', 500)
print(r.groupby(['sym', 'first_nonround']).agg(n_exp=('expiry', 'size'), rows=('n_rows_nonround', 'sum'), chg=('chg_over_oi_that_day', 'median')).to_string())
