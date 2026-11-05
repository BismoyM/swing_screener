"""
oos_pass.py -- the ONE out-of-sample pass (2024-01-01..2026-09-18) of the IS-selected config,
at 1x and 2x slippage.  Refuses to run twice.

ai_assisted: true

Outputs: oos_pick.json, oos_pick_trades.csv, oos_pick_equity.csv, oos_pass.out
"""
import json
import os
import time
from datetime import datetime

import pandas as pd

import common as K
import configs as C
import its_engine as E
import its_lib as L

pre = K.check_prereg()
P = K.PFX
W = K.oos_window()
END = "split_end" if K.DRY else "data_end"
if os.path.exists(P + "oos_pick.json") or os.path.exists(P + "oos_pass.started"):
    raise SystemExit("the OOS pass has already been run (oos_pick.json / oos_pass.started exists)")
with open("selection.json") as fh:
    sel = json.load(fh)
with open(P + "oos_pass.started", "w") as fh:
    fh.write(datetime.now().isoformat(timespec="seconds") + " pick=" + sel["pick"] + "\n")

t0 = time.time()
cfg = C.BY_ID[sel["pick"]]
mkt = L.Market()
tab = L.build_table(mkt, W[0], W[1])
tr1, eq1, m1 = E.run(mkt, tab, cfg, W[0], W[1], slip=1.0, end_label=END)
tr2, eq2, m2 = E.run(mkt, tab, cfg, W[0], W[1], slip=2.0, end_label=END)
s1 = E.stats(tr1, eq1, W[0], W[1])
s2 = E.stats(tr2, eq2, W[0], W[1])
out = dict(written_at=datetime.now().isoformat(timespec="seconds"), pick=cfg["id"], window=list(W),
           dry=K.DRY, oos_1x=s1, oos_2x=s2, meta_1x=m1, meta_2x=m2)
K.jdump(out, P + "oos_pick.json")
tr1.assign(slip="1x").to_csv(P + "oos_pick_trades.csv", index=False)
tr2.assign(slip="2x").to_csv(P + "oos_pick_trades_2x.csv", index=False)
eq1.rename("equity").to_csv(P + "oos_pick_equity.csv")
print(f"{'DRY (IS window) ' if K.DRY else ''}OOS pass of {cfg['id']} on {W}  ({time.time() - t0:.0f}s)")
print(f"  1x: trades {s1['trades']}  win {s1['win']:.1f}%  net Rs{s1['net']:,.0f}  ({s1['pct_per_year']:.2f}%/yr)  "
      f"maxDD {s1['max_dd']:,.0f}  worst month {s1['worst_month']:,.0f}  trades/yr {s1['trades_per_year']:.1f}")
print(f"  2x: trades {s2['trades']}  win {s2['win']:.1f}%  net Rs{s2['net']:,.0f}")
print("  years:", {y: round(v["net"]) for y, v in s1["years"].items()})
print("  skips:", m1["skips"])
