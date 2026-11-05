# ai_assisted: true -- assemble trades.csv, yearly.csv, monthly_last3y.csv for the pick
import sys,os,pandas as pd; H='/root/Bismoy_new/bismoy/swing_screener/research_lab/options_r5/stk_event_crush'; sys.path.insert(0,H)
import sec_lib as L; ok=L.ok
tr=[];dl=[]
for w in ('IS','OOS'):
    p=f'{H}/pick_{w}_s1_trades.csv'
    if os.path.getsize(p)>5: 
        try: tr.append(pd.read_csv(p))
        except Exception: pass
    try: dl.append(pd.read_csv(f'{H}/pick_{w}_s1_daily.csv'))
    except Exception: pass
T=pd.concat(tr) if tr else pd.DataFrame(); Dl=pd.concat(dl) if dl else pd.DataFrame()
T.to_csv(f'{H}/trades.csv',index=False); print(T.T if len(T) else 'no trades')
y=ok.yearly(T if len(T) else None, Dl if len(Dl) else None); 
y.to_csv(f'{H}/yearly.csv',index=False); print(y)
m=ok.monthly_last3y(T if len(T) else None,'2023-11','2026-09'); m.to_csv(f'{H}/monthly_last3y.csv',index=False); print(m.tail(3))
