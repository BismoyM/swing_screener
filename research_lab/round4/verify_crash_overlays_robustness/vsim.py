"""vsim.py -- verifier's OWN simulator for the monthly momentum rotation with 3 overlays (none / ma200 / stop15).

Written from prereg.json text, NOT from the researcher's engine.py. Shares only the cleaned Yahoo input
(momlib.load_yahoo via the round-3 loader). Momentum, universe ranking, regime, stop and accounting are
re-implemented here so the researcher's numbers can be cross-checked.
"""
import os
import sys

sys.dont_write_bytecode = True
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

LAB = "/root/Bismoy_new/bismoy/swing_screener/research_lab"
sys.path.insert(0, os.path.join(LAB, "round3", "momentum_long_history"))
import momlib as ml  # noqa: E402

CA = (0.5, 1 / 3, 2 / 3, 0.25, 0.4, 0.6, 0.2, 0.1)


def load():
    return ml.load_yahoo(clean=True)


def my_liq_rank(Y, k):
    tv = (Y["close"] * Y["volume"]).where(Y["volume"] > 0)
    rk = tv.rolling(126, min_periods=100).mean().rank(axis=1, ascending=False)
    return (rk <= k).values  # NaN -> False


class Mkt:
    def __init__(self, Y):
        c = Y["close"]
        self.idx = c.index
        self.cols = np.array(c.columns)
        px = c.ffill(limit=3)
        r = px.pct_change(fill_method=None)
        snap = np.zeros(r.shape, dtype=bool)
        rv = r.values
        with np.errstate(invalid="ignore"):
            for f in CA:
                snap |= (rv < -0.25) & (np.abs((1 + rv) / f - 1) <= 0.03)
        rv = np.where(snap, 0.0, rv)
        self.lr = np.log1p(np.nan_to_num(rv, nan=0.0))
        self.clr = np.cumsum(self.lr, axis=0)
        self.pxv = px.values
        self.ok_cnt = np.cumsum(~np.isnan(self.pxv), axis=0)
        self.val = c.ffill().values
        o = Y["open"].reindex(index=c.index, columns=c.columns).values
        cc = c.values
        ex = np.where(np.isfinite(o), o, cc)
        self.exe = np.where(np.isfinite(ex), ex, self.val)
        n = Y["nifty"].reindex(c.index).ffill(limit=3)
        nd = n.dropna()
        self.nif = n.values
        self.ma200 = nd.rolling(200).mean().reindex(c.index).values
        per = c.index.to_period("M")
        s = pd.Series(np.arange(len(c)), index=c.index)
        g = s.groupby(per)
        self.mlast = g.max().values
        self.mfirst = g.min().values
        self.mlab = g.max().index

    def momentum(self, i, L=252):
        if i - L < 0:
            return None, None
        m = np.exp(self.clr[i] - self.clr[i - L]) - 1
        lo = i - L - 1
        cnt = self.ok_cnt[i] - (self.ok_cnt[lo] if lo >= 0 else 0)
        ok = (cnt >= 0.95 * (L + 1)) & ~np.isnan(self.pxv[i])
        return m, ok


def run(M, U, overlay="none", cost=0.002, top=10, band=0.05, stop=0.15, offset=0):
    T, N = M.val.shape
    sh = np.zeros(N)
    ent = np.full(N, np.nan)
    cash = 1.0
    eq = np.full(T, np.nan)
    last = 0
    sigs = np.maximum(M.mlast - offset, M.mfirst)
    for i in sigs:
        x = i + 1
        if x >= T:
            break
        m, ok = M.momentum(i)
        if m is None:
            continue
        # value rows last..i with current holdings
        hold = np.where(sh > 0)[0]
        hv = M.val[last:x][:, hold] @ sh[hold] if len(hold) else 0.0
        eq[last:x] = cash + hv
        last = x
        cand = np.where(ok & U[i])[0]
        cand = cand[np.argsort(-m[cand], kind="mergesort")]
        tg = list(cand[:top]) if len(cand) >= top else []
        if overlay == "ma200":
            if not (np.isfinite(M.ma200[i]) and np.isfinite(M.nif[i]) and M.nif[i] > M.ma200[i]):
                tg = []
        if overlay == "stop15":
            bad = {j for j in np.where(sh > 0)[0] if M.val[i, j] <= (1 - stop) * ent[j]}
            tg = [j for j in tg if j not in bad]
        p = M.exe[x]
        for j in np.where(sh > 0)[0]:
            if j not in tg:
                cash += sh[j] * p[j] * (1 - cost)
                sh[j] = 0.0
                ent[j] = np.nan
        hold = np.where(sh > 0)[0]
        equity = cash + (float(sh[hold] @ p[hold]) if len(hold) else 0.0)
        if not tg:
            continue
        slot = equity / top
        buys = []
        for j in tg:
            have = sh[j] * p[j]
            d = slot - have
            if sh[j] > 0 and abs(d) <= band * slot:
                continue
            if d < 0:
                cash += -d * (1 - cost)
                sh[j] -= -d / p[j]
            else:
                buys.append((j, d))
        need = sum(d * (1 + cost) for _, d in buys)
        sc = min(1.0, cash / need) if need > 0 else 1.0
        for j, d in buys:
            v = d * sc / (1 + cost)
            cash -= v * (1 + cost)
            ns = v / p[j]
            ent[j] = p[j] if sh[j] <= 0 else (sh[j] * ent[j] + ns * p[j]) / (sh[j] + ns)
            sh[j] += ns
    held = sh > 0
    eq[last:] = cash + (M.val[last:][:, held] @ sh[held] if held.any() else 0.0)
    me = M.mlast
    s = pd.Series(eq[me], index=M.mlab)
    return dict(eq=eq, mon=s.pct_change(), meq=s)


def stats(res, M, a, b):
    mon = res["mon"]
    pa, pb = pd.Period(a, "M"), pd.Period(b, "M")
    r = mon[(mon.index >= pa) & (mon.index <= pb)].values
    n = len(r)
    base_row = M.mlast[list(M.mlab).index(pa - 1)]
    end_row = M.mlast[list(M.mlab).index(pb)]
    d = res["eq"][base_row:end_row + 1]
    dd = float((d / np.maximum.accumulate(d) - 1).min())
    return dict(cagr=float(np.prod(1 + r) ** (12 / n) - 1), maxdd_daily=dd, n=n)
