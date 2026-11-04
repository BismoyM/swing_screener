"""
strategy.py -- high-win-rate intraday mean-reversion / pullback lab.

Thesis from explore.py (IS only): at 09:45-11:15 a name that is STRONG versus its
prior close but trading BELOW its running VWAP (an intraday pullback inside a strong
name) reverts upward. The effect inverts after ~13:15, so late slots are excluded.

Acceptance is deliberately strict and dual: win rate >= 70% AND net > 0, in BOTH the
in-sample and the out-of-sample window. A high win rate alone is trivially
manufacturable with a tight target and a wide stop, and is not evidence of an edge.
"""
import argparse
import itertools
import json
import os

import numpy as np
import pandas as pd

from common import (Data, IS_RANGE, OOS_RANGE, SQ_SLOT, DISASTER_STOP,
                    first_touch, book, stats)

HERE = os.path.dirname(os.path.abspath(__file__))


def day_candidates(d, day, cfg):
    """Ranked symbol indices to trade on `day`, best first (no look-ahead past `slot`)."""
    slot = cfg["slot"]
    ok = d.tradeable(day) & ~np.isnan(d.C[day, slot]) & ~np.isnan(d.VWAP[day, slot])
    ok &= ~np.isnan(d.prevRange[day]) & (d.prevRange[day] > 0)
    idx = np.where(ok)[0]
    if len(idx) == 0:
        return idx, None
    px = d.C[day, slot, idx]
    scale = d.prevRange[day, idx]
    r_pc = px / d.prevC[day, idx] - 1.0
    vwap_dev = px / d.VWAP[day, slot, idx] - 1.0
    vwap_atr = vwap_dev / scale
    drop_atr = (px / d.runH[day, slot, idx] - 1.0) / scale

    keep = np.ones(len(idx), dtype=bool)
    keep &= r_pc >= cfg["min_rpc"]
    keep &= r_pc <= cfg["max_rpc"]
    keep &= vwap_atr <= cfg["max_vwap_atr"]
    keep &= vwap_atr >= cfg["min_vwap_atr"]
    if cfg.get("max_drop_atr") is not None:
        keep &= drop_atr >= cfg["max_drop_atr"]
    idx, px, scale = idx[keep], px[keep], scale[keep]
    if len(idx) == 0:
        return idx, None
    score = {"vwap": -vwap_atr[keep], "rpc": r_pc[keep],
             "combo": r_pc[keep] / np.maximum(scale, 1e-6) - vwap_atr[keep]}[cfg["rank"]]
    order = np.argsort(-score)
    return idx[order], scale[order]


def run(d, cfg, days):
    rows = []
    for day in days:
        idx, scale = day_candidates(d, day, cfg)
        if len(idx) == 0:
            continue
        idx, scale = idx[: cfg["k"]], scale[: cfg["k"]]
        slot = cfg["slot"]
        entry = d.C[day, slot, idx]
        if cfg["exit_mode"] == "atr":
            tgt = entry * (1 + cfg["tgt"] * scale)
            stp = entry * (1 - cfg["stop"] * scale)
        else:
            tgt = entry * (1 + cfg["tgt"])
            stp = entry * (1 - cfg["stop"])
        stp = np.maximum(stp, entry * (1 - DISASTER_STOP))
        if cfg["tgt"] <= 0:                      # EOD-only variant
            tgt = entry * 1e9
        H = d.H[day][:, idx].T
        L = d.L[day][:, idx].T
        O = d.O[day][:, idx].T
        C = d.C[day][:, idx].T
        xp, xs, rsn = first_touch(H, L, O, C, slot, tgt, stp)
        bk = book(entry, xp)
        for j in range(len(idx)):
            rows.append(dict(date=d.dates[day], sym=d.syms[idx[j]],
                             entry=round(float(entry[j]), 2), exit=round(float(xp[j]), 2),
                             reason=int(rsn[j]), exit_slot=int(xs[j]),
                             net=float(bk["net"][j]), gross=float(bk["gross"][j]),
                             ret_bps=float(bk["ret_bps"][j])))
    return pd.DataFrame(rows)


def summarise(df):
    if df.empty:
        return dict(n=0, win=0.0, pf=0.0, net=0.0, avg=0.0, avg_bps=0.0)
    s = stats(df["net"].values, df["ret_bps"].values)
    s["days"] = int(df["date"].nunique())
    return s


BASE = dict(slot=11, min_rpc=-1.0, max_rpc=1.0, max_vwap_atr=10.0, min_vwap_atr=-10.0,
            max_drop_atr=None, rank="vwap", k=3, exit_mode="atr", tgt=0.5, stop=0.8)


def grid():
    out = []
    for slot in (5, 11, 23):
        for min_rpc in (-1.0, 0.0, 0.005):
            for max_vwap_atr in (10.0, -0.02, -0.05, -0.10):
                for rank in ("vwap", "rpc", "combo"):
                    for k in (3, 5):
                        for tgt, stop in ((0.20, 0.50), (0.25, 0.40), (0.30, 0.60),
                                          (0.15, 0.60), (0.35, 0.50), (0.40, 0.80),
                                          (0.20, 0.35), (0.0, 0.60)):
                            c = dict(BASE, slot=slot, min_rpc=min_rpc,
                                     max_vwap_atr=max_vwap_atr, rank=rank, k=k,
                                     tgt=tgt, stop=stop)
                            c["name"] = (f"s{slot}_rpc{min_rpc}_vw{max_vwap_atr}_"
                                         f"{rank}_k{k}_t{tgt}_s{stop}")
                            out.append(c)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", default="grid", choices=["grid", "one"])
    ap.add_argument("--min-win", type=float, default=70.0)
    ap.add_argument("--min-n", type=int, default=90)
    a = ap.parse_args()

    d = Data()
    isd, oosd = d.day_range(IS_RANGE), d.day_range(OOS_RANGE)
    cfgs = grid()
    print(f"configs={len(cfgs)}  IS days={len(isd)}  OOS days={len(oosd)}")

    res = []
    for i, c in enumerate(cfgs):
        s_is = summarise(run(d, c, isd))
        if s_is["n"] < a.min_n:
            continue
        res.append(dict(name=c["name"], cfg=c, IS=s_is))
        if (i + 1) % 100 == 0:
            print(f"  ... {i+1}/{len(cfgs)}")

    df = pd.DataFrame([dict(name=r["name"], **{f"IS_{k}": v for k, v in r["IS"].items()})
                       for r in res])
    df = df.sort_values("IS_net", ascending=False)
    df.to_csv(os.path.join(HERE, "is_grid.csv"), index=False)
    print(f"\nconfigs with n>={a.min_n}: {len(df)}")
    print("\n=== top 15 by IS net ===")
    print(df.head(15).to_string(index=False))
    qual = df[(df["IS_win"] >= a.min_win) & (df["IS_net"] > 0)]
    print(f"\n=== IS passing win>={a.min_win}% AND net>0 : {len(qual)} ===")
    print(qual.head(25).to_string(index=False))
    json.dump({r["name"]: r["cfg"] for r in res}, open(os.path.join(HERE, "cfgs.json"), "w"))


if __name__ == "__main__":
    main()
