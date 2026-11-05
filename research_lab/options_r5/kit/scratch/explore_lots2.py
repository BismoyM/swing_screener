"""explore_lots2.py -- per-contract lot change sequences (no P&L). ai_assisted: true"""
import os, sys
import numpy as np, pandas as pd
P = os.path.expanduser('~/gamma_lab_data/parquet/by_symbol')
for sym in sys.argv[1:]:
    df = pd.read_parquet(f'{P}/{sym}.parquet', columns=['trade_date', 'expiry', 'lot_size', 'oi_shares', 'strike'])
    per = df.groupby(['expiry', 'trade_date']).agg(lot=('lot_size', 'median'), n=('strike', 'size'), oi=('oi_shares', 'sum')).reset_index()
    print('=====', sym)
    for e, g in per.groupby('expiry'):
        if g['lot'].nunique() <= 1:
            continue
        g = g.sort_values('trade_date')
        ch = g[g['lot'] != g['lot'].shift(1)]
        seq = [(r.trade_date, r.lot, r.n) for r in ch.itertuples()]
        print(e, 'days', len(g), 'seq', seq)
