# ai_assisted: true  -- bear-regime futures short swing backtest (see preregistration.md)
import numpy as np, pandas as pd, itertools, json, sys
D='/root/Bismoy_new/bismoy/swing_screener/research_lab/momentum_enhance/'
C=pd.read_parquet(D+'adj_close.parquet'); O=pd.read_parquet(D+'adj_open.parquet')
IDX={"NIFTY","BANKNIFTY","FINNIFTY","MIDCPNIFTY","NIFTYNXT50","NIFTYFPI"}
nifty=C['NIFTY']; cols=[c for c in C.columns if c not in IDX]
C=C[cols]; O=O[cols].reindex(C.index)
dates=C.index; n=len(dates)
bear=((nifty<nifty.rolling(200).mean())&nifty.rolling(200).mean().notna()).values
c=C.values; o=O.values; cf=C.ffill().values; of=np.where(np.isnan(o),cf,o)
cnt=C.notna().cumsum().values
m12=C.shift(21).values/C.shift(252).values-1; m3=c/C.shift(63).values-1
low20=C.rolling(20,min_periods=20).min().shift(1).values
# month-end expiries: last Thursday approx -> last trading day of month on/before last Thu
ym=dates.to_period('M')
exp=set()
for p,g in pd.Series(dates,index=dates).groupby(ym):
    lt=max(d for d in pd.date_range(p.start_time,p.end_time) if d.weekday()==3)
    gg=g[g<=lt]; exp.add((gg.iloc[-1] if len(gg) else g.iloc[0]))
isexp=np.array([d in exp for d in dates])
NOT=5e5; CAP=1e6; MAXP=6

def elig_rank(t,M,Q):
    m=(m12 if M=='12m' else m3)[t]
    ok=(cnt[t]>=253)&~np.isnan(c[t])&~np.isnan(m)
    if ok.sum()<20: return None,None
    thr=np.nanquantile(m[ok],Q)
    return ok,m,thr

def run(M,Q,S,H,cost=0.001,rand=None,rng=None,start=None,end=None):
    pos={}; trades=[]; sig_log=[]
    for t in range(253,n-1):
        # exits decided at close t, executed open t+1
        for j in list(pos):
            e=pos[j]; px=cf[t,j]; e['lo']=min(e['lo'],px); e['h']+=1
            if isexp[t]: e['rolls']+=1
            if px>e['lo']*(1+S) or e['h']>=H or t+1>=n-1:
                xp=of[t+1,j]; r=(e['px']-xp)/e['px']
                net=NOT*(r-2*cost-e['rolls']*2*cost)
                trades.append(dict(entry=dates[e['t0']],exit=dates[t+1],sym=cols[j],ret=r,net=net)); del pos[j]
        if not bear[t]: continue
        if start is not None and not (start<=dates[t+1]<=end): continue
        res=elig_rank(t,M,Q)
        if res[0] is None: continue
        ok,m,thr=res
        free=MAXP-len(pos)
        if free<=0: continue
        if rand is None:
            cand=np.where(ok&(m<=thr)&(c[t]<low20[t]))[0]
            cand=[j for j in cand[np.argsort(m[cand])] if j not in pos][:free]
        else:
            k=rand.get(t,0)
            pool=[j for j in np.where(ok)[0] if j not in pos]
            cand=list(rng.choice(pool,size=min(k,len(pool),free),replace=False)) if k else []
        for j in cand:
            if np.isnan(o[t+1,j]): continue
            pos[j]=dict(t0=t+1,px=o[t+1,j],lo=o[t+1,j],h=0,rolls=0); sig_log.append(t)
    return pd.DataFrame(trades),sig_log

def stats(tr,yrs):
    if len(tr)==0: return dict(trades=0,pct_yr=0,pf=0,win=0)
    g=tr.net[tr.net>0].sum(); l=-tr.net[tr.net<0].sum()
    eq=tr.sort_values('exit').set_index('exit').net.cumsum()+CAP
    mdd=((eq-eq.cummax())/CAP).min()*100
    mon=tr.groupby(tr.exit.dt.to_period('M')).net.sum()
    return dict(trades=len(tr),pct_yr=round(tr.net.sum()/CAP/yrs*100,2),pf=round(g/l if l>0 else 99,2),
                win=round((tr.net>0).mean()*100,1),rs_yr=round(tr.net.sum()/yrs),maxdd=round(mdd,2),worst_month=round(mon.min()) if len(mon) else 0)
