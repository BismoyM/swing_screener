"""
analysis.py -- statistics + robustness lens on the momentum long-history claim (independent engine eng.py).
Sections: (1) consistency (years, halves, best months/trades removed, drawdowns), (3) evidence strength
(t-stats vs several benchmarks, bootstrap, Sharpe/deflated Sharpe), (5) win rate vs random/naive entries.
Writes analysis_out.pkl + CSVs in this folder.
"""
import os
import sys
import pickle
import time
from math import erf, sqrt, log

import numpy as np
import pandas as pd

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import eng  # noqa: E402

T0 = time.time()
TRI = 0.013
OOS = ("2010-01", "2020-12")
INS = ("2021-01", "2026-10")
H1 = ("2010-01", "2015-06")
H2 = ("2015-07", "2020-12")


def say(*a):
    print(f"[{time.time() - T0:5.0f}s]", *a, flush=True)


Y = eng.load(clean=True)
P = eng.Panel(Y["close"], Y["nifty"])
LR = eng.liquidity_rank(Y)
fo = set(Y["fo"])
UNIS = {
    "fo": Y["fo"],
    "full": Y["full"],
    "pit100": eng.top_liquid(LR, 100),
    "pit150": eng.top_liquid(LR, 150),
    "pit200": eng.top_liquid(LR, 200),
    "fo&pit150": (lambda f: (lambda d: f(d) & fo))(eng.top_liquid(LR, 150)),
    "fo&pit200": (lambda f: (lambda d: f(d) & fo))(eng.top_liquid(LR, 200)),
}


def per(mon, a, b):
    return mon[(mon.index >= a) & (mon.index <= b)]


def ncdf(x):
    return 0.5 * (1 + erf(x / sqrt(2)))


def psr(sr_m, n, skew, kurt, sr0=0.0):
    """probabilistic Sharpe (monthly SR), Bailey & Lopez de Prado."""
    den = sqrt(max(1e-12, 1 - skew * sr_m + (kurt - 1) / 4 * sr_m ** 2))
    return ncdf((sr_m - sr0) * sqrt(n - 1) / den)


def exp_max_sr(n_trials, var_sr):
    """expected max of n_trials iid N(0, var_sr) Sharpe estimates (Euler-Mascheroni approx)."""
    g = 0.5772156649
    from statistics import NormalDist
    nd = NormalDist()
    return sqrt(var_sr) * ((1 - g) * nd.inv_cdf(1 - 1 / n_trials) + g * nd.inv_cdf(1 - 1 / (n_trials * np.e)))


OUT = {}
rows = []
yearly_rows = []
for uname, uni in UNIS.items():
    R = eng.run(P, universe=uni, daily=True, collect=True)
    mon, dly, pk, tr, U = R["mon"], R["dly"], R["picks"], R["trades"], R["univ"]
    OUT[uname] = R
    # benchmarks aligned per holding period
    ew = pd.Series({str(k.to_period("M")): float(v.mean()) for k, v in U.items()})
    mon = mon.copy()
    mon["ew"] = ew.reindex(mon.index)
    mon["ew_on"] = np.where(mon.risk_on, mon.ew, 0.0)
    mon["nifty_tri"] = mon.nifty + TRI / 12
    mon["nifty_on"] = np.where(mon.risk_on, mon.nifty_tri, 0.0)
    OUT[uname]["mon2"] = mon
    for pname, (a, b) in (("OOS", OOS), ("H1", H1), ("H2", H2), ("INS", INS)):
        t = per(mon, a, b)
        r = t.ret.values
        ex_tri = r - t.nifty_tri.values
        ex_ew = r - t.ew.values
        ex_ewon = r - t.ew_on.values
        inv = t.picks.values > 0
        sr_m = r.mean() / r.std(ddof=1)
        sk = pd.Series(r).skew()
        ku = pd.Series(r).kurt() + 3
        row = dict(universe=uname, period=pname, months=len(t), invested=int(inv.sum()),
                   cagr=eng.cagr_m(r), nifty=eng.cagr_m(t.nifty), nifty_tri=eng.cagr_m(t.nifty_tri),
                   ew=eng.cagr_m(t.ew), ew_on=eng.cagr_m(t.ew_on), nifty_on_tri=eng.cagr_m(t.nifty_on),
                   ex_tri_cagr=eng.cagr_m(r) - eng.cagr_m(t.nifty_tri),
                   t_tri_iid=eng.iid_t(ex_tri), t_tri_nw=eng.nw_t(ex_tri, 3),
                   t_ew_nw=eng.nw_t(ex_ew, 3), t_ewon_nw=eng.nw_t(ex_ewon, 3),
                   te_ann=float(np.std(ex_tri, ddof=1) * np.sqrt(12)),
                   sharpe_ann=float(sr_m * np.sqrt(12)), skew=float(sk), kurt=float(ku),
                   psr0=psr(sr_m, len(r), sk, ku),
                   maxdd_m=eng.maxdd(r), worst_m=float(r.min()),
                   worst12=float((pd.Series(r) + 1).rolling(12).apply(np.prod, raw=True).min() - 1),
                   pos_m=float((r > 0).mean()), win_picks=float(t.winners.sum() / max(t.picks.sum(), 1)),
                   picks=int(t.picks.sum()))
        if dly is not None:
            s0, s1 = t.start.iloc[0], t.end.iloc[-1]
            dd = dly[(dly.index >= s0) & (dly.index <= s1)]
            dd = dd / dd.iloc[0]
            row["maxdd_d"] = float((dd / dd.cummax() - 1).min())
            trough = (dd / dd.cummax() - 1).idxmin()
            row["maxdd_d_trough"] = str(trough.date())
        # best months removed (set to 0 = cash)
        rs = np.sort(r)[::-1]
        for k in (1, 3, 5):
            rr = r.copy()
            rr[np.argsort(r)[::-1][:k]] = 0.0
            row[f"cagr_wo_best{k}m"] = eng.cagr_m(rr)
        # IR excess vs TRI by bootstrap
        if pname == "OOS":
            bb = eng.block_boot_diff(r, t.nifty_tri.values, n=4000, block=6)
            row["boot_p_le0"] = float((bb <= 0).mean())
            row["boot_ci90_lo"] = float(np.percentile(bb, 5))
            row["boot_ci90_hi"] = float(np.percentile(bb, 95))
            bb2 = eng.block_boot_diff(r, t.ew_on.values, n=4000, block=6)
            row["boot_ewon_p_le0"] = float((bb2 <= 0).mean())
        rows.append(row)
    # yearly table with excess vs TRI
    yy = mon.copy()
    yy["year"] = yy.index.str[:4]
    for y, g in yy.groupby("year"):
        yearly_rows.append(dict(universe=uname, year=y, months=len(g), invested=int((g.picks > 0).sum()),
                                picks=int(g.picks.sum()),
                                win=float(g.winners.sum() / max(g.picks.sum(), 1)),
                                ret=float((1 + g.ret).prod() - 1), nifty=float((1 + g.nifty).prod() - 1),
                                nifty_tri=float((1 + g.nifty_tri).prod() - 1),
                                ew=float((1 + g.ew).prod() - 1), ew_on=float((1 + g.ew_on).prod() - 1)))
    say("done", uname)

ST = pd.DataFrame(rows)
YT = pd.DataFrame(yearly_rows)
YT["ex_tri"] = YT.ret - YT.nifty_tri
YT["ex_ewon"] = YT.ret - YT.ew_on
ST.to_csv(os.path.join(HERE, "stats_by_universe.csv"), index=False, float_format="%.5f")
YT.to_csv(os.path.join(HERE, "yearly_by_universe.csv"), index=False, float_format="%.5f")
pd.set_option("display.width", 250)
pd.set_option("display.max_columns", 60)
cols = ["universe", "period", "months", "invested", "cagr", "nifty_tri", "ew", "ew_on", "ex_tri_cagr", "t_tri_iid",
        "t_tri_nw", "t_ew_nw", "t_ewon_nw", "te_ann", "sharpe_ann", "psr0", "maxdd_m", "maxdd_d", "worst_m",
        "worst12", "cagr_wo_best1m", "cagr_wo_best3m", "cagr_wo_best5m", "boot_p_le0", "boot_ci90_lo",
        "boot_ci90_hi", "boot_ewon_p_le0"]
print(ST[cols].round(3).to_string(index=False))

# years beating TRI, per universe (OOS years 2010-2020)
print("\nyears (2010-2020) beating NIFTY TRI / EW-with-filter, and share of OOS excess from best 2 years")
for u in UNIS:
    g = YT[(YT.universe == u) & (YT.year <= "2020")]
    tot_log_ex = np.log1p(g.ret).sum() - np.log1p(g.nifty_tri).sum()
    lg = (np.log1p(g.ret) - np.log1p(g.nifty_tri)).sort_values(ascending=False)
    print(f"  {u:10} beat TRI {int((g.ex_tri > 0).sum())}/11  beat EW_on {int((g.ex_ewon > 0).sum())}/11  "
          f"log-excess total {tot_log_ex:+.3f}  best-2-years {lg.iloc[:2].sum():+.3f} ({', '.join(g.loc[lg.index[:2], 'year'])})"
          f"  excess without best 2 yrs {lg.iloc[2:].sum():+.3f} -> {np.expm1(lg.iloc[2:].sum() / 9 * 1):+.3%}/yr")

# ------------------------------------------------------------------- remove best trades (picks / round trips)
print("\nremove best stock-month picks / best round trips (OOS, compounding re-run)")
rm_rows = []
for u in ("fo", "pit100", "pit150", "pit200"):
    base = OUT[u]
    pk = base["picks"].copy()
    pk["month"] = pk.end.dt.to_period("M").astype(str)
    pko = pk[(pk.month >= OOS[0]) & (pk.month <= OOS[1])]
    tr = base["trades"].copy()
    tro = tr[(tr.exit >= pd.Timestamp("2010-01-01")) & (tr.exit <= pd.Timestamp("2021-01-31"))]
    for k in (3, 10, 20):
        best = pko.nlargest(k, "ret")
        drop = set(zip(best.month, best.symbol))
        R2 = eng.run(P, universe=UNIS[u], drop_picks=drop)
        t = per(R2["mon"], *OOS)
        # round trips
        bt = tro.nlargest(k, "ret")
        drop2 = set()
        for _, x in bt.iterrows():
            m = pk[(pk.symbol == x.symbol) & (pk.end > x.entry) & (pk.end <= x.exit)]
            drop2 |= set(zip(m.month, m.symbol))
        R3 = eng.run(P, universe=UNIS[u], drop_picks=drop2)
        t3 = per(R3["mon"], *OOS)
        rm_rows.append(dict(universe=u, k=k, cagr_wo_best_picks=eng.cagr_m(t.ret),
                            cagr_wo_best_roundtrips=eng.cagr_m(t3.ret),
                            best_picks=";".join(f"{a}:{b}:{c:+.0%}" for a, b, c in zip(best.month, best.symbol, best.ret)) if k == 3 else "",
                            best_rt=";".join(f"{a}:{b.date()}->{c.date()}:{d:+.0%}" for a, b, c, d in zip(bt.symbol, bt.entry, bt.exit, bt.ret)) if k == 3 else ""))
RM = pd.DataFrame(rm_rows)
print(RM.round(4).to_string(index=False))
RM.to_csv(os.path.join(HERE, "remove_best_trades.csv"), index=False)

# ------------------------------------------------------------------- deflated Sharpe / multiple testing
print("\nmultiple testing: deflated Sharpe of the OOS excess vs NIFTY TRI (monthly IR), assuming N trials")
for u in ("fo", "pit100", "pit150", "pit200"):
    t = per(OUT[u]["mon2"], *OOS)
    ex = (t.ret - t.nifty_tri).values
    ir = ex.mean() / ex.std(ddof=1)
    sk, ku = pd.Series(ex).skew(), pd.Series(ex).kurt() + 3
    out = [f"{u:8} IR_m {ir:.3f} (ann {ir * sqrt(12):.2f}) PSR(IR>0) {psr(ir, len(ex), sk, ku):.3f}"]
    for N in (10, 100, 470):
        sr0 = exp_max_sr(N, 1 / (len(ex) - 1))
        out.append(f"DSR(N={N}) {psr(ir, len(ex), sk, ku, sr0):.3f}")
    print("  " + " | ".join(out))

# ------------------------------------------------------------------- win rate vs random / naive entries
print("\nwin rate of stock-month picks vs random names from the same eligible universe in the same months")
wr_rows = []
rng = np.random.default_rng(5)
for u in UNIS:
    R = OUT[u]
    mon = per(R["mon"], *OOS)
    pk = R["picks"].copy()
    pk["month"] = pk.end.dt.to_period("M").astype(str)
    pk = pk[(pk.month >= OOS[0]) & (pk.month <= OOS[1])]
    U = {str(k.to_period("M")): v for k, v in R["univ"].items()}
    rand_win, rand_avg, n_rand = [], [], []
    month_diff = []
    liq_win = []
    for m, g in pk.groupby("month"):
        uu = U[m].dropna()
        rand_win.append(float((uu > 0).mean()))
        month_diff.append(float((g.ret > 0).mean() - (uu > 0).mean()))
    md = np.array(month_diff)
    wr_rows.append(dict(universe=u, picks=len(pk), win_picks=float((pk.ret > 0).mean()),
                        rand_win_same_months=float(np.mean(rand_win)),
                        diff=float(md.mean()), t_month_clustered=float(md.mean() / (md.std(ddof=1) / sqrt(len(md)))),
                        months=len(md), avg_pick=float(pk.ret.mean()),
                        med_pick=float(pk.ret.median())))
WR = pd.DataFrame(wr_rows)
print(WR.round(4).to_string(index=False))
WR.to_csv(os.path.join(HERE, "winrate_vs_random.csv"), index=False)

# round trips vs random entries with the same holding windows (same exits)
print("\nround-trip trades vs random names held over the SAME entry->exit windows (fo list and pit150)")
for u in ("fo", "pit150", "pit100"):
    R = OUT[u]
    tr = R["trades"]
    tr = tr[(tr.exit >= pd.Timestamp("2010-01-01")) & (tr.exit <= pd.Timestamp("2021-01-31"))]
    val = P.val
    wins, rnd_wins, rnd_ret = [], [], []
    for _, x in tr.iterrows():
        loc0 = P.idx.get_loc(x.entry)
        m = P.mom(loc0, 252, 0, 0.95)
        uni = UNIS[u]
        if callable(uni):
            m = m[m.index.isin(uni(x.entry))]
        else:
            m = m[m.index.isin(set(uni))]
        cand = m.index.values
        r = (val.loc[x.exit, cand] / val.loc[x.entry, cand] - 1).dropna()
        rnd_wins.append(float((r > 0).mean()))
        rnd_ret.append(float(r.mean()))
    print(f"  {u:8} round trips {len(tr)}  win {float((tr.ret > 0).mean()):.3f}  avg {tr.ret.mean():+.3f}  | random entries same "
          f"windows: win {np.mean(rnd_wins):.3f} avg {np.mean(rnd_ret):+.3f}")

with open(os.path.join(HERE, "analysis_out.pkl"), "wb") as f:
    pickle.dump(dict(ST=ST, YT=YT, RM=RM, WR=WR, mon={u: OUT[u]["mon2"] for u in OUT},
                     dly={u: OUT[u]["dly"] for u in OUT}, picks={u: OUT[u]["picks"] for u in OUT},
                     trades={u: OUT[u]["trades"] for u in OUT}), f)
say("done")
