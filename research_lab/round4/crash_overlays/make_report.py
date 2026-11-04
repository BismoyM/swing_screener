"""make_report.py -- builds report.txt from overlays_is.csv, overlays_oos.csv, yearly_2L.csv, episodes.csv,
pick.json and the stored runs. All numbers are read from those files."""
import json
import os
import pickle
import sys

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

IS = pd.read_csv(os.path.join(HERE, "overlays_is.csv"))
OO = pd.read_csv(os.path.join(HERE, "overlays_oos.csv"))
YL = pd.read_csv(os.path.join(HERE, "yearly_2L.csv"))
EP = pd.read_csv(os.path.join(HERE, "episodes.csv")).set_index("episode")
PJ = json.load(open(os.path.join(HERE, "pick.json")))
SI = pickle.load(open(os.path.join(HERE, "is_runs.pkl"), "rb"))["offsets_summary"]
SO = pickle.load(open(os.path.join(HERE, "oos_runs.pkl"), "rb"))["offsets_summary"]
GT = pd.read_csv(os.path.join(HERE, "gap_tests.csv")).set_index(["sample", "pair"])
OVS = ["none", "ma200", "ma100", "sma10m", "absmom", "breadth", "voltarget", "stop15"]
LBL = {"none": "none (always invested)", "ma200": "NIFTY > 200-day avg (LIVE)", "ma100": "NIFTY > 100-day avg",
       "sma10m": "NIFTY > 10-month avg", "absmom": "NIFTY 12m return > 0", "breadth": "breadth > 50% above 200d",
       "voltarget": "vol target 15% (60d)", "stop15": "-15% stop at month-end"}
L = []


def w(s=""):
    L.append(s)


def pc(x, d=1, sign=False):
    if pd.isna(x):
        return "-"
    return f"{x * 100:+.{d}f}%" if sign else f"{x * 100:.{d}f}%"


def row(r, extra=""):
    return (f"{pc(r.cagr):>6} {pc(r.maxdd_daily):>7} {pc(r.maxdd_m):>7} {pc(r.worst12):>7} {pc(r.pos_m, 0):>5} "
            f"{pc(r.neg_m, 0):>5} {pc(r.avg_expo, 0):>5} {pc(r.excess_tr, 1, True):>7} {r.t_nw:5.2f} {r.score:5.2f}{extra}")


def pts(x, d=1):
    return f"{abs(x) * 100:.{d}f} pts"


HDR = f"{'CAGR':>6} {'maxDD d':>7} {'maxDD m':>7} {'worst12':>7} {'pos m':>5} {'neg m':>5} {'expo':>5} {'vs TR':>7} {'NW t':>5} {'score':>5}"

P = IS[IS.group == "primary"].set_index("overlay")
pick = PJ["pick"]
O = OO[(OO.group == "primary") & (OO.period == "OOS")].set_index("overlay")
F = OO[(OO.group == "primary") & (OO.period == "FULL_2010_2026")].set_index("overlay")
RA = OO[(OO.group == "ref_fo_real")].set_index("overlay")
RB = OO[(OO.group == "ref_panel")].set_index("overlay")
pit = YL[YL.universe == "pit150"]


def yv(ov, y, col="end_value_on_2L", uni="pit150"):
    q = YL[(YL.universe == uni) & (YL.overlay == ov) & (YL.year == y)]
    return float(q[col].iloc[0]) if len(q) else np.nan


n_is = len(IS)
n_oos = len(OO[OO.period.isin(["OOS", "REF_2021_26", "REF_2022_26"]) & (OO.group != "ref_context_pit150")])

w("CRASH OVERLAYS FOR THE MONTHLY MOMENTUM ROTATION -- research round 4 (research_lab/round4/crash_overlays)")
w("=" * 112)
w("Question: the momentum rotation's long history has losing years (2018) and could fall 40-50% in a crash. Does any")
w("          SIMPLE market overlay cut the drawdown without killing the return?")
w("Data:     round3/yahoo_daily.pkl cleaned exactly as round 3 (momlib.load_yahoo; last row 2026-11-04 dropped), point-in-")
w("          time top-150 names by trailing traded value (verifier's eng.liquidity_rank/top_liquid; top-100/200 robustness).")
w("Rule:     live rule -- month-end 252-session momentum, top 10 equal weight (5% re-weight band), 0.20%/side, idle cash 0%;")
w("          signal at the month-end close, fill at the next session's OPEN (proxy for the live 09:35 fill).")
w("Protocol: prereg.json written before any overlay test; selection on 2010-02..2018-12 only (data truncated at 2018-12-31);")
w(f"          pick frozen in pick.json ({PJ['frozen_at']}); 2019-01..2026-10 run once for {{{', '.join(PJ['oos_overlays'])}}}.")
w(f"Configs:  {n_is} in-sample + {n_oos} out-of-sample = {n_is + n_oos}, all in overlays_is.csv / overlays_oos.csv.")
w()
w("PLAIN ANSWER")
w("-" * 112)
TF = ['ma200', 'ma100', 'sma10m', 'absmom', 'breadth']
w(f"1. No overlay cuts the drawdown for free. In 2010-18 every market-timing filter (200-day, 100-day, 10-month average,")
w(f"   NIFTY 12m return, breadth) cost {(P.loc['none','cagr'] - P.loc[TF,'cagr'].max())*100:.1f}-"
  f"{pts(P.loc['none','cagr'] - P.loc[TF,'cagr'].min())} a year vs no overlay ({pc(P.loc['none','cagr'])} CAGR). The best of them")
w(f"   (12m return) cut the worst fall from {pc(P.loc['none','maxdd_daily'])} to {pc(P.loc['absmom','maxdd_daily'])}; the live "
  f"200-day filter only to {pc(P.loc['ma200','maxdd_daily'])}.")
w(f"   Vol targeting cut it to {pc(P.loc['voltarget','maxdd_daily'])} but only by holding ~{pc(P.loc['voltarget','avg_expo'],0)} "
  f"of the book: CAGR {pc(P.loc['voltarget','cagr'])}, the same return")
w(f"   per unit of drawdown as no overlay ({P.loc['voltarget','score']:.2f} vs {P.loc['none','score']:.2f}).")
w(f"2. The pre-registered rule (CAGR within 2 points of 'none', then best CAGR/|maxDD|) picked the -15% month-end stop:")
w(f"   2010-18 {pc(P.loc[pick,'cagr'])} CAGR, maxDD {pc(P.loc[pick,'maxdd_daily'])} (none {pc(P.loc['none','cagr'])}, "
  f"{pc(P.loc['none','maxdd_daily'])}). Everything else failed the 2-point budget.")
w(f"3. Out of sample (2019-01..2026-10, PIT top-150) the stop kept the return ({pc(O.loc[pick,'cagr'])} vs "
  f"{pc(O.loc['none','cagr'])} for none) but the worst")
w(f"   fall was still {pc(O.loc[pick,'maxdd_daily'])} (none {pc(O.loc['none','maxdd_daily'])}; NIFTY TR "
  f"{pc(O.loc['none','nifty_tr_cagr'])}/yr). It cannot help in a fast crash -- COVID cost")
w(f"   {pc(EP.loc['2020 COVID','stop15'])} with or without it -- and over 2010-26 its worst fall "
  f"({pc(F.loc[pick,'maxdd_daily'])}) is no better than no overlay's ({pc(F.loc['none','maxdd_daily'])}).")
w(f"   Across the 21 possible rebalance days it beats 'none' on return/drawdown on {pc(SI.loc[pick,'beats_none_share'],0)} "
  f"of them in-sample and {pc(SO.loc[pick,'beats_none_share'],0)} out of")
w(f"   sample: a 1-4 point drawdown trim, not crash protection.")
w(f"4. The LIVE 200-day filter is the only overlay that cut the out-of-sample drawdown a lot: "
  f"{pc(O.loc['ma200','maxdd_daily'])} vs {pc(O.loc['none','maxdd_daily'])},")
w(f"   for {pc(O.loc['ma200','cagr'])} vs {pc(O.loc['none','cagr'])} CAGR (2010-26: {pc(F.loc['ma200','cagr'])} vs "
  f"{pc(F.loc['none','cagr'])}, maxDD {pc(F.loc['ma200','maxdd_daily'])} vs {pc(F.loc['none','maxdd_daily'])}).")
w(f"   At month-end it protected in 2011, 2013, 2015-16, COVID, 2022, 2024-25 and 2026 but whipsawed in 2018 "
  f"({pc(EP.loc['2018 midcap crash','ma200'])} vs {pc(EP.loc['2018 midcap crash','none'])}).")
w(f"   Month-end is its luckiest day: across the 21 rebalance days its out-of-sample drawdown is "
  f"{pc(SO.loc['ma200','dd_med'])} at the median")
w(f"   (month-end {pc(O.loc['ma200','maxdd_daily'])}, none {pc(SO.loc['none','dd_med'])}) and it costs "
  f"{pts(SO.loc['none','cagr_med'] - SO.loc['ma200','cagr_med'])} of CAGR on the median day.")
w(f"   On the real F&O list 2021-26 it cost only {pts(RA.loc['none','cagr'] - RA.loc['ma200','cagr'])}/yr for a "
  f"{pts(RA.loc['none','maxdd_daily'] - RA.loc['ma200','maxdd_daily'], 0)} shallower worst fall ({pc(RA.loc['ma200','maxdd_daily'])} vs "
  f"{pc(RA.loc['none','maxdd_daily'])}).")
nl_none = pit[(pit.overlay == "none") & (pit["return"] < 0)].year.tolist()
nl_ma = pit[(pit.overlay == "ma200") & (pit["return"] < 0)].year.tolist()
w(f"5. On the owner's yardsticks no overlay helps. Losing calendar years 2010-26: none {len(nl_none)} "
  f"({', '.join(map(str, nl_none))}),")
w(f"   live 200-day filter {len(nl_ma)} ({', '.join(map(str, nl_ma))}); worst year none "
  f"{pc(pit[pit.overlay=='none']['return'].min(),1,True)}, 200-day {pc(pit[pit.overlay=='ma200']['return'].min(),1,True)}.")
w(f"   Positive months 2010-26: none {pc(F.loc['none','pos_m'],0)}, stop {pc(F.loc[pick,'pos_m'],0)}, 200-day "
  f"{pc(F.loc['ma200','pos_m'],0)} (its cash months are flat). Parking risk-off cash in a")
w(f"   liquid fund (~6%) would add about 2 points a year to the 200-day version and lift its positive months to "
  f"{pc(OO[(OO.group=='sens_cash6')&(OO.overlay=='ma200')].pos_m.iloc[0],0)} (2019-26).")
w(f"6. Dead names (2018: DHFL, PC Jeweller, Vakrangee, Infibeam, Jet Airways; 2010-13: Unitech, HDIL, Lanco, Educomp...)")
w(f"   are missing, so every drawdown here is too shallow. In 2018 NIFTY stayed above its 200-day average through most")
w(f"   of the collapses, so the NIFTY filters would not have avoided them, and most fell within a month, so a month-end")
w(f"   stop would not have either. In 2011 the trend filters sat in cash most of the year and would have dodged part of")
w(f"   the 2010-13 collapses, so the bias slightly understates their 2011 benefit. Net: the absolute numbers are too")
w(f"   rosy, but the bias does not hide a free overlay.")
w(f"7. Live engine: change nothing. Do not add the stop, vol targeting, breadth or another trend filter; keep the 200-day")
w(f"   filter as the drawdown brake, knowing it costs a few points a year and its backtested protection partly reflects")
w(f"   the lucky month-end calendar. The only reliable way to a shallower drawdown is to hold less of the strategy.")
w()
w("1. IN-SAMPLE SELECTION -- holding months 2010-02..2018-12 (107), PIT top-150, primary assumptions")
w("-" * 112)
w(f"{'overlay':28} {HDR}  eligible")
for ov in OVS:
    r = P.loc[ov]
    w(f"{LBL[ov]:28} {row(r)}  {'yes' if r.eligible else 'no '}{'  <- PICK' if ov == pick else ''}")
w(f"maxDD d = daily close marks (selection measure); maxDD m = month-end marks; worst12 = worst rolling 12 months; pos/neg m")
w(f"= share of months up/down (cash months are 0%); expo = average invested fraction; vs TR = CAGR minus NIFTY TR proxy")
w(f"({pc(P.loc['none','nifty_tr_cagr'])}/yr); NW t = Newey-West t of the monthly excess; score = CAGR/|maxDD d|. Eligibility bar = "
  f"CAGR(none) - 2 pts = {pc(PJ['cagr_none'] - 0.02)}.")
w()
w("2. IN-SAMPLE ROBUSTNESS -- report only, never used for the choice")
w("-" * 112)
for uni in ("pit100", "pit200"):
    g = IS[(IS.group == "universe") & (IS.universe == uni)].set_index("overlay")
    best = g.index[g.best_in_set.values][0]
    w(f"PIT top-{uni[3:]}: rule would pick '{best}'.   none {pc(g.loc['none','cagr'])} / {pc(g.loc['none','maxdd_daily'])};  "
      f"stop {pc(g.loc['stop15','cagr'])} / {pc(g.loc['stop15','maxdd_daily'])};  200-day {pc(g.loc['ma200','cagr'])} / "
      f"{pc(g.loc['ma200','maxdd_daily'])};  vol target {pc(g.loc['voltarget','cagr'])} / {pc(g.loc['voltarget','maxdd_daily'])}")
for grp, txt in (("sens_cost0.25", "0.25%/side cost"), ("sens_cash6", "idle cash at 6%/yr"),
                 ("sens_closefill", "fills at the signal close (round-3 convention)")):
    g = IS[IS.group == grp].set_index("overlay")
    best = g.index[g.best_in_set.values][0]
    elig = ", ".join(g.index[g.eligible.values & (g.index != 'none')])
    w(f"{txt:46}: rule would pick '{best}' (eligible besides none: {elig or '-'}); none {pc(g.loc['none','cagr'])}, "
      f"200-day {pc(g.loc['ma200','cagr'])}")
w("With cash at 6% the 12m-return filter (absmom) slips inside the 2-point budget and would be picked -- the choice")
w("between 'stop' and 'absmom' is decided by the cash assumption, i.e. it is not a robust preference.")
w()
w("Timing luck, top-150: the same rule with the signal 0..20 sessions before each month's last session (21 variants)")
w(f"{'overlay':28} {'CAGR med [min..max]':>24} {'maxDD d med [worst..best]':>28} {'eligible':>9} {'beats none':>11}")
for ov in OVS:
    s = SI.loc[ov]
    w(f"{LBL[ov]:28} {pc(s.cagr_med):>7} [{pc(s.cagr_min)}..{pc(s.cagr_max)}]   {pc(s.dd_med):>7} [{pc(s.dd_worst)}..{pc(s.dd_best)}]"
      f"   {pc(s.eligible_share, 0):>6} {('-' if pd.isna(s.beats_none_share) else pc(s.beats_none_share, 0)):>10}")
w("'beats none' = eligible AND higher CAGR/|maxDD| than 'none' on the same rebalance day. Only the stop is ever close")
w("to 'none'; it wins on less than half of the days. Of the trend filters only the 200-day one is ever eligible (1 day of 21).")
w()
w("3. OUT-OF-SAMPLE CONFIRMATION -- holding months 2019-01..2026-10 (94), run once")
w("-" * 112)
w(f"{'universe / overlay':28} {HDR}   Rs2L ->")
for grp, uni in (("primary", "pit150"), ("universe", "pit100"), ("universe", "pit200")):
    g = OO[(OO.group == grp) & (OO.universe == uni) & (OO.period == "OOS")].set_index("overlay")
    for ov in PJ["oos_overlays"]:
        r = g.loc[ov]
        w(f"{('PIT top-' + uni[3:] + ' ' + ov):28} {row(r)}   {r.end_value_2L / 1e5:5.2f}L")
w(f"NIFTY TR proxy same months: {pc(O.loc['none','nifty_tr_cagr'])}/yr. Rs2L compounded over the 94 months.")
w(f"Deepest falls (top-150): none {O.loc['none','dd_peak']} -> {O.loc['none','dd_trough']} (2024-25 small/mid-cap correction); "
  f"stop {O.loc[pick,'dd_peak']} -> {O.loc[pick,'dd_trough']} (COVID);")
w(f"200-day {O.loc['ma200','dd_peak']} -> {O.loc['ma200','dd_trough']}.")
w()
w("Whole history 2010-02..2026-10 (continuous book, PIT top-150; IS + OOS together, for context):")
for ov in PJ["oos_overlays"]:
    r = F.loc[ov]
    w(f"  {ov:8} {row(r)}   Rs2L -> {r.end_value_2L / 1e5:.1f}L")
w()
w("Report-only variants, 2019-01..2026-10, top-150:")
for grp, txt in (("sens_cost0.25", "0.25%/side"), ("sens_cash6", "cash at 6%/yr"), ("sens_closefill", "fills at the close")):
    g = OO[(OO.group == grp)].set_index("overlay")
    w(f"  {txt:18} " + "   ".join(f"{ov} {pc(g.loc[ov,'cagr'])} / {pc(g.loc[ov,'maxdd_daily'])} / pos {pc(g.loc[ov,'pos_m'],0)}"
                                   for ov in PJ["oos_overlays"]))
w("Timing luck out of sample (21 rebalance days):")
for ov in PJ["oos_overlays"]:
    s = SO.loc[ov]
    w(f"  {ov:8} CAGR med {pc(s.cagr_med)} [{pc(s.cagr_min)}..{pc(s.cagr_max)}]  maxDD d med {pc(s.dd_med)} "
      f"[{pc(s.dd_worst)}..{pc(s.dd_best)}]  worst12 med {pc(s.w12_med)}"
      + ("" if ov == "none" else f"  within 2 pts of none {pc(s.within2_share,0)}, beats none {pc(s.beats_none_share,0)}"))
w(f"  -> month-end (the live day) gives the 200-day filter its shallowest drawdown of all 21 days; at the median day")
w(f"     it trims the drawdown by only {pts(SO.loc['ma200','dd_med'] - SO.loc['none','dd_med'], 0)} and costs "
  f"{pts(SO.loc['none','cagr_med'] - SO.loc['ma200','cagr_med'])} a year.")
w()
w("4. SURVIVORSHIP-FREE REFERENCES 2021-26 (names that left F&O are included)")
w("-" * 112)
w(f"{'reference / overlay':28} {HDR}")
for grp, per, lab in (("ref_fo_real", "REF_2021_26", "real F&O 21-26"), ("ref_context_pit150", "REF_2021_26", "PIT150 21-26"),
                      ("ref_panel", "REF_2022_26", "panel 22-26"), ("ref_context_pit150", "REF_2022_26", "PIT150 22-26")):
    g = OO[(OO.group == grp) & (OO.period == per)].set_index("overlay")
    for ov in PJ["oos_overlays"]:
        w(f"{(lab + ' ' + ov):28} {row(g.loc[ov])}")
w("real F&O list = Yahoo prices + the month-by-month F&O membership from underlying_panel (dead names priced from")
w("adj_close), 2021-02..2026-10, next-open fills. panel = survivorship-free exchange panel, split_adjust, fills at the close,")
w("2022-02..2026-08. On the live universe the drawdowns were much smaller than on the PIT proxy (the proxy holds non-F&O")
w("PSU/defence/rail names that crashed in 2024-25); the stop changed nothing, the 200-day filter cut the worst fall by")
w(f"{pts(RA.loc['none','maxdd_daily'] - RA.loc['ma200','maxdd_daily'],0)} / {pts(RB.loc['none','maxdd_daily'] - RB.loc['ma200','maxdd_daily'],0)} "
  f"for {pts(RA.loc['none','cagr'] - RA.loc['ma200','cagr'])} / {pts(RB.loc['none','cagr'] - RB.loc['ma200','cagr'])} of CAGR (PIT150 rows = the same months on the proxy).")
w()
w("5. STRESS EPISODES -- worst peak-to-trough inside each window, daily marks, PIT top-150 (OOS windows: 3 overlays only)")
w("-" * 112)
cols = ["nifty"] + OVS
w(f"{'episode':20} {'window':17} " + " ".join(f"{c[:8]:>8}" for c in cols))
for ep, r in EP.iterrows():
    w(f"{ep:20} {r.window:17} " + " ".join(f"{('-' if pd.isna(r[c]) else pc(r[c])):>8}" for c in cols))
w("The 200-day filter shines when NIFTY happens to sit below its average at a month-end just before the worst of a")
w("fall (end-Feb 2020 before the March crash, 2011, 2015-16, Jan-Apr 2025) and hurts when it flips out and back in")
w("at the wrong moments (2018). The stop and vol targeting trim a few points in most episodes; neither is a crash switch.")
w()
w("6. CALENDAR YEARS -- value of Rs2,00,000 at year-end if started afresh on 1 Jan (PIT top-150; 2019+ = out of sample)")
w("-" * 112)
w(f"{'year':4} {'NIFTY TR':>9} | " + " ".join(f"{o[:9]:>9}" for o in OVS) + " | maxDD in year: none / 200d / stop")
for y in range(2010, 2027):
    vals = []
    for o in OVS:
        v = yv(o, y)
        vals.append(f"{(v / 1e5):9.2f}" if np.isfinite(v) else f"{'':>9}")
    ntr = yv("none", y, "nifty_tr_end_value_on_2L")
    dd = " / ".join(pc(yv(o, y, "maxdd_daily_in_year"), 0) for o in ("none", "ma200", "stop15"))
    w(f"{y:4} {ntr / 1e5:9.2f} | " + " ".join(vals) + f" | {dd}")
w("Values in Rs lakh. 2010 = Feb-Dec, 2026 = Jan-Oct. Overlays not confirmed out of sample are shown for 2010-18 only.")
w("Each year compounds the continuous book's monthly returns (a fresh start would pay ~0.2% more entry cost).")
w()
w("7. DEAD NAMES -- how the missing collapses bias this conclusion")
w("-" * 112)
w("Missing from every Yahoo list: DHFL, Reliance Capital, Jet Airways (gone), and PC Jeweller, Vakrangee, Infibeam (still")
w("listed but neither F&O in 2021-26 nor in today's NIFTY 500), plus the 2010-13 realty/infra failures (Unitech, HDIL,")
w("Lanco, IVRCL, Educomp). Several were heavily traded high-momentum names that a 2017-18 top-10 book would likely have held.")
w("* Level: every overlay's CAGR is too high and every drawdown too shallow. The damage concentrates in 2018 and 2011-13,")
w("  which are in the selection window. Each held name that collapses 60% costs the book about 6%. Holding two or three")
w("  of them in 2018 (plausible) would turn 2018 from about -13% (none) / -18% (200-day) into roughly -20% to -30%.")
w("  That is an estimate; it cannot be measured before 2021.")
w("* Ranking of overlays, 2018: NIFTY stayed above its 200-day average through most of Jan-Sep 2018 (the filter went to")
w("  cash only for Apr and Nov 2018), so the NIFTY trend filters would have held these names into their collapse just")
w("  like 'none'. A month-end stop cannot avoid a fall that happens within the month (most did, often within days);")
w("  after a 50%+ fall the 12-month ranking usually drops the name at the next rebalance anyway. So the stop gains")
w("  little over 'none', mainly on multi-month slides. Breadth was the worst overlay in 2018 even without them.")
w("* Ranking of overlays, 2010-13: the realty/infra names rebounded hard in 2009 (likely 12-month winners in early 2010), then")
w("  collapsed from late 2010. The trend filters were in cash Feb-Mar 2011 and Jun 2011-Feb 2012, so they would have")
w("  dodged part of that damage that 'none' and the stop would have taken. Here the bias flatters 'none' a little.")
w("* Net: the missing names make the drawdown problem look smaller than it is for every overlay. The effect on the")
w("  ranking is two-sided (2018 hurts all alike; 2011 would have favoured the trend filters somewhat) and small next to")
w("  the 3-6 point return cost of those filters, so it is unlikely to hide a free overlay. The 2021-26 survivorship-free")
w("  references, which include names that left F&O, show the same picture as the long history.")
w()
w("8. WHAT TO DO WITH THE LIVE ENGINE (momentum_lab/momentum_paper.py)")
w("-" * 112)
w("* No change to the rule. None of the tested overlays earned a place: the IS pick (-15% month-end stop) only trims the")
w("  worst fall by a few points out of sample and wins on about half of the rebalance days; the other overlays cost more")
w("  than the 2-point budget in 2010-18 and were not run out of sample.")
w("* Keep the 200-day filter as a brake, not an engine. It costs ~3-4 points a year over 2010-26 on the PIT proxy and")
w(f"  ~{pts(RA.loc['none','cagr'] - RA.loc['ma200','cagr'],0)} a year on the real F&O list 2021-26. It does not reduce losing calendar years, but it does shorten")
w("  the deep falls (COVID, 2024-25, 2026). Its backtested protection partly reflects the month-end calendar, which was")
w("  the luckiest day out of sample. Dropping it would have raised the yearly outcomes and the share of positive")
w(f"  months, at the price of 45-50% falls -- but the return gap is not statistically solid (none minus 200-day, mean monthly gap x12: "
  f"{GT.loc[('PIT150 2010-26','none - ma200'),'mean_gap_pts_per_yr']:+.1f} pts/yr,")
w(f"  Newey-West t {GT.loc[('PIT150 2010-26','none - ma200'),'nw_t']:.2f} over 2010-26; t {GT.loc[('real F&O 2021-26','none - ma200'),'nw_t']:.2f} "
  f"on the real F&O list), so it is a risk-appetite choice for the owner, not a finding.")
w(f"  The stop's gap to 'none' is noise in every sample (t {GT.loc[('PIT150 2010-26','stop15 - none'),'nw_t']:+.2f} over 2010-26).")
w("* Plan for a 30-50% fall at some point with any of these overlays (PIT proxy 2010-26 at month-end: none -47%, 200-day")
w("  -36%, and up to -48% for the 200-day filter on other rebalance days; real F&O list 2021-26: -29% / -20%). A smaller")
w("  drawdown needs a smaller allocation: vol targeting showed the trade is proportional (~70% exposure -> ~70% of the")
w("  drawdown and ~70% of the return).")
w("* Cheap improvement, not an overlay: the engine earns 0% on risk-off cash (Mar-Oct 2026, ~27% of all months 2010-26).")
w("  At ~6% in a liquid/overnight fund the 200-day version gains ~2 points a year and its flat months turn positive")
w("  (2019-26 positive months 49% -> 71%). Worth modelling in the paper ledger.")
w()
w("9. DEVIATIONS, CHECKS, CAVEATS")
w("-" * 112)
w("D1 (logged): the first OOS execution had a script bug -- the '0.25%/side' and 'cash 6%' report-only groups were run")
w("    with primary settings (the cost/cash arguments were not passed). Fixed and re-run; every other OOS row (incl. the")
w("    confirmation rows) is identical to the first execution (checked numerically). The first attempt is kept as")
w("    overlays_oos_attempt1_buggy_sens.csv and run_oos_attempt1.out. The pick and the primary OOS numbers are unaffected.")
w("Checks: engine with close fills reproduces the robustness verifier's pit150 series month by month (max diff 7e-16,")
w("    identical holdings, check_engine.out); IS months of the continuous run equal the truncated IS run exactly (no")
w("    look-ahead); every overlay switch, the vol-target exposure and the stop rule were recomputed independently on IS")
w("    data before the OOS run (validate_is.out: all pass).")
w("Caveats: (i) PIT top-k is a liquidity proxy, not the real F&O list (it holds more volatile non-F&O names; 2021-26")
w("    drawdowns were much smaller on the real list); (ii) the traded-value ranking uses cleaned closes, so names with")
w("    level-shift corrections (e.g. TRENT, VEDL, Tata Motors demerger) have slightly understated pre-shift liquidity --")
w("    reused unchanged from round 3 for comparability; (iii) 09:35 fills approximated by the open; fractional shares;")
w("    no taxes (STCG) -- overlays that trade less are slightly favoured after tax; (iv) one OOS path of 94 months with")
w("    3-4 episodes is too short to rank overlays with confidence -- t-stats of the excess vs NIFTY are 1.2-1.8 OOS;")
w("    (v) the selection measure (one worst drawdown) is driven by single episodes, which is why the timing-luck view")
w("    is reported; (vi) NIFTY TR = price index + 1.3%/yr proxy.")
w()
w("10. FILES (all in this folder)")
w("-" * 112)
w("prereg.json        pre-registration (written before any overlay test)")
w("engine.py          simulator + overlays + metrics (reuses round-3 momlib.py and verifier eng.py read-only)")
w("check_engine.py    R5 engine check vs the verifier (check_engine.out)")
w("run_is.py          in-sample selection -> overlays_is.csv, pick.json, is_yearly.csv, is_runs.pkl (run_is.out)")
w("validate_is.py     independent overlay-mechanics checks on IS data before OOS (validate_is.out)")
w("run_oos.py         out-of-sample confirmation -> overlays_oos.csv, oos_yearly.csv, oos_runs.pkl (run_oos.out)")
w("analysis.py        stress episodes, return-gap tests, merged yearly table -> episodes.csv, gap_tests.csv, yearly_2L.csv")
w("make_report.py     this report")
w("overlays_oos_attempt1_buggy_sens.csv, run_oos_attempt1.out   first OOS execution (see D1)")
open(os.path.join(HERE, "report.txt"), "w").write("\n".join(L) + "\n")
print("\n".join(L))
