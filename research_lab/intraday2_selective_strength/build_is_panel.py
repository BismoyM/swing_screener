"""
build_is_panel.py -- IN-SAMPLE panel from the local Angel 5-min cache
(backtest_stockfi/cache_5m, 2026-03-18 .. 2026-09-17). Writes panel_is.npz here.
LOCAL DATA ONLY.
"""
import os
import sys
import glob
import time

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import sel_core as sc   # noqa: E402

CACHE = "/root/Bismoy_new/bismoy/swing_screener/backtest_stockfi/cache_5m"
IS_END = "2026-09-17"          # 2026-09-18 is truncated in the cache


def load(path):
    df = pd.read_pickle(path).copy()
    df.index = df.index.tz_convert("Asia/Kolkata").tz_localize(None)
    return df


def main():
    t0 = time.time()
    frames = {}
    for p in sorted(glob.glob(os.path.join(CACHE, "*.pkl"))):
        s = os.path.basename(p)[:-4]
        if s.startswith("__"):
            continue
        df = load(p)
        if len(df):
            frames[s] = df
    nifty = load(os.path.join(CACHE, "__NIFTY50__.pkl"))
    p = sc.build_panel(frames, nifty, end=IS_END)
    sc.save_panel(p, os.path.join(HERE, "panel_is.npz"))
    D = len(p["dates"])
    print(f"IS panel: {len(p['syms'])} symbols x {D} days {p['dates'][0]}..{p['dates'][-1]} "
          f"built in {time.time()-t0:.1f}s")
    # NIFTY completeness: which slots are missing on short days (matters for prior close)
    nb = (~np.isnan(p["NC"])).sum(1)
    short = [(p["dates"][i], int(nb[i])) for i in range(D) if nb[i] < sc.NSLOT]
    print("NIFTY short days:", len(short))
    for dte, n in short[:40]:
        i = list(p["dates"]).index(dte)
        miss = np.where(np.isnan(p["NC"][i]))[0]
        print(f"   {dte} bars={n} missing slots {miss.min()}..{miss.max()} (n={len(miss)})")


if __name__ == "__main__":
    main()
