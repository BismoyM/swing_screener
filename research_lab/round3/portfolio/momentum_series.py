"""
momentum_series.py -- monthly momentum sleeve series for the portfolio study.  ai_assisted: true

Uses research_lab/round3/momentum_long_history/momlib.py (imported read-only; run with python -B so nothing is
written there). Variants (prereg.json):
  check_pitfo_020_nofix : real F&O list, 0.20%/side, no Jan-2021 fix  -> must equal results.pkl yahoo_pit_fo
  base                  : real F&O list, 0.25%/side, Jan-2021 fix
  cost020               : real F&O list, 0.20%/side, fix                 (S3)
  pit150                : point-in-time top-150 by traded value, 0.25%   (S1, verifier universe)
  int20k / int10k       : base, skipping names whose unadjusted price exceeds Rs20k / Rs10k (S4)
  panel                 : research_lab/intraday_3y/momentum_monthly_fo.csv (S1, survivorship-free panel)
Writes momentum_runs.pkl in this folder.
"""
import os
import pickle
import sys
import time

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
MOM = os.path.join(HERE, "..", "momentum_long_history")
sys.path.insert(0, MOM)
import momlib as ml   # noqa: E402

T0 = time.time()


def say(*a):
    print(f"[{time.time() - T0:6.1f}s]", *a, flush=True)


Y = ml.load_yahoo(clean=True)
S = ml.Signals(Y["close"], Y["nifty"])
stocks, pnifty = ml.load_panel()                       # unadjusted exchange closes (F&O names incl. dropped)
member = stocks.notna()
member.columns = [ml.RENAME.get(c, c) for c in member.columns]
member = member.T.groupby(level=0).any().T
adj, anifty = ml.load_adj_close()
dead = adj[[c for c in ml.DEAD if c in adj.columns]].reindex(Y["close"].index)
comb = pd.concat([Y["close"], dead], axis=1)
Sc = ml.Signals(comb, Y["nifty"])
mdates = member.index
raw = stocks.copy()
raw.columns = [ml.RENAME.get(c, c) for c in raw.columns]
raw = raw.T.groupby(level=0).last().T.ffill(limit=5)
say("data ready; panel", mdates[0].date(), "..", mdates[-1].date(), "members/day ~", int(member.sum(axis=1).mean()))


def fo_pit_factory(fix=True, max_price=None):
    def f(d):
        i = mdates.searchsorted(d, side="right") - 1
        if i < 0:
            if fix and (mdates[0] - d).days <= 7:
                i = 0
            else:
                return set()
        row = member.iloc[i]
        names = set(row[row].index)
        if max_price is not None:
            j = raw.index.searchsorted(d, side="right") - 1
            if j >= 0:
                px = raw.iloc[j]
                names = {s for s in names if not (s in px.index and np.isfinite(px[s]) and px[s] > max_price)}
        return names
    return f


tv = (Y["close"] * Y["volume"]).where(Y["volume"] > 0)
liq_rank = tv.rolling(126, min_periods=100).mean().rank(axis=1, ascending=False)


def top_liquid(k):
    def f(d):
        r = liq_rank.loc[d]
        return set(r[r <= k].index)
    return f


runs = {}
for name, sig, uni, cost in (("check_pitfo_020_nofix", Sc, fo_pit_factory(fix=False), 0.0020),
                             ("base", Sc, fo_pit_factory(fix=True), 0.0025),
                             ("cost020", Sc, fo_pit_factory(fix=True), 0.0020),
                             ("pit150", S, top_liquid(150), 0.0025),
                             ("int20k", Sc, fo_pit_factory(fix=True, max_price=20000), 0.0025),
                             ("int10k", Sc, fo_pit_factory(fix=True, max_price=10000), 0.0025)):
    mon, dly, tr, pk = ml.simulate(sig, universe=uni, cost=cost)
    runs[name] = dict(mon=mon, dly=dly, tr=tr, pk=pk, cost=cost)
    y = ml.yearly(ml.period(mon, "2021-01", "2026-10"))
    say(name, "yearly return%:", dict(zip(y.index, y["return%"])))

# ---- check vs the researcher's stored series
R = pickle.load(open(os.path.join(MOM, "results.pkl"), "rb"))
ref = R["surv_mon"]["yahoo_pit_fo"]
chk = runs["check_pitfo_020_nofix"]["mon"]
both = ref[["ret"]].join(chk[["ret"]], rsuffix="_mine", how="inner")
both = both[both.index >= "2020-12"]
say("CHECK vs results.pkl yahoo_pit_fo: months", len(both), "max abs diff",
    float((both.ret - both.ret_mine).abs().max()))

# ---- panel series (survivorship-free, reference accounting)
pan = pd.read_csv(os.path.join(HERE, "..", "..", "intraday_3y", "momentum_monthly_fo.csv"), index_col=0)
pan.index = pan.index.astype(str)
runs["panel"] = dict(mon=pan, dly=None, tr=None, pk=None, cost=0.0020)

# ---- month-end calendar and re-based trades for the 3-year window
rb = ml.rebalance_dates(Y["close"].index)
month_end = {str(d.to_period("M")): str(d.date()) for d in rb}
W0 = pd.Timestamp(runs["base"]["mon"].loc["2023-11", "rebalance"])
for name in ("base", "cost020", "pit150", "int20k", "int10k"):
    tr = runs[name]["tr"].copy()
    sig = S if name == "pit150" else Sc
    reb = []
    for row in tr.itertuples():
        if row.entry < W0 <= row.exit:
            reb.append(float(sig.val.at[row.exit, row.symbol] / sig.val.at[W0, row.symbol] - 1))
        else:
            reb.append(np.nan)
    tr["ret_from_3y_start"] = reb
    runs[name]["tr"] = tr
say("3-year window start (Rs2L invested at this close):", W0.date())

out = dict(runs=runs, month_end=month_end, w0=str(W0.date()),
           nifty=Y["nifty"], yahoo_last=str(Y["close"].index[-1].date()))
with open(os.path.join(HERE, "momentum_runs.pkl"), "wb") as f:
    pickle.dump(out, f)
say("saved momentum_runs.pkl")
