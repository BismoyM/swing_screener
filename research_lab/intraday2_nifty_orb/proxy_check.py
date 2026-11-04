"""proxy_check.py -- fidelity of the IS index-proxy vs real NIFTYBEES execution, measured on the
IS sessions that the Yahoo download also covers (2026-08-07..2026-09-17). Diagnostic only;
no parameter is chosen here. Also: ETF-minus-index intraday drift (10:00 open -> 15:10 close)."""
import json, pandas as pd, numpy as np
from datetime import time
from orb_common import Cfg, simulate, stats, to_ist_naive

data = pd.read_pickle("fresh_yahoo_5m.pkl")
idx, etf = to_ist_naive(data["__NIFTY__"]), to_ist_naive(data["NIFTYBEES"])
lock = json.load(open("lock.json"))
for nm, c in (("primary", lock["config"]), ("secondary", lock["fresh_info_secondary"]["config"])):
    cfg = Cfg(**c)
    for a, b, lab in (("2026-08-07", "2026-09-17", "IS-overlap"), ("2026-09-19", "2026-11-02", "FRESH")):
        tm = simulate(idx, cfg, a, b, exe=etf); ti = simulate(idx, cfg, a, b)
        sm, si = stats(tm, periods=[]), stats(ti, periods=[])
        print(f"{nm:9s} {cfg.name():30s} {lab:10s} n={sm['trades']:2d} ETF-exec net={sm['net']:6d} "
              f"gross_bp={sm.get('avg_gross_bp')} | index-proxy net={si['net']:6d} gross_bp={si.get('avg_gross_bp')}")
rows = []
for d in sorted(set(idx.index.normalize()) & set(etf.index.normalize())):
    if d > pd.Timestamp("2026-11-02"):
        continue
    i, e = idx[idx.index.normalize() == d], etf[etf.index.normalize() == d]
    try:
        ri = i[i.index.time <= time(15, 10)].Close.iloc[-1] / i.loc[d + pd.Timedelta(hours=10)].Open - 1
        re = e[e.index.time <= time(15, 10)].Close.iloc[-1] / e.loc[d + pd.Timedelta(hours=10)].Open - 1
    except KeyError:
        continue
    rows.append(dict(d=d, gap_bp=(re - ri) * 1e4))
g = pd.DataFrame(rows)
for lab, m in (("IS-overlap", g.d <= pd.Timestamp("2026-09-17")), ("FRESH", g.d >= pd.Timestamp("2026-09-19"))):
    x = g[m].gap_bp
    print(f"ETF minus index, 10:00 open -> 15:10 close, all sessions {lab}: n={len(x)} mean={x.mean():.2f}bp "
          f"sd={x.std():.2f} t={x.mean()/(x.std()/np.sqrt(len(x))):.2f}")
