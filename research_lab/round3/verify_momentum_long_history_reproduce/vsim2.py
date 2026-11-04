"""vsim2.py -- verifier's extended simulator for the realism checks (own code).

Adds to vsim.simulate: per-date cost function, next-open execution, Indian STCG tax paid each year-end out of
the book (with loss carry-forward), daily mark-to-market equity, and optional integer shares on a rupee capital.
Accounting convention: monthly return = equity just before the rebalance trades (at the execution price) to the
same point one month later (rebalance costs land in the month that starts with that rebalance).
"""
import math
import numpy as np
import pandas as pd
import vsim


def simulate2(D, universe, px_close, start_me="2010-01-01", end_me="2026-10-31", top=10, lookback=252,
              cost_fn=lambda d: 0.002, band=0.05, ma=200, fill="close", universe_fn=None, filter_on=True,
              tax=False, capital=None, integer=False, daily=True):
    c = px_close
    cols = list(universe)
    raw = c[cols]
    px = raw.ffill(limit=3)
    val = raw.ffill()
    idx = raw.index
    nif = D["nifty"].reindex(idx).ffill(limit=3).dropna()
    sma = nif.rolling(ma).mean()
    mes = vsim.month_ends(idx, start_me)
    mes = mes[mes <= pd.Timestamp(end_me)]
    pos = {d: k for k, d in enumerate(idx)}
    opn = D["open"][cols].reindex(idx) if fill == "next_open" else None
    cap = 1.0 if capital is None else float(capital)
    cash, hold, basis = cap, {}, {}           # shares; tax basis (rupees incl. buy cost)
    realized_year, carry_loss, tax_paid = {}, 0.0, {}
    rows, dpath = [], []
    last_exec_i = None
    for T in mes:
        i = pos[T]
        if i < lookback:
            continue
        xi = i if fill == "close" else min(i + 1, len(idx) - 1)
        if fill == "close":
            pexec = val.iloc[xi]
        else:
            po = opn.iloc[xi]
            pexec = po.where(po.notna(), val.iloc[xi])
        # daily path from the previous execution day to this one (marks at closes)
        if daily and last_exec_i is not None:
            seg = val.iloc[last_exec_i + 1:xi + 1]
            if hold:
                hv = seg[list(hold)].mul(pd.Series(hold), axis=1).sum(axis=1)
            else:
                hv = pd.Series(0.0, index=seg.index)
            dpath.append(hv + cash)
        eq_pre = cash + sum(sh * pexec[s] for s, sh in hold.items())
        # year-end tax (paid at the first rebalance on/after the last trading day of December)
        yr = T.year
        if tax and T.month == 12:
            g = realized_year.get(yr, 0.0)
            net = g - carry_loss
            rate = 0.20 if yr >= 2025 else 0.15   # STCG 15% until Jul-2024, 20% after (FY simplification)
            if yr == 2024:
                rate = 0.175
            if net > 0:
                t = rate * net
                carry_loss = 0.0
            else:
                t = 0.0
                carry_loss = -net
            tax_paid[yr] = t
            cash -= t
        cst = cost_fn(T)
        regime_on = (not filter_on) or (T in sma.index and nif.loc[T] > sma.loc[T])
        targets = []
        if regime_on:
            mom, cover = vsim.momentum_at(px, i, lookback, True)
            elig = (cover >= 0.95) & px.iloc[i].notna()
            if universe_fn is not None:
                allowed = set(universe_fn(T, i))
                elig &= pd.Series({s: (s in allowed) for s in mom.index})
            m = mom[elig].dropna()
            if integer and capital is not None:
                pass
            if len(m) >= top:
                targets = list(m.sort_values(ascending=False, kind="mergesort").index[:top])
        tset = set(targets)
        nchg = 0

        def sell(s, sh):
            nonlocal cash
            v = sh * pexec[s]
            c_ = v * cst
            cash += v - c_
            b = basis[s] * (sh / hold[s])
            realized_year[T.year if not (T.month == 12 and tax) else T.year + 1] = \
                realized_year.get(T.year if not (T.month == 12 and tax) else T.year + 1, 0.0) + (v - c_ - b)
            basis[s] -= b
            hold[s] -= sh
            if hold[s] <= 1e-12:
                del hold[s]
                del basis[s]

        for s in list(hold):
            if s not in tset:
                sell(s, hold[s])
                nchg += 1
        if targets:
            eq = cash + sum(sh * pexec[s] for s, sh in hold.items())
            slot = eq / top
            buys = []
            for s in targets:
                have = hold.get(s, 0.0) * pexec[s]
                delta = slot - have
                if s in hold and abs(delta) <= band * slot:
                    continue
                if delta < 0:
                    sh = -delta / pexec[s]
                    if integer:
                        sh = math.floor(sh)
                    if sh > 0:
                        sell(s, sh)
                else:
                    buys.append((s, delta))
            need = sum(dv for _, dv in buys)
            scale = min(1.0, cash / need) if need > 0 else 1.0
            for s, dv in buys:
                outlay = dv * scale
                sh = outlay / (1 + cst) / pexec[s]
                if integer:
                    sh = math.floor(sh)
                if sh <= 0:
                    continue
                spend = sh * pexec[s] * (1 + cst)
                cash -= spend
                hold[s] = hold.get(s, 0.0) + sh
                basis[s] = basis.get(s, 0.0) + spend
        eq_post = cash + sum(sh * pexec[s] for s, sh in hold.items())
        rows.append(dict(date=T, eq_pre=eq_pre, eq_post=eq_post, regime=regime_on, n=len(targets),
                         changed=nchg, cost=cst, targets=",".join(targets), cash=cash))
        last_exec_i = xi
    mon = pd.DataFrame(rows).set_index("date")
    r = mon["eq_pre"].shift(-1) / mon["eq_pre"] - 1     # return of the month that STARTS at this rebalance
    r = r.iloc[:-1]
    lab = pd.PeriodIndex(mon.index[1:], freq="M")       # labelled by the month in which it ends
    r.index = lab
    dly = pd.concat(dpath) if dpath else pd.Series(dtype=float)
    return dict(monthly=mon, r=r, daily=dly, tax=tax_paid, val=val)


def per(r, a, b):
    return r[(r.index >= pd.Period(a, "M")) & (r.index <= pd.Period(b, "M"))]


def summary(res, a="2010-02", b="2020-12"):
    r = per(res["r"], a, b)
    s = vsim.stats(r)
    d = res["daily"]
    if len(d):
        start = pd.Period(a, "M").start_time - pd.Timedelta(days=40)
        dd = d[(d.index >= start) & (d.index <= pd.Period(b, "M").end_time)]
        # start the daily path at the rebalance that opens month a
        mon = res["monthly"]
        t0 = mon.index[mon.index < pd.Period(a, "M").start_time][-1]
        dd = d[(d.index > t0) & (d.index <= pd.Period(b, "M").end_time)]
        s["maxdd_daily"] = float((dd / dd.cummax() - 1).min())
    roll = (1 + r).rolling(12).apply(np.prod, raw=True) - 1
    s["worst12"] = float(roll.min())
    s["worst12_end"] = str(roll.idxmin())
    return s
