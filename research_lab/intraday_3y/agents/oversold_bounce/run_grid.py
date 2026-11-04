"""
run_grid.py -- the pre-registered 54-config grid on DEV ONLY (prereg.json), then the pre-registered
selection rule. Writes dev_grid.csv, dev_trades.csv.gz (every DEV trade of every config) and selection.json.

  HOME=/root/Bismoy_new/bismoy ../../../../venv/bin/python3 run_grid.py
"""
import itertools
import json
import os
import sys
import time

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import ob_core as ob  # noqa: E402

kit = ob.kit
PRE = json.load(open(os.path.join(HERE, "prereg.json")))
G = PRE["grid"]
TRIGS, XS, CONFS, EXITS = G["trigger"], G["X"], G["confirm"], G["exit"]
CONFIGS = list(itertools.product(TRIGS, XS, CONFS, EXITS))
assert len(CONFIGS) == G["n_configs"] == 54


def cfg_name(c):
    t, x, cf, ex = c
    return f"{t}_X{int(round(x * 100))}_{cf}_{ex.replace('/', '-')}"


def run_period(data, period, configs=CONFIGS, delay=0, gate=True, log_every=100):
    """Return {config: DataFrame of trades} for one period."""
    days = kit.days(data, period)
    rows = {c: [] for c in configs}
    entries = sorted({(t, x, cf) for (t, x, cf, _) in configs})
    cache = {}
    t0 = time.time()
    for i, d in enumerate(days):
        f = ob.day_features(data, d)
        if not gate:
            f["nret"] = np.where(np.isfinite(f["nret"]), np.maximum(f["nret"], 0.0), 0.0)
        for (t, x, cf) in entries:
            k, picks = ob.decide(f, t, x, cf)
            if k is None:
                continue
            notional = kit.DEPLOY / len(picks)
            for ex in EXITS:
                c = (t, x, cf, ex)
                if c not in rows:
                    continue
                tgt_mode, stop_mode = ex.split("/")
                for rank, s in enumerate(picks):
                    key = (d, s, k, len(picks), ex, delay)
                    if key not in cache:
                        r = ob.trade(data, d, s, k, notional, f, tgt_mode, stop_mode, delay=delay)
                        if r is not None:
                            r.update(dec_slot=int(k), rank=rank, n_picks=len(picks),
                                     z=round(float(f["z"][k][s]), 3), ret_dec=round(float(f["ret"][k][s]), 4),
                                     rsi=round(float(f["rsi"][k][s]), 1), atr_dec=round(float(f["atr"][k][s]), 5),
                                     nifty_ret=round(float(f["nret"][k]), 4))
                        cache[key] = r
                    if cache[key] is not None:
                        rows[c].append({**cache[key], "rank": rank})
        if log_every and (i + 1) % log_every == 0:
            print(f"  {period}: {i + 1}/{len(days)} days, {time.time() - t0:.0f}s", flush=True)
    return {c: pd.DataFrame(v) for c, v in rows.items()}


def year_nets(tr, col="net_0.0003"):
    if tr is None or len(tr) == 0:
        return 0.0, 0.0
    y1 = tr[(tr["date"] >= "2022-11-01") & (tr["date"] <= "2023-10-31")][col].sum()
    y2 = tr[(tr["date"] >= "2023-11-01") & (tr["date"] <= "2024-10-31")][col].sum()
    return float(y1), float(y2)


def neighbours(c):
    t, x, cf, ex = c
    out = []
    for dim, vals in ((0, TRIGS), (1, XS), (2, CONFS), (3, EXITS)):
        i = list(vals).index(c[dim])
        for j in (i - 1, i + 1):
            if 0 <= j < len(vals):
                n = list(c)
                n[dim] = vals[j]
                out.append(tuple(n))
    return out


def select(grid):
    """The pre-registered selection rule (prereg.json -> selection_rule)."""
    g = grid.set_index("config")
    byc = {r["config"]: r for _, r in grid.iterrows()}
    name = {c: cfg_name(c) for c in CONFIGS}
    score, plateau, eligible = {}, {}, {}
    for c in CONFIGS:
        nb = neighbours(c)
        nets = [byc[name[n]]["net"] for n in nb]
        score[c] = float(np.mean([byc[name[c]]["net"]] + nets))
        plateau[c] = float(np.mean([v > 0 for v in nets])) >= 0.75
        r = byc[name[c]]
        eligible[c] = bool(r["n"] >= 150 and r["net"] > 0 and r["net_2x"] > 0 and r["pf"] >= 1.10
                           and r["months_pos"] >= 50 and r["net_y1"] > 0 and r["net_y2"] > 0)
    grid["score"] = [round(score[c]) for c in CONFIGS]
    grid["plateau"] = [plateau[c] for c in CONFIGS]
    grid["eligible"] = [eligible[c] for c in CONFIGS]
    E = [c for c in CONFIGS if eligible[c] and plateau[c]]
    if E:
        B = max(E, key=lambda c: score[c])
        near = [c for c in E if score[c] >= 0.75 * score[B]]
        final = max(near, key=lambda c: (g.loc[name[c], "win"], score[c]))
        status = "PICKED"
    else:
        B = max(CONFIGS, key=lambda c: score[c])
        near, final, status = [], B, "FAILED_ON_DEV (fallback: highest score, run once on HOLDOUT for information)"
    return dict(status=status, n_eligible=int(sum(eligible.values())), n_eligible_plateau=len(E),
                best_score=name[B], best_score_value=round(score[B]),
                within_75pct=[name[c] for c in near], final=name[final], final_tuple=list(final)), grid


def main():
    data = kit.load()
    t0 = time.time()
    res = run_period(data, "DEV")
    print(f"DEV grid simulated in {time.time() - t0:.0f}s", flush=True)
    rows, alltr = [], []
    for c in CONFIGS:
        tr = res[c]
        s = kit.summary(tr)
        y1, y2 = year_nets(tr)
        nm = cfg_name(c)
        rows.append(dict(config=nm, trigger=c[0], X=c[1], confirm=c[2], exit=c[3], **s,
                         net_y1=round(y1), net_y2=round(y2),
                         tgt_rate=round(100 * float((tr["reason"] == "target").mean()), 1) if len(tr) else 0.0,
                         stop_rate=round(100 * float((tr["reason"] == "stop").mean()), 1) if len(tr) else 0.0,
                         gross_bps=round(float(tr["ret_bps"].mean()), 1) if len(tr) else 0.0,
                         days=int(tr["date"].nunique()) if len(tr) else 0))
        if len(tr):
            alltr.append(tr.assign(config=nm))
    grid = pd.DataFrame(rows)
    sel, grid = select(grid)
    grid.to_csv(os.path.join(HERE, "dev_grid.csv"), index=False)
    pd.concat(alltr).to_csv(os.path.join(HERE, "dev_trades.csv.gz"), index=False)
    json.dump(sel, open(os.path.join(HERE, "selection.json"), "w"), indent=1)
    pd.set_option("display.width", 250)
    pd.set_option("display.max_rows", 100)
    cols = ["config", "n", "win", "net", "net_2x", "pf", "months_pos", "worst_month", "t_day", "net_y1", "net_y2",
            "tgt_rate", "stop_rate", "gross_bps", "score", "plateau", "eligible"]
    print(grid[cols].sort_values("net", ascending=False).to_string(index=False))
    print(json.dumps(sel, indent=1))


if __name__ == "__main__":
    main()
