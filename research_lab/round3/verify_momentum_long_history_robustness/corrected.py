"""corrected.py -- corrected metric blocks (exact live rule, month-end, independent engine) on the bias-reduced
point-in-time top-150 universe, in the claim's field definitions; symmetric best-months test; final table."""
import os
import sys
import pickle
import json

import numpy as np
import pandas as pd

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import eng  # noqa: E402

A = pickle.load(open(os.path.join(HERE, "analysis_out.pkl"), "rb"))
TRI = 0.013
CAP = 200_000.0


def block(mon, a, b, dly=None):
    t = mon[(mon.index >= a) & (mon.index <= b)]
    r = t.ret
    y = t.copy()
    y["year"] = y.index.str[:4]
    yr = y.groupby("year").ret.apply(lambda s: (1 + s).prod() - 1)
    end_vals = (CAP * (1 + yr)).round(-2)
    out = dict(trades=int(t.picks.sum()), win=round(100 * t.winners.sum() / t.picks.sum(), 1),
               net=float((end_vals - CAP).sum()), return_pct=round(100 * eng.cagr_m(r), 1),
               max_dd=round(100 * eng.maxdd(r), 1), months_pos_pct=round(100 * float((r > 0).mean()), 1),
               pf=round(float(r[r > 0].sum() / -r[r < 0].sum()), 2), worst_month=round(100 * float(r.min()), 1))
    if dly is not None:
        dd = dly[(dly.index >= t.start.iloc[0]) & (dly.index <= t.end.iloc[-1])]
        dd = dd / dd.iloc[0]
        out["max_dd_daily"] = round(100 * float((dd / dd.cummax() - 1).min()), 1)
    return out


res = {}
for u in ("fo", "pit100", "pit150", "pit200", "fo&pit150"):
    mon = A["mon"][u]
    res[u] = dict(oos=block(mon, "2010-01", "2020-12", A["dly"][u]), ins=block(mon, "2021-01", "2026-10", A["dly"][u]))
    print(u, "OOS", res[u]["oos"])
    print(u, "INS", res[u]["ins"])

# symmetric best-months test: drop the k best strategy months from BOTH strategy and NIFTY TRI
print("\nsymmetric: drop the k best strategy months from both series (OOS), CAGR rule vs TRI")
for u in ("fo", "pit100", "pit150", "pit200", "fo&pit150"):
    t = A["mon"][u]
    t = t[(t.index >= "2010-01") & (t.index <= "2020-12")]
    b = t.nifty + TRI / 12
    line = [f"{u:9}"]
    for k in (0, 1, 3, 5):
        keep = t.ret.sort_values(ascending=False).index[k:]
        rr, bb = t.ret[keep], b[keep]
        line.append(f"k={k}: {eng.cagr_m(rr):.1%} vs {eng.cagr_m(bb):.1%} ({eng.cagr_m(rr) - eng.cagr_m(bb):+.1%})")
    # drop the k best EXCESS months
    ex = (t.ret - b).sort_values(ascending=False)
    for k in (3,):
        keep = ex.index[k:]
        line.append(f"| drop 3 best excess months: {eng.cagr_m(t.ret[keep]) - eng.cagr_m(b[keep]):+.1%}")
    print("  " + "  ".join(line))

# corrected yearly rows (pit150) with notes
YT = A["YT"]
rows = []
for _, r in YT[YT.universe == "pit150"].iterrows():
    fo_r = YT[(YT.universe == "fo") & (YT.year == r.year)].iloc[0]
    p100 = YT[(YT.universe == "pit100") & (YT.year == r.year)].iloc[0]
    p200 = YT[(YT.universe == "pit200") & (YT.year == r.year)].iloc[0]
    ev = round(CAP * (1 + r.ret), -2)
    note = (f"PIT top-150 live rule; {r.invested}/{r.months} months invested; ret {r.ret:+.1%} vs NIFTY TRI {r.nifty_tri:+.1%}"
            f" (excess {r.ret - r.nifty_tri:+.1%}); static fo {fo_r.ret:+.0%}, PIT100 {p100.ret:+.0%}, PIT200 {p200.ret:+.0%}")
    rows.append(dict(year=r.year, trades=int(r.picks), win=round(100 * r.win, 1), net=float(ev - CAP),
                     end_value_on_2L=float(ev), note=note))
print()
for x in rows:
    print(x)
json.dump(dict(blocks=res, yearly_pit150=rows), open(os.path.join(HERE, "corrected.json"), "w"), indent=1)
