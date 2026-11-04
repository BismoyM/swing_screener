"""extra_checks.py -- (1) jump-robust dividend un-adjustment of the liquidity ranking (U3b); (2) panel reference
2022-26 (split_adjust re-implemented from its description, fills at the close); (3) stress-episode drawdowns and
deepest-fall dates; (4) F&O membership sanity; (5) the 200-day filter's cash spells; (6) all-8-overlay OOS context."""
import os
import sys

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import vdata  # noqa: E402
import vengine as V  # noqa: E402

pd.set_option("display.width", 220)
D = vdata.load()
c, o, v, nif = D["close"], D["open"], D["volume"], D["nifty"]
idx = c.index
Dn = vdata.load(shifts=False)

# (1) jump-robust dividend drift: sum of daily log changes of Yahoo-adj / split-adjusted-raw within +-8%
a = pd.read_parquet(vdata.ADJ)
a.index = pd.to_datetime(a.index)
a = a.sort_index()
dr = {}
for s in a.columns:
    if s not in c.columns:
        continue
    r = (Dn["close"][s] / a[s].reindex(idx)).dropna()
    r = r[(r.index >= "2021-01-01") & (r.index <= "2026-09-18")]
    if len(r) < 500:
        continue
    d = np.diff(np.log(r.values))
    yrs = (r.index[-1] - r.index[0]).days / 365.25
    dr[s] = d[np.abs(d) <= 0.08].sum() / yrs
ds = pd.Series(dr).clip(lower=0.0, upper=0.12)
med = float(ds.median())
print(f"(1) robust dividend drift for {len(ds)} names: median {med:.4f}/yr; top:",
      ds.sort_values(ascending=False).head(12).round(3).to_dict())
yv = np.array([ds.get(s, med) for s in c.columns])
age = ((idx[-1] - idx).days.values / 365.25)[:, None]
craw = Dn["close"] / np.exp(-yv[None, :] * age)
U = {"U0": np.nan_to_num(vdata.liq_rank(c, v).values, nan=np.inf) <= 150,
     "U3b": np.nan_to_num(vdata.liq_rank(craw, v).values, nan=np.inf) <= 150}
M = V.Mkt(c, o, nif, U)
rows = []
for k in U:
    none = V.run(M, "none", k)
    for ov in V.OVERLAYS:
        r = none if ov == "none" else V.run(M, ov, k, none_run=none)
        for p, ab in (("IS", ("2010-02", "2018-12")), ("OOS", ("2019-01", "2026-10")), ("FULL", ("2010-02", "2026-10"))):
            m = V.metrics(r, *ab)
            rows.append(dict(u=k, overlay=ov, period=p, cagr=m["cagr"], dd=m["maxdd_d"], score=m["score"]))
R = pd.DataFrame(rows)
for p in ("IS", "OOS", "FULL"):
    t = R[R.period == p].pivot(index="overlay", columns="u", values=["cagr", "dd"]).reindex(V.OVERLAYS)
    print(f"  {p}:\n" + t.round(4).to_string())
t = R[(R.period == "IS") & (R.u == "U3b")].set_index("overlay")
el = t[t.cagr >= t.loc["none", "cagr"] - 0.02 - 1e-12]
print("  IS rule on U3b: eligible", list(el.index), "pick", el.score.idxmax())

# (2) panel reference
u = pd.read_parquet(vdata.PANEL)
u["trade_date"] = pd.to_datetime(u["trade_date"])
px = u.pivot_table(index="trade_date", columns="symbol", values="close").sort_index()
pn = px["NIFTY"]
st = px.drop(columns=[x for x in px.columns if x in vdata.INDICES]).sort_index()
made = 0
adj = st.copy()
for s in adj.columns:
    ser = adj[s]
    rr = ser / ser.ffill().shift(1)
    for day in rr.index[(rr < 0.6).fillna(False)]:
        ratio = float(rr.loc[day])
        for k in (2, 3, 4, 5, 10):
            if abs(ratio * k - 1) <= 0.06:
                adj.loc[adj.index < day, s] = adj.loc[adj.index < day, s] / k
                made += 1
                break
MP = V.Mkt(adj, None, pn, {"panel": adj.notna().values})
nonep = V.run(MP, "none", "panel", fill="close")
print(f"\n(2) panel reference 2022-02..2026-08, split adjustments {made}")
for ov in ("stop15", "ma200", "none"):
    r = nonep if ov == "none" else V.run(MP, ov, "panel", fill="close", none_run=nonep)
    m = V.metrics(r, "2022-02", "2026-08")
    print(f"   {ov:7s} cagr {m['cagr']:.4f} dd {m['maxdd_d']:.4f} ddm {m['maxdd_m']:.4f} pos {m['pos']:.3f} t {m['t_nw']:.2f}")

# (3) stress episodes + deepest falls
LR = vdata.liq_rank(c, v)
M1 = V.Mkt(c, o, nif, {"pit150": np.nan_to_num(LR.values, nan=np.inf) <= 150})
none = V.run(M1, "none", "pit150")
runs = {"none": none}
for ov in V.OVERLAYS[1:]:
    runs[ov] = V.run(M1, ov, "pit150", none_run=none)
EP = [("2011 bear", "2010-11", "2011-12"), ("2013 taper", "2013-05", "2013-08"), ("2015-16 fall", "2015-03", "2016-02"),
      ("2018 midcap crash", "2018-01", "2018-12"), ("2020 COVID", "2020-01", "2020-05"),
      ("2021-22 fall", "2021-10", "2022-06"), ("2024-25 fall", "2024-07", "2025-03"), ("2026 fall", "2026-01", "2026-10")]
er = []
for nm, a_, b_ in EP:
    s0, s1 = pd.Period(a_, "M").start_time, pd.Period(b_, "M").end_time
    rec = {"episode": nm}
    for ov, r in runs.items():
        e = pd.Series(r["eq"], index=idx)
        w = pd.concat([e[e.index < s0].iloc[-1:], e[(e.index >= s0) & (e.index <= s1)]])
        rec[ov] = (w / w.cummax() - 1).min()
    er.append(rec)
print("\n(3) episode drawdowns (daily marks):")
print((pd.DataFrame(er).set_index("episode") * 100).round(1).to_string())
for ov in ("none", "stop15", "ma200"):
    mon = runs[ov]["mon"]
    r0 = int(mon.loc[pd.Period("2018-12", "M"), "last_row"])
    r1 = int(mon.loc[pd.Period("2026-10", "M"), "last_row"])
    d = runs[ov]["eq"][r0:r1 + 1]
    dd = d / np.maximum.accumulate(d) - 1
    tr = int(np.argmin(dd))
    pk = int(np.argmax(d[:tr + 1]))
    print(f"   OOS deepest fall {ov}: {idx[r0 + pk].date()} -> {idx[r0 + tr].date()} {dd.min():.4f}")

# (4) F&O membership sanity
dead = vdata.dead_prices(idx)
cF = pd.concat([c, dead], axis=1)
UF = vdata.fo_membership(cF.index, cF.columns)
cnt = pd.Series(UF.sum(axis=1), index=idx)
me = idx[M1.mlast]
cm = cnt.loc[me]
print("\n(4) F&O members at month-ends 2021-02..2026-10: min", int(cm['2021-01':'2026-10'].min()), "max",
      int(cm['2021-01':'2026-10'].max()), "| members without any Yahoo/adj price on the signal day:",
      int(sum(((UF[i]) & ~np.isfinite(cF.ffill(limit=3).values[i])).sum() for i in M1.mlast if idx[i] >= pd.Timestamp('2021-01-01'))))

# (5) cash spells of ma200
lg = runs["ma200"]["log"]
off = pd.PeriodIndex(lg[lg.e <= 0].x_date, freq="M")
print("\n(5) ma200 cash execution months:", ", ".join(str(x) for x in off))

# (6) all 8 overlays out of sample (NOT in the prereg; context only)
print("\n(6) all overlays OOS 2019-01..2026-10 at month-end, pit150 (context, not pre-registered):")
for ov, r in runs.items():
    m = V.metrics(r, "2019-01", "2026-10")
    print(f"   {ov:9s} cagr {m['cagr']:.4f} dd {m['maxdd_d']:.4f} score {m['score']:.3f}")
