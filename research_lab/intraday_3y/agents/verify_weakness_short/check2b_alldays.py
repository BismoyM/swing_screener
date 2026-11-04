"""Check 2b: truncated re-decision on EVERY day of DEV+HOLDOUT+SEEN, plus where the ATR NaN mismatches are."""
import os, sys
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vcore as v
from check2_lookahead import truncated_inputs, features_from_raw, decide_from_raw, K, X, Y
dt = v.data()
days = v.period("DEV") + v.period("HOLDOUT") + v.period("SEEN")
mism, atrmis, nd = [], [], 0
mine = pd.read_csv(os.path.join(os.path.dirname(os.path.abspath(__file__)), "my_final_trades.csv"))
used_atr = dict(zip(mine["date"], mine["atr_pct"]))
for d in days:
    f = features_from_raw(truncated_inputs(dt, d, K), K)
    pt, ct = decide_from_raw(f)
    full = [c[0] for c in v.candidates(d, K, X, Y)]
    if ct != full:
        mism.append((dt.dates[d], [dt.syms[i] for i in ct], [dt.syms[i] for i in full]))
    if pt is not None and dt.dates[d] in used_atr:
        nd += 1
        if abs(round(f["atr"][pt], 5) - used_atr[dt.dates[d]]) > 2e-5:
            atrmis.append((dt.dates[d], dt.syms[pt], f["atr"][pt], used_atr[dt.dates[d]]))
    a, b = f["atr"], np.asarray(dt.atr[d, K], float)
    for s in np.where(np.isfinite(a) ^ np.isfinite(b))[0]:
        if len(atrmis) < 1000:
            pass
print("days:", len(days), "candidate-list mismatches:", len(mism), mism[:5])
print("traded days checked:", nd, "ATR mismatches on picks:", len(atrmis), atrmis[:5])
# characterise the NaN-mismatch cells
rows = []
for d in days:
    f = features_from_raw(truncated_inputs(dt, d, K), K)
    a, b = f["atr"], np.asarray(dt.atr[d, K], float)
    for s in np.where(np.isfinite(a) ^ np.isfinite(b))[0]:
        rows.append((dt.dates[d], dt.syms[s], np.isfinite(a[s]), np.isfinite(b[s]), int(dt.nbar[d, K, s])))
r = pd.DataFrame(rows, columns=["date", "sym", "trunc_finite", "panel_finite", "nbar_today"])
print(r.groupby(["trunc_finite", "panel_finite"]).size())
print(r.head(10).to_string())
