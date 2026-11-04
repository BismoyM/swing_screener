"""
eng.py -- INDEPENDENT re-implementation of the live monthly momentum rule (written from the rule text and
momentum_lab/momentum_paper.py, not from momlib's simulator). Uses the researcher's cleaned Yahoo close panel
as INPUT only (momlib.load_yahoo), so data cleaning is shared but signal / regime / accounting are not.

Extra knobs for the robustness review: rebalance-day offset, skip-month, eligibility threshold, ffill limit,
regime MA length, band, top-N, cost, universe callables, a pick-level 'drop' hook (remove best trades).
"""
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "..", "momentum_long_history")
sys.dont_write_bytecode = True
if SRC not in sys.path:
    sys.path.insert(0, SRC)
import momlib as ml  # noqa: E402  (data loading only)

CA = (0.5, 1 / 3, 2 / 3, 0.25, 0.4, 0.6, 0.2, 0.1)


def load(clean=True):
    Y = ml.load_yahoo(clean=clean)
    return Y


class Panel:
    def __init__(self, close, nifty, ffill=3):
        self.close = close
        self.idx = close.index
        self.cols = np.array(close.columns)
        self.px = close.ffill(limit=ffill) if ffill > 0 else close.copy()
        self.val = close.ffill()
        r = self.px.pct_change(fill_method=None)
        x = 1 + r
        snap = pd.DataFrame(False, index=r.index, columns=r.columns)
        for f in CA:
            snap |= ((r < -0.25) & ((x / f - 1).abs() <= 0.03)).fillna(False)
        self.r = r.mask(snap, 0.0)
        self.lc = np.log1p(self.r.fillna(0.0)).cumsum().values
        self.cnt = self.px.notna().cumsum().values
        self.pxv = self.px.values
        self.valv = self.val.values
        n = nifty.reindex(close.index).ffill(limit=3)
        self.nifty = n
        nd = n.dropna()
        self._ma = {}
        self._nd = nd

    def ma(self, k):
        if k not in self._ma:
            self._ma[k] = self._nd.rolling(k).mean().reindex(self.idx)
        return self._ma[k]

    def mom_direct(self, loc, lookback=252, skip=0):
        """window-product definition, exactly as momentum_paper.pick_targets (slow, for the cross-check)."""
        w = self.px.iloc[loc - lookback:loc + 1]
        rr = w.pct_change(fill_method=None).iloc[1:]
        xx = 1 + rr
        ca = pd.DataFrame(False, index=rr.index, columns=rr.columns)
        for f in CA:
            ca |= ((rr.abs() > 0.25) & ((xx / f - 1).abs() <= 0.03)).fillna(False)
        clean = rr.mask(ca, 0.0)
        mom = (1 + clean.fillna(0)).prod() - 1
        elig = (w.notna().mean() >= 0.95) & self.px.iloc[loc].notna()
        return mom[elig]

    def mom(self, loc, lookback=252, skip=0, elig=0.95):
        """fast cumulative-log version; skip>0 ends the window `skip` sessions before loc (12-1 momentum)."""
        end = loc - skip
        if end - lookback < 0:
            return None
        m = np.exp(self.lc[end] - self.lc[end - lookback]) - 1
        lo = loc - lookback - 1
        n_ok = self.cnt[loc] - (self.cnt[lo] if lo >= 0 else 0)
        ok = (n_ok >= elig * (lookback + 1)) & ~np.isnan(self.pxv[loc])
        return pd.Series(m[ok], index=self.cols[ok])


def rebal_dates(idx, mode="last", offset=0):
    """mode 'last': the trading day `offset` sessions before each month's last session;
       mode 'first': the trading day `offset` sessions after each month's first session."""
    s = pd.Series(np.arange(len(idx)), index=idx)
    g = s.groupby(idx.to_period("M"))
    if mode == "last":
        pos = g.max().values - offset
        lo = g.min().values
        pos = np.maximum(pos, lo)
    else:
        pos = g.min().values + offset
        hi = g.max().values
        pos = np.minimum(pos, hi)
    return idx[pos]


def run(P, universe=None, lookback=252, skip=0, top=10, cost=0.002, ma=200, band=0.05, elig=0.95,
        mode="last", offset=0, regime=True, start="2009-12-01", end="2026-10-31", drop_picks=None,
        daily=False, cost_buy=None, cost_sell=None, direct=False, collect=False):
    """Returns dict(mon=DataFrame per holding period, dly=Series or None, picks=DataFrame, trades=DataFrame,
    univ=dict period->Series of next-period returns of eligible universe names (if collect))."""
    cb = cost if cost_buy is None else cost_buy
    cs = cost if cost_sell is None else cost_sell
    idx = P.idx
    rbs = rebal_dates(idx, mode, offset)
    rbs = rbs[(rbs >= pd.Timestamp(start)) & (rbs <= pd.Timestamp(end))]
    static = None if universe is None or callable(universe) else set(universe)
    hold = {}            # sym -> value
    entry = {}
    cash = 1.0
    rows, picks, trades, dl = [], [], [], []
    univ = {}
    mav = P.ma(ma)
    for i in range(len(rbs) - 1):
        d, nd = rbs[i], rbs[i + 1]
        loc = idx.get_loc(d)
        nloc = idx.get_loc(nd)
        m = (P.mom_direct(loc, lookback) if loc >= lookback else None) if direct else P.mom(loc, lookback, skip, elig)
        if m is None:
            continue
        if static is not None:
            m = m[m.index.isin(static)]
        elif callable(universe):
            u = universe(d)
            m = m[m.index.isin(u)]
        m = m.dropna()
        nx, mx = P.nifty.loc[d], mav.loc[d]
        on = (bool(np.isfinite(mx) and np.isfinite(nx) and nx > mx)) if regime else True
        tg = list(m.sort_values(ascending=False, kind="mergesort").index[:top]) if (on and len(m) >= top) else []
        p0 = P.valv[loc]
        p1 = P.valv[nloc]
        colpos = {c: k for k, c in enumerate(P.cols)} if not hasattr(P, "_cp") else P._cp
        P._cp = colpos
        e_pre = cash + sum(hold.values())
        traded = 0.0
        for s in list(hold):
            if s not in tg:
                v = hold.pop(s)
                cash += v * (1 - cs)
                traded += v
                ep, ed = entry.pop(s)
                trades.append((s, ed, d, p0[colpos[s]] / ep - 1))
        eq = cash + sum(hold.values())
        slot = eq / top if tg else 0.0
        buys = []
        for s in tg:
            have = hold.get(s, 0.0)
            dv = slot - have
            if s in hold and abs(dv) <= band * slot:
                continue
            if dv < 0:
                cash += -dv * (1 - cs)
                hold[s] = have + dv
                traded += -dv
            else:
                buys.append((s, dv))
        need = sum(v * (1 + cb) for _, v in buys)
        sc = min(1.0, cash / need) if need > 0 else 1.0
        for s, v in buys:
            val = v * sc / (1 + cb)
            cash -= val * (1 + cb)
            if s not in hold:
                entry[s] = (p0[colpos[s]], d)
            hold[s] = hold.get(s, 0.0) + val
            traded += val
        names = list(hold)
        rel = {s: p1[colpos[s]] / p0[colpos[s]] for s in names}
        if drop_picks is not None:
            for s in names:
                if (str(nd.to_period("M")), s) in drop_picks:
                    rel[s] = 1.0
        if collect:
            uu = m.index
            cp = np.array([colpos[s] for s in uu])
            univ[nd] = pd.Series(p1[cp] / p0[cp] - 1, index=uu)
        if daily:
            if names:
                cp = np.array([colpos[s] for s in names])
                seg = P.valv[loc:nloc + 1][:, cp] / p0[cp]
                w = np.array([hold[s] for s in names])
                path = seg @ w + cash
            else:
                path = np.full(nloc - loc + 1, cash)
            ser = pd.Series(path, index=idx[loc:nloc + 1])
            dl.append(ser if not dl else ser.iloc[1:])
        gross = np.mean([rel[s] - 1 for s in names]) if names else 0.0
        for s in names:
            picks.append((nd, s, rel[s] - 1))
            hold[s] *= rel[s]
        e_next = cash + sum(hold.values())
        rows.append(dict(start=d, end=nd, month=str(nd.to_period("M")), risk_on=on, picks=len(names),
                         winners=int(sum(rel[s] > 1 for s in names)), gross=gross,
                         cost=traded * (cb + cs) / 2 / e_pre if e_pre > 0 else 0.0,
                         ret=e_next / e_pre - 1, nifty=float(P.nifty.loc[nd] / P.nifty.loc[d] - 1),
                         names=";".join(names)))
    mon = pd.DataFrame(rows)
    if len(mon):
        mon = mon.set_index("month")
    dly = None
    if daily and dl:
        dly = pd.concat(dl)
        dly = dly[~dly.index.duplicated(keep="last")]
    return dict(mon=mon, dly=dly, picks=pd.DataFrame(picks, columns=["end", "symbol", "ret"]),
                trades=pd.DataFrame(trades, columns=["symbol", "entry", "exit", "ret"]), univ=univ)


def liquidity_rank(Y, window=126, minp=100):
    tv = (Y["close"] * Y["volume"]).where(Y["volume"] > 0)
    return tv.rolling(window, min_periods=minp).mean().rank(axis=1, ascending=False)


def top_liquid(rank, k):
    def f(d):
        r = rank.loc[d]
        return set(r.index[(r <= k).values])
    return f


# ------------------------------------------------------------------------------------------- statistics
def cagr_dates(mon, a, b):
    """CAGR using elapsed calendar time between first 'start' and last 'end' of the holding periods whose END
    falls inside [a, b] (period labels)."""
    t = mon[(mon.index >= a) & (mon.index <= b)]
    if len(t) == 0:
        return np.nan
    tot = float((1 + t.ret).prod())
    yrs = (t.end.iloc[-1] - t.start.iloc[0]).days / 365.25
    return tot ** (1 / yrs) - 1


def cagr_m(r):
    r = pd.Series(r)
    return float((1 + r).prod() ** (12 / len(r)) - 1) if len(r) else np.nan


def maxdd(r):
    eq = (1 + pd.Series(r)).cumprod()
    eq = pd.concat([pd.Series([1.0]), eq.reset_index(drop=True)])
    return float((eq / eq.cummax() - 1).min())


def nw_t(x, lags=3):
    x = np.asarray(x, float)
    n = len(x)
    mu = x.mean()
    e = x - mu
    g0 = (e @ e) / n
    s = g0
    for L in range(1, lags + 1):
        w = 1 - L / (lags + 1)
        s += 2 * w * (e[L:] @ e[:-L]) / n
    se = np.sqrt(s / n)
    return mu / se if se > 0 else np.nan


def iid_t(x):
    x = np.asarray(x, float)
    return x.mean() / (x.std(ddof=1) / np.sqrt(len(x)))


def block_boot_diff(r, b, n=5000, block=6, seed=11):
    """stationary-ish circular block bootstrap of the CAGR difference r vs b (aligned monthly series)."""
    r = np.asarray(r, float)
    b = np.asarray(b, float)
    T = len(r)
    rng = np.random.default_rng(seed)
    out = np.empty(n)
    nb = int(np.ceil(T / block))
    for k in range(n):
        st = rng.integers(0, T, nb)
        ii = (st[:, None] + np.arange(block)[None, :]).ravel()[:T] % T
        out[k] = (np.prod(1 + r[ii]) ** (12 / T) - 1) - (np.prod(1 + b[ii]) ** (12 / T) - 1)
    return out
