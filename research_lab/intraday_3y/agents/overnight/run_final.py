"""FINAL: the frozen pick (pick.json) on DEV, HOLDOUT (run ONCE) and SEEN (info). Writes final_trades.csv and
final_results.json; prints every table the report needs. Nothing here feeds back into the choice."""
import json
import numpy as np, pandas as pd
import overnight_lib as ol
kit = ol.kit
data = kit.load(); F = ol.build_features(data)
P = json.load(open("pick.json")); cfg = P["cfg"]
pd.set_option("display.width", 220)
out, all_tr = {"pick": P["pick"], "cfg": cfg, "status": P["status"]}, []
for per in ("DEV", "HOLDOUT", "SEEN"):
    tr = ol.period_run(data, F, cfg, per)
    late = ol.period_run(data, F, cfg, per, entry_slots=ol.LATE_SLOTS)
    s, sl = ol.stats(tr), ol.stats(late)
    srt = tr["net_0.0003"].sort_values(ascending=False)
    s["net_ex_best5"] = round(float(srt.iloc[5:].sum()))
    out[per] = {k: (v.item() if hasattr(v, "item") else v) for k, v in s.items()}
    out[per + "_late_entry"] = {k: (v.item() if hasattr(v, "item") else v) for k, v in sl.items()}
    print(f"\n===== {per} {kit.PERIODS[per]} =====")
    print("final      ", out[per])
    print("late entry ", out[per + "_late_entry"])
    print("entry slots", tr["entry_slot"].value_counts().to_dict(), "| npicks", tr["npicks"].value_counts().to_dict())
    print(kit.monthly(tr).to_string())
    print(ol.yearly(tr).to_string())
    print("top symbols", tr["sym"].value_counts().head(8).to_dict())
    all_tr.append(tr.assign(period=per))
T = pd.concat(all_tr, ignore_index=True)
T.to_csv("final_trades.csv", index=False)
print("\n===== ALL PERIODS, calendar years (Rs2L, fixed Rs1.98L per decision, not compounded) =====")
print(ol.calendar_years(T).to_string())
print(ol.yearly(T).to_string())
json.dump(out, open("final_results.json", "w"), indent=1, default=str)
print("\nsaved final_trades.csv", len(T), "trades")
