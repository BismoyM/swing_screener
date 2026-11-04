"""vengine.py -- verifier's OWN simulator of the monthly momentum rotation + the 8 pre-registered overlays.

Written from round4/crash_overlays/prereg.json text (strategy_frozen, overlays_exactly_these_8, metrics);
nothing imported from the researcher's engine.py / eng.py / momlib.py.
"""
import numpy as np
import pandas as pd

CA = (0.5, 1 / 3, 2 / 3, 0.25, 0.4, 0.6, 0.2, 0.1)
TOP, LB, BAND = 10, 252, 0.05
OVERLAYS = ["none", "ma200", "ma100", "sma10m", "absmom", "breadth", "voltarget", "stop15"]


class Mkt:
    def __init__(self, close, opn, nifty, unis, ffill=3):
        self.idx = close.index
        self.cols = np.array(close.columns)
        self.T, self.N = close.shape
        px = close.ffill(limit=ffill)
        self.px = px.values
        self.val = close.ffill().values
        r = px.pct_change(fill_method=None)
        x = (1 + r).values
        drop = (r < -0.25).values
        snap = np.zeros_like(drop)
        with np.errstate(invalid="ignore"):
            for f in CA:
                snap |= drop & (np.abs(x / f - 1) <= 0.03)
        rv = r.values.copy()
        rv[snap] = 0.0
        self.ret = rv                                    # daily returns, split-like drops neutralised
        self.L = np.cumsum(np.log1p(np.nan_to_num(rv, nan=0.0)), axis=0)
        self.cnt = np.cumsum(np.isfinite(self.px), axis=0)
        c = close.values
        if opn is not None:
            o = opn.reindex(index=close.index, columns=close.columns).values
            e = np.where(np.isfinite(o), o, c)
        else:
            e = c.copy()
        self.xopen = np.where(np.isfinite(e), e, self.val)
        n = nifty.reindex(close.index).ffill(limit=3)
        self.nif = n.values
        nd = n.dropna()
        self.ma = {k: nd.rolling(k).mean().reindex(close.index).values for k in (100, 200)}
        sma = px.rolling(200, min_periods=180).mean()
        ab = (px.values > sma.values).astype(float)
        ab[~(np.isfinite(sma.values) & np.isfinite(px.values))] = np.nan
        self.above = ab
        per = self.idx.to_period("M")
        pos = np.arange(self.T)
        g = pd.Series(pos, index=self.idx).groupby(per)
        self.mfirst = g.min().values
        self.mlast = g.max().values
        self.mlab = pd.PeriodIndex(g.min().index, freq="M")
        self.days = (self.idx - self.idx[0]).days.values.astype(float)
        self.unis = unis

    def momentum(self, i):
        if i - LB < 0:
            return None, None
        m = np.exp(self.L[i] - self.L[i - LB]) - 1
        lo = i - LB - 1
        n_ok = self.cnt[i] - (self.cnt[lo] if lo >= 0 else 0)
        ok = (n_ok >= 0.95 * (LB + 1)) & np.isfinite(self.px[i])
        return m, ok


def run(M, overlay, uni, offset=0, fill="open", cost=0.002, cash_rate=0.0, none_run=None, stop=0.15,
        vol_target=0.15, vol_win=60, ma_len=None):
    U = M.unis[uni] if isinstance(uni, str) else uni
    T, N = M.T, M.N
    sig = np.maximum(M.mlast - offset, M.mfirst)
    gday = (1.0 + cash_rate) ** (1 / 365.0)
    cash = 1.0
    cday = None
    sh = np.zeros(N)
    entry = np.full(N, np.nan)
    eq = np.full(T, np.nan)
    inv = np.zeros(T)
    last = 0                       # first row not yet marked
    log = []
    first_x = None

    def mark(a, b):
        if b <= a:
            return
        h = np.nonzero(sh > 0)[0]
        hv = M.val[a:b][:, h] @ sh[h] if len(h) else np.zeros(b - a)
        cv = np.full(b - a, cash) if cday is None else cash * gday ** np.maximum(M.days[a:b] - cday, 0.0)
        eq[a:b] = cv + hv
        inv[a:b] = hv / (cv + hv)

    for k, i in enumerate(sig):
        x = i + 1 if fill == "open" else i
        if x >= T:
            break
        m, ok = M.momentum(i)
        if m is None:
            continue
        if cday is None:
            cday = M.days[i]
        c = np.nonzero(ok & U[i])[0]
        order = c[np.argsort(-m[c], kind="stable")]
        tg = [int(j) for j in order[:TOP]] if len(order) >= TOP else []
        e = 1.0
        nstop = 0
        if overlay in ("ma200", "ma100"):
            L = ma_len if ma_len else (200 if overlay == "ma200" else 100)
            mv = M.ma[L][i] if L in M.ma else np.nan
            e = 1.0 if (np.isfinite(mv) and np.isfinite(M.nif[i]) and M.nif[i] > mv) else 0.0
        elif overlay == "sma10m":
            if k >= 9:
                w = M.nif[sig[k - 9:k + 1]]
                e = 1.0 if (np.all(np.isfinite(w)) and M.nif[i] > w.mean()) else 0.0
            else:
                e = 0.0
        elif overlay == "absmom":
            e = 1.0 if (i >= LB and np.isfinite(M.nif[i - LB]) and np.isfinite(M.nif[i])
                        and M.nif[i] / M.nif[i - LB] > 1) else 0.0
        elif overlay == "breadth":
            a = M.above[i][U[i]]
            a = a[np.isfinite(a)]
            e = 1.0 if (len(a) and a.mean() > 0.5) else 0.0
        elif overlay == "voltarget":
            ne, nb = none_run["eq"], none_run["book_start"]
            rr = None
            if nb is not None and i - vol_win + 1 >= nb:
                rr = ne[i - vol_win + 1:i + 1] / ne[i - vol_win:i] - 1
            elif tg:
                with np.errstate(all="ignore"):
                    rr = np.nanmean(M.ret[i - vol_win + 1:i + 1][:, tg], axis=1)
                rr = rr[np.isfinite(rr)]
            if rr is not None and len(rr) > 1:
                s = float(np.std(rr, ddof=1) * np.sqrt(252))
                e = min(1.0, vol_target / s) if s > 0 else 1.0
        elif overlay == "stop15":
            held = np.nonzero(sh > 0)[0]
            hit = {int(j) for j in held if M.val[i, j] <= (1 - stop) * entry[j]}
            nstop = sum(1 for j in tg if j in hit)
            tg = [j for j in tg if j not in hit]
        if e <= 0:
            tg = []
        # mark pre-trade rows
        if fill == "open":
            mark(last, x)
        else:
            mark(last, x + 1)
        if cday is not None:
            cash *= gday ** (M.days[x] - cday)
            cday = M.days[x]
        p = M.xopen[x] if fill == "open" else M.val[x]
        held = np.nonzero(sh > 0)[0]
        eq_pre = cash + float(sh[held] @ p[held])
        traded = 0.0
        ts = set(tg)
        for j in held:
            if j not in ts:
                v = sh[j] * p[j]
                cash += v * (1 - cost)
                traded += v
                sh[j] = 0.0
                entry[j] = np.nan
        held = np.nonzero(sh > 0)[0]
        equity = cash + float(sh[held] @ p[held])
        slot = e * equity / TOP if tg else 0.0
        buys = []
        for j in tg:
            have = sh[j] * p[j]
            dv = slot - have
            if sh[j] > 0 and abs(dv) <= BAND * slot:
                continue
            if dv < 0:
                cash += -dv * (1 - cost)
                traded += -dv
                sh[j] -= -dv / p[j]
            else:
                buys.append((j, dv))
        need = sum(dv * (1 + cost) for _, dv in buys)
        scl = min(1.0, cash / need) if need > 0 else 1.0
        for j, dv in buys:
            v = dv * scl / (1 + cost)
            cash -= v * (1 + cost)
            ns = v / p[j]
            entry[j] = p[j] if sh[j] <= 0 else (sh[j] * entry[j] + ns * p[j]) / (sh[j] + ns)
            sh[j] += ns
            traded += v
        if first_x is None and tg:
            first_x = x
        log.append(dict(sig_row=int(i), x_row=int(x), sig_date=M.idx[i], x_date=M.idx[x], e=e, n=len(tg),
                        nstop=nstop, turnover=traded / eq_pre if eq_pre > 0 else 0.0,
                        names=";".join(M.cols[j] for j in tg)))
        last = x if fill == "open" else x + 1
    mark(last, T)
    me = M.mlast
    eqm = eq[me]
    with np.errstate(all="ignore"):
        ret = np.r_[np.nan, eqm[1:] / eqm[:-1] - 1]
        nm = M.nif[me]
        nret = np.r_[np.nan, nm[1:] / nm[:-1] - 1]
    expo = np.array([inv[M.mfirst[q]:M.mlast[q] + 1].mean() for q in range(len(me))])
    mon = pd.DataFrame(dict(eq=eqm, ret=ret, nifty=nret, tri=nret + 0.013 / 12, expo=expo, last_row=me),
                       index=M.mlab)
    bstart = None if first_x is None else (first_x if fill == "open" else first_x + 1)
    return dict(eq=eq, inv=inv, mon=mon, log=pd.DataFrame(log), book_start=bstart, idx=M.idx)


def nw_t(x, lags=3):
    x = np.asarray(x, float)
    n = len(x)
    e = x - x.mean()
    s = e @ e / n
    for L in range(1, lags + 1):
        s += 2 * (1 - L / (lags + 1)) * (e[L:] @ e[:-L]) / n
    return x.mean() / np.sqrt(s / n)


def metrics(res, a, b):
    mon = res["mon"]
    pa, pb = pd.Period(a, "M"), pd.Period(b, "M")
    t = mon[(mon.index >= pa) & (mon.index <= pb)]
    r = t.ret.values
    n = len(r)
    base = mon.loc[pa - 1]
    eqm = np.r_[base["eq"], t["eq"].values]
    ddm = (eqm / np.maximum.accumulate(eqm) - 1).min()
    d = res["eq"][int(base.last_row):int(t.last_row.iloc[-1]) + 1]
    ddd = (d / np.maximum.accumulate(d) - 1).min()
    cagr = np.prod(1 + r) ** (12 / n) - 1
    tri = t.tri.values
    tcagr = np.prod(1 + tri) ** (12 / n) - 1
    roll = pd.Series(1 + r).rolling(12).apply(np.prod, raw=True) - 1
    return dict(months=n, cagr=cagr, maxdd_d=ddd, maxdd_m=ddm, worst12=roll.min(), pos=(r > 0).mean(),
                neg=(r < 0).mean(), expo=t.expo.mean(), excess=cagr - tcagr, tri_cagr=tcagr, t_nw=nw_t(r - tri),
                score=cagr / abs(ddd), end2L=200000 * np.prod(1 + r))


def yearly(res, a, b):
    mon = res["mon"]
    t = mon[(mon.index >= pd.Period(a, "M")) & (mon.index <= pd.Period(b, "M"))]
    out = {}
    for y in sorted(set(t.index.year)):
        g = t[t.index.year == y]
        out[y] = float(np.prod(1 + g.ret.values) - 1)
    return pd.Series(out)
