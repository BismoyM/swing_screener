"""
freq_check.py -- PRE-REGISTRATION calibration: signal FREQUENCY only on DEV (no prices after the decision,
no P&L). Counts, per trigger x depth, the DEV days with a decision, the mean number of qualifiers at the
decision bar and where in the 11:00-14:00 window the decision falls.
"""
import os
import sys
from collections import defaultdict

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import ob_core as ob  # noqa: E402

data = ob.kit.load()
dev = ob.kit.days(data, "DEV")
XS = (0.02, 0.03, 0.04)
cnt, nq, ks = defaultdict(int), defaultdict(list), defaultdict(list)
gate_days = 0
for d in dev:
    f = ob.day_features(data, d)
    if np.any(np.isfinite(f["nret"][ob.K0:ob.K1 + 1]) & (f["nret"][ob.K0:ob.K1 + 1] > ob.NIFTY_MIN)):
        gate_days += 1
    for trig in ob.TRIGGERS:
        for X in XS:
            for cf in ("none", "green"):
                k, picks = ob.decide(f, trig, X, cf)
                if k is None:
                    continue
                cnt[(trig, X, cf)] += 1
                nq[(trig, X, cf)].append(int(ob.qualify(f, k, trig, X, cf).sum()))
                ks[(trig, X, cf)].append(k)
print(f"DEV days {len(dev)}; days with NIFTY > -0.5% at some decision bar: {gate_days}")
print(f"{'trig':5s} {'conf':5s} {'X':>5s} {'days':>5s} {'%days':>6s} {'trades~':>7s} {'meanQ':>6s} {'k@11:00%':>8s} {'medK':>5s}")
for trig in ob.TRIGGERS:
  for cf in ("none", "green"):
    for X in XS:
        c = cnt[(trig, X, cf)]
        q = np.array(nq[(trig, X, cf)]) if c else np.array([0])
        kk = np.array(ks[(trig, X, cf)]) if c else np.array([0])
        trades = int(np.minimum(q, 2).sum()) if c else 0
        print(f"{trig:5s} {cf:5s} {X:5.2f} {c:5d} {100*c/len(dev):6.1f} {trades:7d} {q.mean():6.2f} "
              f"{100*np.mean(kk == ob.K0):8.1f} {int(np.median(kk)):5d}")
