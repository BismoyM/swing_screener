from pead import *
R,H,S=.06,20,.06
t=trades_from(signals(R),H,S,.002); t.to_csv('chosen_trades.csv',index=False)
o=t[(t.entry>=OOS[0])&(t.entry<=OOS[1])]
s=stats(t,*OOS); print('OOS',s)
eq=o.sort_values('exit').set_index('exit').pnl.cumsum()+2e5; print('maxDD%',round(100*((eq.cummax()-eq)/eq.cummax()).max(),2))
m=o.groupby(o.exit.dt.to_period('M')).pnl.sum(); print('worst month',m.min(),m.idxmin(),'months',len(m))
B=base.values; rng=np.random.default_rng(7)
oi=set(np.nonzero((idx>=OOS[0])&(idx<=OOS[1]))[0])
pool={}
for i,j in zip(*np.nonzero(B[:-1])):
    if i+1 in oi: pool.setdefault(idx[i+1].to_period('M'),[]).append((i+1,j))
need=o.groupby(o.entry.dt.to_period('M')).size()
res=[]
for k in range(300):
    c=[]
    for mth,n in need.items():
        p=pool.get(mth,[]); 
        if not p: continue
        for q in rng.choice(len(p),min(len(p),n*3),replace=False): c.append((p[q][0],p[q][1],rng.random()))
    rt=trades_from(c,H,S,.002); rt=rt[rt.entry.dt.to_period('M').isin(need.index)]
    # trim to same count per month
    rt=rt.groupby(rt.entry.dt.to_period('M'),group_keys=False).apply(lambda g:g.head(int(need.get(g.name,0))))
    res.append(rt.pnl.sum())
res=np.array(res); print('random mean',res.mean(),'p',(res>=o.pnl.sum()).mean(), 'rand win', None)
