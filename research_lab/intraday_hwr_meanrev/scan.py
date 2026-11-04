"""
scan.py -- broad signal hunt on the TRAIN window only.

The first grid failed because its gross edge was 1-4 bps against a 16.7 bps round-trip
cost. Reshaping the payoff cannot fix that. This scans a library of candidate signals
and asks one question per signal: does its gross edge clear the cost at all?

Reports the t-statistic of mean net P&L per trade, because with ~250 trades a
difference of a few bps is indistinguishable from noise.
"""
import os

import numpy as np
import pandas as pd

from common import Data, TRAIN_RANGE, SQ_SLOT, book, first_touch

HERE = os.path.dirname(os.path.abspath(__file__))
SLOTS = {"09:45": 5, "10:15": 11, "11:15": 23}


def features(d, day, slot):
    """All candidate signals for one (day, slot). Uses only bars up to `slot`."""
    ok = d.tradeable(day) & ~np.isnan(d.C[day, slot]) & ~np.isnan(d.VWAP[day, slot])
    ok &= ~np.isnan(d.prevRange[day]) & (d.prevRange[day] > 0)
    idx = np.where(ok)[0]
    if len(idx) == 0:
        return idx, {}
    px = d.C[day, slot, idx]
    pc = d.prevC[day, idx]
    scale = d.prevRange[day, idx]
    runH, runL = d.runH[day, slot, idx], d.runL[day, slot, idx]
    f = {}
    f["rpc"] = px / pc - 1.0
    f["ropen"] = px / d.dayO[day, idx] - 1.0
    f["gap"] = d.dayO[day, idx] / pc - 1.0
    f["vwap_dev"] = px / d.VWAP[day, slot, idx] - 1.0
    f["vwap_atr"] = f["vwap_dev"] / scale
    f["rpc_atr"] = f["rpc"] / scale
    with np.errstate(invalid="ignore", divide="ignore"):
        f["rangepos"] = (px - runL) / np.maximum(runH - runL, 1e-9)
        base = np.nanmedian(d.cumV[max(0, day - 10):day, slot, idx], axis=0)
        f["relvol"] = d.cumV[day, slot, idx] / np.maximum(base, 1.0)
        orh = np.nanmax(d.H[day, :6, idx], axis=1) if slot >= 6 else runH
        f["orb"] = px / np.maximum(orh, 1e-9) - 1.0
        f["accel"] = px / d.C[day, max(0, slot - 3), idx] - 1.0
    nrel = (d.NC[day, slot] / d.nprevC[day] - 1.0) if not np.isnan(d.nprevC[day]) else 0.0
    f["nrel"] = f["rpc"] - nrel
    p2 = d.lastC[day - 2] if day >= 2 else np.full(d.S, np.nan)
    f["yret"] = pc / p2[idx] - 1.0
    return idx, f


def run_signal(d, days, slot, sig, direction, k, use_stop=None):
    rows = []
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
        H = d.H[day][:, pick].T
        L = d.L[day][:, pick].T
        O = d.O[day][:, pick].T
        C = d.C[day][:, pick].T
        if use_stop:
            scale = d.prevRange[day, pick]
            stp = entry * (1 - use_stop * scale)
            tgt = entry * 1e9
            xp, _, _ = first_touch(H, L, O, C, slot, tgt, stp)
        else:
            xp = C[:, SQ_SLOT]
        keep = ~np.isnan(xp) & ~np.isnan(entry)
        if not keep.any():
            continue
        bk = book(entry[keep], xp[keep])
        for j in range(keep.sum()):
            rows.append((bk["net"][j], bk["ret_bps"][j]))
    if not rows:
        return None
    net = np.array([r[0] for r in rows])
    bps = np.array([r[1] for r in rows])
    t = net.mean() / (net.std(ddof=1) / np.sqrt(len(net))) if len(net) > 2 else 0.0
    return dict(n=len(net), win=round(100.0 * (net > 0).mean(), 1),
                gross_bps=round(float(bps.mean()), 1),
                net=round(float(net.sum()), 0), avg=round(float(net.mean()), 1),
                t=round(float(t), 2))


def main():
    d = Data()
    days = d.day_range(TRAIN_RANGE)
    print(f"TRAIN days {len(days)}  {d.dates[days[0]]} -> {d.dates[days[-1]]}")
    sigs = ["rpc", "ropen", "gap", "vwap_dev", "vwap_atr", "rpc_atr", "rangepos",
            "relvol", "orb", "accel", "nrel", "yret"]
    rows = []
    for slbl, slot in SLOTS.items():
        for sig in sigs:
            for direction, dlbl in ((1, "top"), (-1, "bot")):
                for k in (5,):
                    r = run_signal(d, days, slot, sig, direction, k)
                    if r:
                        rows.append(dict(slot=slbl, sig=sig, dir=dlbl, k=k, **r))
    df = pd.DataFrame(rows).sort_values("gross_bps", ascending=False)
    df.to_csv(os.path.join(HERE, "scan_train.csv"), index=False)
    print("\n=== signals ranked by GROSS edge (bps/trade). Cost hurdle = 16.7 bps ===")
    print(df.head(30).to_string(index=False))
    print("\n=== worst 10 (fade candidates: a strong negative edge is also an edge) ===")
    print(df.tail(10).to_string(index=False))


if __name__ == "__main__":
    main()
