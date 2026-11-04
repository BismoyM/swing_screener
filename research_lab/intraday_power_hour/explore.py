import pandas as pd, numpy as np, glob, os
C='/root/Bismoy_new/bismoy/swing_screener/backtest_stockfi/cache_5m'
def load(s):
    d=pd.read_pickle(os.path.join(C,s+'.pkl'))
    d.index=d.index.tz_convert('Asia/Kolkata')
    return d
n=load('__NIFTY50__')
n['date']=n.index.date; n['t']=n.index.time
g=n.groupby('date').size()
print('nifty days',len(g)); print(g.value_counts().head(10))
print('nifty short days', g[g<75])
print(n.t.min(), n.t.max())
r=load('RELIANCE'); r['date']=r.index.date; r['t']=r.index.time
gr=r.groupby('date').size(); print('rel days',len(gr)); print(gr.value_counts().head()); print(gr[gr<75])
print(r[r.date==pd.Timestamp('2026-09-18').date()].tail(12))
print(r[r.date==pd.Timestamp('2026-09-17').date()].tail(5))
print(sorted(set(r.t))[:3], sorted(set(r.t))[-3:])
