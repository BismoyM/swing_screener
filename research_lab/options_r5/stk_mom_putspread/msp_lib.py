"""
msp_lib.py -- momentum-leader put credit spreads on F&O stocks (options round 5, family stk_mom_putspread).
ai_assisted: true

Rule (pre-registered, see prereg.json):
  * Rebalance month m: entry date = first session after the NIFTY monthly expiry on which the NIFTY front
    monthly has <= 22 sessions left (sessions strictly after d up to and incl. expiry).
  * Regime: official NIFTY close (yahoo_daily 'nifty') on the entry date > its 200-session SMA, else no trades.
  * Universe: ok.liquid_universe(entry, n=60) (point-in-time, sessions strictly before entry).
  * Momentum 12-1: P(t-21)/P(t-252)-1 on split-adjusted closes (momentum_enhance adj_close, chain-linked
    backward before 2021-01-04 with yahoo_daily adjusted closes so 2021 has 12-month history).
    Names without a valid momentum are dropped before ranking.
  * For EVERY universe name a candidate is built (top / bottom / random selection happens in allocation):
    stock's own front monthly (features 'front') with 12..22 sessions to expiry; SD = fwd_front x iv_front x
    sqrt(nsess/252); short put = entry-eligible put nearest fwd - k SD (strictly below fwd); wing =
    entry-eligible put nearest short - 0.5 SD (strictly below short) [wing 'sd'] or the next entry-eligible
    put strike below the short within 2 strike steps [wing 'step'].  Skip if iv missing, a strike more than
    max(1.5 strike steps, 0.15 SD) from its target, or a corporate action within +/-1 day of the life window.
  * Exits: pt x credit profit-take, stop at loss 2 x credit, forced exit 4 sessions before expiry (kit).
"""
import hashlib
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "kit"))
import optkit as ok  # noqa: E402

SS = ok.SS
GRID_K = [5, 8]
GRID_SD = [0.75, 1.0]
GRID_PT = [0.5, 0.7]
GRID_WING = ["sd", "step"]            # "sd" = wing 0.5 SD below the short (task spec); "step" = next liquid strike
BUDGET = 15000.0                      # max-loss budget per position (kit cap)
WING_SD = 0.5
STOP_MULT = 2.0
NSESS_MIN, NSESS_MAX = 12, 22
UNIV_N = 60
N_RANDOM = 20


def cfg_id(k, sd, pt, w):
    return f"K{k}_sd{sd:g}_pt{pt:g}_w{w}"


CONFIGS = [dict(id=cfg_id(k, sd, pt, w), K=k, sd=sd, pt=pt, wing=w)
           for k in GRID_K for sd in GRID_SD for pt in GRID_PT for w in GRID_WING]


def neighbours(cid):
    c = next(x for x in CONFIGS if x["id"] == cid)
    out = []
    for ax, grid in (("K", GRID_K), ("sd", GRID_SD), ("pt", GRID_PT), ("wing", GRID_WING)):
        i = grid.index(c[ax])
        for j in (i - 1, i + 1):
            if 0 <= j < len(grid):
                d = dict(c)
                d[ax] = grid[j]
                out.append(cfg_id(d["K"], d["sd"], d["pt"], d["wing"]))
    return out


def sha256(path):
    with open(os.path.join(HERE, path), "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


# ------------------------------------------------------------------ calendar / regime / momentum
def rebalance_dates():
    sess = list(ok.sessions())
    data = set(ok.data_dates())
    mon = sorted(ok.chain_meta("NIFTY")["monthly"])
    out = []
    for i in range(len(mon) - 1):
        e0, e1 = mon[i], mon[i + 1]
        for d in sess:
            if d <= e0 or d >= e1 or d not in data:
                continue
            if ok.n_sessions(d, e1) <= NSESS_MAX:
                out.append(d)
                break
    # first month of data (before the first listed expiry in the meta)
    return [d for d in out if ok.DATA_START <= d <= ok.DATA_END]


_Y = None


def yahoo():
    global _Y
    if _Y is None:
        _Y = pd.read_pickle(os.path.join(SS, "research_lab", "round3", "yahoo_daily.pkl"))
    return _Y


def regime_on(d):
    n = yahoo()["nifty"].dropna()
    n.index = n.index.strftime("%Y-%m-%d")
    n = n[n.index <= d]
    if len(n) < 200:
        return False, np.nan, np.nan
    c, s = float(n.iloc[-1]), float(n.iloc[-200:].mean())
    return c > s, c, s


_P = None


def price_panel():
    """split-adjusted closes, session index; adj_close from 2021, yahoo-chain-linked before."""
    global _P
    if _P is not None:
        return _P
    a = pd.read_parquet(os.path.join(SS, "research_lab", "momentum_enhance", "adj_close.parquet"))
    a.index = pd.to_datetime(a.index).strftime("%Y-%m-%d")
    y = yahoo()["close"].copy()
    y.index = y.index.strftime("%Y-%m-%d")
    y = y[y.index < a.index[0]]
    cols = {}
    yfull = yahoo()["close"].copy()
    yfull.index = yfull.index.strftime("%Y-%m-%d")
    for s in a.columns:
        sa = a[s]
        if s in yfull.columns:
            fv = sa.first_valid_index()
            if fv is not None and fv == a.index[0] or (fv is not None and fv <= "2021-01-08"):
                yv = yfull[s]
                if fv in yv.index and np.isfinite(yv.loc[fv]) and yv.loc[fv] > 0:
                    f = sa.loc[fv] / yv.loc[fv]
                    pre = (y[s] * f).dropna() if s in y.columns else pd.Series(dtype=float)
                    sa = pd.concat([pre, sa])
        cols[s] = sa
    P = pd.DataFrame(cols).sort_index()
    _P = P
    return P


def momentum(d):
    P = price_panel()
    P = P[P.index <= d]
    if len(P) < 253:
        return pd.Series(dtype=float)
    a, b = P.iloc[-1 - 21], P.iloc[-1 - 252]
    m = a / b - 1.0
    return m[np.isfinite(m)]


def month_plan():
    """per rebalance date: regime and the ranked universe (symbol, mom, mom_rank, mom_rank_bottom)"""
    rows = []
    for d in rebalance_dates():
        on, c, s = regime_on(d)
        u = ok.liquid_universe(d, n=UNIV_N)
        m = momentum(d)
        u = u.assign(mom=u["symbol"].map(m)).dropna(subset=["mom"])
        u = u.sort_values(["mom", "symbol"], ascending=[False, True]).reset_index(drop=True)
        u["mom_rank"] = np.arange(1, len(u) + 1)
        u["mom_rank_bottom"] = len(u) + 1 - u["mom_rank"]
        for _, r in u.iterrows():
            rows.append(dict(date=d, regime=on, nifty=c, sma200=s, symbol=r["symbol"], mom=r["mom"],
                             mom_rank=int(r["mom_rank"]), mom_rank_bottom=int(r["mom_rank_bottom"]),
                             n_univ=len(u), sector=r["sector"]))
        if len(u) == 0:
            rows.append(dict(date=d, regime=on, nifty=c, sma200=s, symbol=None, n_univ=0))
    return pd.DataFrame(rows)


def random_ranks(plan, seed):
    """seeded random permutation rank of each name per date"""
    out = {}
    for d, g in plan.dropna(subset=["symbol"]).groupby("date"):
        h = int(hashlib.sha256(f"{seed}|{d}".encode()).hexdigest()[:8], 16)
        rng = np.random.default_rng(h)
        perm = rng.permutation(len(g))
        for s, r in zip(g["symbol"], perm):
            out[(d, s)] = int(r) + 1
    return out


# ------------------------------------------------------------------ candidates
def build_struct(ch, f, d, k_sd, wing="sd"):
    """returns (legs, info) or (None, reason)"""
    fr = f[f["date"] == d]
    if fr.empty:
        return None, "no_features"
    r = fr.iloc[0]
    e = r["front"]
    if not isinstance(e, str):
        return None, "no_front"
    ns = ok.n_sessions(d, e)
    if not (NSESS_MIN <= ns <= NSESS_MAX):
        return None, "nsess"
    iv, F = r["iv_front"], r["fwd_front"]
    if not (np.isfinite(iv) and np.isfinite(F) and iv > 0 and F > 0):
        return None, "no_iv"
    sd = F * iv * np.sqrt(ns / 252.0)
    # corporate action within +/-1 day of the life window
    last = ok.shift_session(e, -4)
    for cd in ch.ca_dates(e):
        if ok.shift_session(d, -1) <= cd <= ok.shift_session(last, 1):
            return None, "ca_window"
    day = ch.day(d, e)
    if day.empty:
        return None, "no_chain"
    step = np.median(np.diff(np.unique(day["K"].values))) if len(day) > 2 else np.nan
    tol = max(1.5 * step, 0.15 * sd) if np.isfinite(step) else 0.15 * sd
    tK = F - k_sd * sd
    sh = ok.pick_strike(day, 1, target_strike=tK, kind="stock", beyond=F, direction=-1)
    if sh is None or abs(sh["K"] - tK) > tol:
        return None, "no_short"
    if wing == "sd":
        tW = sh["K"] - WING_SD * sd
        wg = ok.pick_strike(day, 1, target_strike=tW, kind="stock", beyond=sh["K"], direction=-1)
        if wg is None or abs(wg["K"] - tW) > tol:
            return None, "no_wing"
    else:   # "step": the next entry-eligible put strike below the short, at most 2 strike steps away
        wg = ok.pick_strike(day, 1, target_strike=sh["K"] - step, kind="stock", beyond=sh["K"], direction=-1)
        if wg is None or (np.isfinite(step) and sh["K"] - wg["K"] > 2 * step + 1e-9):
            return None, "no_wing"
    legs = [(e, float(sh["K"]), "PE", -1), (e, float(wg["K"]), "PE", +1)]
    info = dict(expiry=e, nsess=int(ns), iv=float(iv), fwd=float(F), sd=float(sd), short_K=float(sh["K"]),
                wing_K=float(wg["K"]), short_px=float(sh["settle"]), wing_px=float(wg["settle"]),
                lot=float(sh["lot"]), step=float(step))
    return legs, info


def make_candidates_factory(plan_rows, regime_only=True):
    """plan_rows: DataFrame subset of month_plan (date, symbol, mom_rank...) -> make_candidates(ch, f)"""
    by_sym = {s: g for s, g in plan_rows.groupby("symbol")}

    def mk(ch, f):
        g = by_sym.get(ch.symbol)
        out = []
        if g is None or f is None:
            return out
        for _, r in g.iterrows():
            if regime_only and not r["regime"]:
                continue
            for k_sd in GRID_SD:
              for wing in GRID_WING:
                legs, info = build_struct(ch, f, r["date"], k_sd, wing)
                if legs is None:
                    continue
                for pt in GRID_PT:
                    out.append(dict(entry_date=r["date"], legs=legs, priority=float(r["mom_rank"]),
                                    tag=f"sd{k_sd:g}_pt{pt:g}_w{wing}", pt=pt, stop_mult=STOP_MULT,
                                    meta=dict(sd_k=k_sd, pt_k=pt, wing=wing, mom=float(r["mom"]), mom_rank=int(r["mom_rank"]),
                                              mom_rank_bottom=int(r["mom_rank_bottom"]), n_univ=int(r["n_univ"]),
                                              iv=info["iv"], sd_rs=info["sd"], short_K=info["short_K"],
                                              wing_K=info["wing_K"])))
        return out
    return mk


def select(sims, k_sd, pt, wing, rank_key, K, rank_map=None):
    """sims of one structure variant whose rank (by rank_key or a rank_map) <= K; priority = that rank"""
    out = []
    for s in sims:
        if not s.get("ok"):
            continue
        m = s.get("meta") or {}
        if m.get("sd_k") != k_sd or m.get("pt_k") != pt or m.get("wing") != wing:
            continue
        rk = rank_map.get((s["entry_date"], s["symbol"])) if rank_map is not None else m.get(rank_key)
        if rk is None or rk > K:
            continue
        t = dict(s)
        t["priority"] = float(rk)
        out.append(t)
    return out


def run_config(sims, cfg, start, end, rank_key="mom_rank", rank_map=None):
    sel = select(sims, cfg["sd"], cfg["pt"], cfg["wing"], rank_key, cfg["K"], rank_map)
    tr, daily, log = ok.allocate(sel, start=start, end=end, sizing="max_loss", risk_budget=BUDGET)
    return tr, daily, log


def bar_eval(st_is, st_oos, yearly_df):
    """criteria 1-5 (6 needs post-pick info)"""
    c = {}
    c[1] = st_is["win_pct"] >= 70 and st_oos["win_pct"] >= 70
    c[2] = st_is["pct_per_year"] >= 10 and st_oos["pct_per_year"] >= 10
    yrs = {str(y): v for y, v in zip(yearly_df["year"], yearly_df["net"])} if len(yearly_df) else {}
    c[3] = sum(1 for y in ["2021", "2022", "2023", "2024", "2025", "2026"] if yrs.get(y, 0) > 0) >= 5
    c[4] = all(s["max_dd"] >= -40000 for s in (st_is, st_oos)) and \
        all(min(s["worst_month_mtm"], s["worst_month_realized"]) >= -20000 for s in (st_is, st_oos))
    c[5] = st_is["trades_per_year"] >= 20 and st_oos["trades_per_year"] >= 20
    return c
