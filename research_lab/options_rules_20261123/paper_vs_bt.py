#!/usr/bin/env python3
"""paper_vs_bt.py -- why does the paper book (+Rs53k, Sep-Nov 2026) disagree with the 2021-26 backtest?   ai_assisted: true

A  EXITS:   replay every CLOSED paper trade's exact legs on daily bhavcopy CLOSE prices with the backtest's
            exit rules (time-stop at 1 DTE, stop, target -- checked once a day). Same entry premiums and
            charges as paper, so any P&L gap is purely intraday-vs-daily exit mechanics.
B  SIGNALS: run options_backtest.backtest_symbol (default HistoryProvider over options_history) for the
            paper's underlyings, Jun-15 .. Nov-23, and match its Sep-7+ entries to paper entries by
            (underlying, direction, entry within 2 days). Unmatched = the two engines pick different trades.
Research only; reads the paper ledger read-only.
RUN: cd swing_screener && HOME=/root/Bismoy_new/bismoy nice -n 10 venv/bin/python3 -B \
       research_lab/options_rules_20261123/paper_vs_bt.py
"""
import json
import os
import sqlite3
import sys
from collections import Counter, defaultdict
from datetime import date, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..", "..")))
import options_backtest as ob  # noqa: E402
import options_history as oh  # noqa: E402

LEDGER = os.path.expanduser("~/options_paper_trading.db")


def load_paper():
    c = sqlite3.connect("file:%s?mode=ro" % LEDGER, uri=True)
    c.row_factory = sqlite3.Row
    pos = {r["id"]: dict(r) for r in c.execute("select * from opt_positions where status='CLOSED'")}
    for p in pos.values():
        p["legs"] = []
    for l in c.execute("select * from opt_legs"):
        if l["position_id"] in pos:
            pos[l["position_id"]]["legs"].append(dict(l))
    return list(pos.values())


def replay_exit(p):
    """Daily-close replay of one paper trade. Returns (reason, exit_date, pnl) or None if no data."""
    d0 = date.fromisoformat(p["entry_date"])
    exp = date.fromisoformat(p["legs"][0]["expiry"][:10])
    series = {}
    for l in p["legs"]:
        df = oh.get_contract_series(p["underlying"], l["expiry"][:10], l["strike"], l["option_type"],
                                    d0, exp)
        if df is None or df.empty:
            return None
        series[(l["strike"], l["option_type"])] = {str(r.trade_date)[:10]: float(r.close)
                                                   for r in df.itertuples() if r.close == r.close}
    dates = sorted(set.intersection(*[set(s) for s in series.values()]))
    qty = p["legs"][0]["qty"]
    debit_u = p["net_debit"] / qty
    # manual_reconstruction rows have no stored levels -> live rule: stop -40%, target +50%
    stop = p["stop_premium"] if p["stop_premium"] is not None else debit_u * 0.6
    target = p["target_premium"] if p["target_premium"] is not None else debit_u * 1.5
    for ds in dates:
        d = date.fromisoformat(ds)
        if d <= d0:                      # entry day: paper filled intraday; first daily check is next session
            continue
        val = 0.0
        for l in p["legs"]:
            px = series[(l["strike"], l["option_type"])][ds]
            val += px if l["side"] == "BUY" else -px
        reason = None
        if (exp - d).days <= ob.TIME_STOP_DTE:
            reason = "TIME_STOP"
        elif val <= stop:
            reason = "STOP"
        elif val >= target:
            reason = "TARGET"
        if reason:
            debit = p["net_debit"] / qty
            return reason, ds, round((val - debit) * qty - (p["charges_total"] or 0))
    return None


def part_a(paper):
    rows, agg = [], Counter()
    for p in paper:
        r = replay_exit(p)
        if r is None:
            agg["no_data"] += 1
            continue
        reason, ds, pnl = r
        agg["n"] += 1
        agg["paper_pnl"] += p["net_pnl"]
        agg["daily_pnl"] += pnl
        agg["same_reason"] += reason == p["exit_reason"]
        agg["flip_win_to_loss"] += p["net_pnl"] > 0 and pnl <= 0
        agg["flip_loss_to_win"] += p["net_pnl"] <= 0 and pnl > 0
        rows.append({"id": p["id"], "und": p["underlying"], "entry": p["entry_date"],
                     "paper": [p["exit_reason"], p["exit_date"], round(p["net_pnl"])],
                     "daily": [reason, ds, pnl]})
    return dict(agg), rows


def part_b(paper):
    unders = sorted({p["underlying"] for p in paper})
    prov = ob.HistoryProvider()
    bt = []
    for u in unders:
        try:
            res = ob.backtest_symbol(prov, u, date(2026, 6, 15), date(2026, 11, 23), ob.BacktestConfig())
        except Exception as exc:  # report, don't hide
            print("B: %s failed: %s" % (u, exc), flush=True)
            continue
        for t in res["trades"] + res.get("open_at_end", []):
            if ob._as_date(t["entry_date"]) >= date(2026, 9, 7):
                bt.append({"und": u, "entry": ob._as_date(t["entry_date"]),
                           "dir": "BULLISH" if t.get("option_type") == "CE" or "BULL" in str(t.get("strategy")) else "BEARISH",
                           "pnl": t.get("net_pnl"), "reason": t.get("exit_reason")})
        print("B: done", u, flush=True)
    used, matched = set(), 0
    for p in paper:
        pe = date.fromisoformat(p["entry_date"])
        for i, t in enumerate(bt):
            if i in used or t["und"] != p["underlying"] or t["dir"] != p["direction"]:
                continue
            if abs((t["entry"] - pe).days) <= 2:
                used.add(i)
                matched += 1
                break
    bt_pnl = sum(t["pnl"] or 0 for t in bt)
    return {"paper_trades": len(paper), "bt_trades": len(bt), "matched": matched,
            "bt_closed_pnl": round(bt_pnl),
            "bt_win%": round(100.0 * sum((t["pnl"] or 0) > 0 for t in bt) / len(bt), 1) if bt else None}


def main():
    paper = load_paper()
    a, rows = part_a(paper)
    print("A (exits, same trades, daily closes):", a, flush=True)
    b = part_b(paper)
    print("B (signals):", b, flush=True)
    json.dump({"A": a, "A_rows": rows, "B": b}, open(os.path.join(HERE, "paper_vs_bt.json"), "w"),
              indent=1, default=str)


if __name__ == "__main__":
    main()
