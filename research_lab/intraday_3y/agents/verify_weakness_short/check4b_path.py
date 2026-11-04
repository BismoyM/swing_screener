"""Check 4b: average SHORT return path of the picks from the 10:15 open (no stop/target), by period."""
import os, sys
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vcore as v, kit
HERE = os.path.dirname(os.path.abspath(__file__))
dt = v.data()
tr = pd.read_csv(os.path.join(HERE, "my_final_trades.csv"))
di = {x: i for i, x in enumerate(dt.dates)}; si = {x: i for i, x in enumerate(dt.syms)}
marks = [12, 13, 14, 15, 17, 20, 23, 26, 32, 38, 50, 62, 71]
out = {}
for p in ("DEV", "HOLDOUT", "SEEN"):
    t = tr[tr.period == p]
    M = []
    for _, r in t.iterrows():
        d, s = di[r["date"]], si[r["sym"]]
        e = float(dt.O[d, 12, s])
        C = np.asarray(dt.C[d, :, s], float)
        C = pd.Series(C).ffill().values
        M.append([-1e4 * (C[j] / e - 1) for j in marks])
    M = np.array(M)
    out[p] = M.mean(0)
    se = M.std(0, ddof=1) / np.sqrt(len(M))
    print(p, "n=%d" % len(M))
    print("   close of slot:", " ".join(f"{j:>6d}" for j in marks))
    print("   hhmm        :", " ".join(f"{(555 + 5 * (j + 1)) // 60:02d}{(555 + 5 * (j + 1)) % 60:02d}".rjust(6) for j in marks))
    print("   mean bps    :", " ".join(f"{x:6.1f}" for x in M.mean(0)))
    print("   t-stat      :", " ".join(f"{x:6.2f}" for x in M.mean(0) / se))
# yearly (Nov-Oct) what Rs2L becomes, short rule only
tr["fy"] = tr["date"].apply(lambda x: (int(x[:4]) + (1 if x[5:7] >= "11" else 0)))
print("\nNov-Oct years (label = ending year):")
for fy, g in tr.groupby("fy"):
    print(fy, "n=%d net=%.0f  Rs2L -> %.0f" % (len(g), g["net_0.0003"].sum(), 200000 + g["net_0.0003"].sum()))
# DEV Adani episode
a = tr[(tr.date >= "2023-01-24") & (tr.date <= "2023-03-31")]
print("\nJan-Mar 2023 trades:", len(a), "net %.0f" % a["net_0.0003"].sum(), "| Adani-group names:",
      a[a.sym.str.startswith("ADANI") | a.sym.isin(["AWL", "ACC", "AMBUJACEM", "NDTV"])][["date", "sym", "net_0.0003"]].values.tolist())
