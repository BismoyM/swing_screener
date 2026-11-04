"""retry_check.py -- the live 10:20 retry re-decides on fresh quotes (~10:15-bar close) and fills
~10:20. Backtest that path: decision bar 10:15, entry 10:20 open."""
import os, sys
from datetime import time as T
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
from rederive import build, features, pick, simulate, metrics, split
nifty, stocks, cal = build()
f = features(nifty, stocks, cal, dec=T(10, 15), ent=T(10, 20))
tr = simulate(pick(f), stocks, entry_lbl=T(10, 20))
for nm, t in zip(("IS", "OOS"), split(tr)):
    print("re-decide at 10:20 (10:15-bar close), fill 10:20 open:", nm, metrics(t))
