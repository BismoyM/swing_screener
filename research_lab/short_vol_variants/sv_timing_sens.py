"""sv_timing_sens.py -- SENSITIVITY ONLY (protocol forbids same-day fills; nothing here is
selectable).  Re-runs all 36 stage-1/1b configs with lag=0 (decide AND fill on day t's settle,
same-day stop), i.e. the convention under which the live VRP condor was originally validated.
Question answered: does the FAIL hinge on next-day execution?  IS first; OOS only printed for
configs that would clear the IS bar under lag=0.   ai_assisted: true"""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import pandas as pd
import svlib as L, sv_backtest as B
pd.set_option("display.width", 250)
rows = []
for c in B.base_grid() + B.monthly_grid():
    c0 = dict(c, lag=0)
    p, t = B.evaluate(c0)
    s = L.period_stats(p, t, *L.IS_RANGE)
    rows.append(dict(name=c["name"], IS_trades=s["trades"], IS_sharpe=s["sharpe"], IS_ann=s["ann_ret_pct"],
                     _p=p, _t=t))
df = pd.DataFrame(rows)
print("lag=0 (same-day) IS results, sorted:")
print(df.drop(columns=["_p", "_t"]).sort_values("IS_sharpe", ascending=False).to_string(index=False))
el = df[(df.IS_trades >= 30) & (df.IS_sharpe > 0.5) & (df.IS_ann > 0)]
print(f"\nconfigs clearing the IS bar under lag=0: {len(el)}")
for _, r in el.iterrows():
    s = L.period_stats(r["_p"], r["_t"], *L.OOS_RANGE)
    print(f"  {r['name']}: OOS trades={s['trades']} sharpe={s['sharpe']} ann={s['ann_ret_pct']} maxdd={s['maxdd_pct']}")
df.drop(columns=["_p", "_t"]).to_csv(os.path.join(HERE, "timing_sensitivity_lag0_is.csv"), index=False)
