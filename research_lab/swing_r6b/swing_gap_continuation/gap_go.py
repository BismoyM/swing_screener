import json, numpy as np, pandas as pd, itertools
L='/root/Bismoy_new/bismoy/swing_screener/research_lab/'
d=pd.read_pickle(L+'intraday_3y/fo_daily_adj.pkl')
O,H,Lo,C=[d[k] for k in ('open','high','low','close')]
tv=pd.read_parquet(L+'options_r5/kit/features/_turnover_panel.parquet'); tv['date']=pd.to_datetime(tv['date']); tv=tv.set_index('date')
tv=tv.reindex(index=C.index, columns=C.columns)
dates=C.index; o,h,l,c=O.values,H.values,Lo.values,C.values
gap=o/np.vstack([np.full(c.shape[1],np.nan),c[:-1]])-1
med=tv.shift(1).rolling(20,min_periods=15).median().values
vr=tv.values/med
rng=h-l; clv=np.where(rng>0,(c-l)/np.where(rng>0,rng,1),np.nan)
D,S=c.shape; IS_END=pd.Timestamp('2023-12-31')

def trade(t,s,Hd,cost):
    if t+1>=D: return None
    e=o[t+1,s]; stop=l[t,s]
    if not np.isfinite(e) or e<=stop: return None
    for k in range(t+1,min(t+1+Hd,D)):
        if k>t+1 and np.isfinite(o[k,s]) and o[k,s]<=stop: x=o[k,s];ex=k;break
        if np.isfinite(l[k,s]) and l[k,s]<=stop: x=min(stop,o[k,s]) if k>t+1 else stop; ex=k;break
    else:
        k=t+1+Hd
        if k<D and np.isfinite(o[k,s]): x=o[k,s]; ex=k
        else:
            j=min(k,D)-1; x=c[j,s]; ex=j
            if not np.isfinite(x): return None
    return x/e-1-2*cost, t+1, ex

def run(G,V,Hd,lo,hi,cost=0.002):
    sig=(gap>=G)&(vr>=V)&(clv>=0.7)
    busy={}; trades=[]
    for t in range(D):
        if not (lo<=dates[t]<=hi): continue
        ss=np.where(sig[t])[0]
        if not len(ss): continue
        ss=ss[np.argsort(-gap[t,ss])]
        active=[k for k,v in busy.items() if v>=t+1]
        busy={k:busy[k] for k in active}
        for s in ss:
            if len(busy)>=10: break
            if s in busy: continue
            r=trade(t,s,Hd,cost)
            if r is None: continue
            busy[s]=r[2]; trades.append((dates[r[1]],C.columns[s],r[0],dates[r[2]]))
    return pd.DataFrame(trades,columns=['entry','sym','ret','exit'])

def stats(tr,lo,hi):
    yrs=(hi-lo).days/365.25
    if len(tr)==0: return dict(n=0,pct_yr=0,pf=0,win=0)
    pnl=tr.ret*1e5
    g=pnl[pnl>0].sum(); b=-pnl[pnl<0].sum()
    m=pnl.groupby(tr.exit.dt.to_period('M')).sum()
    eq=pnl.groupby(tr.exit).sum().cumsum()+1e6; dd=(eq/eq.cummax()-1).min()
    return dict(n=len(tr),pct_yr=pnl.sum()/1e6/yrs*100,pf=g/b if b else 99,win=(pnl>0).mean()*100,
                rs_yr=pnl.sum()/yrs,worst_month=m.min(),maxdd_pct=dd*100,mean_ret=tr.ret.mean()*100)

IS=(pd.Timestamp('2021-01-01'),IS_END); OOS=(pd.Timestamp('2024-01-01'),dates[-1])
grid=list(itertools.product([0.03,0.04,0.05],[2,3],[3,7,15]))
res={}
for g in grid: res[g]=stats(run(*g,*IS),*IS)
def nb(g):
    out=[]
    for i,lv in enumerate([[0.03,0.04,0.05],[2,3],[3,7,15]]):
        j=lv.index(g[i])
        for jj in (j-1,j+1):
            if 0<=jj<len(lv): x=list(g); x[i]=lv[jj]; out.append(tuple(x))
    return out
score={g:np.mean([res[g]['pct_yr']]+[res[n]['pct_yr'] for n in nb(g)]) for g in grid if res[g]['pct_yr']>0}
print(pd.DataFrame(res).T.round(2).to_string())
pick=max(score,key=score.get) if score else max(res,key=lambda g:res[g]['pct_yr'])
json.dump(dict(pick=pick,is_stats=res[pick]),open('selection.json','w'),default=float)
print('PICK',pick,score.get(pick))
tr=run(*pick,*OOS); so=stats(tr,*OOS); so3=stats(run(*pick,*OOS,cost=0.003),*OOS)
tr.to_csv('oos_trades.csv',index=False)
print('OOS',so); print('OOS 0.3%',so3); print('IS 0.3%',stats(run(*pick,*IS,cost=0.003),*IS))
oos_all={g:stats(run(*g,*OOS),*OOS) for g in grid}
print(pd.DataFrame(oos_all).T.round(2).to_string())
plat=np.mean([oos_all[n]['pct_yr']>0 for n in nb(pick)])*100
# random control
rng_=np.random.default_rng(7)
valid=[(t,s) for t in range(D) if OOS[0]<=dates[t]<=OOS[1] and t+1<D for s in np.where(np.isfinite(c[t])&np.isfinite(l[t]))[0]]
valid=np.array(valid); means=[]
for _ in range(300):
    idx=rng_.choice(len(valid),len(tr)*2,replace=False); rs=[]
    for t,s in valid[idx]:
        r=trade(t,s,pick[2],0.002)
        if r: rs.append(r[0])
        if len(rs)==len(tr): break
    means.append(np.mean(rs))
p=(np.sum(np.array(means)>=tr.ret.mean())+1)/301
print('plateau',plat,'random p',p,'rand mean%',np.mean(means)*100,'strat mean%',tr.ret.mean()*100)
json.dump(dict(pick=pick,is_=res[pick],oos=so,oos_03=so3,plateau=plat,p=p,rand_mean=float(np.mean(means)*100),
   grid_is={str(k):v for k,v in res.items()},grid_oos={str(k):v for k,v in oos_all.items()}),open('results.json','w'),default=float,indent=1)
