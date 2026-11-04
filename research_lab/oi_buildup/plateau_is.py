"""
plateau_is.py -- IN-SAMPLE ONLY plateau extension around the locked LS selection
(oi_mom k=60 R=20 N=15).  These configs are NOT used to re-select; they only test whether the
locked point sits on a plateau.  Also prints IS per-calendar-year stats of the locked config.

  HOME=/root/Bismoy_new/bismoy /root/Bismoy_new/bismoy/swing_screener/venv/bin/python3 plateau_is.py [oos]
"""
import sys

import numpy as np
import pandas as pd

import oi_backtest as bt
from oi_panel import load_panel

LOCKED = ("LS", "oi_mom", 60, 20, 15)
EXTENSION = [("LS", "oi_mom", 60, 10, 15), ("LS", "oi_mom", 60, 40, 15),
             ("LS", "oi_mom", 80, 20, 15), ("LS", "oi_mom", 60, 20, 10)]


def yearly(nav, years):
    out = {}
    for y in years:
        m = bt.metrics(nav, f"{y}-01-01", f"{y}-12-31")
        out[y] = (m.get("cagr"), m.get("sharpe"), m.get("maxdd"))
    return out


def main():
    show_oos = len(sys.argv) > 1 and sys.argv[1] == "oos"
    P = load_panel()
    rows = []
    for cfg in [LOCKED] + EXTENSION:
        mode, kind, k, R, N = cfg
        nav, tr, turn = bt.backtest(P, bt.make_score(P, kind, k), R, N, mode)
        row = dict(cfg=str(cfg), turn=round(turn, 2))
        m = bt.metrics(nav, *bt.IS)
        row.update({f"IS_{a}": b for a, b in m.items()})
        row["IS_trades"] = int(((tr.entry >= bt.IS[0]) & (tr.entry <= bt.IS[1])).sum())
        if show_oos:
            m = bt.metrics(nav, *bt.OOS)
            row.update({f"OOS_{a}": b for a, b in m.items()})
            row["OOS_trades"] = int(((tr.entry >= bt.OOS[0]) & (tr.entry <= bt.OOS[1])).sum())
        rows.append(row)
        yrs = (2021, 2022, 2023) + ((2024, 2025, 2026) if show_oos else ())
        print(cfg, "per-year (cagr, sharpe, maxdd):", yearly(nav, yrs))
    pd.set_option("display.width", 250)
    print(pd.DataFrame(rows).to_string(index=False))


if __name__ == "__main__":
    main()
