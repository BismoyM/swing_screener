"""structure_check.py -- outcome-free checks: rebalance dates, regime frequency, universe, strikes/credits
(entry-day settles only), liquidity pass rates.  No exits, no P&L.   ai_assisted: true"""
import gc, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np, pandas as pd
import msp_lib as L
ok = L.ok
plan = L.month_plan()
plan.to_csv(os.path.join(L.HERE, "month_plan.csv"), index=False)
g = plan.groupby("date").agg(regime=("regime", "first"), n=("n_univ", "first"))
print("rebalance dates", len(g), "regime on", int(g["regime"].sum()))
print("IS on", int(g[g.index <= "2023-12-31"]["regime"].sum()), "of", int((g.index <= "2023-12-31").sum()),
      "OOS on", int(g[g.index > "2023-12-31"]["regime"].sum()), "of", int((g.index > "2023-12-31").sum()))
print("universe size min/median", g["n"].min(), g["n"].median())
print(g.to_string())
rows = []
P = plan[plan["regime"] == True].dropna(subset=["symbol"])
for s, gg in P.groupby("symbol"):
    ch = ok.Chain(s); f = ok.load_features(s)
    for _, r in gg.iterrows():
        for k in L.GRID_SD:
            legs, info = L.build_struct(ch, f, r["date"], k)
            row = dict(date=r["date"], symbol=s, sd_k=k, mom_rank=r["mom_rank"], mom_rank_bottom=r["mom_rank_bottom"],
                       ok=legs is not None)
            if legs is None:
                row["reason"] = info
            else:
                row.update(info)
                row["credit_pct_width"] = (info["short_px"] - info["wing_px"]) / (info["short_K"] - info["wing_K"])
                row["width_rs_lot"] = (info["short_K"] - info["wing_K"]) * info["lot"]
            rows.append(row)
    del ch, f; gc.collect()
S = pd.DataFrame(rows)
S.to_csv(os.path.join(L.HERE, "structure_check.csv"), index=False)
for k in L.GRID_SD:
    x = S[S.sd_k == k]
    print(f"\nsd {k}: candidates {len(x)} ok {x.ok.mean():.2%}")
    print(x["reason"].value_counts().to_string())
    y = x[x.ok]
    print("credit/width median", y.credit_pct_width.median().round(3), "width Rs/lot median", y.width_rs_lot.median())
    for K in (5, 8):
        t = x[x.mom_rank <= K]
        print(f" top{K}: ok {t.ok.sum()} of {len(t)}; bottom{K}: ok {x[(x.mom_rank_bottom<=K)].ok.sum()}")
