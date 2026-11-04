"""
validate_sim.py -- simulator check (NOT a strategy config): reproduce the validated
reference backtest of the base early-strength rule (fresh_oos/fresh_backtest.py --source
angel, 2026-03-18..2026-09-17: 363 trades, net +38,792 @0.03%) with sel_core, and diff
trade by trade. IS data only.
"""
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import sel_core as sc   # noqa: E402

REF = ("/root/Bismoy_new/bismoy/swing_screener/research_lab/intraday_early_strength/fresh_oos/"
       "trades_angel_2026-03-18_2026-09-17.csv")


def main():
    data = sc.Data(sc.load_panel(os.path.join(HERE, "panel_is.npz")))
    days = [i for i, d in enumerate(data.dates) if "2026-03-18" <= d <= "2026-09-17"]
    cfg = dict(mode="fixed", t="1015", rs=1e-12, rvol=None, k=3, atr=3, mkt="all", tgt=None, size="fixedk")
    tr = sc.run(data, cfg, days)
    m = sc.metrics(tr)
    print("sel_core base rule:", {k: m[k] for k in ("n", "win", "pf", "net", "net_2x", "gross", "net_ex_top3")})
    ref = pd.read_csv(REF)
    ref = ref[ref.slip == 0.0003]
    print("reference          : n=%d net=%.0f gross=%.0f" % (len(ref), ref.net.sum(), ref.gross.sum()))
    a = tr.set_index(["date", "sym"])
    b = ref.set_index(["date", "sym"])
    common = a.index.intersection(b.index)
    print(f"same (date,sym) picks: {len(common)} / ref {len(b)} / mine {len(a)}")
    j = a.loc[common].join(b.loc[common], rsuffix="_ref")
    same_exit = np.isclose(j["exit"], j["exit_ref"], atol=0.011) & (j["reason"] == j["reason_ref"])
    print(f"identical entry/exit/reason on common picks: {int(same_exit.sum())}/{len(j)}")
    print("net diff on common picks: %.0f" % (j["net_0.0003"] - j["net"]).sum())
    only_mine = a.index.difference(b.index)
    only_ref = b.index.difference(a.index)
    print("only mine (first 8):", list(only_mine[:8]))
    print("only ref  (first 8):", list(only_ref[:8]))


if __name__ == "__main__":
    main()
