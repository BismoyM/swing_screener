"""check_data.py -- sanity checks of the monthly data layer (no P&L).
ai_assisted: true
Prints: re-dating map, the monthly expiry list (weekday, lead, FSP source), front-monthly
coverage, and the FSP vs panel close on expiry days."""
import sys
import time
from collections import Counter
from datetime import date

import bmc_lib as L

for sym in sys.argv[1:] or ["BANKNIFTY", "NIFTY"]:
    t0 = time.time()
    D = L.MonthlyData(sym)
    print(f"==== {sym}: loaded in {time.time() - t0:.0f}s  rows(front monthly, settle>0, OI>0)={len(D.K):,}")
    print("re-dated labels:", D.redate)
    mon = [e for e in D.monthly if "2020-12-31" < e <= "2026-10-31"]
    print(f"monthly expiries 2021-01..2026-10: {len(mon)}")
    wd = Counter()
    for e in mon:
        dow = date.fromisoformat(e).strftime("%a")
        wd[(e[:4], dow)] += 1
        lead = L.dte(D.first_trade[e], e)
        fsp = D.fsp.get(e)
        pc = D.spot.get(e)
        diff = (fsp - pc) if (fsp is not None and pc is not None) else None
        print(f"  {e} {dow} lead {lead:4d}  FSP {fsp if fsp is None else round(fsp, 2)}  "
              f"panel {pc if pc is None else round(pc, 2)}  diff {diff if diff is None else round(diff, 2)}"
              f"  src {D.close_source.get(e)}")
    print("weekday by year:", dict(sorted(wd.items())))
    # coverage: trading days whose front monthly has a usable chain
    miss = [d for d in D.dates if (d, D.front[d], 0) not in D.idx]
    print(f"trading days {len(D.dates)}; days without front-monthly chain: {len(miss)} {miss[:10]}")
