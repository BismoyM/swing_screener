"""circuit_check.py -- the lab drops names whose 10:10 decision bar has High == Low (frozen,
typically locked at the upper circuit); live rank_candidates has no such filter. Count how
often a frozen name would enter the live top-3 and what the backtest books if they are kept."""
import os, sys
import numpy as np, pandas as pd
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
from rederive import build, simulate, metrics, split
nifty, stocks, cal = build()
f = pd.read_pickle(os.path.join(HERE, "feat_base.pkl"))
f["r_pc"] = f.c_dec / f.pc - 1; f["gap"] = f.o0 / f.pc - 1; f["rel"] = f.r_pc - f.n_ret
base_ok = (f.pc > 100) & (f.med_to >= 50e5) & (f.gap.abs() < .2) & (f.r_pc < .18) & (f.rel > 0)
live = f[base_ok].sort_values(["date", "rel", "sym"], ascending=[True, False, True]).groupby("date").head(3)
frozen = live[live.h_dec <= live.l_dec]
print("live-style top-3 rows:", len(live), "| frozen decision bar among them:", len(frozen),
      "| days affected:", frozen.date.nunique(), "of", live.date.nunique())
print("frozen picks' return since prior close (circuit bands 5/10/20%):",
      sorted(frozen.r_pc.round(4).tolist())[:40])
tr = simulate(live, stocks)
for nm, t in zip(("IS", "OOS"), split(tr)):
    print("WITHOUT the H>L filter (live ranking), backtest fills:", nm, metrics(t))
fz = tr.merge(frozen[["date", "sym"]].assign(date=lambda x: x.date.dt.strftime("%Y-%m-%d")), on=["date", "sym"])
print("frozen-name trades booked:", len(fz), "net", round(fz.net.sum()), "reasons", fz.reason.value_counts().to_dict())
