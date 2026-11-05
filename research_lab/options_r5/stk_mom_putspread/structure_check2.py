"""structure_check2.py -- outcome-free: sizability (1-lot max loss vs Rs15k cap) of the 0.5-SD wing vs a
one-step wing, entry-day settles only.  No exits, no P&L.   ai_assisted: true"""
import gc, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pandas as pd
import msp_lib as L
ok = L.ok
plan = pd.read_csv(os.path.join(L.HERE, "month_plan.csv"))
P = plan[plan["regime"] == True].dropna(subset=["symbol"])
rows = []
for s, gg in P.groupby("symbol"):
    ch = ok.Chain(s); f = ok.load_features(s)
    for _, r in gg.iterrows():
        for k in L.GRID_SD:
            for w in ("sd", "step"):
                legs, info = L.build_struct(ch, f, r["date"], k, w)
                if legs is None:
                    rows.append(dict(date=r["date"], symbol=s, sd_k=k, wing=w, mom_rank=r["mom_rank"], ok=False, reason=info)); continue
                wd = info["short_K"] - info["wing_K"]; cr = info["short_px"] - info["wing_px"]
                rows.append(dict(date=r["date"], symbol=s, sd_k=k, wing=w, mom_rank=r["mom_rank"], ok=True,
                                 cr_w=cr / wd, ml_lot=(wd - cr) * info["lot"], margin_lot=(wd + 0.035 * info["fwd"]) * info["lot"]))
    del ch, f; gc.collect()
S = pd.DataFrame(rows); S.to_csv(os.path.join(L.HERE, "structure_check2.csv"), index=False)
for (k, w), x in S.groupby(["sd_k", "wing"]):
    y = x[x.ok]
    print(f"sd {k} wing {w}: ok {x.ok.mean():.2%}  credit/width med {y.cr_w.median():.3f}  1-lot maxloss med {y.ml_lot.median():.0f}"
          f"  fits15k {(y.ml_lot<=15000).mean():.2%}  fits7.5k {(y.ml_lot<=7500).mean():.2%}  margin/lot med {y.margin_lot.median():.0f}")
    for K in (5, 8):
        t = y[(y.mom_rank <= K) & (y.ml_lot <= 15000)]
        print(f"   top{K} sizable: IS/yr {(t.date<='2023-12-31').sum()/3:.1f}  OOS/yr {(t.date>'2023-12-31').sum()/2.71:.1f}")
