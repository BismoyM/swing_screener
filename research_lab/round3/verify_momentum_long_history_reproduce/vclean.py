"""vclean.py -- verifier's own implementation of the prereg data-cleaning steps 3-5 (from the prereg text)."""
import numpy as np
import pandas as pd

# step 5 list, as published in prereg/report (data facts, not strategy code); each is checked separately
LEVEL_SHIFTS = [('CGCL', '2024-01-01', 0.2517), ('GPIL', '2024-01-01', 0.205), ('MOTILALOFS', '2024-01-01', 0.2539),
                ('CONCOR', '2025-01-01', 0.7912), ('TRENT', '2026-01-01', 0.6695), ('MOTHERSON', '2022-01-14', 1.2855),
                ('ADANIENT', '2015-06-03', 0.6125), ('JSL', '2015-11-19', 0.3913), ('MFSL', '2016-01-27', 0.7392),
                ('ABREL', '2019-10-11', 0.4464), ('STAR', '2024-12-06', 0.4596), ('ABFRL', '2025-05-22', 0.3341),
                ('TMPV', '2025-10-14', 0.5985), ('VEDL', '2026-04-30', 0.351)]


def stale(c, v):
    m = (c == c.shift(1)) & (v == 0)
    return c.mask(m), int(m.sum().sum())


def spikes(c, nifty, thr=np.log(1.35), back=0.10, win=3):
    c = c.copy()
    n = nifty.reindex(c.index).ffill()
    ln = np.log(n)
    log = []
    arr = c.values
    dates = c.index
    lnv = ln.values
    for j, sym in enumerate(c.columns):
        x = arr[:, j]
        last_i = None
        i = 0
        T = len(x)
        while i < T:
            if np.isnan(x[i]):
                i += 1
                continue
            if last_i is None:
                last_i = i
                i += 1
                continue
            ex = np.log(x[i] / x[last_i]) - (lnv[i] - lnv[last_i])
            if abs(ex) > thr:
                # does it come back within `win` sessions to within 10% of the pre-spike close?
                k_back = None
                for k in range(1, win + 1):
                    if i + k < T and not np.isnan(x[i + k]) and abs(x[i + k] / x[last_i] - 1) <= back:
                        k_back = k
                        break
                if k_back is not None:
                    for q in range(i, i + k_back):
                        x[q] = np.nan
                    log.append((sym, str(dates[i].date()), k_back))
                    i = i + k_back
                    continue
            last_i = i
            i += 1
        arr[:, j] = x
    return pd.DataFrame(arr, index=dates, columns=c.columns), log


def level_shifts(c, shifts=LEVEL_SHIFTS):
    c = c.copy()
    for sym, d, f in shifts:
        if sym in c.columns:
            c.loc[c.index < pd.Timestamp(d), sym] *= f
    return c


def clean_all(D, do_stale=True, do_spikes=True, do_shifts=True):
    c = D["close"].copy()
    info = {}
    if do_stale:
        c, info["stale"] = stale(c, D["volume"])
    if do_spikes:
        c, info["spikes"] = spikes(c, D["nifty"])
    if do_shifts:
        c = level_shifts(c)
    return c, info
