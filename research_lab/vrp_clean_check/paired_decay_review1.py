"""
paired_decay_review1.py -- reviewer analysis (ai_assisted: true).  Read-only on all inputs.

Question: is the BANKNIFTY same-day -> t+1 collapse evidence that the VRP *signal* decays
fast, or is it mostly the mechanical cost of entering one day later (one night of premium
lost, same slippage + charges)?

Design (path-independent, no one-position-at-a-time constraint):
  For EVERY trading day d with a clean condor available (vcc_lib clean gate/legs, nearest
  expiry e with DTE 2-8 at d), price the SAME four strikes three ways, 1 lot, 1% slippage,
  option_charges, 2x-credit same-day stop on clean marks, FSP settlement:
     same : enter at d settle
     next : enter at the next session's settle (same strikes; tradable clean prints required)
     reb  : gate from d, strikes re-picked from next-session data (vcc 3r analogue)
  then compare gated (VRP >= 5) vs ungated days.  If the t+1 penalty (same - next) is no
  larger on gated days than on ungated days, the collapse is mechanical, not signal decay.
  Uncertainty: bootstrap clustered by expiry cycle (overlapping trades share an expiry).
"""
import os
import sys
import math

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import vcc_lib as V                                    # noqa: E402
from gamma_lab.costs import option_charges, apply_slippage   # noqa: E402

SLIP, STOP, GATE = 1.0, 2.0, 0.05
RNG = np.random.default_rng(7)


def walk(D, d0, e, legs, px):
    """P&L (Rs, 1 lot) of the condor entered at d0 settle `px`; None if no valid credit."""
    units = D.lot
    fills = [apply_slippage(p, SLIP, "SELL" if s < 0 else "BUY") for (k, o, s), p in zip(legs, px)]
    credit = sum(-s * f for (k, o, s), f in zip(legs, fills))
    width = max(legs[2][0] - legs[0][0], legs[1][0] - legs[3][0])
    if credit <= 0 or width <= credit:
        return None
    i0 = D.didx[d0]
    exit_d, raw = None, None
    for d in D.dates[i0 + 1:]:
        if d >= e:
            ST, _ = D.settlement(e, d, "fsp")
            raw = [max(ST - k, 0.0) if o == 0 else max(k - ST, 0.0) for k, o, s in legs]
            exit_d = d
            break
        cur = [D.px_clean(d, e, k, o) for k, o, s in legs]
        if any(v is None for v in cur):
            continue
        cur_val = sum(-s * v for (k, o, s), v in zip(legs, cur))
        if cur_val - credit >= STOP * credit:
            raw, exit_d = cur, d
            break
    if exit_d is None:
        return None
    gross, chg = 0.0, 0.0
    for (k, o, s), p, f, rx in zip(legs, px, fills, raw):
        xf = apply_slippage(rx, SLIP, "BUY" if s < 0 else "SELL")
        gross += s * (xf - f) * units
        chg += option_charges(p, rx, units, d0, exit_d, side="SELL" if s < 0 else "BUY")["total"]
    return gross - chg


def legs_px(D, d, e, strikes):
    out = []
    for k, o, s in strikes:
        p = D.px_clean(d, e, k, o, tradable=True)
        if p is None or p <= 0:
            return None
        out.append(p)
    return out


def build(D, d, e, iv):
    S = float(D.spot[d])
    T = max(V.dte(d, e), 1) / 365.0
    sd = S * iv * math.sqrt(T)
    return D.build_clean(d, e, S, sd, 1.0, 0.5)


def run(sym):
    D = V.Data(sym)
    rows = []
    for i, d in enumerate(D.dates):
        if d < "2021-01-01" or d >= "2026-09-19" or i + 1 >= len(D.dates):
            continue
        cands = sorted((e for e in D.exp_by_d.get(d, []) if 2 <= V.dte(d, e) <= 8),
                       key=lambda e: V.dte(d, e))
        if not cands:
            continue
        e = cands[0]
        S = float(D.spot[d])
        T = max(V.dte(d, e), 1) / 365.0
        a = D.atm_clean(d, e, S, T)
        rv = D.rvd.get(d, np.nan)
        if a is None or not np.isfinite(rv):
            continue
        iv = a[0]
        strikes = build(D, d, e, iv)
        if strikes is None:
            continue
        px0 = legs_px(D, d, e, strikes)
        if px0 is None:
            continue
        same = walk(D, d, e, strikes, px0)
        d1 = D.dates[i + 1]
        nxt = reb = None
        if d1 < e:
            px1 = legs_px(D, d1, e, strikes)
            if px1 is not None:
                nxt = walk(D, d1, e, strikes, px1)
            S1 = float(D.spot[d1])
            T1 = max(V.dte(d1, e), 1) / 365.0
            a1 = D.atm_clean(d1, e, S1, T1)
            st1 = build(D, d1, e, a1[0] if a1 else iv)
            if st1 is not None:
                p1 = legs_px(D, d1, e, st1)
                if p1 is not None:
                    reb = walk(D, d1, e, st1, p1)
        rows.append(dict(d=d, e=e, dow=pd.Timestamp(d).day_name()[:3], dte=V.dte(d, e),
                         vrp=iv - rv, gated=(iv - rv) >= GATE, same=same, nxt=nxt, reb=reb,
                         split="IS" if d < "2024-01-01" else "OOS"))
    return pd.DataFrame(rows)


def cboot(df, fn, n=2000):
    """Bootstrap fn(df) over expiry clusters; returns (point, lo5, hi95)."""
    groups = [g for _, g in df.groupby("e")]
    pt = fn(df)
    vals = []
    for _ in range(n):
        idx = RNG.integers(0, len(groups), len(groups))
        vals.append(fn(pd.concat([groups[j] for j in idx])))
    vals = np.array([v for v in vals if np.isfinite(v)])
    return pt, np.percentile(vals, 5), np.percentile(vals, 95)


def cell_dd(df, col_a, col_b):
    """Within weekday x DTE cells: gated-weighted mean of [(a-b)|gated - (a-b)|ungated]."""
    num, den = 0.0, 0
    for _, g in df.groupby(["dow", "dte"]):
        gg, gu = g[g["gated"]], g[~g["gated"]]
        if len(gg) < 1 or len(gu) < 3:
            continue
        diff_g = (gg[col_a] - gg[col_b]).mean()
        diff_u = (gu[col_a] - gu[col_b]).mean()
        num += len(gg) * (diff_g - diff_u)
        den += len(gg)
    return num / den if den else np.nan


def cell_prem(df, col):
    """Within weekday x DTE cells: gated-weighted mean of [col|gated - col|ungated]."""
    num, den = 0.0, 0
    for _, g in df.groupby(["dow", "dte"]):
        gg, gu = g[g["gated"]], g[~g["gated"]]
        if len(gg) < 1 or len(gu) < 3:
            continue
        num += len(gg) * (gg[col].mean() - gu[col].mean())
        den += len(gg)
    return num / den if den else np.nan


def report(sym, df):
    print("=" * 104)
    print(f"{sym}: every day with a clean condor (1 lot, Rs); same = enter at t settle, next = same strikes at t+1, "
          f"reb = re-picked at t+1")
    for sp in ["IS", "OOS"]:
        s = df[(df["split"] == sp)].dropna(subset=["same", "nxt"])
        print(f"\n-- {sp}: days with same & next both priced: {len(s)} (gated {int(s['gated'].sum())}, "
              f"expiry clusters {s['e'].nunique()})")
        for gname, g in (("gated", s[s["gated"]]), ("ungated", s[~s["gated"]])):
            m = g[["same", "nxt"]].mean()
            pt, lo, hi = cboot(g, lambda x: (x["same"] - x["nxt"]).mean())
            print(f"   {gname:8s} n={len(g):4d}  mean same {m['same']:7.0f}  next {m['nxt']:7.0f}  "
                  f"same-next {pt:7.0f}  [90% {lo:6.0f}, {hi:6.0f}]")
        pt, lo, hi = cboot(s, lambda x: cell_dd(x, "same", "nxt"))
        print(f"   diff-in-diff within dow x DTE: (same-next)|gated - (same-next)|ungated = {pt:6.0f}  [90% {lo:6.0f}, {hi:6.0f}]")
        pt, lo, hi = cboot(s, lambda x: cell_prem(x, "same"))
        print(f"   gate premium within cells, same-day entry: {pt:6.0f}  [90% {lo:6.0f}, {hi:6.0f}]")
        pt, lo, hi = cboot(s, lambda x: cell_prem(x, "nxt"))
        print(f"   gate premium within cells, t+1 entry     : {pt:6.0f}  [90% {lo:6.0f}, {hi:6.0f}]")
        r = df[(df["split"] == sp)].dropna(subset=["same", "reb"])
        pt, lo, hi = cboot(r, lambda x: cell_prem(x, "reb"))
        print(f"   gate premium within cells, t+1 re-picked : {pt:6.0f}  [90% {lo:6.0f}, {hi:6.0f}]  (n={len(r)})")


if __name__ == "__main__":
    for sym in sys.argv[1:] or ["BANKNIFTY", "NIFTY"]:
        df = run(sym)
        df.to_csv(os.path.join(HERE, f"paired_decay_{sym}_review1.csv"), index=False)
        report(sym, df)
