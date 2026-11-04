"""
is_grid.py -- in-sample grid + mechanical selection + LOCK for the NIFTY ORB (long only).
Follows prereg.json exactly. Touches no fresh data.

  HOME=/root/Bismoy_new/bismoy /root/Bismoy_new/bismoy/swing_screener/venv/bin/python3 is_grid.py
"""
import os
import json
import hashlib
from dataclasses import replace
from datetime import datetime

import pandas as pd

from orb_common import Cfg, load_is_nifty, simulate, stats, passes_is, cfg_dict

HERE = os.path.dirname(os.path.abspath(__file__))
IS_START, IS_END = "2026-03-18", "2026-09-17"
MAX_CONFIGS = 32

sig = load_is_nifty()
sig = sig[sig.index.normalize() <= pd.Timestamp(IS_END)]

results, trades = {}, {}


def run(cfg, stage):
    k = cfg.name()
    if k in results:
        return results[k]
    t = simulate(sig, cfg, IS_START, IS_END)
    s = stats(t)
    s.update(name=k, stage=stage, passes_is=passes_is(s), **cfg_dict(cfg))
    results[k], trades[k] = s, t
    print(f"[{stage}] {k:38s} n={s['trades']:3d} win={s.get('win', 0):5.1f} pf={s['pf']:.3f} "
          f"net={s['net']:7.0f} gross={s.get('gross', 0):7.0f} avg_bp={s.get('avg_gross_bp', 0):6.2f} "
          f"net2x={s.get('net_slip2', 0):7.0f} exTop3={s.get('net_ex_top3', 0):7.0f} "
          f"per={s.get('periods')} pass={s['passes_is']}", flush=True)
    return s


def neighbours(cfg):
    out = []
    for o in (cfg.or_min - 15, cfg.or_min + 15):
        if 15 <= o <= 45:
            out.append(replace(cfg, or_min=o))
    if cfg.stop == "ORlow":
        out.append(replace(cfg, stop="ORmid"))
    elif cfg.stop == "ORmid":
        out.append(replace(cfg, stop="ORlow"))
    else:
        out += [replace(cfg, atr_k=cfg.atr_k - 1), replace(cfg, atr_k=cfg.atr_k + 1)]
    ladder = [1.0, 2.0, 3.0, 0.0]                     # 0 = no target (furthest)
    i = ladder.index(cfg.target_r)
    out += [replace(cfg, target_r=ladder[j]) for j in (i - 1, i + 1) if 0 <= j < len(ladder)]
    h = int(cfg.cutoff[:2])
    out += [replace(cfg, cutoff=f"{h - 1:02d}:00"), replace(cfg, cutoff=f"{h + 1:02d}:00")]
    if cfg.filt != "none":
        out.append(replace(cfg, filt="none"))
    return out


# ---- stage A -------------------------------------------------------------------------
for o in (15, 30, 45):
    for st in ("ORlow", "ORmid", "ATR"):
        for tr in (0.0, 2.0):
            run(Cfg(or_min=o, stop=st, atr_k=3.0, target_r=tr, cutoff="13:00", filt="none"), "A")

# ---- stage B -------------------------------------------------------------------------
stage_a = [results[k] for k in results if results[k]["stage"] == "A"]
best_a = max(stage_a, key=lambda s: s["net"])
base = Cfg(**{f: best_a[f] for f in ("or_min", "stop", "atr_k", "target_r", "cutoff", "filt")})
for f in ("gap_up", "gap_down", "above_pc", "above_sma20"):
    run(replace(base, filt=f), "B")

# ---- selection with plateau (stage C) --------------------------------------------------
pool = sorted([s for s in results.values() if s["stage"] in ("A", "B")], key=lambda s: -s["net"])
chosen, plateau_log = None, []
for s in [p for p in pool if p["passes_is"]]:
    cfg = Cfg(**{f: s[f] for f in ("or_min", "stop", "atr_k", "target_r", "cutoff", "filt")})
    nb = neighbours(cfg)
    if len(results) + sum(1 for c in nb if c.name() not in results) > MAX_CONFIGS:
        plateau_log.append(f"{s['name']}: skipped (config cap)")
        continue
    nres = [run(c, "C") for c in nb]
    ok = all(r["net"] > 0 for r in nres)
    plateau_log.append(f"{s['name']}: neighbours " + ", ".join(f"{r['name']}={r['net']}" for r in nres)
                       + f" -> plateau {'OK' if ok else 'FAIL'}")
    if ok:
        chosen = (s, nres)
        break

is_pass = chosen is not None
if chosen is None:                                    # information-only lock of the IS-best config
    s = pool[0]
    cfg = Cfg(**{f: s[f] for f in ("or_min", "stop", "atr_k", "target_r", "cutoff", "filt")})
    nb = neighbours(cfg)
    if len(results) + sum(1 for c in nb if c.name() not in results) <= MAX_CONFIGS + 6:
        nres = [run(c, "C-info") for c in nb]
        plateau_log.append(f"(info) IS-best {s['name']}: neighbours "
                           + ", ".join(f"{r['name']}={r['net']}" for r in nres))
    else:
        nres = []
    chosen = (s, nres)

s, nres = chosen
cfg = Cfg(**{f: s[f] for f in ("or_min", "stop", "atr_k", "target_r", "cutoff", "filt")})

grid = pd.DataFrame(list(results.values()))
cols = ["stage", "name", "trades", "win", "pf", "net", "gross", "avg_gross_bp", "net_slip2", "pf_slip2",
        "net_ex_top3", "periods_pos", "periods", "maxdd", "t_stat", "stops", "targets", "eods", "passes_is"]
grid[cols].to_csv(os.path.join(HERE, "is_grid.csv"), index=False)
trades[cfg.name()].to_csv(os.path.join(HERE, f"trades_IS_{cfg.name()}.csv"), index=False)

lock = {
    "locked_at_utc": datetime.utcnow().isoformat(timespec="seconds") + "Z",
    "fresh_data_downloaded_before_lock": os.path.exists(os.path.join(HERE, "fresh_yahoo_5m.pkl")),
    "configs_tried": len(results),
    "is_gates_and_plateau_pass": is_pass,
    "config": cfg_dict(cfg),
    "config_name": cfg.name(),
    "is_stats": {k: v for k, v in s.items() if k not in cfg_dict(cfg)},
    "neighbours": [{"name": r["name"], "net": r["net"], "pf": r["pf"], "trades": r["trades"]} for r in nres],
    "plateau_log": plateau_log,
}
lock["config_sha256"] = hashlib.sha256(json.dumps(lock["config"], sort_keys=True).encode()).hexdigest()
with open(os.path.join(HERE, "lock.json"), "w") as f:
    json.dump(lock, f, indent=1, default=str)

print("\nconfigs tried:", len(results))
print("plateau log:")
for line in plateau_log:
    print("  ", line)
print("LOCKED:", cfg.name(), "IS pass (gates+plateau):", is_pass)
print(json.dumps(lock["is_stats"], default=str))
