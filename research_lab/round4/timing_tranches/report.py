"""report.py -- builds report.txt from results.pkl / offsets.csv / tranches.csv / yearly_2L.csv (run_tt.py)."""
import os
import pickle
import sys

import numpy as np
import pandas as pd

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
R = pickle.load(open(os.path.join(HERE, "results.pkl"), "rb"))
OFF = pd.read_csv(os.path.join(HERE, "offsets.csv"))
TRA = pd.read_csv(os.path.join(HERE, "tranches.csv"))
YR = pd.read_csv(os.path.join(HERE, "yearly_2L.csv"))
FWD = [str(i) for i in range(1, 22)]
UNIS = ["pit_top100", "pit_top150", "pit_top200", "fo_panel", "fo_panel_fix"]
UN = {"pit_top100": "PIT top-100", "pit_top150": "PIT top-150", "pit_top200": "PIT top-200",
      "fo_panel": "F&O panel", "fo_panel_fix": "F&O panel (artefacts fixed)"}
C = 0.002
L_ = []


def w(s=""):
    L_.append(s)


def pct(x, d=1, sign=False):
    if x is None or (isinstance(x, float) and not np.isfinite(x)):
        return "   -"
    return f"{100 * x:+.{d}f}%" if sign else f"{100 * x:.{d}f}%"


def off(u, c=C):
    return OFF[(OFF.universe == u) & (OFF.cost == c)]


def tra(u, c=C):
    return TRA[(TRA.universe == u) & (TRA.cost == c)]


def row(u, cfg, c=C):
    t = tra(u, c)
    return t[t.config == cfg].iloc[0]


def cg_m(r):
    return float((1 + r).prod() ** (12 / len(r)) - 1)


D = R["DEC"]
p150 = D[("pit_top150", C)]
o150 = off("pit_top150")
f150 = o150[o150.schedule != "L"]
L150 = o150[o150.schedule == "L"].iloc[0]
k4_150 = row("pit_top150", "K4 canonical")
k21_150 = row("pit_top150", "K21 all offsets")

# ------------------------------------------------------------------------------------------------ header
w("TIMING LUCK AND TRANCHING -- the live monthly momentum rule (research round 4)")
w("=" * 112)
w("Question: how much of the live rule's result is the luck of WHICH DAY it rebalances, and does tranching (K equal")
w("sub-books rebalanced on staggered days) keep the edge while removing that luck?")
w("Pre-registration: prereg.json, written before any backtest in this folder (nothing tuned; decision rule fixed).")
w("Rule: momentum_lab/momentum_paper.py exactly -- trailing 252-session return, top 10 equal weight (kept names")
w("      re-weighted only if >5% off), 100% cash when NIFTY < its 200-day average on the ranking day, 0.20%/side on")
w("      every trade. Rank at the CLOSE of the ranking day, trade at the next session's OPEN (as the live engine does).")
w("Engine check (validate_engine.out): the month-end schedule reproduces round-3 momlib.simulate(exec_lag=True)")
w("      month by month -- identical picks in 201/201 months, returns equal to 1e-16, and round-3's quoted next-open")
w("      figures for the fo list (27.80% 2010-20 / 39.38% 2021-26).")
w("Data: Yahoo daily (round-3 cleaning) with point-in-time top-100/150/200 universes by trailing 126-session traded")
w("      value; steady-state window 2010-03..2026-10 (200 months, equity normalised at the 2010-02-26 close, when")
w("      every schedule has already ranked once). Survivorship-free F&O panel (split_adjust, real month-by-month F&O")
w("      membership), 2022-03..2026-08 (54 months; the panel needs a year of history and ends 2026-09-18).")
w("Benchmarks: NIFTY 50 price (Yahoo ^NSEI) and NIFTY TR = price + 1.3%/yr dividends (assumption; NIFTY's actual")
w("      yield was ~1.1-1.6% over 2010-26). Over the Yahoo window NIFTY made 9.70%/yr, NIFTY TR 11.13%/yr.")
w("      Yahoo stock prices include dividends; the panel is price-only, so for the panel NIFTY price is the like-for-")
w("      like benchmark (excess vs TR is understated there by roughly the book's dividend yield, ~0.5-1 pt).")
n_single = int(len(OFF))
n_tr = int((TRA.row_type == "config").sum()) - int((TRA.config == "K1 live month-end (L)").sum())
w(f"Configs run: {n_single + n_tr} = {n_single} single schedules (21 forward offsets + live month-end L, x 5 universes x")
w(f"      costs 0.20%/0.25% per side) + {n_tr} tranche aggregations; every one is a row in offsets.csv / tranches.csv.")
w("      Ranking day for offset o = the o-th trading session of the month (clamped to the last session in months with")
w("      fewer sessions: months have 17-23 sessions, so offsets 18-21 coincide with month-end in short months).")
w()

# ------------------------------------------------------------------------------------------ plain answer
lk = {u: (off(u)[off(u).schedule == "L"].iloc[0], off(u)[off(u).schedule != "L"]) for u in UNIS}
M = R["MONTHLY"]


def spr(u, a1, b1, a2, b2):
    Dm = pd.DataFrame({s: M[(u, C, s)] for s in FWD})
    x = Dm[(Dm.index >= pd.Period(a1, "M")) & (Dm.index <= pd.Period(b1, "M"))].apply(cg_m)
    y = Dm[(Dm.index >= pd.Period(a2, "M")) & (Dm.index <= pd.Period(b2, "M"))].apply(cg_m)
    return x.rank().corr(y.rank())


RC = {u: spr(u, "2010-03", "2019-12", "2021-01", "2026-10") for u in UNIS[:3]}
RCP = spr("fo_panel", "2022-03", "2024-06", "2024-07", "2026-08")
RK = {u: int(lk[u][0].cagr_rank_among_21) for u in UNIS}


def window_cagr(u, s, a="2022-02-28", b="2026-08-31"):
    e = R["E"][(u, C, s)]
    e = e[(e.index >= a) & (e.index <= b)]
    yrs = (e.index[-1] - e.index[0]).days / 365.25
    return float((e.iloc[-1] / e.iloc[0]) ** (1 / yrs) - 1)


PW = {u: float(np.median([window_cagr(u, s) for s in FWD])) for u in ("pit_top100", "pit_top150", "pit_top200", "fo_panel")}


def luck(u):
    L, f = lk[u]
    return L.ex_nifty_tr, f.ex_nifty_tr.median(), L.ex_nifty_tr - f.ex_nifty_tr.median()


w("PLAIN ANSWER")
w("-" * 112)
w(f"1. A large part of the live rule's backtest is the luck of the rebalance day. On PIT top-150 the identical rule")
w(f"   made between {pct(f150.cagr.min())} and {pct(f150.cagr.max())} a year depending only on which trading day of the month")
w(f"   it ranks on (median day {pct(f150.cagr.median())}; NIFTY TR {pct(L150.nifty_tr_cagr)}). The live month-end made {pct(L150.cagr)}")
w(f"   (rank {int(L150.cagr_rank_among_21)} of 21 days). Its excess over NIFTY TR, {pct(luck('pit_top150')[0], sign=True)}/yr, is {100 * luck('pit_top150')[2]:.1f} pts above")
w(f"   the median day ({pct(luck('pit_top150')[2] / luck('pit_top150')[0], 0)} of it is timing luck). Same split elsewhere: top-100 "
  f"{pct(luck('pit_top100')[0], sign=True)} vs median {pct(luck('pit_top100')[1], sign=True)}")
w(f"   (luck {pct(luck('pit_top100')[2] / luck('pit_top100')[0], 0)}), top-200 {pct(luck('pit_top200')[0], sign=True)} vs {pct(luck('pit_top200')[1], sign=True)} "
  f"(luck {pct(luck('pit_top200')[2] / luck('pit_top200')[0], 0)}), F&O panel 2022-26 {pct(luck('fo_panel')[0], sign=True)} vs {pct(luck('fo_panel')[1], sign=True)} "
  f"(luck {pct(luck('fo_panel')[2] / luck('fo_panel')[0], 0)}).")
w(f"   The month-end ranks {RK['pit_top100']}/{RK['pit_top150']}/{RK['pit_top200']}/{RK['fo_panel']} of 21 days on top-100/150/200/panel. On top-100 the median day made only")
w(f"   {pct(lk['pit_top100'][1].cagr.median())}/yr ({pct(lk['pit_top100'][1].p1_2010_20_cagr.median())} in 2010-20, below NIFTY TR); the month-end's lead there is mostly luck.")
w("2. It is luck, not a dependable calendar effect. Which day wins does not repeat: the rank correlation of the 21")
w(f"   days between 2010-19 and 2021-26 is {RC['pit_top100']:+.2f} / {RC['pit_top150']:+.2f} / {RC['pit_top200']:+.2f} (top-100/150/200), and {RCP:+.2f} between the two halves")
w("   of the panel. The biggest single source is March 2020: days near the turn of the month (17th..5th) were in cash")
w("   for the COVID crash because NIFTY had just fallen below its 200-day average; mid-month days (6th..16th) were")
w(f"   still invested and lost 24-41% (top-150 COVID-window drawdown: month-end {pct(L150.covid_dd)}, worst day {pct(f150.covid_dd.min())}).")
w("   Removing Feb-Apr 2020 cuts the month-end's lead over the median day on top-150 from 2.7 to 1.2 pts/yr.")
k4s = {u: row(u, "K4 canonical") for u in UNIS}
phs = {u: tra(u)[tra(u).config.str.startswith("K4 phase")] for u in UNIS}
w("3. Tranching removes most of the luck but does not add return. Spread of CAGR across schedules: single day")
w(f"   SD {100 * f150.cagr.std():.1f} pts (range {100 * (f150.cagr.max() - f150.cagr.min()):.1f}) vs K=4 SD {100 * phs['pit_top150'].cagr.std():.1f} pts (range "
  f"{100 * (phs['pit_top150'].cagr.max() - phs['pit_top150'].cagr.min()):.1f}) on top-150; 2-6x cuts elsewhere. A tranched book")
w(f"   earns about the AVERAGE day: top-150 K=4 schedules {pct(phs['pit_top150'].cagr.min())}..{pct(phs['pit_top150'].cagr.max())}, all-21-days {pct(k21_150.cagr)},")
w(f"   the pre-registered K=4 {{5,11,16,L}} {pct(k4_150.cagr)} -- i.e. below the lucky month-end backtest ({pct(L150.cagr)}) and")
w(f"   about equal to the median day ({pct(f150.cagr.median())}). Its worst drawdown is far shallower than a typical single day")
w(f"   ({pct(k4_150.maxdd_daily)} vs median-day {pct(f150.maxdd_daily.median())}, worst day {pct(f150.maxdd_daily.min())}) but not better than the")
w(f"   month-end's lucky {pct(L150.maxdd_daily)}. Positive months barely move: K=4 {pct(k4_150.pos_months_pct, 0)}, month-end {pct(L150.pos_months_pct, 0)},")
w(f"   median day {pct(f150.pos_months_pct.median(), 0)} (NIFTY itself {pct(L150.nifty_pos_months_pct, 0)}; ~19% of single-day months are all-cash zeros).")
w(f"   Turnover and cost % are unchanged (~{k4_150.traded_pct_pa:.1f}x the book bought+sold a year, ~{pct(k4_150.cost_pct_pa, 1)}/yr cost at 0.20%/side), but")
w(f"   K=4 places 4x as many orders.")
verdict = "RECOMMEND TRANCHING" if p150["pass"] else "KEEP THE SINGLE MONTH-END REBALANCE"
w(f"4. Pre-registered decision -> {verdict}.")
w(f"   Primary test (PIT top-150, 0.20%/side, K=4 {{5,11,16,L}}): excess over NIFTY TR {pct(p150['k4_ex_tr'], 2, True)} vs median single day")
w(f"   {pct(p150['median_single_ex_tr'], 2, True)} -> condition (1) {'PASSES' if p150['cond1'] else 'FAILS'} (by {100 * (p150['k4_ex_tr'] - p150['median_single_ex_tr']):+.2f} pts); max drawdown {pct(p150['k4_maxdd'])} vs median day")
w(f"   {pct(p150['median_single_maxdd'])} -> condition (2) {'passes' if p150['cond2'] else 'fails'}.")
nchk = [(u, c) for u in UNIS for c in (0.002, 0.0025) if (u, c) != ("pit_top150", 0.002)]
npass = sum(D[k]["pass"] for k in nchk)
w(f"   Robustness checks DISAGREE with the primary: {npass} of {len(nchk)} other universe x cost cases pass (all except top-150 at")
w(f"   0.25%, which misses by the same 0.15 pt), and all {p150['k4_phase_n']} K=4 phase schedules on top-150 pass. The primary misses because")
w("   the pre-registered schedule happened to pair the month-end with two of the worst days on top-150 (11th: rank 20,")
w("   16th: rank 17). The miss is far inside the noise (K=4 schedules differ by 1 pt among themselves), so the honest")
w("   reading is a TIE on return and a clear win on drawdown versus a typical day, not a loss. The rule says keep.")
pr = R["PRACT"]
w("5. At Rs2L tranching is also expensive in practice: K=4 means 40 slots of Rs5,000. Today "
  f"{len(pr['over_5k'])} of the {pr['n_fo']} live-universe names")
w(f"   cost more than Rs5,000 a share (vs {len(pr['over_20k'])} above a Rs20,000 single-book slot), and the ~4x order count adds")
w("   roughly Rs1,300-2,500 a year of demat (DP) charges at ~Rs16 per scrip sold (~0.7-1.2%/yr of Rs2L). That is more than the")
w("   benefit, which is lower variance, not higher return.")
w("6. Edge to expect going forward (plain English): judge the rule by the AVERAGE day, not by the month-end backtest.")
w(f"   Average-day excess over NIFTY TR, 2010-26: top-100 {pct(lk['pit_top100'][1].ex_nifty_tr.median(), 1, True)}, top-150 {pct(f150.ex_nifty_tr.median(), 1, True)}, top-200 "
  f"{pct(lk['pit_top200'][1].ex_nifty_tr.median(), 1, True)}; survivorship-free panel")
w(f"   2022-26 {pct(lk['fo_panel'][1].ex_nifty_tr.median(), 1, True)} (a strong period for momentum). In 2010-20 alone: {pct(lk['pit_top100'][1].p1_2010_20_ex_tr.median(), 1, True)} / "
  f"{pct(f150.p1_2010_20_ex_tr.median(), 1, True)} / {pct(lk['pit_top200'][1].p1_2010_20_ex_tr.median(), 1, True)}.")
w("   Take off 1-3 pts for the dead names Yahoo lacks. Best guess: about +3 to +5 points a year over NIFTY total return")
w("   before tax (roughly 14-16%/yr if NIFTY TR does ~11%), plausible range ~0 to +8, and a real chance (very roughly")
w(f"   1 in 5) of no edge at all: t-statistics of the median day are only {lk['pit_top100'][1].t_nw_ex_tr.median():.1f} / {f150.t_nw_ex_tr.median():.1f} / "
  f"{lk['pit_top200'][1].t_nw_ex_tr.median():.1f} / {lk['fo_panel'][1].t_nw_ex_tr.median():.1f}")
w("   (before the dead-name haircut). 20% short-term gains tax on a book that turns over ~3.5x a year costs a further")
w("   ~2-3 pts against a buy-and-hold index investor (rough estimate, not modelled).")
w("   Expect flat or losing years like 2011, 2013, 2015-16, 2018-19, 2022, 2025-26 between big years like 2014 and 2021.")
w()

# ------------------------------------------------------------------------------- 1. distribution table
w("1. THE 21 REBALANCE DAYS -- distribution of the live rule (cost 0.20%/side)")
w("-" * 112)
w("universe        stat          CAGR  ex NIFTY  ex TR   NW t   maxDD d  maxDD m  pos mths  worst 12m")
SN = {"pit_top100": "top-100", "pit_top150": "top-150", "pit_top200": "top-200", "fo_panel": "F&O panel", "fo_panel_fix": "panel-fixed"}
for u in UNIS:
    o = off(u)
    f = o[o.schedule != "L"]
    L = o[o.schedule == "L"].iloc[0]
    w(f"{UN[u]} -- daily window {L.window} ({int(L.months)} months)")
    lines = [("median day", {k: f[k].median() for k in f.columns if k not in ("universe", "cost", "schedule", "window")}),
             ("worst day", {k: (f[k].min() if k not in ("maxdd_daily", "maxdd_month", "worst_12m") else f[k].min()) for k in f.columns if k not in ("universe", "cost", "schedule", "window")}),
             ("best day", {k: f[k].max() for k in f.columns if k not in ("universe", "cost", "schedule", "window")}),
             ("month-end L", L.to_dict())]
    for lab, r in lines:
        w(f"{SN[u]:15s} {lab:11s} {pct(r['cagr']):>7s} {pct(r['ex_nifty'], 1, True):>8s} {pct(r['ex_nifty_tr'], 1, True):>7s} "
          f"{r['t_nw_ex_tr']:5.2f} {pct(r['maxdd_daily']):>8s} {pct(r['maxdd_month']):>8s} {pct(r['pos_months_pct'], 0):>8s} {pct(r['worst_12m']):>9s}")
    w(f"{SN[u]:15s} {'NIFTY':11s} {pct(L.nifty_cagr):>7s}   (TR {pct(L.nifty_tr_cagr)})          {pct(L.nifty_maxdd_daily):>8s}          {pct(L.nifty_pos_months_pct, 0):>8s}")
w("(worst/best rows take each metric's own worst/best day; maxDD d = daily closes, m = month-ends; pos mths = calendar")
w(" months with a gain, all-cash months count as not positive; NW t = Newey-West t (3 lags) of monthly excess vs NIFTY TR.)")
w()
w("CAGR by ranking day (0.20%/side):")
w("day        " + " ".join(f"{d:>5s}" for d in FWD) + "     L")
for u in UNIS:
    o = off(u).set_index("schedule")
    w(f"{u[:10]:10s} " + " ".join(f"{100 * o.loc[d, 'cagr']:5.1f}" for d in FWD) + f" {100 * o.loc['L', 'cagr']:5.1f}")
w("max drawdown (daily) by ranking day:")
for u in UNIS:
    o = off(u).set_index("schedule")
    w(f"{u[:10]:10s} " + " ".join(f"{100 * o.loc[d, 'maxdd_daily']:5.0f}" for d in FWD) + f" {100 * o.loc['L', 'maxdd_daily']:5.0f}")
w("COVID-window drawdown 2020-01-31..2020-04-30 (daily):")
for u in UNIS[:3]:
    o = off(u).set_index("schedule")
    w(f"{u[:10]:10s} " + " ".join(f"{100 * o.loc[d, 'covid_dd']:5.0f}" for d in FWD) + f" {100 * o.loc['L', 'covid_dd']:5.0f}")
w()

# ------------------------------------------------------------------------------- 2. luck or calendar?
w("2. LUCK OR A CALENDAR EFFECT?")
w("-" * 112)
w("CAGR of the median day / turn-of-month days (17-21, 1-3) / mid-month days (6-16) / month-end L, by sub-period:")
w("universe     period                  median  turn-of-mth  mid-month  month-end  L rank/22")
for u in UNIS:
    Dm = pd.DataFrame({s: M[(u, C, s)] for s in FWD + ["L"]})
    med = Dm[FWD].median(axis=1)
    if u.startswith("pit"):
        periods = [("2010-03..2014-12", "2010-03", "2014-12"), ("2015-01..2019-12", "2015-01", "2019-12"),
                   ("2010-03..2019-12", "2010-03", "2019-12"), ("2020", "2020-01", "2020-12"), ("2021-01..2026-10", "2021-01", "2026-10"),
                   ("all, ex Feb-Apr 2020", None, None)]
    else:
        periods = [("2022-03..2024-06", "2022-03", "2024-06"), ("2024-07..2026-08", "2024-07", "2026-08")]
    for lab, a, b in periods:
        if a is None:
            x = Dm.copy()
            for m in ("2020-02", "2020-03", "2020-04"):
                x.loc[pd.Period(m, "M")] = med.loc[pd.Period(m, "M")]
        else:
            x = Dm[(Dm.index >= pd.Period(a, "M")) & (Dm.index <= pd.Period(b, "M"))]
        cg = x.apply(cg_m)
        tom = cg[["1", "2", "3", "17", "18", "19", "20", "21"]].mean()
        mid = cg[[str(i) for i in range(6, 17)]].mean()
        rk = int((cg[FWD] > cg["L"]).sum() + 1)
        w(f"{u[:12]:12s} {lab:22s} {pct(cg[FWD].median()):>7s} {pct(tom):>12s} {pct(mid):>10s} {pct(cg['L']):>10s}   {rk:>6d}")
w("Rank correlation of the 21 days' CAGRs between sub-periods (1 = the same days win again, 0 = no memory):")
for u in UNIS[:3]:
    w(f"   {UN[u]:12s} 2010-19 vs 2021-26 {spr(u, '2010-03', '2019-12', '2021-01', '2026-10'):+.2f} | 2010-14 vs 2015-19 "
      f"{spr(u, '2010-03', '2014-12', '2015-01', '2019-12'):+.2f} | 2015-19 vs 2021-26 {spr(u, '2015-01', '2019-12', '2021-01', '2026-10'):+.2f}")
for u in UNIS[3:]:
    w(f"   {UN[u]:27s} 2022-03..2024-06 vs 2024-07..2026-08 {spr(u, '2022-03', '2024-06', '2024-07', '2026-08'):+.2f}")
w("Months that made the month-end look good / bad (month-end return minus the median day's return that month):")
for u in ("pit_top150", "fo_panel"):
    d = R["LUCK"][u]["L_minus_median"]
    w(f"   {UN[u]:11s} best:  " + ", ".join(f"{p} {100 * v:+.1f}" for p, v in d.tail(6)[::-1].items()))
    w(f"   {'':11s} worst: " + ", ".join(f"{p} {100 * v:+.1f}" for p, v in d.head(6).items()))
    s = R["LUCK"][u]["cross_offset_month_spread"]
    w(f"   {'':11s} widest best-minus-worst day spread in a month: " + ", ".join(f"{p} {100 * v:.0f} pts" for p, v in s.tail(5)[::-1].items()))
w("Reading: the turn-of-month days did better than mid-month days in most Yahoo sub-periods, but the margin is small")
w("outside 2020 (0-4 pts, and reversed in 2015-19 and in the panel's 2022-24 half), the day-level ranking has no memory,")
w("and one event (March 2020) supplies about half of the month-end's lead. Treat the month-end's backtest lead as luck.")
w()

# ------------------------------------------------------------------------------------- 3. tranches
w("3. TRANCHED VERSIONS (K independent equal sub-books, each the full live rule on its own day; cost 0.20%/side)")
w("-" * 112)
w("universe      version                 days            CAGR   ex TR   NW t  maxDD d  pos mths  worst 12m  traded/yr  cost/yr  orders/yr  max tranche wt")
for u in UNIS:
    t = tra(u)
    show = ["K1 live month-end (L)", "K2 canonical", "K3 canonical", "K4 canonical", "K21 all offsets"]
    for cfg in show:
        r = t[t.config == cfg].iloc[0]
        lab = {"K1 live month-end (L)": "K1 month-end (live)", "K21 all offsets": "K21 all days (ref.)"}.get(cfg, cfg)
        mt = "" if not np.isfinite(r.final_max_tranche_weight) else f"{100 * r.final_max_tranche_weight:.0f}%"
        dl = "1..21" if cfg == "K21 all offsets" else str(r.offsets).replace(";", ",")
        w(f"{u[:12]:12s}  {lab:22s} {dl:15s} {pct(r.cagr):>6s} {pct(r.ex_nifty_tr, 1, True):>7s} {r.t_nw_ex_tr:5.2f} {pct(r.maxdd_daily):>7s} "
          f"{pct(r.pos_months_pct, 0):>7s} {pct(r.worst_12m):>9s} {r.traded_pct_pa:8.1f}x {pct(r.cost_pct_pa, 2):>7s} {r.sell_orders_pa + r.buy_orders_pa:9.0f}   {mt:>6s}")
    for k in ("K2", "K3", "K4"):
        ph = t[t.config.str.startswith(f"{k} phase")]
        w(f"{'':12s}  {k} all {len(ph):2d} phases        min/med/max CAGR {pct(ph.cagr.min())}/{pct(ph.cagr.median())}/{pct(ph.cagr.max())}  ex TR med {pct(ph.ex_nifty_tr.median(), 1, True)}"
          f"  maxDD worst/med {pct(ph.maxdd_daily.min())}/{pct(ph.maxdd_daily.median())}")
    f = off(u)[off(u).schedule != "L"]
    w(f"{'':12s}  K1 all 21 single days    min/med/max CAGR {pct(f.cagr.min())}/{pct(f.cagr.median())}/{pct(f.cagr.max())}  ex TR med {pct(f.ex_nifty_tr.median(), 1, True)}"
      f"  maxDD worst/med {pct(f.maxdd_daily.min())}/{pct(f.maxdd_daily.median())}")
w("Spread of CAGR across schedules (standard deviation, pts/yr) -- what tranching is for:")
for u in UNIS:
    t = tra(u)
    f = off(u)[off(u).schedule != "L"]
    sd = {k: 100 * t[t.config.str.startswith(f"{k} phase")].cagr.std() for k in ("K2", "K3", "K4")}
    w(f"   {UN[u]:28s} single day {100 * f.cagr.std():.1f} | K=2 {sd['K2']:.1f} | K=3 {sd['K3']:.1f} | K=4 {sd['K4']:.1f}")
w("Notes: canonical = the stagger the live engine would run, keeping the month-end tranche (K2 {11,L}, K3 {7,14,L},")
w("K4 {5,11,16,L}); phases = the same stagger shifted through the month; K21 = all 21 days (the luck-free reference).")
w("A tranched book's wealth is the average of its sub-books' wealth, so its long-run CAGR sits near the average day;")
w("'max tranche wt' shows how far the independent sub-books have drifted apart by the end of the window.")
_k = TRA[(TRA.cost == C) & TRA.config.str.match(r"K[234] ")]
_d = float((_k.cagr - _k.cagr_reequal_yearly).abs().max())
_mw = TRA[(TRA.cost == C) & (TRA.config == "K4 canonical")].final_max_tranche_weight
w(f"Re-equalising the sub-books every January changes CAGR by at most {100 * _d:.1f} pt (column cagr_reequal_yearly); K=4's")
w(f"largest sub-book ends at {100 * _mw.min():.0f}-{100 * _mw.max():.0f}% of the total (column final_max_tranche_weight).")
w("Turnover/cost % of equity is the same for every K; the order count scales with K (see section 6).")
w()

# ------------------------------------------------------------------------------------ 4. decision table
w("4. PRE-REGISTERED DECISION RULE -- K=4 {5,11,16,L} vs the 21 single days")
w("-" * 112)
w("(1) K=4 excess over NIFTY TR >= median single-day excess; (2) K=4 max drawdown (daily) no worse than the median day's.")
w("universe                     cost   median-day ex TR  K4 ex TR  (1)    median-day maxDD  K4 maxDD  (2)   BOTH   K4 DD vs month-end  K4 phases passing")
for u in UNIS:
    for c in (0.002, 0.0025):
        d = D[(u, c)]
        tag = "  <- PRIMARY" if (u, c) == ("pit_top150", 0.002) else ""
        w(f"{UN[u]:28s} {100 * c:.2f}%   {pct(d['median_single_ex_tr'], 2, True):>9s}      {pct(d['k4_ex_tr'], 2, True):>8s}  {'pass' if d['cond1'] else 'FAIL':5s}"
          f"    {pct(d['median_single_maxdd']):>9s}       {pct(d['k4_maxdd']):>8s}  {'pass' if d['cond2'] else 'FAIL':5s} {'PASS' if d['pass'] else 'FAIL':5s}"
          f"   {pct(d['k4_maxdd']):>7s} vs {pct(d['L_maxdd']):>7s}     {d['k4_phase_pass']}/{d['k4_phase_n']}{tag}")
w(f"RESULT: primary {'PASSES' if p150['pass'] else 'FAILS'} -> {verdict} (the rule's 'otherwise' branch).")
w("The primary misses by 0.15 pt/yr while every other universe passes and every top-150 K=4 phase passes; read it as")
w("'tranching is a wash on return and better on drawdown than a typical day', not as evidence against tranching.")
w("K=2 and K=3 canonical also pass on top-150 (+7.0 / +8.1 vs +6.7) -- noted, not used (they were not the pre-registered")
w("test, and picking them after seeing results would be exactly the timing-luck selection this study is about).")
w()

# --------------------------------------------------------------------------------------- 5. yearly
w("5. Rs2,00,000 EACH CALENDAR YEAR ON ITS OWN (cost 0.20%/side; K=4 = four equal Rs50,000 sub-books at the year start)")
w("-" * 112)
for u in ("pit_top150", "fo_panel", "fo_panel_fix"):
    y = YR[YR.universe == u]
    w(f"{UN[u]}:")
    w("year  months   K=4 -> Rs   pos m |  month-end -> Rs  pos m |  median day  worst day  best day | NIFTY  NIFTY TR")
    for _, r in y.iterrows():
        w(f"{r.year:4d}  {r.months:7s} {r.k4_end_value_on_2L / 1e5:7.2f}L  {r.k4_pos_months:>5s} | {r.live_L_end_value_on_2L / 1e5:13.2f}L  {r.live_L_pos_months:>5s} |"
          f" {r.single_median_end_value_on_2L / 1e5:9.2f}L {r.single_worst_end_value_on_2L / 1e5:9.2f}L {r.single_best_end_value_on_2L / 1e5:8.2f}L |"
          f" {r.nifty_end_value_on_2L / 1e5:5.2f}L {r.nifty_tr_end_value_on_2L / 1e5:6.2f}L")
    w()
w("Worst/best day columns show how much the same rule's year could differ purely by rebalance day (e.g. 2020 on")
w("top-150: Rs1.74L to Rs3.14L). K=4 sits near the median day in most years: it misses the month-end's lucky years")
w("(2011 Rs1.73L vs Rs1.96L, 2020 Rs2.25L vs Rs2.66L, 2025) and avoids its unlucky ones (2018-19, 2023 Rs3.21L vs Rs2.89L).")
w()

# ------------------------------------------------------------------------------------ 6. practicality
w("6. Rs2L PRACTICALITY (not in the backtest: integer shares, per-order charges)")
w("-" * 112)
k1o = L150.sell_orders_pa
k4o = k4_150.sell_orders_pa
w(f"Sell orders a year (exits + trims), top-150: month-end {k1o:.0f}, K=4 {k4o:.0f}; exits alone ~34 vs ~135. At ~Rs16 per scrip")
w(f"sold (typical DP charge incl. GST) that is ~Rs{16 * k1o:,.0f} vs Rs{16 * 135:,.0f}-{16 * k4o:,.0f} a year ({100 * 16 * k1o / 2e5:.2f}% vs "
  f"{100 * 16 * 135 / 2e5:.1f}-{100 * 16 * k4o / 2e5:.1f}% of Rs2L).")
w(f"Share prices today ({pr['asof']}, last valid Yahoo close, {pr['n_fo']} names in momentum_lab/fo_universe.txt): median Rs{pr['median_price']:,.0f};")
w(f"{len(pr['over_20k'])} names above Rs20,000 (cannot fill a K=1 slot: {', '.join(pr['over_20k'])});")
w(f"{len(pr['over_5k'])} names above Rs5,000 (cannot fill a K=4 slot: {', '.join(pr['over_5k'])}).")
w("At Rs2L a K=4 book would skip or badly under-fill those names and pay ~0.7-1.2%/yr more in DP charges -- a certain")
w("cost for a benefit (less luck) that does not raise the expected return. At Rs10L+ these frictions largely disappear.")
w()

# --------------------------------------------------------------------------------------- 7. caveats
w("7. BIASES AND CAVEATS")
w("-" * 112)
w("* Dead names: DHFL, PC Jeweller, Jet Airways, Reliance Capital, Vakrangee, Infibeam (2017-18) and Unitech, HDIL, Lanco,")
w("  IVRCL, Educomp, Pantaloon (2009-13) are missing from Yahoo, and the 'point-in-time' universes are drawn from 507")
w("  survivors (today's NIFTY 500 + 2021-26 F&O). Momentum buys such names in their run-up and eats the crash, so every")
w("  day's 2010-20 level is too high, mostly in 2011/2018-type years (round-3 estimate: a few pts/yr in those years). The")
w("  bias shifts all days and tranches alike, so the RELATIVE answer (luck share, tranche vs median day) is much less")
w("  affected; the missing crashes would land on whichever days held the names, i.e. add MORE timing luck, not less.")
w("  The survivorship-free panel (2022-26) shows the same picture: month-end above the median day by ~2 pts, K=4 at or")
w("  above the median day, shallower drawdown. Over the panel's exact months Yahoo top-100/150/200 median days made")
w(f"  {pct(PW['pit_top100'])} / {pct(PW['pit_top150'])} / {pct(PW['pit_top200'])} vs {pct(PW['fo_panel'])} on the panel: the Yahoo proxies are noisy, not systematically high, in 2022-26.")
w("* Panel: 2021-23 closes are put-call-parity derived; split_adjust misses bonuses/demergers. Primary panel run uses")
w("  split_adjust exactly as instructed; the pre-registered 'fixed' variant patches 19 artefact days to Yahoo returns")
w("  (GAIL, HINDPETRO, MOTHERSON x2, POWERGRID x2, PFC, RECLTD, IOC, ASTRAL, CONCOR, BERGEPAINT bonuses; SIEMENS,")
w("  TATAMOTORS, PEL demergers; RELIANCE/JFS special session; IRCTC split; TRENT) -- same conclusions. Panel opens differ")
w("  from Yahoo opens by ~0.3% (median) -- noise, used as is. Only 54 months: panel t-statistics are ~1.")
NEXA = int(len(R["EXA"][["date", "symbol"]].drop_duplicates()))
w(f"* Execution audit: {NEXA} traded name-days had an open more than 15% from that day's close; all opens lie inside the")
w("  day's high-low and most are real events (2024-06-04 election day, March 2020, Adani Feb 2023). A few early-year opens")
w("  equal the day's low after a >10% gap (UBL 2010-09-01 on the month-end schedule, BSOFT 2010/2012, STAR 2012-04-02,")
w("  ARE&M 2012-02-21) and may be bad prints; each moves one schedule by ~0.1-0.15 pt/yr. Nothing was cleaned after the run.")
w("* No taxes, integer shares or per-order charges in the backtest; idle cash earns 0; NIFTY TR = +1.3%/yr assumption.")
w("* The window starts 2010-03 so every schedule is in steady state; round-3's month-end figures (2010-02 start, fills at")
w("  the signal close) differ slightly for that reason and because fills here are at the next open.")
w()
w("8. DEVIATIONS / BUGS (logged after the first run)")
w("-" * 112)
w("* Run 1 applied the fo_panel_fix patch factor inverted ((1+r_ref)/(1+r_panel) instead of (1+r_panel)/(1+r_ref)),")
w("  which doubled the artefacts instead of removing them (caught because PFC 2023-09-21 showed -36% in the held-name")
w("  audit). Fixed in tt_lib.load_panel, with an assertion that every patched day now carries the reference return,")
w("  and everything was re-run (deterministic). Only the fo_panel_fix sensitivity changed; the decision lines for the")
w("  primary test and every other universe are identical in both runs (diffed). Run-1 log: run_tt_run1_buggy_fix.out.")
w()
w("9. FILES (all in this folder)")
w("-" * 112)
w("prereg.json            pre-registration (decision rule, schedules, universes, windows) written before any backtest")
w("tt_lib.py              data loading (reuses round-3 momlib cleaning / split_adjust; eng liquidity rank), engine, metrics")
w("validate_engine.py/.out  engine reproduces round-3 momlib.simulate(exec_lag=True) to 1e-16")
w("run_tt.py / run_tt.out every config; writes offsets.csv, tranches.csv, yearly_2L.csv, results.pkl")
w("offsets.csv            220 single-schedule runs (5 universes x 22 days x 2 costs), all metrics + rank among the 21 days")
w("tranches.csv           K=2/3/4 canonical + all phases + K=21 reference (260 configs) + month-end and median/worst/best")
w("                       single-day summary rows (row_type = summary)")
w("yearly_2L.csv          per-calendar-year value of Rs2L: K=4, month-end, median/worst/best day, NIFTY, NIFTY TR")
w("report.py / report.txt this report")
open(os.path.join(HERE, "report.txt"), "w").write("\n".join(L_) + "\n")
print("\n".join(L_))
