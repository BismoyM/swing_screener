"""
variants.py -- how much of the edge actually depends on the scale-out?

The live paper engine has no partial-exit primitive: close_position() closes the whole
position. Reproducing the backtested rule therefore means opening two sibling positions
per pick and moving the runner's stop to breakeven when the first one fills.

Before building that, it is worth knowing whether the complexity buys anything. Four
variants, identical entries and identical costs, differing only in how the position is
exited:

  V0  single exit: whole position at the 0.25 target, stop 0.8          (simplest)
  V1  scale 50% at 0.25, runner to square-off, remainder stop -> BREAKEVEN  (backtested)
  V2  scale 50% at 0.25, runner to square-off, remainder keeps ORIGINAL stop
  V3  no target at all: stop 0.8, otherwise hold to square-off

If V2 ~ V1 the breakeven move is cosmetic and the live code needs no stop-mutation.
If V0 ~ V1 the whole scale-out is unnecessary and one position per pick will do.
"""
import os

import numpy as np
import pandas as pd

from common import Data, SQ_SLOT, SLIP, DISASTER_STOP, first_touch, vec_charges
from scaled import simulate_scaled
from scan import features

HERE = os.path.dirname(os.path.abspath(__file__))
SLOT, T1, STOPM, FRAC, K, NOTIONAL = 11, 0.25, 0.8, 0.5, 1, 200_000.0


def simulate_noBE(H, L, O, C, t0, entry, t1, stop0, sq=SQ_SLOT):
    """Identical to simulate_scaled but the remainder keeps its ORIGINAL stop."""
    n = H.shape[0]
    stop = stop0.copy()
    t1done = np.zeros(n, dtype=bool)
    px1 = np.full(n, np.nan)
    rest = np.full(n, np.nan)
    alive = np.ones(n, dtype=bool)
    for t in range(t0 + 1, sq + 1):
        if not alive.any():
            break
        h, l, o = H[:, t], L[:, t], O[:, t]
        valid = alive & ~np.isnan(h) & ~np.isnan(l)
        if not valid.any():
            continue
        hit_s = valid & (l <= stop)
        if hit_s.any():
            rest[hit_s] = np.where(~np.isnan(o) & (o < stop), o, stop)[hit_s]
            alive &= ~hit_s
        hit_t = valid & ~hit_s & ~t1done & (h >= t1)
        if hit_t.any():
            px1[hit_t] = np.where(~np.isnan(o) & (o > t1), o, t1)[hit_t]
            t1done |= hit_t
    if alive.any():
        rest[alive] = C[alive, sq]
    return px1, rest, t1done


def book(entry, px1, rest, t1done, frac):
    shares = np.maximum(np.floor(NOTIONAL / entry), 1.0)
    sh1 = np.where(t1done, np.floor(shares * frac), 0.0)
    sh2 = shares - sh1
    ef = entry * (1 + SLIP)
    f1 = np.where(t1done, px1 * (1 - SLIP), 0.0)
    f2 = rest * (1 - SLIP)
    ch = np.zeros_like(entry)
    ch += np.where(sh1 > 0, vec_charges(ef, f1, np.maximum(sh1, 1)) * (sh1 > 0), 0.0)
    ch += vec_charges(ef, f2, np.maximum(sh2, 1)) * (sh2 > 0)
    gross = (f1 * sh1 + f2 * sh2) - ef * shares
    return gross - ch


def run(d, days, mode):
    nets = []
    for day in days:
        idx, f = features(d, day, SLOT)
        if len(idx) == 0:
            continue
        sc = f["ropen"]
        good = ~np.isnan(sc)
        idx, sc = idx[good], sc[good]
        if len(idx) == 0:
            continue
        pick = idx[np.argsort(-sc)[:K]]
        entry = d.C[day, SLOT, pick]
        scale = d.prevRange[day, pick]
        ok = ~np.isnan(entry) & ~np.isnan(scale) & (scale > 0)
        pick, entry, scale = pick[ok], entry[ok], scale[ok]
        if len(pick) == 0:
            continue
        H, L = d.H[day][:, pick].T, d.L[day][:, pick].T
        O, C = d.O[day][:, pick].T, d.C[day][:, pick].T
        tgt = entry * (1 + T1 * scale)
        stop0 = np.maximum(entry * (1 - STOPM * scale), entry * (1 - DISASTER_STOP))

        if mode == "V0":
            xp, _, _ = first_touch(H, L, O, C, SLOT, tgt, stop0)
            keep = ~np.isnan(xp)
            net = book(entry[keep], np.full(keep.sum(), np.nan), xp[keep],
                       np.zeros(keep.sum(), bool), 0.0)
        elif mode == "V3":
            xp, _, _ = first_touch(H, L, O, C, SLOT, entry * 1e9, stop0)
            keep = ~np.isnan(xp)
            net = book(entry[keep], np.full(keep.sum(), np.nan), xp[keep],
                       np.zeros(keep.sum(), bool), 0.0)
        else:
            fn = simulate_scaled if mode == "V1" else simulate_noBE
            if mode == "V1":
                px1, rest, t1d = fn(H, L, O, C, SLOT, entry, tgt, stop0, FRAC)
            else:
                px1, rest, t1d = fn(H, L, O, C, SLOT, entry, tgt, stop0)
            keep = ~np.isnan(rest)
            net = book(entry[keep], px1[keep], rest[keep], t1d[keep], FRAC)
        nets.extend(np.atleast_1d(net).tolist())
    a = np.array(nets)
    t = a.mean() / (a.std(ddof=1) / np.sqrt(len(a))) if len(a) > 2 else 0.0
    return dict(n=len(a), win=round(100 * (a > 0).mean(), 2), net=round(a.sum()),
                avg=round(a.mean(), 1), t=round(t, 2))


def main():
    d = Data()
    alld = list(range(len(d.dates)))
    labels = {
        "V0": "single exit at 0.25 target, stop 0.8",
        "V1": "scale 50% @0.25, runner to EOD, stop -> BREAKEVEN  [backtested]",
        "V2": "scale 50% @0.25, runner to EOD, stop stays ORIGINAL",
        "V3": "no target: stop 0.8 then hold to square-off",
    }
    print(f"full sample {len(alld)} sessions, entry 10:10, top-1, Rs{NOTIONAL:,.0f}\n")
    print(f"  {'':4} {'n':>4} {'win%':>7} {'net':>11} {'avg':>8} {'t':>6}   rule")
    out = []
    for m in ("V0", "V1", "V2", "V3"):
        r = run(d, alld, m)
        out.append(dict(variant=m, **r, rule=labels[m]))
        star = "  <-- clears 70%" if r["win"] >= 70 and r["net"] > 0 else ""
        print(f"  {m:4} {r['n']:4d} {r['win']:7.2f} {r['net']:11,.0f} "
              f"{r['avg']:8.1f} {r['t']:6.2f}   {labels[m]}{star}")
    pd.DataFrame(out).to_csv(os.path.join(HERE, "variants.csv"), index=False)

    print("\nimplementation implication:")
    v = {r["variant"]: r for r in out}
    if abs(v["V2"]["net"] - v["V1"]["net"]) < 0.10 * abs(v["V1"]["net"]):
        print("  breakeven move is worth <10% of net -> live code can skip stop mutation")
    else:
        print(f"  breakeven move is worth Rs{v['V1']['net']-v['V2']['net']:,.0f} "
              f"-> the runner MUST move the stop to breakeven after T1")
    if v["V0"]["win"] >= 70 and v["V0"]["net"] > 0.8 * v["V1"]["net"]:
        print("  V0 is nearly as good -> one position per pick is enough")
    else:
        print(f"  V0 gives Rs{v['V0']['net']:,.0f} vs V1 Rs{v['V1']['net']:,.0f} "
              f"-> the scale-out is doing real work, build the two-position form")


if __name__ == "__main__":
    main()
