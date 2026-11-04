"""
win70.py -- the pre-registered win-rate search (prereg_win70.json): stage 1 entry filters, stage 2 exits,
selection on DEV only, one look at HOLDOUT for the finalists, SEEN reported for information.

  HOME=/root/Bismoy_new/bismoy ../../venv/bin/python3 win70.py
"""
import itertools
import json
import os
import sys
from multiprocessing import Pool

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import explore as ex                                           # noqa: E402
import kit                                                     # noqa: E402
from explore import sc                                         # noqa: E402

PANEL = os.path.join(HERE, "panel_4y.npz")
PERIODS = {"DEV": ("2022-11-01", "2024-10-31"), "HOLDOUT": ("2024-11-01", "2026-02-28"),
           "SEEN": ("2026-03-01", "2026-11-03")}
BASE = {"mode": "fixed", "t": "1030", "k": 2, "atr": 3, "mkt": "up", "size": "split", "tgt": None}
LOCKED = {**BASE, "rs": 0.04, "rvol": 3}
TGTS, STOPS = [None, 1.0, 1.5, 2.0, 3.0], [2, 3, 4]

EXT = None
DAYS = {}
WORKERS = 4                     # shares the machine with the research agents


class KitData:
    """sel_core.Data's interface over kit's memory-mapped float32 panel (no private 3 GB copy)."""
    rvol = sc.Data.rvol

    def __init__(self, k):
        self.O, self.H, self.L, self.C, self.V = k.O, k.H, k.L, k.C, k.V
        self.NO, self.NC, self.dates, self.syms = k.NO, k.NC, k.dates, k.syms
        self.D, self.T, self.S = k.C.shape
        self.pc, self.npc, self.med_to = k.pc, k.npc, k.med_to
        self.cumV, self.nbar, self.atr_pct = k.cumv, k.nbar, k.atr
        self.n_open = k.NO[:, 0]
        self._rvol_cache = {}


def _init():
    global EXT, DAYS
    data = KitData(kit.load())
    EXT = ex.Ext(data)
    k = sc.hhmm_to_dec_slot("1030")
    EXT.day_hl(k)
    EXT.vwap(k)                                   # computed before forking: shared copy-on-write
    for name, (a, b) in PERIODS.items():
        DAYS[name] = [i for i, d in enumerate(data.dates) if a <= d <= b]


def evaluate(args):
    cfg, period = args
    tr = ex.run(EXT, cfg, DAYS[period])
    return ex.summary(tr)


def key(cfg):
    return json.dumps({k: cfg[k] for k in sorted(cfg)})


def main():
    _init()
    print({p: (EXT.data.dates[d[0]], EXT.data.dates[d[-1]], len(d)) for p, d in DAYS.items()})
    stage1 = [{**BASE, "rs": rs, "rvol": rv, "near_high": nh, "mkt_min": mm, "nifty_dma": dma}
              for rs, rv, nh, mm, dma in itertools.product([0.03, 0.04, 0.05], [2, 3, 5], [None, 0.6, 0.8],
                                                           [0.0, 0.003], [None, 20])]
    with Pool(WORKERS) as pool:
        r1 = pool.map(evaluate, [(c, "DEV") for c in stage1])
    rows = [{"stage": 1, "cfg": key(c), **{f"dev_{k}": v for k, v in m.items()}} for c, m in zip(stage1, r1)]
    ok1 = [(c, m) for c, m in zip(stage1, r1) if m["n"] >= 120 and m["pf"] >= 1.10]
    top5 = [c for c, m in sorted(ok1, key=lambda x: -x[1]["net"])[:5]]
    print(f"stage 1: {len(stage1)} configs, {len(ok1)} pass n>=120 & PF>=1.10; carried: {len(top5)}")

    stage2 = []
    for c in top5:
        for tgt, stop, xt, be in itertools.product(TGTS, STOPS, ["1515", "1400"], [None, 1.0]):
            stage2.append({**c, "tgt": tgt, "atr": stop, "exit": xt, "be": be})
    with Pool(WORKERS) as pool:
        r2 = pool.map(evaluate, [(c, "DEV") for c in stage2])
    rows += [{"stage": 2, "cfg": key(c), **{f"dev_{k}": v for k, v in m.items()}} for c, m in zip(stage2, r2)]
    pd.DataFrame(rows).to_csv(os.path.join(HERE, "win70_grid.csv"), index=False)
    print(f"stage 2: {len(stage2)} configs; total {len(rows)} (all in win70_grid.csv)")

    dev = {key(c): m for c, m in zip(stage2, r2)}

    def eligible(c, m, pf_min=1.15):
        return m["net"] > 0 and m["pf"] >= pf_min and m["n"] >= 120

    def neighbours_ok(c):
        ti, si = TGTS.index(c["tgt"]), STOPS.index(c["atr"])
        nb = []
        for j in (ti - 1, ti + 1):
            if 0 <= j < len(TGTS):
                nb.append({**c, "tgt": TGTS[j]})
        if c["tgt"] is None:
            nb.append({**c, "tgt": TGTS[-1]})
        for j in (si - 1, si + 1):
            if 0 <= j < len(STOPS):
                nb.append({**c, "atr": STOPS[j]})
        return all(dev[key(n)]["net"] > 0 for n in nb if key(n) in dev)

    cands = [(c, m) for c, m in zip(stage2, r2) if eligible(c, m) and neighbours_ok(c)]
    picks = {}
    if cands:
        picks["WIN-RATE PICK"] = max(cands, key=lambda x: (x[1]["win"], x[1]["net"]))[0]
        picks["MAX-NET PICK"] = max(cands, key=lambda x: x[1]["net"])[0]
    bands = [(50, 55), (55, 60), (60, 65), (65, 70), (70, 101)]
    for lo, hi in bands:
        band = [(c, m) for c, m in zip(stage2, r2) if eligible(c, m, 1.0) and lo <= m["win"] < hi]
        if band:
            picks[f"best in win {lo}-{min(hi, 100)}%"] = max(band, key=lambda x: x[1]["net"])[0]
    picks["LOCKED (live)"] = LOCKED

    report = {}
    with Pool(WORKERS) as pool:
        jobs = [(c, p) for c in picks.values() for p in PERIODS]
        res = pool.map(evaluate, jobs)
    it = iter(res)
    for name, c in picks.items():
        report[name] = {"cfg": c, **{p: next(it) for p in PERIODS}}
        h = report[name]["HOLDOUT"]
        report[name]["holdout_pass"] = bool(h["net"] > 0 and h["pf"] > 1.05 and h["win"] >= 60)
    with open(os.path.join(HERE, "win70_result.json"), "w") as f:
        json.dump(report, f, indent=1, default=str)
    for name, r in report.items():
        c = r["cfg"]
        desc = (f"rs {c['rs']} rvol {c['rvol']} near_high {c.get('near_high')} mkt_min {c.get('mkt_min', 0)} "
                f"dma {c.get('nifty_dma')} | tgt {c.get('tgt')} stop {c['atr']} exit {c.get('exit', '1515')} be {c.get('be')}")
        print(f"\n{name}: {desc}")
        for p in PERIODS:
            m = r[p]
            print(f"   {p:8s} n={m['n']:4d} win={m['win']:5.1f}% net={m['net']:>9,} per_year={m['per_year']:>8,} "
                  f"pf={m['pf']} months+={m['months_pos']}% worst_month={m['worst_month']:,} t={m['t_day']}")
        print(f"   holdout pass (net>0, PF>1.05, win>=60%): {r['holdout_pass']}")


if __name__ == "__main__":
    main()
