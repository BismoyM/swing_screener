"""
robustness.py -- post-lock checks of the LOCKED config (none of these can change the choice):
  1. look-ahead audit: truncate the IS panel at the decision bar (drop later days, blank
     later bars of the day) and confirm the picks are identical
  2. late-entry sensitivity: enter one bar (5 min) later than the backtest
  3. cross-source: Angel cache vs Yahoo on their overlap (2026-08-21..2026-09-17), same code
"""
import os
import sys
import json

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import sel_core as sc   # noqa: E402


def truncated(p, d, k):
    q = {key: (v.copy() if isinstance(v, np.ndarray) else v) for key, v in p.items()}
    for key in "OHLCV":
        q[key] = q[key][: d + 1].copy()
        q[key][d, k + 1:, :] = np.nan
    for key in ("NO", "NH", "NL", "NC"):
        q[key] = q[key][: d + 1].copy()
        q[key][d, k + 1:] = np.nan
    q["dates"] = q["dates"][: d + 1]
    return q


def run_late(data, cfg, days, lag=1):
    """Same picks, entry `lag` bars after the backtest entry bar."""
    rows = []
    k = sc.hhmm_to_dec_slot(cfg["t"])
    for d in days:
        picks = sc.candidates(data, d, k, cfg)[: cfg["k"]]
        for (s, rel, rv, nr) in picks:
            t = sc.sim_trade(data, d, s, k + 1 + lag, sc.CAPITAL_DEPLOY / len(picks), dict(cfg), (0.0003, 0.0006))
            if t:
                rows.append(t)
    return pd.DataFrame(rows)


def main():
    lock = json.load(open(os.path.join(HERE, "lock.json")))
    cfg = lock["config"]
    k = sc.hhmm_to_dec_slot(cfg["t"])
    p_is = sc.load_panel(os.path.join(HERE, "panel_is.npz"))
    full = sc.Data(p_is)
    is_days = [i for i, d in enumerate(full.dates) if "2026-03-18" <= d <= "2026-09-17"]

    # 1. look-ahead audit on every IS day the locked rule traded + a sample of no-trade days
    traded = [d for d in is_days if sc.candidates(full, d, k, cfg)[: cfg["k"]]]
    sample = sorted(set(traded[::3] + is_days[10::12]))
    mism = 0
    for d in sample:
        a = [(s, round(r, 6), round(v, 6)) for s, r, v, _ in sc.candidates(full, d, k, cfg)[: cfg["k"]]]
        tdat = sc.Data(truncated(p_is, d, k))
        b = [(s, round(r, 6), round(v, 6)) for s, r, v, _ in sc.candidates(tdat, d, k, cfg)[: cfg["k"]]]
        atr_a = [round(float(full.atr_pct[d, k, s]), 8) for s, *_ in a]
        atr_b = [round(float(tdat.atr_pct[d, k, s]), 8) for s, *_ in b]
        if a != b or atr_a != atr_b:
            mism += 1
            print("MISMATCH", full.dates[d], a, b)
    print(f"1. look-ahead audit: {len(sample)} IS days re-decided on data truncated at the 10:25 bar close "
          f"({len([d for d in sample if d in traded])} trade days): mismatches={mism}")

    # 2. late entry (5 minutes later)
    base = sc.run(full, cfg, is_days)
    late = run_late(full, cfg, is_days, lag=1)
    mb, ml = sc.metrics(base), sc.metrics(late)
    print(f"2. IS late-entry: on-time n={mb['n']} net={mb['net']:.0f} pf={mb['pf']} | +5min n={ml['n']} "
          f"net={ml['net']:.0f} pf={ml['pf']} net2x={ml['net_2x']:.0f}")
    p_fr = sc.load_panel(os.path.join(HERE, "panel_fresh.npz"))
    fr = sc.Data(p_fr)
    fr_days = [i for i, d in enumerate(fr.dates) if "2026-09-19" <= d <= "2026-11-02"]
    mfl = sc.metrics(run_late(fr, cfg, fr_days, lag=1))
    print(f"   FRESH late-entry (+5min): n={mfl['n']} net={mfl['net']:.0f} pf={mfl['pf']} net2x={mfl['net_2x']:.0f}")

    # 3. cross-source on the overlap window (both have >= 10 prior sessions there)
    ov = ("2026-08-21", "2026-09-17")
    ta = sc.run(full, cfg, [i for i, d in enumerate(full.dates) if ov[0] <= d <= ov[1]])
    tb = sc.run(fr, cfg, [i for i, d in enumerate(fr.dates) if ov[0] <= d <= ov[1]])
    ka = set(zip(ta.date, ta.sym)) if len(ta) else set()
    kb = set(zip(tb.date, tb.sym)) if len(tb) else set()
    print(f"3. cross-source {ov[0]}..{ov[1]}: Angel n={len(ta)} net={ta['net_0.0003'].sum() if len(ta) else 0:.0f} | "
          f"Yahoo n={len(tb)} net={tb['net_0.0003'].sum() if len(tb) else 0:.0f} | common picks {len(ka & kb)}")
    print("   only Angel:", sorted(ka - kb))
    print("   only Yahoo:", sorted(kb - ka))
    # RVOL agreement for names present in both
    ra, rb = full.rvol(k), fr.rvol(k)
    da = {d: i for i, d in enumerate(full.dates)}
    db = {d: i for i, d in enumerate(fr.dates)}
    sa = {s: j for j, s in enumerate(full.syms)}
    sb = {s: j for j, s in enumerate(fr.syms)}
    common_s = [s for s in full.syms if s in sb]
    xs, ys = [], []
    for dte in [d for d in full.dates if ov[0] <= d <= ov[1] and d in db]:
        for s in common_s:
            x, y = ra[da[dte], sa[s]], rb[db[dte], sb[s]]
            if np.isfinite(x) and np.isfinite(y):
                xs.append(x)
                ys.append(y)
    xs, ys = np.array(xs), np.array(ys)
    print(f"   RVOL(10:25 close) Angel vs Yahoo over {len(xs)} name-days: median ratio Y/A="
          f"{np.median(ys / xs):.3f}, corr(log)={np.corrcoef(np.log(xs), np.log(ys))[0, 1]:.3f}, "
          f">=3x agreement={np.mean((xs >= 3) == (ys >= 3)):.4f}")


if __name__ == "__main__":
    main()
