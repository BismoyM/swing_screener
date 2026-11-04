"""sv_prep.py -- build the cached books and sanity-check the data layer.
ai_assisted: true
Run: HOME=/root/Bismoy_new/bismoy <venv python> sv_prep.py
"""
import os
import sys
import time
import math

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np                                   # noqa: E402
import pandas as pd                                  # noqa: E402
import svlib as L                                    # noqa: E402
from options_chain import implied_vol                # noqa: E402  (reference IV)

for sym in ("NIFTY", "BANKNIFTY"):
    t0 = time.time()
    b = L.Book(sym)
    print(f"\n=== {sym}: {time.time()-t0:.1f}s  dates {b.dates[0]}..{b.dates[-1]} n={len(b.dates)}  "
          f"expiries={len(b.expiries)}  bad_expiries(no FSP)={b.bad_expiries[:8]}  atm_tab={len(b.atm_tab)}")
    # 1) vectorised IV vs options_chain.implied_vol on random live contracts
    rng = np.random.default_rng(0)
    errs = []
    keys = list(b.atm_tab.keys())
    for j in rng.choice(len(keys), 200, replace=False):
        d, e = keys[j]
        iv, S, k = b.atm_tab[(d, e)]
        T = max(L.dte(d, e), 1) / 365.0
        for o, ot in ((0, "CE"), (1, "PE")):
            p = b.price(d, e, k, o)
            ref = implied_vol(p, S, k, T, L.RATE, ot)
            mine = L.iv_vec(np.array([p]), S, np.array([k]), T, o == 0)[0]
            if ref is not None and np.isfinite(mine):
                errs.append(abs(ref - mine))
    print(f"  IV check vs options_chain.implied_vol: n={len(errs)} max abs diff={max(errs):.2e}")
    # 2) iv30 proxy by year + a few known stress dates
    s = pd.Series(b.iv30, index=b.dates)
    print("  iv30 (VIX-like proxy) yearly median/max:",
          {y: (round(g.median()*100, 1), round(g.max()*100, 1)) for y, g in s.groupby(s.index.str[:4])})
    for d in ("2021-02-01", "2021-04-22", "2022-02-24", "2022-03-07", "2022-06-17", "2023-06-30",
              "2024-06-03", "2024-06-04", "2024-06-05", "2025-04-07", "2026-03-30"):
        if d in b.didx:
            i = b.didx[d]
            print(f"   {d}: iv30={b.iv30[i]*100:.1f}  rv20={b.rv20[i]*100:.1f}  close={b.close[i]:.0f}")
    # 3) expiry cadence per year
    ex = pd.Series(b.expiries)
    print("  expiries/yr:", ex.groupby(ex.str[:4]).size().to_dict())
    # 4) missing ATM coverage
    miss = sum(1 for d in b.dates if not any((d, e) in b.atm_tab for e in b.e_by_d.get(d, [])))
    print(f"  days without any ATM IV: {miss}   iv30 NaN days: {int(np.isnan(b.iv30).sum())}")
