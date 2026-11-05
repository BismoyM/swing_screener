"""check_lots.py -- front-month lot timeline + legacy/udiff boundary after the lot-repair fix (no P&L). ai_assisted: true"""
import sys
sys.path.insert(0, '/root/Bismoy_new/bismoy/swing_screener/research_lab/options_r5/kit')
import numpy as np, pandas as pd
import optkit as ok
for sym in sys.argv[1:]:
    ch, meta = ok.build_chain(sym)
    mon = np.array(meta['monthly'])
    ds = np.array(meta['dates'])
    j = np.searchsorted(mon, ds, side='right')
    fr = pd.DataFrame({'d': ds, 'e': [mon[k] if k < len(mon) else None for k in j]})
    x = ch.merge(fr, on=['d', 'e']).groupby('d')['lot'].median()
    chg = x[x != x.shift(1)]
    print(sym, 'front lot changes:', [(d, v) for d, v in chg.items()])
    b = ch[ch.d.isin(['2023-12-29', '2024-01-01'])].groupby(['e', 'd'])['lot'].median().unstack().dropna()
    print('   boundary agree', int((b.iloc[:, 0] == b.iloc[:, 1]).sum()), '/', len(b),
          'disagree:', [(e, r.iloc[0], r.iloc[1]) for e, r in b[b.iloc[:, 0] != b.iloc[:, 1]].iterrows()])
    lr = [(c['e'], c['lot_revisions']) for c in meta['contracts'] if c['lot_revisions']]
    print('   lot revisions (first 8):', lr[:8])
