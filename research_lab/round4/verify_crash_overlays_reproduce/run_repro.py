"""run_repro.py -- full independent reproduction of the crash-overlay study with vdata/vengine (verifier code).
Writes repro_runs.csv, repro_compare.csv, repro_offsets.csv, repro_yearly.csv, repro_gaps.csv in this folder."""
import os
import sys
import time

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import vdata  # noqa: E402
import vengine as V  # noqa: E402

RES = "/root/Bismoy_new/bismoy/swing_screener/research_lab/round4/crash_overlays"
t0 = time.time()
D = vdata.load()
LR = vdata.liq_rank(D["close"], D["volume"])
unis = {f"pit{k}": (np.nan_to_num(LR.values, nan=np.inf) <= k) for k in (100, 150, 200)}
M = V.Mkt(D["close"], D["open"], D["nifty"], unis)
IS, OOS, FULL = ("2010-02", "2018-12"), ("2019-01", "2026-10"), ("2010-02", "2026-10")
rows = []
keep = {}


def group(name, uni, offset=0, fill="open", cost=0.002, cash=0.0, ovs=V.OVERLAYS, periods=None, Mk=None, store=False):
    Mk = Mk or M
    none = V.run(Mk, "none", uni, offset=offset, fill=fill, cost=cost, cash_rate=cash)
    for ov in ovs:
        r = none if ov == "none" else V.run(Mk, ov, uni, offset=offset, fill=fill, cost=cost, cash_rate=cash,
                                          none_run=none)
        for pn, (a, b) in periods.items():
            m = V.metrics(r, a, b)
            rows.append(dict(group=name, period=pn, universe=uni if isinstance(uni, str) else "custom", overlay=ov,
                             offset=offset, fill=fill, cost=cost, cash=cash, **m))
        if store:
            keep[(name, uni if isinstance(uni, str) else "custom", ov)] = r


ALL = {"IS": IS, "OOS": OOS, "FULL": FULL}
for u in ("pit150", "pit100", "pit200"):
    group("primary" if u == "pit150" else "universe", u, periods=ALL, store=True)
group("sens_cost0.25", "pit150", cost=0.0025, periods=ALL)
group("sens_cash6", "pit150", cash=0.06, periods=ALL, store=True)
group("sens_closefill", "pit150", fill="close", periods=ALL)
for off in range(1, 21):
    group("offset", "pit150", offset=off, periods={"IS": IS, "OOS": OOS, "FULL": FULL})
print(f"main runs done [{time.time() - t0:.0f}s]", flush=True)

# survivorship-free reference (a): Yahoo + real F&O membership, dead names from adj_close, next-open fills
dead = vdata.dead_prices(D["close"].index)
cF = pd.concat([D["close"], dead], axis=1)
oF = pd.concat([D["open"], dead * np.nan], axis=1)
UF = vdata.fo_membership(cF.index, cF.columns)
MF = V.Mkt(cF, oF, D["nifty"], {"fo_real": UF})
group("ref_fo_real", "fo_real", Mk=MF, ovs=["stop15", "ma200", "none"], periods={"REF": ("2021-02", "2026-10")},
      store=True)
print(f"fo ref done [{time.time() - t0:.0f}s]", flush=True)

R = pd.DataFrame(rows)
R.to_csv(os.path.join(HERE, "repro_runs.csv"), index=False, float_format="%.6f")

# ------------------------------------------------------------------ compare with the researcher's CSVs
ris = pd.read_csv(os.path.join(RES, "overlays_is.csv"))
roos = pd.read_csv(os.path.join(RES, "overlays_oos.csv"))
cmp_rows = []
mp = {"maxdd_d": "maxdd_daily", "pos": "pos_m", "excess": "excess_tr", "end2L": "end_value_2L", "neg": "neg_m",
      "expo": "avg_expo"}


def cmp(mine, theirs, label):
    for c in ["cagr", "maxdd_d", "maxdd_m", "worst12", "pos", "neg", "excess", "t_nw", "score"]:
        tc = mp.get(c, c)
        if tc in theirs.index:
            cmp_rows.append(dict(label=label, metric=c, mine=float(mine[c]), theirs=float(theirs[tc]),
                                 diff=float(mine[c]) - float(theirs[tc])))


for _, t in ris.iterrows():
    sel = R[(R.period == "IS") & (R.overlay == t.overlay) & (R.offset == t.offset) & (R.fill == t["fill"])
            & np.isclose(R.cost, t.cost) & np.isclose(R.cash, t.cash_rate) & (R.universe == t.universe)
            & (R.group == t.group)]
    if len(sel) == 1:
        cmp(sel.iloc[0], t, f"IS|{t.group}|{t.universe}|{t.overlay}|off{t.offset}")
    else:
        print("no match IS", t.group, t.universe, t.overlay, t.offset, len(sel))
pmap = {"OOS": "OOS", "FULL_2010_2026": "FULL", "REF_2021_26": "REF"}
for _, t in roos.iterrows():
    if t.group in ("ref_panel", "ref_context_pit150") or t.period not in pmap:
        continue
    sel = R[(R.period == pmap[t.period]) & (R.overlay == t.overlay) & (R.offset == t.offset) & (R.fill == t["fill"])
            & np.isclose(R.cost, t.cost) & np.isclose(R.cash, t.cash_rate) & (R.universe == t.universe)
            & (R.group == t.group)]
    if len(sel) == 1:
        cmp(sel.iloc[0], t, f"{t.period}|{t.group}|{t.universe}|{t.overlay}|off{t.offset}")
    else:
        print("no match OOS", t.group, t.period, t.universe, t.overlay, t.offset, len(sel))
C = pd.DataFrame(cmp_rows)
C.to_csv(os.path.join(HERE, "repro_compare.csv"), index=False, float_format="%.8f")
print("compared cells:", len(C), "configs:", C.label.nunique())
print("max |diff| by metric:")
print(C.groupby("metric")["diff"].apply(lambda s: s.abs().max()).to_string())
bad = C[C["diff"].abs() > 1e-6]
print("cells with |diff| > 1e-6:", len(bad))
if len(bad):
    print(bad.head(30).to_string())

# ------------------------------------------------------------------ headline tables
pd.set_option("display.width", 250)
cols = ["cagr", "maxdd_d", "maxdd_m", "worst12", "pos", "neg", "expo", "excess", "t_nw", "score", "end2L"]
for g, p in (("primary", "IS"), ("primary", "OOS"), ("primary", "FULL"), ("universe", "IS"), ("universe", "OOS"),
             ("sens_cost0.25", "IS"), ("sens_cash6", "IS"), ("sens_closefill", "IS"), ("sens_cash6", "OOS"),
             ("ref_fo_real", "REF")):
    t = R[(R.group == g) & (R.period == p)].set_index(["universe", "overlay"])[cols]
    print(f"\n== {g} / {p}")
    print(t.round(4).to_string())

# selection rule on IS primary
P = R[(R.group == "primary") & (R.period == "IS")].set_index("overlay")
bar = P.loc["none", "cagr"] - 0.02
el = P[P.cagr >= bar - 1e-12]
print(f"\nIS selection: bar {bar:.4f}; eligible {list(el.index)}; pick {el.score.idxmax()}")
for g in ("universe", "sens_cost0.25", "sens_cash6", "sens_closefill"):
    for u in R[(R.group == g)].universe.unique():
        t = R[(R.group == g) & (R.period == "IS") & (R.universe == u)].set_index("overlay")
        e = t[t.cagr >= t.loc["none", "cagr"] - 0.02 - 1e-12]
        print(f"   {g}/{u}: eligible {list(e.index)} pick {e.score.idxmax()}")

# timing offsets
O = R[R.group.isin(["primary", "offset"]) & (R.universe == "pit150")]
summ = []
for p in ("IS", "OOS", "FULL"):
    q = O[O.period == p]
    ns = q[q.overlay == "none"].set_index("offset")
    for ov in V.OVERLAYS:
        g = q[q.overlay == ov].set_index("offset")
        elig = g.cagr >= ns.cagr.reindex(g.index) - 0.02 - 1e-12
        beats = (elig & (g.score > ns.score.reindex(g.index))).mean()
        summ.append(dict(period=p, overlay=ov, cagr_med=g.cagr.median(), cagr_min=g.cagr.min(), cagr_max=g.cagr.max(),
                         dd_med=g.maxdd_d.median(), dd_worst=g.maxdd_d.min(), dd_best=g.maxdd_d.max(),
                         w12_med=g.worst12.median(), within2=elig.mean(), beats_none=beats,
                         dd_rank_of_offset0=int((g.maxdd_d > g.loc[0, "maxdd_d"]).sum()) + 1))
S = pd.DataFrame(summ)
S.to_csv(os.path.join(HERE, "repro_offsets.csv"), index=False, float_format="%.4f")
print("\nTIMING OFFSETS 0..20 (pit150) -- dd_rank_of_offset0: 1 = month-end has the shallowest maxDD of 21")
print(S.round(3).to_string())

# gap tests
gt = []
for lab, (a, b), key in (("PIT150 2010-26", FULL, ("primary", "pit150")), ("PIT150 IS", IS, ("primary", "pit150")),
                         ("PIT150 OOS", OOS, ("primary", "pit150")),
                         ("real F&O 2021-26", ("2021-02", "2026-10"), ("ref_fo_real", "fo_real"))):
    for x, y in (("none", "ma200"), ("stop15", "none")):
        d = (keep[key + (x,)]["mon"]["ret"] - keep[key + (y,)]["mon"]["ret"]).loc[a:b]
        gt.append(dict(sample=lab, pair=f"{x}-{y}", n=len(d), gap_pts_yr=d.mean() * 1200, nw_t=V.nw_t(d.values, 3)))
G = pd.DataFrame(gt)
G.to_csv(os.path.join(HERE, "repro_gaps.csv"), index=False, float_format="%.4f")
print("\nGAP TESTS")
print(G.round(3).to_string())

# yearly Rs2L, live rule (ma200), none, stop15, NIFTY TR
yr = {}
for ov in ("ma200", "none", "stop15"):
    yr[ov] = (200000 * (1 + V.yearly(keep[("primary", "pit150", ov)], *FULL))).round(-2)
mon = keep[("primary", "pit150", "none")]["mon"]
t = mon[(mon.index >= pd.Period("2010-02", "M")) & (mon.index <= pd.Period("2026-10", "M"))]
yr["nifty_tr"] = (200000 * t.tri.groupby(t.index.year).apply(lambda s: np.prod(1 + s.values))).round(-2)
YR = pd.DataFrame(yr)
theirs = pd.read_csv(os.path.join(RES, "yearly_2L.csv"))
th = theirs[(theirs.universe == "pit150")].pivot(index="year", columns="overlay", values="end_value_on_2L")
YR["their_ma200"] = th["ma200"]
YR["their_none"] = th["none"]
YR["their_stop15"] = th["stop15"]
YR.to_csv(os.path.join(HERE, "repro_yearly.csv"))
print("\nYEARLY Rs2L (mine vs theirs)")
print(YR.to_string())
print(f"\ndone [{time.time() - t0:.0f}s]")
