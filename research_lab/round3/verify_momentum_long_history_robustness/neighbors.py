"""
neighbors.py -- (2) one-step neighbours of every parameter of the live rule + 2x/3x costs, and rebalance-day
'timing luck' (the same rule run on the k-th last trading day of each month), on the static fo list and the
point-in-time liquidity universes. Independent engine eng.py. Writes neighbors.csv, timing_luck.csv.
"""
import os
import sys
import time

import numpy as np
import pandas as pd

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import eng  # noqa: E402

T0 = time.time()
TRI = 0.013
Y = eng.load(clean=True)
P = eng.Panel(Y["close"], Y["nifty"])
LR = eng.liquidity_rank(Y)
fo = set(Y["fo"])
UNIS = {"fo": Y["fo"], "pit100": eng.top_liquid(LR, 100), "pit150": eng.top_liquid(LR, 150),
        "pit200": eng.top_liquid(LR, 200),
        "fo&pit150": (lambda f: (lambda d: f(d) & fo))(eng.top_liquid(LR, 150))}

BASE = dict(lookback=252, skip=0, top=10, cost=0.002, ma=200, band=0.05, elig=0.95, regime=True)
VARS = [("base", {})]
for lb in (189, 231, 273, 315):
    VARS.append((f"lookback={lb}", dict(lookback=lb)))
VARS.append(("skip1m(12-1)", dict(skip=21, lookback=231)))
for k in (5, 8, 12, 15, 20):
    VARS.append((f"top={k}", dict(top=k)))
for m in (100, 150, 250):
    VARS.append((f"ma={m}", dict(ma=m)))
VARS.append(("no_regime", dict(regime=False)))
for b in (0.0, 0.10, 0.20):
    VARS.append((f"band={b}", dict(band=b)))
for e in (0.90, 0.99):
    VARS.append((f"elig={e}", dict(elig=e)))
for c in (0.004, 0.006):
    VARS.append((f"cost={c}", dict(cost=c)))


def per(mon, a, b):
    return mon[(mon.index >= a) & (mon.index <= b)]


def summarize(mon, label, uname):
    out = dict(universe=uname, variant=label)
    for pn, (a, b) in (("oos", ("2010-01", "2020-12")), ("h1", ("2010-01", "2015-06")), ("h2", ("2015-07", "2020-12")),
                       ("ins", ("2021-01", "2026-10"))):
        t = per(mon, a, b)
        if len(t) == 0:
            continue
        cg = eng.cagr_dates(mon, a, b)
        tri = (1 + t.nifty + TRI / 12)
        yrs = (t.end.iloc[-1] - t.start.iloc[0]).days / 365.25
        tri_cagr = float(tri.prod() ** (1 / yrs) - 1)
        ex = t.ret.values - (t.nifty.values + TRI / 12)
        out[f"{pn}_cagr"] = cg
        out[f"{pn}_ex_tri"] = cg - tri_cagr
        if pn in ("oos", "h2"):
            out[f"{pn}_t_nw"] = eng.nw_t(ex, 3)
        if pn == "oos":
            out["oos_maxdd_m"] = eng.maxdd(t.ret)
            out["oos_worst_m"] = float(t.ret.min())
            out["oos_win_picks"] = float(t.winners.sum() / max(t.picks.sum(), 1))
    return out


rows = []
for uname, uni in UNIS.items():
    for label, kw in VARS:
        q = dict(BASE)
        q.update(kw)
        R = eng.run(P, universe=uni, **q)
        rows.append(summarize(R["mon"], label, uname))
    print(f"[{time.time() - T0:4.0f}s] neighbours done {uname}", flush=True)
NB = pd.DataFrame(rows)
NB.to_csv(os.path.join(HERE, "neighbors.csv"), index=False, float_format="%.5f")
pd.set_option("display.width", 250)
pd.set_option("display.max_rows", 500)
print(NB.round(3).to_string(index=False))

# ffill-limit neighbours (needs a different panel)
for ff in (0, 5):
    P2 = eng.Panel(Y["close"], Y["nifty"], ffill=ff)
    for uname in ("fo", "pit150"):
        R = eng.run(P2, universe=UNIS[uname])
        s = summarize(R["mon"], f"ffill={ff}", uname)
        print("ffill", ff, uname, {k: round(v, 3) for k, v in s.items() if isinstance(v, float)})

# ----------------------------------------------------------------------- timing luck: rebalance day offsets
rows = []
for uname, uni in UNIS.items():
    for off in range(0, 21):
        R = eng.run(P, universe=uni, offset=off, daily=True)
        mon, dly = R["mon"], R["dly"]
        s = summarize(mon, f"last-{off}", uname)
        t = per(mon, "2010-01", "2020-12")
        dd = dly[(dly.index >= t.start.iloc[0]) & (dly.index <= t.end.iloc[-1])]
        dd = dd / dd.iloc[0]
        s["oos_maxdd_d"] = float((dd / dd.cummax() - 1).min())
        # loss over the Feb-Mar 2020 crash window (2020-02-14 .. 2020-03-31), daily marks
        w = dly[(dly.index >= "2020-01-31") & (dly.index <= "2020-04-30")]
        s["covid_window_dd"] = float((w / w.cummax() - 1).min()) if len(w) else np.nan
        s["offset"] = off
        rows.append(s)
    print(f"[{time.time() - T0:4.0f}s] timing done {uname}", flush=True)
TL = pd.DataFrame(rows)
TL.to_csv(os.path.join(HERE, "timing_luck.csv"), index=False, float_format="%.5f")
print(TL[["universe", "offset", "oos_cagr", "oos_ex_tri", "oos_t_nw", "h2_ex_tri", "oos_maxdd_m", "oos_maxdd_d",
          "oos_worst_m", "covid_window_dd", "ins_cagr"]].round(3).to_string(index=False))
print("\nsummary over offsets 0..20")
g = TL.groupby("universe")
print(pd.DataFrame({"oos_cagr_min": g.oos_cagr.min(), "oos_cagr_med": g.oos_cagr.median(), "oos_cagr_max": g.oos_cagr.max(),
                    "ex_tri_min": g.oos_ex_tri.min(), "ex_tri_med": g.oos_ex_tri.median(),
                    "n_ex_tri_le0": g.oos_ex_tri.apply(lambda s: int((s <= 0).sum())),
                    "worst_m_min": g.oos_worst_m.min(), "maxdd_d_min": g.oos_maxdd_d.min(),
                    "covid_dd_min": g.covid_window_dd.min()}).round(3).to_string())
