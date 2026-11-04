"""
tails.py -- (4) tail risk the sample may not contain, (5) naive-entry baselines, plus sample-size arithmetic.
Uses analysis_out.pkl (independent engine runs) and the cleaned Yahoo panel.
"""
import os
import sys
import pickle
from math import log, sqrt

import numpy as np
import pandas as pd

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import eng  # noqa: E402

A = pickle.load(open(os.path.join(HERE, "analysis_out.pkl"), "rb"))
Y = eng.load(clean=True)
P = eng.Panel(Y["close"], Y["nifty"])
nif = P.nifty
nret = nif.pct_change(fill_method=None)

print("=== (4a) daily betas of the invested book vs NIFTY, 2010-02..2020-12")
for u in ("fo", "pit100", "pit150", "pit200"):
    d = A["dly"][u]
    r = d.pct_change(fill_method=None)
    mon = A["mon"][u]
    # invested flag per day: day belongs to a holding period with picks>0
    inv = pd.Series(False, index=d.index)
    for _, row in mon.iterrows():
        if row.picks > 0:
            inv[(inv.index > row.start) & (inv.index <= row.end)] = True
    j = pd.DataFrame({"b": r, "n": nret.reindex(d.index), "inv": inv}).dropna()
    j = j[(j.index >= "2010-02-01") & (j.index <= "2020-12-31") & j.inv]
    beta = np.polyfit(j.n, j.b, 1)[0]
    dn = j[j.n < 0]
    bdn = np.polyfit(dn.n, dn.b, 1)[0]
    big = j[j.n < -0.03]
    print(f"  {u:7} invested days {len(j)}  beta {beta:.2f}  downside beta {bdn:.2f}  NIFTY<-3% days {len(big)}: "
          f"avg NIFTY {big.n.mean():+.2%} book {big.b.mean():+.2%} (ratio {big.b.mean() / big.n.mean():.2f})"
          f"  worst book day {j.b.min():+.2%} on {j.b.idxmin().date()}")
    # monthly: invested months with NIFTY down >3%
    t = mon[(mon.index >= "2010-01") & (mon.index <= "2020-12") & (mon.picks > 0)]
    dm = t[t.nifty < -0.03]
    if len(dm) > 2:
        b_m = np.polyfit(dm.nifty, dm.ret, 1)
        print(f"          invested months with NIFTY < -3%: {len(dm)}  avg NIFTY {dm.nifty.mean():+.1%} book {dm.ret.mean():+.1%}"
              f"  -> implied book loss in a NIFTY -16% month (Jan-2008 analogue, rule fully invested): "
              f"{np.polyval(b_m, -0.16):+.1%} (OLS on down months), {beta * -0.16:+.1%} (daily beta)")

print("\n=== (4b) election day 2024-06-04 and other single-day shocks (book, fo list, IS period)")
for u in ("fo", "pit150"):
    d = A["dly"][u]
    r = d.pct_change(fill_method=None)
    for day in ("2024-06-04", "2020-03-23", "2016-11-09", "2015-08-24", "2018-10-04", "2022-03-07"):
        ts = pd.Timestamp(day)
        if ts in r.index:
            print(f"  {u:7} {day}: book {r.loc[ts]:+.2%}  NIFTY {nret.loc[ts]:+.2%}")

print("\n=== (4c) worst momentum-minus-universe months (ranking 'crash' risk), OOS")
for u in ("fo", "pit150"):
    mon = A["mon"][u]
    t = mon[(mon.index >= "2010-01") & (mon.index <= "2020-12") & (mon.picks > 0)].copy()
    t["spread"] = t.gross - t.ew
    w = t.nsmallest(5, "spread")[["gross", "ew", "spread", "nifty"]]
    print(f"  {u}:\n" + w.round(3).to_string())

print("\n=== (4d) sample-size arithmetic for the edge vs NIFTY TRI (OOS 2010-02..2020-12)")
ST = A["ST"]
for u in ("fo", "pit100", "pit150", "pit200", "fo&pit150"):
    s = ST[(ST.universe == u) & (ST.period == "OOS")].iloc[0]
    se = s.te_ann / sqrt(131 / 12)
    yrs_needed = (2 * s.te_ann / s.ex_tri_cagr) ** 2 if s.ex_tri_cagr > 0 else np.inf
    print(f"  {u:9} excess {s.ex_tri_cagr:+.1%}/yr  tracking error {s.te_ann:.1%}/yr  s.e. of mean excess ~{se:.1%}/yr"
          f"  -> years of data for t=2 at this excess: {yrs_needed:.0f}")

print("\n=== (4e) break-even dead-name count: number of 'one slot (10%) loses 40% in a month' events in 2010-20 that"
      " would bring the strategy down to NIFTY TRI")
for u in ("pit100", "pit150", "pit200", "fo&pit150", "fo"):
    s = ST[(ST.universe == u) & (ST.period == "OOS")].iloc[0]
    yrs = 131 / 12
    ratio = ((1 + s.cagr) / (1 + s.nifty_tri)) ** yrs
    n = log(ratio) / -log(1 - 0.1 * 0.4)
    print(f"  {u:9} CAGR {s.cagr:.1%} vs TRI {s.nifty_tri:.1%}: wealth ratio {ratio:.2f} -> {n:.0f} events")

print("\n=== (5b) naive entries with the same monthly exits, same 200-dma filter and same costs (OOS)")
# naive A: 10 most liquid eligible names each month; naive B: 10 random eligible (median of 300 draws);
# naive C: the 10 LOWEST-momentum eligible names (contrarian)
LR = eng.liquidity_rank(Y)
for uname, uni in (("fo", set(Y["fo"])), ("pit150", eng.top_liquid(LR, 150))):
    mon = A["mon"][uname]
    t = mon[(mon.index >= "2010-01") & (mon.index <= "2020-12")]
    res = {"rule": [], "liq10": [], "low10": []}
    wins = {"rule": [0, 0], "liq10": [0, 0], "low10": [0, 0]}
    for m, row in t.iterrows():
        if row.picks == 0:
            for k in res:
                res[k].append(0.0)
            continue
        d, nd = row.start, row.end
        loc = P.idx.get_loc(d)
        mm = P.mom(loc, 252, 0, 0.95)
        if callable(uni):
            mm = mm[mm.index.isin(uni(d))]
        else:
            mm = mm[mm.index.isin(uni)]
        r_all = (P.val.loc[nd, mm.index] / P.val.loc[d, mm.index] - 1)
        lq = LR.loc[d, mm.index].sort_values().index[:10]
        lo = mm.sort_values().index[:10]
        for k, names in (("liq10", lq), ("low10", lo)):
            rr = r_all[names]
            res[k].append(float(rr.mean()) - row.cost)       # same cost as the rule that month
            wins[k][0] += int((rr > 0).sum())
            wins[k][1] += len(rr)
        res["rule"].append(row.ret)
        wins["rule"][0] += int(row.winners)
        wins["rule"][1] += int(row.picks)
    for k, v in res.items():
        print(f"  {uname:7} {k:6} CAGR {eng.cagr_m(v):6.1%}  stock-month win {wins[k][0] / max(wins[k][1], 1):.3f}"
              f"  months positive {np.mean(np.array(v) > 0):.3f}")
    inv = t[t.picks > 0]
    print(f"  {uname:7} NIFTY itself in the same invested months: positive {np.mean(inv.nifty > 0):.3f}")
