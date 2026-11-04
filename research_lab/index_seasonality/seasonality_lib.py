"""
seasonality_lib.py -- data prep + engine for NIFTY / BANKNIFTY futures calendar effects.

Data: gamma_lab_data/parquet/futures/<date>.parquet (NSE F&O bhavcopy, FUTIDX rows).
Prices are the ACTUAL traded futures contracts (not the panel's derived spot OHLC,
whose open/high/low are back-filled estimates and not tradeable).

Continuous series: on trading day t we use k(t) = nearest monthly expiry >= t.
  r_on(t) = O_t(k) / C_{t-1}(k) - 1   (overnight, close -> next open)
  r_id(t) = C_t(k) / O_t(k) - 1       (intraday, open -> close)
  r_cc(t) = C_t(k) / C_{t-1}(k) - 1   (same contract on both days, so no roll jump)
Holding a position across an expiry close means rolling k -> k+1 at that close:
charged 2 sides of cost.

Futures P&L is an excess-over-cash return (collateral earns the cash rate), so the
benchmark for in/out timing rules is zero.

Calendar is fully known in advance (NSE holiday list is published each December;
monthly expiries are fixed by rule), so calendar signals carry no look-ahead.

  HOME=/root/Bismoy_new/bismoy swing_screener/venv/bin/python3 <script that imports this>
"""
import glob
import os

import numpy as np
import pandas as pd

BASE = os.path.expanduser("~")                       # HOME=/root/Bismoy_new/bismoy
FUT_DIR = os.path.join(BASE, "gamma_lab_data/parquet/futures")
LAB = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(LAB, "idx_fut_raw.parquet")     # extracted FUTIDX rows (local copy)
SYMS = ("NIFTY", "BANKNIFTY")

# Diwali Muhurat sessions: 1-hour evening sessions on an otherwise closed day.
# Dropped -> the day is treated as a holiday (no regular session); positions held
# through simply carry the combined move into the next regular session.
MUHURAT = pd.to_datetime(["2021-11-04", "2022-10-24", "2023-11-12", "2024-11-01", "2025-10-21"])
# Real trading day missing from the bhavcopy archive (NIFTY +1.9% that day). Not a holiday.
DATA_GAPS = pd.to_datetime(["2021-03-30"])

IS = (pd.Timestamp("2021-01-01"), pd.Timestamp("2023-12-31"))
OOS = (pd.Timestamp("2024-01-01"), pd.Timestamp("2026-09-18"))
COST = {"NIFTY": 0.0003, "BANKNIFTY": 0.0003}       # index futures, per side
TD = 252


# --------------------------------------------------------------------------- data
def load_raw():
    if os.path.exists(CACHE):
        df = pd.read_parquet(CACHE)
    else:
        parts = []
        for f in sorted(glob.glob(os.path.join(FUT_DIR, "*.parquet"))):
            d = pd.read_parquet(f)
            parts.append(d[d.symbol.isin(SYMS) & (d.instrument == "FUTIDX")])
        df = pd.concat(parts, ignore_index=True)
        df.to_parquet(CACHE)
    df = df.copy()
    df["trade_date"] = pd.to_datetime(df["trade_date"])
    df["expiry"] = pd.to_datetime(df["expiry"])
    df = df[~df.trade_date.isin(MUHURAT)]
    # Contract identity = expiry MONTH (monthly futures). NSE relabelled live contracts
    # several times (Jun-2023 holiday prepone, BANKNIFTY Thu<->Wed moves 2024-25,
    # Thu->Tue move Sep-2025), so the raw expiry label is not a stable key.
    df["cm"] = df["expiry"].dt.to_period("M")
    last_day = df.trade_date.max()
    g = df.groupby(["symbol", "cm"])
    last_trade = g.trade_date.max()
    latest_label = df.sort_values("trade_date").groupby(["symbol", "cm"]).expiry.last()
    exp_actual = last_trade.where(last_trade < last_day, latest_label)
    df["exp_actual"] = df.set_index(["symbol", "cm"]).index.map(exp_actual)
    return df


def continuous(df, sym):
    """Daily frame for one symbol with r_on, r_id, r_cc on the live contract k(t)."""
    d = df[df.symbol == sym]
    dates = pd.DatetimeIndex(sorted(d.trade_date.unique()))
    px = d.set_index(["trade_date", "exp_actual"])[["open", "close", "volume_lots"]].sort_index()
    assert not px.index.duplicated().any(), "duplicate (date, contract) rows"
    expiries = pd.DatetimeIndex(sorted(d.exp_actual.unique()))
    rows = []
    for i, t in enumerate(dates):
        k = expiries[expiries >= t].min()
        o, c, v = px.loc[(t, k)]
        cp = np.nan
        if i > 0 and (dates[i - 1], k) in px.index:
            cp = px.loc[(dates[i - 1], k), "close"]
        rows.append((t, k, o, c, cp, v))
    out = pd.DataFrame(rows, columns=["date", "k", "open", "close", "prev_close_k", "vol"]).set_index("date")
    out["r_on"] = out.open / out.prev_close_k - 1
    out["r_id"] = out.close / out.open - 1
    out["r_cc"] = out.close / out.prev_close_k - 1
    # roll flag: tomorrow's live contract differs -> carrying a position over today's close = roll
    out["roll_after"] = (out.k.shift(-1) != out.k)
    out.iloc[-1, out.columns.get_loc("roll_after")] = False
    out["expiry_today"] = out.index == out.k
    return out


def calendar(dates, expiries):
    """Calendar features per trading date. `expiries` = monthly expiry dates for the symbol."""
    dates = pd.DatetimeIndex(dates)
    cal = pd.DataFrame(index=dates)
    cal["dow"] = dates.dayofweek
    ym = dates.to_period("M")
    s = pd.Series(1, index=dates)
    g = s.groupby(ym)
    cal["pos_start"] = (g.cumcount() + 1).values                    # +1 = 1st trading day of month
    cal["pos_end"] = (-(g.cumcount(ascending=False) + 1)).values    # -1 = last trading day of month
    # final month is truncated in the data -> its end positions are unknown
    last_month = ym[-1]
    if dates[-1] < (dates[-1] + pd.offsets.BMonthEnd(0)):
        cal.loc[ym == last_month, "pos_end"] = np.nan
    # holidays: weekdays strictly between consecutive sessions, excluding archive gaps
    nxt = list(dates[1:]) + [pd.NaT]
    prv = [pd.NaT] + list(dates[:-1])
    pre, post = [], []
    for d, n, p in zip(dates, nxt, prv):
        if pd.isna(n):
            pre.append(False)
        else:
            gap = pd.bdate_range(d + pd.Timedelta(days=1), n - pd.Timedelta(days=1))
            pre.append(len(gap.difference(DATA_GAPS)) > 0)
        if pd.isna(p):
            post.append(False)
        else:
            gap = pd.bdate_range(p + pd.Timedelta(days=1), d - pd.Timedelta(days=1))
            post.append(len(gap.difference(DATA_GAPS)) > 0)
    cal["pre_hol"] = pre
    cal["post_hol"] = post
    # position relative to monthly expiry (trading days): 0 = expiry day, -1 = day before ...
    ex = pd.DatetimeIndex(sorted(expiries))
    di = {d: i for i, d in enumerate(dates)}
    to_exp, from_exp = [], []
    for i, d in enumerate(dates):
        nx = ex[ex >= d]
        e = nx.min() if len(nx) else pd.NaT
        to_exp.append(-(di[e] - i) if (not pd.isna(e) and e in di) else np.nan)
        pv = ex[ex < d]
        e2 = pv.max() if len(pv) else pd.NaT
        from_exp.append(i - di[e2] if (not pd.isna(e2) and e2 in di) else np.nan)
    cal["to_exp"] = to_exp          # 0 on expiry day, negative before
    cal["from_exp"] = from_exp      # +1 the day after the previous expiry
    return cal


def build(sym, df=None):
    if df is None:
        df = load_raw()
    c = continuous(df, sym)
    exps = sorted(df[df.symbol == sym].exp_actual.unique())
    exps = [e for e in exps if e <= c.index[-1]]
    cal = calendar(c.index, exps)
    return c.join(cal)


# --------------------------------------------------------------------------- engine
def simulate(d, e_on, e_id, cost):
    """Unit exposures (-1/0/+1) per segment: e_on[t] on close(t-1)->open(t),
    e_id[t] on open(t)->close(t). Cost = `cost` per unit exposure change at every
    segment boundary, plus 2*cost when a position is carried over an expiry close
    (roll k -> k+1). Returns (daily net return Series, trade DataFrame)."""
    eo = pd.Series(e_on, index=d.index).fillna(0.0).astype(float).values.copy()
    ei = pd.Series(e_id, index=d.index).fillna(0.0).astype(float).values.copy()
    eo[0] = 0.0                                   # no prior close in the data -> cannot hold night 0
    r_on = d.r_on.fillna(0.0).values
    r_id = d.r_id.fillna(0.0).values
    roll = d.roll_after.values.astype(bool)
    n = len(d)
    eo_next = np.append(eo[1:], 0.0)
    gross = (1 + eo * r_on) * (1 + ei * r_id) - 1
    c_open = np.abs(ei - eo) * cost
    c_close = np.abs(eo_next - ei) * cost
    carried = roll & (ei != 0) & (eo_next != 0) & (np.sign(ei) == np.sign(eo_next))
    c_roll = np.where(carried, 2 * cost, 0.0)
    costs = c_open + c_close + c_roll
    net = pd.Series(gross - costs, index=d.index)

    # trades = contiguous same-sign runs over the segment sequence on0,id0,on1,id1,...
    seg = np.column_stack([eo, ei]).ravel()
    seg_ret = np.column_stack([r_on, r_id]).ravel()
    seg_day = np.repeat(np.arange(n), 2)
    rows, j, L = [], 0, len(seg)
    while j < L:
        if seg[j] == 0:
            j += 1
            continue
        s = np.sign(seg[j])
        k = j
        while k + 1 < L and np.sign(seg[k + 1]) == s:
            k += 1
        g = np.prod(1 + s * seg_ret[j:k + 1]) - 1
        d0, d1 = seg_day[j], seg_day[k]
        # rolls inside the trade: carried over close of day t where id(t) and on(t+1) both in-run
        nroll = 0
        for t in range(d0, d1 + 1):
            if roll[t] and (2 * t + 1) >= j and (2 * t + 2) <= k:
                nroll += 1
        entry = ("close", d.index[d0 - 1]) if j % 2 == 0 and d0 > 0 else ("open", d.index[d0])
        exit_ = ("open", d.index[d1]) if k % 2 == 0 else ("close", d.index[d1])
        rows.append(dict(entry_when=entry[0], entry_date=entry[1], exit_when=exit_[0],
                         exit_date=exit_[1], side=int(s), gross=g, rolls=nroll,
                         net=g - cost * (2 + 2 * nroll)))
        j = k + 1
    return net, pd.DataFrame(rows)


def perf(r, start=None, end=None):
    """CAGR (calendar time), Sharpe (daily, sqrt 252), max DD, total return; r = daily net returns."""
    if start is not None:
        r = r.loc[start:end]
    if r.empty:
        return {}
    eq = (1 + r).cumprod()
    yrs = (r.index[-1] - r.index[0]).days / 365.25 + 1 / TD
    tot = eq.iloc[-1] - 1
    cagr = (1 + tot) ** (1 / yrs) - 1 if tot > -1 else -1
    sd = r.std()
    sh = r.mean() / sd * np.sqrt(TD) if sd > 0 else 0.0
    dd = (eq / eq.cummax() - 1).min()
    return dict(cagr=cagr * 100, sharpe=sh, maxdd=dd * 100, tot=tot * 100,
                expo=(r != 0).mean() * 100)
