"""
common.py -- shared loaders for the intraday_index_momentum lab.

All bars are converted to Asia/Kolkata and kept 09:15-15:25 (bar start times).
Each symbol is pivoted to a [n_days, 75] grid (slot k = 09:15 + 5*k minutes),
with NaN where a bar is missing.  slot 71 = 15:10 bar, its Close = 15:15 price.
"""
import os
from datetime import time as dtime, date

import numpy as np
import pandas as pd

CACHE = "/root/Bismoy_new/bismoy/swing_screener/backtest_stockfi/cache_5m"
IST = "Asia/Kolkata"
NSLOT = 75  # 09:15 .. 15:25 bar starts

IS_RANGE = (date(2026, 3, 18), date(2026, 6, 17))
OOS_RANGE = (date(2026, 6, 18), date(2026, 9, 18))


def slot_of(hh, mm):
    return (hh * 60 + mm - (9 * 60 + 15)) // 5


def load_grid(sym, days_index=None):
    """Return (days(list of date), dict field->ndarray[n_days, 75]) for symbol."""
    p = os.path.join(CACHE, f"{sym}.pkl")
    df = pd.read_pickle(p)
    df = df[~df.index.duplicated(keep="last")].sort_index()
    idx = df.index.tz_convert(IST)
    mins = idx.hour * 60 + idx.minute
    keep = (mins >= 9 * 60 + 15) & (mins <= 15 * 60 + 25)
    df = df.loc[keep]
    idx = idx[keep]
    mins = mins[keep]
    slot = ((mins - (9 * 60 + 15)) // 5).astype(int)
    d = pd.Index(idx.date)
    if days_index is None:
        days = sorted(set(d))
    else:
        days = list(days_index)
    dpos = {x: i for i, x in enumerate(days)}
    rows = np.array([dpos.get(x, -1) for x in d])
    ok = rows >= 0
    out = {}
    for f in ("Open", "High", "Low", "Close", "Volume"):
        a = np.full((len(days), NSLOT), np.nan, dtype=np.float64)
        a[rows[ok], np.asarray(slot)[ok]] = df[f].to_numpy(dtype=np.float64)[ok]
        out[f] = a
    return days, out


def prev_session_close(C):
    """Close of the previous session's LAST available bar, per day (NaN for day 0)."""
    n = C.shape[0]
    last = np.full(n, np.nan)
    for i in range(n):
        row = C[i]
        nz = np.where(~np.isnan(row))[0]
        if len(nz):
            last[i] = row[nz[-1]]
    prev = np.full(n, np.nan)
    prev[1:] = last[:-1]
    return prev, last


def in_range(days, rng):
    return np.array([(rng[0] <= x <= rng[1]) for x in days])
