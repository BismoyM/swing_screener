"""
report.py -- builds report.txt (and summary.json for the structured return) from results.pkl.
  PYTHONDONTWRITEBYTECODE=1 HOME=/root/Bismoy_new/bismoy ../../../venv/bin/python3 report.py
"""
import json
import os
import pickle

import numpy as np
import pandas as pd

import momlib as ml

HERE = os.path.dirname(os.path.abspath(__file__))
R = pickle.load(open(os.path.join(HERE, "results.pkl"), "rb"))
G = R["grid"]
TRI = 0.013
OOS, INS, CMP = ("2010-01", "2020-12"), ("2021-01", "2026-10"), ("2022-02", "2026-08")
L = []


def w(s=""):
    L.append(s)


def pct(x, d=1, sign=False):
    if x is None or (isinstance(x, float) and not np.isfinite(x)):
        return "n/a"
    return f"{x * 100:+.{d}f}%" if sign else f"{x * 100:.{d}f}%"


def rs(x):
    return f"Rs{x / 1e5:.2f}L"


def pst(mon, a, b):
    t = ml.period(mon, a, b)
    s = ml.stats(t)
    n = ml.stats(t, "nifty")
    s["nifty_cagr"], s["nifty_total"] = n["cagr"], n["total"]
    return s


main, full = R["main"]["mon"], R["full"]["mon"]
so, si, sa = R["main"]["stats"]["oos"], R["main"]["stats"]["ins"], R["main"]["stats"]["all"]
yf = ml.yearly(main)
yfull = ml.yearly(full)
ypit = {k: ml.yearly(R["pit"][k]["mon"]) for k in (100, 150, 200)}
surv = R["surv"]
nifty_tri_oos = (1 + so["nifty_cagr"]) * (1 + TRI) - 1
pit_oos = {k: R["pit"][k]["stats"]["oos"] for k in (100, 150, 200)}
foliq = {k: R["fo_liq"][k]["stats"]["oos"] for k in (150, 200)}
bf = R["bench"]["fo"]
gstat = {}
for u in G.universe.unique():
    g = G[G.universe == u]
    gstat[u] = dict(n=len(g), beat=int(g.oos_beats_nifty.sum()),
                    beat_tri=int((g.oos_cagr > (1 + g.oos_nifty_cagr) * (1 + TRI) - 1).sum()),
                    med=float(g.oos_cagr.median()), lo=float(g.oos_cagr.min()), hi=float(g.oos_cagr.max()),
                    ins_med=float(g.ins_cagr.median()), dd_med=float(g.oos_maxdd.median()),
                    dd_worst=float(g.oos_maxdd.min()))
n_configs = len(G) + 1 + 2 + 4 + len(R["extra"])
_d = R["main"]["dly"]
_s = _d[(_d.index >= "2017-12-29") & (_d.index <= "2018-12-31")]
low18 = float(_s.min() / _s.iloc[0])
_inv = main[main.picks > 0]
newpm, costpm, costyr = float(_inv.new.mean()), float(_inv.cost.mean()), float(main.cost.sum() / len(main) * 12)
_stocks, _ = ml.load_panel()
_mem = _stocks.notna()
_mem.columns = [ml.RENAME.get(c, c) for c in _mem.columns]
_mem = _mem.T.groupby(level=0).any().T
from collections import Counter
_cnt, _tot, _nm = Counter(), 0, 0
for _m, _row in ml.period(main, *CMP).iterrows():
    if not _row["names"]:
        continue
    _i = _mem.index.searchsorted(pd.Timestamp(_row["rebalance"]), side="right") - 1
    for _sym in _row["names"].split(";"):
        _tot += 1
        if not _mem.iloc[_i].get(_sym, False):
            _nm += 1
            _cnt[_sym] += 1
nonmem_share, nonmem_top = _nm / _tot, _cnt.most_common(9)
pit_ins_full = pst(R["surv_mon"]["yahoo_pit_fo"], *INS)

# ------------------------------------------------------------------------------------------ header
w("MOMENTUM LONG-HISTORY TEST -- the exact live monthly momentum rule on 2010-2026 (research round 3)")
w("=" * 100)
w("Data: round3/yahoo_daily.pkl (Yahoo daily, auto-adjusted for splits AND dividends), 2009-01-02..2026-11-03")
w("      (incomplete 2026-11-04 row dropped). Survivorship-free reference for 2021-26: gamma_lab underlying panel")
w("      (split_adjust exactly as momentum_monthly.py) and momentum_enhance/adj_close.parquet.")
w("Pre-registration: prereg.json, written before any 2010-20 backtest. One logged deviation (D1, data cleaning,")
w("      decided from the data scan before any strategy result). Nothing was selected; the live rule is frozen.")
w(f"Configs run (all reported): {n_configs}  (robustness grid {len(G)} = 72 x 5 universes, plus raw-data run, 2 'F&O list")
w(f"      restricted to liquid names' runs, 4 survivorship runs, {len(R['extra'])} extra runs).")
w()

# ------------------------------------------------------------------------------------------ plain answer
w("PLAIN ANSWER")
w("-" * 100)
w(f"1. Passes its own bar, literally: on the F&O-name list (fo_symbols) the live rule made {pct(so['cagr'])}/yr over")
w(f"   Feb-2010..Dec-2020 after 0.20%/side costs vs NIFTY {pct(so['nifty_cagr'])}/yr (price index; ~{pct(nifty_tri_oos)} with")
w(f"   dividends). Rs2L compounded -> {rs(ml.CAPITAL * (1 + so['total']))} (NIFTY -> {rs(ml.CAPITAL * (1 + so['nifty_total']))}). 9 of 11 calendar years")
w("   positive. Every one of the 72 parameter variants also beats NIFTY on that list.")
w("2. But that list is badly biased in the old years. It is 'names that were F&O in 2021-26', so in 2010-20 it")
w("   contains future winners that were small then (21% of the picks were outside the 200 most-traded names at the")
w("   time: PGEL, KEI, DEEPAKNTR, ASTRAL, UNOMINDA, JSL ...) and none of the names that crashed and died. Measured where")
w(f"   it can be measured (2022-26), the static list inflates the rule by ~{100 * (surv['yahoo_static_fo']['cagr'] - surv['yahoo_pit_fo']['cagr']):.0f} points a year:")
w(f"   {pct(surv['yahoo_static_fo']['cagr'])}/yr on the static list vs {pct(surv['yahoo_pit_fo']['cagr'])}/yr with the real month-by-month F&O list and")
w(f"   {pct(surv['panel_adj_close']['cagr'])}/yr on the survivorship-free panel. Only {pct(surv['pick_overlap_static_vs_pit'], 0)} of the picks were the same.")
w(f"3. Bias-reduced 2010-20 estimates (point-in-time liquidity universes): {pct(pit_oos[100]['cagr'])} (top-100 names),")
w(f"   {pct(pit_oos[150]['cagr'])} (top-150), {pct(pit_oos[200]['cagr'])} (top-200); F&O list restricted to names liquid at the time:")
w(f"   {pct(foliq[150]['cagr'])} / {pct(foliq[200]['cagr'])}. These still miss the dead names (2018: DHFL, PC Jeweller, Vakrangee,")
w("   Infibeam, Jet Airways; 2010-13 realty/infra), which were exactly the kind of stocks momentum buys before they")
w("   crash, so the truth is probably a little lower again.")
w(f"4. Verdict: a REAL but much SMALLER long-run edge, not a 2023-25 accident and not the 27%/yr the static list shows.")
w(f"   Best guess for 2010-20: roughly 12-19%/yr (central ~15%) vs NIFTY ~{pct(nifty_tri_oos)} with dividends, i.e. about")
w("   +3 to +4 points a year central (plausible range ~0 to +8). The edge comes in bursts: strong bull years (2010,")
w("   2012, 2014, 2017, 2020, 2021, 2023, 2024) make all the money; 2011, 2013, 2015-16, 2018-19, 2022 and 2026 were")
w("   flat or losing (2025: +7% to +24% depending on the universe). The 2023-25 figures already quoted (3.09L, 2.60L,")
w("   2.48L) come from the survivorship-free panel, so they are not inflated -- they were simply unusually good years")
w("   (avg ~+36%/yr vs ~15%/yr long-run). Do not extrapolate them.")
w(f"5. It does NOT meet the 70%-win goal and never did: {pct(so['win_picks'], 0)} of stock-months win (random picks from the same")
w(f"   list in the same months: {pct(bf['rnd_win_picks'], 0)}); round-trip trades win {pct(R['main']['trades']['oos']['win'], 0)}. Profit comes from size: winning")
w(f"   trades average {pct(R['main']['trades']['oos']['avg_win'], 0, True)}, losers {pct(R['main']['trades']['oos']['avg_loss'], 0, True)}. Positive months: {pct(so['pos_m'], 0)} of all months")
w(f"   ({pct(so['pos_inv'], 0)} of invested months; ~{100 - round(100 * so['invested'] / so['months'])}% of months are spent in cash at zero).")
w(f"6. Risk: worst drawdown {pct(so['maxdd_d'], 0)} on daily marks (Jan-Oct 2018), {pct(so['maxdd_m'], 0)} month-end; worst 12 months")
w(f"   {pct(so['worst12'], 0)} (to {so['worst12_end']}). Rs2L started in Jan-2018 was {rs(ml.CAPITAL * low18)} at the Oct-2018 low ({rs(yf.loc['2018', '2L_becomes'])} at year-end).")
nf_, nf2_ = R["extra"]["no_filter_fo"]["stats"]["oos"], R["extra"]["no_filter_pit_top150"]["stats"]["oos"]
_c = sorted([100 * (nf_['cagr'] - so['cagr']), 100 * (nf2_['cagr'] - pit_oos[150]['cagr'])])
w(f"   The 200-day filter is a brake, not an engine: in 2010-20 it cost {_c[0]:.0f}-{_c[1]:.0f} points/yr but held the worst")
w(f"   month-end drawdown at ~{pct(so['maxdd_m'], 0)} instead of {pct(nf_['maxdd_m'], 0)} to {pct(nf2_['maxdd_m'], 0)}.")
w()

# ------------------------------------------------------------------------------------------ 1 rule
w("1. THE RULE (exactly momentum_lab/momentum_paper.py)")
w("-" * 100)
w("At the last trading day of each month: rank the universe by trailing 252-session return (product of daily returns")
w("over the last 253 rows, closes forward-filled up to 3 sessions, split-like one-day drops >25% neutralised);")
w("eligible = >=95% non-missing closes in the window and a close today. If NIFTY closes above its 200-session")
w("average, hold the top 10 at equal weight (each sized to equity/10; a kept name is re-weighted only if >5% off);")
w("otherwise 100% cash earning nothing. Fills at that close. 0.20% of traded value per side on every buy, sell,")
w("trim and top-up. A held name with no price later is valued at its last close (no look-ahead exclusion).")
w("Engine check: in reference mode it reproduces research_lab/intraday_3y/momentum_monthly_fo.csv to 1e-16; live")
w("accounting on the same panel differs by 0.14 pts/month on average (eligibility, split handling, re-weight band).")
w()

# ------------------------------------------------------------------------------------------ 2 results
w("2. RESULTS -- live rule, fo_symbols universe (281 Yahoo tickers incl. renames; HDFC, IDFC, MINDTREE, PEL, GUJGASLTD")
w("   have no Yahoo history and are absent)")
w("-" * 100)
w(f"{'period':22}{'months':>7}{'invested':>9}{'CAGR':>8}{'Rs2L->':>10}{'NIFTY':>8}{'maxDD m':>9}{'maxDD d':>9}{'worst12':>9}"
  f"{'pos m':>7}{'win pk':>8}{'PF':>6}")
for name, s in (("2010-02..2020-12 (OOS)", so), ("2021-01..2026-10 (IS)", si), ("2010-02..2026-10 (all)", sa)):
    w(f"{name:22}{s['months']:>7}{s['invested']:>9}{pct(s['cagr']):>8}{rs(ml.CAPITAL * (1 + s['total'])):>10}"
      f"{pct(s['nifty_cagr']):>8}{pct(s['maxdd_m'], 0):>9}{pct(s['maxdd_d'], 0):>9}{pct(s['worst12'], 0):>9}"
      f"{pct(s['pos_m'], 0):>7}{pct(s['win_picks'], 0):>8}{s['pf']:>6.2f}")
w("NIFTY = NIFTY 50 price index over the same months (Yahoo closes for stocks include dividends; NIFTY TRI ~ +1.3%/yr).")
w(f"The IS row uses the same static list; with the real month-by-month F&O list 2021-01..2026-10 the rule made {pct(pit_ins_full['cagr'])}/yr.")
w()
w("Calendar years, Rs2L afresh each year (not compounded). 'pos m' = positive months / months. 2010 = Feb-Dec, 2026 =")
w("Jan-Oct. Right-hand columns: the same rule on bias-reduced universes, for comparison.")
w(f"{'year':6}{'mths':>5}{'inv':>4}{'picks':>6}{'win%':>6}{'pos m':>7}{'return':>8}{'Rs2L->':>10}{'NIFTY':>8} |"
  f"{'full':>7}{'PIT100':>8}{'PIT150':>8}{'PIT200':>8}{'PIT F&O':>8}{'panel':>7}")
yp = surv["yearly"]
for y, r in yf.iterrows():
    def g(t):
        return f"{t.loc[y, 'return%']:+.0f}%" if y in t.index else "   -"
    w(f"{y:6}{int(r['months']):>5}{int(r['invested']):>4}{int(r['picks']):>6}{r['win_picks%']:>6.0f}{str(int(r['pos_months'])) + '/' + str(int(r['months'])):>7}"
      f"{r['return%']:>+7.1f}%{rs(r['2L_becomes']):>10}{r['nifty%']:>+7.1f}% |{g(yfull):>7}{g(ypit[100]):>8}{g(ypit[150]):>8}"
      f"{g(ypit[200]):>8}{g(yp['yahoo_pit_fo']):>8}{g(yp['panel_split_adjust_reference']):>7}")
w("full = static full list (F&O names + today's NIFTY 500); PITk = point-in-time top-k by 6-month traded value;")
w("PIT F&O = Yahoo prices with the real month-by-month F&O list (2021+); panel = survivorship-free panel (2022+, the")
w("numbers quoted earlier: 3.09L / 2.60L / 2.48L).")
w()

sf, sfi = R["full"]["stats"]["oos"], R["full"]["stats"]["ins"]
w("2b. Same rule, static FULL list (F&O names + today's NIFTY 500, 507 tickers) -- even more look-ahead")
w(f"    2010-20: CAGR {pct(sf['cagr'])}, Rs2L -> {rs(ml.CAPITAL * (1 + sf['total']))}, maxDD {pct(sf['maxdd_m'], 0)} (daily {pct(sf['maxdd_d'], 0)}), worst 12m {pct(sf['worst12'], 0)}, "
  f"win picks {pct(sf['win_picks'], 0)}, positive months {pct(sf['pos_m'], 0)}")
w(f"    2021-26: CAGR {pct(sfi['cagr'])}, Rs2L -> {rs(ml.CAPITAL * (1 + sfi['total']))}, maxDD {pct(sfi['maxdd_m'], 0)}, win picks {pct(sfi['win_picks'], 0)}")
w(f"{'year':6}{'mths':>5}{'inv':>4}{'picks':>6}{'win%':>6}{'pos m':>7}{'return':>8}{'Rs2L->':>10}{'NIFTY':>8}")
for y, r in yfull.iterrows():
    w(f"{y:6}{int(r['months']):>5}{int(r['invested']):>4}{int(r['picks']):>6}{r['win_picks%']:>6.0f}{str(int(r['pos_months'])) + '/' + str(int(r['months'])):>7}"
      f"{r['return%']:>+7.1f}%{rs(r['2L_becomes']):>10}{r['nifty%']:>+7.1f}%")
w()

# ------------------------------------------------------------------------------------------ 3 survivorship
w("3. SURVIVORSHIP AND LOOK-AHEAD")
w("-" * 100)
w(f"3a. Measured, common months {CMP[0]}..{CMP[1]} (55 months, 39 invested):")
w(f"{'variant':44}{'CAGR':>8}{'total':>9}{'maxDD':>8}{'win pk':>8}   EW universe")
lab = {"yahoo_static_fo": "Yahoo, static fo_symbols list (as in sec. 2)", "yahoo_pit_fo": "Yahoo, real month-by-month F&O list",
       "panel_adj_close": "panel adj_close (survivorship-free)", "panel_split_adjust_live": "panel split_adjust, live accounting",
       "panel_split_adjust_reference": "panel split_adjust, reference (quoted)"}
for k, v in lab.items():
    s = surv[k]
    ew = surv["ew"].get(k)
    w(f"{v:44}{pct(s['cagr']):>8}{pct(s['total'], 0):>9}{pct(s['maxdd'], 0):>8}{pct(s['win_picks'], 0):>8}   {pct(ew) if ew is not None else ''}")
w(f"NIFTY same months: {pct(surv['yahoo_static_fo']['nifty_cagr'])}/yr. Pick overlap static vs real F&O list: {pct(surv['pick_overlap_static_vs_pit'], 0)}. {pct(nonmem_share, 0)} of the")
w(f"static-list picks in these months were NOT F&O stocks when picked ({', '.join(s for s, _ in nonmem_top)} ...).")
w(f"-> the static list adds ~{100 * (surv['yahoo_static_fo']['cagr'] - surv['yahoo_pit_fo']['cagr']):.0f} points/yr to the rule and ~{100 * (surv['ew']['yahoo_static_fo'] - surv['ew']['yahoo_pit_fo']):.0f} points/yr to the average stock even inside")
w("   the period the list was drawn from (names that joined F&O in 2024-25 after big runs -- defence, rail, PSU -- are")
w("   in it from 2021). Yahoo vs panel on the same real list: another ~3 pts (dividends, the panel's 12-month F&O")
w("   tenure requirement, PCP noise in 2021-23).")
w()
w("3b. 2010-20 -- the list is drawn from 1-16 years later, so the bias should be larger than in 3a. Estimates:")
w(f"{'universe':52}{'CAGR':>8}{'Rs2L->':>10}{'maxDD m':>9}{'EW univ':>9}")
w(f"{'static fo_symbols (the bar)':52}{pct(so['cagr']):>8}{rs(ml.CAPITAL * (1 + so['total'])):>10}{pct(so['maxdd_m'], 0):>9}{pct(bf['oos']['ew_all']):>9}")
w(f"{'static full list (F&O + today NIFTY 500)':52}{pct(R['full']['stats']['oos']['cagr']):>8}{rs(ml.CAPITAL * (1 + R['full']['stats']['oos']['total'])):>10}"
  f"{pct(R['full']['stats']['oos']['maxdd_m'], 0):>9}{pct(R['bench']['full']['oos']['ew_all']):>9}")
for k in (200, 150):
    s = foliq[k]
    w(f"{'fo_symbols AND top-' + str(k) + ' by traded value at the time':52}{pct(s['cagr']):>8}{rs(ml.CAPITAL * (1 + s['total'])):>10}{pct(s['maxdd_m'], 0):>9}{'':>9}")
for k in (200, 150, 100):
    s = pit_oos[k]
    w(f"{'point-in-time top-' + str(k) + ' by traded value (any name)':52}{pct(s['cagr']):>8}{rs(ml.CAPITAL * (1 + s['total'])):>10}{pct(s['maxdd_m'], 0):>9}{pct(R['pit'][k]['ew']['oos']['ew_all']):>9}")
w(f"{'NIFTY 50 price index (TRI ~ +1.3%/yr)':52}{pct(so['nifty_cagr']):>8}{rs(ml.CAPITAL * (1 + so['nifty_total'])):>10}{pct(so['nifty_maxdd_m'], 0):>9}")
pr = R["pick_liq_rank"].set_index("month")
x = ml.period(pr, *OOS)["liq_rank"]
w(f"Static-list picks 2010-20 outside the top-100 / 150 / 200 most-traded names at the time: {pct(float((x > 100).mean()), 0)} /"
  f" {pct(float((x > 150).mean()), 0)} / {pct(float((x > 200).mean()), 0)} (median rank {x.median():.0f}).")
cal = surv["liq_calibration"]
w(f"Proxy check 2021-26: of the top-150 by traded value {pct(cal.loc[150, 'share_of_topk_in_fo'], 0)} were really F&O, and {pct(cal.loc[150, 'share_of_fo_in_topk'], 0)} of F&O names were")
w(f"in the top-150 (top-200: {pct(cal.loc[200, 'share_of_topk_in_fo'], 0)} / {pct(cal.loc[200, 'share_of_fo_in_topk'], 0)}). On {CMP[0]}..{CMP[1]} the proxies gave "
  f"{pct(ml.stats(ml.period(R['pit'][100]['mon'], *CMP))['cagr'])} / {pct(ml.stats(ml.period(R['pit'][150]['mon'], *CMP))['cagr'])} / "
  f"{pct(ml.stats(ml.period(R['pit'][200]['mon'], *CMP))['cagr'])}")
w(f"(top-100/150/200) vs {pct(surv['yahoo_pit_fo']['cagr'])} with the real list -- so the proxies are noisy, not systematically high:")
w("a top-10 portfolio depends on which 10 extreme names are in the pool.")
w()
w("3c. What cannot be measured with local data: F&O names that died, merged or were dropped before 2021 are in none")
w("of the lists. In 2010-20 these include classic momentum-then-crash names (2017-18: DHFL, PC Jeweller, Vakrangee,")
w("Infibeam, Jet Airways, Reliance Capital; 2009-13: Unitech, HDIL, Lanco, IVRCL, Educomp, Pantaloon ...). A true")
w("point-in-time book would have held some of them in their run-up and taken their crash, mostly in years that are")
w("already weak here (2011, 2018). Expect the bias-reduced numbers above to be a few points/yr too high, concentrated")
w("in those years. No local data (bhavcopies, constituent histories) exists before 2021 to measure it.")
w()

# ------------------------------------------------------------------------------------------ 4 decomposition
w("4. WHERE THE RETURN COMES FROM (2010-20 / 2021-26, CAGR, no-skill benchmarks on the same universe)")
w("-" * 100)
for uname, key in (("static fo_symbols", "fo"), ("static full", "full")):
    b = R["bench"][key]
    w(f"{uname}:")
    for per in ("oos", "ins"):
        x = b[per]
        w(f"  {'2010-20' if per == 'oos' else '2021-26'}: rule {pct(x['strat'])} | equal-weight universe {pct(x['ew_all'])}, with the 200-dma cash "
          f"filter {pct(x['ew_on'])} | random 10 names + filter + same costs: median {pct(x['rnd_med'])} (5-95%: {pct(x['rnd_p05'])}..{pct(x['rnd_p95'])}),"
          f" rule beats {pct(x['pct_rnd_below'], 0)} of 1000 | NIFTY {pct(x['nifty'])}, NIFTY with filter {pct(x['nifty_on'])}")
for k in (100, 150, 200):
    e = R["pit"][k]["ew"]
    w(f"PIT top-{k}: 2010-20 rule {pct(pit_oos[k]['cagr'])} | EW universe {pct(e['oos']['ew_all'])}, with filter {pct(e['oos']['ew_on'])} | random-10 median {pct(e['oos']['rnd_med'])}")
nf = R["extra"]["no_filter_fo"]["stats"]
nf2 = R["extra"]["no_filter_pit_top150"]["stats"]
w(f"Without the 200-dma filter: fo list {pct(nf['oos']['cagr'])} (2010-20, maxDD {pct(nf['oos']['maxdd_m'], 0)}), {pct(nf['ins']['cagr'])} (2021-26); "
  f"PIT top-150 {pct(nf2['oos']['cagr'])} (maxDD {pct(nf2['oos']['maxdd_m'], 0)}).")
w("Reading: (i) the universe itself ran far ahead of NIFTY in 2010-20 (EW 20% vs 10%) -- that is the look-ahead;")
w("(ii) the 200-dma filter LOST money for the index and the average stock in 2010-20 (whipsaws) -- it is a drawdown")
w("brake, not a return source; (iii) the ranking adds a lot over random picks from the same pool with the same timing")
w("on every universe -- that part is the genuine momentum effect, but it is also where the missing crash names hurt.")
w()

# ------------------------------------------------------------------------------------------ 5 robustness
w("5. ROBUSTNESS -- report only, nothing selected (robustness_grid.csv has every config)")
w("-" * 100)
w(f"{'universe':12}{'configs':>8}{'beat NIFTY':>11}{'beat +1.3%':>11}{'2010-20 CAGR median [min..max]':>34}{'2021-26 med':>12}{'maxDD med/worst':>17}")
for u, s in gstat.items():
    w(f"{u:12}{s['n']:>8}{s['beat']:>11}{s['beat_tri']:>11}{pct(s['med']):>14} [{pct(s['lo'])}..{pct(s['hi'])}]".ljust(66)
      + f"{pct(s['ins_med']):>12}{pct(s['dd_med'], 0):>9}/{pct(s['dd_worst'], 0)}")
w()
w("One change at a time from the live rule (2010-20 CAGR / maxDD / worst 12m ; 2021-26 CAGR):")
base = dict(lookback=252, top=10, cost=0.002, rebalance="last", ma=200)
for u in ("fo", "pit_top150"):
    g = G[G.universe == u]
    w(f"  {u}:")
    for k, vals in (("lookback", [126, 189, 252]), ("top", [5, 10, 20]), ("cost", [0.002, 0.004]),
                    ("rebalance", ["last", "first"]), ("ma", [200, 100])):
        parts = []
        for v in vals:
            q = dict(base)
            q[k] = v
            m = g
            for kk, vv in q.items():
                m = m[m[kk] == vv]
            r = m.iloc[0]
            lab_v = {126: "6m", 189: "9m", 252: "12m"}.get(v, v) if k == "lookback" else v
            parts.append(f"{lab_v}: {pct(r.oos_cagr)}/{pct(r.oos_maxdd, 0)}/{pct(r.oos_worst12, 0)} ; {pct(r.ins_cagr)}")
        w(f"    {k:10} " + "   ".join(parts))
w("Extra runs (fo list):")
for k, lab_e in (("reference_accounting", "reference accounting (p2p momentum, next-price look-ahead, cost on names changed)"),
                 ("exec_next_open", "signal at month-end close, execute at next session's open"),
                 ("full_reweight", "re-weight every name to exactly 1/10 monthly (no 5% band)"),
                 ("cash_6pct", "idle cash earns 6%/yr (information only)"),
                 ("no_filter_fo", "no 200-dma filter (always invested)"),
                 ("no_filter_pit_top150", "no filter, PIT top-150 universe")):
    s = R["extra"][k]["stats"]
    w(f"  {lab_e:84} 2010-20 {pct(s['oos']['cagr'])}  2021-26 {pct(s['ins']['cagr'])}")
s = R["raw"]["stats"]
w(f"  {'uncleaned Yahoo data (only rows dropped)':84} 2010-20 {pct(s['oos']['cagr'])}  2021-26 {pct(s['ins']['cagr'])}")
w("Within any one universe the result is not fragile (lookback, size, cost, timing, filter all move it by a few")
w("points). The big lever is the universe -- i.e. the bias -- not the parameters.")
w()

# ------------------------------------------------------------------------------------------ 6 drawdowns
w("6. DRAWDOWNS AND WORST 12 MONTHS (2010-20)")
w("-" * 100)
w(f"{'':28}{'maxDD month-end':>16}{'maxDD daily':>13}{'worst 12m':>11}{'ending':>9}{'worst month':>13}")
w(f"{'rule, static fo list':28}{pct(so['maxdd_m'], 1):>16}{pct(so['maxdd_d'], 1):>13}{pct(so['worst12'], 1):>11}{so['worst12_end']:>9}{pct(so['worst_m'], 1):>13}")
for k in (150, 100):
    s = pit_oos[k]
    w(f"{'rule, PIT top-' + str(k):28}{pct(s['maxdd_m'], 1):>16}{pct(s['maxdd_d'], 1):>13}{pct(s['worst12'], 1):>11}{s['worst12_end']:>9}{pct(s['worst_m'], 1):>13}")
w(f"{'NIFTY 50':28}{pct(so['nifty_maxdd_m'], 1):>16}{'':>13}{pct(so['nifty_worst12'], 1):>11}")
w("The deepest fall was Jan-Oct 2018 (midcap crash; the filter stayed risk-on most of the year). The 200-dma filter")
w("kept the book in cash for most of 2011, Sep-2015..May-2016, Mar-Jul 2020, Jan-Apr 2025 and Mar-Oct 2026.")
w()

# ------------------------------------------------------------------------------------------ 7 win rate
w("7. THE OWNER'S 70%-WIN GOAL")
w("-" * 100)
for name, key in (("static fo", "main"), ("static full", "full")):
    for per in ("oos", "ins"):
        t = R[key]["trades"][per]
        w(f"  {name:12} {'2010-20' if per == 'oos' else '2021-26'}: {t['n']} round-trip trades, win {pct(t['win'], 0)}, avg {pct(t['avg'], 1, True)},"
          f" median {pct(t['med'], 1, True)}, avg win {pct(t['avg_win'], 1, True)}, avg loss {pct(t['avg_loss'], 1, True)}")
for k in (150, 100):
    t = R["pit"][k]["trades"]["oos"]
    w(f"  PIT top-{k:<4} 2010-20: {t['n']} round-trip trades, win {pct(t['win'], 0)}, avg {pct(t['avg'], 1, True)}, avg win {pct(t['avg_win'], 1, True)}, avg loss {pct(t['avg_loss'], 1, True)}")
w(f"Stock-month win rate {pct(so['win_picks'], 0)} vs {pct(bf['rnd_win_picks'], 0)} for random names in the same months: the hit rate is mostly the market,")
w("the edge is in the size of the winners. This is the opposite profile to the 70%-win intraday ideas that failed:")
w("a ~55% win rate with winners 2-3x the losers. It will not reach 70% wins; it can make real money.")
w()

# ------------------------------------------------------------------------------------------ 8 last 3 years
w("8. LAST 3 YEARS + 2026 -- trades and profit on Rs2L (each year afresh)")
w("-" * 100)
w(f"{'year':6}{'static fo (Yahoo)':>26}{'real F&O list (Yahoo)':>26}{'survivorship-free panel':>27}{'NIFTY':>8}")
for y in ("2023", "2024", "2025", "2026"):
    def cell(t):
        if y not in t.index:
            return "-"
        r = t.loc[y]
        return f"{int(r['picks'])}pk {r['win_picks%']:.0f}% {r['return%']:+.0f}% {rs(r['2L_becomes'])}"
    w(f"{y:6}{cell(yp['yahoo_static_fo']):>26}{cell(yp['yahoo_pit_fo']):>26}{cell(yp['panel_split_adjust_reference']):>27}{yf.loc[y, 'nifty%']:>+7.1f}%")
w("pk = stock-month picks, % = winning picks. 2026 = Jan-Oct (panel Jan-Sep); the book has been in cash since the")
w("end of Feb 2026 (NIFTY below its 200-day average), as the live paper engine also shows for Nov 2026.")
w()

# ------------------------------------------------------------------------------------------ 9 data
lg = R["clean_log"]
w("9. DATA CLEANING (prereg steps 1-6) AND AUDIT")
w("-" * 100)
w(f"Rows dropped (<50% coverage): {', '.join(lg['dropped_rows'])}. Stale zero-volume fills set missing: {lg['stale_cells']} cells")
w("(e.g. WHIRLPOOL/NESTLEIND/ABBOTINDIA had a frozen 2009 price followed by a 2.9x-6.7x jump on 2010-01-08 that would")
w("have topped the 2010 rankings; FSL frozen 2015-17). Spikes removed: " + ", ".join(f"{s} {d}" for s, d, _ in lg["spikes"]) + ".")
w("Level shifts neutralised (Yahoo year-start adjustment glitches, a mis-adjusted demerger, unadjusted demergers):")
w("  " + ", ".join(f"{s} {d} x{r}" for s, d, r in lg["level_shifts"]))
w("Yahoo vs the exchange panel 2021-26 (33 name-days differing by >8%): the Yahoo-side errors were exactly these")
w("artefacts; the rest were panel errors (2021-22 put-call-parity closes, 3 bad panel adjustments).")
w(f"Cleaning matters little for the bar: uncleaned 2010-20 {pct(R['raw']['stats']['oos']['cagr'])} vs cleaned {pct(so['cagr'])}.")
w(f"Audit: {len(R['audit'])} one-day moves beyond 15% hit held names (audit_big_moves_in_held_names.csv); all look genuine (20%")
w("circuit days, the 2024-06-04 election-day crash, results days); none reverses or matches a corporate action.")
w("None was cleaned after the run.")
w()

# ------------------------------------------------------------------------------------------ 10 capital
w("10. CAPITAL NOTE FOR Rs2L")
w("-" * 100)
w(f"Cash product, no margin: 10 slots of ~Rs20,000. Turnover ~{newpm:.1f} names a month (~{2 * newpm / 10:.0%} of the book bought+sold), so")
w(f"cost ~{costpm:.2%} per invested month, ~{costyr:.1%}/yr in total at 0.2%/side (DP charges of ~Rs15 per sold scrip are ~0.08% of a")
w("Rs20k slot -- 0.2%/side is about right at this size; 0.4%/side costs ~2 pts/yr). Integer shares: seven F&O names")
w("cost more than a Rs20k slot today (MRF, BOSCHLTD, PAGEIND, HONAUT, POWERINDIA, ABBOTINDIA, SHREECEM) and would have")
w("to be skipped or the capital raised. Gains are short-term for tax (20% STCG since")
w("Jul-2024) -- a material drag that none of these numbers include. Idle cash in a liquid fund (~6%) would add")
w(f"~{pct(R['extra']['cash_6pct']['stats']['oos']['cagr'] - so['cagr'], 0)}/yr (2010-20 CAGR {pct(R['extra']['cash_6pct']['stats']['oos']['cagr'])}).")
w()
w("11. FILES (all in this folder)")
w("-" * 100)
w("prereg.json            pre-registration + logged deviation")
w("momlib.py, run_all.py  data cleaning, live-rule simulator, every run; report.py builds this file")
w("monthly.csv            live rule, fo list, every month 2010-02..2026-10: picks, winners, return, value on Rs2L, names")
w("yearly_fo.csv, yearly_full.csv, yearly_pit_top{100,150,200}.csv   calendar-year tables")
w("picks_fo.csv, trades_fo.csv   every stock-month pick and every round-trip trade (fo list)")
w("robustness_grid.csv    360 configs (72 x 5 universes); audit_big_moves_in_held_names.csv; results.pkl; run_all.out")

open(os.path.join(HERE, "report.txt"), "w").write("\n".join(L) + "\n")

# ------------------------------------------------------------------------------------------ summary.json
def block(s, mon, a, b):
    t = ml.period(mon, a, b)
    y = ml.yearly(t)
    return dict(trades=int(s["picks"]), win=round(100 * s["win_picks"], 1), net=float(y["pnl_on_2L"].sum()),
                return_pct=round(100 * s["cagr"], 1), max_dd=round(100 * s["maxdd_m"], 1),
                months_pos_pct=round(100 * s["pos_m"], 1), pf=round(s["pf"], 2),
                worst_month=round(100 * s["worst_m"], 1))


yearly = []
for y, r in yf.iterrows():
    note = [f"NIFTY {r['nifty%']:+.1f}%", f"{int(r['invested'])}/{int(r['months'])} months invested"]
    if y == "2010":
        note.insert(0, "partial: Feb-Dec")
    if y == "2026":
        note.insert(0, "partial: Jan-Oct, cash since Mar")
    note.append(f"PIT-proxy top150 {ypit[150].loc[y, 'return%']:+.0f}%")
    if y in yp["yahoo_pit_fo"].index:
        note.append(f"real F&O list {yp['yahoo_pit_fo'].loc[y, 'return%']:+.0f}%")
    if y in yp["panel_split_adjust_reference"].index:
        note.append(f"survivorship-free panel {yp['panel_split_adjust_reference'].loc[y, 'return%']:+.0f}%")
    yearly.append(dict(year=y, trades=int(r["picks"]), win=float(r["win_picks%"]), net=float(r["pnl_on_2L"]),
                       end_value_on_2L=float(r["2L_becomes"]), note="; ".join(note)))
summ = dict(configs_tested=n_configs, in_sample=block(si, main, *INS), out_of_sample=block(so, main, *OOS),
            yearly=yearly, passes_own_bar=bool(so["total"] > so["nifty_total"]),
            pit_ins=dict(cagr=pit_ins_full["cagr"], total=pit_ins_full["total"]))
json.dump(summ, open(os.path.join(HERE, "summary.json"), "w"), indent=1)
print("\n".join(L))
print(json.dumps(summ, indent=1)[:3000])
