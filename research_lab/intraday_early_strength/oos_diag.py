"""oos_diag.py -- POST-HOC diagnostic only (selection was locked on IS before this ran).
Shows OOS of the Stage-A grid so the breadth of the signal can be judged. Never use this
table to pick a config (that would be OOS fishing)."""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import numpy as np, pandas as pd
import early_strength_lab as L
data = L.Data()
oos = L.day_index(data, L.OOS_RANGE)
rows = []
for c in L.stage_a():
    tr = L.run(data, c, oos)
    m = L.metrics(tr); m["name"] = L.cfg_name(c)
    rows.append(m)
    print(f"OOS {m['name']:<32} n={m['n']:4d} pf={m['pf']:.3f} net={m['net']:>8.0f} gross={m['gross']:>8.0f} gpf={m['gross_pf']:.3f} ex3={m['net_ex_top3']:>8.0f}")
pd.DataFrame(rows).to_csv(os.path.join(HERE, "oos_diag_stageA.csv"), index=False)
