import sys; sys.path.insert(0,'.'); from bt import *
OS=(pd.Timestamp('2024-01-01'),pd.Timestamp('2026-09-30')); Y=2.72
IS=(pd.Timestamp('2021-01-01'),pd.Timestamp('2023-12-31'))
sel=('12m',0.1,0.05,10)
out={}
for cost in (0.001,0.002,0.003):
    tr,sig=run(*sel,cost=cost,start=OS[0],end=OS[1]); out[cost]=stats(tr,Y)
tr,sig=run(*sel,start=OS[0],end=OS[1]); tr.to_csv('oos_trades.csv',index=False)
print('OOS',out)
from collections import Counter
rand=Counter(sig); rng=np.random.default_rng(7); base=tr.net.sum(); draws=[]
for k in range(200):
    rt,_=run(*sel,rand=rand,rng=rng,start=OS[0],end=OS[1]); draws.append(rt.net.sum() if len(rt) else 0)
p=(np.sum(np.array(draws)>=base)+1)/201; print('random p',p,'median draw',np.median(draws)/1e6/Y*100)
rows=[]
for M,Q,S,H in itertools.product(['12m','3m'],[0.1,0.2],[0.05,0.08],[5,10,20]):
    t2,_=run(M,Q,S,H,start=OS[0],end=OS[1]); s=stats(t2,Y); s.update(M=M,Q=Q,S=S,H=H); rows.append(s)
g=pd.DataFrame(rows); g.to_csv('oos_grid.csv',index=False)
nb=g[((g.M!=sel[0]).astype(int)+(g.Q!=sel[1])+(g.S!=sel[2])+(g.H!=sel[3]))==1]
print('plateau',(nb.pct_yr>0).mean(), 'grid positive OOS',(g.pct_yr>0).mean()); print(g.to_string())
json.dump(dict(oos=out,p=p,plateau=float((nb.pct_yr>0).mean())),open('oos_summary.json','w'),default=str)
