import pandas as pd, numpy as np, glob, os, json, sys
L='/root/Bismoy_new/bismoy/swing_screener/research_lab/'
G='/root/Bismoy_new/bismoy/gamma_lab_data/parquet/futures/'
d=pd.read_pickle(L+'intraday_3y/fo_daily_adj.pkl')
C=d['close']; N=d['nifty']; N=N.iloc[:,0] if hasattr(N,'columns') else N
N=N.reindex(C.index).ffill()
vp='futvol.parquet'
if not os.path.exists(vp):
    fr=[]
    for f in sorted(glob.glob(G+'*.parquet')):
        x=pd.read_parquet(f,columns=['trade_date','symbol','instrument','volume_lots'])
        x=x[x.instrument=='FUTSTK']; fr.append(x.groupby(['trade_date','symbol']).volume_lots.sum())
    V=pd.concat(fr).unstack(); V.index=pd.to_datetime(V.index); V.to_parquet(vp)
V=pd.read_parquet(vp).reindex(index=C.index,columns=C.columns)
ret=C/C.shift(1)-1
vr=V/V.shift(1).rolling(20,min_periods=15).median()
sma=C.rolling(200).mean(); nok=(N>N.rolling(200).mean())
md=C.index.month*100+C.index.day
season=((md>=115)&(md<=220))|((md>=415)&(md<=525))|((md>=715)&(md<=820))|((md>=1015)&(md<=1120))
base=(C>sma)&nok.values[:,None]&season[:,None]
Cv=C.values; idx=C.index; nT=len(idx)
def trades_from(cands,H,S,cost):
    # cands: list of (entry_i, j, priority)
    cands=sorted(cands,key=lambda z:(z[0],-z[2])); open_=[]; out=[]
    for ei,j,p in cands:
        open_=[o for o in open_ if o[1]>ei]
        if len(open_)>=5 or any(o[0]==j for o in open_): continue
        e=Cv[ei,j]
        if not np.isfinite(e) or e<=0: continue
        sh=int(40000//e)
        if sh<1: continue
        xi=min(ei+H,nT-1)
        for k in range(ei+1,min(ei+H,nT-1)+1):
            c=Cv[k,j]
            if not np.isfinite(c): xi=k-1; break
            if c<=e*(1-S): xi=k; break
        x=Cv[xi,j]
        if xi<=ei or not np.isfinite(x): continue
        pnl=sh*(x-e)-cost*sh*(e+x)
        open_.append((j,xi)); out.append((idx[ei],idx[xi],C.columns[j],pnl))
    return pd.DataFrame(out,columns=['entry','exit','sym','pnl'])
def signals(R):
    ev=(ret>=R)&(vr>=2.0)&base
    E=ev.values; out=[]
    for i,j in zip(*np.nonzero(E[:-1])):
        if Cv[i+1,j]>=Cv[i-1,j]: out.append((i+1,j,ret.values[i,j]))
    return out
def stats(t,a,b):
    t=t[(t.entry>=a)&(t.entry<=b)]; yrs=(pd.Timestamp(b)-pd.Timestamp(a)).days/365.25
    if len(t)==0: return dict(n=0,net=0,pct=0,pf=0,win=0)
    g=t.pnl[t.pnl>0].sum(); l=-t.pnl[t.pnl<0].sum()
    return dict(n=len(t),net=t.pnl.sum(),pct=100*t.pnl.sum()/2e5/yrs,pf=g/l if l>0 else 9,win=100*(t.pnl>0).mean())
IS=('2021-01-01','2023-12-31'); OOS=('2024-01-01','2026-09-18')
if __name__=='__main__':
    mode=sys.argv[1]; Rs=[.04,.06,.08];Hs=[5,10,20];Ss=[.06,.10]
    rows=[]; sig={R:signals(R) for R in Rs}
    for R in Rs:
        for H in Hs:
            for S in Ss:
                t=trades_from(sig[R],H,S,.002); r=dict(R=R,H=H,S=S,**{'is_'+k:v for k,v in stats(t,*IS).items()})
                if mode=='oos':
                    r.update({'oos_'+k:v for k,v in stats(t,*OOS).items()})
                    r.update({'oos3_'+k:v for k,v in stats(trades_from(sig[R],H,S,.003),*OOS).items()})
                rows.append(r)
    df=pd.DataFrame(rows); pd.set_option('display.width',250); print(df.round(2).to_string())
    df.to_csv(mode+'_grid.csv',index=False)
