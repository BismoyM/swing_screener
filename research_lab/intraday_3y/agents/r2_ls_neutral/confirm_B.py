"""
confirm_B.py -- run the FROZEN rule (selection.json, chosen on A only) ONCE on B (2024-11-01..2026-11-03) and
apply the pre-registered confirmation bar. Writes confirm_B.json, frozen_B_trades.csv, frozen_all_trades.csv.
A flag file prevents a second B run from silently replacing the first.
"""
import json
import os
import sys

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import lsn_core as L  # noqa: E402

kit = L.kit
FLAG = os.path.join(HERE, "confirm_B_done.flag")
if os.path.exists(FLAG):
    sys.exit(f"B was already run once ({open(FLAG).read().strip()}); not re-running.")

sel = json.load(open(os.path.join(HERE, "selection.json")))
cfg = sel["frozen"]
data = kit.load()
ctx = L.Ctx(data)
B = L.period_days(data, "B")
A = L.period_days(data, "A")

trB = L.run(ctx, cfg, B)
sB = L.stats(trB)
blocks = L.block_table(trB)
b1 = float(blocks.loc[blocks["block"] == "B1", "net"].sum())
b2 = float(blocks.loc[blocks["block"] == "B2", "net"].sum())
bar = {"B net 0.03% > 0": sB["net"] > 0, "B net 0.06% > 0": sB["net_2x"] > 0, "B leg PF >= 1.10": sB["pf"] >= 1.10,
       "B per-day t >= 1.5": sB["t_day"] >= 1.5, "B1 > 0 and B2 > 0": (b1 > 0) and (b2 > 0)}
passed = all(bar.values())

trA = L.run(ctx, cfg, A)                      # must equal the A trades written by grid_A.py
prevA = pd.read_csv(os.path.join(HERE, "frozen_A_trades.csv"))
assert len(prevA) == len(trA) and abs(prevA["net_0.0003"].sum() - trA["net_0.0003"].sum()) < 1e-6
allt = pd.concat([trA, trB], ignore_index=True)
trB.to_csv(os.path.join(HERE, "frozen_B_trades.csv"), index=False)
allt.to_csv(os.path.join(HERE, "frozen_all_trades.csv"), index=False)

out = dict(frozen=sel["frozen_name"], family_fails_A=sel["family_fails_A"], B=sB, bar={k: bool(v) for k, v in bar.items()},
           passes_bar=bool(passed), B_blocks=blocks.to_dict("records"), A=L.stats(trA),
           ALL=L.stats(allt), ALL_blocks=L.block_table(allt).to_dict("records"))
with open(os.path.join(HERE, "confirm_B.json"), "w") as f:
    json.dump(out, f, indent=1, default=lambda x: x.item() if hasattr(x, "item") else str(x))
with open(FLAG, "w") as f:
    f.write(f"B run once for {sel['frozen_name']}: net {sB['net']}, passes={passed}\n")

print("FROZEN:", sel["frozen_name"], "| family fails on A:", sel["family_fails_A"])
print("B   :", sB)
print("bar :", {k: bool(v) for k, v in bar.items()}, "-> PASS" if passed else "-> FAIL")
print("A   :", out["A"])
print("ALL :", out["ALL"])
print(L.block_table(allt).to_string(index=False))
print(kit.monthly(allt).to_string())
