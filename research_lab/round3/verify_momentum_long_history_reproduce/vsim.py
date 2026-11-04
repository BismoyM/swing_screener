"""vsim.py -- independent re-implementation (verifier) of the monthly momentum rule, written from the
plain-English description only (no code imported or copied from momentum_long_history/).

Rule: at the close of the last trading day of each month rank the universe by trailing 252-session total
return (product of daily returns over the last 253 rows; closes ffilled up to 3 sessions; one-day drops >25%
that match a split/bonus ratio within 3% neutralised). Eligible = >=95% non-missing closes in the 253-row
window AND a close that day. If NIFTY close > SMA200 hold top 10 equal weight (slot = equity/10, kept name
re-weighted only if >5% off its slot), else 100% cash at 0%. Trade at that close, 0.20%/side on every trade.
A held name with no later price is valued at its last close.
"""
import numpy as np
import pandas as pd

PKL = "/root/Bismoy_new/bismoy/swing_screener/research_lab/round3/yahoo_daily.pkl"
CA_RATIOS = (0.5, 1 / 3, 2 / 3, 0.25, 0.4, 0.6, 0.2, 0.1)
RENAMES = {'AMARAJABAT': 'ARE&M', 'CADILAHC': 'ZYDUSLIFE', 'GMRINFRA': 'GMRAIRPORT', 'IBULHSGFIN': 'SAMMAANCAP',
           'L&TFH': 'LTF', 'LTI': 'LTM', 'LTIM': 'LTM', 'MCDOWELL-N': 'UNITDSPR', 'MOTHERSUMI': 'MOTHERSON',
           'PVR': 'PVRINOX', 'SRTRANSFIN': 'SHRIRAMFIN', 'TATAMOTORS': 'TMPV', 'ZOMATO': 'ETERNAL'}


def load(drop_last=True):
    d = pd.read_pickle(PKL)
    c, v = d["close"].copy(), d["volume"].copy()
    o = d["open"].copy()
    if drop_last:   # 2026-11-04 is today's incomplete intraday row
        c, v, o = c.iloc[:-1], v.iloc[:-1], o.iloc[:-1]
    # drop sessions where <50% of names that have started trading have a close
    started = c.notna().cummax()
    cov = c.notna().sum(axis=1) / started.sum(axis=1).clip(lower=1)
    keep = cov >= 0.5
    dropped = list(c.index[~keep].strftime("%Y-%m-%d"))
    c, v, o = c[keep], v[keep], o[keep]
    fo = d["fo_symbols"]
    uni = sorted(set(s for s in fo if s in c.columns) | set(RENAMES[s] for s in fo if s in RENAMES and RENAMES[s] in c.columns))
    nifty = d["nifty"].copy()
    return dict(close=c, volume=v, open=o, nifty=nifty, fo=uni, dropped=dropped, full=list(c.columns))


def snap(r1):
    for f in CA_RATIOS:
        if abs(r1 / f - 1) <= 0.03:
            return True
    return False


def month_ends(idx, start="2010-01-01"):
    s = pd.Series(idx, index=idx)
    me = s.groupby([idx.year, idx.month]).max()
    me = pd.DatetimeIndex(me.values)
    return me[me >= pd.Timestamp(start)]


def momentum_at(px, i, lookback=252, neutralise=True):
    """px: ffilled (limit 3) closes ndarray-backed frame; i: row position of the decision date."""
    w = px.iloc[i - lookback:i + 1]
    r = w.pct_change(fill_method=None).iloc[1:]
    if neutralise:
        big = r.abs() > 0.25
        if big.values.any():
            rr = r.copy()
            for (dt, sym) in big[big].stack().index:
                if snap(1 + r.at[dt, sym]):
                    rr.at[dt, sym] = 0.0
            r = rr
    mom = (1 + r.fillna(0)).prod() - 1
    cover = w.notna().mean()
    return mom, cover


def simulate(D, universe, start_me="2010-01-01", end_me="2026-10-31", top=10, lookback=252, cost=0.002,
             band=0.05, ma=200, eligible_today="raw", px_close=None, fill="close", neutralise=True,
             filter_on=True, cash_rate=0.0, record=True, universe_fn=None, rebalance="last"):
    """Returns dict with monthly frame, picks list, trades list.

    eligible_today: 'raw' = must have an actual (unfilled) close on the decision day;
                    'ffill' = a (<=3-session ffilled) price on the decision day (live engine behaviour).
    fill: 'close' (trade at decision close) or 'next_open' (trade at next session's open).
    universe_fn: optional callable(date, i) -> list of eligible universe names at that rebalance (PIT).
    """
    c = D["close"] if px_close is None else px_close
    cols = list(universe)
    raw = c[cols]
    px = raw.ffill(limit=3)
    val = raw.ffill()                      # valuation: last close ever
    idx = raw.index
    nif = D["nifty"].reindex(idx).ffill(limit=3).dropna()
    sma = nif.rolling(ma).mean()
    if rebalance == "last":
        mes = month_ends(idx, start_me)
    else:   # first trading day of each month
        s = pd.Series(idx, index=idx)
        mes = pd.DatetimeIndex(s.groupby([idx.year, idx.month]).min().values)
        mes = mes[mes >= pd.Timestamp(start_me)]
    mes = mes[mes <= pd.Timestamp(end_me)]
    pos = {d: k for k, d in enumerate(idx)}
    opn = D["open"][cols] if fill == "next_open" else None

    cash, hold = 1.0, {}            # shares per name (fractional)
    rows, picks, trades = [], [], []
    open_lots = {}                  # sym -> (entry date, entry cost basis value, shares) for round trips
    prev_eq = None
    for k, T in enumerate(mes):
        i = pos[T]
        if i < lookback:
            continue
        # execution prices
        if fill == "close":
            pexec = val.iloc[i]
            xi = i
        else:
            xi = min(i + 1, len(idx) - 1)
            po = opn.iloc[xi]
            pexec = po.where(po.notna(), val.iloc[xi])
        # mark-to-market before trading (at decision close)
        pmark = val.iloc[i]
        eq_pre = cash + sum(sh * pmark[s] for s, sh in hold.items())
        # signal
        regime_on = (not filter_on) or (T in sma.index and nif.loc[T] > sma.loc[T])
        targets = []
        if regime_on:
            mom, cover = momentum_at(px, i, lookback, neutralise)
            today_ok = raw.iloc[i].notna() if eligible_today == "raw" else px.iloc[i].notna()
            elig = (cover >= 0.95) & today_ok
            if universe_fn is not None:
                allowed = set(universe_fn(T, i))
                elig &= pd.Series({s: (s in allowed) for s in mom.index})
            m = mom[elig].dropna()
            targets = list(m.sort_values(ascending=False, kind="mergesort").index[:top])
        # value at execution prices
        if fill == "close":
            eq_x = eq_pre
        else:
            # cash months since last rebalance: nothing; value holdings at execution price
            eq_x = cash + sum(sh * pexec[s] for s, sh in hold.items())
        # 1. exits
        tset = set(targets)
        for s in list(hold):
            if s not in tset:
                v = hold[s] * pexec[s]
                cash += v - v * cost
                if record:
                    ed, basis, _ = open_lots.pop(s)
                    trades.append((s, ed, T, basis, v - v * cost))
                del hold[s]
        # 2. equal weight
        if targets:
            eq = cash + sum(sh * pexec[s] for s, sh in hold.items())
            slot = eq / len(targets) if False else eq / top
            buys = []
            for s in targets:
                have = hold.get(s, 0.0) * pexec[s]
                delta = slot - have
                if s in hold and abs(delta) <= band * slot:
                    continue
                if delta < 0:
                    sv = -delta
                    hold[s] -= sv / pexec[s]
                    cash += sv - sv * cost
                    if record:
                        ed, basis, sh0 = open_lots[s]
                        frac = (sv / pexec[s]) / sh0
                        trades.append((s, ed, T, basis * frac, sv - sv * cost))
                        open_lots[s] = (ed, basis * (1 - frac), sh0 - sv / pexec[s])
                else:
                    buys.append((s, delta))
            need = sum(dv for _, dv in buys)
            scale = min(1.0, cash / need) if need > 0 else 1.0
            for s, dv in buys:
                outlay = dv * scale
                bv = outlay / (1 + cost)
                sh = bv / pexec[s]
                cash -= outlay
                hold[s] = hold.get(s, 0.0) + sh
                if record:
                    if s in open_lots:
                        ed, basis, sh0 = open_lots[s]
                        open_lots[s] = (ed, basis + outlay, sh0 + sh)
                    else:
                        open_lots[s] = (T, outlay, sh)
        eq_post = cash + sum(sh * pexec[s] for s, sh in hold.items())
        if fill != "close":
            # re-mark at the decision-day close is not meaningful; mark at execution day close
            pm2 = val.iloc[xi]
            eq_post_mark = cash + sum(sh * pm2[s] for s, sh in hold.items())
        else:
            eq_post_mark = eq_post
        rows.append(dict(date=T, eq_pre=eq_pre, eq_post=eq_post_mark, regime=regime_on, n=len(targets),
                         targets=",".join(targets)))
        if record and targets:
            picks.append((T, targets))
        if cash_rate and not targets:
            pass
    mon = pd.DataFrame(rows).set_index("date")
    return dict(monthly=mon, picks=picks, trades=trades, open_lots=open_lots, val=val, mes=mes)


def monthly_returns(res, conv="post_to_pre"):
    """Holding-month return attributed to the month in which it is earned.
    conv 'post_to_pre': r_m = eq_pre(end m) / eq_post(end m-1) - 1  (costs of the rebalance at end m are in
        month m+1) -- but then the final exits are never charged; 'post_to_post': r_m = eq_post(m)/eq_post(m-1)-1
        (rebalance costs at end of m charged to month m)."""
    m = res["monthly"]
    if conv == "post_to_post":
        r = m["eq_post"] / m["eq_post"].shift(1) - 1
    elif conv == "pre_to_pre":
        r = m["eq_pre"] / m["eq_pre"].shift(1) - 1
    else:
        r = m["eq_pre"] / m["eq_post"].shift(1) - 1
    r = r.iloc[1:]
    # label each return with the holding month = month of the END date
    r.index = pd.PeriodIndex(r.index, freq="M")
    return r


def stats(r, picks_df=None):
    eq = (1 + r).cumprod()
    n = len(r)
    tot = eq.iloc[-1] - 1
    cagr = (1 + tot) ** (12 / n) - 1
    dd = (eq / eq.cummax().clip(lower=1.0) - 1).min()
    pos = (r > 0).mean()
    pf = r[r > 0].sum() / -r[r < 0].sum() if (r < 0).any() else np.inf
    return dict(months=n, total=tot, cagr=cagr, maxdd=dd, pos=pos, pf=pf, worst=r.min(), best=r.max())


def pick_returns(res, D, universe):
    """Gross price return of every stock-month pick from the decision close to the next decision close
    (valued at last close if missing)."""
    val = res["val"]
    mes = list(res["monthly"].index)
    nxt = {mes[k]: mes[k + 1] for k in range(len(mes) - 1)}
    out = []
    for T, tg in res["picks"]:
        if T not in nxt:
            continue
        T2 = nxt[T]
        for s in tg:
            out.append((T, T2, s, val.at[T2, s] / val.at[T, s] - 1))
    return pd.DataFrame(out, columns=["date", "next", "sym", "ret"])


def yearly(r, picks):
    rows = []
    for y in sorted(set(r.index.year)):
        ry = r[r.index.year == y]
        pk = picks[pd.PeriodIndex(picks["next"], freq="M").year == y] if len(picks) else picks
        g = (1 + ry).prod()
        rows.append(dict(year=y, months=len(ry), trades=len(pk), win=round(100 * (pk["ret"] > 0).mean(), 1) if len(pk) else np.nan,
                         ret=round(100 * (g - 1), 1), net=round(200000 * (g - 1), -2), end_value=round(200000 * g, -2),
                         pos=f"{(ry > 0).sum()}/{len(ry)}"))
    return pd.DataFrame(rows)
