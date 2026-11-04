"""data_checks2.py -- Yahoo raw OHLC consistency (open/close inside [low, high]) overall and on execution name-days."""
import os, sys, pickle
import numpy as np, pandas as pd
sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import vlib as V
Y = V.load_yahoo()
raw = Y["raw"]
idx = Y["close"].index
C, O, H, L = (raw[k].reindex(idx) for k in ("close", "open", "high", "low"))
ok = O.notna() & C.notna() & H.notna() & L.notna()
o_out = ((O > H * (1 + 1e-6)) | (O < L * (1 - 1e-6))) & ok
c_out = ((C > H * (1 + 1e-6)) | (C < L * (1 - 1e-6))) & ok
yr = idx.year
print("raw opens outside [low,high] % by year:", (100 * o_out.groupby(yr).sum().sum(axis=1) / ok.groupby(yr).sum().sum(axis=1)).round(3).to_dict())
print("raw closes outside [low,high] % by year:", (100 * c_out.groupby(yr).sum().sum(axis=1) / ok.groupby(yr).sum().sum(axis=1)).round(3).to_dict())
dist = pd.concat([(O / H - 1).where(o_out & (O > H)).stack(), (1 - O / L).where(o_out & (O < L)).stack()])
print("distance outside (relative) quantiles:", dist.quantile([0.5, 0.9, 0.99]).round(5).to_dict(), "n>1%", int((dist > 0.01).sum()))
R = pickle.load(open(os.path.join(HERE, "v_eq.pkl"), "rb"))
rows = []
for (u, c, s), log in R["FL"].items():
    if not u.startswith("pit"):
        continue
    prev = set()
    for d, x, names in log:
        cur = set(names)
        for nm in cur ^ prev:
            rows.append((u, s, idx[x], nm, "BUY" if nm in cur else "SELL"))
        prev = cur
ex = pd.DataFrame(rows, columns=["u", "sched", "date", "sym", "side"])
exu = ex.drop_duplicates(["date", "sym"])
o = np.array([O.at[d, s] for d, s in zip(exu.date, exu.sym)])
h = np.array([H.at[d, s] for d, s in zip(exu.date, exu.sym)])
l = np.array([L.at[d, s] for d, s in zip(exu.date, exu.sym)])
okk = np.isfinite(o) & np.isfinite(h) & np.isfinite(l)
outside = okk & ((o > h * (1 + 1e-6)) | (o < l * (1 - 1e-6)))
print("PIT entry/exit name-days (all universes, 22 schedules):", len(exu), "| outside [low,high]:", int(outside.sum()))
dd = np.where(o > h, o / h - 1, 1 - o / l)[outside]
if outside.any():
    print("   distance: median %.4f%%, max %.3f%%" % (100 * np.median(dd), 100 * dd.max()))
