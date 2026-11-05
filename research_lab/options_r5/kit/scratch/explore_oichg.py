"""explore_oichg.py -- OI / CHG_IN_OI consistency per contract-day as a re-strike detector (no P&L). ai_assisted: true"""
import os, sys
import numpy as np, pandas as pd
P = os.path.expanduser('~/gamma_lab_data/parquet/by_symbol')
allr = []
for sym in sys.argv[1:]:
    df = pd.read_parquet(f'{P}/{sym}.parquet', columns=['trade_date', 'expiry', 'oi_shares', 'oi_change_shares'])
    df = df[df.trade_date < df.expiry]
    g = df.groupby(['expiry', 'trade_date']).agg(oi=('oi_shares', 'sum'), chg=('oi_change_shares', 'sum')).reset_index()
    g = g.sort_values(['expiry', 'trade_date'])
    g['oi_prev'] = g.groupby('expiry').oi.shift(1)
    g['incons'] = (g.oi_prev - (g.oi - g.chg)) / g.oi_prev
    g['sym'] = sym
    allr.append(g.dropna(subset=['oi_prev']))
r = pd.concat(allr)
pd.set_option('display.width', 200)
print(r.incons.describe(percentiles=[.001, .01, .05, .5, .95, .99, .999]))
print(r.sort_values('incons', ascending=False).head(25).to_string(index=False))
print('n days incons>0.5:', int((r.incons > 0.5).sum()), 'of', len(r))
