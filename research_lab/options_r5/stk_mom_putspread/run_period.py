"""run_period.py PERIOD SLIP -- simulate every regime-on universe candidate (all structure variants) for
PERIOD in {IS, OOS} at slippage multiple SLIP; pickles the per-unit simulations.   ai_assisted: true"""
import os, pickle, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pandas as pd
import msp_lib as L
ok = L.ok
per, slip = sys.argv[1], float(sys.argv[2])
rng = ok.IS_RANGE if per == "IS" else ok.OOS_RANGE
if per == "OOS":
    assert os.path.exists(os.path.join(L.HERE, "selection.json")), "OOS needs the IS pick first"
plan = pd.read_csv(os.path.join(L.HERE, "month_plan.csv")).dropna(subset=["symbol"])
plan = plan[(plan["date"] >= rng[0]) & (plan["date"] <= rng[1])]
t0 = time.time()
mk = L.make_candidates_factory(plan, regime_only=True)
syms = sorted(plan[plan["regime"] == True]["symbol"].unique())
sims = ok.simulate_universe(syms, mk, rules=dict(end_date=rng[1], slip_mult=slip, stop_mult=L.STOP_MULT))
out = os.path.join(L.HERE, f"sims_{per}_x{slip:g}.pkl")
with open(out, "wb") as f:
    pickle.dump(sims, f)
rej = pd.Series([s.get("reason") for s in sims if not s.get("ok")]).value_counts()
print(per, slip, "symbols", len(syms), "sims", len(sims), "ok", sum(s["ok"] for s in sims), f"{time.time()-t0:.0f}s")
print("rejections:", rej.to_dict())
