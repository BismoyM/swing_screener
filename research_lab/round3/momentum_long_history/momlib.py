"""
momlib.py -- data loading/cleaning and a faithful simulator of the live monthly momentum rotation
(momentum_lab/momentum_paper.py) for the long-history test. Local data only; writes nothing.

Live rule reproduced (see prereg.json):
  * rank the universe by trailing 252-session return = product of daily returns over the last 253 rows
    (closes forward-filled up to 3 sessions; one-day drops beyond 25% that match a split/bonus ratio
    within 3% neutralised), eligible = >=95% non-missing closes in the window AND a close today
  * NIFTY close > 200-session SMA -> hold the top 10, else 100% cash (earning 0)
  * every target sized to equity/10, a kept name re-weighted only if >5% off its slot
  * 0.20% of traded value per side; fills at the signal close
"""
import os

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
YPKL = os.path.join(HERE, "..", "yahoo_daily.pkl")
PANEL = os.path.expanduser("~/gamma_lab_data/parquet/underlying_panel.parquet")
ADJ_CLOSE = os.path.join(HERE, "..", "..", "momentum_enhance", "adj_close.parquet")
CAPITAL = 200_000.0
INDICES = {"NIFTY", "BANKNIFTY", "FINNIFTY", "MIDCPNIFTY", "NIFTYNXT50", "NIFTYFPI"}

# old F&O symbol -> Yahoo ticker that carries its history
RENAME = {"AMARAJABAT": "ARE&M", "CADILAHC": "ZYDUSLIFE", "GMRINFRA": "GMRAIRPORT", "IBULHSGFIN": "SAMMAANCAP",
          "L&TFH": "LTF", "LTI": "LTM", "LTIM": "LTM", "MCDOWELL-N": "UNITDSPR", "MOTHERSUMI": "MOTHERSON",
          "PVR": "PVRINOX", "SRTRANSFIN": "SHRIRAMFIN", "TATAMOTORS": "TMPV", "ZOMATO": "ETERNAL"}
DEAD = ["HDFC", "IDFC", "MINDTREE", "PEL", "GUJGASLTD"]          # F&O 2021-26, no Yahoo history
# level-shift artefacts (prereg step 5): that day's return is set to 0
LEVEL_SHIFTS = [("CGCL", "2024-01-01"), ("GPIL", "2024-01-01"), ("MOTILALOFS", "2024-01-01"),
                ("CONCOR", "2025-01-01"), ("TRENT", "2026-01-01"), ("MOTHERSON", "2022-01-14"),
                ("ADANIENT", "2015-06-03"), ("JSL", "2015-11-19"), ("MFSL", "2016-01-27"),
                ("ABREL", "2019-10-11"), ("STAR", "2024-12-06"), ("ABFRL", "2025-05-22"),
                ("TMPV", "2025-10-14"), ("VEDL", "2026-04-30")]
CA_RATIOS = (0.5, 1 / 3, 2 / 3, 0.25, 0.4, 0.6, 0.2, 0.1)       # live momentum_paper.py
CA_SNAP, JUMP_LIMIT = 0.03, 0.25


# ----------------------------------------------------------------------------------------------- data
def load_yahoo(clean=True):
    """Yahoo daily panel. Returns dict(close, open, volume, nifty, fo, full, log)."""
    d = pd.read_pickle(YPKL)
    close, opn, vol = d["close"].iloc[:-1].copy(), d["open"].iloc[:-1].copy(), d["volume"].iloc[:-1].copy()
    started = close.notna().cumsum().gt(0).sum(axis=1)
    keep = (close.notna().sum(axis=1) / started) >= 0.5
    log = {"dropped_rows": [str(x.date()) for x in close.index[~keep]]}
    close, opn, vol = close[keep], opn[keep], vol[keep]
    if clean:
        # 3. stale fills
        stale = (vol == 0) & (close == close.shift(1)) & close.notna()
        log["stale_cells"] = int(stale.sum().sum())
        close = close.mask(stale)
        opn = opn.mask(stale)
        # 4. reverting one-day spikes. DEVIATION from prereg (made before any backtest result was seen):
        # the move is measured relative to NIFTY (a genuine crash-and-rebound such as MFSL on the
        # 2020-03-23 circuit day must survive) and events are processed in date order on the
        # progressively cleaned series (so the recovery day of a removed spike is not removed too).
        spikes = []
        nlog = np.log(d["nifty"].reindex(close.index).ffill()).diff().fillna(0.0)
        prev = close.ffill().shift(1)
        lr = np.log(close / prev).sub(nlog, axis=0)
        cand = lr.stack()
        cand = cand[cand.abs() > np.log(1.35)]
        for (dt, s) in sorted(cand.index, key=lambda x: (x[1], x[0])):
            ser = close[s].dropna()
            if dt not in ser.index:
                continue
            i = ser.index.get_loc(dt)
            if i == 0:
                continue
            base = ser.iloc[i - 1]
            now_move = np.log(ser.iloc[i] / base) - nlog.loc[ser.index[i - 1]:dt].iloc[1:].sum()
            if abs(now_move) <= np.log(1.35):
                continue
            for j in range(i + 1, min(i + 4, len(ser))):
                if abs(ser.iloc[j] / base - 1) <= 0.10:
                    bad = ser.index[i:j]
                    close.loc[bad, s] = np.nan
                    opn.loc[bad, s] = np.nan
                    spikes.append((s, str(dt.date()), len(bad)))
                    break
        log["spikes"] = spikes
        # 5. level shifts
        shifts = []
        for s, day in LEVEL_SHIFTS:
            day = pd.Timestamp(day)
            if s not in close.columns or day not in close.index or pd.isna(close.at[day, s]):
                shifts.append((s, str(day.date()), None))
                continue
            before = close.loc[close.index < day, s].dropna()
            ratio = float(close.at[day, s] / before.iloc[-1])
            close.loc[close.index < day, s] *= ratio
            opn.loc[opn.index < day, s] *= ratio
            shifts.append((s, str(day.date()), round(ratio, 4)))
        log["level_shifts"] = shifts
    nifty = d["nifty"].reindex(close.index).ffill(limit=3)
    fo = sorted({RENAME.get(s, s) for s in d["fo_symbols"]} & set(close.columns))
    return dict(close=close, open=opn, volume=vol, nifty=nifty, fo=fo, full=list(close.columns), log=log)


def split_adjust(px):
    """EXACT copy of research_lab/intraday_3y/momentum_monthly.py split_adjust (reference data path)."""
    px = px.sort_index().copy()
    made = []
    for sym in px.columns:
        s = px[sym]
        r = s / s.ffill().shift(1)
        for day in r.index[(r < 0.6).fillna(False)]:
            ratio = float(r.loc[day])
            for k in (2, 3, 4, 5, 10):
                if abs(ratio * k - 1) <= 0.06:
                    px.loc[px.index < day, sym] = px.loc[px.index < day, sym] / k
                    made.append((sym, str(day.date()), f"1:{k}", round(ratio, 3)))
                    break
    return px, made


def load_panel():
    """gamma_lab underlying panel as in momentum_backtest.load(): (stocks, nifty), unadjusted closes."""
    u = pd.read_parquet(PANEL)
    u["trade_date"] = pd.to_datetime(u["trade_date"])
    px = u.pivot_table(index="trade_date", columns="symbol", values="close").sort_index()
    nifty = px["NIFTY"]
    stocks = px.drop(columns=[c for c in px.columns if c in INDICES])
    return stocks, nifty


def load_adj_close():
    a = pd.read_parquet(ADJ_CLOSE)
    a.index = pd.to_datetime(a.index)
    a = a.sort_index()
    nifty = a["NIFTY"]
    return a.drop(columns=[c for c in a.columns if c in INDICES]), nifty


# ------------------------------------------------------------------------------------------- signals
def snap_mask(rets):
    """True where a one-day return looks like an unadjusted split/bonus (live pick_targets)."""
    m = pd.DataFrame(False, index=rets.index, columns=rets.columns)
    big = rets < -JUMP_LIMIT
    if big.values.any():
        x = 1 + rets.where(big)
        for f in CA_RATIOS:
            m |= ((x / f - 1).abs() <= CA_SNAP).fillna(False)
    return m


class Signals:
    """Pre-computes the live ranking quantities on a close panel for any lookback (rows)."""

    def __init__(self, close, nifty):
        self.close = close
        self.px = close.ffill(limit=3)                       # live: raw.ffill(limit=3)
        self.val = close.ffill()                             # valuation: last available close
        rets = self.px.pct_change(fill_method=None)
        rets = rets.mask(snap_mask(rets), 0.0)
        self.clog = np.log1p(rets.fillna(0.0)).cumsum()
        self.cnt = self.px.notna().cumsum()
        self.nifty = nifty.reindex(close.index).ffill(limit=3)
        self._ma = {}

    def mom(self, loc, lookback):
        """12m (lookback-row) momentum and eligibility at row loc, live definition."""
        if loc < lookback:
            return None
        m = np.exp(self.clog.iloc[loc] - self.clog.iloc[loc - lookback]) - 1
        n_ok = self.cnt.iloc[loc] - (self.cnt.iloc[loc - lookback - 1] if loc - lookback - 1 >= 0 else 0)
        elig = (n_ok >= 0.95 * (lookback + 1)) & self.px.iloc[loc].notna()
        return m[elig]

    def ma(self, n):
        if n not in self._ma:
            s = self.nifty.dropna()
            self._ma[n] = s.rolling(n).mean().reindex(self.nifty.index)
        return self._ma[n]

    def risk_on(self, d, n):
        m = self.ma(n).loc[d]
        x = self.nifty.loc[d]
        return bool(np.isfinite(m) and np.isfinite(x) and x > m)


def rebalance_dates(index, mode="last", last_month=None):
    s = pd.Series(index, index=index)
    g = s.groupby(index.to_period("M"))
    out = g.last() if mode == "last" else g.first()
    if last_month is not None:
        out = out[out.index <= pd.Period(last_month, "M")]
    return pd.DatetimeIndex(out.values)


# ---------------------------------------------------------------------------------------- simulator
def simulate(sig, lookback=252, top=10, cost=0.002, ma=200, mode="last", universe=None, band=0.05,
             exec_lag=False, opn=None, last_month="2026-10", cash_rate=0.0, keep_daily=True,
             collect_universe=None, regime=True):
    """Live-accounting simulation. universe: None (all columns), a list/set of symbols (static), or a
    callable d -> set of symbols (point-in-time). Returns (monthly DataFrame, daily equity Series, trades
    DataFrame, picks DataFrame). collect_universe: optional dict, filled with month -> Series of next-month
    returns of every eligible universe name (for equal-weight / random-pick benchmarks)."""
    if exec_lag:
        keep_daily = False
    idx = sig.close.index
    rbs = rebalance_dates(idx, mode, None)
    if mode == "last" and last_month is not None:
        rbs = rbs[rbs.to_period("M") <= pd.Period(last_month, "M")]
    static = set(universe) if universe is not None and not callable(universe) else None
    # execution prices / dates
    if exec_lag:
        pos = idx.get_indexer(rbs)
        ok = pos + 1 < len(idx)
        rbs, ex_dates = rbs[ok], idx[pos[ok] + 1]
        o = opn.reindex(index=idx, columns=sig.close.columns)
        ex_px = o.where(o.notna(), sig.close)            # open, else that day's close
        ex_px = ex_px.where(ex_px.notna(), sig.val)
    else:
        ex_dates, ex_px = rbs, sig.val
    hold, cash = {}, 1.0
    rows, daily, trades, picks = [], [], [], []
    entry = {}
    for i in range(len(rbs) - 1):
        d, ed, ned = rbs[i], ex_dates[i], ex_dates[i + 1]
        loc = idx.get_loc(d)
        m = sig.mom(loc, lookback)
        if m is None:
            continue
        label = (rbs[i + 1] if mode == "last" else d).to_period("M")
        if static is not None:
            m = m[m.index.isin(static)]
        elif callable(universe):
            m = m[m.index.isin(universe(d))]
        m = m.dropna()
        on = sig.risk_on(d, ma) if regime else True
        targets = list(m.nlargest(top).index) if on and len(m) >= top else []
        p0 = ex_px.loc[ed]
        e_pre = cash + sum(hold.values())
        traded, n_sell, n_buy = 0.0, 0, 0
        for s in list(hold):
            if s not in targets:
                v = hold.pop(s)
                cash += v * (1 - cost)
                traded += v
                n_sell += 1
                ep, ed0 = entry.pop(s)
                trades.append((s, ed0, ed, float(p0[s] / ep - 1)))
        equity = cash + sum(hold.values())
        slot = equity / top if targets else 0.0
        buys = []
        for s in targets:
            have = hold.get(s, 0.0)
            delta = slot - have
            if s in hold and abs(delta) <= band * slot:
                continue
            if delta < 0:
                cash += -delta * (1 - cost)
                hold[s] = have + delta
                traded += -delta
            else:
                buys.append((s, delta))
        need = sum(v * (1 + cost) for _, v in buys)
        scale = min(1.0, cash / need) if need > 0 else 1.0
        for s, v in buys:
            val = v * scale / (1 + cost)
            cash -= val * (1 + cost)
            if s not in hold:
                entry[s] = (float(p0[s]), ed)
                n_buy += 1
            hold[s] = hold.get(s, 0.0) + val
            traded += val
        cost_frac = traded * cost / e_pre if e_pre > 0 else 0.0
        # grow to next execution date
        names = list(hold)
        p1 = ex_px.loc[ned]
        rel = (p1[names] / p0[names]) if names else pd.Series(dtype=float)
        gross_names = rel - 1
        dt_days = (ned - ed).days
        cash_growth = (1 + cash_rate) ** (dt_days / 365.0)
        if collect_universe is not None:
            u = m.index
            collect_universe[str(label)] = (p1[u] / p0[u] - 1).astype(float)
        if keep_daily:
            seg = sig.val.loc[ed:ned, names]
            if names:
                base = p0[names]
                path = (seg / base).mul(pd.Series(hold)[names], axis=1).sum(axis=1)
            else:
                path = pd.Series(0.0, index=sig.val.loc[ed:ned].index)
            frac = np.array([(t - ed).days / 365.0 for t in path.index])
            path = path + cash * (1 + cash_rate) ** frac
            daily.append(path.iloc[1:] if daily else path)
        for s in names:
            hold[s] *= float(rel[s])
        cash *= cash_growth
        e_next = cash + sum(hold.values())
        ret = e_next / e_pre - 1
        nret = float(sig.nifty.loc[rbs[i + 1]] / sig.nifty.loc[d] - 1)
        rows.append(dict(month=str(label), rebalance=str(d.date()), risk_on=on, picks=len(names),
                         winners=int((gross_names > 0).sum()), new=n_buy, dropped=n_sell,
                         gross=float(gross_names.mean()) if names else 0.0, cost=cost_frac, ret=ret,
                         nifty=nret, names=";".join(names)))
        for s in names:
            picks.append((str(label), s, float(gross_names[s])))
    if rows:                                   # close trades still open at the end
        last_px = ex_px.loc[ex_dates[len(rbs) - 1]]
        for s in list(hold):
            ep, ed0 = entry.pop(s)
            trades.append((s, ed0, ex_dates[len(rbs) - 1], float(last_px[s] / ep - 1)))
    mon = pd.DataFrame(rows).set_index("month")
    dly = pd.concat(daily) if daily else pd.Series(dtype=float)
    if len(dly):
        dly = dly[~dly.index.duplicated(keep="last")]
    tr = pd.DataFrame(trades, columns=["symbol", "entry", "exit", "ret"])
    pk = pd.DataFrame(picks, columns=["month", "symbol", "ret"])
    return mon, dly, tr, pk


def reference_rotate(px, nifty, top=10, lookback=252, ma=200, cost=0.0020):
    """EXACT logic of momentum_monthly.rotate (point-to-point momentum, names without a next-month price
    excluded in advance, cost on names changed). For reproduction and the 'reference accounting' row."""
    px = px.sort_index()
    me = px.groupby(px.index.to_period("M")).apply(lambda g: g.index[-1])
    mav = nifty.rolling(ma).mean()
    rows, hold = [], set()
    for i in range(len(me) - 1):
        d, nxt = me.iloc[i], me.iloc[i + 1]
        loc = px.index.get_loc(d)
        if loc < lookback:
            continue
        mom = (px.iloc[loc] / px.iloc[loc - lookback] - 1)
        live = px.loc[d].notna() & px.loc[nxt].notna()
        mom = mom[live].dropna()
        risk_on = bool(nifty.loc[d] > mav.loc[d]) if np.isfinite(mav.loc[d]) else False
        new = set(mom.nlargest(top).index) if risk_on and len(mom) >= top else set()
        traded = len(new ^ hold) / top
        r = (px.loc[nxt, list(new)] / px.loc[d, list(new)] - 1) if new else pd.Series(dtype=float)
        gross = float(r.mean()) if len(r) else 0.0
        net = gross - traded * cost
        rows.append(dict(month=str(nxt.to_period("M")), picks=len(new), winners=int((r > 0).sum()),
                         changed=len(new - hold), ret=net, nifty=float(nifty.loc[nxt] / nifty.loc[d] - 1),
                         risk_on=risk_on))
        hold = new
    t = pd.DataFrame(rows).set_index("month")
    t["value_on_2L"] = (CAPITAL * (1 + t["ret"]).cumprod()).round(0)
    return t


# ------------------------------------------------------------------------------------------ metrics
def period(t, a, b):
    return t[(t.index >= a) & (t.index <= b)]


def stats(t, col="ret"):
    r = t[col]
    if len(r) == 0:
        return {}
    eq = (1 + r).cumprod()
    yrs = len(r) / 12
    tot = float(eq.iloc[-1] - 1)
    dd = float((eq / eq.cummax() - 1).min())
    pos = r[r > 0].sum()
    neg = -r[r < 0].sum()
    roll = (1 + r).rolling(12).apply(np.prod, raw=True) - 1
    out = dict(months=len(r), total=tot, cagr=float((1 + tot) ** (1 / yrs) - 1), maxdd_m=dd,
               worst_m=float(r.min()), best_m=float(r.max()), pos_m=float((r > 0).mean()),
               pf=float(pos / neg) if neg > 0 else np.inf,
               worst12=float(roll.min()) if roll.notna().any() else np.nan,
               worst12_end=str(roll.idxmin()) if roll.notna().any() else "")
    if "picks" in t:
        inv = t["picks"] > 0
        out.update(invested=int(inv.sum()), pos_inv=float((r[inv] > 0).mean()) if inv.any() else np.nan,
                   picks=int(t["picks"].sum()),
                   win_picks=float(t["winners"].sum() / max(t["picks"].sum(), 1)))
    return out


def daily_maxdd(dly, a=None, b=None):
    s = dly
    if a is not None:
        s = s[(s.index >= a) & (s.index <= b)]
    if len(s) == 0:
        return np.nan
    s = s / s.iloc[0]
    return float((s / s.cummax() - 1).min())


def yearly(t):
    y = t.index.str[:4]
    g = t.groupby(y)
    out = pd.DataFrame({
        "months": g.size(),
        "invested": g["picks"].apply(lambda s: int((s > 0).sum())),
        "picks": g["picks"].sum(),
        "win_picks%": (100 * g["winners"].sum() / g["picks"].sum().clip(lower=1)).round(1),
        "pos_months": g["ret"].apply(lambda s: int((s > 0).sum())),
        "return%": (100 * g["ret"].apply(lambda s: (1 + s).prod() - 1)).round(1),
        "nifty%": (100 * g["nifty"].apply(lambda s: (1 + s).prod() - 1)).round(1)})
    out["pos_months%"] = (100 * out["pos_months"] / out["months"]).round(0)
    out["2L_becomes"] = (CAPITAL * (1 + out["return%"] / 100)).round(0)
    out["pnl_on_2L"] = out["2L_becomes"] - CAPITAL
    return out
