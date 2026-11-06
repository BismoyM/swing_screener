import os, itertools, json, numpy as np, pandas as pd
HERE=os.path.dirname(os.path.abspath(__file__))
ME=os.path.join(HERE,'..','..','momentum_enhance')
IDX={"NIFTY","BANKNIFTY","FINNIFTY","MIDCPNIFTY","NIFTYNXT50","NIFTYFPI"}
px=pd.read_parquet(os.path.join(ME,'adj_close.parquet')); op=pd.read_parquet(os.path.join(ME,'adj_open.parquet'))
nifty=px['NIFTY']; C=px.drop(columns=[c for c in px.columns if c in IDX]); O=op.reindex(columns=C.columns)
dates=C.index; N=len(dates)
s50=C.rolling(50).mean(); s150=C.rolling(150).mean(); s200=C.rolling(200).mean()
hi=C.rolling(252,min_periods=200).max(); lo=C.rolling(252,min_periods=200).min()
r252=C/C.shift(252)-1; cnt=C.notna().rolling(253).sum()
rsp=r252.rank(axis=1,pct=True)
univ=(C.notna()&(cnt>=252)).values
base=((C>s50)&(s50>s150)&(s150>s200)&(s200>s200.shift(21))&(C>=0.75*hi)&(C>=1.3*lo)&(cnt>=252))
brk={B:(C>C.shift(1).rolling(B).max()) for B in (20,40)}
Cv=C.values; Ov=O.ffill().values; Cf=C.ffill().values; s50v=s50.values; rspv=rsp.fillna(0).values
SL=10; NOT=100000.0

def signals(B,RS):
    return (base&brk[B]&(rsp>=1-RS)).values

def sim(sig,STOP,H,cost=0.002,rand=None,rng=None):
    pos={}; trades=[]; daily=np.zeros(N)
    for t in range(N-1):
        # mark-to-market daily pnl (close-to-close) for open positions
        exits=[]
        for j,p in pos.items():
            c=Cf[t,j]
            daily[t]+=p['sh']*(c-p['last']); p['last']=c
            p['age']+=1
            if (not np.isnan(Cv[t,j]) and (Cv[t,j]<s50v[t,j] or Cv[t,j]<=p['px']*(1-STOP))) or p['age']>=H or np.isnan(Cv[t+1:t+2,j]).all() and t+1<N and np.isnan(Ov[t+1,j]):
                exits.append(j)
        for j in exits:
            p=pos.pop(j); xp=Ov[t+1,j]
            daily[t+1]+=p['sh']*(xp-p['last'])-p['sh']*xp*cost
            pnl=p['sh']*(xp-p['px'])-p['sh']*(xp+p['px'])*cost
            trades.append((dates[p['d']],dates[t+1],j,pnl,p['age']))
        free=SL-len(pos)
        if free>0:
            cand=[j for j in np.where(sig[t])[0] if j not in pos and not np.isnan(Ov[t+1,j]) and not np.isnan(Cv[t+1,j])]
            cand.sort(key=lambda j:-rspv[t,j]); cand=cand[:free]
            if rand is not None and cand:
                pool=[j for j in np.where(univ[t])[0] if j not in pos and not np.isnan(Ov[t+1,j]) and not np.isnan(Cv[t+1,j])]
                cand=list(rng.choice(pool,size=min(len(cand),len(pool)),replace=False))
            for j in cand:
                e=Ov[t+1,j]; sh=NOT/e
                pos[j]=dict(px=e,sh=sh,d=t+1,age=0,last=e)
                daily[t+1]+=sh*(Cf[t+1,j]-e)-NOT*cost; pos[j]['last']=Cf[t+1,j]
    return pd.DataFrame(trades,columns=['entry','exit','j','pnl','age']), pd.Series(daily,index=dates)

def stats(tr,daily,a,b):
    t=tr[(tr.entry>=a)&(tr.entry<=b)]; d=daily[a:b]
    yrs=len(d)/247.0; eq=1e6+d.cumsum(); dd=(eq/eq.cummax()-1).min()
    w=t.pnl[t.pnl>0].sum(); l=-t.pnl[t.pnl<0].sum()
    m=d.resample('ME').sum()
    return dict(trades=len(t),pnl=t.pnl.sum(),pct_yr=100*t.pnl.sum()/1e6/yrs,win=100*(t.pnl>0).mean() if len(t) else 0,
                pf=w/l if l>0 else np.inf,maxdd=100*dd,worst_month=m.min(),avg_hold=t.age.mean(),yrs=yrs)
IS=('2021-01-01','2023-12-31'); OOS=('2024-01-01','2026-09-18')
