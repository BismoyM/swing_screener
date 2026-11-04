"""sv_cost_diag.py -- IS-only diagnostic: base grid with zero slippage and zero charges
(gross edge) vs net.  Not used for selection.  ai_assisted: true"""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import pandas as pd
import svlib as L, sv_backtest as B
rows = []
for c in B.base_grid():
    if c["idx"] == "BOTH":
        continue
    pn, tn = B.evaluate(c)
    pg, tg = B.evaluate(dict(c, slip=0.0, charges=False))
    sn = L.period_stats(pn, tn, *L.IS_RANGE); sg = L.period_stats(pg, tg, *L.IS_RANGE)
    rows.append(dict(name=c["name"], IS_net_ann=sn["ann_ret_pct"], IS_net_sharpe=sn["sharpe"],
                     IS_gross_ann=sg["ann_ret_pct"], IS_gross_sharpe=sg["sharpe"], IS_gross_pf=sg["pf"]))
df = pd.DataFrame(rows)
print(df.sort_values("IS_gross_sharpe", ascending=False).to_string(index=False))
df.to_csv(os.path.join(HERE, "cost_diag_is.csv"), index=False)
