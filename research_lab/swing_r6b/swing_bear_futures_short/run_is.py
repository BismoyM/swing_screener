import sys; sys.path.insert(0,'.'); from bt import *
IS=(pd.Timestamp('2021-01-01'),pd.Timestamp('2023-12-31'))
rows=[]
for M,Q,S,H in itertools.product(['12m','3m'],[0.1,0.2],[0.05,0.08],[5,10,20]):
    tr,_=run(M,Q,S,H,start=IS[0],end=IS[1]); s=stats(tr,3.0); s.update(M=M,Q=Q,S=S,H=H); rows.append(s)
df=pd.DataFrame(rows); df.to_csv('is_grid.csv',index=False); print(df.to_string())
