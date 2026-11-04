import sys, os
sys.path.insert(0, '/root/Bismoy_new/bismoy/swing_screener/research_lab/intraday_power_hour')
import power_hour_lab as L
import pandas as pd, numpy as np
nifty = L.load_nifty()
print(nifty.loc['2026-04-01 14:00':'2026-04-01 14:30'])
rows=[]
for s in ['RELIANCE','TATAMOTORS','ADANIENT','BSE','DIXON','KAYNES','PERSISTENT','HAL','TRENT','POLYCAB']:
    p=os.path.join(L.CACHE, s+'.pkl')
    if not os.path.exists(p): print('missing',s); continue
    r=L.build_stock(s,p,nifty)
    print(s, 0 if r is None else len(r))
    if r: rows+=r
c=pd.DataFrame(rows)
pd.set_option('display.width',250); pd.set_option('display.max_columns',40)
print(c[['sym','day','dec_min','entry_min','ret','dist','rv60','n_30','n_day','entry','low30','base_stop','base_px','base_xm','base_why','ratchet_why','trail3_px','tgt2R_why','stop60_why']].head(12))
c.to_pickle('/root/Bismoy_new/bismoy/swing_screener/research_lab/intraday_power_hour/smoke_c.pkl')
