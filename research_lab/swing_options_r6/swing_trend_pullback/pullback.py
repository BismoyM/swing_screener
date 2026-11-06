"""Pullback-in-uptrend swing backtest. See preregistration.md.
HOME=/root/Bismoy_new/bismoy venv/bin/python3 pullback.py"""
import os, itertools, json, numpy as np, pandas as pd
HERE=os.path.dirname(os.path.abspath(__file__))
ME=os.path.join(HERE,'..','..','momentum_enhance')
IDX={"NIFTY","BANKNIFTY","FINNIFTY","MIDCPNIFTY","NIFTYNXT50","NIFTYFPI"}
px=pd.read_parquet(os.path.join(ME,'adj_close.parquet')); op=pd.read_parquet(os.path.join(ME,'adj_open.parquet'))
nifty=px['NIFTY']; S=px.drop(columns=[c for c in px.columns if c in IDX]); O=op.reindex(columns=S.columns)
dates=S.index; C=S.values; OP=O.values; T,N=C.shape
cnt=S.notna().cumsum().values
sma=lambda w:S.rolling(w,min_periods=w).mean().values
S200,S20,S5=sma(200),sma(20),sma(5)
ch=S.diff(); up=ch.clip(lower=0).rolling(2).mean(); dn=(-ch.clip(upper=0)).rolling(2).mean()
RSI=(100*up/(up+dn)).values
M126=(S/S.shift(126)-1).values
reg=(nifty>nifty.rolling(200).mean()).values
univ=(~np.isnan(C))&(cnt>=200)
mrank=pd.DataFrame(np.where(univ,M126,np.nan)).rank(axis=1,pct=True).values
CAP=200000; SLOT=40000; MAXP=5; YIS=(pd.Timestamp('2023-12-31')-pd.Timestamp('2021-10-01')).days/365.25
YOOS=(dates[-1]-pd.Timestamp('2024-01-01')).days/365.25
ISEND=np.searchsorted(dates,pd.Timestamp('2024-01-01'))
def signals(trig,mom):
    lead=univ&(C>S200)&(mrank>=1-mom)&reg[:,None]
    if trig=='rsi5': t=RSI<5
    elif trig=='rsi10': t=RSI<10
    else:
        prev=np.vstack([np.full((1,N),np.nan),C[:-1]]); prevs=np.vstack([np.full((1,N),np.nan),S20[:-1]])
        t=(C<S20)&(prev>=prevs)
    return lead&t
def run(trig,mom,hold,stop,rng=None,cost=0.002):
    sig=signals(trig,mom); pos={}; trades=[]; pend_exit=[]
    for d in range(T-1):
        # fills at open d+1 for decisions at close d
        exits=[]
        for s,(ei,ep,sh) in pos.items():
            c=C[d,s]
            if np.isnan(c): c=C[:d+1,s][~np.isnan(C[:d+1,s])][-1]; force=True
            else: force=False
            held=d-ei+1
            if force or c>S5[d,s] or held>=hold or (stop and c<=ep*(1-stop)): exits.append(s)
        for s in exits:
            ei,ep,sh=pos.pop(s); xp=OP[d+1,s]
            if np.isnan(xp): xp=C[:d+1,s][~np.isnan(C[:d+1,s])][-1]
            net=sh*(xp-ep)-cost*sh*(xp+ep); trades.append((ei,s,ep,xp,sh,net,d+1))
        free=MAXP-len(pos)
        if free<=0: continue
        cand=np.where(sig[d])[0]; cand=[s for s in cand if s not in pos and not np.isnan(OP[d+1,s])]
        if not cand: continue
        cand=sorted(cand,key=lambda s:-M126[d,s])[:free]
        if rng is not None:
            pool=[s for s in np.where(univ[d])[0] if s not in pos and not np.isnan(OP[d+1,s])]
            cand=list(rng.choice(pool,size=min(len(cand),len(pool)),replace=False))
        for s in cand:
            ep=OP[d+1,s]; sh=int(SLOT//ep)
            if sh>0: pos[s]=(d+1,ep,sh)
    return pd.DataFrame(trades,columns=['ei','s','ep','xp','sh','net','xi'])
def stats(tr,a,b,yrs):
    t=tr[(tr.ei>=a)&(tr.ei<b)]
    if len(t)==0: return dict(n=0,net=0,pct_yr=0,pf=0,win=0)
    g=t.net[t.net>0].sum(); l=-t.net[t.net<0].sum()
    return dict(n=len(t),net=round(t.net.sum()),pct_yr=round(100*t.net.sum()/CAP/yrs,2),pf=round(g/l,3) if l else 99,win=round(100*(t.net>0).mean(),1))
GRID=list(itertools.product(['rsi5','rsi10','sma20'],[0.10,0.20],[5,10],[0,0.08]))
if __name__=='__main__':
    import sys
    phase=sys.argv[1]
    if phase=='is':
        rows=[]
        for g in GRID:
            tr=run(*g); rows.append(dict(cfg=str(g),**{'IS_'+k:v for k,v in stats(tr,0,ISEND,YIS).items()}))
        print(pd.DataFrame(rows).to_string())
    elif phase=='oos':
        cfg=eval(sys.argv[2]); res={}
        for g in GRID:
            tr=run(*g); res[str(g)]=stats(tr,ISEND,T,YOOS)
        print(json.dumps(res,indent=0))
        tr=run(*cfg); t=tr[tr.ei>=ISEND].copy()
        t3=run(*cfg,cost=0.003); print('OOS@0.3%',stats(t3,ISEND,T,YOOS))
        print('IS chosen',stats(tr,0,ISEND,YIS),'OOS chosen',stats(tr,ISEND,T,YOOS))
        # equity, month, dd (realized by exit date)
        t['m']=dates[t.xi].to_period('M'); mon=t.groupby('m').net.sum()
        eq=CAP+t.sort_values('xi').net.cumsum(); dd=((eq-eq.cummax())/eq.cummax()).min()
        print('worst month',mon.min(),mon.idxmin(),'maxDD%',round(100*dd,2),'months+',(mon>0).mean())
        print('per-year',t.groupby(dates[t.ei].year).net.agg(['sum','count']).to_string())
        act=t.net.sum(); rng=np.random.default_rng(7); R=[]
        for i in range(200):
            r=run(*cfg,rng=rng); R.append(r[r.ei>=ISEND].net.sum())
        R=np.array(R); print('random mean',R.mean(),'p',((R>=act).sum()+1)/(len(R)+1))
