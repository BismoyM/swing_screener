"""Pre-registration helper: regime indicator distributions (NO strategy outcomes are computed here)."""
import sys, os, warnings
import numpy as np
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
import kit

data = kit.load()
dl = kit.daily(data)
np.save("/tmp/r2rs_dailyC.npy", dl.C); np.save("/tmp/r2rs_NC.npy", dl.NC)
NC = dl.NC.astype(np.float64)
D = data.D
dates = data.dates
def sma_x(N):
    x = np.full(D, np.nan)
    for d in range(N, D):
        w = NC[d - N:d]
        if np.isfinite(w).all():
            x[d] = NC[d - 1] / w.mean() - 1
    return x
def tr(N):
    x = np.full(D, np.nan)
    for d in range(N + 1, D):
        x[d] = NC[d - 1] / NC[d - 1 - N] - 1
    return x
C = dl.C.astype(np.float64)
br = np.full(D, np.nan)
with warnings.catch_warnings():
    warnings.simplefilter("ignore")
    for d in range(50, D):
        w = C[d - 50:d]
        full = np.isfinite(w).all(0)
        liq = (np.asarray(data.med_to[d]) >= 50e5) & (np.asarray(data.pc[d]) > 100) & full
        if liq.sum() >= 50:
            br[d] = float((C[d - 1, liq] > w[:, liq].mean(0)).mean())
ind = {"SMA20": sma_x(20), "SMA50": sma_x(50), "SMA100": sma_x(100), "TR10": tr(10), "BR50": br - 0.5}
A = [i for i, x in enumerate(dates) if "2022-11-01" <= x <= "2024-10-31"]
B = [i for i, x in enumerate(dates) if "2024-11-01" <= x <= "2026-11-03"]
for k, x in ind.items():
    first = next(i for i in range(D) if np.isfinite(x[i]))
    print(f"{k:7s} first defined {dates[first]}  quantiles(A+B) 10/25/50/75/90:",
          np.round(np.nanpercentile(x[A + B], [10, 25, 50, 75, 90]), 4))
    for b in ([0, 0.005, 0.01, 0.02, 0.03] if k != "BR50" else [0, 0.05, 0.1, 0.15]):
        row = []
        for nm, P in (("A", A), ("B", B)):
            v = x[P]
            row.append(f"{nm}: up {int((v > b).sum()):3d} dn {int((v < -b).sum()):3d} neu {int(((v >= -b) & (v <= b)).sum()):3d} na {int(np.isnan(v).sum()):3d}")
        print(f"   band {b:<5}  " + " | ".join(row))
