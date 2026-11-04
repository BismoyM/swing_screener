"""
check_condor.py -- engine check (prereg step 2): the replica in reference mode must equal
vrp_backtest.simulate trade by trade; also reports C0 yearly figures vs the task text.  ai_assisted: true
  cd research_lab/round3/portfolio
  HOME=/root/Bismoy_new/bismoy PYTHONDONTWRITEBYTECODE=1 ../../../venv/bin/python3 -B check_condor.py
"""
import os
import sys
import time

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import condor_engine as ce   # noqa: E402

T0 = time.time()
CFG = dict(date_from="2021-01-01", date_to="2026-11-01", vrp_min=0.05, stop_mult=2.0, slippage=1.0, risk_rs=15000)
ref = ce.vb.simulate("BANKNIFTY", "iron_condor", CFG)
print(f"[{time.time()-T0:5.1f}s] simulate(): {len(ref)} trades, win {100*(ref.net>0).mean():.1f}%, net {ref.net.sum():,.0f}")
data = ce.CondorData("BANKNIFTY")
print(f"[{time.time()-T0:5.1f}s] data loaded; lot mode {data.lot_mode}; dates {data.dates[0]}..{data.dates[-1]}")
rep, sk, _ = ce.run(data, **CFG)
cols = ["entry_date", "exit_date", "expiry", "reason", "lots", "units", "net_credit", "max_loss", "gross",
        "charges", "net", "iv", "vrp"]
same = len(ref) == len(rep) and (ref[cols].reset_index(drop=True) == rep[cols].reset_index(drop=True)).all().all()
print(f"[{time.time()-T0:5.1f}s] replica: {len(rep)} trades; identical on {cols}: {same}")
for name, t in (("simulate", ref),):
    t = t.copy()
    t["year"] = t["exit_date"].str[:4]
    t["eyear"] = t["entry_date"].str[:4]
    g = t.groupby("year").agg(trades=("net", "size"), win=("net", lambda s: round(100 * (s > 0).mean(), 1)),
                              net=("net", "sum"))
    print("by EXIT year\n", g.to_string())
    g2 = t.groupby("eyear").agg(trades=("net", "size"), net=("net", "sum"))
    print("by ENTRY year\n", g2.to_string())
    print("max_loss range", t["max_loss"].min(), t["max_loss"].max(), "median", t["max_loss"].median())
