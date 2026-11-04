"""Check 3c: combined realistic frictions, and an average-latency proxy (entry at slot-12 typical price)."""
import functools, os, sys
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vcore as v, kit
from intraday_paper_engine import calculate_intraday_charges
HERE = os.path.dirname(os.path.abspath(__file__))
dt = v.data()
def renet(tr, sl):
    return sum(r["shares"] * (r["entry"] * (1 - sl) - r["exit"] * (1 + sl))
               - calculate_intraday_charges(r["exit"] * (1 + sl), r["entry"] * (1 - sl), r["shares"])["total"]
               for _, r in tr.iterrows())
strict = functools.partial(v.sim_strict, target_mode="through", tick=0.05, target_on_entry_bar=False)
for p in ("DEV", "HOLDOUT", "SEEN"):
    tr = v.run(v.period(p), k=11, X=0.03, Y=3.0, katr=2.0, tgt=1.0, top=1, simfn=strict)
    print(f"{p:8s} 1-tick-through target, no entry-bar target: net@0.03% {renet(tr,0.0003):8.0f} | @0.05% {renet(tr,0.0005):8.0f} | @0.06% {renet(tr,0.0006):8.0f}")
# average-latency proxy: entry at the typical price (H+L+C)/3 of the 10:15 bar, bar walk from the next bar
rows = {}
for p in ("DEV", "HOLDOUT", "SEEN"):
    out = []
    for d in v.period(p):
        c = v.candidates(d, 11, 0.03, 3.0)[:1]
        if not c:
            continue
        s = c[0][0]
        h, l, cl = float(dt.H[d, 12, s]), float(dt.L[d, 12, s]), float(dt.C[d, 12, s])
        e = (h + l + cl) / 3
        a = float(dt.atr[d, 11, s])
        if not (np.isfinite(e) and np.isfinite(a) and a > 0):
            continue
        stop = round(min(e * (1 + 2 * a), e * 1.05), 2)
        tgt = e * (1 - a)
        # conservative: stop counts in the fill bar if the bar's high reached it; target only from the next bar
        t = kit.sim(dt, d, s, "short", 12, stop=stop, target=tgt, entry_price=e, target_from_next=True)
        if t:
            out.append(t)
    tr = pd.DataFrame(out)
    s = kit.summary(tr)
    print(f"{p:8s} entry at 10:15-bar typical price (0-5 min latency proxy): n={s['n']} win={s['win']} net={s['net']} 2x={s['net_2x']} pf={s['pf']} t={s['t_day']}")
