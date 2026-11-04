"""
run_select.py -- prereg stage 1: evaluate the 40 selectable configs (+2 references) on A = 2022-11-01..2024-10-31
ONLY, apply the pre-registered selection rule, and freeze the pick in selection.json. No B day is simulated here.

  HOME=/root/Bismoy_new/bismoy ../../../../venv/bin/python3 run_select.py
"""
import json
import os
import sys
import time

import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rs_core as rc  # noqa: E402

OUT = rc.HERE


def main():
    if os.path.exists(os.path.join(OUT, "selection.json")):
        sys.exit("selection.json already exists -- the pick is frozen; refusing to re-select")
    t0 = time.time()
    data = rc.kit.load()
    dl = rc.kit.daily(data)
    ctx = rc.Ctx(data, dl)
    X = rc.regime_x(data, dl)
    a, b = rc.A_PERIOD
    days = rc.period_days(data, a, b)
    assert data.dates[days[-1]] <= "2024-10-31"
    sleeves = {}
    for name in ("long", "short"):
        for pkg in ("T", "H"):
            for gate in (True, False):
                sleeves[(name, pkg, gate)] = rc.run_sleeve(ctx, name, pkg, gate, days)
                print(f"sleeve {name} {pkg} gate={gate}: {len(sleeves[(name, pkg, gate)])} trades on A "
                      f"({time.time() - t0:.0f}s)", flush=True)
    rows, trades = [], {}
    for c in rc.grid():
        band = rc.BANDS[c["ind"]] if c["banded"] else 0.0
        st = rc.regime_state(X[c["ind"]], band)
        tr = rc.compose(sleeves[("long", c["pkg"], c["gate"])], sleeves[("short", c["pkg"], c["gate"])], st)
        trades[c["name"]] = tr
        s = rc.stats(tr)
        nl = int((tr["side"] == "long").sum()) if len(tr) else 0
        rows.append(dict(name=c["name"], ind=c["ind"], banded=c["banded"], pkg=c["pkg"], gate=c["gate"],
                         n_long=nl, n_short=s["n"] - nl, **s))
    for pkg in ("T", "H"):
        tr = rc.compose_noreg(sleeves[("long", pkg, True)], sleeves[("short", pkg, True)])
        s = rc.stats(tr)
        nl = int((tr["side"] == "long").sum())
        rows.append(dict(name=f"NOREG_{pkg}", ind="none", banded=False, pkg=pkg, gate=True, n_long=nl,
                         n_short=s["n"] - nl, **s))
    g = pd.DataFrame(rows)
    g.to_csv(os.path.join(OUT, "grid_A.csv"), index=False)

    # ---- pre-registered selection rule (A only)
    sel_g = g[~g["name"].str.startswith("NOREG")].set_index("name")
    cfgs = {c["name"]: c for c in rc.grid()}

    def eligible(nm):
        r = sel_g.loc[nm]
        own = (r["n"] >= 120 and r["net"] > 0 and r["net_2x"] > 0 and r["pf"] >= 1.10 and r["months_pos"] >= 55.0)
        nb = all(sel_g.loc[x, "net"] > 0 for x in rc.neighbours(cfgs[nm]))
        return bool(own and nb)

    sel_g["eligible"] = [eligible(nm) for nm in sel_g.index]
    el = sel_g[sel_g["eligible"]]
    if len(el):
        hw = el[el["win"] >= 65.0]
        pool, how = (hw, "eligible with A win >= 65%: highest A per_year") if len(hw) else \
            (el, "no eligible config has A win >= 65%: highest A per_year among eligible")
        a_pass = True
    else:
        pool, how, a_pass = sel_g[sel_g["n"] >= 120], "NONE eligible (family fails on A): highest A per_year, n >= 120", False
    pick = pool.sort_values(["per_year", "t_day"], ascending=False).index[0]
    sel_out = dict(pick=pick, cfg=cfgs[pick], band_value=(rc.BANDS[cfgs[pick]["ind"]] if cfgs[pick]["banded"] else 0.0),
                   selection=how, a_pass=a_pass, n_eligible=int(len(el)), eligible=list(el.index),
                   A=sel_g.loc[pick].to_dict(), neighbours={x: sel_g.loc[x, ["n", "win", "net", "pf"]].to_dict()
                                                             for x in rc.neighbours(cfgs[pick])},
                   written_at=time.strftime("%Y-%m-%d %H:%M:%S"), n_configs_evaluated=int(len(g)))
    json.dump(sel_out, open(os.path.join(OUT, "selection.json"), "w"), indent=1, default=float)
    trades[pick].to_csv(os.path.join(OUT, "pick_trades_A.csv"), index=False)

    pd.set_option("display.width", 250, "display.max_rows", 100)
    cols = ["n", "n_long", "n_short", "win", "net", "net_2x", "per_year", "months_pos", "worst_month", "pf", "t_day",
            "gross_bps", "eligible"]
    sel_g = sel_g.sort_values("per_year", ascending=False)
    print("\nGRID on A (2022-11-01..2024-10-31), sorted by per_year:")
    print(sel_g[cols].to_string())
    print("\nreferences (not selectable):")
    print(g[g["name"].str.startswith("NOREG")].set_index("name")[cols[:-1]].to_string())
    print(f"\nPICK: {pick}  ({how}); eligible: {len(el)} of {len(sel_g)}")
    print(json.dumps(sel_out["A"], default=float))
    print(f"done in {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
