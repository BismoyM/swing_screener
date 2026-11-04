"""
final.py -- ONE-SHOT evaluation of the locked ORB config on DEV + HOLDOUT + SEEN.
ai_assisted: true
  * refuses to run unless lock.json exists and orb_core.py still matches its sha256
  * refuses to run twice (final_results.json present) -- HOLDOUT is looked at exactly once
Writes final_trades.csv (all three periods, with a 'period' column), final_monthly.csv, final_results.json.
"""
import hashlib
import json
import os
import sys

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import orb_core as oc  # noqa: E402

kit = oc.kit


def sha(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def main():
    lock_p, out_p = os.path.join(HERE, "lock.json"), os.path.join(HERE, "final_results.json")
    if not os.path.exists(lock_p):
        sys.exit("no lock.json -- lock the config first")
    if os.path.exists(out_p):
        sys.exit("final_results.json exists -- HOLDOUT has already been evaluated once; refusing to re-run")
    lock = json.load(open(lock_p))
    if sha(os.path.join(HERE, "orb_core.py")) != lock["orb_core_sha256"]:
        sys.exit("orb_core.py changed since the lock -- refusing")
    cfg = lock["config"]
    data = kit.load()
    trades, res = [], {"config": cfg, "config_name": oc.cfg_name(cfg), "lock_sha_check": lock["orb_core_sha256"]}
    for period in ("DEV", "HOLDOUT", "SEEN"):
        idx = kit.days(data, period)
        tr = oc.run_many(data, idx, [cfg])[oc.cfg_name(cfg)]
        tr.insert(0, "period", period)
        trades.append(tr)
        s = kit.summary(tr)
        s["sessions"] = len(idx)
        s["trade_days"] = int(tr["date"].nunique())
        s["gross_bps"] = round(float(tr["ret_bps"].mean()), 1)
        s["net_long"] = round(float(tr.loc[tr["side"] == "long", "net_0.0003"].sum()))
        s["net_short"] = round(float(tr.loc[tr["side"] == "short", "net_0.0003"].sum()))
        s["n_long"], s["n_short"] = int((tr["side"] == "long").sum()), int((tr["side"] == "short").sum())
        s["exit_mix"] = {k: int(v) for k, v in tr["reason"].value_counts().items()}
        srt = tr["net_0.0003"].sort_values().values
        s["net_ex_top5"] = round(float(srt[:-5].sum())) if len(srt) > 5 else 0.0
        res[period] = s
        print(period, json.dumps(s), flush=True)
    allt = pd.concat(trades, ignore_index=True)
    allt.to_csv(os.path.join(HERE, "final_trades.csv"), index=False)
    m = kit.monthly(allt)
    m["net_2x"] = allt.assign(month=allt["date"].str[:7]).groupby("month")["net_0.0006"].sum().round(0)
    m["period"] = allt.assign(month=allt["date"].str[:7]).groupby("month")["period"].first()
    m.to_csv(os.path.join(HERE, "final_monthly.csv"))
    yr = allt.assign(year=allt["date"].str[:4]).groupby("year").agg(
        trades=("net_0.0003", "size"), win=("net_0.0003", lambda x: round(100 * (x > 0).mean(), 1)),
        net=("net_0.0003", "sum"), net_2x=("net_0.0006", "sum"),
        first=("date", "min"), last=("date", "max"))
    yr["rs2L_becomes"] = (kit.CAPITAL + yr["net"]).round(0)
    yr["rs2L_becomes_2x"] = (kit.CAPITAL + yr["net_2x"]).round(0)
    res["calendar_years"] = json.loads(yr.round(0).to_json(orient="index"))
    res["HOLDOUT_pass"] = bool(res["HOLDOUT"]["net"] > 0 and res["HOLDOUT"]["pf"] > 1.05)
    res["HOLDOUT_win_ge_60"] = bool(res["HOLDOUT"]["win"] >= 60)
    res["credible_edge_bar"] = bool(res["HOLDOUT_pass"] and res["HOLDOUT"]["net_2x"] > 0 and res["HOLDOUT"]["t_day"] >= 1)
    with open(out_p, "w") as f:
        json.dump(res, f, indent=1, default=float)
    print(m.to_string())
    print(yr.to_string())
    print("HOLDOUT_pass", res["HOLDOUT_pass"], "win>=60", res["HOLDOUT_win_ge_60"], "credible", res["credible_edge_bar"])


if __name__ == "__main__":
    main()
