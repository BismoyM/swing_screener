import pickle, numpy as np, pandas as pd, itertools, json, sys
SRC='/root/Bismoy_new/bismoy/swing_screener/research_lab/short_vol_variants/_cache_v4_%s.pkl'
rng=np.random.default_rng(7)
def load(s):
    x=pd.read_pickle(SRC%s); c=pd.Series(x['close'],index=pd.to_datetime(x['dates'])).dropna(); return c
def rsi2(c):
    d=c.diff(); up=d.clip(lower=0).ewm(alpha=.5,adjust=False).mean(); dn=(-d.clip(upper=0)).ewm(alpha=.5,adjust=False).mean()
    return 100-100/(1+up/dn.replace(0,1e-12))
def prep(c):
    f=pd.DataFrame({'c':c}); f['sma200']=c.rolling(200).mean(); f['sma5']=c.rolling(5).mean(); f['r']=rsi2(c)
    dn=(c.diff()<0).astype(int); f['run']=dn.groupby((dn==0).cumsum()).cumsum(); return f
def signals(f,sig):
    ok=f.c>f.sma200
    s={'S1':f.run>=3,'S2':f.r<5,'S3':f.r<10}[sig]; return (ok&s).values
def trades(f,sigmask,ex,N,lag=0,cost=.0003):
    c=f.c.values; s5=f.sma5.values; out=[]; i=0; n=len(c)
    while i<n:
        if sigmask[i]:
            e=i+lag
            if e>=n-1: break
            j=e+1
            while j<n-1 and (j-e)<N:
                if ex=='E1' and c[j]>c[j-1]: break
                if ex=='E2' and c[j]>s5[j]: break
                j+=1
            out.append((f.index[i],f.index[e],f.index[j],c[j]/c[e]-1-2*cost)); i=j+1
        else: i+=1
    return pd.DataFrame(out,columns=['sig','entry','exit','ret'])
def stats(t,a,b):
    t=t[(t.sig>=a)&(t.sig<=b)]; yrs=(pd.Timestamp(b)-pd.Timestamp(a)).days/365.25
    if len(t)==0: return dict(n=0,pct=0,pf=0,win=0,dd=0)
    r=t.ret; eq=(r*1e6).cumsum(); dd=(eq-eq.cummax()).min()/1e6*100
    pf=r[r>0].sum()/max(-r[r<0].sum(),1e-9)
    return dict(n=len(t),pct=r.sum()/yrs*100,pf=pf,win=(r>0).mean()*100,dd=dd)
IS=('2021-01-01','2023-12-31'); OOS=('2024-01-01','2026-09-30')
F={s:prep(load(s)) for s in ['NIFTY','BANKNIFTY']}
grid=list(itertools.product(['NIFTY','BANKNIFTY'],['S1','S2','S3'],['E1','E2'],[5,10]))
rows=[]
for g in grid:
    t=trades(F[g[0]],signals(F[g[0]],g[1]),g[2],g[3])
    i=stats(t,*IS); o=stats(t,*OOS)
    rows.append(dict(cfg='|'.join(map(str,g)),**{'is_'+k:v for k,v in i.items()},**{'oos_'+k:v for k,v in o.items()}))
R=pd.DataFrame(rows)
mode=sys.argv[1] if len(sys.argv)>1 else 'is'
if mode=='is':
    print(R[[c for c in R if c.startswith('is_') or c=='cfg']].round(2).to_string()); sys.exit()
R.round(2).to_csv('grid_results.csv',index=False); print(R.round(2).to_string())
pick=sys.argv[2].split('|'); pick=(pick[0],pick[1],pick[2],int(pick[3]))
f=F[pick[0]]; sm=signals(f,pick[1]); t=trades(f,sm,pick[2],pick[3]); t.to_csv('trades_chosen.csv',index=False)
for lab,kw in [('0.2%/side',dict(cost=.002)),('0.3%/side',dict(cost=.003)),('t+1 entry',dict(lag=1))]:
    print(lab,'IS',stats(trades(f,sm,pick[2],pick[3],**kw),*IS),'OOS',stats(trades(f,sm,pick[2],pick[3],**kw),*OOS))
o=stats(t,*OOS); oo=t[(t.sig>=OOS[0])]
pos=np.where((f.c>f.sma200).values&(f.index>=OOS[0]))[0]; draws=[]
for _ in range(500):
    m=np.zeros(len(f),bool); m[rng.choice(pos,size=o['n']*2,replace=False)]=True
    tr=trades(f,m,pick[2],pick[3]); tr=tr[tr.sig>=OOS[0]].head(o['n']); draws.append(tr.ret.sum())
p=(np.sum(np.array(draws)>=oo.ret.sum())+1)/501; print('random p',p,'rand mean sum',np.mean(draws),'strat sum',oo.ret.sum())
nb=[r for _,r in R.iterrows() if r.cfg.split('|')[0]==pick[0] and sum(a!=b for a,b in zip(r.cfg.split('|'),map(str,pick)))==1]
print('plateau',np.mean([r.oos_pct>0 for r in nb])*100,[ (r.cfg,round(r.oos_pct,1)) for r in nb])
m=oo.set_index('exit').ret.resample('ME').sum()*1e6; print('worst month Rs',m.min(),'OOS Rs/yr',o['pct']*1e4)
print('OOS',o,'IS',stats(t,*IS))
