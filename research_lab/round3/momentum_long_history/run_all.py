"""
run_all.py -- the live momentum rule on 2010-2026 Yahoo data + survivorship + robustness (prereg.json).
Writes only into this folder: monthly.csv, yearly_*.csv, robustness_grid.csv, picks_fo.csv, trades_fo.csv,
results.pkl (everything report.py needs).

  cd research_lab/round3/momentum_long_history
  PYTHONDONTWRITEBYTECODE=1 HOME=/root/Bismoy_new/bismoy ../../../venv/bin/python3 run_all.py
"""
import itertools
import os
import pickle
import time

import numpy as np
import pandas as pd

import momlib as ml

HERE = os.path.dirname(os.path.abspath(__file__))
OOS = ("2010-01", "2020-12")          # holding months (first possible month is 2010-02)
INS = ("2021-01", "2026-10")
ALL = ("2010-01", "2026-10")
CMP = ("2022-02", "2026-08")          # survivorship comparison months (panel needs 12 months of history)
T0 = time.time()
R = {}


def say(*a):
    print(f"[{time.time() - T0:6.1f}s]", *a, flush=True)


def pstats(mon, dly=None):
    out = {}
    for name, (a, b) in (("oos", OOS), ("ins", INS), ("all", ALL)):
        t = ml.period(mon, a, b)
        if len(t) == 0:
            continue
        s = ml.stats(t)
        nb = ml.stats(t, "nifty")
        s["nifty_total"], s["nifty_cagr"] = nb["total"], nb["cagr"]
        s["nifty_maxdd_m"], s["nifty_worst12"] = nb["maxdd_m"], nb["worst12"]
        if dly is not None and len(dly):
            s["maxdd_d"] = ml.daily_maxdd(dly, pd.Timestamp(t["rebalance"].iloc[0]),
                                          pd.Period(t.index[-1]).end_time)
        out[name] = s
    return out


def trade_stats(tr, a, b):
    t = tr[(tr["exit"] >= pd.Timestamp(a + "-01")) & (tr["exit"] <= pd.Period(b).end_time)]
    if len(t) == 0:
        return {}
    return dict(n=len(t), win=float((t.ret > 0).mean()), avg=float(t.ret.mean()), med=float(t.ret.median()),
                avg_win=float(t.ret[t.ret > 0].mean()), avg_loss=float(t.ret[t.ret <= 0].mean()))


# ----------------------------------------------------------------------------------- 1. data
Y = ml.load_yahoo(clean=True)
YR = ml.load_yahoo(clean=False)
say("yahoo rows", len(Y["close"]), Y["close"].index[0].date(), "..", Y["close"].index[-1].date(),
    "| fo names", len(Y["fo"]), "| full", len(Y["full"]))
say("cleaning log:", {k: (v if not isinstance(v, list) or len(v) < 30 else f"{len(v)} items") for k, v in Y["log"].items()})
R["clean_log"] = Y["log"]
R["n_fo"], R["n_full"] = len(Y["fo"]), len(Y["full"])
S = ml.Signals(Y["close"], Y["nifty"])
SR = ml.Signals(YR["close"], YR["nifty"])

# ----------------------------------------------------------------------- 2. main: live rule, fo universe
U_fo = {}
mon, dly, tr, pk = ml.simulate(S, universe=Y["fo"], collect_universe=U_fo)
R["main"] = dict(mon=mon, dly=dly, tr=tr, pk=pk, stats=pstats(mon, dly),
                 trades={k: trade_stats(tr, *v) for k, v in (("oos", OOS), ("ins", INS), ("all", ALL))})
R["U_fo"] = U_fo
say("MAIN fo  2010-20:", {k: round(v, 4) if isinstance(v, float) else v for k, v in R["main"]["stats"]["oos"].items()})
say("MAIN fo  2021-26:", {k: round(v, 4) if isinstance(v, float) else v for k, v in R["main"]["stats"]["ins"].items()})

out = mon.copy()
out["value_on_2L"] = (ml.CAPITAL * (1 + out["ret"]).cumprod()).round(0)
yr = out.index.str[:4]
out["value_on_2L_this_year"] = (ml.CAPITAL * out.groupby(yr)["ret"].transform(lambda s: (1 + s).cumprod())).round(0)
cols = ["rebalance", "risk_on", "picks", "winners", "new", "dropped", "gross", "cost", "ret", "nifty",
        "value_on_2L", "value_on_2L_this_year", "names"]
out[cols].to_csv(os.path.join(HERE, "monthly.csv"), float_format="%.6f")
ml.yearly(mon).to_csv(os.path.join(HERE, "yearly_fo.csv"))
pk.to_csv(os.path.join(HERE, "picks_fo.csv"), index=False, float_format="%.6f")
tr.to_csv(os.path.join(HERE, "trades_fo.csv"), index=False, float_format="%.6f")

# full list and uncleaned data
U_full = {}
mon2, dly2, tr2, pk2 = ml.simulate(S, universe=Y["full"], collect_universe=U_full)
R["full"] = dict(mon=mon2, dly=dly2, tr=tr2, pk=pk2, stats=pstats(mon2, dly2),
                 trades={k: trade_stats(tr2, *v) for k, v in (("oos", OOS), ("ins", INS), ("all", ALL))})
R["U_full"] = U_full
ml.yearly(mon2).to_csv(os.path.join(HERE, "yearly_full.csv"))
say("FULL     2010-20 cagr", round(R["full"]["stats"]["oos"]["cagr"], 4), "2021-26", round(R["full"]["stats"]["ins"]["cagr"], 4))
mon3, dly3, tr3, pk3 = ml.simulate(SR, universe=YR["fo"])
R["raw"] = dict(mon=mon3, stats=pstats(mon3, dly3), pk=pk3)
say("RAW fo   2010-20 cagr", round(R["raw"]["stats"]["oos"]["cagr"], 4), "2021-26", round(R["raw"]["stats"]["ins"]["cagr"], 4))

# ----------------------------------------------------------------------- 3. benchmarks / placebo
def bench(mon, U, seed=7, n=1000, top=10):
    """EW universe (filtered / unfiltered, no costs) and random-top placebo with the strategy's own costs."""
    months = mon.index
    ew_all = pd.Series({m: float(U[m].mean()) for m in months if m in U})
    ew_on = pd.Series({m: (float(U[m].mean()) if mon.at[m, "risk_on"] else 0.0) for m in months if m in U})
    rng = np.random.default_rng(seed)
    draws = np.zeros((n, len(months)))
    winpk = np.zeros(n)
    tot_pk = 0
    for j, m in enumerate(months):
        if mon.at[m, "picks"] > 0 and m in U:
            r = U[m].values
            k = min(top, len(r))
            idx = np.argsort(rng.random((n, len(r))), axis=1)[:, :k]
            sel = r[idx]
            draws[:, j] = sel.mean(axis=1) - mon.at[m, "cost"]
            winpk += (sel > 0).sum(axis=1)
            tot_pk += k
        else:
            draws[:, j] = mon.at[m, "ret"]
    rnd = pd.DataFrame(draws.T, index=months)
    return ew_all, ew_on, rnd, winpk / max(tot_pk, 1)


def per_cagr(s, a, b):
    s = s[(s.index >= a) & (s.index <= b)]
    return float((1 + s).prod() ** (12 / len(s)) - 1) if len(s) else np.nan


R["bench"] = {}
for name, mon_, U in (("fo", mon, U_fo), ("full", mon2, U_full)):
    ew_all, ew_on, rnd, rwin = bench(mon_, U)
    b = {"ew_all": ew_all, "ew_on": ew_on}
    for per, (a, bb) in (("oos", OOS), ("ins", INS), ("all", ALL)):
        st = per_cagr(mon_["ret"], a, bb)
        rc = np.array([per_cagr(rnd[c], a, bb) for c in rnd.columns])
        b[per] = dict(strat=st, ew_all=per_cagr(ew_all, a, bb), ew_on=per_cagr(ew_on, a, bb),
                      nifty=per_cagr(mon_["nifty"], a, bb),
                      nifty_on=per_cagr(mon_["nifty"].where(mon_["risk_on"], 0.0), a, bb),
                      rnd_med=float(np.median(rc)), rnd_p95=float(np.percentile(rc, 95)),
                      rnd_p05=float(np.percentile(rc, 5)), pct_rnd_below=float((rc < st).mean()))
    b["rnd_win_picks"] = float(np.mean(rwin))
    R["bench"][name] = b
    say("BENCH", name, {k: {kk: round(vv, 4) for kk, vv in v.items()} for k, v in b.items() if k in ("oos", "ins")})

# ----------------------------------------------------------------------- 4. point-in-time liquidity proxy
tv = (Y["close"] * Y["volume"]).where(Y["volume"] > 0)
avg_tv = tv.rolling(126, min_periods=100).mean()
liq_rank = avg_tv.rank(axis=1, ascending=False)


def top_liquid(k):
    def f(d):
        r = liq_rank.loc[d]
        return set(r[r <= k].index)
    return f


R["pit"] = {}
for k in (100, 150, 200):
    U = {}
    m_, d_, t_, p_ = ml.simulate(S, universe=top_liquid(k), collect_universe=U)
    ew_all, ew_on, rnd, rwin = bench(m_, U, n=300)
    R["pit"][k] = dict(mon=m_, stats=pstats(m_, d_), pk=p_,
                       trades={kk: trade_stats(t_, *v) for kk, v in (("oos", OOS), ("ins", INS))},
                       ew={per: dict(ew_all=per_cagr(ew_all, a, b), ew_on=per_cagr(ew_on, a, b),
                                     rnd_med=float(np.median([per_cagr(rnd[c], a, b) for c in rnd.columns])))
                           for per, (a, b) in (("oos", OOS), ("ins", INS))})
    say(f"PIT top{k} 2010-20 cagr", round(R["pit"][k]["stats"]["oos"]["cagr"], 4), "2021-26",
        round(R["pit"][k]["stats"]["ins"]["cagr"], 4), "ew", {p: round(v["ew_all"], 4) for p, v in R["pit"][k]["ew"].items()})
    ml.yearly(m_).to_csv(os.path.join(HERE, f"yearly_pit_top{k}.csv"))

# static fo list restricted to names that were already liquid at the time (separates 'small-then future
# F&O names' from the dead-name part of the bias)
R["fo_liq"] = {}
for k in (150, 200):
    f = top_liquid(k)
    fo_set = set(Y["fo"])
    m_, d_, t_, p_ = ml.simulate(S, universe=lambda d, f=f: f(d) & fo_set)
    R["fo_liq"][k] = dict(mon=m_, stats=pstats(m_, d_))
    say(f"FO and top{k}-liquid 2010-20 cagr", round(R["fo_liq"][k]["stats"]["oos"]["cagr"], 4), "2021-26",
        round(R["fo_liq"][k]["stats"]["ins"]["cagr"], 4))

# liquidity rank of the fo picks at the time they were held
rb = pd.DatetimeIndex(pd.to_datetime(mon["rebalance"]))
pk_rank = []
for mth, d in zip(mon.index, rb):
    for s in (mon.at[mth, "names"].split(";") if mon.at[mth, "names"] else []):
        pk_rank.append((mth, s, float(liq_rank.at[d, s]) if np.isfinite(liq_rank.at[d, s]) else np.nan,
                        int(liq_rank.loc[d].notna().sum())))
pk_rank = pd.DataFrame(pk_rank, columns=["month", "symbol", "liq_rank", "n_ranked"])
R["pick_liq_rank"] = pk_rank
for per, (a, b) in (("oos", OOS), ("ins", INS)):
    x = ml.period(pk_rank.set_index("month"), a, b)["liq_rank"]
    say("fo picks", per, "outside top100/150/200 by liquidity:", round(float((x > 100).mean()), 3),
        round(float((x > 150).mean()), 3), round(float((x > 200).mean()), 3), "median rank", float(x.median()))

# ----------------------------------------------------------------------- 5. survivorship 2021-26 (measured)
stocks, pnifty = ml.load_panel()
sadj, made = ml.split_adjust(stocks)
ref_panel = ml.reference_rotate(sadj, pnifty)                         # = momentum_monthly_fo.csv
Sp = ml.Signals(sadj, pnifty)
mon_p, dly_p, tr_p, pk_p = ml.simulate(Sp, last_month="2026-09")      # live accounting, split_adjust panel
adj, anifty = ml.load_adj_close()
Sa = ml.Signals(adj, anifty)
U_adj = {}
mon_a, dly_a, tr_a, pk_a = ml.simulate(Sa, last_month="2026-09", collect_universe=U_adj)  # cleaned panel
# Yahoo prices + point-in-time F&O membership (dead names priced from the cleaned panel)
member = stocks.notna()
member.columns = [ml.RENAME.get(c, c) for c in member.columns]
member = member.T.groupby(level=0).any().T
dead = adj[[c for c in ml.DEAD if c in adj.columns]].reindex(Y["close"].index)
comb = pd.concat([Y["close"], dead], axis=1)
Sc = ml.Signals(comb, Y["nifty"])
mdates = member.index


def fo_pit(d):
    i = mdates.searchsorted(d, side="right") - 1
    if i < 0:
        return set()
    row = member.iloc[i]
    return set(row[row].index)


U_pit = {}
mon_y, dly_y, tr_y, pk_y = ml.simulate(Sc, universe=fo_pit, collect_universe=U_pit)
U_cmp = {}
mon_s, _, _, pk_s = ml.simulate(S, universe=Y["fo"], collect_universe=U_cmp)   # same as main (for EW)
surv = {}
for name, t in (("yahoo_static_fo", mon), ("yahoo_pit_fo", mon_y), ("panel_adj_close", mon_a),
                ("panel_split_adjust_live", mon_p), ("panel_split_adjust_reference", ref_panel)):
    x = ml.period(t, *CMP)
    surv[name] = dict(months=len(x), cagr=ml.stats(x)["cagr"], total=ml.stats(x)["total"],
                      maxdd=ml.stats(x)["maxdd_m"], win_picks=ml.stats(x).get("win_picks"),
                      invested=ml.stats(x).get("invested"), nifty_cagr=ml.stats(x, "nifty")["cagr"])
    say("SURV", name, {k: round(v, 4) if isinstance(v, float) else v for k, v in surv[name].items()})
ew_static = pd.Series({m: float(U_fo[m].mean()) for m in U_fo})
ew_pit = pd.Series({m: float(U_pit[m].mean()) for m in U_pit})
ew_adj = pd.Series({m: float(U_adj[m].mean()) for m in U_adj})
surv["ew"] = {n: per_cagr(s, *CMP) for n, s in (("yahoo_static_fo", ew_static), ("yahoo_pit_fo", ew_pit),
                                                ("panel_adj_close", ew_adj))}
say("SURV EW universes", {k: round(v, 4) for k, v in surv["ew"].items()})
# overlap of picks
both = ml.period(mon[["names"]].join(mon_y[["names"]], rsuffix="_pit", how="inner"), *CMP)
ov = [len(set(a.split(";")) & set(b.split(";"))) / 10 for a, b in zip(both.names, both.names_pit) if a and b]
surv["pick_overlap_static_vs_pit"] = float(np.mean(ov)) if ov else np.nan
both = ml.period(mon[["ret"]].join(mon_a[["ret"]], rsuffix="_adj", how="inner"), *CMP)
surv["corr_static_vs_adj"] = float(both.corr().iloc[0, 1])
surv["yearly"] = {n: ml.yearly(ml.period(t, "2021-01", "2026-10")) for n, t in
                  (("yahoo_static_fo", mon), ("yahoo_pit_fo", mon_y), ("panel_adj_close", mon_a),
                   ("panel_split_adjust_reference", ref_panel))}
# calibration of the liquidity proxy against real F&O membership
cal = []
for d in rb[(rb >= "2021-06-01") & (rb <= "2026-08-31")]:
    fo_now = fo_pit(d) & set(Y["close"].columns)
    r = liq_rank.loc[d]
    for k in (100, 150, 200):
        top = set(r[r <= k].index)
        cal.append((str(d.date()), k, len(fo_now), len(top & fo_now) / k, len(top & fo_now) / max(len(fo_now), 1)))
cal = pd.DataFrame(cal, columns=["date", "k", "n_fo", "share_of_topk_in_fo", "share_of_fo_in_topk"])
surv["liq_calibration"] = cal.groupby("k")[["n_fo", "share_of_topk_in_fo", "share_of_fo_in_topk"]].mean()
say("liquidity proxy calibration\n", surv["liq_calibration"].round(3).to_string())
R["surv"] = surv
R["surv_mon"] = dict(yahoo_pit_fo=mon_y, panel_adj_close=mon_a, panel_split_adjust_live=mon_p,
                     panel_split_adjust_reference=ref_panel)

# ----------------------------------------------------------------------- 6. robustness grid (report only)
grid = list(itertools.product([126, 189, 252], [5, 10, 20], [0.002, 0.004], ["last", "first"], [200, 100]))
rows = []
for uname, uni in (("fo", Y["fo"]), ("full", Y["full"]), ("pit_top100", top_liquid(100)),
                   ("pit_top150", top_liquid(150)), ("pit_top200", top_liquid(200))):
    for lb, top, cost, mode, ma in grid:
        m_, _, _, _ = ml.simulate(S, lookback=lb, top=top, cost=cost, mode=mode, ma=ma, universe=uni,
                                  keep_daily=False)
        row = dict(universe=uname, lookback=lb, top=top, cost=cost, rebalance=mode, ma=ma,
                   live=(lb, top, cost, mode, ma) == (252, 10, 0.002, "last", 200))
        for per, (a, b) in (("oos", OOS), ("ins", INS), ("all", ALL)):
            t = ml.period(m_, a, b)
            st, nb = ml.stats(t), ml.stats(t, "nifty")
            row.update({f"{per}_cagr": st["cagr"], f"{per}_total": st["total"], f"{per}_maxdd": st["maxdd_m"],
                        f"{per}_worst12": st["worst12"], f"{per}_pos_m": st["pos_m"],
                        f"{per}_win_picks": st["win_picks"], f"{per}_invested": st["invested"],
                        f"{per}_nifty_cagr": nb["cagr"], f"{per}_beats_nifty": st["total"] > nb["total"]})
        rows.append(row)
    say("grid done", uname)
G = pd.DataFrame(rows)
G.to_csv(os.path.join(HERE, "robustness_grid.csv"), index=False, float_format="%.5f")
R["grid"] = G

# extra runs
extra = {}
t_ref = ml.reference_rotate(Y["close"][Y["fo"]], Y["nifty"])
extra["reference_accounting"] = t_ref
m_lag, _, _, _ = ml.simulate(S, universe=Y["fo"], exec_lag=True, opn=Y["open"])
extra["exec_next_open"] = m_lag
m_cash, _, _, _ = ml.simulate(S, universe=Y["fo"], cash_rate=0.06, keep_daily=False)
extra["cash_6pct"] = m_cash
m_noband, _, _, _ = ml.simulate(S, universe=Y["fo"], band=0.0, keep_daily=False)
extra["full_reweight"] = m_noband
m_nof, _, _, _ = ml.simulate(S, universe=Y["fo"], regime=False, keep_daily=False)
extra["no_filter_fo"] = m_nof
m_nof2, _, _, _ = ml.simulate(S, universe=top_liquid(150), regime=False, keep_daily=False)
extra["no_filter_pit_top150"] = m_nof2
R["extra"] = {k: dict(mon=v, stats=pstats(v)) for k, v in extra.items()}
for k, v in R["extra"].items():
    say("EXTRA", k, "2010-20 cagr", round(v["stats"]["oos"]["cagr"], 4), "2021-26", round(v["stats"]["ins"]["cagr"], 4))

# ----------------------------------------------------------------------- 7. audit: big one-day moves in held names
val = S.val
rets = S.px.pct_change(fill_method=None)
aud = []
for mth, d0 in zip(mon.index, rb):
    names = mon.at[mth, "names"].split(";") if mon.at[mth, "names"] else []
    if not names:
        continue
    i0 = S.close.index.get_loc(d0)
    nxt = rb[rb > d0]
    if len(nxt) == 0:
        continue
    i1 = S.close.index.get_loc(nxt[0])
    seg = rets.iloc[i0 + 1:i1 + 1][names]
    for (dt, s), r in seg.stack().items():
        if abs(r) > 0.15:
            aud.append((mth, s, str(dt.date()), round(float(r), 4), round(float(r) / 10, 4)))
aud = pd.DataFrame(aud, columns=["month", "symbol", "date", "one_day_move", "approx_book_impact"])
aud.to_csv(os.path.join(HERE, "audit_big_moves_in_held_names.csv"), index=False)
R["audit"] = aud
say("audit rows", len(aud))

with open(os.path.join(HERE, "results.pkl"), "wb") as f:
    pickle.dump(R, f)
say("done")
