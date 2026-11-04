"""
vlib.py -- verifier's INDEPENDENT re-implementation (written from prereg text / rule text; nothing imported from
round4/timing_tranches or round3 momlib). Data files are read directly.

  * Yahoo panel cleaning per round-3 prereg steps 1-5 (incl. deviation D1: spike measured vs NIFTY, processed
    in date order on the progressively cleaned series)
  * point-in-time liquidity universe (trailing 126-session mean of close*volume, volume>0, min 100 obs)
  * F&O panel with the momentum_monthly split rule (ratio<0.6 ~ 1/k, k in 2,3,4,5,10 within 6%)
  * live rule engine: 252-session window product of daily returns (direct window product, not cum-logs),
    split-snap neutralisation, 95% eligibility, NIFTY>200SMA regime, top-10, 5% band, cost per side,
    rank at close of d, trade at open of d+1, daily marks at last close
"""
import os

import numpy as np
import pandas as pd

R3 = "/root/Bismoy_new/bismoy/swing_screener/research_lab/round3"
YPKL = os.path.join(R3, "yahoo_daily.pkl")
PANEL = "/root/Bismoy_new/bismoy/gamma_lab_data/parquet/underlying_panel.parquet"

# round-3 prereg step 5 (data facts listed in the prereg text): level shift days -> that day's return set to 0
LEVEL_SHIFT_DAYS = [("CGCL", "2024-01-01"), ("GPIL", "2024-01-01"), ("MOTILALOFS", "2024-01-01"),
                    ("CONCOR", "2025-01-01"), ("TRENT", "2026-01-01"), ("MOTHERSON", "2022-01-14"),
                    ("ADANIENT", "2015-06-03"), ("JSL", "2015-11-19"), ("MFSL", "2016-01-27"),
                    ("ABREL", "2019-10-11"), ("STAR", "2024-12-06"), ("ABFRL", "2025-05-22"),
                    ("TMPV", "2025-10-14"), ("VEDL", "2026-04-30")]
SPLIT_SNAP = (0.5, 1 / 3, 2 / 3, 0.25, 0.4, 0.6, 0.2, 0.1)   # live momentum_paper ratios
LB, NTOP, SMA, BAND, ELIG = 252, 10, 200, 0.05, 0.95
TR_YIELD = 0.013


# --------------------------------------------------------------------------------------------- Yahoo
def load_yahoo(stale=True, spikes=True, shifts=True, verbose=False):
    d = pd.read_pickle(YPKL)
    C = d["close"].iloc[:-1].copy()
    O = d["open"].iloc[:-1].copy()
    V = d["volume"].iloc[:-1].copy()
    H = d["high"].iloc[:-1].copy()
    Lw = d["low"].iloc[:-1].copy()
    # step 2: sessions where < 50% of already-started names have a close
    started = (C.notna().cumsum() > 0).sum(axis=1)
    cov = C.notna().sum(axis=1) / started.replace(0, np.nan)
    keep = cov >= 0.5
    dropped = list(C.index[~keep])
    C, O, V, H, Lw = C[keep], O[keep], V[keep], H[keep], Lw[keep]
    info = {"dropped": [str(x.date()) for x in dropped]}
    if stale:
        m = (V == 0) & (C == C.shift(1)) & C.notna()
        info["stale"] = int(m.values.sum())
        C = C.mask(m)
        O = O.mask(m)
    nif = d["nifty"].reindex(C.index).ffill()
    lnn = np.log(nif.values)
    if spikes:
        thr = np.log(1.35)
        arr = C.values.copy()
        oarr = O.values.copy()
        log = []
        for j in range(arr.shape[1]):
            x = arr[:, j]
            pos = np.flatnonzero(~np.isnan(x))
            if len(pos) < 2:
                continue
            k = 1
            prev = pos[0]
            while k < len(pos):
                i = pos[k]
                ex = np.log(x[i] / x[prev]) - (lnn[i] - lnn[prev])
                if abs(ex) > thr:
                    back = None
                    for q in range(k + 1, min(k + 4, len(pos))):
                        if abs(x[pos[q]] / x[prev] - 1) <= 0.10:
                            back = q
                            break
                    if back is not None:
                        bad = pos[k:back]
                        arr[bad, j] = np.nan
                        oarr[bad, j] = np.nan
                        log.append((C.columns[j], str(C.index[i].date()), len(bad)))
                        k = back
                        continue
                prev = i
                k += 1
        C = pd.DataFrame(arr, index=C.index, columns=C.columns)
        O = pd.DataFrame(oarr, index=O.index, columns=O.columns)
        info["spikes"] = log
    if shifts:
        sl = []
        for s, day in LEVEL_SHIFT_DAYS:
            day = pd.Timestamp(day)
            if s not in C.columns or day not in C.index or not np.isfinite(C.at[day, s]):
                sl.append((s, str(day.date()), None))
                continue
            pre = C.loc[C.index < day, s].dropna()
            ratio = C.at[day, s] / pre.iloc[-1]
            C.loc[C.index < day, s] = C.loc[C.index < day, s] * ratio
            O.loc[O.index < day, s] = O.loc[O.index < day, s] * ratio
            sl.append((s, str(day.date()), round(float(ratio), 4)))
        info["shifts"] = sl
    nifty = d["nifty"].reindex(C.index).ffill(limit=3)
    return dict(close=C, open=O, volume=V, high=H, low=Lw, nifty=nifty, info=info, raw=d)


def liq_rank(C, V, window=126, minp=100, lag=0):
    tv = (C * V).where(V > 0)
    m = tv.rolling(window, min_periods=minp).mean()
    if lag:
        m = m.shift(lag)
    return m.rank(axis=1, ascending=False, method="average")


# --------------------------------------------------------------------------------------------- panel
def split_rule(px):
    """momentum_monthly-style split detection: one-day ratio < 0.6 within 6% of 1/k -> earlier prices / k."""
    px = px.sort_index().copy()
    events = []
    for s in px.columns:
        ser = px[s].copy()
        ratio = ser / ser.ffill().shift(1)
        for day in ratio.index[(ratio < 0.6).fillna(False).values]:
            rr = float(ratio.loc[day])
            for k in (2, 3, 4, 5, 10):
                if abs(rr * k - 1) <= 0.06:
                    events.append((s, day, k, rr))
                    break
    for s, day, k, rr in events:
        px.loc[px.index < day, s] = px.loc[px.index < day, s] / k
    return px, events


def load_panel():
    u = pd.read_parquet(PANEL)
    u["trade_date"] = pd.to_datetime(u["trade_date"])
    u = u[~u["is_index"].astype(bool)]
    C = u.pivot_table(index="trade_date", columns="symbol", values="close").sort_index()
    O = u.pivot_table(index="trade_date", columns="symbol", values="open").sort_index().reindex(index=C.index, columns=C.columns)
    Ca, ev = split_rule(C)
    Oa = O.copy()
    for s, day, k, rr in ev:
        Oa.loc[Oa.index < day, s] = Oa.loc[Oa.index < day, s] / k
    return Ca, Oa, ev, C, O


# --------------------------------------------------------------------------------------------- engine
class Book:
    """Everything the live rule needs on one price panel (closes C, opens O, NIFTY n, universe mask U)."""

    def __init__(self, C, O, nifty, U=None):
        self.idx = C.index
        self.cols = np.array(C.columns)
        px = C.ffill(limit=3)
        r = px.pct_change(fill_method=None)
        g = 1.0 + r
        snap = np.zeros(r.shape, dtype=bool)
        rv, gv = r.values, g.values
        with np.errstate(invalid="ignore"):
            for f in SPLIT_SNAP:
                snap |= (rv < -0.25) & (np.abs(gv / f - 1) <= 0.03)
        gv = np.where(snap, 1.0, gv)
        gv = np.where(np.isnan(gv), 1.0, gv)
        self.G = gv                                   # daily gross returns, NaN -> 1, snapped -> 1
        self.pxok = ~np.isnan(px.values)
        self.cumok = np.vstack([np.zeros((1, px.shape[1]), dtype=np.int64), np.cumsum(self.pxok, axis=0)])
        self.val = C.ffill().values                   # marks: last close
        o = O.reindex(index=C.index, columns=C.columns).values
        c = C.values
        ex = np.where(np.isnan(o), c, o)
        ex = np.where(np.isnan(ex), self.val, ex)
        self.ex = ex
        self.o, self.c = o, c
        n = nifty.reindex(C.index).ffill(limit=3)
        sma = n.dropna().rolling(SMA).mean().reindex(C.index)
        self.on = ((n > sma) & n.notna() & sma.notna()).values
        self.nifty = n
        self.U = None if U is None else U.reindex(index=C.index, columns=C.columns).fillna(False).values.astype(bool)
        self._mom = {}

    def mom(self, loc):
        if loc not in self._mom:
            self._mom[loc] = np.prod(self.G[loc - LB + 1: loc + 1], axis=0) - 1.0   # 252 daily returns
        return self._mom[loc]

    def picks(self, loc):
        if loc < LB or not self.on[loc]:
            return []
        nok = self.cumok[loc + 1] - self.cumok[loc + 1 - (LB + 1)] if loc + 1 - (LB + 1) >= 0 else self.cumok[loc + 1]
        ok = (nok >= ELIG * (LB + 1)) & self.pxok[loc]
        if self.U is not None:
            ok = ok & self.U[loc]
        cand = np.flatnonzero(ok)
        if len(cand) < NTOP:
            return []
        m = self.mom(loc)[cand]
        order = np.argsort(-m, kind="stable")[:NTOP]
        return list(cand[order])


def rank_days(idx, o):
    per = idx.to_period("M")
    pos = np.arange(len(idx))
    out = []
    for p in pd.unique(per):
        a = pos[per == p]
        out.append(a[-1] if o == "L" else a[min(int(o), len(a)) - 1])
    return np.array(out)


def run(book, days, cost):
    N = len(book.idx)
    days = [int(x) for x in days if x >= LB and x + 1 < N]
    eq = np.ones(N)
    tv = np.zeros(N)
    nsell = np.zeros(N)
    nbuy = np.zeros(N)
    q = np.zeros(len(book.cols))
    cash = 1.0
    log = []
    for k, d in enumerate(days):
        x = d + 1
        P = book.ex[x]
        tg = book.picks(d)
        tgset = set(tg)
        held = np.flatnonzero(q > 0)
        traded = 0.0
        ns = nb = 0
        for s in held:
            if s not in tgset:
                v = q[s] * P[s]
                cash += v * (1 - cost)
                traded += v
                q[s] = 0.0
                ns += 1
        if tg:
            eqx = cash + float(np.dot(q[q > 0], P[q > 0]))
            slot = eqx / NTOP
            buys = []
            for s in tg:
                have = q[s] * P[s]
                dlt = slot - have
                if q[s] > 0 and abs(dlt) <= BAND * slot:
                    continue
                if dlt < 0:
                    cash += (-dlt) * (1 - cost)
                    q[s] -= (-dlt) / P[s]
                    traded += -dlt
                    ns += 1
                else:
                    buys.append((s, dlt))
            need = sum(v for _, v in buys) * (1 + cost)
            sc = min(1.0, cash / need) if need > 0 else 1.0
            for s, v in buys:
                amt = v * sc / (1 + cost)
                cash -= amt * (1 + cost)
                q[s] += amt / P[s]
                traded += amt
                nb += 1
        tv[x] += traded
        nsell[x] += ns
        nbuy[x] += nb
        end = days[k + 1] + 1 if k + 1 < len(days) else N
        h = np.flatnonzero(q > 0)
        eq[x:end] = cash + (book.val[x:end][:, h] @ q[h] if len(h) else 0.0)
        log.append((d, x, [book.cols[s] for s in tg]))
    first = days[0]
    eq[: first + 1] = 1.0
    return dict(eq=eq, tv=tv, nsell=nsell, nbuy=nbuy, log=log)


# --------------------------------------------------------------------------------------------- metrics
def cagr(s):
    y = (s.index[-1] - s.index[0]).days / 365.25
    return (s.iloc[-1] / s.iloc[0]) ** (1 / y) - 1


def mdd(s):
    return float((s / s.cummax() - 1).min())


def nwt(x, L=3):
    x = np.asarray(x, float)
    n = len(x)
    e = x - x.mean()
    v = e @ e / n
    for l in range(1, L + 1):
        v += 2 * (1 - l / (L + 1)) * (e[l:] @ e[:-l]) / n
    return x.mean() / np.sqrt(v / n)


def metrics(e, nif, tr):
    me = e.groupby(e.index.to_period("M")).last()
    mt = tr.groupby(tr.index.to_period("M")).last()
    rm = me.pct_change().iloc[1:]
    rt = mt.pct_change().iloc[1:]
    out = dict(cagr=cagr(e), ex_tr=cagr(e) - cagr(tr), ex_n=cagr(e) - cagr(nif), mdd=mdd(e), mdd_m=mdd(me),
               pos=float((rm > 0).mean()), t=nwt((rm - rt).values), months=len(rm))
    return out, rm
