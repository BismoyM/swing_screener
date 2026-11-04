"""
engine.py -- monthly momentum rotation (live rule) with the 8 pre-registered crash overlays (round 4).

Reuse (imported read-only, bytecode writing disabled):
  * round3/momentum_long_history/momlib.py        data cleaning (load_yahoo), panel loaders, split_adjust
  * round3/verify_momentum_long_history_robustness/eng.py
        Panel (252-session window-product momentum + split/bonus neutralisation + eligibility),
        liquidity_rank / top_liquid (point-in-time top-k by trailing traded value), nw_t
New here: execution at the next session's open (live 09:35 proxy), daily marks, cash yield, the overlays
(none, ma200, ma100, sma10m, absmom, breadth, voltarget, stop15) and the metric/yearly helpers.
See prereg.json for every definition.
"""
import os
import sys

sys.dont_write_bytecode = True
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
LAB = os.path.abspath(os.path.join(HERE, "..", ".."))
VROB = os.path.join(LAB, "round3", "verify_momentum_long_history_robustness")
if VROB not in sys.path:
    sys.path.insert(0, VROB)
import eng  # noqa: E402  (puts round3/momentum_long_history on sys.path and imports momlib)
import momlib as ml  # noqa: E402

OVERLAYS = ["none", "ma200", "ma100", "sma10m", "absmom", "breadth", "voltarget", "stop15"]
TOP, LOOKBACK, ELIG, BAND, COST = 10, 252, 0.95, 0.05, 0.002
VOL_TARGET, VOL_WIN, STOP = 0.15, 60, 0.15
BREADTH_MA, BREADTH_MINP = 200, 180
TRI = 0.013
CAP = 200_000.0


# --------------------------------------------------------------------------------------------- data
def load_yahoo(end=None):
    """Round-3 cleaned Yahoo panel (momlib.load_yahoo(clean=True)); optionally truncated at `end`."""
    Y = eng.load(clean=True)
    if end is not None:
        e = pd.Timestamp(end)
        for k in ("close", "open", "volume"):
            Y[k] = Y[k].loc[:e]
        Y["nifty"] = Y["nifty"].loc[:e]
    return Y


def pit_universes(Y, ks=(100, 150, 200)):
    """Point-in-time top-k by trailing traded value, exactly eng.liquidity_rank / eng.top_liquid."""
    LR = eng.liquidity_rank(Y)
    v = LR.values
    return {f"pit{k}": np.nan_to_num(v, nan=np.inf) <= k for k in ks}


class Market:
    """Pre-computed arrays for one close panel (rows = sessions, cols = names)."""

    def __init__(self, close, opn, nifty, unis):
        self.close = close
        self.idx = close.index
        self.cols = np.array(close.columns)
        P = eng.Panel(close, nifty)
        self.P = P
        self.valv = P.valv                                  # last available close (valuation)
        self.pxv = P.pxv                                    # closes ffilled <= 3 (ranking)
        c = close.values
        if opn is not None:
            o = opn.reindex(index=close.index, columns=close.columns).values
            ex = np.where(np.isfinite(o), o, c)
        else:
            ex = c.copy()
        self.execv_open = np.where(np.isfinite(ex), ex, self.valv)
        self.retv = P.r.values                              # daily returns, split-like drops neutralised
        sma = P.px.rolling(BREADTH_MA, min_periods=BREADTH_MINP).mean()
        above = (P.px > sma).astype(float).where(sma.notna() & P.px.notna())
        self.abovev = above.values
        self.nif = P.nifty.values
        self.ma = {k: P.ma(k).values for k in (100, 200)}
        per = self.idx.to_period("M")
        s = pd.Series(np.arange(len(self.idx)), index=self.idx)
        g = s.groupby(per)
        self.m_first = g.min().values
        self.m_last = g.max().values
        self.m_label = g.min().index                         # PeriodIndex of months
        self.days = np.asarray((self.idx - self.idx[0]).days, dtype=float)
        self.unis = unis
        self.T, self.N = c.shape

    def mom(self, loc):
        """eng.Panel.mom as arrays: (momentum, eligible) at row loc; None before the first full window."""
        P = self.P
        if loc - LOOKBACK < 0:
            return None
        m = np.exp(P.lc[loc] - P.lc[loc - LOOKBACK]) - 1
        lo = loc - LOOKBACK - 1
        n_ok = P.cnt[loc] - (P.cnt[lo] if lo >= 0 else 0)
        ok = (n_ok >= ELIG * (LOOKBACK + 1)) & ~np.isnan(P.pxv[loc])
        return m, ok


# ------------------------------------------------------------------------------------------ simulator
def simulate(M, overlay, uni, offset=0, fill="open", cost=COST, cash_rate=0.0, none_res=None):
    """One run. Returns dict(eq=daily equity, inv=daily invested fraction, monthly=DataFrame, execs=DataFrame).

    offset: signal on the trading day `offset` sessions before each month's last session (0 = month-end).
    fill:   'open'  -> trade at the next session's open (live 09:35 proxy); 'close' -> at the signal close.
    none_res: the 'none' run with identical settings (needed by 'voltarget')."""
    assert overlay in OVERLAYS
    if overlay == "voltarget" and none_res is None:
        raise ValueError("voltarget needs the matching 'none' run")
    U = M.unis[uni]
    T, N = M.T, M.N
    sig_rows = np.maximum(M.m_last - offset, M.m_first)
    nif_sig = M.nif[sig_rows]
    gday = (1.0 + cash_rate) ** (1.0 / 365.0)
    cash, cash_day = 1.0, None
    sh = np.zeros(N)
    entry = np.full(N, np.nan)
    eq = np.ones(T)
    inv = np.zeros(T)
    t_mark = 0
    execs = []
    first_exec = None
    if overlay == "voltarget":
        neq = none_res["eq"]
        n_first = none_res["book_start"]

    def mark(t0, t1):
        """mark rows t0..t1-1 with the current holdings."""
        if t1 <= t0:
            return
        held = np.nonzero(sh > 0)[0]
        hv = M.valv[t0:t1][:, held] @ sh[held] if len(held) else np.zeros(t1 - t0)
        if cash_day is None:
            cv = np.full(t1 - t0, cash)
        else:
            cv = cash * gday ** np.maximum(M.days[t0:t1] - cash_day, 0.0)
        eq[t0:t1] = cv + hv
        inv[t0:t1] = np.where(eq[t0:t1] > 0, hv / eq[t0:t1], 0.0)

    for kk, i in enumerate(sig_rows):
        x = i + 1 if fill == "open" else i
        if x >= T:
            break
        mm = M.mom(i)
        if mm is None:
            continue
        m, ok = mm
        if cash_day is None:
            cash_day = M.days[i]
        # ---- signal (data up to the close of row i only)
        cand = np.nonzero(ok & U[i])[0]
        order = cand[np.argsort(-m[cand], kind="mergesort")]
        targets = list(order[:TOP]) if len(order) >= TOP else []
        e = 1.0
        stopped = []
        if overlay in ("ma200", "ma100"):
            ma = M.ma[200 if overlay == "ma200" else 100][i]
            e = 1.0 if (np.isfinite(ma) and np.isfinite(M.nif[i]) and M.nif[i] > ma) else 0.0
        elif overlay == "sma10m":
            if kk >= 9:
                w = nif_sig[kk - 9:kk + 1]
                e = 1.0 if (np.all(np.isfinite(w)) and nif_sig[kk] > w.mean()) else 0.0
            else:
                e = 0.0
        elif overlay == "absmom":
            e = 1.0 if (i >= LOOKBACK and np.isfinite(M.nif[i - LOOKBACK]) and M.nif[i] / M.nif[i - LOOKBACK] - 1 > 0) else 0.0
        elif overlay == "breadth":
            a = M.abovev[i, U[i]]
            a = a[~np.isnan(a)]
            e = 1.0 if (len(a) > 0 and a.mean() > 0.5) else 0.0
        elif overlay == "voltarget":
            if n_first is not None and i - VOL_WIN + 1 >= n_first:
                rr = neq[i - VOL_WIN + 1:i + 1] / neq[i - VOL_WIN:i] - 1
                src = "book"
            elif targets:
                with np.errstate(all="ignore"):
                    rr = np.nanmean(M.retv[i - VOL_WIN + 1:i + 1][:, targets], axis=1)
                rr = rr[np.isfinite(rr)]
                src = "basket"
            else:
                rr, src = None, "none"
            if rr is not None:
                sig = float(np.std(rr, ddof=1) * np.sqrt(252))
                e = min(1.0, VOL_TARGET / sig) if sig > 0 else 1.0
        elif overlay == "stop15":
            held_now = np.nonzero(sh > 0)[0]
            ss = {j for j in held_now if M.valv[i, j] <= (1 - STOP) * entry[j]}
            stopped = [j for j in targets if j in ss]          # binding stops: still ranked top-10
            if stopped:
                targets = [j for j in targets if j not in ss]
        if e <= 0:
            targets = []
        # ---- mark up to the execution
        if fill == "open":
            mark(t_mark, x)                       # rows up to and including the signal close (pre-trade)
        else:
            mark(t_mark, x + 1)                   # signal row marked pre-trade
        if cash_day is not None:
            cash *= gday ** (M.days[x] - cash_day)
            cash_day = M.days[x]
        p = M.execv_open[x] if fill == "open" else M.valv[x]
        held = np.nonzero(sh > 0)[0]
        eq_pre = cash + float(sh[held] @ p[held]) if len(held) else cash
        tset = set(targets)
        traded = 0.0
        paid = 0.0
        n_exit = 0
        for j in held:
            if j not in tset:
                v = sh[j] * p[j]
                cash += v * (1 - cost)
                traded += v
                paid += v * cost
                sh[j] = 0.0
                entry[j] = np.nan
                n_exit += 1
        held = np.nonzero(sh > 0)[0]
        equity = cash + (float(sh[held] @ p[held]) if len(held) else 0.0)
        slot = e * equity / TOP if targets else 0.0
        buys = []
        n_new = 0
        for j in targets:
            have = sh[j] * p[j]
            dv = slot - have
            if sh[j] > 0 and abs(dv) <= BAND * slot:
                continue
            if dv < 0:
                cash += -dv * (1 - cost)
                traded += -dv
                paid += -dv * cost
                sh[j] -= -dv / p[j]
            else:
                buys.append((j, dv))
        need = sum(dv * (1 + cost) for _, dv in buys)
        sc = min(1.0, cash / need) if need > 0 else 1.0
        for j, dv in buys:
            val = dv * sc / (1 + cost)
            cash -= val * (1 + cost)
            new_sh = val / p[j]
            if sh[j] > 0:
                entry[j] = (sh[j] * entry[j] + new_sh * p[j]) / (sh[j] + new_sh)
            else:
                entry[j] = p[j]
                n_new += 1
            sh[j] += new_sh
            traded += val
            paid += val * cost
        if first_exec is None and len(targets):
            first_exec = x
        held = np.nonzero(sh > 0)[0]
        eq_post = cash + (float(sh[held] @ p[held]) if len(held) else 0.0)
        execs.append(dict(sig_row=int(i), exec_row=int(x), sig_date=M.idx[i], exec_date=M.idx[x], expo_target=e,
                          n_names=len(targets), n_new=n_new, n_exit=n_exit, n_stopped=len(stopped),
                          turnover=traded / eq_pre if eq_pre > 0 else 0.0, cost=paid / eq_pre if eq_pre > 0 else 0.0,
                          expo_after=(eq_post - cash) / eq_post if eq_post > 0 else 0.0,
                          names=";".join(M.cols[j] for j in targets)))
        t_mark = x if fill == "open" else x + 1
    mark(t_mark, T)
    # ---- calendar-month table (month-end marks)
    me = M.m_last
    eqm = eq[me]
    ret = np.r_[np.nan, eqm[1:] / eqm[:-1] - 1]
    nm = M.nif[me]
    nret = np.r_[np.nan, nm[1:] / nm[:-1] - 1]
    expo = np.array([inv[M.m_first[k]:M.m_last[k] + 1].mean() for k in range(len(me))])
    invested = np.array([inv[M.m_first[k]:M.m_last[k] + 1].max() > 0.01 for k in range(len(me))])
    mon = pd.DataFrame(dict(eq=eqm, ret=ret, nifty=nret, tri=nret + TRI / 12, expo=expo, invested=invested,
                            last_row=me), index=M.m_label)
    ex = pd.DataFrame(execs)
    if len(ex):
        ex["month"] = pd.PeriodIndex(ex.exec_date, freq="M")
    book_start = None if first_exec is None else (first_exec if fill == "open" else first_exec + 1)
    return dict(eq=eq, inv=inv, monthly=mon, execs=ex, first_exec=first_exec, book_start=book_start,
                overlay=overlay, uni=uni, offset=offset, fill=fill, cost=cost, cash_rate=cash_rate, idx=M.idx)


# ------------------------------------------------------------------------------------------- metrics
def _sel(mon, a, b):
    return mon[(mon.index >= pd.Period(a, "M")) & (mon.index <= pd.Period(b, "M"))]


def metrics(res, a, b):
    mon = res["monthly"]
    t = _sel(mon, a, b)
    r = t.ret.values.astype(float)
    n = len(r)
    base = pd.Period(a, "M") - 1
    eqm = np.r_[mon.loc[base, "eq"], t["eq"].values]
    ddm = float((eqm / np.maximum.accumulate(eqm) - 1).min())
    r0, r1 = int(mon.loc[base, "last_row"]), int(t.last_row.iloc[-1])
    d = res["eq"][r0:r1 + 1]
    dd_path = d / np.maximum.accumulate(d) - 1
    ddd = float(dd_path.min())
    trough = int(np.argmin(dd_path)) + r0
    peak = int(np.argmax(d[:trough - r0 + 1])) + r0
    cagr = float(np.prod(1 + r) ** (12 / n) - 1)
    tri = t.tri.values.astype(float)
    tri_cagr = float(np.prod(1 + tri) ** (12 / n) - 1)
    ex = r - tri
    roll = pd.Series(1 + r).rolling(12).apply(np.prod, raw=True) - 1
    w12 = float(roll.min()) if n >= 12 else np.nan
    w12_end = str(t.index[int(np.nanargmin(roll.values))]) if n >= 12 else ""
    exs = res["execs"]
    if len(exs):
        e_in = exs[(exs.month >= pd.Period(a, "M")) & (exs.month <= pd.Period(b, "M"))]
        turn = float(e_in.turnover.sum() / (n / 12))
        cst = float(e_in.cost.sum() / (n / 12))
    else:
        turn = cst = 0.0
    return dict(months=n, cagr=cagr, maxdd_daily=ddd, maxdd_m=ddm, dd_peak=str(res["idx"][peak].date()),
                dd_trough=str(res["idx"][trough].date()), worst12=w12, worst12_end=w12_end,
                pos_m=float((r > 0).mean()), neg_m=float((r < 0).mean()), worst_m=float(r.min()),
                best_m=float(r.max()), months_invested=int(t.invested.sum()), avg_expo=float(t.expo.mean()),
                nifty_tr_cagr=tri_cagr, excess_tr=cagr - tri_cagr, t_nw=float(eng.nw_t(ex, 3)),
                turnover_yr=turn, cost_yr=cst, score=cagr / abs(ddd) if ddd < 0 else np.inf,
                end_value_2L=float(CAP * np.prod(1 + r)))


def yearly(res, a, b):
    mon = res["monthly"]
    t = _sel(mon, a, b)
    out = []
    for y in sorted(set(t.index.year)):
        g = t[t.index.year == y]
        base = g.index[0] - 1
        r0, r1 = int(mon.loc[base, "last_row"]), int(g.last_row.iloc[-1])
        d = res["eq"][r0:r1 + 1]
        gr = float(np.prod(1 + g.ret.values) - 1)
        out.append(dict(year=y, months=len(g), months_invested=int(g.invested.sum()), avg_expo=float(g.expo.mean()),
                        ret=gr, end_value_2L=round(CAP * (1 + gr), -2), nifty_tr=float(np.prod(1 + g.tri.values) - 1),
                        maxdd_daily=float((d / np.maximum.accumulate(d) - 1).min()),
                        pos_m=int((g.ret > 0).sum()), neg_m=int((g.ret < 0).sum())))
    return pd.DataFrame(out)


# --------------------------------------------------------------------------- survivorship-free refs (R4)
def fo_reference(Y):
    """(a) Yahoo prices + real month-by-month F&O membership from underlying_panel (round-3 recipe)."""
    stocks, _ = ml.load_panel()
    member = stocks.notna()
    member.columns = [ml.RENAME.get(c, c) for c in member.columns]
    member = member.T.groupby(level=0).any().T
    adj, _ = ml.load_adj_close()
    dead = adj[[c for c in ml.DEAD if c in adj.columns]].reindex(Y["close"].index)
    close = pd.concat([Y["close"], dead], axis=1)
    opn = pd.concat([Y["open"], dead * np.nan], axis=1)
    idx = close.index
    pos = member.index.searchsorted(idx, side="right") - 1
    mem = member.reindex(columns=close.columns, fill_value=False).values.astype(bool)
    U = np.zeros((len(idx), close.shape[1]), dtype=bool)
    okp = pos >= 0
    U[okp] = mem[pos[okp]]
    return close, opn, Y["nifty"], {"fo_real": U}


def panel_reference():
    """(b) survivorship-free gamma_lab panel, split_adjust exactly as momentum_monthly.py; closes only."""
    stocks, nifty = ml.load_panel()
    adj, made = ml.split_adjust(stocks)
    return adj, None, nifty, {"panel": adj.notna().values}, made
