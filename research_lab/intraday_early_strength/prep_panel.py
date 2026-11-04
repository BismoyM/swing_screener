"""
prep_panel.py -- build a dense (day x 5-min slot x symbol) panel from the local
5-minute cache, IST 09:15-15:25 bar-start slots (75 slots/day), and save it to
panel.npz in this folder. Also prints data-quality diagnostics.

LOCAL DATA ONLY. Reads backtest_stockfi/cache_5m/*.pkl, writes only in this folder.
"""
import os, glob, sys, time
import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = "/root/Bismoy_new/bismoy/swing_screener/backtest_stockfi/cache_5m"
IST = "Asia/Kolkata"

SLOT_MIN0 = 9 * 60 + 15          # 09:15
NSLOT = 75                       # 09:15 .. 15:25 bar starts (bar 15:25 ends 15:30)


def load_one(path):
    df = pd.read_pickle(path)
    if df is None or len(df) == 0:
        return None
    idx = df.index.tz_convert(IST)
    mins = idx.hour * 60 + idx.minute
    slot = (mins - SLOT_MIN0)
    ok = (slot >= 0) & (slot < NSLOT * 5) & (slot % 5 == 0)
    df = df[ok]
    idx = idx[ok]
    out = pd.DataFrame({
        "date": idx.date,
        "slot": ((idx.hour * 60 + idx.minute) - SLOT_MIN0) // 5,
        "O": df["Open"].values.astype(float),
        "H": df["High"].values.astype(float),
        "L": df["Low"].values.astype(float),
        "C": df["Close"].values.astype(float),
        "V": df["Volume"].values.astype(float),
    })
    out = out.drop_duplicates(subset=["date", "slot"], keep="last")
    return out


def main():
    t0 = time.time()
    files = sorted(glob.glob(os.path.join(CACHE, "*.pkl")))
    nifty_f = os.path.join(CACHE, "__NIFTY50__.pkl")
    stock_files = [f for f in files if f != nifty_f]

    nifty = load_one(nifty_f)
    dates = sorted(set(nifty["date"]))
    # union of all stock dates too (should match)
    frames = {}
    all_dates = set(dates)
    for f in stock_files:
        sym = os.path.basename(f)[:-4]
        d = load_one(f)
        if d is None or d.empty:
            continue
        frames[sym] = d
        all_dates |= set(d["date"])
    dates = sorted(all_dates)
    di = {d: i for i, d in enumerate(dates)}
    syms = sorted(frames)
    S, D = len(syms), len(dates)
    print(f"symbols={S} days={D} first={dates[0]} last={dates[-1]} load={time.time()-t0:.1f}s")

    arr = {k: np.full((D, NSLOT, S), np.nan, dtype=np.float64) for k in "OHLCV"}
    for j, s in enumerate(syms):
        d = frames[s]
        r = d["date"].map(di).values
        c = d["slot"].values.astype(int)
        for k in "OHLCV":
            arr[k][r, c, j] = d[k].values
    narr = {k: np.full((D, NSLOT), np.nan) for k in "OHLC"}
    r = nifty["date"].map(di).values
    c = nifty["slot"].values.astype(int)
    for k in "OHLC":
        narr[k][r, c] = nifty[k].values

    # ---------------- diagnostics ----------------
    have = ~np.isnan(arr["C"])
    bars_per_day_sym = have.sum(axis=1)                    # D x S
    present = bars_per_day_sym > 0
    print("days per symbol: min/median/max",
          present.sum(0).min(), np.median(present.sum(0)), present.sum(0).max())
    full = (bars_per_day_sym == NSLOT)
    print("fraction of (day,sym) with all 75 bars (when present):",
          round(full[present].mean(), 4))
    print("missing-bar fraction by slot (present days):")
    miss_slot = 1 - (have & present[:, None, :]).sum(axis=(0, 2)) / present.sum()
    for k in [0, 1, 6, 12, 18, 30, 60, 71, 72, 73, 74]:
        hh, mm = divmod(SLOT_MIN0 + 5 * k, 60)
        print(f"   slot {k:2d} {hh:02d}:{mm:02d}  missing={miss_slot[k]:.4f}")
    nb = (~np.isnan(narr["C"])).sum(1)
    print("NIFTY bars/day min/median/max:", nb.min(), np.median(nb), nb.max())
    bad_days = [str(dates[i]) for i in range(D) if nb[i] < NSLOT]
    print("NIFTY days with < 75 bars:", bad_days[:20], len(bad_days))
    # stocks present per day
    spd = present.sum(1)
    print("stocks present per day min/median/max:", spd.min(), np.median(spd), spd.max())
    low_days = [(str(dates[i]), int(spd[i])) for i in range(D) if spd[i] < 0.9 * np.median(spd)]
    print("days with <90% of median stocks:", low_days)

    # last day anomaly check: 5-min |return| at slots 72-74 vs typical
    lastC = arr["C"][-1]
    print("last day bars available per slot (count of symbols), slots 68..74:",
          [int((~np.isnan(lastC[k])).sum()) for k in range(68, 75)])

    np.savez_compressed(os.path.join(HERE, "panel.npz"),
                        O=arr["O"], H=arr["H"], L=arr["L"], C=arr["C"], V=arr["V"],
                        NO=narr["O"], NH=narr["H"], NL=narr["L"], NC=narr["C"],
                        dates=np.array([str(d) for d in dates]),
                        syms=np.array(syms))
    print(f"saved panel.npz  total {time.time()-t0:.1f}s")


if __name__ == "__main__":
    main()
