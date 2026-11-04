"""
diag_is.py -- IS-only descriptive check (no fresh data): is the negative grid a stop artefact,
or does NIFTY genuinely fade after a strong, near-high, above-TWAP morning?
Entry-bar open -> 15:10 close return with NO stop, by condition and entry time.
"""
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import trend_core as tc  # noqa: E402

df = tc.load_is_index()
days, g = tc.to_grid(df)
O, H, L, C = g["Open"], g["High"], g["Low"], g["Close"]
pcs = tc.prev_closes(C)
isd = np.array([tc.IS_START <= d <= tc.IS_END for d in days]) & np.isfinite(pcs)
idx = np.where(isd)[0]

c1510 = C[:, 71]
print(f"IS sessions with prior close: {len(idx)}   NIFTY {C[idx[0], 71]:.0f} -> {C[idx[-1], 71]:.0f} (15:10 closes)")
cc = c1510[idx] / pcs[idx] - 1
print(f"day (prev close -> 15:10): mean {1e4 * np.nanmean(cc):.1f} bp, up days {100 * np.nanmean(cc > 0):.0f}%")


def summ(r):
    r = r[np.isfinite(r)]
    if len(r) < 2:
        return f"n={len(r)}"
    t = r.mean() / (r.std(ddof=1) / np.sqrt(len(r)))
    return f"n={len(r):3d} mean {1e4 * r.mean():6.1f} bp  median {1e4 * np.median(r):6.1f}  t {t:5.2f}  win {100 * (r > 0).mean():3.0f}%"


for entry in ("10:30", "11:00", "12:00", "13:00"):
    e = tc.slot_of(entry)
    d = e - 1
    rows = {"all": [], "trend(up,>twap,nearHi)": [], "up & >twap": [], "down & <twap": [],
            "up & <twap": [], "down & >twap": []}
    for i in idx:
        twap, hod, lod = tc.day_features(O[i], H[i], L[i], C[i])
        if np.isnan(C[i, d]) or np.isnan(O[i, e]) or np.isnan(c1510[i]):
            continue
        r = c1510[i] / O[i, e] - 1
        up = C[i, d] / pcs[i] - 1 > 0
        above = C[i, d] > twap[d]
        near = C[i, d] >= hod[d] * (1 - 0.0025)
        rows["all"].append(r)
        if up and above and near:
            rows["trend(up,>twap,nearHi)"].append(r)
        if up and above:
            rows["up & >twap"].append(r)
        if (not up) and (not above):
            rows["down & <twap"].append(r)
        if up and not above:
            rows["up & <twap"].append(r)
        if (not up) and above:
            rows["down & >twap"].append(r)
    print(f"\nentry {entry} -> 15:10 close, no stop:")
    for k, v in rows.items():
        print(f"  {k:24s} {summ(np.array(v))}")

# how often does the index trade back to the decision-bar TWAP after an 11:00 trend signal?
e = tc.slot_of("11:00")
hits, n = 0, 0
for i in idx:
    twap, hod, lod = tc.day_features(O[i], H[i], L[i], C[i])
    d = e - 1
    if C[i, d] / pcs[i] - 1 > 0 and C[i, d] > twap[d] and C[i, d] >= hod[d] * 0.9975:
        n += 1
        hits += np.nanmin(L[i, e:72]) <= twap[d]
print(f"\n11:00 trend signals that later trade back to the decision TWAP before 15:15: {hits}/{n}")
