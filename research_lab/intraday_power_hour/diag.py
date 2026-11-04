"""Diagnostics only (no config selection): raw drift of the power-hour pool vs an unconditional baseline."""
import os, sys, glob
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import power_hour_lab as L

c = pd.read_pickle(os.path.join(L.OUT, "candidates.pkl"))
c["half"] = np.where(c.day <= L.IS_TO, "IS", "OOS")

# hold-to-15:15 without stop: need the 15:10 close -> recompute from raw per (sym, day)
need = c[["sym", "day"]].drop_duplicates()
sq = {}
base_rows = []
for p in sorted(glob.glob(os.path.join(L.CACHE, "*.pkl"))):
    s = os.path.basename(p)[:-4]
    if s.startswith("__"):
        continue
    d = pd.read_pickle(p)
    d = d.set_axis(d.index.tz_convert("Asia/Kolkata").tz_localize(None))
    d = d[~d.index.duplicated(keep="last")].sort_index()
    m = d.index.hour * 60 + d.index.minute
    d = d[(m >= 555) & (m <= 910)]
    day = d.index.normalize()
    last = d.groupby(day).Close.last()            # last close at/before 15:10 bar = 15:15 price
    for k, v in last.items():
        sq[(s, k)] = v
    # unconditional baseline: 14:30 open -> 15:15 price, every stock-day with turnover proxy
    m2 = d.index.hour * 60 + d.index.minute
    o1430 = d[m2 == 14 * 60 + 30].Open
    o1430.index = o1430.index.normalize()
    val = (d.Close * d.Volume).groupby(day).sum().shift(1).rolling(20, min_periods=10).mean()
    j = pd.DataFrame({"o": o1430}).join(last.rename("x")).join(val.rename("turn"))
    j = j[(j.turn >= L.MIN_TURNOVER) & (j.index != pd.Timestamp("2026-09-18"))]
    base_rows.append(pd.DataFrame({"day": j.index, "r": (j.x / j.o - 1) * 1e4}))
base = pd.concat(base_rows)
base["half"] = np.where(base.day <= L.IS_TO, "IS", "OOS")
print("UNCONDITIONAL baseline (all liquid stock-days, 14:30 open -> 15:15):")
for h, g in base.groupby("half"):
    print(f"  {h}: n={len(g)} mean {g.r.mean():+.1f} bps  median {g.r.median():+.1f}")

pool = c[(c.n_30 >= 0)].sort_values(["day", "sym", "entry_min"]).groupby(["day", "sym"]).head(1).copy()
pool["x1515"] = [sq.get((s, d), np.nan) for s, d in zip(pool.sym, pool.day)]
pool["nostop_bps"] = (pool.x1515 / pool.entry - 1) * 1e4
pool["base_bps"] = np.where(pool.base_why == "invalid", np.nan, (pool.base_px / pool.entry - 1) * 1e4)
print("\nPOWER-HOUR POOL (ret>=1.5%, dist<=0.5%, rv60>=1, NIFTY30>=0; first signal per stock-day):")
for h, g in pool.groupby("half"):
    print(f"  {h}: n={len(g)}  hold-to-15:15 NO stop mean {g.nostop_bps.mean():+.1f} bps (median {g.nostop_bps.median():+.1f})"
          f" | with 30m-low stop mean {g.base_bps.mean():+.1f} bps")
print("\nby day-return bucket (no-stop mean bps, IS / OOS):")
pool["rb"] = pd.cut(pool.ret, [0.015, 0.02, 0.03, 0.05, 0.10])
print(pool.pivot_table(index="rb", columns="half", values="nostop_bps", aggfunc=["mean", "count"], observed=True).round(1))
print("\nby distance-to-HOD bucket (no-stop mean bps):")
pool["db"] = pd.cut(pool.dist, [-0.0001, 0.001, 0.003, 0.005])
print(pool.pivot_table(index="db", columns="half", values="nostop_bps", aggfunc=["mean", "count"], observed=True).round(1))
print("\nby rv60 bucket (no-stop mean bps):")
pool["vb"] = pd.cut(pool.rv60, [1.0, 1.5, 2.0, 3.0, 1e9])
print(pool.pivot_table(index="vb", columns="half", values="nostop_bps", aggfunc=["mean", "count"], observed=True).round(1))
