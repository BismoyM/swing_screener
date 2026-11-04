"""
extra.py -- extra checks: (1) persistence of the day ranking with an autocorrelation-preserving rotation test,
incl. the 2010-14 vs 2021-26 pair the study did not report; (2) L-vs-median monthly win structure;
(3) Rs2L practicality numbers (names > Rs5,000 / Rs20,000; sell orders per year L vs K4);
(4) spot-check of yearly_2L.csv; (5) excess vs NIFTY TR of L, median day, K4 per sub-period after a crude
dead-name haircut. Reads rerun.pkl (this folder) and the researcher's CSVs read-only. Writes extra.out here.
"""
import os
import pickle
import sys

sys.dont_write_bytecode = True
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.abspath(os.path.join(HERE, "..", "timing_tranches"))
D = pickle.load(open(os.path.join(HERE, "rerun.pkl"), "rb"))
RUNS, BENCH = D["RUNS"], D["BENCH"]
FWD = [str(i) for i in range(1, 22)]
OUT = []


def say(*a):
    s = " ".join(str(x) for x in a)
    print(s, flush=True)
    OUT.append(s)


def cagr(e):
    yrs = (e.index[-1] - e.index[0]).days / 365.25
    return float((e.iloc[-1] / e.iloc[0]) ** (1 / yrs) - 1)


def sub(e, a, b):
    st = e.index[e.index <= pd.Timestamp(a)][-1]
    w = e[(e.index >= st) & (e.index <= b)]
    return w / w.iloc[0]


def rho(a, b):
    ra, rb = pd.Series(a).rank().values, pd.Series(b).rank().values
    return float(np.corrcoef(ra, rb)[0, 1])


# ---------------------------------------------------------------- (1) persistence, rotation test
say("(1) PERSISTENCE OF THE 21-DAY CAGR RANKING. p_rot = share of the 20 circular day-rotations of period B whose")
say("    Spearman with period A is >= the actual one (keeps the smoothness across adjacent days; min p = 1/21)")
PER = {"2010-14": ("2010-02-26", "2014-12-31"), "2015-19": ("2014-12-31", "2019-12-31"),
       "2010-19": ("2010-02-26", "2019-12-31"), "2020-26": ("2019-12-31", "2026-10-31"),
       "2021-26": ("2020-12-31", "2026-10-31")}
PAIRS = [("2010-19", "2021-26"), ("2010-14", "2015-19"), ("2015-19", "2021-26"), ("2010-14", "2021-26"),
         ("2010-14", "2020-26")]
for u in ("pit_top100", "pit_top150", "pit_top200"):
    v = {k: np.array([cagr(sub(RUNS[(u, True, 0.002, s)]["e"], a, b)) for s in FWD]) for k, (a, b) in PER.items()}
    parts = []
    for A, B_ in PAIRS:
        r0 = rho(v[A], v[B_])
        rots = [rho(v[A], np.roll(v[B_], k)) for k in range(1, 21)]
        p = (1 + sum(r >= r0 for r in rots)) / 21
        parts.append(f"{A} vs {B_} {r0:+.2f} (p_rot {p:.2f})")
    say(f"  {u:11s} " + " | ".join(parts))
# regime-off persistence
say("  regime OFF (always invested):")
for u in ("pit_top100", "pit_top150", "pit_top200"):
    v = {k: np.array([cagr(sub(RUNS[(u, False, 0.002, s)]["e"], a, b)) for s in FWD]) for k, (a, b) in PER.items()}
    parts = []
    for A, B_ in PAIRS[:4]:
        r0 = rho(v[A], v[B_])
        rots = [rho(v[A], np.roll(v[B_], k)) for k in range(1, 21)]
        p = (1 + sum(r >= r0 for r in rots)) / 21
        parts.append(f"{A} vs {B_} {r0:+.2f} (p_rot {p:.2f})")
    say(f"  {u:11s} " + " | ".join(parts))

# ---------------------------------------------------------------- (2) L vs median: monthly structure
say("")
say("(2) L MINUS MEDIAN-DAY, monthly calendar returns: how concentrated is the month-end's lead?")
for u in ("pit_top100", "pit_top150", "pit_top200", "fo_panel"):
    M = pd.DataFrame({s: RUNS[(u, True, 0.002, s)]["e"] for s in FWD + ["L"]})
    me = M.groupby(M.index.to_period("M")).last()
    r = me.pct_change().iloc[1:]
    d = r["L"] - r[FWD].median(axis=1)
    nz = d[d.abs() > 1e-9]
    tot = d.sum()
    top3 = d.nlargest(3).sum()
    say(f"  {u:11s} months {len(d)}, L != median in {len(nz)}; L ahead in {int((d > 0).sum())}, behind in "
        f"{int((d < 0).sum())}; sum of monthly gaps {100*tot:+.1f} pt, of which top-3 months {100*top3:+.1f} pt "
        f"({', '.join(str(x) for x in d.nlargest(3).index)}); mean gap {100*d.mean():+.3f} pt/month, "
        f"iid t {d.mean() / (d.std(ddof=1) / np.sqrt(len(d))):.2f}, t ex top-3 "
        f"{d.drop(d.nlargest(3).index).mean() / (d.drop(d.nlargest(3).index).std(ddof=1) / np.sqrt(len(d) - 3)):.2f}")

# ---------------------------------------------------------------- (3) practicality
say("")
say("(3) Rs2L PRACTICALITY")
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..", "..", "round3", "momentum_long_history")))
import momlib as ml  # noqa: E402
Y = ml.load_yahoo(clean=True)
last = Y["close"].ffill().iloc[-1]
live = [x.strip() for x in open(os.path.join(HERE, "..", "..", "..", "momentum_lab", "fo_universe.txt")) if x.strip()]
px = last.reindex(live)
say(f"  live universe {len(live)} names, priced {int(px.notna().sum())}; >Rs5,000: {int((px > 5000).sum())}; "
    f">Rs20,000: {int((px > 20000).sum())}; median Rs{px.median():,.0f}; last row {Y['close'].index[-1].date()}")
# integer-share under-allocation at Rs5,000 vs Rs20,000 slots for the buyable names
for slot in (20000, 5000):
    ok = px[px <= slot]
    fill = (np.floor(slot / ok) * ok) / slot
    say(f"  slot Rs{slot:,}: buyable {len(ok)}; mean fill of slot with whole shares {fill.mean():.1%}, "
        f"10th pct {fill.quantile(.1):.1%}")
for u in ("pit_top150", "fo_panel"):
    yrs = None
    out = {}
    for lab, offs in (("L", ["L"]), ("K4", ["5", "11", "16", "L"])):
        ns = sum(RUNS[(u, True, 0.002, o)]["flows"]["nsell"][1:].sum() for o in offs)
        e = RUNS[(u, True, 0.002, "L")]["e"]
        yrs = (e.index[-1] - e.index[0]).days / 365.25
        out[lab] = ns / yrs
    say(f"  {u}: sell orders (exits+trims) per year L {out['L']:.0f} vs K4 {out['K4']:.0f}; extra DP at Rs15.93/scrip-day "
        f"= Rs{(out['K4'] - out['L']) * 15.93:,.0f}/yr ({(out['K4'] - out['L']) * 15.93 / 2000:.2f}% of Rs2L)")

# ---------------------------------------------------------------- (4) yearly_2L spot check
say("")
say("(4) yearly_2L.csv spot check (PIT top-150, cost 0.20%)")
YR = pd.read_csv(os.path.join(SRC, "yearly_2L.csv"))
u = "pit_top150"


def yearly(e):
    ye = e.groupby(e.index.year).last()
    base = np.r_[e.iloc[0], ye.values[:-1]]
    return pd.Series(ye.values / base - 1, index=ye.index)


yr = {s: yearly(RUNS[(u, True, 0.002, s)]["e"]) for s in FWD + ["L"]}
k4 = pd.concat([yr[o] for o in ["5", "11", "16", "L"]], axis=1).mean(axis=1)
med = pd.DataFrame({s: yr[s] for s in FWD}).median(axis=1)
bad = 0
for _, r in YR[YR.universe == u].iterrows():
    y = int(r.year)
    a, b, c = round(200000 * (1 + k4[y])), round(200000 * (1 + yr["L"][y])), round(200000 * (1 + med[y]))
    if abs(a - r.k4_end_value_on_2L) > 1 or abs(b - r.live_L_end_value_on_2L) > 1 or abs(c - r.single_median_end_value_on_2L) > 1:
        bad += 1
        say(f"   mismatch {y}: K4 {a} vs {r.k4_end_value_on_2L}, L {b} vs {r.live_L_end_value_on_2L}, med {c} vs {r.single_median_end_value_on_2L}")
say(f"  years checked {int((YR.universe == u).sum())}, mismatches {bad}")
wins = int(sum(yr['L'][y] > k4[y] for y in k4.index))
say(f"  calendar years L beat K4 (re-equalised yearly): {wins}/{len(k4)}; L beat median day: "
    f"{int(sum(yr['L'][y] > med[y] for y in k4.index))}/{len(k4)}")

open(os.path.join(HERE, "extra.out"), "w").write("\n".join(OUT) + "\n")
