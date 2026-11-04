"""
fallback_universe_impact.py -- how different is the FALLBACK universe
(intraday_v2.liquid_universe: median daily Close*Volume over the last 10 sessions >= Rs37.5 cr,
last close > 100, >= 12 rows of history) from the backtest's universe (median 5-min turnover
over the prior 10 sessions >= Rs50 lakh, prior close > 100), and what does the backtest earn if
it picks from the fallback universe instead?  Daily bars are aggregated from the same 5-min
cache (Close = last 5-min close, Volume = sum of 5-min volume).  Compared only on days where
both filters have >= 12 prior sessions.  OFFLINE; writes only into this folder.
"""
import os, sys, socket
def _b(*a, **k):
    raise RuntimeError("network blocked")
socket.socket.connect = _b
socket.create_connection = _b

HERE = os.path.dirname(os.path.abspath(__file__))
LAB = os.path.dirname(HERE)
sys.path.insert(0, LAB)
sys.path.insert(0, "/root/Bismoy_new/bismoy/swing_screener")
import numpy as np
import pandas as pd
import early_strength_lab as L
import intraday_v2 as v2

CFG = L.parse_name("t1015_pc_all_k3_atr3_ratchet")


def main():
    data = L.Data()
    D, T, S = data.C.shape
    # daily bars from the 5-min panel
    has = ~np.isnan(data.C)
    lastC = data.pc[1:].tolist() + [None]           # pc[d+1] == last close of day d
    dclose = np.vstack([data.pc[1:], np.full((1, S), np.nan)])
    dvol = np.where(has, data.V, 0).sum(axis=1)
    dvol[~has.any(axis=1)] = np.nan
    dval = dclose * dvol                              # D x S, daily Close*Volume
    nifty500 = set(v2.nifty500_symbols())
    in500 = np.array([s in nifty500 for s in data.syms])
    fb = np.zeros((D, S), bool)
    for d in range(D):
        lo = d - 10
        if d < 12:
            continue
        hist = dval[lo:d]                              # prior 10 sessions
        nrows = (~np.isnan(dval[:d])).sum(axis=0)
        with np.errstate(all="ignore"):
            med = np.nanmedian(hist, axis=0)
        fb[d] = in500 & (nrows >= 12) & (med >= v2.MIN_MEDIAN_VALUE) & (data.pc[d] > v2.MIN_PRICE)
    bt = (data.pc > L.MIN_PRICE) & (data.med_to >= L.MIN_MED_TURNOVER)
    days = [d for d in L.day_index(data, L.IS_RANGE) + L.day_index(data, L.OOS_RANGE) if d >= 12]
    j = []
    for d in days:
        a, b = set(np.where(bt[d])[0]), set(np.where(fb[d])[0])
        j.append((len(a), len(b), len(a & b), len(a - b), len(b - a)))
    j = np.array(j)
    print("days compared:", len(days), "(first %s)" % data.dates[days[0]])
    print("backtest universe size mean %.0f | fallback mean %.0f | overlap mean %.0f | "
          "bt-only mean %.0f | fallback-only mean %.0f | Jaccard mean %.3f" % (
              j[:, 0].mean(), j[:, 1].mean(), j[:, 2].mean(), j[:, 3].mean(), j[:, 4].mean(),
              (j[:, 2] / (j[:, 0] + j[:, 1] - j[:, 2])).mean()))

    def run_with(mask):
        saved = data.med_to.copy()
        data.med_to = np.where(mask, 1e12, 0.0)
        out = {}
        try:
            for split, rng in (("IS", L.IS_RANGE), ("OOS", L.OOS_RANGE)):
                dd = [d for d in L.day_index(data, rng) if d >= 12]
                tr = L.run(data, CFG, dd)
                out[split] = (L.metrics(tr), tr)
        finally:
            data.med_to = saved
        return out

    base = run_with(bt)
    fbk = run_with(fb)
    same = 0
    tot = 0
    for split in ("IS", "OOS"):
        mb, tb = base[split]
        mf, tf = fbk[split]
        print("%s  backtest-universe: n=%d net=%+.0f pf=%.3f | fallback-universe: n=%d net=%+.0f pf=%.3f" % (
            split, mb["n"], mb["net"], mb["pf"], mf["n"], mf["net"], mf["pf"]))
        kb = tb.groupby("date").sym.apply(lambda x: ",".join(x))
        kf = tf.groupby("date").sym.apply(lambda x: ",".join(x))
        both = kb.index.intersection(kf.index)
        same += int((kb[both] == kf[both]).sum())
        tot += len(both)
    print("days with identical top-3 picks under the fallback universe: %d / %d" % (same, tot))


if __name__ == "__main__":
    main()
