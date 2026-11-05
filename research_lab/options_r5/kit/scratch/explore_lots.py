"""explore_lots.py -- structural scan of lot_size behaviour per contract (no P&L). ai_assisted: true"""
import os, glob
import numpy as np, pandas as pd
P = os.path.expanduser('~/gamma_lab_data/parquet/by_symbol')
rows = []
for f in sorted(glob.glob(P + '/*.parquet')):
    sym = os.path.basename(f)[:-8]
    df = pd.read_parquet(f, columns=['trade_date', 'expiry', 'lot_size', 'oi_shares', 'source'])
    g = df.groupby(['expiry', 'trade_date'])['lot_size'].agg(['min', 'max'])
    multi_in_day = int((g['min'] != g['max']).sum())
    per = df.groupby(['expiry', 'trade_date'])['lot_size'].median().reset_index()
    nlots = per.groupby('expiry')['lot_size'].nunique()
    nan_lot = float(df['lot_size'].isna().mean())
    # OI divisibility by the reported lot
    x = df[(df.oi_shares > 0) & df.lot_size.notna()]
    div = float((np.mod(x.oi_shares, x.lot_size) == 0).mean()) if len(x) else np.nan
    rows.append(dict(sym=sym, n_exp=len(nlots), exp_multi_lot=int((nlots > 1).sum()), multi_in_day=multi_in_day,
                     nan_lot=round(nan_lot, 4), oi_div=round(div, 4)))
r = pd.DataFrame(rows)
pd.set_option('display.width', 200); pd.set_option('display.max_rows', 400)
print(r.sort_values('exp_multi_lot', ascending=False).head(40).to_string(index=False))
print(r[['n_exp', 'exp_multi_lot', 'multi_in_day']].sum())
print('oi_div quantiles', r.oi_div.quantile([0, .01, .05, .5]).to_dict())
print('nan_lot>0:', r[r.nan_lot > 0][['sym', 'nan_lot']].to_string(index=False))
