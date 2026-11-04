"""robust2.py -- D bootstrap, E selection stability, F real F&O offsets, G episodes x offsets, H losing years x offsets.
Reads grid_runs.pkl + robust_metrics.csv (this folder). No new simulations."""
import os
import pickle
import sys

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

D = pickle.load(open(os.path.join(HERE, "grid_runs.pkl"), "rb"))
RUNS, META = D["runs"], D["meta"]
T = pd.read_csv(os.path.join(HERE, "robust_metrics.csv"))
OVS = ["none", "ma200", "ma100", "sma10m", "absmom", "breadth", "voltarget", "stop15"]
pd.set_option("display.width", 250)
pd.set_option("display.max_columns", 60)
pd.set_option("display.max_rows", 500)
IDX = META["idx_yahoo"]
IDXF = META["idx_fo"]


def daily_slice(run, a, b):
    mon = run["monthly"]
    pa, pb = pd.Period(a, "M"), pd.Period(b, "M")
    r0 = int(mon.loc[pa - 1, "last_row"])
    r1 = int(mon.loc[pb, "last_row"])
    return run["eq"][r0:r1 + 1]


def mdd(path):
    return float((path / np.maximum.accumulate(path) - 1).min())


# ------------------------------------------------------------------------------------------------ D bootstrap
print("=== D. PAIRED CIRCULAR BLOCK BOOTSTRAP (month-end, 0.20%), overlay minus none ===")
rng = np.random.default_rng(20261104)
NB = 2000
drow = []
for uni in ("pit150", "pit100", "pit200"):
    for per, (a, b) in {"FULL": ("2010-02", "2026-10"), "OOS": ("2019-01", "2026-10")}.items():
        dn = daily_slice(RUNS[("yahoo", uni, 0.002, 0.0, 0, "none")], a, b)
        rn = dn[1:] / dn[:-1] - 1
        n = len(rn)
        yrs = n / 252.0
        for ov in ("ma200", "stop15", "voltarget", "absmom", "ma100"):
            do = daily_slice(RUNS[("yahoo", uni, 0.002, 0.0, 0, ov)], a, b)
            ro = do[1:] / do[:-1] - 1
            for blk in (63, 126):
                nbk = int(np.ceil(n / blk))
                gc, gd = np.empty(NB), np.empty(NB)
                for k in range(NB):
                    st = rng.integers(0, n, nbk)
                    ii = ((st[:, None] + np.arange(blk)[None, :]).ravel()[:n]) % n
                    pn = np.r_[1.0, np.cumprod(1 + rn[ii])]
                    po = np.r_[1.0, np.cumprod(1 + ro[ii])]
                    gc[k] = (po[-1] ** (1 / yrs) - 1) - (pn[-1] ** (1 / yrs) - 1)
                    gd[k] = mdd(po) - mdd(pn)
                obs_c = (do[-1] / do[0]) ** (1 / yrs) - (dn[-1] / dn[0]) ** (1 / yrs)
                drow.append(dict(uni=uni, per=per, ov=ov, block=blk, obs_gap_cagr=obs_c * 100,
                                 obs_gap_dd=(mdd(do) - mdd(dn)) * 100,
                                 p_cagr_lower=float((gc < 0).mean()), gc_q05=np.quantile(gc, .05) * 100,
                                 gc_q50=np.quantile(gc, .5) * 100, gc_q95=np.quantile(gc, .95) * 100,
                                 p_dd_shallower=float((gd > 0).mean()), gd_q05=np.quantile(gd, .05) * 100,
                                 gd_q50=np.quantile(gd, .5) * 100, gd_q95=np.quantile(gd, .95) * 100))
DB = pd.DataFrame(drow)
DB.to_csv(os.path.join(HERE, "robust_bootstrap.csv"), index=False, float_format="%.4f")
print(DB.round(2).to_string(index=False))

# ------------------------------------------------------------------------------------------------ E selection
print("\n=== E. PRE-REGISTERED RULE APPLIED IN EVERY CELL (eligible: CAGR >= none - 2 pts; pick: max CAGR/|maxDD|) ===")
Y = T[(T.tag == "yahoo") & (T.cash == 0)].copy()
picks = []
for (uni, cost, off, per), g in Y.groupby(["uni", "cost", "off", "per"]):
    el = g[g.elig]
    picks.append(dict(uni=uni, cost=cost, off=off, per=per, pick=el.loc[el.score.idxmax(), "ov"]))
PK = pd.DataFrame(picks)
PK.to_csv(os.path.join(HERE, "robust_picks.csv"), index=False)
tab = PK.groupby(["per", "uni", "cost"]).pick.value_counts(normalize=True).unstack(fill_value=0).round(2)
print(tab.to_string())
print("\nmonth-end picks:")
print(PK[PK.off == 0].pivot_table(index=["uni", "cost"], columns="per", values="pick", aggfunc="first").to_string())
# persistence of the overlay ranking IS -> OOS (score and CAGR gap), per cell
pers = []
for (uni, cost, off), g in Y.groupby(["uni", "cost", "off"]):
    s_is = g[g.per == "IS"].set_index("ov").score
    s_oos = g[g.per == "OOS"].set_index("ov").score
    c_is = g[g.per == "IS"].set_index("ov").gap_cagr
    c_oos = g[g.per == "OOS"].set_index("ov").gap_cagr
    pk = PK[(PK.uni == uni) & (PK.cost == cost) & (PK.off == off) & (PK.per == "IS")].pick.iloc[0]
    oos_rank = int(s_oos.rank(ascending=False)[pk])
    pers.append(dict(uni=uni, cost=cost, off=off, rho_score=s_is.rank().corr(s_oos.rank()),
                     rho_gapcagr=c_is.drop("none").rank().corr(c_oos.drop("none").rank()),
                     is_pick=pk, is_pick_oos_score_rank=oos_rank,
                     is_pick_oos_gap_cagr=float(c_oos[pk]) * 100,
                     is_pick_oos_gap_dd=float(g[(g.per == "OOS") & (g.ov == pk)].gap_dd.iloc[0]) * 100,
                     best_is_score=s_is.drop("none").idxmax(), its_oos_gap_cagr=float(c_oos[s_is.drop("none").idxmax()]) * 100))
PS = pd.DataFrame(pers)
PS.to_csv(os.path.join(HERE, "robust_persistence.csv"), index=False, float_format="%.4f")
print("\nIS->OOS rank persistence over 8 overlays (Spearman), by universe/cost, median [min..max] over 21 offsets:")
for (uni, cost), g in PS.groupby(["uni", "cost"]):
    print(f"  {uni} {cost*100:.1f}%  rho(score) {g.rho_score.median():+.2f} [{g.rho_score.min():+.2f}..{g.rho_score.max():+.2f}]"
          f"  rho(CAGR gap, 7 overlays) {g.rho_gapcagr.median():+.2f} [{g.rho_gapcagr.min():+.2f}..{g.rho_gapcagr.max():+.2f}]"
          f"  IS pick counts {g.is_pick.value_counts().to_dict()}  IS-pick OOS gap CAGR med {g.is_pick_oos_gap_cagr.median():+.2f}"
          f"  DD med {g.is_pick_oos_gap_dd.median():+.2f}  best-IS-score overlay {g.best_is_score.value_counts().to_dict()}"
          f" its OOS CAGR gap med {g.its_oos_gap_cagr.median():+.2f}")

# ------------------------------------------------------------------------------------------------ F real F&O
print("\n=== F. REAL F&O LIST 2021-02..2026-10, 21 offsets: month-end value, median [min..max] of the paired gap vs none ===")
F = T[(T.tag == "fo")]
for cost in (0.002, 0.004):
    g = F[F.cost == cost]
    n0 = g[(g.ov == "none") & (g.off == 0)].iloc[0]
    nm = g[g.ov == "none"]
    print(f"\ncost {cost*100:.1f}%: none month-end CAGR {n0.cagr*100:.1f}% maxDD {n0.dd*100:.1f}%;"
          f" none median over offsets CAGR {nm.cagr.median()*100:.1f}% maxDD {nm.dd.median()*100:.1f}%")
    rows = []
    for ov in OVS[1:]:
        h = g[g.ov == ov]
        h0 = h[h.off == 0].iloc[0]
        rows.append(dict(ov=ov, me_cagr=h0.cagr * 100, me_dd=h0.dd * 100, me_gc=h0.gap_cagr * 100, me_gd=h0.gap_dd * 100,
                         gc_med=h.gap_cagr.median() * 100, gc_min=h.gap_cagr.min() * 100, gc_max=h.gap_cagr.max() * 100,
                         gd_med=h.gap_dd.median() * 100, gd_min=h.gap_dd.min() * 100, gd_max=h.gap_dd.max() * 100,
                         dd_med=h.dd.median() * 100, sh_dd=(h.gap_dd > 0).mean(), sh_elig=h.elig.mean(), sh_beats=h.beats.mean()))
    print(pd.DataFrame(rows).set_index("ov").round(2).to_string())

# ------------------------------------------------------------------------------------------------ G episodes
print("\n=== G. STRESS EPISODES x 21 offsets (top-150, 0.20%): drawdown inside window, none vs ma200 (and stop15) ===")
EPIS = [("2011 bear", "2010-11", "2011-12"), ("2013 taper", "2013-05", "2013-08"),
        ("2015-16 fall", "2015-03", "2016-02"), ("2018 midcap crash", "2018-01", "2018-12"),
        ("2020 COVID", "2020-01", "2020-05"), ("2021-22 fall", "2021-10", "2022-06"),
        ("2024-25 fall", "2024-07", "2025-03"), ("2026 fall", "2026-01", "2026-10")]


def wdd(eq, a, b):
    start = pd.Period(a, "M").start_time
    end = pd.Period(b, "M").end_time
    s = pd.Series(eq, index=IDX)
    w = pd.concat([s[s.index < start].iloc[-1:], s[(s.index >= start) & (s.index <= end)]])
    return float((w / w.cummax() - 1).min())


grow = []
for uni in ("pit150", "pit100", "pit200"):
    for name, a, b in EPIS:
        for off in range(21):
            rec = dict(uni=uni, episode=name, off=off)
            for ov in ("none", "ma200", "stop15", "ma100", "voltarget"):
                rec[ov] = wdd(RUNS[("yahoo", uni, 0.002, 0.0, off, ov)]["eq"], a, b)
            grow.append(rec)
G = pd.DataFrame(grow)
G.to_csv(os.path.join(HERE, "robust_episodes.csv"), index=False, float_format="%.4f")
for uni in ("pit150", "pit100", "pit200"):
    print(f"\n{uni}:  month-end | median over offsets | share of offsets where ma200 is shallower than none")
    out = []
    for name, _, _ in EPIS:
        g = G[(G.uni == uni) & (G.episode == name)]
        g0 = g[g.off == 0].iloc[0]
        out.append(dict(episode=name, none_me=g0.none * 100, ma200_me=g0.ma200 * 100, stop_me=g0.stop15 * 100,
                        none_med=g.none.median() * 100, ma200_med=g.ma200.median() * 100,
                        ma200_best=g.ma200.max() * 100, ma200_worst=g.ma200.min() * 100,
                        stop_med=g.stop15.median() * 100, ma100_med=g.ma100.median() * 100, vt_med=g.voltarget.median() * 100,
                        sh_ma200_better=float((g.ma200 > g.none + 1e-9).mean())))
    print(pd.DataFrame(out).set_index("episode").round(1).to_string())

# ------------------------------------------------------------------------------------------------ H losing years
print("\n=== H. LOSING CALENDAR YEARS 2010-26 and worst year, per offset (median [min..max]) ===")
hrow = []
for uni in ("pit150", "pit100", "pit200"):
    for off in range(21):
        for ov in ("none", "ma200", "stop15"):
            mon = RUNS[("yahoo", uni, 0.002, 0.0, off, ov)]["monthly"]
            t = mon[(mon.index >= pd.Period("2010-02", "M")) & (mon.index <= pd.Period("2026-10", "M"))]
            yr = (1 + t.ret.astype(float)).groupby(t.index.year).prod() - 1
            hrow.append(dict(uni=uni, off=off, ov=ov, losing=int((yr < 0).sum()), worst=float(yr.min()),
                             pos_m=float((t.ret > 0).mean())))
H = pd.DataFrame(hrow)
for uni in ("pit150", "pit100", "pit200"):
    for ov in ("none", "ma200", "stop15"):
        h = H[(H.uni == uni) & (H.ov == ov)]
        h0 = h[h.off == 0].iloc[0]
        print(f"  {uni} {ov:6s} losing years month-end {h0.losing}  median {h.losing.median():.0f} [{h.losing.min()}..{h.losing.max()}]"
              f"   worst year month-end {h0.worst*100:+.1f}%  median {h.worst.median()*100:+.1f}%"
              f"   pos months med {h.pos_m.median()*100:.0f}%")
