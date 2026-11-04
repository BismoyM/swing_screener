"""
run_is.py -- IN-SAMPLE ONLY (cycles with expiry 2021-01-14..2023-12-28), exactly as frozen in prereg.json.

ai_assisted: true

Stage A (29 configs) -> rank cells -> Stage B (24 new per top-2 cell) -> selection rule -> pick.json
Walk-forward inside IS (train 2021 -> 2022, train 2021-22 -> 2023) over stage A and over A+B.
No out-of-sample data is touched here (cycles are filtered by expiry <= 2023-12-28).

  HOME=/root/Bismoy_new/bismoy venv/bin/python3 research_lab/round3/nifty_weekly_condor/run_is.py
"""
import json
import os
import sys
import time

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import nengine as ne  # noqa: E402

YEARS = ["2021", "2022", "2023"]
ENTRIES = ["E5", "E3", "EF"]
GATES = ["G0", "GL", "T0", "T1", "T2", "R2", "X2", "X3", "X4", "P50"]


def stage_a_cfgs():
    out = []
    for en in ENTRIES:
        for g in GATES:
            if en == "EF" and g == "G0":
                continue                      # identical to E5|G0 (registered)
            c = dict(ne.BASE); c.update(entry=en, gate=g)
            out.append(c)
    return out


def stage_b_cfgs(cell):
    en, g = cell
    out = []
    for k in (0.8, 1.0, 1.25):
        for w in (0.3, 0.5):
            for x in ("X1", "X0", "XP", "XS"):
                if (k, w, x) == (1.0, 0.5, "X1"):
                    continue                  # = the stage-A config
                c = dict(ne.BASE); c.update(entry=en, gate=g, short_sd=k, wing_sd=w, exit=x)
                out.append(c)
    c = dict(ne.BASE); c.update(entry=en, gate=g, events=True)
    out.append(c)
    return out


def evaluate(E, cfgs, stage, all_trades):
    rows = []
    for c in cfgs:
        t = E.run(c, *ne.IS_EXP)
        s = ne.stats(t, YEARS)
        nm = ne.cfg_name(c)
        s.update(name=nm, stage=stage, **{f"cfg_{k}": v for k, v in c.items()})
        if len(t):
            s["avg_lots"] = round(float(t.lots.mean()), 2)
            s["capped_share"] = round(float(t.wing_capped.mean()), 3)
            s["stops"] = int((t.reason != "expiry").sum())
            tt = t.copy(); tt.insert(0, "config", nm); all_trades.append(tt)
        rows.append(s)
        print(f"  {stage} {nm:32s} n={s['trades']:3d} win={s['win']:5.1f} pf={s['pf']:5} net={s['net']:9,.0f} "
              f"y21={s['net2021']:8,.0f} y22={s['net2022']:8,.0f} y23={s['net2023']:8,.0f}", flush=True)
    return pd.DataFrame(rows)


def worst(df, years):
    return df[[f"net{y}" for y in years]].min(axis=1)


def trade_ok(df, years, total_min):
    m = df["trades"] >= total_min
    for y in years:
        m &= df[f"n{y}"] >= 20
    return m


def eligible(df, years, total_min=75):
    m = trade_ok(df, years, total_min)
    m &= df["win"] >= 70.0
    for y in years:
        m &= df[f"net{y}"] > 0
    m &= df["pf"] >= 1.2
    return m


def n_nonbase(df):
    return ((df["cfg_short_sd"] != 1.0).astype(int) + (df["cfg_wing_sd"] != 0.5).astype(int)
            + (df["cfg_exit"] != "X1").astype(int) + df["cfg_events"].astype(int))


def rank(df, years):
    d = df.copy()
    d["worst_year"] = worst(d, years)
    d["nonbase"] = n_nonbase(d)
    return d.sort_values(["worst_year", "net", "nonbase"], ascending=[False, False, True])


def yearly_stats(t, years):
    """per-config stats restricted to given exit years (for walk-forward)."""
    sub = t[t.exit_date.str[:4].isin(years)] if len(t) else t
    return ne.stats(sub, years)


def walk_forward(trades_by_cfg, names, label):
    out = []
    for train, test in ((["2021"], "2022"), (["2021", "2022"], "2023")):
        rows = []
        for nm in names:
            t = trades_by_cfg.get(nm)
            s = yearly_stats(t if t is not None else pd.DataFrame(), train)
            s["name"] = nm
            rows.append(s)
        d = pd.DataFrame(rows)
        m = eligible(d, train, total_min=20 * len(train))
        el = d[m]
        if len(el):
            d2 = el.copy()
            d2["worst_year"] = worst(d2, train)
            d2 = d2.sort_values(["worst_year", "net"], ascending=[False, False])
            pick = d2.iloc[0]["name"]
            t = trades_by_cfg[pick]
            tt = t[t.exit_date.str[:4] == test]
            res = dict(set=label, train="+".join(train), test=test, n_eligible=int(m.sum()), pick=pick,
                       test_trades=len(tt), test_win=round(100 * (tt.net > 0).mean(), 1) if len(tt) else 0.0,
                       test_net=float(tt.net.sum()))
        else:
            res = dict(set=label, train="+".join(train), test=test, n_eligible=0, pick="(flat)",
                       test_trades=0, test_win=0.0, test_net=0.0)
        out.append(res)
    return out


def main():
    t0 = time.time()
    E = ne.Engine()
    all_trades = []
    print("STAGE A (in-sample cycles 2021-01-14..2023-12-28)")
    A = evaluate(E, stage_a_cfgs(), "A", all_trades)

    # ---- cell ranking (registered)
    ok = trade_ok(A, YEARS, 75)
    ra = rank(A[ok], YEARS)
    cells = [(r.cfg_entry, r.cfg_gate) for r in ra.itertuples()][:2]
    if len(cells) < 2:
        rest = A[(~ok) & (A["trades"] >= 60)]
        for r in rank(rest, YEARS).itertuples():
            if len(cells) >= 2:
                break
            if (r.cfg_entry, r.cfg_gate) not in cells:
                cells.append((r.cfg_entry, r.cfg_gate))
    if len(cells) < 2:
        for r in A.sort_values("net", ascending=False).itertuples():
            if len(cells) >= 2:
                break
            if (r.cfg_entry, r.cfg_gate) not in cells:
                cells.append((r.cfg_entry, r.cfg_gate))
    print(f"\nTop-2 stage-A cells for stage B: {cells}\n")

    print("STAGE B")
    Bs = []
    for cell in cells:
        Bs.append(evaluate(E, stage_b_cfgs(cell), f"B:{cell[0]}|{cell[1]}", all_trades))
    B = pd.concat(Bs, ignore_index=True)
    G = pd.concat([A, B], ignore_index=True)
    G["worst_year"] = worst(G, YEARS)
    G["E1"] = trade_ok(G, YEARS, 75)
    G["eligible"] = eligible(G, YEARS)

    # ---- selection (registered)
    el = G[G["eligible"]]
    if len(el):
        pick = rank(el, YEARS).iloc[0]
        status = "ELIGIBLE"
    else:
        e1 = G[G["E1"]]
        pick = rank(e1, YEARS).iloc[0] if len(e1) else rank(G, YEARS).iloc[0]
        status = "NONE ELIGIBLE -> closest (E1 only), does NOT meet the IS bar"
    print(f"\nconfigs evaluated: {len(G)}  eligible: {int(G['eligible'].sum())}  E1(trade count): {int(G['E1'].sum())}")
    print(f"PICK [{status}]: {pick['name']}  worst-year {pick['worst_year']:,.0f}  net {pick['net']:,.0f}")

    trades = pd.concat(all_trades, ignore_index=True)
    trades.to_csv(os.path.join(HERE, "is_all_trades.csv.gz"), index=False)
    cols = ["stage", "name", "trades", "win", "pf", "net", "worst_year", "n2021", "n2022", "n2023",
            "net2021", "net2022", "net2023", "win2021", "win2022", "win2023", "maxdd", "worst_month",
            "months_pos_pct", "avgR", "avg_lots", "capped_share", "stops", "E1", "eligible"]
    G[cols].to_csv(os.path.join(HERE, "is_grid.csv"), index=False)

    # ---- walk-forward inside IS
    by_cfg = {nm: g.drop(columns=["config"]) for nm, g in trades.groupby("config")}
    wf = walk_forward(by_cfg, list(A["name"]), "stage A") + walk_forward(by_cfg, list(G["name"]), "A+B")
    wf = pd.DataFrame(wf)
    wf.to_csv(os.path.join(HERE, "is_walkforward.csv"), index=False)
    print("\nWalk-forward inside IS:")
    print(wf.to_string(index=False))

    pick_cfg = {k[4:]: (v.item() if hasattr(v, "item") else v) for k, v in pick.items() if k.startswith("cfg_")}
    with open(os.path.join(HERE, "pick.json"), "w") as fh:
        json.dump(dict(status=status, name=pick["name"], cfg=pick_cfg, cells=cells,
                       n_configs=int(len(G)), n_eligible=int(G["eligible"].sum()),
                       IS=dict(trades=int(pick["trades"]), win=float(pick["win"]), pf=float(pick["pf"]),
                               net=float(pick["net"]), worst_year=float(pick["worst_year"]),
                               net2021=float(pick["net2021"]), net2022=float(pick["net2022"]),
                               net2023=float(pick["net2023"]))), fh, indent=2)
    print(f"\ndone in {time.time()-t0:.0f}s")


if __name__ == "__main__":
    main()
