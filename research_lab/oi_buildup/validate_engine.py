"""
validate_engine.py -- sanity checks for oi_backtest.backtest (timing / cost accounting).

 1. random score                     -> ~zero gross, negative net (cost drag only)
 2. oracle: score = return of day t+1 intraday (unknowable at t) -> must be huge
    (proves the engine really earns day t+1's open->close when trading at the t+1 open)
 3. score = day-t close-to-close return (known at t) -> modest (reversal), not huge
 4. zero-cost run equals the cost-included run plus the cost drag (accounting identity)

  HOME=/root/Bismoy_new/bismoy /root/Bismoy_new/bismoy/swing_screener/venv/bin/python3 validate_engine.py
"""
import numpy as np
import pandas as pd

import oi_backtest as bt
from oi_panel import load_panel


def main():
    P = load_panel()
    rng = np.random.default_rng(0)
    cc = P["CC"]
    rnd = pd.DataFrame(rng.standard_normal(cc.shape), index=cc.index, columns=cc.columns)
    for name, sc in (("random", rnd),
                     ("oracle ID[t+1]", P["ID"].shift(-1)),
                     ("same-day CC[t] (reversal)", -np.log(P["CC"]))):
        nav, tr, turn = bt.backtest(P, sc, 1, 20, "LS")
        m = bt.metrics(nav, "2021-01-01", "2026-09-18")
        print(f"{name:28s} R=1 N=20 turn={turn:.2f}", m)
    saved = dict(bt.COST)
    bt.COST["LS"] = 0.0
    nav0, tr0, turn0 = bt.backtest(P, rnd, 5, 20, "LS")
    bt.COST.update(saved)
    nav1, tr1, turn1 = bt.backtest(P, rnd, 5, 20, "LS")
    print("random R=5 zero-cost:", bt.metrics(nav0, "2021-01-01", "2026-09-18"))
    print("random R=5 with cost:", bt.metrics(nav1, "2021-01-01", "2026-09-18"))
    yrs = len(nav1) / 252
    print(f"implied annual cost drag {(np.log(nav0.iloc[-1]) - np.log(nav1.iloc[-1])) / yrs * 100:.2f}%  "
          f"(turnover/period {turn1:.2f}, periods/yr {252/5:.0f}, expected ~"
          f"{turn1 * 0.0006 * 252 / 5 * 100 + 12 * 2 * 0.0012 * 100 * 0.8:.2f}% incl. rolls)")
    # LO with oracle should also be huge; LO random ~ market
    nav, tr, turn = bt.backtest(P, P["S_ID"].shift(-1), 1, 20, "LO")
    print("LO oracle:", bt.metrics(nav, "2021-01-01", "2026-09-18", P["NIFTY"]))
    nav, tr, turn = bt.backtest(P, rnd, 20, 20, "LO")
    print("LO random R=20:", bt.metrics(nav, "2021-01-01", "2026-09-18", P["NIFTY"]))


if __name__ == "__main__":
    main()
