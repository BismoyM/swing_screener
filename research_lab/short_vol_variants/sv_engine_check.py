"""sv_engine_check.py -- engine validation (diagnostic only, not used for selection).
ai_assisted: true

1. Regression: refactored engine reproduces stage-1 IS numbers.
2. Reproduce the ORIGINAL vrp_lab/vrp_backtest.py BANKNIFTY iron condor (VRP>=0.05,
   1.0 SD shorts, +0.5 SD wings, 2x stop) with this engine under the original's
   conventions (same-day fill/stop, panel-close settlement), then step to the
   protocol conventions (t+1 fill/stop, FSP settlement).
"""
import os
import sys
import functools

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import numpy as np                       # noqa: E402
import pandas as pd                      # noqa: E402
import svlib as L                        # noqa: E402
import sv_backtest as B                  # noqa: E402

pd.set_option("display.width", 250)


def tstats(t, a, z):
    t = t[(t["entry_date"] >= a) & (t["entry_date"] <= z)]
    if len(t) == 0:
        return dict(n=0)
    w = t.loc[t.net > 0, "net"].sum()
    l_ = -t.loc[t.net < 0, "net"].sum()
    return dict(n=len(t), win=round(100 * (t.net > 0).mean(), 1), pf=round(w / l_, 2) if l_ else np.inf,
                avgR=round(t.R.mean(), 3), stops=int((t.reason == "stop").sum()))


print("1) regression vs stage1_is_grid.csv")
g = pd.read_csv(os.path.join(HERE, "stage1_is_grid.csv")).set_index("name")
for nm in ("NIFTY|dc16_05|crush", "NIFTY|fly100|all", "BANKNIFTY|cal050|noevent", "BOTH|dc25_10|crush"):
    idx, st, gt = nm.split("|")
    c = B.make_cfg(st, gt, idx)
    p, t = B.evaluate(c)
    s = L.period_stats(p, t, *L.IS_RANGE)
    print(f"   {nm:<28} now: trades={s['trades']} sharpe={s['sharpe']} ann={s['ann_ret_pct']}  |  "
          f"stage1: trades={g.loc[nm,'IS_trades']} sharpe={g.loc[nm,'IS_sharpe']} ann={g.loc[nm,'IS_ann_ret_pct']}")

print("\n2) live BANKNIFTY VRP condor: original engine vs this engine")
import vrp_lab.vrp_backtest as vb        # noqa: E402  (imported, unmodified)
rows = []
cfg_o = dict(date_from="2021-01-01", date_to="2026-09-19", vrp_min=0.05, stop_mult=2.0,
             slippage=1.0, risk_rs=5000.0)
orig = vb.simulate("BANKNIFTY", "iron_condor", cfg_o)
orig["R"] = orig["R"].astype(float)
for tag, (a, z) in (("IS", L.IS_RANGE), ("OOS", L.OOS_RANGE)):
    rows.append(dict(engine="ORIGINAL vrp_backtest (same-day fill, panel settle)", period=tag, **tstats(orig, a, z)))

rep = B.make_cfg("dc16_05", "all", "BANKNIFTY")
rep.update(struct="sdcondor", gate="vrp", short_sd=1.0, wing_add_sd=0.5, vrp_min=0.05, stop_mult=2.0)
variants = [
    ("svlib lag=0, panel settle (original conventions)", dict(lag=0, settle_px="panel")),
    ("svlib lag=0, FSP settle", dict(lag=0, settle_px="fsp")),
    ("svlib lag=1, FSP settle (PROTOCOL)", dict(lag=1, settle_px="fsp")),
]
daily = {}
for nm, over in variants:
    c = dict(rep, **over)
    p, t = L.run(B.book("BANKNIFTY"), c)
    daily[nm] = p
    for tag, (a, z) in (("IS", L.IS_RANGE), ("OOS", L.OOS_RANGE)):
        s = L.period_stats(p, t, a, z)
        rows.append(dict(engine=nm, period=tag, **tstats(t, a, z), sharpe=s["sharpe"],
                         ann_ret_pct=s["ann_ret_pct"], maxdd_pct=s["maxdd_pct"]))
out = pd.DataFrame(rows)
print(out.to_string(index=False))
out.to_csv(os.path.join(HERE, "engine_check_live_condor.csv"), index=False)

# trade-level match between original and lag=0/panel replica (entry dates)
c0 = dict(rep, lag=0, settle_px="panel")
p0, t0 = L.run(B.book("BANKNIFTY"), c0)
both = set(orig["entry_date"]) & set(t0["entry_date"])
print(f"\n   entry-date overlap original vs lag0/panel replica: {len(both)} of {len(orig)} original / {len(t0)} replica")
m = orig.merge(t0, on="entry_date", suffixes=("_o", "_r"))
if len(m):
    print(f"   on common entries: sign agreement of net = {np.mean(np.sign(m.net_o) == np.sign(m.net_r)):.2f}, "
          f"corr(R_o, R_r) = {np.corrcoef(m.R_o, m.R_r)[0,1]:.2f}")
