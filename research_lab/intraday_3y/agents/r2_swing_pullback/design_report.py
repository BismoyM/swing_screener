"""Frozen rule on the design panel: one continuous run 2022-11-01..2026-11-03, split A/B by ENTRY date,
pre-registered bar on B, identity check of the A trades vs the selection run. Writes frozen_design_*."""
import json
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import sp_core as sp  # noqa: E402
import vault_test as vt  # noqa: E402

PANEL = os.path.join(HERE, "..", "..", "panel4y")
START, A_END, B_START = "2022-11-01", "2024-10-31", "2024-11-01"


def bar(sm):
    checks = {"net_0.03>0": sm["net"] > 0, "net_0.06>0": (sm["net_2x"] or 0) > 0, "win>=60": sm["win"] >= 60,
              "pf>=1.15": sm["pf"] >= 1.15, "months_pos>=55": sm["months_pos"] >= 55, "t_day>=1.0": sm["t_day"] >= 1.0}
    return checks, all(checks.values())


def main():
    data, tr = vt.frozen_run(os.path.abspath(PANEL), START)
    end = data.dates[-1]
    tr.to_csv(os.path.join(HERE, "frozen_design_trades.csv"), index=False)
    A = tr[tr.entry_date <= A_END]
    B = tr[tr.entry_date >= B_START]
    # identity with the selection run
    g = pd.read_csv(os.path.join(HERE, "grid_A_trades.csv.gz"))
    g = g[g.cid == vt.CONFIG_ID]
    keycols = ["entry_date", "date", "sym", "entry", "exit", "shares", "reason"]
    same = (len(g) == len(A)) and (g[keycols].reset_index(drop=True).astype(str)
                                   .equals(A[keycols].reset_index(drop=True).astype(str)))
    print("A trades identical to the selection run:", same, len(g), len(A))
    out = {"config": vt.CONFIG_ID, "A_identical_to_selection_run": bool(same)}
    for name, t, a, b in (("all", tr, START, end), ("A", A, START, A_END), ("B", B, B_START, end)):
        print(f"\n################ {name} ################")
        s1, s2 = vt.report(t, a, b)
        out[name] = s1
        out[name + "_0.06"] = s2
        out[name + "_windows"] = sp.per_window(t, a, b).to_dict("records")
    checks, ok = bar(out["B"])
    out["B_bar_checks"] = {k: bool(v) for k, v in checks.items()}
    out["B_passes_bar"] = bool(ok)
    print("\nPRE-REGISTERED BAR ON B:", checks, "->", "PASS" if ok else "FAIL")
    with open(os.path.join(HERE, "frozen_design_results.json"), "w") as f:
        json.dump(out, f, indent=2, default=lambda x: x.item() if isinstance(x, np.generic) else str(x))


if __name__ == "__main__":
    main()
