# ai_assisted: true -- timing of liquid_universe and Chain load; no P&L
import sys,time; sys.path.insert(0,'/root/Bismoy_new/bismoy/swing_screener/research_lab/options_r5/kit')
import optkit as ok
t=time.time(); ds=ok.data_dates('2021-01-01','2021-03-01'); 
for d in ds: ok.liquid_universe(d,n=40)
print(len(ds),time.time()-t)
t=time.time(); ch=ok.Chain('RELIANCE'); print('chain',time.time()-t, ch.kind)
