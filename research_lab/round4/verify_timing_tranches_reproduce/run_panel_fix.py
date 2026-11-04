"""run_panel_fix.py -- verifier's own fo_panel_fix (prereg rule) and COVID-window check."""
import os, sys, pickle
import numpy as np, pandas as pd
sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import vlib as V
RENAME = {"AMARAJABAT": "ARE&M", "CADILAHC": "ZYDUSLIFE", "GMRINFRA": "GMRAIRPORT", "IBULHSGFIN": "SAMMAANCAP",
          "L&TFH": "LTF", "LTI": "LTM", "LTIM": "LTM", "MCDOWELL-N": "UNITDSPR", "MOTHERSUMI": "MOTHERSON",
          "PVR": "PVRINOX", "SRTRANSFIN": "SHRIRAMFIN", "TATAMOTORS": "TMPV", "ZOMATO": "ETERNAL"}
Y = V.load_yahoo()
PC, PO, ev, _, _ = V.load_panel()
adj = pd.read_parquet("/root/Bismoy_new/bismoy/swing_screener/research_lab/momentum_enhance/adj_close.parquet")
adj.index = pd.to_datetime(adj.index)
fixes = []
for s in PC.columns:
    ser = PC[s]
    pos = np.flatnonzero(ser.notna().values)
    t = RENAME.get(s, s)
    if t in Y["close"].columns:
        ref = Y["close"][t]
    elif s in adj.columns:
        ref = adj[s]
    else:
        continue
    ref = ref.reindex(ref.index.union(PC.index)).sort_index().ffill(limit=3)
    for k in range(1, len(pos)):
        i, j = pos[k], pos[k - 1]
        if i - j > 4:
            continue
        rp = ser.iloc[i] / ser.iloc[j] - 1
        if abs(rp) <= 0.15:
            continue
        a, b = ref.get(PC.index[j], np.nan), ref.get(PC.index[i], np.nan)
        if not (np.isfinite(a) and np.isfinite(b)):
            continue
        ry = b / a - 1
        if abs(rp - ry) > 0.10:
            fixes.append((s, PC.index[i], rp, ry))
print("fixes", len(fixes))
for f in fixes:
    print("  ", f[0], f[1].date(), round(f[2], 4), round(f[3], 4))
C2, O2 = PC.copy(), PO.copy()
for s, d, rp, ry in fixes:
    fct = (1 + rp) / (1 + ry)
    C2.loc[C2.index < d, s] *= fct
    O2.loc[O2.index < d, s] *= fct
b = V.Book(C2, O2, Y["nifty"], None)
ix = b.idx
a = int(np.flatnonzero(ix.to_period("M") == pd.Period("2022-02", "M"))[-1]); z = int(np.flatnonzero(ix.to_period("M") == pd.Period("2026-08", "M"))[-1])
nif = b.nifty.iloc[a:z + 1]; tr = nif / nif.iloc[0] * 1.013 ** np.asarray((ix[a:z + 1] - ix[a]).days / 365.25)
EQ = {}
for s in [str(i) for i in range(1, 22)] + ["L"]:
    r = V.run(b, V.rank_days(ix, s), 0.002)
    EQ[s] = pd.Series(r["eq"][a:z + 1] / r["eq"][a], index=ix[a:z + 1])
M = {s: V.metrics(EQ[s], nif, tr)[0] for s in EQ}
f = pd.DataFrame({s: M[s] for s in [str(i) for i in range(1, 22)]}).T
k4 = V.metrics(sum(EQ[s] for s in ["5", "11", "16", "L"]) / 4, nif, tr)[0]
print(f"fo_panel_fix: L {100*M['L']['cagr']:.2f} exTR {100*M['L']['ex_tr']:+.2f} | median {100*f.cagr.median():.2f} exTR {100*f.ex_tr.median():+.2f} mdd {100*f.mdd.median():.1f} "
      f"| worst {100*f.cagr.min():.1f} best {100*f.cagr.max():.1f} | K4 {100*k4['cagr']:.2f} exTR {100*k4['ex_tr']:+.2f} mdd {100*k4['mdd']:.1f}")
print("researcher: L 21.3 exTR +11.54 | median 18.9 exTR +9.17 mdd -21.2 | worst 15.1 best 25.0 | K4 21.7 exTR +12.00 mdd -16.3")
# COVID window drawdown, pit_top150
R = pickle.load(open(os.path.join(HERE, "v_eq.pkl"), "rb"))
cv = {s: V.mdd(R["EQ"][("pit_top150", 0.002, s)].loc["2020-01-31":"2020-04-30"]) for s in [str(i) for i in range(1, 22)] + ["L"]}
print("pit_top150 COVID-window dd: L %.1f%%, worst day %.1f%% (offset %s)" % (100 * cv["L"], 100 * min(cv.values()), min(cv, key=cv.get)))
