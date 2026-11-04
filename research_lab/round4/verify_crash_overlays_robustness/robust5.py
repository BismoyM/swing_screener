"""robust5.py -- timing-diversified view: an equal-capital blend of the 21 rebalance-offset books (no cross-rebalancing,
all normalised to 1 at the period start) for each overlay. Removes calendar luck from both the cost and the drawdown.
Also NW t of the blended monthly gap. Reads grid_runs.pkl only."""
import os
import pickle
import sys

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

D = pickle.load(open(os.path.join(HERE, "grid_runs.pkl"), "rb"))
RUNS = D["runs"]
OVS = ["none", "ma200", "ma100", "sma10m", "absmom", "breadth", "voltarget", "stop15"]


def nw_t(x, lags=3):
    x = np.asarray(x, float)
    n = len(x)
    e = x - x.mean()
    s = (e @ e) / n
    for L in range(1, lags + 1):
        s += 2 * (1 - L / (lags + 1)) * (e[L:] @ e[:-L]) / n
    se = np.sqrt(s / n)
    return x.mean() / se if se > 0 else np.nan


def blend(tag, uni, cost, ov, a, b, cash=0.0):
    paths, rows = [], None
    for off in range(21):
        run = RUNS[(tag, uni, cost, cash, off, ov)]
        mon = run["monthly"]
        pa, pb = pd.Period(a, "M"), pd.Period(b, "M")
        t = mon[(mon.index >= pa) & (mon.index <= pb)]
        rr = np.r_[int(mon.loc[pa - 1, "last_row"]), t.last_row.values.astype(int)]
        rows = rr
        e = run["eq"][rr[0]:rr[-1] + 1]
        paths.append(e / e[0])
    p = np.mean(paths, axis=0)
    me = p[rows - rows[0]]
    n = len(rows) - 1
    mret = me[1:] / me[:-1] - 1
    return dict(cagr=(me[-1]) ** (12 / n) - 1, dd=float((p / np.maximum.accumulate(p) - 1).min()), mret=mret)


cells = [("yahoo", u, p, ab) for u in ("pit150", "pit100", "pit200") for p, ab in
         {"FULL": ("2010-02", "2026-10"), "IS": ("2010-02", "2018-12"), "OOS": ("2019-01", "2026-10"),
          "P1": ("2010-02", "2014-12"), "P2": ("2015-01", "2019-12"), "P3": ("2020-01", "2026-10")}.items()]
cells += [("fo", "fo_real", "REF", ("2021-02", "2026-10"))]
rows = []
for cost in (0.002, 0.004):
    for tag, uni, per, (a, b) in cells:
        bn = blend(tag, uni, cost, "none", a, b)
        for ov in OVS:
            bo = bn if ov == "none" else blend(tag, uni, cost, ov, a, b)
            d = bo["mret"] - bn["mret"]
            rows.append(dict(cost=cost, uni=uni, per=per, ov=ov, cagr=bo["cagr"] * 100, dd=bo["dd"] * 100,
                             gap_cagr=(bo["cagr"] - bn["cagr"]) * 100, gap_dd=(bo["dd"] - bn["dd"]) * 100,
                             score=bo["cagr"] / abs(bo["dd"]), nw_t_gap=nw_t(d) if ov != "none" else np.nan))
B = pd.DataFrame(rows)
B.to_csv(os.path.join(HERE, "robust_blend21.csv"), index=False, float_format="%.4f")
pd.set_option("display.width", 250)
pd.set_option("display.max_rows", 500)
print("21-offset blended books (timing luck averaged out), cost 0.20%/side: CAGR / maxDD daily / gap vs none / NW t of gap")
for uni in ("pit150", "pit100", "pit200", "fo_real"):
    g = B[(B.cost == 0.002) & (B.uni == uni)]
    print(f"\n{uni}")
    print(g.pivot_table(index="ov", columns="per", values=["cagr", "dd"]).round(1).loc[OVS].to_string())
    print(g.pivot_table(index="ov", columns="per", values=["gap_cagr", "gap_dd", "nw_t_gap"]).round(2).loc[OVS[1:]].to_string())
print("\ncost 0.40%/side, FULL / OOS / REF only:")
g = B[(B.cost == 0.004) & B.per.isin(["FULL", "OOS", "REF"])]
print(g.pivot_table(index=["uni", "ov"], columns="per", values=["gap_cagr", "gap_dd", "nw_t_gap"]).round(2).to_string())
