"""look_contract.py -- print per-day aggregates of one contract incl. rows with OI=0 (no P&L). ai_assisted: true"""
import sys, os
import pandas as pd, numpy as np
P = os.path.expanduser('~/gamma_lab_data/parquet/by_symbol')
sym, e, d0, d1 = sys.argv[1:5]
df = pd.read_parquet(f'{P}/{sym}.parquet', columns=['trade_date', 'expiry', 'strike', 'option_type', 'settle', 'volume_lots', 'oi_shares', 'oi_change_shares', 'lot_size'])
x = df[(df.expiry == e) & (df.trade_date >= d0) & (df.trade_date <= d1)]
g = x.groupby('trade_date').agg(rows=('strike', 'size'), rows_oi=('oi_shares', lambda s: int((s > 0).sum())), oi=('oi_shares', 'sum'),
                                chg=('oi_change_shares', 'sum'), vol=('volume_lots', 'sum'), lot=('lot_size', 'median'),
                                kmin=('strike', 'min'), kmax=('strike', 'max'))
pd.set_option('display.width', 200)
print(g.to_string())
for d in sorted(x.trade_date.unique())[:8]:
    y = x[x.trade_date == d].sort_values(['option_type', 'strike'])
    print(d, [(r.option_type, r.strike, r.oi_shares, r.oi_change_shares, r.volume_lots) for r in y.itertuples()][:14])
