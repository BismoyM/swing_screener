"""check_engine.py -- independent engine vs researcher's monthly.csv (fo list, live rule), direct window-product
signal for every rebalance (slow path) and the fast path; also the uncleaned-data variant."""
import os
import sys
import time

import numpy as np
import pandas as pd

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import eng  # noqa: E402

t0 = time.time()
Y = eng.load(clean=True)
P = eng.Panel(Y["close"], Y["nifty"])
ref = pd.read_csv(os.path.join(eng.SRC, "monthly.csv"), index_col=0)
ref.index = ref.index.astype(str)

for direct in (True, False):
    R = eng.run(P, universe=Y["fo"], direct=direct, daily=True)
    mon = R["mon"]
    j = mon.join(ref[["ret", "names"]], rsuffix="_ref", how="inner")
    same_names = [set(a.split(";")) == set(b.split(";")) if isinstance(b, str) else a == ""
                  for a, b in zip(j.names, j.names_ref)]
    print(f"direct={direct}: months {len(mon)} matched {len(j)}  max|ret-ref| {float((j.ret - j.ret_ref).abs().max()):.2e}"
          f"  same name sets {np.mean(same_names):.3f}  [{time.time() - t0:.0f}s]")
    for a, b in (("2010-01", "2020-12"), ("2021-01", "2026-10")):
        t = mon[(mon.index >= a) & (mon.index <= b)]
        print("   ", a, b, "months", len(t), "CAGR(12/n)", round(eng.cagr_m(t.ret), 4), "CAGR(dates)",
              round(eng.cagr_dates(mon, a, b), 4), "maxDD_m", round(eng.maxdd(t.ret), 4),
              "worst m", round(float(t.ret.min()), 4), "win picks", round(t.winners.sum() / t.picks.sum(), 4))
    if direct:
        bad = j[(j.ret - j.ret_ref).abs() > 1e-6]
        print("   months differing:", list(bad.index)[:10])

YR = eng.load(clean=False)
PR = eng.Panel(YR["close"], YR["nifty"])
R = eng.run(PR, universe=YR["fo"])
t = R["mon"][(R["mon"].index >= "2010-01") & (R["mon"].index <= "2020-12")]
print("uncleaned data OOS CAGR", round(eng.cagr_m(t.ret), 4))
