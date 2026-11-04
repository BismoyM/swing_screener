"""
final_run.py -- the single config chosen by the pre-registered rule (selection.json):
  1. DEV re-run (must reproduce dev_grid.csv exactly) + the pre-registered DEV robustness checks
  2. HOLDOUT, run ONCE (guarded by holdout_done.flag) and SEEN (information only)
Writes final_trades.csv (all three periods), final_results.json, final_run.out.
"""
import json
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import ob_core as ob  # noqa: E402
import run_grid as rg  # noqa: E402

kit = ob.kit
FLAG = os.path.join(HERE, "holdout_done.flag")


def yearly(tr, col="net_0.0003"):
    t = tr.assign(y=tr["date"].str[:4], m=tr["date"].str[:7])
    out = []
    for y, g in t.groupby("y"):
        mm = g.groupby("m")[col].sum()
        out.append(dict(year=y, trades=len(g), win=round(100 * float((g[col] > 0).mean()), 1), net=round(float(g[col].sum())),
                        net_2x=round(float(g["net_0.0006"].sum())), months_pos=int((mm > 0).sum()), months=len(mm),
                        rs2L_becomes=round(200000 + float(g[col].sum()))))
    return pd.DataFrame(out)


def main():
    sel = json.load(open(os.path.join(HERE, "selection.json")))
    c = tuple(sel["final_tuple"])
    c = (c[0], float(c[1]), c[2], c[3])
    name = rg.cfg_name(c)
    data = kit.load()
    lines = [f"FINAL CONFIG (pre-registered rule, status: {sel['status']}): {name}"]

    # 1. DEV reproduction + robustness (DEV only)
    dev = rg.run_period(data, "DEV", configs=[c], log_every=0)[c]
    grid = pd.read_csv(os.path.join(HERE, "dev_grid.csv")).set_index("config")
    s_dev = kit.summary(dev)
    assert s_dev["n"] == grid.loc[name, "n"] and s_dev["net"] == grid.loc[name, "net"], "DEV does not reproduce the grid"
    lines.append(f"DEV  {s_dev}")
    rob = {}
    late = rg.run_period(data, "DEV", configs=[c], delay=1, log_every=0)[c]
    rob["entry_one_bar_later"] = kit.summary(late)
    nogate = rg.run_period(data, "DEV", configs=[c], gate=False, log_every=0)[c]
    rob["market_gate_removed"] = kit.summary(nogate)
    srt = dev.sort_values("net_0.0003", ascending=False)
    rob["net_without_best_5"] = round(float(srt["net_0.0003"].iloc[5:].sum()))
    y1, y2 = rg.year_nets(dev)
    rob["dev_year_nets"] = {"2022-11..2023-10": round(y1), "2023-11..2024-10": round(y2)}
    hr = dev.assign(h=((dev["dec_slot"] + 1) * 5 + 555) // 60).groupby("h")["net_0.0003"].agg(["size", "sum"])
    rob["by_decision_hour"] = {int(h): dict(n=int(r["size"]), net=round(float(r["sum"]))) for h, r in hr.iterrows()}
    for k_, v in rob.items():
        lines.append(f"DEV robustness {k_}: {v}")

    # 2. HOLDOUT once, then SEEN   (--dry: plumbing test that substitutes DEV, writes dry_* files, no flag)
    dry = "--dry" in sys.argv
    if dry:
        hold, seen = dev.copy(), dev.copy()
    else:
        if os.path.exists(FLAG):
            raise SystemExit("HOLDOUT already evaluated -- refusing to run it again")
        open(FLAG, "w").write(f"HOLDOUT evaluated once for {name}\n")
        hold = rg.run_period(data, "HOLDOUT", configs=[c], log_every=0)[c]
        seen = rg.run_period(data, "SEEN", configs=[c], log_every=0)[c]
    pre = "dry_" if dry else ""
    res = {"config": name, "selection_status": sel["status"]}
    allp = []
    for per, tr in (("DEV", dev), ("HOLDOUT", hold), ("SEEN", seen)):
        s = kit.summary(tr)
        s["gross_bps"] = round(float(tr["ret_bps"].mean()), 1) if len(tr) else 0.0
        s["reasons"] = tr["reason"].value_counts().to_dict() if len(tr) else {}
        res[per] = s
        lines.append(f"{per:8s} {s}")
        allp.append(tr.assign(period=per))
    res["dev_robustness"] = rob
    res["holdout_pass"] = bool(res["HOLDOUT"]["net"] > 0 and res["HOLDOUT"]["pf"] > 1.05)
    res["holdout_win_ge_60"] = bool(res["HOLDOUT"]["win"] >= 60)
    ft = pd.concat(allp, ignore_index=True)
    ft.to_csv(os.path.join(HERE, pre + "final_trades.csv"), index=False)
    mon = kit.monthly(ft)
    per_of_month = ft.assign(month=ft["date"].str[:7]).groupby("month")["period"].first()
    mon["period"] = per_of_month
    mon["net_2x"] = ft.assign(month=ft["date"].str[:7]).groupby("month")["net_0.0006"].sum().round(0)
    yr = yearly(ft)
    res["monthly"] = mon.reset_index().to_dict(orient="records")
    res["yearly"] = yr.to_dict(orient="records")
    json.dump(res, open(os.path.join(HERE, pre + "final_results.json"), "w"), indent=1, default=str)
    pd.set_option("display.width", 200)
    pd.set_option("display.max_rows", 200)
    lines.append("MONTHLY\n" + mon.to_string())
    lines.append("CALENDAR YEARS (Rs1.98L per decision, not compounded)\n" + yr.to_string(index=False))
    lines.append(f"HOLDOUT pass (net > 0 and PF > 1.05): {res['holdout_pass']} ; HOLDOUT win >= 60%: {res['holdout_win_ge_60']}")
    txt = "\n".join(lines)
    open(os.path.join(HERE, pre + "final_run.out"), "w").write(txt + "\n")
    print(txt)


if __name__ == "__main__":
    main()
