"""
run_wf_oos.py -- registered SECONDARY analysis, run once after the pick's OOS result was recorded
(run_oos.out / oos_result.json). It cannot change the pick.

ai_assisted: true

1) every one of the 77 IS configs re-run on all cycles 2021-01-14..2026-09-15 (IS years must reproduce
   is_grid.csv exactly -- asserted)
2) anchored walk-forward with the registered training rule: train 2021-23 -> 2024, 2021-24 -> 2025,
   2021-25 -> 2026 (partial). Flat when nothing is eligible.
3) the whole grid's OOS (2024-01..2026-09) as a post-pick diagnostic: is there anything in the family
   that held up, and did high-IS-win-rate variants keep their win rate?

  HOME=/root/Bismoy_new/bismoy venv/bin/python3 research_lab/round3/nifty_weekly_condor/run_wf_oos.py
"""
import json
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import nengine as ne  # noqa: E402
import run_is as ri  # noqa: E402

YALL = ["2021", "2022", "2023", "2024", "2025", "2026"]


def main():
    with open(os.path.join(HERE, "pick.json")) as fh:
        pk = json.load(fh)
    cells = [tuple(c) for c in pk["cells"]]
    cfgs = ri.stage_a_cfgs() + [c for cell in cells for c in ri.stage_b_cfgs(cell)]
    assert len(cfgs) == pk["n_configs"] == 77
    isg = pd.read_csv(os.path.join(HERE, "is_grid.csv")).set_index("name")
    E = ne.Engine()
    rows, by = [], {}
    for c in cfgs:
        nm = ne.cfg_name(c)
        t = E.run(c, ne.IS_EXP[0], ne.OOS_EXP[1])
        by[nm] = t
        s = ne.stats(t, YALL)
        for y in ("2021", "2022", "2023"):
            assert abs(s[f"net{y}"] - isg.loc[nm, f"net{y}"]) < 1e-6, (nm, y)
        o = t[t.expiry >= ne.OOS_EXP[0]]
        so = ne.stats(o, ["2024", "2025", "2026"])
        rows.append(dict(name=nm, IS_trades=int(isg.loc[nm, "trades"]), IS_win=isg.loc[nm, "win"],
                         IS_pf=isg.loc[nm, "pf"], IS_net=isg.loc[nm, "net"],
                         IS_worst_year=isg.loc[nm, "worst_year"],
                         OOS_trades=so["trades"], OOS_win=so["win"], OOS_pf=so["pf"], OOS_net=so["net"],
                         net2024=so["net2024"], net2025=so["net2025"], net2026=so["net2026"],
                         OOS_maxdd=so["maxdd"]))
    g = pd.DataFrame(rows)
    g.to_csv(os.path.join(HERE, "grid_full_oos_postpick.csv"), index=False)

    # ---- registered anchored walk-forward into the OOS years
    wf = []
    for test in ("2024", "2025", "2026"):
        train = [y for y in YALL if y < test]
        st = []
        for nm, t in by.items():
            sub = t[t.exit_date.str[:4].isin(train)]
            s = ne.stats(sub, train); s["name"] = nm
            st.append(s)
        d = pd.DataFrame(st)
        m = ri.eligible(d, train, total_min=20 * len(train))
        if m.any():
            d2 = d[m].copy(); d2["worst_year"] = ri.worst(d2, train)
            pick = d2.sort_values(["worst_year", "net"], ascending=[False, False]).iloc[0]["name"]
            tt = by[pick][by[pick].exit_date.str[:4] == test]
            wf.append(dict(train="2021-" + train[-1], test=test, n_eligible=int(m.sum()), pick=pick,
                           trades=len(tt), win=round(100 * (tt.net > 0).mean(), 1) if len(tt) else 0.0,
                           net=float(tt.net.sum())))
        else:
            # closest by the same score among trade-count-qualified configs, for information only
            q = ri.trade_ok(d, train, 20 * len(train))
            d3 = d[q].copy(); d3["worst_year"] = ri.worst(d3, train)
            best = d3.sort_values(["worst_year", "net"], ascending=[False, False]).iloc[0]
            wf.append(dict(train="2021-" + train[-1], test=test, n_eligible=0, pick="(flat)", trades=0,
                           win=0.0, net=0.0,
                           closest_not_eligible=f"{best['name']} (train win {best['win']}, worst train year {best['worst_year']:,.0f})"))
    wf = pd.DataFrame(wf)
    wf.to_csv(os.path.join(HERE, "wf_oos.csv"), index=False)
    print("Registered walk-forward into OOS years:")
    print(wf.to_string(index=False))

    print("\nPOST-PICK DIAGNOSTIC -- whole grid OOS (2024-01..2026-09), not used for any choice:")
    print(f"  configs with OOS net > 0: {int((g.OOS_net > 0).sum())} / {len(g)}")
    print(f"  configs with OOS net > 0 AND OOS win >= 70%: {int(((g.OOS_net > 0) & (g.OOS_win >= 70)).sum())}")
    print(f"  configs positive in all of 2024, 2025, 2026: {int(((g.net2024 > 0) & (g.net2025 > 0) & (g.net2026 > 0)).sum())}")
    print(f"  median OOS net {g.OOS_net.median():,.0f}; corr(IS net, OOS net) = {g[['IS_net','OOS_net']].corr().iloc[0,1]:.2f}")
    hw = g[g.IS_win >= 75].sort_values("IS_win", ascending=False)
    print(f"  IS win >= 75% configs ({len(hw)}): IS win median {hw.IS_win.median()}, OOS win median {hw.OOS_win.median()}, "
          f"OOS net median {hw.OOS_net.median():,.0f}, positive OOS {int((hw.OOS_net > 0).sum())}")
    pd.set_option("display.width", 250)
    print("\n  top 10 by IS worst-year (the selection score) with their OOS:")
    print(g.sort_values(["IS_worst_year", "IS_net"], ascending=False).head(10).to_string(index=False))
    print("\n  top 10 by OOS net (hindsight; NOT a selection):")
    print(g.sort_values("OOS_net", ascending=False).head(10).to_string(index=False))


if __name__ == "__main__":
    main()
