"""
is_lab.py -- IN-SAMPLE ONLY (2026-03-18 .. 2026-09-17, Angel cache).
Runs the pre-registered Stage-A grid (prereg.json), applies the pre-registered selection
rule, runs Stage-B robustness/plateau variants of the chosen config, and writes lock.json
(the choice + IS evidence + hashes) BEFORE any fresh data is loaded. Never reads Yahoo data.

  HOME=/root/Bismoy_new/bismoy /root/Bismoy_new/bismoy/swing_screener/venv/bin/python3 is_lab.py
"""
import os
import sys
import json
import time
import hashlib
from datetime import datetime

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import sel_core as sc   # noqa: E402

IS_RANGE = ("2026-03-18", "2026-09-17")
T_GRID, RS_GRID, RV_GRID = ["1015", "1030", "1045"], [0.02, 0.03, 0.04], [2, 3]
BASE = dict(mode="fixed", k=2, atr=3, mkt="up", tgt=None, size="split")


def sha(path):
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def gates(m):
    return {"n>=60": m["n"] >= 60, "net>0": m["net"] > 0, "PF>1.10": m["pf"] > 1.10,
            ">=4/6 months+": m["months_pos"] >= 4, "net@2xslip>0": (m["net_2x"] or 0) > 0,
            "ex-top3>0": m["net_ex_top3"] > 0}


def line(tag, name, m):
    return (f"{tag:6s} {name:<40} n={m['n']:4d} win={m['win']:5.1f} pf={m['pf']:6.3f} "
            f"net={m['net']:>8.0f} net2x={m['net_2x']:>8.0f} gross={m['gross']:>8.0f} "
            f"gbps={m['gross_bps']:>6.1f} ex3={m['net_ex_top3']:>8.0f} mpos={m['months_pos']} "
            f"t={m['t_day']:5.2f} dd={m['maxdd']:>7.0f} days={m['days']}")


def main():
    t0 = time.time()
    data = sc.Data(sc.load_panel(os.path.join(HERE, "panel_is.npz")))
    days = [i for i, d in enumerate(data.dates) if IS_RANGE[0] <= d <= IS_RANGE[1]]
    print(f"IS days={len(days)} {data.dates[days[0]]}..{data.dates[days[-1]]}  load {time.time()-t0:.1f}s")
    tried, rows = [], []

    def evaluate(c, tag):
        tr = sc.run(data, c, days)
        m = sc.metrics(tr, slip=0.0003, months=sc.IS_MONTHS)
        name = sc.cfg_name(c)
        tried.append(name)
        rows.append({"stage": tag, "name": name, **{k: v for k, v in m.items() if k != "monthly"},
                     **{f"m_{k}": v for k, v in m["monthly"].items()}})
        print(line(tag, name, m), flush=True)
        return m, tr

    # ---------------- Stage A (pre-registered grid)
    A = {}
    for t in T_GRID:
        for rs in RS_GRID:
            for rv in RV_GRID:
                c = dict(BASE, t=t, rs=rs, rvol=rv)
                A[(t, rs, rv)] = (c, *evaluate(c, "A"))

    def in_grid_neighbours(key):
        t, rs, rv = key
        out = []
        ti, ri = T_GRID.index(t), RS_GRID.index(rs)
        for dt in (-1, 1):
            if 0 <= ti + dt < len(T_GRID):
                out.append((T_GRID[ti + dt], rs, rv))
            if 0 <= ri + dt < len(RS_GRID):
                out.append((t, RS_GRID[ri + dt], rv))
        out.append((t, rs, 3 if rv == 2 else 2))
        return out

    ranked = []
    for key, (c, m, tr) in A.items():
        g = gates(m)
        nb = in_grid_neighbours(key)
        nb_ok = all(A[k][1]["net"] > 0 for k in nb)
        ranked.append((all(g.values()) and nb_ok, m["net_2x"], m["n"], key, g, nb_ok))
    eligible = [r for r in ranked if r[0]]
    print(f"\nStage A: {len(eligible)} of {len(ranked)} configs pass all IS gates + in-grid plateau")
    pool = eligible if eligible else ranked
    pool.sort(key=lambda r: (r[1], r[2]), reverse=True)
    chosen_key = pool[0][3]
    c_ch, m_ch, tr_ch = A[chosen_key]
    name_ch = sc.cfg_name(c_ch)
    print(f"CHOSEN (rule): {name_ch}  eligible={bool(eligible)}  gates={pool[0][4]}  in-grid plateau={pool[0][5]}")

    # ---------------- Stage B (robustness / plateau of the chosen config only)
    t, rs, rv = chosen_key
    neigh = {}
    for k in in_grid_neighbours(chosen_key):
        neigh[sc.cfg_name(A[k][0])] = A[k][1]
    stage_b = [dict(c_ch, k=1), dict(c_ch, atr=2), dict(c_ch, atr=4)]
    if t == "1015":
        stage_b.append(dict(c_ch, t="1000"))
    if t == "1045":
        stage_b.append(dict(c_ch, t="1100"))
    if rs == 0.02:
        stage_b.append(dict(c_ch, rs=0.01))
    if rs == 0.04:
        stage_b.append(dict(c_ch, rs=0.05))
    stage_b.append(dict(c_ch, rvol=1.5 if rv == 2 else 4))
    print()
    for c in stage_b:
        m, _ = evaluate(c, "B")
        neigh[sc.cfg_name(c)] = m
    info = {}
    for c in (dict(c_ch, mkt="all"), dict(c_ch, mode="scan", t0="1015", t1="1045")):
        m, _ = evaluate(c, "B-info")
        info[sc.cfg_name(c)] = m
    plateau_ok = all(m["net"] > 0 for m in neigh.values())
    print(f"\nplateau (all one-step neighbours net>0): {plateau_ok}")
    for n, m in neigh.items():
        print(f"   {n:<40} net={m['net']:>8.0f} pf={m['pf']:.3f} n={m['n']}")

    # ---------------- chosen config detail
    g = gates(m_ch)
    print("\nCHOSEN detail:", name_ch)
    print("  gates:", g)
    print("  IS months (18th..17th):", m_ch["monthly"])
    print("  calendar months:", sc.calendar_months(tr_ch))
    print("  exits:", tr_ch["reason"].value_counts().to_dict(),
          " avg notional:", round(tr_ch["notional"].mean()), " trades/day-with-trade:",
          round(len(tr_ch) / tr_ch["date"].nunique(), 2))
    cost_bps = 1e4 * (tr_ch["gross"] - tr_ch["net_0.0003"]).sum() / tr_ch["notional"].sum()
    print(f"  avg cost (charges+0.03%/side) = {cost_bps:.1f} bps of notional; gross {m_ch['gross_bps']:.1f} bps/trade")
    tr_ch.to_csv(os.path.join(HERE, f"trades_IS_{name_ch}.csv"), index=False)
    pd.DataFrame(rows).to_csv(os.path.join(HERE, "is_grid.csv"), index=False)

    lock = {
        "locked_at": datetime.now().isoformat(timespec="seconds"),
        "fresh_data_loaded_before_lock": False,
        "chosen": name_ch, "config": c_ch,
        "selection": "pre-registered rule in prereg.json (Stage A highest net@0.06% among gate+in-grid-plateau passers)",
        "stageA_eligible": [sc.cfg_name(A[r[3]][0]) for r in eligible],
        "is_metrics": m_ch, "is_gates": g, "is_gates_all_pass": all(g.values()),
        "plateau_neighbours": {n: {k: m[k] for k in ("n", "net", "net_2x", "pf")} for n, m in neigh.items()},
        "plateau_ok": plateau_ok,
        "info_variants": {n: {k: m[k] for k in ("n", "net", "net_2x", "pf")} for n, m in info.items()},
        "calendar_months": sc.calendar_months(tr_ch),
        "configs_tried": len(tried), "configs": tried,
        "sha256": {f: sha(os.path.join(HERE, f)) for f in ("sel_core.py", "is_lab.py", "prereg.json")},
    }
    with open(os.path.join(HERE, "lock.json"), "w") as fh:
        json.dump(lock, fh, indent=1, default=float)
    print(f"\nconfigs tried: {len(tried)}   lock.json written {lock['locked_at']}   total {time.time()-t0:.1f}s")


if __name__ == "__main__":
    main()
