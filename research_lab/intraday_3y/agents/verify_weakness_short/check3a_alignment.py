"""Check 3a: bar-label alignment between NIFTY and stock panels; entry-bar open vs decision close; circuits."""
import os, sys
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vcore as v
dt = v.data()
rng = np.random.default_rng(1)
days = rng.choice(v.period("DEV") + v.period("HOLDOUT") + v.period("SEEN"), 120, replace=False)
nr_all, sr_all = [], []
for d in days:
    C = np.asarray(dt.C[d], float)            # (75, S)
    NC = np.asarray(dt.NC[d], float)
    with np.errstate(all="ignore"):
        sr = np.nanmedian(C[1:] / C[:-1] - 1, axis=1)
        nr = NC[1:] / NC[:-1] - 1
    nr_all.append(nr); sr_all.append(sr)
nr = np.concatenate(nr_all); sr = np.concatenate(sr_all)
for lag in (-2, -1, 0, 1, 2):
    if lag >= 0:
        a, b = nr[lag:], sr[:len(sr) - lag]
    else:
        a, b = nr[:lag], sr[-lag:]
    ok = np.isfinite(a) & np.isfinite(b)
    print(f"corr(NIFTY ret[t+{lag}], median stock ret[t]) = {np.corrcoef(a[ok], b[ok])[0,1]:.3f}")
# slot occupancy: start-labelled bars => slot 0 (09:15) and slot 74 (15:25) populated
occ = [np.isfinite(np.asarray(dt.C[d, j], float)).mean() for j in (0, 1, 73, 74)]
print("share of symbols with a bar in slots 0,1,73,74 (sample day):", [round(x, 3) for x in occ])
print("NIFTY slots populated, sample day:", int(np.isfinite(np.asarray(dt.NC[days[0]], float)).sum()))
# entry-bar open vs decision-bar close for the picks
tr = pd.read_csv(os.path.join(os.path.dirname(os.path.abspath(__file__)), "my_final_trades.csv"))
di = {x: i for i, x in enumerate(dt.dates)}; si = {x: i for i, x in enumerate(dt.syms)}
rows = []
for _, r in tr.iterrows():
    d, s = di[r["date"]], si[r["sym"]]
    c11, o12, h12, l12, c12 = (float(dt.C[d, 11, s]), float(dt.O[d, 12, s]), float(dt.H[d, 12, s]),
                               float(dt.L[d, 12, s]), float(dt.C[d, 12, s]))
    pc = float(dt.pc[d, s])
    lo_day = np.nanmin(np.asarray(dt.L[d, :12, s], float))
    rows.append(dict(period=r["period"], date=r["date"], sym=r["sym"], o12_vs_c11_bps=1e4 * (o12 / c11 - 1),
                     c12_vs_o12_bps=1e4 * (c12 / o12 - 1), ret_at_entry=o12 / pc - 1, reason=r["reason"],
                     exit_slot=r["exit_slot"], tgt_on_entry_bar=(r["reason"] == "target" and r["exit_slot"] == 12),
                     low_before_entry_vs_pc=lo_day / pc - 1, net=r["net_0.0003"]))
x = pd.DataFrame(rows)
print(x.groupby("period")[["o12_vs_c11_bps", "c12_vs_o12_bps"]].describe().round(1).T.to_string())
print("target exits ON the entry bar:", x.groupby("period")["tgt_on_entry_bar"].sum().to_dict(),
      "| total target exits:", tr[tr.reason == "target"].groupby("period").size().to_dict())
print("exit slot distribution of target exits (first 6 slots after entry):")
print(tr[tr.reason == "target"].groupby(["period", "exit_slot"]).size().unstack(0).head(8).fillna(0).astype(int).to_string())
# near circuit bands at entry (5/10/20% lower band) -- a short at the lower band cannot be filled
for band in (0.05, 0.10, 0.20):
    near = (x["ret_at_entry"] <= -band + 0.003) & (x["ret_at_entry"] >= -band - 0.003)
    print(f"entries within 0.3% of a -{int(band*100)}% band:", int(near.sum()), x[near][["date", "sym", "ret_at_entry"]].values.tolist()[:8])
print("ret since prior close at entry: min %.3f, 5th pct %.3f, median %.3f" % (x.ret_at_entry.min(), x.ret_at_entry.quantile(.05), x.ret_at_entry.median()))
x.to_csv(os.path.join(os.path.dirname(os.path.abspath(__file__)), "check3a_entrybar.csv"), index=False)
