import pandas as pd, numpy as np, glob, os
from datetime import time as T
C='/root/Bismoy_new/bismoy/swing_screener/backtest_stockfi/cache_5m'
def load(s):
    d=pd.read_pickle(os.path.join(C,s+'.pkl'))
    d.index=d.index.tz_convert('Asia/Kolkata')
    d['date']=d.index.date; d['t']=d.index.time
    return d
full=[T(9,15)]
import datetime as dt
allt=[(dt.datetime(2000,1,1,9,15)+dt.timedelta(minutes=5*i)).time() for i in range(75)]
from collections import Counter
for s in ['__NIFTY50__','RELIANCE','TCS','HDFCBANK','ZYDUSLIFE','3MINDIA']:
    d=load(s)
    miss=Counter()
    for day,g in d.groupby('date'):
        ts=set(g.t)
        for x in allt:
            if x not in ts: miss[x]+=1
    print(s, len(d), dict(sorted(miss.items())))
# zero-volume bars in stocks within session
d=load('TCS'); print('zero vol bars TCS', (d.Volume==0).sum(), d[d.Volume==0].t.value_counts().head())
