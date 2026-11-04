"""run_is.py -- all 40 pre-registered configs on the IN-SAMPLE window, then the selection rule.
ai_assisted: true
Outputs: is_results.csv, is_trades_all.csv, selection.json. Touches no 2024+ data."""
import json

import pandas as pd

import bmc_engine as E
import bmc_lib as L
import configs

IS_FROM, IS_LAST = "2021-01-01", "2023-12-29"

datas = {s: L.MonthlyData(s) for s in ("BANKNIFTY", "NIFTY")}
for D in datas.values():                        # hard guard: IS run never sees 2024+ dates
    D.dates = [d for d in D.dates if d <= IS_LAST]

rows, all_tr = [], []
for cid, cfg in configs.grid().items():
    res = {}
    for slip in (1.0, 2.0):
        tr, eq, meta = E.run(datas, cfg, IS_FROM, IS_LAST, slip, end_label="split_end")
        st = E.stats(tr, eq, IS_FROM, IS_LAST)
        res[slip] = (tr, eq, meta, st)
        if not tr.empty:
            all_tr.append(tr.assign(config=cid, slippage=slip, split="IS"))
    tr, eq, meta, st = res[1.0]
    st2 = res[2.0][3]
    y = st["years"]
    row = dict(config=cid, trades=st["trades"], win=st["win"], pf=st["pf"], net=st["net"],
               net_2pct=st2["net"], max_dd=st["max_dd"], worst_month=st["worst_month"],
               worst_trade=st["worst_trade"], avg_trade=st["avg_trade"], stops=st["stops"],
               months_pos_pct=st["months_pos_pct"], months_pos_all_pct=st["months_pos_all_pct"],
               net_2021=y.get("2021", {}).get("net", 0.0), net_2022=y.get("2022", {}).get("net", 0.0),
               net_2023=y.get("2023", {}).get("net", 0.0), peak_margin=meta["peak_margin"],
               max_open=meta["max_open"], skips=json.dumps(meta["skips"]))
    e1 = row["net"] > 0 and row["net_2pct"] > 0
    e2 = row["win"] >= 65.0
    e3 = min(row["net_2021"], row["net_2022"], row["net_2023"]) >= 0
    e4 = row["trades"] >= 30
    row.update(E1_net_pos_1and2=e1, E2_win65=e2, E3_years_nonneg=e3, E4_trades30=e4,
               eligible=e1 and e2 and e3 and e4,
               score=row["net"] / max(abs(row["max_dd"]), 5000.0))
    rows.append(row)
    print(f"{cid:16s} tr {row['trades']:3d} win {row['win']:5.1f} pf {row['pf']:5.2f} net {row['net']:9,.0f} "
          f"net2% {row['net_2pct']:9,.0f} dd {row['max_dd']:8,.0f} yrs {row['net_2021']:8,.0f} "
          f"{row['net_2022']:8,.0f} {row['net_2023']:8,.0f} score {row['score']:5.2f} "
          f"{'ELIGIBLE' if row['eligible'] else ''}", flush=True)

df = pd.DataFrame(rows)
df.to_csv("is_results.csv", index=False)
pd.concat(all_tr, ignore_index=True).to_csv("is_trades_all.csv", index=False)

elig = df[df["eligible"]].sort_values(["score", "net"], ascending=False)
if len(elig):
    sel, note = elig.iloc[0]["config"], "best IS score among eligible configs"
else:
    pool = df[df["E4_trades30"]].sort_values(["score", "net"], ascending=False)
    sel, note = pool.iloc[0]["config"], "NO config met the IS bar; best score among >=30-trade configs"
out = dict(selected=sel, note=note, n_eligible=int(df["eligible"].sum()),
           eligible_ranked=elig[["config", "score", "net", "max_dd", "win", "trades"]].to_dict("records"))
json.dump(out, open("selection.json", "w"), indent=1)
print("\nSELECTED:", sel, "--", note, "| eligible:", int(df["eligible"].sum()))
