import sys; sys.path.insert(0,'.')
from tt import *
grid=list(itertools.product((20,40),(0.2,0.3),(0.08,0.10),(30,40,50)))
rows=[];cache={}
for B,RS,ST,H in grid:
    tr,d=sim(signals(B,RS),ST,H); cache[(B,RS,ST,H)]=(tr,d)
    s=stats(tr,d,*IS); rows.append(dict(B=B,RS=RS,ST=ST,H=H,**{'IS_'+k:v for k,v in s.items()}))
df=pd.DataFrame(rows); print(df.round(2).to_string())
vals=[(20,40),(0.2,0.3),(0.08,0.10),(30,40,50)]
def nb(k):
    out=[]
    for i,v in enumerate(vals):
        ix=v.index(k[i])
        for jx in (ix-1,ix+1):
            if 0<=jx<len(v): kk=list(k); kk[i]=v[jx]; out.append(tuple(kk))
    return out
key=lambda r:(r.B,r.RS,r.ST,r.H)
pn={key(r):r.IS_pnl for r in df.itertuples()}
elig=[k for k in pn if np.mean([pn[n] for n in nb(k)])>0]
best=max(elig,key=lambda k:pn[k]); centre=(20,0.2,0.08,40)
pick=centre if centre in elig and pn[centre]>=0.9*pn[best] else best
print('best',best,pn[best],'centre',pn[centre],'PICK',pick)
json.dump(dict(pick=list(pick)),open('pick.json','w'))
