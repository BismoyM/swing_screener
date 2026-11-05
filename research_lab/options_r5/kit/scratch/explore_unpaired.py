"""explore_unpaired.py -- IV-smile consistency of liquid legs WITHOUT a parity twin vs legs with one (no P&L). ai_assisted: true"""
import sys
sys.path.insert(0, '/root/Bismoy_new/bismoy/swing_screener/research_lab/options_r5/kit')
import numpy as np, pandas as pd
import optkit as ok
for sym in sys.argv[1:]:
    c, meta = ok.build_chain(sym)
    c = c[c.monthly & (c.nsess >= 5)]
    c['x'] = np.log(c.K / c.fwd)
    out = []
    for (d, e), g in c.groupby(['d', 'e'], sort=False):
        ref = g[g.pcp_ok & g.noarb & g.in_range & np.isfinite(g.iv)]
        if ref.K.nunique() < 3:
            continue
        r = ref.groupby('x').iv.mean().sort_index()
        q = g[(g.vol >= 25) & g.noarb & g.in_range & np.isfinite(g.iv)]
        if q.empty:
            continue
        xi = q.x.values
        refiv = np.interp(xi, r.index.values, r.values)
        inside = (xi >= r.index.min()) & (xi <= r.index.max())
        out.append(pd.DataFrame({'pair': q.has_pair.values, 'pcp_ok': q.pcp_ok.values, 'inside': inside,
                                 'rel': q.iv.values / refiv - 1, 'abs': q.iv.values - refiv, 'x': xi}))
    o = pd.concat(out)
    for lab, m in (('paired&pcp_ok', o.pair & o.pcp_ok), ('paired&pcp_fail', o.pair & ~o.pcp_ok), ('unpaired', ~o.pair)):
        x = o[m]
        if x.empty:
            continue
        bad = (x['abs'].abs() > np.maximum(0.05, 0.25 * (x['abs'] - x['abs'] + (x['abs'] / x['rel']).abs())))
        print(f"{sym:10s} {lab:16s} n={len(x):6d} inside-ref={x.inside.mean():.2f} |rel dev| p50={x.rel.abs().median():.3f} p95={x.rel.abs().quantile(.95):.3f} p99={x.rel.abs().quantile(.99):.3f}  frac |dev|>max(5vp,25%)={bad.mean():.3f}")
