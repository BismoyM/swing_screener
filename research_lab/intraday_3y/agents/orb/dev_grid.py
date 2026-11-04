"""
dev_grid.py -- run the 56 pre-registered ORB configs on DEV only, apply the pre-registered selection rule,
then the 4 DEV-only diagnostics of the pick.  Writes grid_dev.csv, selection.json, dev_trades_pick.csv.
ai_assisted: true
  HOME=/root/Bismoy_new/bismoy ../../../../venv/bin/python3 dev_grid.py
"""
import json
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import orb_core as oc  # noqa: E402

kit = oc.kit
EXIT_NEIGH = {"mid1": ["mid2", "opp1"], "mid2": ["mid1", "midE", "opp2"], "midE": ["mid2", "oppE"],
              "opp05": ["opp1"], "opp1": ["opp05", "opp2", "mid1"], "opp2": ["opp1", "oppE", "mid2"],
              "oppE": ["opp2", "midE"]}


def extra(tr):
    if len(tr) == 0:
        return {}
    col = "net_0.0003"
    rs = tr["reason"].value_counts(normalize=True)
    h1 = tr[tr["date"] <= "2023-10-31"][col].sum()
    h2 = tr[tr["date"] > "2023-10-31"][col].sum()
    srt = np.sort(tr[col].values)
    return dict(gross_bps=round(float(tr["ret_bps"].mean()), 1), days=int(tr["date"].nunique()),
                picks_per_day=round(len(tr) / tr["date"].nunique(), 2),
                pct_target=round(100 * float(rs.get("target", 0)), 1), pct_stop=round(100 * float(rs.get("stop", 0)), 1),
                pct_eod=round(100 * float(rs.get("eod", 0)), 1), pct_gapstop=round(100 * float(rs.get("gapstop", 0)), 2),
                net_long=round(float(tr.loc[tr["side"] == "long", col].sum())),
                net_short=round(float(tr.loc[tr["side"] == "short", col].sum())),
                n_short=int((tr["side"] == "short").sum()),
                net_dev_y1=round(float(h1)), net_dev_y2=round(float(h2)),
                net_ex_top5=round(float(srt[:-5].sum())) if len(srt) > 5 else 0)


def neighbours(c):
    out = [dict(c, **{"or": 45 - c["or"]}), dict(c, side="both" if c["side"] == "long" else "long"),
           dict(c, rv=5 - c["rv"])]
    out += [dict(c, exit=e) for e in EXIT_NEIGH[c["exit"]]]
    return out


def main():
    data = kit.load()
    dev = kit.days(data, "DEV")
    grid = oc.grid56()
    print(f"DEV {data.dates[dev[0]]}..{data.dates[dev[-1]]}: {len(dev)} sessions, {len(grid)} configs", flush=True)
    res = oc.run_many(data, dev, grid, progress=True)
    rows = []
    for c in grid:
        name = oc.cfg_name(c)
        tr = res[name]
        rows.append(dict(name=name, kind="grid", **c, **kit.summary(tr), **extra(tr)))
    g = pd.DataFrame(rows)
    net = dict(zip(g["name"], g["net"]))
    g["eligible"] = (g["n"] >= 150) & (g["net"] > 0) & (g["pf"] >= 1.10) & (g["net_2x"] > 0)
    plat, nb_txt = [], []
    for c in grid:
        nbs = [oc.cfg_name(x) for x in neighbours(c)]
        pos = [net[x] > 0 for x in nbs]
        plat.append(sum(pos) / len(pos))
        nb_txt.append(";".join(f"{x}={net[x]:.0f}" for x in nbs))
    g["neigh_pos_frac"] = np.round(plat, 3)
    g["plateau"] = g["neigh_pos_frac"] >= 2 / 3 - 1e-9
    g["neighbours"] = nb_txt
    ok = g[g["eligible"] & g["plateau"]].sort_values(["net", "months_pos"], ascending=False)
    if len(ok):
        pick_name, qualified = ok.iloc[0]["name"], True
    else:
        pick_name, qualified = g.sort_values(["net", "months_pos"], ascending=False).iloc[0]["name"], False
    pick = next(c for c in grid if oc.cfg_name(c) == pick_name)
    print(f"\nPICK: {pick_name} (qualified={qualified})", flush=True)

    # ---- diagnostics (DEV only, information only)
    diags = [dict(pick, mode="stop"), dict(pick, late=1), dict(pick, rv=0), dict(pick, mkt=False)]
    dres = oc.run_many(data, dev, diags)
    drows = []
    for c in diags:
        tr = dres[oc.cfg_name(c)]
        drows.append(dict(name=oc.cfg_name(c), kind="diagnostic", **{k: c[k] for k in ("or", "side", "rv", "exit")},
                          **kit.summary(tr), **extra(tr)))
    g = pd.concat([g, pd.DataFrame(drows)], ignore_index=True)
    g.to_csv(os.path.join(HERE, "grid_dev.csv"), index=False)
    res[pick_name].to_csv(os.path.join(HERE, "dev_trades_pick.csv"), index=False)

    sel = dict(pick=pick, pick_name=pick_name, qualified=qualified,
               n_eligible=int(g["eligible"].fillna(False).astype(bool).sum()),
               n_eligible_plateau=int(len(ok)),
               eligible_plateau=ok[["name", "n", "win", "net", "net_2x", "pf", "t_day", "months_pos"]].to_dict("records"),
               dev_summary=kit.summary(res[pick_name]), configs_run=len(grid) + len(diags))
    with open(os.path.join(HERE, "selection.json"), "w") as f:
        json.dump(sel, f, indent=1, default=float)
    pd.set_option("display.width", 250)
    cols = ["name", "n", "win", "net", "net_2x", "per_year", "pf", "t_day", "months_pos", "worst_month",
            "gross_bps", "pct_target", "pct_stop", "net_dev_y1", "net_dev_y2", "eligible", "neigh_pos_frac"]
    print(g[cols].to_string(index=False))


if __name__ == "__main__":
    main()
