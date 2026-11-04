import pandas as pd, numpy as np
d=pd.read_pickle('/root/Bismoy_new/bismoy/swing_screener/backtest_stockfi/cache_5m/RELIANCE.pkl')
d.index=d.index.tz_convert('Asia/Kolkata').tz_localize(None)
pc = d.loc['2026-04-13'].Close.iloc[-1]; print('prev session last bar', d.loc['2026-04-13'].index[-1], pc)
day=d.loc['2026-04-15']
print('first bar', day.index[0])
dec=day.loc[:'2026-04-15 14:05']
print('dec close', dec.Close.iloc[-1], 'ret', dec.Close.iloc[-1]/pc-1, 'hod', dec.High.max(), 'dist', 1-dec.Close.iloc[-1]/dec.High.max())
print('low30 (13:40..14:05)', dec.Low.iloc[-6:].min(), dec.index[-6:].tolist()[0])
# rv60: last 12 bars volume vs avg of prior 10 sessions same slots
v12 = dec.Volume.iloc[-12:].sum()
slots = [t.time() for t in dec.index[-12:]]
prior_days = sorted(set(d.loc[:'2026-04-14'].index.normalize()))[-10:]
s=0
for t in slots:
    vals=[d.Volume.get(pd.Timestamp.combine(pd.Timestamp(x).date(), t), np.nan) for x in prior_days]
    s+=np.nanmean(vals)
print('rv60', v12/s)
print(day.loc['2026-04-15 14:10':'2026-04-15 15:15'])
