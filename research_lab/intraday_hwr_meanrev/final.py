"""
final.py -- last rigorous attempt at "win rate >= 70% AND net profitable".

Everything before this failed the same way: a configuration looked strong on one
window and lost on the next, because the gross edge (20-41 bps in-sample) decayed to
1-12 bps out-of-sample against a ~17 bps round-trip cost.

Three changes here, each aimed at a specific prior failure:
  1. Search on TRAIN+VAL combined (82 sessions, not 47) and require the config to be
     profitable in BOTH halves of that window. A single-window winner is what kept
     failing; demanding stability is the cheapest available defence.
  2. Allow the SHORT side. The signal scan found the most statistically significant
     effects were negative (buying the most-extended names at 11:15: t = -2.9).
  3. Treat notional as a parameter. Brokerage is 0.03%/order capped at Rs20, so a
     Rs66k trade pays 3.0 bps/side while a Rs200k trade pays 1.0 bps/side. Fewer,
     larger positions cut the cost hurdle from 16.7 to ~12 bps.

TEST (2026-07-21..2026-09-17) is spent exactly once, at the end, on survivors only.
"""
import json
import os

import numpy as np
import pandas as pd

from common import (Data, SQ_SLOT, SLIP, DISASTER_STOP,
                    TRAIN_RANGE, VAL_RANGE, TEST_RANGE,
                    _BRK_PCT, _BRK_MAX, _STT_PCT, _EXCH_PCT, _IPFT_PCT,
                    _GST_PCT, _SEBI_PCT, _STAMP_PCT)
from scan import features
from scaled import simulate_scaled

HERE = os.path.dirname(os.path.abspath(__file__))
MIN_WIN = 70.0


def book_side(entry, px1, rest, t1done, frac, notional, side):
    """Net P&L for a long (side=+1) or short (side=-1) scaled trade.

    For a short the sell leg is the entry, so STT (sell-side) is charged on the entry
    value and stamp duty (buy-side) on the exit value.
    """
    shares = np.maximum(np.floor(notional / entry), 1.0)
    sh1 = np.where(t1done, np.floor(shares * frac), 0.0)
    sh2 = shares - sh1
    # adverse slippage on every fill, in the direction that hurts
    ef = entry * (1 + SLIP * side)
    f1 = np.where(t1done, px1 * (1 - SLIP * side), 0.0)
    f2 = rest * (1 - SLIP * side)

    ev = ef * shares
    xv = f1 * sh1 + f2 * sh2
    turnover = ev + xv
    brk = np.minimum(_BRK_PCT * ev, _BRK_MAX)
    brk += np.where(sh1 > 0, np.minimum(_BRK_PCT * (f1 * sh1), _BRK_MAX), 0.0)
    brk += np.where(sh2 > 0, np.minimum(_BRK_PCT * (f2 * sh2), _BRK_MAX), 0.0)
    exch = _EXCH_PCT * turnover
    ipft = _IPFT_PCT * turnover
    gst = _GST_PCT * (brk + exch + ipft)
    sell_v, buy_v = (xv, ev) if side > 0 else (ev, xv)
    charges = (brk + _STT_PCT * sell_v + exch + ipft
               + _SEBI_PCT * turnover + _STAMP_PCT * buy_v + gst)

    gross = (xv - ev) * side
    net = gross - charges
    gross_px = np.where(t1done, frac * px1 + (1 - frac) * rest, rest)
    return net, 1e4 * side * (gross_px / entry - 1.0)


def run_cfg(d, days, c):
    """One configuration over `days`. Shorts are simulated by mirroring prices about
    the entry, which turns the short into an equivalent long path."""
    side = c["side"]
    rows = []
    for day in days:
        idx, f = features(d, day, c["slot"])
        if len(idx) == 0 or c["sig"] not in f:
            continue
        sc = f[c["sig"]] * c["dir"]
        good = ~np.isnan(sc)
        idx, sc = idx[good], sc[good]
        if len(idx) == 0:
            continue
        pick = idx[np.argsort(-sc)[: c["k"]]]
        entry = d.C[day, c["slot"], pick]
        scale = d.prevRange[day, pick]
        ok = ~np.isnan(entry) & ~np.isnan(scale) & (scale > 0)
        pick, entry, scale = pick[ok], entry[ok], scale[ok]
        if len(pick) == 0:
            continue
        H = d.H[day][:, pick].T
        L = d.L[day][:, pick].T
        O = d.O[day][:, pick].T
        C = d.C[day][:, pick].T
        if side < 0:                       # mirror the path about the entry price
            e = entry[:, None]
            H, L, O, C = 2 * e - L, 2 * e - H, 2 * e - O, 2 * e - C
        t1 = entry * (1 + c["t1"] * scale)
        stop0 = np.maximum(entry * (1 - c["stop"] * scale), entry * (1 - DISASTER_STOP))
        px1, rest, t1done = simulate_scaled(H, L, O, C, c["slot"], entry, t1, stop0,
                                            c["frac"])
        keep = ~np.isnan(rest)
        if not keep.any():
            continue
        if side < 0:                       # map mirrored fills back to real prices
            e = entry[keep]
            px1_r = np.where(t1done[keep], 2 * e - px1[keep], np.nan)
            rest_r = 2 * e - rest[keep]
        else:
            px1_r, rest_r = px1[keep], rest[keep]
        net, bps = book_side(entry[keep], px1_r, rest_r, t1done[keep], c["frac"],
                             c["notional"], side)
        for j in range(int(keep.sum())):
            rows.append(dict(date=d.dates[day], sym=d.syms[pick[keep][j]],
                             net=float(net[j]), bps=float(bps[j])))
    return pd.DataFrame(rows)


def summ(df):
    if df.empty:
        return dict(n=0, win=0.0, pf=0.0, net=0.0, avg=0.0, bps=0.0, t=0.0)
    net = df["net"].values
    w = net > 0
    gp, gl = net[w].sum(), -net[~w].sum()
    t = net.mean() / (net.std(ddof=1) / np.sqrt(len(net))) if len(net) > 2 else 0.0
    return dict(n=len(net), win=round(100.0 * w.mean(), 2),
                pf=round(gp / gl, 3) if gl > 0 else float("inf"),
                net=round(float(net.sum()), 0), avg=round(float(net.mean()), 1),
                bps=round(float(df["bps"].mean()), 1), t=round(float(t), 2))


def grid():
    out = []
    for slot in (5, 11, 23, 35):
        for sig, dr in (("rpc", 1), ("ropen", 1), ("nrel", 1), ("rangepos", -1),
                        ("vwap_atr", -1), ("rpc_atr", 1), ("rangepos", 1),
                        ("vwap_atr", 1), ("accel", 1)):
            for side in (1, -1):
                for k, notional in ((1, 200_000.0), (2, 100_000.0), (3, 66_000.0)):
                    for t1 in (0.15, 0.25):
                        for stop in (0.5, 0.8):
                            for frac in (0.5, 0.67):
                                out.append(dict(
                                    slot=slot, sig=sig, dir=dr, side=side, k=k,
                                    notional=notional, t1=t1, stop=stop, frac=frac,
                                    name=f"s{slot}_{sig}{'+' if dr > 0 else '-'}"
                                         f"_{'L' if side > 0 else 'S'}_k{k}"
                                         f"_t{t1}_st{stop}_f{frac}"))
    return out


def main():
    d = Data()
    tr = d.day_range(TRAIN_RANGE) + d.day_range(VAL_RANGE)   # 82-session search window
    te = d.day_range(TEST_RANGE)
    half = len(tr) // 2
    h1, h2 = tr[:half], tr[half:]
    print(f"SEARCH {len(tr)}d ({d.dates[tr[0]]}..{d.dates[tr[-1]]})  "
          f"TEST {len(te)}d ({d.dates[te[0]]}..{d.dates[te[-1]]})")
    cfgs = grid()
    print(f"configs {len(cfgs)}\n")

    rows = []
    for i, c in enumerate(cfgs):
        df = run_cfg(d, tr, c)
        s = summ(df)
        if s["n"] < 60:
            continue
        d1 = df[df["date"] <= d.dates[h1[-1]]]
        d2 = df[df["date"] > d.dates[h1[-1]]]
        s1, s2 = summ(d1), summ(d2)
        rows.append(dict(name=c["name"], n=s["n"], win=s["win"], pf=s["pf"],
                         net=s["net"], bps=s["bps"], t=s["t"],
                         h1_net=s1["net"], h2_net=s2["net"],
                         h1_win=s1["win"], h2_win=s2["win"]))
        if (i + 1) % 400 == 0:
            print(f"  ... {i+1}/{len(cfgs)}")
    sdf = pd.DataFrame(rows)
    sdf.to_csv(os.path.join(HERE, "final_search.csv"), index=False)

    qual = sdf[(sdf["win"] >= MIN_WIN) & (sdf["net"] > 0)
               & (sdf["h1_net"] > 0) & (sdf["h2_net"] > 0)]
    qual = qual.sort_values("t", ascending=False)
    print(f"\n=== SEARCH window: win>={MIN_WIN}%, net>0, AND positive in both halves ===")
    print(f"{len(qual)} of {len(sdf)} configs qualify")
    if qual.empty:
        print("\nNo configuration is both >=70% win and stably profitable in-sample.")
        print("\nClosest by win rate (net>0, both halves positive, any win rate):")
        alt = sdf[(sdf["net"] > 0) & (sdf["h1_net"] > 0) & (sdf["h2_net"] > 0)]
        print(alt.sort_values("win", ascending=False).head(15).to_string(index=False))
        alt.sort_values("win", ascending=False).to_csv(
            os.path.join(HERE, "final_stable_any_win.csv"), index=False)
        return
    print(qual.head(20).to_string(index=False))

    cmap = {c["name"]: c for c in cfgs}
    print("\n\n################ TEST (spent once) ################")
    trows = []
    for name in qual["name"].head(10):
        s = summ(run_cfg(d, te, cmap[name]))
        trows.append(dict(name=name, **{f"TE_{k}": v for k, v in s.items()}))
    tdf = pd.DataFrame(trows)
    out = qual.merge(tdf, on="name")
    print(out.to_string(index=False))
    out.to_csv(os.path.join(HERE, "final_test.csv"), index=False)
    win = out[(out["TE_win"] >= MIN_WIN) & (out["TE_net"] > 0)]
    print(f"\n=== PASSED EVERY WINDOW: {len(win)} ===")
    print(win.to_string(index=False) if not win.empty else "none.")
    if not win.empty:
        json.dump(cmap[win.iloc[0]["name"]],
                  open(os.path.join(HERE, "final_chosen.json"), "w"), indent=1)


if __name__ == "__main__":
    main()
