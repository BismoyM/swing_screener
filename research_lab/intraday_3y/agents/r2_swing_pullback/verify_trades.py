"""Independent re-derivation of frozen-rule trades from the raw 5-minute panel (does not use sp_core logic).
Checks entry conditions, limit fill, stop level, exit day/price/reason and net for every trade in a CSV."""
import argparse
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..", "..")))
import kit  # noqa: E402


def rsi2_series(c):
    out = np.full(len(c), np.nan)
    ag = al = None
    prev = np.nan
    for i, x in enumerate(c):
        if np.isnan(x):
            if ag is not None:
                out[i] = out[i - 1]
            continue
        if not np.isnan(prev):
            ch = x - prev
            g, l = max(ch, 0.0), max(-ch, 0.0)
            if ag is None:
                ag, al = g, l
            else:
                ag, al = (ag + g) / 2, (al + l) / 2
            out[i] = (100.0 if ag > 0 else 50.0) if al == 0 else 100 - 100 / (1 + ag / al)
        prev = x
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--trades", required=True)
    ap.add_argument("--cid", default=None)
    ap.add_argument("--sample", type=int, default=0)
    a = ap.parse_args()
    tr = pd.read_csv(a.trades)
    if a.cid:
        tr = tr[tr.cid == a.cid]
    if a.sample and len(tr) > a.sample:
        tr = pd.concat([tr[tr.reason == "stop"], tr[tr.reason != "stop"].sample(a.sample, random_state=1)]).drop_duplicates()
    data = kit.load()
    dy = kit.daily(data)
    dates = data.dates
    di = {x: i for i, x in enumerate(dates)}
    si = {x: i for i, x in enumerate(data.syms)}
    nc = pd.Series(dy.NC.astype(float))
    nsma = nc.rolling(200, min_periods=200).mean().values
    bad = 0
    for _, t in tr.iterrows():
        s = si[t.sym]
        d = di[t.decision_date]
        f = di[t.entry_date]
        c = pd.Series(dy.C[:, s].astype(float))
        sma200 = c.rolling(200, min_periods=200).mean().values
        prevc = c.ffill().shift(1).values
        h, l = dy.H[:, s].astype(float), dy.L[:, s].astype(float)
        trp = (np.maximum(h, prevc) - np.minimum(l, prevc)) / prevc
        atr = pd.Series(trp).rolling(14, min_periods=14).mean().values
        rsi = rsi2_series(c.values)
        errs = []
        if not (rsi[d] < 15): errs.append(f"rsi {rsi[d]:.2f}")
        if not (c[d] > sma200[d]): errs.append("trend")
        if not (nc[d] > nsma[d]): errs.append("market")
        if not (data.med_to[d, s] >= 5e6 and c[d] > 100): errs.append("liquidity")
        if f != d + 1: errs.append("fill day")
        lim = c[d] * (1 - 0.5 * atr[d])
        o5, l5, c5 = (np.asarray(x[f, :, s], dtype=float) for x in (data.O, data.L, data.C))
        j = next((k for k in range(75) if np.isfinite(c5[k]) and np.isfinite(o5[k]) and l5[k] <= lim), None)
        if j is None: errs.append("no limit fill")
        else:
            fill = min(lim, o5[j])
            if abs(fill - t.entry) > 0.011 or j != t.entry_slot: errs.append(f"fill {fill:.2f}@{j} vs {t.entry}@{t.entry_slot}")
            stop = fill * (1 - 3 * atr[d])
            if abs(stop - t.stop) > 0.011: errs.append(f"stop {stop:.2f} vs {t.stop}")
            # walk forward
            ex = None
            for e in range(f, len(dates)):
                o5, l5, c5 = (np.asarray(x[e, :, s], dtype=float) for x in (data.O, data.L, data.C))
                j0 = j if e == f else 0
                for k in range(j0, 75):
                    if np.isfinite(c5[k]) and np.isfinite(l5[k]) and l5[k] <= stop:
                        ex = (e, stop if (e == f and k == j) else min(stop, o5[k]), "stop")
                        break
                if ex: break
                n_dec = e - f + 1
                sma5 = c[max(0, e - 4): e + 1].mean()
                if c[e] > sma5 or n_dec >= 10:
                    ex = (e + 1, float(dy.O[e + 1, s]), "sma5" if c[e] > sma5 else "time")
                    break
            if ex is None: errs.append("no exit")
            else:
                if dates[ex[0]] != t.date or abs(ex[1] - t.exit) > 0.011 or ex[2] != t.reason:
                    errs.append(f"exit {dates[ex[0]]} {ex[1]:.2f} {ex[2]} vs {t.date} {t.exit} {t.reason}")
                n = kit._nets("long", fill, ex[1], int(39600 // fill), overnight=True)
                if abs(n["net_0.0003"] - t["net_0.0003"]) > 0.5: errs.append("net")
        if errs:
            bad += 1
            print("MISMATCH", t.sym, t.decision_date, t.entry_date, t.date, errs)
    print(f"verified {len(tr)} trades, mismatches: {bad}")


if __name__ == "__main__":
    main()
