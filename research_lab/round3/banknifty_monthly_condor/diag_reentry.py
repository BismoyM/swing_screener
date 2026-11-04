"""diag_reentry.py -- post-hoc fidelity diagnostic (IS window only + equality check on stored OOS trades).
ai_assisted: true
Re-runs the three key configs on IS with no re-entry on a stop day (live-engine timing) and
checks that the default engine still reproduces the stored IS results exactly."""
import pandas as pd
import bmc_engine as E
import bmc_lib as L
import configs

IS_FROM, IS_LAST = "2021-01-01", "2023-12-29"
datas = {s: L.MonthlyData(s) for s in ("BANKNIFTY", "NIFTY")}
for D in datas.values():
    D.dates = [d for d in D.dates if d <= IS_LAST]
isr = pd.read_csv("is_results.csv").set_index("config")
G = configs.grid()
for cid in ["NF-C-g3-s1", "BN-A-g5-s1", "BN-L-g5-s1"]:
    tr0, eq0, _ = E.run(datas, G[cid], IS_FROM, IS_LAST, 1.0)
    s0 = E.stats(tr0, eq0, IS_FROM, IS_LAST)
    assert abs(s0["net"] - isr.loc[cid, "net"]) < 1 and s0["trades"] == isr.loc[cid, "trades"], "default changed!"
    tr1, eq1, _ = E.run(datas, G[cid], IS_FROM, IS_LAST, 1.0, no_reentry_on_stop_day=True)
    s1 = E.stats(tr1, eq1, IS_FROM, IS_LAST)
    print(f"{cid:12s} IS default: {s0['trades']} tr net {s0['net']:,.0f} dd {s0['max_dd']:,.0f} | "
          f"no re-entry on stop day: {s1['trades']} tr win {s1['win']} net {s1['net']:,.0f} dd {s1['max_dd']:,.0f}")
oos = pd.read_csv("trades_all_configs.csv")
oos = oos[(oos.split == "OOS") & (oos.slippage == 1.0)]
for cid in ["NF-C-g3-s1", "BN-A-g5-s1", "BN-L-g5-s1"]:
    x = oos[oos.config == cid]
    stops = x[x.reason == "stop"][["symbol", "exit_date"]]
    same = x.merge(stops, left_on=["symbol", "entry_date"], right_on=["symbol", "exit_date"], suffixes=("", "_s"))
    print(f"{cid:12s} OOS entries on the day a same-index stop closed: {len(same)}")
