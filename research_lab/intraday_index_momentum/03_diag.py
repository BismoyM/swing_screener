"""
03_diag.py -- (a) spot-check a chosen trade against the raw pickle,
(b) per-trade move vs cost wall for the late (14:30/14:45) and early (10:00) windows,
(c) perfect-foresight upper bound: long the same 3 stocks ONLY on days the NIFTY
    entry->15:15 return was positive (impossible in practice; shows the ceiling).
"""
import os
import sys
import numpy as np
import pandas as pd

HERE = "/root/Bismoy_new/bismoy/swing_screener/research_lab/intraday_index_momentum"
sys.path.insert(0, HERE)
import importlib
bt = importlib.import_module("02_backtest")
from common import CACHE, IST, slot_of, IS_RANGE, OOS_RANGE  # noqa: E402

z, days = bt.load_cache()
f = bt.nifty_features(z, days)

# (a) spot check
t = pd.read_csv(os.path.join(HERE, "chosen_trades.csv"))
r = t.iloc[len(t) // 2]
raw = pd.read_pickle(os.path.join(CACHE, f"{r.sym}.pkl"))
raw.index = raw.index.tz_convert(IST)
d = str(r.date)
o1000 = raw.loc[f"{d} 10:00", "Open"].iloc[0] if hasattr(raw.loc[f"{d} 10:00", "Open"], "iloc") else raw.loc[f"{d} 10:00", "Open"]
c1510 = raw.loc[f"{d} 15:10", "Close"]
c1510 = c1510.iloc[0] if hasattr(c1510, "iloc") else c1510
print(f"spot-check {r.sym} {d}: csv entry={r.entry} exit={r.exit} | raw 10:00 open={o1000} 15:10 close={c1510}")

# (b)+(c)
nC, nO = z["nC"], z["nO"]
rank_cache = {}
for entry in [(14, 30), (14, 45), (10, 0)]:
    e = slot_of(*entry)
    idx_ret = nC[:, bt.S_EXIT] / nO[:, e] - 1
    for label, sigfun in (("always", "always"), ("oracle_idx_up", None)):
        cfg = bt.C_(f"diag_{entry}", entry, "always")
        key = (cfg["L"], cfg["nliq"], cfg["rule"])
        if key not in rank_cache:
            rank_cache[key] = bt.make_selector(z, days, *key)
        tn = bt.simulate(z, days, f, rank_cache[key], cfg, cost=True)
        if label == "oracle_idx_up":
            up_days = {days[i] for i in range(len(days)) if np.isfinite(idx_ret[i]) and idx_ret[i] > 0}
            tn = tn[tn.date.isin(up_days)]
        for half, rng in (("IS", IS_RANGE), ("OOS", OOS_RANGE)):
            s = bt.split(tn, rng)
            gross = s.ret_pct * 1e2   # bp
            cost_bp = ((s.charges + (s.entry * s.shares * 2 * bt.SLIP)) / (s.entry * s.shares)) * 1e4
            m = bt.metrics(s)
            print(f"{str(entry):<9} {label:<14} {half:<3} n={len(s):>3} mean|move|={gross.abs().mean():5.1f}bp "
                  f"mean move={gross.mean():6.1f}bp  cost/trade={cost_bp.mean():4.1f}bp  "
                  f"net=Rs{m['net']:>9} pf={m['pf']}")
