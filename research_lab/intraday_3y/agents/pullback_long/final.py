"""
final.py -- runs the pre-registered selected config (selection.json) ONCE on HOLDOUT, and on DEV + SEEN.
Refuses to run again once final_results.json exists (HOLDOUT is looked at once; nothing changes afterwards).
Writes final_trades.csv (all three periods), final_monthly.csv, final_years.csv, final_results.json.
"""
import json
import os
import sys

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import pb_core as pb  # noqa: E402
from probe_decision import load_feat  # noqa: E402
from grid import stats  # noqa: E402
kit = pb.kit
OUT = os.path.join(HERE, "final_results.json")


def main():
    if os.path.exists(OUT):
        sys.exit("final_results.json exists: HOLDOUT was already evaluated once; refusing to re-run.")
    sel = json.load(open(os.path.join(HERE, "selection.json")))
    g = pd.read_csv(os.path.join(HERE, "grid_dev.csv")).set_index("config").loc[sel["config"]]
    rs, rv = {"rs2_rv2": (0.02, 2), "rs4_rv3": (0.04, 3)}[sel["config"][:7]]
    cfg = dict(rs=rs, rvol=rv, gate=g["gate"], lim=g["lim"], z=float(g["z"]), tgt="hodf", f=float(g["f"]),
               stop=float(g["stop"]), k=2)
    assert pb.cfg_name(cfg) == sel["config"]
    data = kit.load()
    feat = load_feat(data)
    cache = pb.DayCache(data)
    res, trades, months = dict(config=sel["config"], cfg=cfg, selection_rule=sel["rule"]), [], []
    for per in ("DEV", "HOLDOUT", "SEEN"):
        tr_all = pb.run(data, feat, cfg, kit.days(data, per), cache, keep_unfilled=True)
        s, tr = stats(tr_all)
        res[per] = s
        if len(tr):
            trades.append(tr.assign(period=per))
            m = kit.monthly(tr).reset_index()
            m["net_2x"] = tr.assign(month=tr["date"].str[:7]).groupby("month")["net_0.0006"].sum().round(0).values
            months.append(m.assign(period=per))
        cache.clear()
        print(per, json.dumps(s))
    tr = pd.concat(trades, ignore_index=True)
    tr.drop(columns=["filled"]).to_csv(os.path.join(HERE, "final_trades.csv"), index=False)
    pd.concat(months, ignore_index=True).to_csv(os.path.join(HERE, "final_monthly.csv"), index=False)
    # what Rs2L becomes: 12-month windows Nov..Oct and calendar years (fixed Rs1.98L per decision, not compounded)
    tr["y_nov"] = tr["date"].apply(lambda x: f"Nov{int(x[:4]) - (1 if int(x[5:7]) < 11 else 0)}-Oct{int(x[:4]) + (0 if int(x[5:7]) < 11 else 1)}")
    rows = []
    for key, grp in list(tr.groupby("y_nov")) + list(tr.groupby(tr["date"].str[:4])):
        m = grp.groupby(grp["date"].str[:7])["net_0.0003"].sum()
        rows.append(dict(window=key, trades=len(grp), win=round(100 * (grp["net_0.0003"] > 0).mean(), 1),
                         net=round(grp["net_0.0003"].sum()), net_2x=round(grp["net_0.0006"].sum()),
                         months_pos=int((m > 0).sum()), months_traded=len(m),
                         end_value_on_2L=round(kit.CAPITAL + grp["net_0.0003"].sum())))
    yrs = pd.DataFrame(rows)
    yrs.to_csv(os.path.join(HERE, "final_years.csv"), index=False)
    res["years"] = rows
    with open(OUT, "w") as fh:
        json.dump(res, fh, indent=1, default=float)
    print(yrs.to_string(index=False))


if __name__ == "__main__":
    main()
