"""
run_is.py -- IN-SAMPLE run (2021-01-01..2023-12-31) of all 64 pre-registered configs at 1x and
2x slippage, and the pre-registered selection.  No 2024+ rows are put in the table.

ai_assisted: true

Outputs: is_results.csv, is_trades_all.csv.gz, is_equity_all.csv.gz, selection.json, run_is.out
"""
import time
from datetime import datetime

import pandas as pd

import common as K
import configs as C
import its_engine as E
import its_lib as L

pre = K.check_prereg()
t0 = time.time()
mkt = L.Market()
tab = L.build_table(mkt, C.IS[0], C.IS[1])
assert all(d <= C.IS[1] for s in tab for d in tab[s]), "IS table holds OOS dates"
print(f"IS table built in {time.time() - t0:.0f}s")

rows, trades, eqs = [], [], {}
stats_by = {}
for cfg in C.ALL:
    tr1, eq1, m1 = E.run(mkt, tab, cfg, C.IS[0], C.IS[1], slip=1.0, end_label="split_end")
    tr2, eq2, m2 = E.run(mkt, tab, cfg, C.IS[0], C.IS[1], slip=2.0, end_label="split_end")
    s1 = E.stats(tr1, eq1, C.IS[0], C.IS[1])
    s2 = E.stats(tr2, eq2, C.IS[0], C.IS[1])
    stats_by[cfg["id"]] = (s1, s2)
    r = K.row(cfg, s1, s2)
    r["peak_margin"] = m1["peak_margin"]
    r["max_open"] = m1["max_open"]
    if cfg["kind"] == "trend":
        chk = C.is_checks(s1, s2)
        r.update({"chk_" + k: v for k, v in chk.items()})
        r["n_checks"] = sum(chk.values())
        r["eligible"] = all(chk.values())
        r["score_worst_year"], _ = C.selection_key(s1)
    rows.append(r)
    for tr, lab in ((tr1, "1x"), (tr2, "2x")):
        if not tr.empty:
            t = tr.copy()
            t["slip"] = lab
            trades.append(t)
    eqs[cfg["id"]] = eq1
    print(f"{cfg['id']:32s} tr {s1['trades']:4d} win {s1['win']:5.1f} net {s1['net']:10,.0f} "
          f"(2x {s2['net']:10,.0f}) %/yr {s1['pct_per_year']:6.2f} dd {s1['max_dd']:9,.0f} "
          f"wm {s1['worst_month']:9,.0f} tr/yr {s1['trades_per_year']:5.1f}", flush=True)

res = pd.DataFrame(rows)
res.to_csv("is_results.csv", index=False)
pd.concat(trades, ignore_index=True).to_csv("is_trades_all.csv.gz", index=False)
pd.DataFrame(eqs).to_csv("is_equity_all.csv.gz")

# ---- selection (trend configs only)
tr_res = res[res["kind"] == "trend"].copy()
elig = tr_res[tr_res["eligible"]]
if len(elig):
    keyed = sorted(elig["config"], key=lambda c: C.selection_key(stats_by[c][0]), reverse=True)
    pick, how = keyed[0], "eligible: highest worst-IS-year net"
else:
    keyed = sorted(tr_res["config"], key=lambda c: (int(tr_res.set_index("config").loc[c, "n_checks"]),)
                   + C.selection_key(stats_by[c][0]), reverse=True)
    pick, how = keyed[0], "NONE eligible -> closest: most IS checks passed, then worst-IS-year net, then IS net"
sel = dict(written_at=datetime.now().isoformat(timespec="seconds"), rule=C.SELECTION_RULE, how=how, pick=pick,
           eligible=list(elig["config"]), n_eligible=int(len(elig)),
           ranking_top10=keyed[:10],
           pick_is=dict(stats_by[pick][0], net_2x=stats_by[pick][1]["net"]),
           pick_checks=C.is_checks(*stats_by[pick]))
K.jdump(sel, "selection.json")
print(f"\nSELECTION: {pick}  ({how}); eligible: {len(elig)}")
print(f"done in {time.time() - t0:.0f}s")
