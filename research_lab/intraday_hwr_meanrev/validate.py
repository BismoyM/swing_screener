"""
validate.py -- out-of-sample test + robustness for the configs that passed in-sample.

The in-sample grid tried 1,728 configurations, so some will clear any bar by luck.
Nothing here is tuned: every config is frozen from the IS stage and run once on the
untouched OOS window. Acceptance requires win >= 70% AND net > 0 in BOTH windows,
plus an outlier check (does the profit survive removing the best 3 trades?) and a
neighbour plateau (do nearby parameters also work?).
"""
import json
import os

import numpy as np
import pandas as pd

from common import Data, IS_RANGE, OOS_RANGE
from hwr_strategy import run, summarise, BASE

HERE = os.path.dirname(os.path.abspath(__file__))
MIN_WIN = 70.0


def ex_top(df, n=3):
    if df.empty:
        return 0.0
    v = np.sort(df["net"].values)[::-1]
    return float(v[n:].sum())


def monthly(df):
    if df.empty:
        return {}
    m = df.copy()
    m["mo"] = m["date"].str[:7]
    return {k: round(float(v), 0) for k, v in m.groupby("mo")["net"].sum().items()}


def neighbours(cfg):
    out = []
    for dk in (-2, 2):
        c = dict(cfg); c["k"] = max(1, cfg["k"] + dk); c["name"] = f"k{c['k']}"
        out.append(c)
    for f in (0.8, 1.25):
        c = dict(cfg); c["tgt"] = round(cfg["tgt"] * f, 3); c["name"] = f"tgt x{f}"
        out.append(c)
        c = dict(cfg); c["stop"] = round(cfg["stop"] * f, 3); c["name"] = f"stop x{f}"
        out.append(c)
    for ds in (-3, 3):
        c = dict(cfg); c["slot"] = cfg["slot"] + ds; c["name"] = f"slot {c['slot']}"
        out.append(c)
    return out


def main():
    d = Data()
    isd, oosd = d.day_range(IS_RANGE), d.day_range(OOS_RANGE)
    cfgs = json.load(open(os.path.join(HERE, "cfgs.json")))
    grid = pd.read_csv(os.path.join(HERE, "is_grid.csv"))
    qual = grid[(grid["IS_win"] >= MIN_WIN) & (grid["IS_net"] > 0)]
    print(f"IS-qualifying configs: {len(qual)}   OOS days: {len(oosd)}\n")

    rows = []
    for name in qual["name"]:
        c = cfgs[name]
        di, do = run(d, c, isd), run(d, c, oosd)
        si, so = summarise(di), summarise(do)
        rows.append(dict(name=name, IS_n=si["n"], IS_win=si["win"], IS_pf=si["pf"],
                         IS_net=si["net"], OOS_n=so["n"], OOS_win=so["win"],
                         OOS_pf=so["pf"], OOS_net=so["net"], OOS_avg=so["avg"],
                         OOS_bps=so["avg_bps"], OOS_ex3=round(ex_top(do), 0)))
    res = pd.DataFrame(rows).sort_values("OOS_net", ascending=False)
    res.to_csv(os.path.join(HERE, "oos_results.csv"), index=False)
    print("=== every IS-qualifying config, measured once on OOS ===")
    print(res.to_string(index=False))

    passed = res[(res["OOS_win"] >= MIN_WIN) & (res["OOS_net"] > 0)]
    print(f"\n=== PASSED BOTH (win>={MIN_WIN}% and net>0, IS and OOS): {len(passed)} ===")
    if passed.empty:
        print("none -- no configuration survived out-of-sample.")
        return
    print(passed.to_string(index=False))

    best = passed.iloc[0]["name"]
    cfg = cfgs[best]
    print(f"\n\n################ detail: {best} ################")
    print(json.dumps({k: v for k, v in cfg.items() if k != "name"}, indent=1))
    di, do = run(d, cfg, isd), run(d, cfg, oosd)
    allr = pd.concat([di, do])
    for lbl, df in (("IS", di), ("OOS", do), ("ALL", allr)):
        s = summarise(df)
        print(f"\n{lbl}: n={s['n']} win={s['win']}% pf={s['pf']} net={s['net']:,.0f} "
              f"avg={s['avg']} avg_bps={s['avg_bps']} days={s['days']}")
        print(f"   monthly: {monthly(df)}")
        print(f"   net excluding best 3 trades: {ex_top(df):,.0f}")
        if not df.empty:
            rc = df["reason"].value_counts().to_dict()
            print(f"   exits: target={rc.get(0,0)} stop={rc.get(1,0)} eod={rc.get(2,0)}")

    print("\n=== neighbour plateau (OOS) ===")
    for nb in neighbours(cfg):
        s = summarise(run(d, nb, oosd))
        print(f"   {nb['name']:<14} n={s['n']:4d} win={s['win']:6.2f}% "
              f"pf={s['pf']:6.3f} net={s['net']:>9,.0f}")

    do.to_csv(os.path.join(HERE, "trades_OOS_best.csv"), index=False)
    di.to_csv(os.path.join(HERE, "trades_IS_best.csv"), index=False)
    json.dump({"best": best, "cfg": cfg}, open(os.path.join(HERE, "chosen.json"), "w"), indent=1)


if __name__ == "__main__":
    main()
