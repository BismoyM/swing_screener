"""try_build.py -- smoke test of build_chain on given symbols (structural only, no P&L). ai_assisted: true"""
import sys, time, resource, json
sys.path.insert(0, '/root/Bismoy_new/bismoy/swing_screener/research_lab/options_r5/kit')
import optkit as ok
import numpy as np, pandas as pd
prof = 'kit'
for sym in sys.argv[1:]:
    if sym.startswith('--'):
        prof = sym[2:]; continue
    t0 = time.time()
    ch, meta = ok.build_chain(sym, profile=prof)
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
    print(f'{sym} [{prof}] rows {len(ch):,} sec {time.time()-t0:.1f} peakRSS {rss:.0f}MB')
    m = ch[ch.monthly]
    for c in ['noarb', 'pcp_ok', 'has_pair', 'in_range', 'stale', 'mark', 'trade', 'trade_loose']:
        print(f'   {c:12s} all {ch[c].mean():.3f}  traded-rows {ch.loc[ch.vol>0, c].mean():.3f}')
    print('   iv nan frac (mark rows):', round(float(ch.loc[ch.mark, 'iv'].isna().mean()), 4))
    cas = [(c['e'], c['ca_dates'], c['ca_kind']) for c in meta['contracts'] if c['ca_dates']]
    print('   contracts with CA:', len(cas))
    for x in cas[:40]:
        print('     ', x)
    revs = [(c['e'], c['lot_revisions']) for c in meta['contracts'] if c['lot_revisions']]
    print('   contracts with lot revisions:', len(revs), revs[:12])
    print('   spot_ratio events:', meta['spot_ratio_events'])
    print('   redate:', meta['redate'])
