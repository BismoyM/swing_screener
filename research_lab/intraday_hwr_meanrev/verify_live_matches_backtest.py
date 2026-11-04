"""verify_live_matches_backtest.py -- does intraday_v3 reproduce the simulator?

All of the evidence for this strategy was produced by `scaled.simulate_scaled`, a
vectorised array simulator. The live module reimplements the same rule as a bar-by-bar
loop over a pandas frame, because that is the shape live data arrives in.

Two implementations of one rule is exactly how a strategy silently stops being the thing
that was tested. This drives both with identical random price paths and asserts they
agree to the paisa on every one, including the awkward cases: same-bar ties, gaps
through either level, and the breakeven move after tranche one.

Run after ANY change to either file.
"""
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, "/root/Bismoy_new/bismoy/swing_screener")

from common import SQ_SLOT, DISASTER_STOP          # noqa: E402
from scaled import simulate_scaled                 # noqa: E402
import intraday_v3 as v3                           # noqa: E402

RNG = np.random.default_rng(4242)
N_PATHS = 4000
ENTRY_SLOT = 11


def random_path(entry, vol):
    """A 75-slot session whose post-entry bars are a random walk around `entry`."""
    n = 75
    steps = RNG.normal(0, vol * entry, n)
    close = entry + np.cumsum(steps)
    close[:ENTRY_SLOT + 1] = entry
    spread = np.abs(RNG.normal(0, 0.4 * vol * entry, n))
    openp = np.concatenate([[entry], close[:-1]])
    high = np.maximum(openp, close) + spread
    low = np.minimum(openp, close) - spread
    return openp, high, low, close


def to_frame(o, h, l, c, day="2026-01-05"):
    idx = [pd.Timestamp(day) + pd.Timedelta(minutes=5 * (i + 1) + 9 * 60 + 15 - 5)
           for i in range(len(c))]
    # slot i spans [09:15 + 5i, 09:15 + 5(i+1)); label the frame by bar START
    idx = [pd.Timestamp(day) + pd.Timedelta(hours=9, minutes=15 + 5 * i)
           for i in range(len(c))]
    return pd.DataFrame({"Open": o, "High": h, "Low": l, "Close": c,
                         "Volume": np.ones(len(c))}, index=pd.DatetimeIndex(idx))


def main():
    assert v3.DEC_BAR.hour == 10 and v3.DEC_BAR.minute == 10, \
        "DEC_BAR moved; ENTRY_SLOT below must move with it"
    # slot 11 starts at 09:15 + 55min = 10:10 -> v3.DEC_BAR. Consistent.

    mism = []
    stats = dict(t1=0, stopped=0, eod=0, gap_t=0, gap_s=0, tie=0)

    for i in range(N_PATHS):
        entry = float(RNG.uniform(120, 3000))
        prng = float(RNG.uniform(0.01, 0.09))
        vol = float(RNG.uniform(0.0005, 0.004))
        o, h, l, c = random_path(entry, vol)

        lv = v3.levels(entry, prng)
        tgt, stp = lv["target"], lv["stop"]

        # ---- reference: the vectorised backtest simulator
        H = h[None, :]
        L = l[None, :]
        O = o[None, :]
        C = c[None, :]
        px1, rest, t1d = simulate_scaled(
            H, L, O, C, ENTRY_SLOT, np.array([entry]), np.array([tgt]),
            np.array([stp]), v3.SCALE_FRAC)
        ref_t1 = bool(t1d[0])
        ref_gross = ((v3.SCALE_FRAC * px1[0] + (1 - v3.SCALE_FRAC) * rest[0])
                     if ref_t1 else rest[0])

        # ---- live: the bar-by-bar module
        got = v3.simulate_day(to_frame(o, h, l, c), "2026-01-05", entry, tgt, stp)
        if got is None:
            mism.append((i, "live returned None", ref_gross, None))
            continue
        live_gross = entry * (1 + got["gross_bps"] / 1e4)

        if ref_t1 != got["t1_done"] or abs(ref_gross - live_gross) > 0.01:
            mism.append((i, f"entry={entry:.2f} tgt={tgt:.2f} stop={stp:.2f}",
                         (ref_t1, float(ref_gross)), (got["t1_done"], live_gross)))

        post_h, post_l = h[ENTRY_SLOT + 1:SQ_SLOT + 1], l[ENTRY_SLOT + 1:SQ_SLOT + 1]
        if ref_t1:
            stats["t1"] += 1
        if (post_l <= stp).any():
            stats["stopped"] += 1
        if not ref_t1 and not (post_l <= stp).any():
            stats["eod"] += 1
        for bo, bh, bl in zip(o[ENTRY_SLOT + 1:], post_h, post_l):
            if bl <= stp and bh >= tgt:
                stats["tie"] += 1
                break
        if (o[ENTRY_SLOT + 1:SQ_SLOT + 1] < stp).any():
            stats["gap_s"] += 1
        if (o[ENTRY_SLOT + 1:SQ_SLOT + 1] > tgt).any():
            stats["gap_t"] += 1

    print(f"paths compared        : {N_PATHS}")
    print(f"  tranche-1 filled    : {stats['t1']}")
    print(f"  stop touched        : {stats['stopped']}")
    print(f"  held to square-off  : {stats['eod']}")
    print(f"  same-bar tie paths  : {stats['tie']}")
    print(f"  gapped thru stop    : {stats['gap_s']}")
    print(f"  gapped thru target  : {stats['gap_t']}")
    print(f"\nmismatches            : {len(mism)}")
    for m in mism[:10]:
        print("   ", m)
    if mism:
        print("\nFAIL -- intraday_v3 does NOT reproduce the backtested rule.")
        return 1
    print("\nPASS -- intraday_v3.simulate_day is identical to the backtest simulator,")
    print("including same-bar ties, gap fills, and the post-T1 breakeven stop.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
