"""robust3.py -- (1) is the 200-day filter better than simply holding less of the 'none' book (the study's own advice)?
static allocation w of the 'none' book + (1-w) cash, re-set at every month-end, w chosen to MATCH the overlay's
max drawdown (daily marks) on the same rebalance offset; compare CAGR.  (2) Newey-West t of every overlay's monthly
gap vs none.  (3) liquid-fund cash 6% across offsets.  Reads grid_runs.pkl; no new strategy simulations."""
import os
import pickle
import sys

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

sys.path.insert(0, "/root/Bismoy_new/bismoy/swing_screener/research_lab/round3/verify_momentum_long_history_robustness")
D = pickle.load(open(os.path.join(HERE, "grid_runs.pkl"), "rb"))
RUNS = D["runs"]
OVS = ["none", "ma200", "ma100", "sma10m", "absmom", "breadth", "voltarget", "stop15"]
pd.set_option("display.width", 250)
pd.set_option("display.max_rows", 500)


def nw_t(x, lags=3):
    x = np.asarray(x, float)
    n = len(x)
    e = x - x.mean()
    s = (e @ e) / n
    for L in range(1, lags + 1):
        s += 2 * (1 - L / (lags + 1)) * (e[L:] @ e[:-L]) / n
    se = np.sqrt(s / n)
    return x.mean() / se if se > 0 else np.nan


def slice_rows(run, a, b):
    mon = run["monthly"]
    pa, pb = pd.Period(a, "M"), pd.Period(b, "M")
    t = mon[(mon.index >= pa) & (mon.index <= pb)]
    rows = np.r_[int(mon.loc[pa - 1, "last_row"]), t.last_row.values.astype(int)]
    return rows


def static_path(eq_none, rows, w, cash_rate=0.0, days=None):
    """monthly-reset static mix: during each month equity = E_m * (1 - w + w * eq_t/eq_m) (+cash accrual)."""
    out = [np.array([1.0])]
    E = 1.0
    for k in range(len(rows) - 1):
        r0, r1 = rows[k], rows[k + 1]
        rel = eq_none[r0 + 1:r1 + 1] / eq_none[r0]
        if cash_rate > 0:
            g = (1 + cash_rate) ** ((days[r0 + 1:r1 + 1] - days[r0]) / 365.0)
        else:
            g = 1.0
        seg = E * ((1 - w) * g + w * rel)
        out.append(seg)
        E = seg[-1]
    return np.concatenate(out)


def stats_path(p, rows):
    me = p[np.r_[0, np.cumsum(np.diff(rows))]]
    n = len(rows) - 1
    cagr = (me[-1] / me[0]) ** (12 / n) - 1
    dd = float((p / np.maximum.accumulate(p) - 1).min())
    return cagr, dd


def match_w(eq_none, rows, target_dd, cash_rate=0.0, days=None):
    lo, hi = 0.0, 1.0
    for _ in range(40):
        mid = (lo + hi) / 2
        _, dd = stats_path(static_path(eq_none, rows, mid, cash_rate, days), rows)
        if dd < target_dd:
            hi = mid
        else:
            lo = mid
    w = (lo + hi) / 2
    c, dd = stats_path(static_path(eq_none, rows, w, cash_rate, days), rows)
    return w, c, dd


idx = D["meta"]["idx_yahoo"]
days_y = np.asarray((idx - idx[0]).days, dtype=float)
idxf = D["meta"]["idx_fo"]
days_f = np.asarray((idxf - idxf[0]).days, dtype=float)

print("=== (1) OVERLAY vs STATIC ALLOCATION OF THE 'none' BOOK WITH THE SAME MAX DRAWDOWN (cash 0%) ===")
print("gap = CAGR(overlay) - CAGR(static mix with equal maxDD); >0 means the overlay beats simply holding less")
rows_out = []
cells = [("yahoo", u, p, ab) for u in ("pit150", "pit100", "pit200") for p, ab in
         {"FULL": ("2010-02", "2026-10"), "IS": ("2010-02", "2018-12"), "OOS": ("2019-01", "2026-10")}.items()]
cells += [("fo", "fo_real", "REF", ("2021-02", "2026-10"))]
for tag, uni, per, (a, b) in cells:
    days = days_y if tag == "yahoo" else days_f
    for off in range(21):
        rn = RUNS[(tag, uni, 0.002, 0.0, off, "none")]
        rows = slice_rows(rn, a, b)
        eqn = rn["eq"]
        cn, ddn = stats_path(eqn[rows[0]:rows[-1] + 1] / eqn[rows[0]], rows - rows[0])
        for ov in ("ma200", "ma100", "voltarget", "stop15"):
            ro = RUNS[(tag, uni, 0.002, 0.0, off, ov)]
            eqo = ro["eq"]
            co, ddo = stats_path(eqo[rows[0]:rows[-1] + 1] / eqo[rows[0]], rows - rows[0])
            if ddo <= ddn:      # overlay not shallower: compare with w=1 (none itself)
                w, cs, dds = 1.0, cn, ddn
            else:
                w, cs, dds = match_w(eqn, rows, ddo)
            rows_out.append(dict(tag=tag, uni=uni, per=per, off=off, ov=ov, cagr_none=cn, dd_none=ddn, cagr_ov=co, dd_ov=ddo,
                                 w_static=w, cagr_static=cs, gap_vs_static=co - cs))
S = pd.DataFrame(rows_out)
S.to_csv(os.path.join(HERE, "robust_static_frontier.csv"), index=False, float_format="%.5f")
for (tag, uni, per), g in S.groupby(["tag", "uni", "per"], sort=False):
    print(f"\n{uni} {per}")
    for ov in ("ma200", "ma100", "voltarget", "stop15"):
        h = g[g.ov == ov]
        h0 = h[h.off == 0].iloc[0]
        print(f"  {ov:9s} month-end: overlay {h0.cagr_ov*100:5.1f}%/{h0.dd_ov*100:6.1f}%  static w={h0.w_static:.2f} "
              f"{h0.cagr_static*100:5.1f}%  gap {h0.gap_vs_static*100:+5.1f} | 21 offsets: gap median {h.gap_vs_static.median()*100:+5.1f} "
              f"[{h.gap_vs_static.min()*100:+5.1f}..{h.gap_vs_static.max()*100:+5.1f}]  overlay beats static on {(h.gap_vs_static > 0).mean():.0%}"
              f"  median w {h.w_static.median():.2f}")

# ------------------------------------------------------------------------------------------------ (2) NW t
print("\n=== (2) NEWEY-WEST t (3 lags) of the monthly return gap overlay - none (month-end, 0.20%) ===")
PER = {"FULL": ("2010-02", "2026-10"), "IS": ("2010-02", "2018-12"), "OOS": ("2019-01", "2026-10"),
       "P1": ("2010-02", "2014-12"), "P2": ("2015-01", "2019-12"), "P3": ("2020-01", "2026-10")}
trow = []
for uni in ("pit150", "pit100", "pit200"):
    for per, (a, b) in PER.items():
        mn = RUNS[("yahoo", uni, 0.002, 0.0, 0, "none")]["monthly"].ret.loc[a:b].astype(float)
        for ov in OVS[1:]:
            mo = RUNS[("yahoo", uni, 0.002, 0.0, 0, ov)]["monthly"].ret.loc[a:b].astype(float)
            d = (mo - mn).values
            trow.append(dict(uni=uni, per=per, ov=ov, gap_x12=d.mean() * 1200, nw_t=nw_t(d)))
for ov in OVS[1:]:
    a, b = "2021-02", "2026-10"
    mn = RUNS[("fo", "fo_real", 0.002, 0.0, 0, "none")]["monthly"].ret.loc[a:b].astype(float)
    mo = RUNS[("fo", "fo_real", 0.002, 0.0, 0, ov)]["monthly"].ret.loc[a:b].astype(float)
    d = (mo - mn).values
    trow.append(dict(uni="fo_real", per="REF", ov=ov, gap_x12=d.mean() * 1200, nw_t=nw_t(d)))
TT = pd.DataFrame(trow)
TT.to_csv(os.path.join(HERE, "robust_nwt.csv"), index=False, float_format="%.4f")
print(TT.pivot_table(index=["uni", "ov"], columns="per", values="nw_t").round(2).to_string())
print("\nmean gap x12 (pts/yr):")
print(TT.pivot_table(index=["uni", "ov"], columns="per", values="gap_x12").round(2).to_string())

# NW t across offsets for ma200 FULL (distribution)
print("\nnone - ma200 FULL 2010-26, NW t across 21 offsets (top-150 / 100 / 200):")
for uni in ("pit150", "pit100", "pit200"):
    ts = []
    for off in range(21):
        mn = RUNS[("yahoo", uni, 0.002, 0.0, off, "none")]["monthly"].ret.loc["2010-02":"2026-10"].astype(float)
        mo = RUNS[("yahoo", uni, 0.002, 0.0, off, "ma200")]["monthly"].ret.loc["2010-02":"2026-10"].astype(float)
        ts.append(nw_t((mn - mo).values))
    ts = np.array(ts)
    print(f"  {uni}: month-end {ts[0]:.2f}  median {np.median(ts):.2f}  [{ts.min():.2f}..{ts.max():.2f}]  share > 1.96: {(ts > 1.96).mean():.0%}")

# ------------------------------------------------------------------------------------------------ (3) cash 6%
print("\n=== (3) idle cash at 6%/yr, top-150, 0.20%: ma200 gain vs cash 0%, OOS and FULL, across offsets ===")
for per, (a, b) in {"OOS": ("2019-01", "2026-10"), "FULL": ("2010-02", "2026-10")}.items():
    g0, g6, p0, p6, gn = [], [], [], [], []
    for off in range(21):
        r0 = RUNS[("yahoo", "pit150", 0.002, 0.0, off, "ma200")]["monthly"].ret.loc[a:b].astype(float)
        r6 = RUNS[("yahoo", "pit150", 0.002, 0.06, off, "ma200")]["monthly"].ret.loc[a:b].astype(float)
        n6 = RUNS[("yahoo", "pit150", 0.002, 0.06, off, "none")]["monthly"].ret.loc[a:b].astype(float)
        c = lambda r: float(np.prod(1 + r.values) ** (12 / len(r)) - 1)  # noqa: E731
        g0.append(c(r0))
        g6.append(c(r6))
        gn.append(c(n6))
        p0.append(float((r0 > 0).mean()))
        p6.append(float((r6 > 0).mean()))
    g0, g6, gn = np.array(g0), np.array(g6), np.array(gn)
    print(f"  {per}: month-end ma200 {g0[0]*100:.1f}% -> {g6[0]*100:.1f}% (+{(g6[0]-g0[0])*100:.1f}); median gain "
          f"+{np.median(g6-g0)*100:.1f} pts; with cash 6% none - ma200 median {np.median(gn-g6)*100:.1f} pts "
          f"[{(gn-g6).min()*100:.1f}..{(gn-g6).max()*100:.1f}]; pos months month-end {p0[0]:.0%} -> {p6[0]:.0%}")
