"""robust4.py -- NW t of (none - ma200) across the 21 rebalance offsets for every sample/universe/cost, a sanity
check of the static-mix arithmetic, and where month-end ranks among the 21 offsets. Reads grid_runs.pkl only."""
import os
import pickle
import sys

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

D = pickle.load(open(os.path.join(HERE, "grid_runs.pkl"), "rb"))
RUNS = D["runs"]


def nw_t(x, lags=3):
    x = np.asarray(x, float)
    n = len(x)
    e = x - x.mean()
    s = (e @ e) / n
    for L in range(1, lags + 1):
        s += 2 * (1 - L / (lags + 1)) * (e[L:] @ e[:-L]) / n
    se = np.sqrt(s / n)
    return x.mean() / se if se > 0 else np.nan


cells = [("yahoo", u, p, ab) for u in ("pit150", "pit100", "pit200") for p, ab in
         {"FULL": ("2010-02", "2026-10"), "IS": ("2010-02", "2018-12"), "OOS": ("2019-01", "2026-10"),
          "P1": ("2010-02", "2014-12"), "P2": ("2015-01", "2019-12"), "P3": ("2020-01", "2026-10")}.items()]
cells += [("fo", "fo_real", "REF", ("2021-02", "2026-10"))]
print("NW t (3 lags) of the monthly gap none - X across 21 rebalance offsets: month-end | median [min..max] | share t>1.96"
      " | month-end rank of the CAGR gap (1 = smallest cost of 21)")
rows = []
for cost in (0.002, 0.004):
    for tag, uni, per, (a, b) in cells:
        for ov in ("ma200", "voltarget", "absmom", "stop15", "ma100"):
            ts, gaps = [], []
            for off in range(21):
                mn = RUNS[(tag, uni, cost, 0.0, off, "none")]["monthly"].ret.loc[a:b].astype(float)
                mo = RUNS[(tag, uni, cost, 0.0, off, ov)]["monthly"].ret.loc[a:b].astype(float)
                ts.append(nw_t((mn - mo).values))
                c = lambda r: float(np.prod(1 + r.values) ** (12 / len(r)) - 1)  # noqa: E731
                gaps.append(c(mo) - c(mn))
            ts, gaps = np.array(ts), np.array(gaps)
            rank = int((gaps > gaps[0]).sum()) + 1
            rows.append(dict(cost=cost, uni=uni, per=per, ov=ov, t_me=ts[0], t_med=np.median(ts), t_min=ts.min(),
                             t_max=ts.max(), sh_sig=(ts > 1.96).mean(), gap_me=gaps[0] * 100, gap_med=np.median(gaps) * 100,
                             me_rank=rank))
R = pd.DataFrame(rows)
R.to_csv(os.path.join(HERE, "robust_nwt_offsets.csv"), index=False, float_format="%.4f")
pd.set_option("display.width", 250)
pd.set_option("display.max_rows", 500)
print(R[R.ov == "ma200"].round(2).to_string(index=False))
print("\nother overlays, cost 0.20%, FULL/OOS/REF only:")
print(R[(R.ov != "ma200") & (R.cost == 0.002) & R.per.isin(["FULL", "OOS", "REF"])].round(2).to_string(index=False))

# sanity: static mix with w=1 equals 'none'; w=0.74 CAGR vs plain monthly w*r compounding
run = RUNS[("yahoo", "pit150", 0.002, 0.0, 0, "none")]
r = run["monthly"].ret.loc["2010-02":"2026-10"].astype(float).values
for w in (1.0, 0.74):
    print(f"sanity static w={w}: CAGR from monthly w*r = {(np.prod(1 + w * r) ** (12 / len(r)) - 1) * 100:.2f}%")
