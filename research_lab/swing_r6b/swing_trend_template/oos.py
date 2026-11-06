import sys; sys.path.insert(0,'.')
from tt import *
pick=tuple(json.load(open('pick.json'))['pick']); B,RS,ST,H=pick
sig=signals(B,RS); tr,d=sim(sig,ST,H)
res={'IS':stats(tr,d,*IS),'OOS':stats(tr,d,*OOS)}
tr3,d3=sim(sig,ST,H,cost=0.003); res['OOS_cost30']=stats(tr3,d3,*OOS); res['IS_cost30']=stats(tr3,d3,*IS)
for k,v in res.items(): print(k,{a:round(b,2) for a,b in v.items()})
o=tr[tr.entry>=OOS[0]]; print('OOS by year', o.groupby(o.entry.dt.year).pnl.agg(['sum','count']).round(0).to_dict())
# plateau
vals=[(20,40),(0.2,0.3),(0.08,0.10),(30,40,50)]; nbs=[]
for i,v in enumerate(vals):
    ix=v.index(pick[i])
    for jx in (ix-1,ix+1):
        if 0<=jx<len(v): kk=list(pick); kk[i]=v[jx]; nbs.append(tuple(kk))
pl=[]
for k in nbs:
    t_,d_=sim(signals(k[0],k[1]),k[2],k[3]); s=stats(t_,d_,*OOS); pl.append((k,round(s['pct_yr'],2),round(s['win'],1)))
print('neighbours',pl); res['plateau']=100*np.mean([x[1]>0 for x in pl])
# random
rng=np.random.default_rng(7); act=res['OOS']['pnl']; rp=[]; ri=[]
for i in range(300):
    t_,d_=sim(sig,ST,H,rand=True,rng=rng); rp.append(stats(t_,d_,*OOS)['pnl']); ri.append(stats(t_,d_,*IS)['pnl'])
rp=np.array(rp); res['random_p']=float((rp>=act).mean()); res['rand_oos_mean_pct']=float(rp.mean()/1e6/res['OOS']['yrs']*100)
res['rand_is_p']=float((np.array(ri)>=res['IS']['pnl']).mean())
print('random p',res['random_p'],'rand mean %/yr',res['rand_oos_mean_pct'],'IS p',res['rand_is_p'])
# momentum book comparison
dates_=C.index; me=pd.Series(dates_,index=dates_).groupby(dates_.to_period('M')).last()
reg=(nifty>nifty.rolling(200).mean()); mom=pd.Series(0.0,index=dates_); top={}
R=C.pct_change(fill_method=None).fillna(0)
for a,b in zip(me.values[:-1],me.values[1:]):
    if a<pd.Timestamp('2022-01-31'): continue
    sc=r252.loc[a].where(univ[dates_.get_loc(a)]).dropna().nlargest(10); top[pd.Timestamp(a).to_period('M')]=set(sc.index)
    if reg.loc[a]: mom.loc[a:b].iloc[1:]=R.loc[a:b,sc.index].iloc[1:].mean(1)*1e6
mom_o=mom[OOS[0]:]; print('mom book OOS %/yr (gross, no cost)',round(mom_o.sum()/1e6/res['OOS']['yrs']*100,1))
res['corr_daily_oos']=float(np.corrcoef(d[OOS[0]:],mom_o)[0,1])
cols=C.columns; ov=[cols[r.j] in top.get((r.entry.to_period('M')-1),set()) for r in o.itertuples()]
res['overlap_mom_top10']=100*float(np.mean(ov)); print('corr',res['corr_daily_oos'],'overlap%',res['overlap_mom_top10'])
json.dump(res,open('results.json','w'),default=float,indent=1)
