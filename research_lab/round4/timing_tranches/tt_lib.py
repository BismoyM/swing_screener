"""
tt_lib.py -- round-4 timing-luck / tranching study of the live monthly momentum rule (see prereg.json).

Data loading REUSES the round-3 code read-only (no bytecode written there):
  * round3/momentum_long_history/momlib.py : load_yahoo(clean=True), split_adjust(), load_adj_close(), snap_mask()
  * round3/verify_momentum_long_history_robustness/eng.py : point-in-time liquidity rank (copied below verbatim
    in liquidity_rank(), so this folder does not depend on eng.py's import side effects)
Engine = the live rule (momentum_lab/momentum_paper.py, as reproduced by momlib.simulate) with
  rank at the close of day d -> trade at the open of d+1, daily marks at closes, any ranking schedule.
"""
import hashlib
import os
import sys

import numpy as np
import pandas as pd

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
R3 = os.path.abspath(os.path.join(HERE, "..", "..", "round3"))
ML_DIR = os.path.join(R3, "momentum_long_history")
if ML_DIR not in sys.path:
    sys.path.insert(0, ML_DIR)
import momlib as ml  # noqa: E402

LOOKBACK, TOP, MA, BAND, ELIG = 252, 10, 200, 0.05, 0.95
TRI = 0.013                      # NIFTY dividend yield assumption for the TR proxy
CAPITAL = 200_000.0


def md5(path):
    with open(path, "rb") as f:
        return hashlib.md5(f.read()).hexdigest()


# ------------------------------------------------------------------------------------------------ data
def load_yahoo():
    """Round-3 cleaned Yahoo panel (drops the incomplete 2026-11-04 row, low-coverage sessions, stale fills,
    reverting spikes, level shifts)."""
    return ml.load_yahoo(clean=True)


def liquidity_rank(Y, window=126, minp=100):
    """verbatim eng.liquidity_rank (round-3 robustness verifier): rank by trailing average traded value."""
    tv = (Y["close"] * Y["volume"]).where(Y["volume"] > 0)
    return tv.rolling(window, min_periods=minp).mean().rank(axis=1, ascending=False)


def load_panel_raw():
    u = pd.read_parquet(ml.PANEL)
    u["trade_date"] = pd.to_datetime(u["trade_date"])
    u = u[~u["is_index"].astype(bool)]
    c = u.pivot_table(index="trade_date", columns="symbol", values="close").sort_index()
    o = u.pivot_table(index="trade_date", columns="symbol", values="open").sort_index()
    o = o.reindex(index=c.index, columns=c.columns)
    return c, o


def load_panel(Y, fix=False):
    """Split-adjusted F&O panel (closes via momlib.split_adjust = exact copy of momentum_monthly.split_adjust;
    opens get the same factors). fix=True additionally neutralises corporate-action / pcp artefacts against
    Yahoo (prereg 'fo_panel_fix'). Returns close, open, log."""
    c, o = load_panel_raw()
    c_adj, made = ml.split_adjust(c)
    o_adj = o.copy()
    for sym, day, kk, _ratio in made:
        k = int(kk.split(":")[1])
        o_adj.loc[o_adj.index < pd.Timestamp(day), sym] = o_adj.loc[o_adj.index < pd.Timestamp(day), sym] / k
    log = {"splits": made, "fixes": []}
    if not fix:
        return c_adj, o_adj, log
    yc = Y["close"]
    adj, _ = ml.load_adj_close()
    fixes = []
    for sym in c_adj.columns:
        s = c_adj[sym]
        prev = s.ffill(limit=3).shift(1)
        r = s / prev - 1
        cand = r[r.abs() > 0.15].dropna()
        if cand.empty:
            continue
        ys = ml.RENAME.get(sym, sym)
        if ys in yc.columns:
            ref = yc[ys]
            src = "yahoo"
        elif sym in adj.columns:
            ref = adj[sym]
            src = "adj_close"
        else:
            continue
        ref = ref.reindex(ref.index.union(c_adj.index)).ffill(limit=3)
        pos = {d: i for i, d in enumerate(c_adj.index)}
        for day, rp in cand.items():
            # previous panel session with a close (within 3 sessions), same interval on the reference
            i = pos[day]
            j = i - 1
            while j >= 0 and j >= i - 4 and np.isnan(s.iloc[j]):
                j -= 1
            if j < 0 or np.isnan(s.iloc[j]):
                continue
            d0 = c_adj.index[j]
            a, b = ref.get(d0, np.nan), ref.get(day, np.nan)
            if not (np.isfinite(a) and np.isfinite(b)):
                continue
            ry = b / a - 1
            if abs(rp - ry) > 0.10:
                fixes.append((sym, day, float(rp), float(ry), float((1 + rp) / (1 + ry)), src))  # earlier prices x f -> day return = ry (bug fixed after run 1: factor was inverted)
    c_fix, o_fix = c_adj.copy(), o_adj.copy()
    for sym, day, rp, ry, f, src in fixes:
        c_fix.loc[c_fix.index < day, sym] *= f
        o_fix.loc[o_fix.index < day, sym] *= f
    # self-check: every patched day now carries the reference return
    for sym, day, rp, ry, f, src in fixes:
        s = c_fix[sym]
        prev = s.ffill(limit=3).shift(1)
        got = float(s.loc[day] / prev.loc[day] - 1)
        assert abs(got - ry) < 1e-9, (sym, day, got, ry)
    log["fixes"] = [(s, str(d.date()), round(rp, 4), round(ry, 4), round(f, 4), src) for s, d, rp, ry, f, src in fixes]
    return c_fix, o_fix, log


# ---------------------------------------------------------------------------------------------- market
class Market:
    """Pre-computed live-rule quantities on one price panel."""

    def __init__(self, close, opn, nifty, univ_mask=None, label=""):
        self.label = label
        self.idx = close.index
        self.cols = np.array(close.columns)
        px = close.ffill(limit=3)                              # live: raw.ffill(limit=3)
        val = close.ffill()                                    # valuation: last close
        r = px.pct_change(fill_method=None)
        r = r.mask(ml.snap_mask(r), 0.0)                       # live split/bonus neutralisation
        self.clog = np.log1p(r.fillna(0.0)).cumsum().values
        self.cnt = px.notna().cumsum().values
        self.pxv = px.values
        self.valv = val.values
        o = opn.reindex(index=close.index, columns=close.columns)
        ex = o.where(o.notna(), close)
        ex = ex.where(ex.notna(), val)
        self.exv = ex.values
        self.openv = o.values
        self.closev = close.values
        n = nifty.reindex(self.idx).ffill(limit=3)
        ma = n.dropna().rolling(MA).mean().reindex(self.idx)
        self.nifty = n
        self.risk_on = ((n > ma) & n.notna() & ma.notna()).values
        self.univ = None
        if univ_mask is not None:
            um = univ_mask.reindex(index=self.idx, columns=self.cols)
            self.univ = um.fillna(False).values.astype(bool)

    def targets(self, loc):
        """Live pick_targets at row loc: [] if risk-off or <10 eligible names."""
        if loc < LOOKBACK or not self.risk_on[loc]:
            return []
        m = np.exp(self.clog[loc] - self.clog[loc - LOOKBACK]) - 1
        lo = loc - LOOKBACK - 1
        n_ok = self.cnt[loc] - (self.cnt[lo] if lo >= 0 else 0)
        ok = (n_ok >= ELIG * (LOOKBACK + 1)) & ~np.isnan(self.pxv[loc])
        if self.univ is not None:
            ok &= self.univ[loc]
        cand = np.flatnonzero(ok)
        if len(cand) < TOP:
            return []
        order = np.argsort(-m[cand], kind="stable")[:TOP]
        return [int(x) for x in cand[order]]


# -------------------------------------------------------------------------------------------- schedules
def month_sessions(idx):
    s = pd.Series(np.arange(len(idx)), index=idx)
    return [g.values for _, g in s.groupby(idx.to_period("M"))]


def schedule(idx, o):
    """Row positions of the ranking days: o in 1..21 = o-th session of each month (clamped to the last session),
    'L' = last session of each month."""
    out = []
    for a in month_sessions(idx):
        out.append(a[-1] if o == "L" else a[min(int(o), len(a)) - 1])
    return np.array(out, dtype=np.int64)


# ---------------------------------------------------------------------------------------------- engine
def simulate(mk, rank_locs, cost, audit_big=False, audit_exec=False):
    """Live rule on the given ranking days; trades at the next session's open. Returns daily equity (start 1.0
    in cash), traded value, cost paid, sell/buy order counts per day, picks, audits."""
    N = len(mk.idx)
    eq = np.full(N, np.nan)
    traded = np.zeros(N)
    paid = np.zeros(N)
    nsell = np.zeros(N, dtype=np.int32)
    nbuy = np.zeros(N, dtype=np.int32)
    locs = [int(l) for l in rank_locs if l >= LOOKBACK and l + 1 < N]
    cash, sh = 1.0, {}
    eq[: locs[0] + 1] = 1.0
    picks, big, exa = [], [], []
    for j, loc in enumerate(locs):
        xl = loc + 1
        tg = mk.targets(loc)
        p = mk.exv[xl]
        tv = cp = 0.0
        ns = nb = 0
        tgs = set(tg)
        touched = []
        e_pre = cash + sum(q * p[s] for s, q in sh.items())     # equity at execution prices, before trading
        for s in list(sh):                                       # 1. exits
            if s not in tgs:
                v = sh.pop(s) * p[s]
                cash += v * (1 - cost)
                tv += v
                cp += v * cost
                ns += 1
                touched.append((s, "SELL"))
        equity = cash + sum(q * p[s] for s, q in sh.items())
        if tg:                                                   # 2. equal weight, 5% band
            slot = equity / TOP
            buys = []
            for s in tg:
                have = sh.get(s, 0.0) * p[s]
                delta = slot - have
                if s in sh and abs(delta) <= BAND * slot:
                    continue
                if delta < 0:
                    cash += -delta * (1 - cost)
                    sh[s] -= -delta / p[s]
                    tv += -delta
                    cp += -delta * cost
                    ns += 1
                    touched.append((s, "TRIM"))
                else:
                    buys.append((s, delta))
            need = sum(v * (1 + cost) for _, v in buys)
            scale = min(1.0, cash / need) if need > 0 else 1.0
            for s, v in buys:                                    # 3. buys / top-ups
                val = v * scale / (1 + cost)
                cash -= val * (1 + cost)
                sh[s] = sh.get(s, 0.0) + val / p[s]
                tv += val
                cp += val * cost
                nb += 1
                touched.append((s, "BUY"))
        traded[xl] += tv
        paid[xl] += cp
        nsell[xl] += ns
        nbuy[xl] += nb
        nxt = locs[j + 1] + 1 if j + 1 < len(locs) else N
        if sh:
            cols = np.fromiter(sh.keys(), dtype=np.int64)
            q = np.fromiter(sh.values(), dtype=float)
            seg = mk.valv[xl:nxt][:, cols]
            eq[xl:nxt] = cash + seg @ q
            if audit_big and nxt - xl > 1:
                # one-day moves beyond 25% in held names inside the holding segment (close to close)
                rr = seg[1:] / mk.valv[xl:nxt - 1][:, cols] - 1
                for a, b in zip(*np.where(np.abs(rr) > 0.25)):
                    big.append((str(mk.idx[xl + 1 + a].date()), str(mk.cols[cols[b]]), float(rr[a, b]),
                                float(q[b] * seg[a + 1, b] / eq[xl + a])))
        else:
            eq[xl:nxt] = cash
        if audit_exec:
            for s, side in touched:
                o_, c_ = mk.openv[xl, s], mk.closev[xl, s]
                if np.isfinite(o_) and np.isfinite(c_) and c_ > 0 and abs(o_ / c_ - 1) > 0.15:
                    exa.append((str(mk.idx[xl].date()), str(mk.cols[s]), side, float(o_), float(c_)))
        picks.append((int(loc), int(xl), [str(mk.cols[s]) for s in tg], float(e_pre)))
    return dict(eq=eq, traded=traded, paid=paid, nsell=nsell, nbuy=nbuy, picks=picks, big=big, exec_audit=exa)


# --------------------------------------------------------------------------------------------- metrics
def nw_t(x, lags=3):
    """Newey-West t of the mean (verbatim eng.nw_t)."""
    x = np.asarray(x, float)
    n = len(x)
    mu = x.mean()
    e = x - mu
    s = (e @ e) / n
    for L in range(1, lags + 1):
        w = 1 - L / (lags + 1)
        s += 2 * w * (e[L:] @ e[:-L]) / n
    se = np.sqrt(s / n)
    return mu / se if se > 0 else np.nan


def tr_series(nifty_w, t0_date):
    """NIFTY TR proxy on a window (price x 1.013^years)."""
    yrs = (nifty_w.index - t0_date).days / 365.25
    return nifty_w / nifty_w.iloc[0] * (1 + TRI) ** yrs


def month_end_values(e):
    """e: daily Series starting at T0 (a month-end). Returns month-end values incl. the T0 base."""
    me = e.groupby(e.index.to_period("M")).last()
    # T0 is the last session of its month, so the first group holds only T0 = the base value
    assert me.iloc[0] == e.iloc[0]
    return me


def cagr(e):
    yrs = (e.index[-1] - e.index[0]).days / 365.25
    return float((e.iloc[-1] / e.iloc[0]) ** (1 / yrs) - 1)


def maxdd(e):
    return float((e / e.cummax() - 1).min())


def window_metrics(e, nif, tr_, flows=None, covid=True, subs=None):
    """e, nif, tr_: daily Series on the same window (first element = T0). flows: dict of daily arrays
    (traded, paid as fraction-of-start units; nsell, nbuy counts) aligned with e (element 0 = T0)."""
    out = {}
    yrs = (e.index[-1] - e.index[0]).days / 365.25
    out["cagr"] = cagr(e)
    out["nifty_cagr"] = cagr(nif)
    out["nifty_tr_cagr"] = cagr(tr_)
    out["ex_nifty"] = out["cagr"] - out["nifty_cagr"]
    out["ex_nifty_tr"] = out["cagr"] - out["nifty_tr_cagr"]
    me, mn, mt = month_end_values(e), month_end_values(nif), month_end_values(tr_)
    rm, rn, rt = me.pct_change().iloc[1:], mn.pct_change().iloc[1:], mt.pct_change().iloc[1:]
    out["months"] = int(len(rm))
    out["t_nw_ex_tr"] = float(nw_t((rm - rt).values, 3))
    out["maxdd_daily"] = maxdd(e)
    out["maxdd_month"] = maxdd(me)
    out["worst_month"] = float(rm.min())
    out["best_month"] = float(rm.max())
    out["pos_months_pct"] = float((rm > 0).mean())
    out["zero_months_pct"] = float((rm.abs() < 1e-12).mean())
    out["nifty_pos_months_pct"] = float((rn > 0).mean())
    out["nifty_maxdd_daily"] = maxdd(nif)
    roll = (1 + rm).rolling(12).apply(np.prod, raw=True) - 1
    out["worst_12m"] = float(roll.min()) if roll.notna().any() else np.nan
    out["end_value_2L"] = float(CAPITAL * e.iloc[-1] / e.iloc[0])
    if flows is not None:
        prev = e.shift(1).values
        tv = flows["traded"][1:] / prev[1:]
        pc = flows["paid"][1:] / prev[1:]
        out["traded_pct_pa"] = float(np.nansum(tv) / yrs)
        out["cost_pct_pa"] = float(np.nansum(pc) / yrs)
        out["sell_orders_pa"] = float(flows["nsell"][1:].sum() / yrs)
        out["buy_orders_pa"] = float(flows["nbuy"][1:].sum() / yrs)
    if covid:
        w = e[(e.index >= "2020-01-31") & (e.index <= "2020-04-30")]
        out["covid_dd"] = maxdd(w) if len(w) else np.nan
    if subs:
        for name, (a, b) in subs.items():
            ee = e[(e.index >= a) & (e.index <= b)]
            nn = nif[(nif.index >= a) & (nif.index <= b)]
            tt = tr_[(tr_.index >= a) & (tr_.index <= b)]
            out[f"{name}_cagr"] = cagr(ee)
            out[f"{name}_ex_tr"] = cagr(ee) - cagr(tt)
            out[f"{name}_nifty_cagr"] = cagr(nn)
            out[f"{name}_maxdd_daily"] = maxdd(ee)
    return out, rm, rn, rt


def yearly_returns(e):
    """calendar-year returns of a daily Series starting at T0 (each year from the previous year-end or T0)."""
    ye = e.groupby(e.index.year).last()
    base = np.r_[e.iloc[0], ye.values[:-1]]
    return pd.Series(ye.values / base - 1, index=ye.index)
