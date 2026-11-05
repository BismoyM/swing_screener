# ai_assisted: true -- IS-only sanity check of trade mechanics for one active config (pre-OOS)
import sys,pickle; sys.path.insert(0,'/root/Bismoy_new/bismoy/swing_screener/research_lab/options_r5/stk_event_crush')
import sec_lib as L, pandas as pd
sims,tails=pickle.load(open('/root/Bismoy_new/bismoy/swing_screener/research_lab/options_r5/stk_event_crush/sims_IS_s1.pkl','rb'))
c=[g for g in L.grid() if g['id']=='R110_fly075_X100_H10'][0]
tr,dl,sk=L.allocate_cfg(sims,c,'2021-01-01','2023-12-31'); print(sk)
pd.set_option('display.width',250)
print(tr[['symbol','entry_date','exit_date','exit_reason','legs','lots','units','credit','exit_cost','gross','charges','net','R']].head(15).to_string())
s=pd.DataFrame([dict(st=x['struct'],g=x['gross_unit'],c=x['credit']) for x in sims if x['rexit']==1.0 and x['hold']==10])
print(s.groupby('st').agg(n=('g','size'),win=('g',lambda v:(v>0).mean()),g_over_c=('g','sum')))
print(s.groupby('st').c.sum())
