"""Tooling check: the live long rule re-implemented with kit.sim must reproduce the locked 4-year result
(report_4y_locked.txt: 661 trades, +Rs30,533, 45.7% wins, PF 1.04) trade by trade."""
import os, sys, time, resource
import numpy as np, pandas as pd
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import wshort as W
kit = W.kit

t0 = time.time()
data = kit.load()
ctx = W.Ctx(data)
days = [i for i, x in enumerate(data.dates) if "2022-11-01" <= x <= "2026-11-03"]
tr = W.run_long_live(ctx, days)
print(f"long rule (kit.sim): {W.stats(tr)}  [{time.time()-t0:.1f}s]")
ref = pd.read_csv(os.path.join(W.LAB, "trades_locked_from_2022-11-01.csv"))
print(f"locked reference   : n={len(ref)} net={ref['net_0.0003'].sum():,.0f}")
m = tr.merge(ref, on=["date", "sym"], how="outer", suffixes=("", "_ref"), indicator=True)
print(m["_merge"].value_counts().to_dict())
both = m[m["_merge"] == "both"]
d = (both["net_0.0003"] - both["net_0.0003_ref"]).abs()
print(f"matched trades: max |net diff| = {d.max():.2f}, sum diff = {(both['net_0.0003'] - both['net_0.0003_ref']).sum():.2f}")
print(m[m["_merge"] != "both"][["date", "sym", "_merge", "net_0.0003", "net_0.0003_ref"]].to_string())
tr.to_csv(os.path.join(HERE, "long_live_trades.csv"), index=False)
print(f"maxrss {resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024:.0f} MB")
