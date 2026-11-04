"""robust6.py -- matched-drawdown static allocation vs the 21-offset BLENDED overlay books (timing luck removed).
static = w x blended 'none' book + (1-w) cash (0%), w re-set at each month-end, w chosen so maxDD (daily) matches."""
import os, pickle, sys
sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
import numpy as np
import pandas as pd
D = pickle.load(open(os.path.join(HERE, "grid_runs.pkl"), "rb"))
RUNS = D["runs"]

def blend_path(tag, uni, cost, ov, a, b):
    paths = []
    for off in range(21):
        run = RUNS[(tag, uni, cost, 0.0, off, ov)]
        mon = run["monthly"]
        pa, pb = pd.Period(a, "M"), pd.Period(b, "M")
        t = mon[(mon.index >= pa) & (mon.index <= pb)]
        rr = np.r_[int(mon.loc[pa - 1, "last_row"]), t.last_row.values.astype(int)]
        e = run["eq"][rr[0]:rr[-1] + 1]
        paths.append(e / e[0])
    return np.mean(paths, axis=0), rr - rr[0]

def st(p, rows):
    n = len(rows) - 1
    return p[rows[-1]] ** (12 / n) - 1, float((p / np.maximum.accumulate(p) - 1).min())

def static(pn, rows, w):
    out = [np.array([1.0])]; E = 1.0
    for k in range(len(rows) - 1):
        r0, r1 = rows[k], rows[k + 1]
        seg = E * ((1 - w) + w * pn[r0 + 1:r1 + 1] / pn[r0]); out.append(seg); E = seg[-1]
    return np.concatenate(out)

cells = [("yahoo", u, p, ab) for u in ("pit150", "pit100", "pit200") for p, ab in
         {"FULL": ("2010-02", "2026-10"), "IS": ("2010-02", "2018-12"), "OOS": ("2019-01", "2026-10")}.items()]
cells += [("fo", "fo_real", "REF", ("2021-02", "2026-10"))]
for tag, uni, per, (a, b) in cells:
    pn, rows = blend_path(tag, uni, 0.002, "none", a, b)
    cn, dn = st(pn, rows)
    line = f"{uni:7s} {per:4s} none {cn*100:5.1f}%/{dn*100:6.1f}% |"
    for ov in ("ma200", "ma100", "voltarget", "stop15"):
        po, _ = blend_path(tag, uni, 0.002, ov, a, b)
        co, do = st(po, rows)
        if do <= dn:
            w, cs = 1.0, cn
        else:
            lo, hi = 0.0, 1.0
            for _ in range(40):
                mid = (lo + hi) / 2
                if st(static(pn, rows, mid), rows)[1] < do: hi = mid
                else: lo = mid
            w = (lo + hi) / 2; cs = st(static(pn, rows, w), rows)[0]
        line += f" {ov} {co*100:5.1f}%/{do*100:6.1f}% vs static w={w:.2f} {cs*100:5.1f}% ({(co-cs)*100:+.1f}) |"
    print(line)
