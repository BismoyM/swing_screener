"""
lock_is.py -- compute the full IS report for the pre-registered pick (pick_B.json) and write
lock.json (config + IS numbers + SHA-256 + timestamp) BEFORE any fresh data exists locally.
Two context-only configs are declared in the lock too (they cannot change the verdict):
  * best IS net cell of the whole grid regardless of trade count (open k0.4)
  * CONTROL: unconditional entry at 11:00 with the same stop/exit (is the dip signal better than random?)
"""
import os
import json
import hashlib
from datetime import datetime, timezone
import pandas as pd
import common as C
from grid_is import load, LOG

arr, feats = load()
primary = json.load(open(os.path.join(C.HERE, "pick_B.json")))
grid = pd.read_csv(LOG)
best_net = json.loads(grid.sort_values("net", ascending=False).iloc[0]["cfg"])
control = dict(primary, sig="always", k=0.0)


def full(cfg, label):
    t = C.run(arr, feats, cfg)
    t2 = C.run(arr, feats, cfg, slip=2 * C.SLIP)
    t66 = C.run(arr, feats, cfg, notional=66_000.0)
    s, s2, s66 = C.stats(t), C.stats(t2), C.stats(t66)
    h1 = C.stats(t[t.date <= "2026-06-17"]); h2 = C.stats(t[t.date > "2026-06-17"])
    out = {"name": C.cfg_name(cfg), "cfg": cfg, "IS": s, "IS_2xslip_net": s2["net"], "IS_2xslip_pf": s2["pf"],
           "IS_66k_net": s66["net"], "IS_66k_pf": s66["pf"],
           "IS_half1_net": h1["net"], "IS_half1_trades": h1["trades"],
           "IS_half2_net": h2["net"], "IS_half2_trades": h2["trades"]}
    print(f"\n[{label}] {out['name']}")
    for k_, v in out.items():
        if k_ not in ("cfg", "name"):
            print(f"   {k_}: {v}")
    t.to_csv(os.path.join(C.HERE, f"trades_IS_{label}.csv"), index=False)
    return out


P = full(primary, "primary")
S = full(best_net, "context_best_IS_net")
K = full(control, "context_control")
s = P["IS"]
checks = {"net>0": bool(s["net"] > 0), "PF>1.10": bool(s["pf"] > 1.10), ">=60 trades": bool(s["trades"] >= 60),
          ">=4/6 months positive": bool(s["months_pos"] >= 4), "net>0 at 2x slippage": bool(P["IS_2xslip_net"] > 0),
          "net ex-top3 > 0": bool(s["net_ex_top3"] > 0)}
plateau = pd.read_csv(os.path.join(C.HERE, "plateau.csv"))
checks["plateau: all one-step neighbours net>0"] = bool((plateau.net > 0).all())
print("\nIS validation checks for the primary:", json.dumps(checks, indent=1))
body = {"family": "nifty_reversion", "instrument": "NIFTYBEES (signals on NIFTY 50 index)",
        "notional": C.NOTIONAL, "slip_per_side": C.SLIP, "primary": P,
        "context_only": {"best_IS_net": S, "control": K},
        "IS_checks": checks, "IS_pass": all(checks.values()),
        "configs_tried_IS": int(len(grid)) + 1,           # + the control
        "fresh_window": [C.FRESH_START, C.FRESH_END]}
canon = json.dumps({"primary": primary, "best_IS_net": best_net, "control": control,
                    "notional": C.NOTIONAL, "slip": C.SLIP}, sort_keys=True)
body["sha256_of_locked_configs"] = hashlib.sha256(canon.encode()).hexdigest()
body["locked_at_utc"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
body["yahoo_file_present_at_lock"] = os.path.exists(os.path.join(C.HERE, "yahoo_5m_raw.pkl"))
json.dump(body, open(os.path.join(C.HERE, "lock.json"), "w"), indent=1, default=str)
print("\nLOCKED:", body["locked_at_utc"], body["sha256_of_locked_configs"],
      "| IS_pass:", body["IS_pass"], "| yahoo file present at lock:", body["yahoo_file_present_at_lock"])
