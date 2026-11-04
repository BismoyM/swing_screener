"""
run_final.py -- ONE-SHOT evaluation of the locked final config (final_pick.json) on HOLDOUT (and SEEN, info
only), plus the combination "live long rule on NIFTY-up days + this short rule on NIFTY-down days".
Refuses to run a second time (holdout_done.json) so HOLDOUT is looked at exactly once and nothing is tuned.
Writes final_trades.csv, combo_trades.csv, results.json and monthly/yearly tables (tables.txt).
"""
import json
import os
import sys
import time

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import wshort as W  # noqa: E402
from run_dev import jsonable  # noqa: E402

kit = W.kit
GUARD = os.path.join(HERE, "holdout_done.json")


def period_of(date):
    for p, (a, b) in kit.PERIODS.items():
        if a <= date <= b:
            return p
    return "pre"


def summ(tr):
    return jsonable(W.stats(tr))


def main():
    dry = "--dry" in sys.argv                    # pipeline test on DEV days only: no HOLDOUT/SEEN, no guard
    P = "dry_" if dry else ""
    attempts = 0
    if not dry and os.path.exists(GUARD):
        g0 = json.load(open(GUARD))
        if "finished" in g0:
            sys.exit(f"HOLDOUT already evaluated ({GUARD}); refusing to run again.")
        attempts = int(g0.get("attempts", 1))    # a crashed attempt printed nothing; recorded for the audit
    pick = json.load(open(os.path.join(HERE, "final_pick.json")))
    cfg = pick["final_cfg"]
    data = kit.load()
    ctx = W.Ctx(data)
    last = kit.PERIODS["DEV"][1] if dry else kit.PERIODS["SEEN"][1]
    all_days = [i for i, x in enumerate(data.dates) if kit.PERIODS["DEV"][0] <= x <= last]
    if not dry:
        with open(GUARD, "w") as f:                      # written BEFORE the run: one look only
            json.dump(dict(config=pick["final_name"], started=time.strftime("%Y-%m-%d %H:%M:%S"),
                           attempts=attempts + 1), f)

    # ---------------- the short rule, all three periods
    sh = W.run_short(ctx, cfg, all_days)
    sh["period"] = sh["date"].map(period_of)
    sh.to_csv(os.path.join(HERE, P + "final_trades.csv"), index=False)
    res = dict(config=pick["final_name"], cfg=cfg, selection=pick["selection"], dev_pass=pick["dev_pass"])
    for p in ("DEV", "HOLDOUT", "SEEN"):
        res[p] = summ(sh[sh["period"] == p])
    res["ALL"] = summ(sh)
    dev_check = res["DEV"]["net"] == pick["dev"]["net"] and res["DEV"]["n"] == pick["dev"]["n"]
    res["dev_matches_run_dev"] = bool(dev_check)

    # ---------------- diagnostics (reported only; the config is frozen)
    late = W.run_short(ctx, cfg, all_days, delay=1)
    late["period"] = late["date"].map(period_of)
    diag = {}
    for p in ("DEV", "HOLDOUT", "SEEN"):
        t = sh[sh["period"] == p]
        net = t["net_0.0003"].sort_values()
        diag[p] = dict(late_entry_5min=summ(late[late["period"] == p]),
                       net_ex_top3=round(float(net.iloc[:-3].sum())) if len(net) > 3 else 0.0,
                       reasons=t["reason"].value_counts().to_dict(),
                       avg_atr_pct=round(float(t["atr_pct"].mean()) * 100, 3) if len(t) else None,
                       symbols=int(t["sym"].nunique()),
                       worst_trade=round(float(net.iloc[0])) if len(net) else None,
                       best_trade=round(float(net.iloc[-1])) if len(net) else None)
    res["diagnostics"] = diag

    # ---------------- the live long rule and the combination
    lg = W.run_long_live(ctx, all_days)
    lg["period"] = lg["date"].map(period_of)
    res["long_rule_all"] = summ(lg)
    short_days = set(sh["date"])
    # one-book policy: the short decides first (10:15); if it opened a position, the 10:30 long sleeve skips the day
    k_short = kit.close_slot(cfg["t"])
    if k_short < W.LONG_SLOT:
        lg_kept = lg[~lg["date"].isin(short_days)]
        sh_kept = sh
    elif k_short > W.LONG_SLOT:
        lg_kept = lg
        sh_kept = sh[~sh["date"].isin(set(lg["date"]))]
    else:
        lg_kept, sh_kept = lg, sh
    displaced = lg[~lg.index.isin(lg_kept.index)]
    combo = pd.concat([lg_kept, sh_kept], ignore_index=True).sort_values(["date", "sleeve"]).reset_index(drop=True)
    union = pd.concat([lg, sh], ignore_index=True).sort_values(["date", "sleeve"]).reset_index(drop=True)
    combo.to_csv(os.path.join(HERE, P + "combo_trades.csv"), index=False)
    res["combo_policy"] = ("one book: short decides at %s; on days it opened a position the 10:30 long sleeve is skipped"
                           % cfg["t"])
    res["combo_overlap_days"] = int(len(set(lg["date"]) & short_days))
    res["combo_displaced_long"] = dict(n=int(len(displaced)), net=round(float(displaced["net_0.0003"].sum())) if len(displaced) else 0)
    for p in ("DEV", "HOLDOUT", "SEEN"):
        res[f"combo_{p}"] = summ(combo[combo["period"] == p])
        res[f"union_{p}"] = summ(union[union["period"] == p])
        res[f"long_{p}"] = summ(lg[lg["period"] == p])
    res["combo_ALL"] = summ(combo)
    res["union_ALL"] = summ(union)

    # ---------------- tables
    lines = []
    m_s = kit.monthly(sh)
    lines.append("SHORT RULE %s -- monthly (net after charges + 0.03%%/side)\n%s" % (pick["final_name"], m_s.to_string()))
    yt = W.year_tables(sh)
    lines.append("SHORT RULE -- calendar years on Rs2L\n%s" % yt["y"].to_string())
    lines.append("SHORT RULE -- Nov..Oct years on Rs2L\n%s" % yt["novoct"].to_string())
    c = combo.assign(month=combo["date"].str[:7], win=combo["net_0.0003"] > 0)
    g = c.groupby("month")
    mt = pd.DataFrame({
        "long_n": c[c.sleeve == "long"].groupby("month").size(),
        "long_net": c[c.sleeve == "long"].groupby("month")["net_0.0003"].sum().round(0),
        "short_n": c[c.sleeve == "short"].groupby("month").size(),
        "short_net": c[c.sleeve == "short"].groupby("month")["net_0.0003"].sum().round(0),
    }).reindex(sorted(c["month"].unique())).fillna(0)
    mt["trades"] = g.size()
    mt["win%"] = (100 * g["win"].mean()).round(1)
    mt["net"] = g["net_0.0003"].sum().round(0)
    mt["net@0.06%"] = g["net_0.0006"].sum().round(0)
    mt["cum"] = mt["net"].cumsum()
    mt["period"] = [period_of(m + "-15") for m in mt.index]
    lines.append("COMBINATION (live long on NIFTY-up days + short on NIFTY-down days, one book) -- monthly\n%s"
                 % mt.to_string())
    yc = W.year_tables(combo)
    lines.append("COMBINATION -- calendar years on Rs2L\n%s" % yc["y"].to_string())
    lines.append("COMBINATION -- Nov..Oct years on Rs2L\n%s" % yc["novoct"].to_string())
    yl = W.year_tables(lg)
    lines.append("LONG RULE ALONE (reproduction) -- Nov..Oct years on Rs2L\n%s" % yl["novoct"].to_string())
    with open(os.path.join(HERE, P + "tables.txt"), "w") as f:
        f.write("\n\n".join(lines) + "\n")
    res["short_monthly"] = {k: dict(v) for k, v in m_s.to_dict(orient="index").items()}
    res["combo_monthly"] = {k: dict(v) for k, v in mt.drop(columns=["period"]).to_dict(orient="index").items()}
    res["short_years"] = {k: v.to_dict(orient="index") for k, v in yt.items()}
    res["combo_years"] = {k: v.to_dict(orient="index") for k, v in yc.items()}
    with open(os.path.join(HERE, P + "results.json"), "w") as f:
        json.dump(jsonable(res), f, indent=1, default=str)
    if not dry:
        with open(GUARD, "w") as f:
            json.dump(dict(config=pick["final_name"], finished=time.strftime("%Y-%m-%d %H:%M:%S"),
                           attempts=attempts + 1, holdout=res["HOLDOUT"]), f, default=str)
    print("\n\n".join(lines))
    print(json.dumps(jsonable({k: res[k] for k in ("config", "DEV", "HOLDOUT", "SEEN", "ALL", "dev_matches_run_dev",
                                                   "diagnostics", "long_rule_all", "combo_overlap_days",
                                                   "combo_displaced_long", "combo_DEV", "combo_HOLDOUT", "combo_SEEN",
                                                   "combo_ALL", "union_ALL")}), indent=1, default=str))


if __name__ == "__main__":
    main()
