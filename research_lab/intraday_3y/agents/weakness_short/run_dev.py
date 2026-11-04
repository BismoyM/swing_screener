"""
run_dev.py -- the pre-registered DEV search (prereg.json), DEV ONLY (2022-11-01..2024-10-31).
Stage 1: 24 entry configs (t x X x Y; kATR 3, no target, top 2). E* by the plateau rule.
Stage 2: 30 exit configs on E* (kATR x tgt x topN). FINAL config by the selection rule.
Writes dev_grid.csv (every config), final_pick.json, dev_pick_trades.csv. Never touches HOLDOUT/SEEN days.
"""
import json
import os
import resource
import sys
import time

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import wshort as W  # noqa: E402

kit = W.kit
T_GRID = ["1015", "1030", "1045", "1100"]
X_GRID = [0.02, 0.03, 0.04]
Y_GRID = [2, 3]
K_GRID = [2, 3, 4]
TGT_GRID = [1.0, 1.5, 2.0, 3.0, None]          # ordered: tighter target ... no target
TOP_GRID = [1, 2]
MIN_N = 80


def jsonable(x):
    if isinstance(x, dict):
        return {k: jsonable(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [jsonable(v) for v in x]
    if isinstance(x, (np.floating,)):
        return float(x)
    if isinstance(x, (np.integer,)):
        return int(x)
    return x


def main():
    t0 = time.time()
    data = kit.load()
    ctx = W.Ctx(data)
    dev = kit.days(data, "DEV")
    assert data.dates[dev[0]] >= "2022-11-01" and data.dates[dev[-1]] <= "2024-10-31"
    rows, trades = [], {}

    def evaluate(stage, cfg):
        name = W.cfg_name(cfg)
        if name not in trades:
            trades[name] = W.run_short(ctx, cfg, dev)
            s = W.stats(trades[name])
            rows.append(dict(stage=stage, cfg=name, **{k: cfg.get(k) for k in ("t", "X", "Y", "katr", "tgt", "top")},
                             **jsonable(s)))
            print(f"[{stage}] {name:40s} n={s['n']:4d} win={s['win']:5.1f} net={s['net']:>8,} net2x={s['net_2x']:>8,} "
                  f"pf={float(s['pf']):.2f} mpos={s['months_pos']:5.1f} t={s['t_day']:5.2f} gbps={s['gross_bps']:6.1f}",
                  flush=True)
        return next(r for r in rows if r["cfg"] == name)

    # ---------------- stage 1
    s1 = {}
    for t in T_GRID:
        for X in X_GRID:
            for Y in Y_GRID:
                cfg = dict(t=t, X=X, Y=Y, katr=3, tgt=None, top=2)
                s1[(t, X, Y)] = evaluate("S1", cfg)

    def nb1(t, X, Y):
        out = []
        ti, xi = T_GRID.index(t), X_GRID.index(X)
        for dt in (-1, 1):
            if 0 <= ti + dt < len(T_GRID):
                out.append((T_GRID[ti + dt], X, Y))
        for dx in (-1, 1):
            if 0 <= xi + dx < len(X_GRID):
                out.append((t, X_GRID[xi + dx], Y))
        out.append((t, X, [y for y in Y_GRID if y != Y][0]))
        return out

    cand1 = []
    for key, r in s1.items():
        nbs = [s1[k] for k in nb1(*key)]
        r["s1_all_nb_pos"] = all(n["net"] > 0 for n in nbs)
        r["s1_plateau_mean"] = round(float(np.mean([r["net"]] + [n["net"] for n in nbs])))
        if r["n"] >= MIN_N:
            cand1.append((key, r))
    q = [(k, r) for k, r in cand1 if r["s1_all_nb_pos"]]
    if q:
        estar_key, estar = max(q, key=lambda kr: kr[1]["net"])
        s1_rule = "highest DEV net among n>=80 configs whose neighbours are all net>0"
    else:
        estar_key, estar = max(cand1, key=lambda kr: kr[1]["s1_plateau_mean"])
        s1_rule = "FALLBACK: no n>=80 config had all neighbours net>0 -> highest plateau mean"
    print(f"\nE* = {estar['cfg']} ({s1_rule})\n", flush=True)

    # ---------------- stage 2
    t, X, Y = estar_key
    s2 = {}
    for kk in K_GRID:
        for tg in TGT_GRID:
            for top in TOP_GRID:
                cfg = dict(t=t, X=X, Y=Y, katr=kk, tgt=tg, top=top)
                r = evaluate("S2", cfg)
                r["in_s2"] = True
                s2[(kk, tg, top)] = r

    def nb2(kk, tg, top):
        out = []
        ki, gi = K_GRID.index(kk), TGT_GRID.index(tg)
        for dk in (-1, 1):
            if 0 <= ki + dk < len(K_GRID):
                out.append((K_GRID[ki + dk], tg, top))
        for dg in (-1, 1):
            if 0 <= gi + dg < len(TGT_GRID):
                out.append((kk, TGT_GRID[gi + dg], top))
        return out

    elig = []
    for key, r in s2.items():
        nbs = [s2[k] for k in nb2(*key)]
        r["s2_all_nb_pos"] = all(n["net"] > 0 for n in nbs)
        r["eligible"] = bool(r["n"] >= MIN_N and r["net"] > 0 and r["net_2x"] > 0 and float(r["pf"]) >= 1.10
                             and r["s2_all_nb_pos"])
        if r["eligible"]:
            elig.append((key, r))
    hi_win = [(k, r) for k, r in elig if r["win"] >= 60.0]
    if hi_win:
        pick_key, pick = max(hi_win, key=lambda kr: kr[1]["net"])
        rule = "eligible with DEV win >= 60%: highest DEV net"
        dev_pass = True
    elif elig:
        pick_key, pick = max(elig, key=lambda kr: kr[1]["net"])
        rule = "no eligible config reached 60% wins: highest DEV net among eligible"
        dev_pass = True
    else:
        pool = [(k, r) for k, r in s2.items() if r["n"] >= MIN_N] or list(s2.items())
        pick_key, pick = max(pool, key=lambda kr: kr[1]["net"])
        rule = "NO eligible config -> family FAILS on DEV; highest DEV net (n>=80) is run on HOLDOUT only to document"
        dev_pass = False
    kk, tg, top = pick_key
    final_cfg = dict(t=t, X=X, Y=Y, katr=kk, tgt=tg, top=top)
    print(f"\nFINAL = {pick['cfg']}  ({rule})", flush=True)

    grid = pd.DataFrame(rows)
    grid.to_csv(os.path.join(HERE, "dev_grid.csv"), index=False)

    # ---------------- diagnostics on the pick (DEV only; reported, never used to choose)
    tr = trades[W.cfg_name(final_cfg)].copy()
    tr.to_csv(os.path.join(HERE, "dev_pick_trades.csv"), index=False)
    y1 = tr[tr["date"] <= "2023-10-31"]
    y2 = tr[tr["date"] >= "2023-11-01"]
    late = W.run_short(ctx, final_cfg, dev, delay=1)
    net = tr["net_0.0003"].sort_values()
    diag = dict(dev_year1=jsonable(W.stats(y1)), dev_year2=jsonable(W.stats(y2)),
                dev_late_entry_5min=jsonable(W.stats(late)),
                dev_net_ex_top3=round(float(net.iloc[:-3].sum())) if len(net) > 3 else 0.0,
                dev_reasons=tr["reason"].value_counts().to_dict(),
                dev_avg_atr_pct=round(float(tr["atr_pct"].mean()) * 100, 3))
    out = dict(final_cfg=final_cfg, final_name=W.cfg_name(final_cfg), selection=rule, dev_pass=dev_pass,
               estar=estar["cfg"], estar_rule=s1_rule, n_configs=len(rows), dev=jsonable(W.stats(tr)),
               n_eligible=len(elig), eligible=[r["cfg"] for _, r in elig], diagnostics=diag,
               written_at=time.strftime("%Y-%m-%d %H:%M"))
    with open(os.path.join(HERE, "final_pick.json"), "w") as f:
        json.dump(jsonable(out), f, indent=1)
    print(json.dumps(jsonable(out), indent=1))
    print(f"configs={len(rows)}  [{time.time() - t0:.0f}s]  maxrss {resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024:.0f} MB")


if __name__ == "__main__":
    main()
