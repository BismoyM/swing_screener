# ai_assisted: true -- structural, no-P&L exploration: signal frequency of R = iv_front/iv_next
import sys; sys.path.insert(0,'/root/Bismoy_new/bismoy/swing_screener/research_lab/options_r5/kit')
import optkit as ok, pandas as pd, numpy as np
f=ok.load_features('RELIANCE'); print(f.columns.tolist()); print(f.tail(3).T)
r=f.iv_front/f.iv_next; m=f.nsess_front.between(6,25)
print(r[m].describe()); print((r[m]>=1.1).mean(),(r[m]>=1.2).mean(),(r[m]>=1.3).mean())
u=ok.liquid_universe('2022-06-01',n=40); print(u.head(), len(u))
