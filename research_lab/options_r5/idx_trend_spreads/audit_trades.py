"""
audit_trades.py -- independent spot-check of a few trades of the pick from the RAW parquet rows
(no bmc_lib screens): prints the daily settle path of both legs, the cost-to-close vs the stop
level, and recomputes the expiry settlement against the FSP.  Read-only, post-hoc.

ai_assisted: true
"""
import os

import pandas as pd

PQ = os.path.expanduser("~/gamma_lab_data/parquet/by_symbol")
tr = pd.concat([pd.read_csv("pick_is_trades.csv").assign(period="IS"),
                pd.read_csv("oos_pick_trades.csv").assign(period="OOS")], ignore_index=True)
picks = pd.concat([tr.nsmallest(3, "net"), tr[tr["reason"] == "expiry"].sample(3, random_state=7)])
cache = {}
import its_lib as L
mkt = L.Market()
REDATE = {s_: mkt.D[s_].redate for s_ in mkt.syms}
for _, t in picks.iterrows():
    sym = t["symbol"]
    if sym not in cache:
        df = pd.read_parquet(os.path.join(PQ, f"{sym}.parquet"),
                             columns=["trade_date", "expiry", "strike", "option_type", "settle", "volume_lots"])
        cache[sym] = df
    df = cache[sym]
    o = "PE" if t["side"] == "P" else "CE"
    rows = df[(df["option_type"] == o) & (df["strike"].isin([t["short_strike"], t["long_strike"]]))
              & (df["trade_date"] >= t["entry_date"]) & (df["trade_date"] <= t["exit_date"])]
    exact = rows[rows["expiry"] == t["expiry"]]
    if exact.empty:                       # re-dated contract: fall back to the label(s) bmc_lib merged
        exact = rows[rows["expiry"].isin([k for k, v in REDATE[sym].items() if v == t["expiry"]])]
    rows = exact
    piv = rows.pivot_table(index="trade_date", columns="strike", values="settle", aggfunc="max")
    if t["short_strike"] in piv and t["long_strike"] in piv:
        piv["cost"] = piv[t["short_strike"]] - piv[t["long_strike"]]
    print(f"\n{t['period']} {sym} {t['side']} entry {t['entry_date']} exit {t['exit_date']} ({t['reason']}) "
          f"legs {t['legs']} lots {t['lots']} units {t['units']}")
    print(f"  credit after slippage {t['credit']:.2f}; stop when cost >= 3 x credit = {3 * t['credit']:.2f}; "
          f"exit cost {t['exit_cost']:.2f}; net Rs{t['net']:,.0f}; spot exit {t['spot_exit']}")
    if t["short_strike"] in piv and t["long_strike"] in piv:
        o_i = 1 if t["side"] == "P" else 0
        piv["clean_cost"] = [
            (lambda a, b: a - b if (a is not None and b is not None) else float("nan"))(
                mkt.mark(sym, d, t["expiry"], t["short_strike"], o_i) if d < t["expiry"] else None,
                mkt.mark(sym, d, t["expiry"], t["long_strike"], o_i) if d < t["expiry"] else None)
            for d in piv.index]
    print(piv.round(2).to_string())
    if t["reason"] == "expiry":
        ST = t["spot_exit"]
        k_s, k_l = t["short_strike"], t["long_strike"]
        intr = (max(k_s - ST, 0) - max(k_l - ST, 0)) if t["side"] == "P" else (max(ST - k_s, 0) - max(ST - k_l, 0))
        print(f"  FSP {ST}: spread intrinsic {intr:.2f} vs engine exit_cost {t['exit_cost']:.2f}; gross check "
              f"{(t['credit'] - intr) * t['units']:,.0f} vs engine {t['gross']:,.0f}")
