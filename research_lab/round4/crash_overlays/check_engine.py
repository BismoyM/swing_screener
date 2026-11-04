"""check_engine.py -- R5 part 1: my engine (fills at the signal close, live ma200, PIT top-150) vs the
robustness verifier's month-by-month pit150 series (analysis_out.pkl), IS months 2010-02..2018-12 only.
Also times one run. Writes check_engine.out (via shell redirect) only."""
import os
import pickle
import sys
import time

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import engine as E  # noqa: E402

t0 = time.time()
Y = E.load_yahoo(end="2018-12-31")
unis = E.pit_universes(Y, (150,))
M = E.Market(Y["close"], Y["open"], Y["nifty"], unis)
print(f"data rows {M.T} names {M.N} last {M.idx[-1].date()}  [{time.time() - t0:.1f}s]")
t1 = time.time()
res = E.simulate(M, "ma200", "pit150", fill="close")
print(f"one run {time.time() - t1:.2f}s")
A = pickle.load(open(os.path.join(E.VROB, "analysis_out.pkl"), "rb"))
ref = A["mon"]["pit150"]["ret"]
ref.index = pd.PeriodIndex(ref.index, freq="M")
mine = res["monthly"]["ret"]
j = pd.concat([mine.rename("mine"), ref.rename("ref")], axis=1).loc["2010-02":"2018-12"]
d = (j.mine - j.ref).abs()
print("months compared", len(j), "max |diff|", f"{d.max():.2e}", "mean |diff|", f"{d.mean():.2e}")
print("CAGR mine", round(float(np.prod(1 + j.mine) ** (12 / len(j)) - 1), 5), "ref",
      round(float(np.prod(1 + j.ref) ** (12 / len(j)) - 1), 5))
names_ref = A["mon"]["pit150"]["names"]
ex = res["execs"].set_index("month")
# verifier labels a holding period by the month it ENDS; my execution at the close of month m-1 -> label m-1
same = []
for lab, nm in names_ref.items():
    p = pd.Period(lab, "M")
    if not (pd.Period("2010-02", "M") <= p <= pd.Period("2018-12", "M")):
        continue
    sig_month = p - 1
    row = ex[ex.index == sig_month]
    mine_names = set(row.names.iloc[0].split(";")) if len(row) and row.names.iloc[0] else set()
    refs = set(nm.split(";")) if isinstance(nm, str) and nm else set()
    same.append(mine_names == refs)
print("identical name sets", f"{np.mean(same):.3f}", "of", len(same))
print(j[d > 1e-9].head(10))
