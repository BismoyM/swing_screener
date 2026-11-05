# ai_assisted: true -- structural smoke test (no P&L printed): counts, widths, credits, margin, exit labels
import sys,time; sys.path.insert(0,'/root/Bismoy_new/bismoy/swing_screener/research_lab/options_r5/stk_event_crush')
import sec_lib as L, numpy as np, pandas as pd
t=time.time()
syms=L.all_symbols_in_window('2021-01-01','2023-12-31'); print('IS universe symbols',len(syms))
rows=[]; tails=[]
for s in ['RELIANCE','INFY','TATASTEEL','SBIN','HDFCBANK']:
    o,tl=L.run_symbol(s,'2021-01-01','2023-12-31'); tails+=tl
    for r in o: rows.append(dict(sym=s,struct=r['struct'],rx=r['rexit'],h=r['hold'],R=r['R'],credit=r['credit'],width=r['width_unit'],
        ml=r['max_loss_unit'],lot=r['lot'],margin_lot=r['margin_unit']*r['lot'],ml_lot=r['max_loss_unit']*r['lot'],nsess=r['nsess_entry']))
df=pd.DataFrame(rows); print(time.time()-t,'s'); print('signal days',len(tails))
print(df.groupby('struct')[['credit','width','ml_lot','margin_lot']].median())
print(df.groupby(['struct']).size())
print((df.ml_lot>15000).mean())
