"""
vault_test.py -- run the FROZEN swing-pullback rule (lock.json, config X15_TL_Satr3_Rrsi) unchanged on any kit panel.

  HOME=/root/Bismoy_new/bismoy /root/Bismoy_new/bismoy/swing_screener/venv/bin/python3 vault_test.py \
      --panel /root/Bismoy_new/bismoy/swing_screener/research_lab/intraday_3y/panel4y --start 2022-11-01

FROZEN RULE (decided on part A of the design data, see prereg.json / lock.json):
  Daily bars from the 5-minute panel (first open, session high/low, last 5-min close).
  Universe on decision day d: med_to[d] >= Rs50 lakh, close > Rs100, 200 valid closes.
  Setup at the close of d: close > SMA200(close), NIFTY close > NIFTY SMA200, Wilder RSI(2) < 15.
  Rank candidates by RSI(2) ascending; with K=5 slots, take as many as there are free slots.
  Entry: buy limit at close_d x (1 - 0.5 x ATR%14) live for session d+1 only (fill at the first 5-min bar whose
         low <= limit, at min(limit, bar open)); unfilled -> cancelled.
  Stop : resting, 3 x ATR%14 below the fill, checked on every 5-min bar from the fill bar (gap -> bar open).
  Exit : at a session close above SMA5(close) -> sell at the next session's first open; or after 10 sessions
         (sell at the first open of fill session + 10).
  Size : fixed slice Rs39,600 per position (kit.DEPLOY / 5), shares = floor(slice / fill), no compounding.
  Costs: kit delivery charges on fills slipped 0.03%/side (net_0.0003) and 0.06%/side (net_0.0006).
The warm-up uses the panel's own history before --start (the 200-day averages need ~200 sessions).
Prints kit.summary, per-12-month results (trades, win %, net, what Rs2L becomes) and the monthly table; saves the
trades CSV next to this file.
"""
import argparse
import os
import sys

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import sp_core as sp  # noqa: E402

FROZEN = dict(X=15, timing="L", stop_mult=3, rank="rsi", K=5, max_hold=10, limit_atr=0.5)
CONFIG_ID = "X15_TL_Satr3_Rrsi"


def frozen_run(panel_dir, start, end=None, verbose=True):
    data = sp.kit.load(panel_dir)
    if verbose:
        print(f"panel {panel_dir}: {data.D} sessions {data.dates[0]}..{data.dates[-1]}, {data.S} symbols", flush=True)
    pre = sp.precompute(data)
    ind = sp.indicators(pre, "O")
    tr = sp.simulate(data, pre, ind, FROZEN["X"], FROZEN["timing"], FROZEN["stop_mult"], FROZEN["rank"],
                     K=FROZEN["K"], start=start, end=end, max_hold=FROZEN["max_hold"], limit_atr=FROZEN["limit_atr"])
    return data, tr


def report(tr, start, end):
    pd.set_option("display.width", 200)
    pd.set_option("display.max_rows", 200)
    print(f"\n=== FROZEN {CONFIG_ID}  trades with fills from {start} to {end} ===")
    s1 = sp.kit.summary(tr, slip=0.0003)
    s2 = sp.kit.summary(tr, slip=0.0006)
    print("kit.summary @0.03%/side:", s1)
    print("kit.summary @0.06%/side:", {k: s2[k] for k in ("n", "win", "net", "per_year", "months_pos", "worst_month", "pf", "t_day")})
    if len(tr):
        print("exit reasons:", tr.reason.value_counts().to_dict(), " avg hold (sessions):", round(tr.hold.mean(), 2),
              " avg gross ret (bps):", round(tr.ret_bps.mean(), 1))
    print("\nper-12-month windows (by exit date; Rs2L -> 2L + net, fixed Rs39.6k slices):")
    print(sp.per_window(tr, start, end).to_string(index=False))
    if len(tr):
        print("\nmonthly (by exit month) @0.03%/side:")
        m = sp.kit.monthly(tr)
        m2 = sp.kit.monthly(tr, slip=0.0006)
        m["net_2x"] = m2["net"]
        print(m.to_string())
    return s1, s2


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--panel", required=True)
    ap.add_argument("--start", required=True)
    ap.add_argument("--end", default=None)
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    data, tr = frozen_run(a.panel, a.start, a.end)
    end = a.end or data.dates[-1]
    if len(tr):
        tr = tr[tr.entry_date >= a.start].reset_index(drop=True)
    report(tr, a.start, end)
    tag = os.path.basename(os.path.normpath(a.panel))
    out = a.out or os.path.join(HERE, f"vault_trades_{tag}_{a.start}{'_' + a.end if a.end else ''}.csv")
    tr.to_csv(out, index=False)
    print(f"\ntrades saved: {out}")


if __name__ == "__main__":
    main()
