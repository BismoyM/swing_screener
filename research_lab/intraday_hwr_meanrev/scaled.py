"""
scaled.py -- partial-exit ("scale out") simulator and search.

Why this exists: a signal with a real gross edge wins only ~45-53% of the time, and
truncating it with a tight target to manufacture a 70% win rate destroys the edge
(measured: win rate held at 69-74% OOS while net went to -Rs17k..-Rs31k).

Scaling out separates the two goals. Book a fraction at a near target, then move the
stop on the remainder to breakeven: most trades then finish net-positive (high win
rate) while the remainder still carries the right tail (preserved edge).

This is close to cost-neutral here -- brokerage is 0.03% per order and only caps at
Rs20, so splitting one Rs66k sell into two Rs33k sells costs the same brokerage.

Windows: search on TRAIN, select on VAL, spend TEST once.
"""
import argparse
import itertools
import json
import os

import numpy as np
import pandas as pd

from common import (Data, SQ_SLOT, SLIP, NOTIONAL, DISASTER_STOP,
                    TRAIN_RANGE, VAL_RANGE, TEST_RANGE,
                    _BRK_PCT, _BRK_MAX, _STT_PCT, _EXCH_PCT, _IPFT_PCT,
                    _GST_PCT, _SEBI_PCT, _STAMP_PCT)
from scan import features

HERE = os.path.dirname(os.path.abspath(__file__))


def simulate_scaled(H, L, O, C, t0, entry, t1, stop0, frac, sq=SQ_SLOT):
    """Vectorised partial-exit path.

    Conventions (deliberately conservative): the stop is checked before the target
    within a bar and wins same-bar ties; a bar that gaps through a level fills at
    that bar's OPEN. After the T1 tranche fills, the remaining stop moves to breakeven.

    Returns (px1, sh_frac1, px_rest, t1_done) where px1 is the T1 fill.
    """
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
            fill = np.where(~np.isnan(o) & (o < stop), o, stop)
            rest[hit_s] = fill[hit_s]
            alive &= ~hit_s
        hit_t = valid & ~hit_s & ~t1done & (h >= t1)
        if hit_t.any():
            fill = np.where(~np.isnan(o) & (o > t1), o, t1)
            px1[hit_t] = fill[hit_t]
            t1done |= hit_t
            stop = np.where(hit_t, entry, stop)       # remainder to breakeven
    if alive.any():
        rest[alive] = C[alive, sq]
    return px1, rest, t1done


def book_scaled(entry, px1, rest, t1done, frac, notional=NOTIONAL):
    """Net P&L with slippage on every fill and the exact engine charge schedule."""
    shares = np.maximum(np.floor(notional / entry), 1.0)
    sh1 = np.where(t1done, np.floor(shares * frac), 0.0)
    sh2 = shares - sh1
    ef = entry * (1 + SLIP)
    f1 = np.where(t1done, px1 * (1 - SLIP), 0.0)
    f2 = rest * (1 - SLIP)

    ev = ef * shares
    sv1 = f1 * sh1
    sv2 = f2 * sh2
    turnover = ev + sv1 + sv2
    brk = np.minimum(_BRK_PCT * ev, _BRK_MAX)
    brk += np.where(sh1 > 0, np.minimum(_BRK_PCT * sv1, _BRK_MAX), 0.0)
    brk += np.where(sh2 > 0, np.minimum(_BRK_PCT * sv2, _BRK_MAX), 0.0)
    exch = _EXCH_PCT * turnover
    ipft = _IPFT_PCT * turnover
    gst = _GST_PCT * (brk + exch + ipft)
    charges = (brk + _STT_PCT * (sv1 + sv2) + exch + ipft
               + _SEBI_PCT * turnover + _STAMP_PCT * ev + gst)

    net = (sv1 + sv2) - ev - charges
    gross_px = np.where(t1done, frac * px1 + (1 - frac) * rest, rest)
    return net, 1e4 * (gross_px / entry - 1.0), charges


def run_cfg(d, days, cfg):
    rows = []
    slot, sig, direction, k = cfg["slot"], cfg["sig"], cfg["dir"], cfg["k"]
    for day in days:
        idx, f = features(d, day, slot)
        if len(idx) == 0 or sig not in f:
            continue
        sc = f[sig] * direction
        good = ~np.isnan(sc)
        idx, sc = idx[good], sc[good]
        if len(idx) == 0:
            continue
        pick = idx[np.argsort(-sc)[:k]]
        entry = d.C[day, slot, pick]
        scale = d.prevRange[day, pick]
        ok = ~np.isnan(entry) & ~np.isnan(scale) & (scale > 0)
        pick, entry, scale = pick[ok], entry[ok], scale[ok]
        if len(pick) == 0:
            continue
        t1 = entry * (1 + cfg["t1"] * scale)
        stop0 = np.maximum(entry * (1 - cfg["stop"] * scale),
                           entry * (1 - DISASTER_STOP))
        H = d.H[day][:, pick].T
        L = d.L[day][:, pick].T
        O = d.O[day][:, pick].T
        C = d.C[day][:, pick].T
        px1, rest, t1done = simulate_scaled(H, L, O, C, slot, entry, t1, stop0,
                                            cfg["frac"])
        keep = ~np.isnan(rest)
        if not keep.any():
            continue
        net, bps, ch = book_scaled(entry[keep], px1[keep], rest[keep],
                                   t1done[keep], cfg["frac"])
        for j in range(int(keep.sum())):
            rows.append(dict(date=d.dates[day], sym=d.syms[pick[keep][j]],
                             net=float(net[j]), bps=float(bps[j]),
                             t1=bool(t1done[keep][j])))
    return pd.DataFrame(rows)


def summ(df):
    if df.empty:
        return dict(n=0, win=0.0, pf=0.0, net=0.0, avg=0.0, bps=0.0, t=0.0, t1hit=0.0)
    net = df["net"].values
    w = net > 0
    gp, gl = net[w].sum(), -net[~w].sum()
    t = net.mean() / (net.std(ddof=1) / np.sqrt(len(net))) if len(net) > 2 else 0.0
    return dict(n=len(net), win=round(100.0 * w.mean(), 2),
                pf=round(gp / gl, 3) if gl > 0 else float("inf"),
                net=round(float(net.sum()), 0), avg=round(float(net.mean()), 1),
                bps=round(float(df["bps"].mean()), 1), t=round(float(t), 2),
                t1hit=round(100.0 * df["t1"].mean(), 1))


def grid():
    out = []
    for slot in (5, 11, 23):
        for sig, direction in (("ropen", 1), ("rpc", 1), ("nrel", 1),
                               ("rangepos", -1), ("vwap_atr", -1), ("ropen", -1)):
            for k in (3, 5):
                for t1 in (0.15, 0.25, 0.35):
                    for stop in (0.4, 0.6, 0.9):
                        for frac in (0.5, 0.67, 0.75):
                            out.append(dict(slot=slot, sig=sig, dir=direction, k=k,
                                            t1=t1, stop=stop, frac=frac,
                                            name=f"s{slot}_{sig}{'+' if direction>0 else '-'}"
                                                 f"_k{k}_t{t1}_s{stop}_f{frac}"))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--min-win", type=float, default=70.0)
    a = ap.parse_args()
    d = Data()
    tr, va, te = (d.day_range(TRAIN_RANGE), d.day_range(VAL_RANGE),
                  d.day_range(TEST_RANGE))
    print(f"TRAIN {len(tr)}d  VAL {len(va)}d  TEST {len(te)}d")
    cfgs = grid()
    print(f"configs {len(cfgs)}")

    rows = []
    for i, c in enumerate(cfgs):
        s = summ(run_cfg(d, tr, c))
        rows.append(dict(name=c["name"], **{f"TR_{k}": v for k, v in s.items()}))
        if (i + 1) % 150 == 0:
            print(f"  ... {i+1}/{len(cfgs)}")
    trdf = pd.DataFrame(rows)
    trdf.to_csv(os.path.join(HERE, "scaled_train.csv"), index=False)

    cand = trdf[(trdf["TR_win"] >= a.min_win) & (trdf["TR_net"] > 0)]
    cand = cand.sort_values("TR_net", ascending=False)
    print(f"\n=== TRAIN: win>={a.min_win}% and net>0 : {len(cand)} of {len(trdf)} ===")
    print(cand.head(20).to_string(index=False))

    if cand.empty:
        print("\nBest by win rate regardless of net:")
        print(trdf.sort_values("TR_win", ascending=False).head(10).to_string(index=False))
        return

    cmap = {c["name"]: c for c in cfgs}
    vrows = []
    for name in cand["name"].head(40):
        s = summ(run_cfg(d, va, cmap[name]))
        vrows.append(dict(name=name, **{f"VA_{k}": v for k, v in s.items()}))
    vadf = pd.DataFrame(vrows)
    merged = cand.merge(vadf, on="name").sort_values("VA_net", ascending=False)
    merged.to_csv(os.path.join(HERE, "scaled_val.csv"), index=False)
    print(f"\n=== VAL (top {len(vadf)} TRAIN candidates, measured once) ===")
    print(merged.to_string(index=False))

    ok = merged[(merged["VA_win"] >= a.min_win) & (merged["VA_net"] > 0)]
    print(f"\n=== passing TRAIN and VAL: {len(ok)} ===")
    print(ok.to_string(index=False))
    json.dump([cmap[n] for n in ok["name"]],
              open(os.path.join(HERE, "val_survivors.json"), "w"), indent=1)


if __name__ == "__main__":
    main()
