"""
corp_actions.py -- detect split / bonus / demerger ex-dates in the (UNADJUSTED)
gamma_lab underlying panel and build a back-adjusted close pivot.

Why: underlying_panel.parquet is raw. NESTLEIND shows -90% on its 1:10 split,
RELIANCE -50% on its 1:1 bonus, TATAMOTORS -40% on its CV demerger. Any return
computed across such a date is fiction.

Detector (uses only NSE's own contract adjustments, no external data):
  On a corporate-action ex-date NSE rescales the strikes of every EXISTING
  option contract by the adjustment factor f. So for an expiry that is listed on
  both day p (previous file date) and day t, the strike set S_t stops
  overlapping S_p. On ordinary days the OI>0 strike set is nearly unchanged.
  f is estimated as the modal ratio s_t / s_p over all strike pairs (exact for
  splits/bonuses, and equal to NSE's own pre-open-discovered factor for
  demergers). The lot-size ratio is recorded as an independent cross-check.

Adjustment: back-adjust, i.e. every close strictly before the ex-date is
multiplied by f, so the ex-date return becomes close_t / (close_p * f) - 1.

  HOME=/root/Bismoy_new/bismoy venv/bin/python3 research_lab/sector_rotation/sr_corp_actions.py
"""
import os
import glob
import numpy as np
import pandas as pd

ROOT = os.path.expanduser("~/gamma_lab_data/parquet")
PANEL = os.path.join(ROOT, "underlying_panel.parquet")
BYSYM = os.path.join(ROOT, "by_symbol")
HERE = os.path.dirname(os.path.abspath(__file__))
EVENTS_CSV = os.path.join(HERE, "corp_action_events.csv")

OVERLAP_MAX = 0.5      # strike-set overlap below this on a common expiry => adjustment
MIN_STRIKES = 3        # need a few strikes on the previous day to judge overlap
RATIO_TOL = 0.004      # relative tolerance when clustering strike ratios


def _modal_ratio(s_prev, s_now):
    """Modal ratio s_now/s_prev over all pairs, clustered with relative tolerance."""
    r = np.sort((np.asarray(s_now)[:, None] / np.asarray(s_prev)[None, :]).ravel())
    if r.size == 0:
        return np.nan, 0
    lr = np.log(r)
    # sliding window: for each i, count ratios within +-tol (log space)
    hi = np.searchsorted(lr, lr + RATIO_TOL, side="right")
    lo = np.searchsorted(lr, lr - RATIO_TOL, side="left")
    cnt = hi - lo
    i = int(np.argmax(cnt))
    win = r[lo[i]:hi[i]]
    return float(np.median(win)), int(cnt[i])


def _modal_diff(s_prev, s_now):
    """Modal difference s_prev - s_now (NSE adjusts strikes for large dividends
    by subtracting the dividend), clustered with a tolerance of 0.25% of the
    median strike. Returns (D, count)."""
    d = np.sort((np.asarray(s_prev)[None, :] - np.asarray(s_now)[:, None]).ravel())
    if d.size == 0:
        return np.nan, 0
    tol = 0.0025 * float(np.median(s_prev))
    hi = np.searchsorted(d, d + tol, side="right")
    lo = np.searchsorted(d, d - tol, side="left")
    cnt = hi - lo
    i = int(np.argmax(cnt))
    return float(np.median(d[lo[i]:hi[i]])), int(cnt[i])


def detect_symbol(sym):
    path = os.path.join(BYSYM, f"{sym}.parquet")
    if not os.path.exists(path):
        return []
    o = pd.read_parquet(path, columns=["trade_date", "expiry", "strike", "lot_size"])
    if o.empty:
        return []
    o["trade_date"] = pd.to_datetime(o["trade_date"])
    by_date = {pd.Timestamp(d): g for d, g in o.groupby("trade_date")}
    dates = sorted(by_date)
    out = []
    for p, t in zip(dates[:-1], dates[1:]):
        gp, gt = by_date[p], by_date[t]
        common = set(gp["expiry"]) & set(gt["expiry"])
        if not common:
            continue
        # judge on the common expiry with the most strikes on day p
        best = max(common, key=lambda e: gp.loc[gp.expiry == e, "strike"].nunique())
        sp = np.unique(gp.loc[gp.expiry == best, "strike"].values)
        st = np.unique(gt.loc[gt.expiry == best, "strike"].values)
        if len(sp) < MIN_STRIKES or len(st) == 0:
            continue
        overlap = len(np.intersect1d(sp, st)) / len(sp)
        if overlap >= OVERLAP_MAX:
            continue
        f, n_match = _modal_ratio(sp, st)
        dval, n_diff = _modal_diff(sp, st)
        lot_p = gp.loc[gp.expiry == best, "lot_size"].median()
        lot_t = gt.loc[gt.expiry == best, "lot_size"].median()
        out.append(dict(symbol=sym, ex_date=pd.Timestamp(t), prev_date=pd.Timestamp(p),
                        expiry=best, overlap=round(overlap, 3), n_prev=len(sp), n_now=len(st),
                        n_match=n_match, f_strike=f, div_D=dval, n_diff=n_diff,
                        med_strike=float(np.median(sp)),
                        f_lot=(lot_p / lot_t) if lot_t else np.nan))
    return out


def classify(r):
    """split_bonus_rights : same-expiry lot size changed -> exact factor = lot ratio
    strike_shift       : every strike moved down by one constant D (NSE's method for
                         large dividends and for some demergers, e.g. AARTIIND 2022,
                         MOTHERSUMI 2022) -> factor = 1 - D / prev close
    relaunch           : old contracts replaced by fresh strikes (big demergers:
                         PEL, SIEMENS, TATAMOTORS, VEDL, ABFRL, RELIANCE/JFS)
                         -> ex-date return neutralised (factor = close_t / close_p)"""
    if np.isfinite(r.f_lot) and abs(r.f_lot - 1) > 0.001:
        return "split_bonus_rights"
    if r.diff_frac >= 0.8 and np.isfinite(r.div_D) and 0 <= r.div_D <= 0.25 * r.med_strike:
        return "strike_shift"
    return "relaunch"


def load_panel():
    u = pd.read_parquet(PANEL)
    u["trade_date"] = pd.to_datetime(u["trade_date"])
    return u


def detect_all(u=None, verbose=True):
    if u is None:
        u = load_panel()
    syms = sorted(u.loc[~u["is_index"], "symbol"].unique())
    rows = []
    for s in syms:
        rows.extend(detect_symbol(s))
    ev = pd.DataFrame(rows)
    if ev.empty:
        return ev
    px = u.pivot_table(index="trade_date", columns="symbol", values="close").sort_index()
    raw = []
    for _, e in ev.iterrows():
        c = px[e.symbol].dropna()
        before = c.loc[:e.ex_date - pd.Timedelta(days=1)]
        now = c.loc[e.ex_date] if e.ex_date in c.index else np.nan
        raw.append(now / before.iloc[-1] if len(before) and np.isfinite(now) else np.nan)
    ev["raw_ratio"] = raw
    ev["adj_ret"] = ev["raw_ratio"] / ev["f_strike"] - 1     # ex-date return after adjustment
    ev["match_frac"] = ev["n_match"] / ev[["n_prev", "n_now"]].min(axis=1)
    ev["diff_frac"] = ev["n_diff"] / ev[["n_prev", "n_now"]].min(axis=1)
    ev["kind"] = [classify(r) for _, r in ev.iterrows()]
    ev.to_csv(EVENTS_CSV, index=False)   # 'kind' is recomputed by load_events()
    if verbose:
        pd.set_option("display.width", 250)
        pd.set_option("display.max_rows", 500)
        print(ev[["symbol", "ex_date", "overlap", "n_prev", "n_now", "n_match", "f_strike",
                  "f_lot", "n_diff", "div_D", "raw_ratio", "kind"]].to_string(index=False))
        print(ev["kind"].value_counts().to_string())
    return ev


def load_events():
    ev = pd.read_csv(EVENTS_CSV, parse_dates=["ex_date", "prev_date"]) \
        if os.path.exists(EVENTS_CSV) else detect_all(verbose=False)
    ev["kind"] = [classify(r) for _, r in ev.iterrows()]     # rules live in code, not CSV
    return ev


def adjusted_close(px, ev=None, credit_dividends=True):
    """Back-adjust a (data-quality-cleaned) close pivot for corporate actions.

    credit_dividends=True : strike_shift events (large dividends + small demergers)
                            are adjusted -> returns are total-return for dividends
                            > ~2% of price (NSE's adjustment threshold).
    credit_dividends=False: strike_shift events with D/P < 12% are left unadjusted
                            (pure price-return, like the NIFTY price index); larger
                            shifts are treated as demergers and still adjusted.
    Returns (adj pivot, DataFrame of applied factors)."""
    if ev is None:
        ev = load_events()
    adj = px.copy()
    applied = []
    for _, e in ev.sort_values("ex_date").iterrows():
        if e.symbol not in adj.columns:
            continue
        c = px[e.symbol].dropna()
        before = c.loc[:e.ex_date - pd.Timedelta(days=1)]
        if e.kind == "split_bonus_rights":
            f = float(e.f_lot)
        elif e.kind == "strike_shift":
            if before.empty:
                continue
            frac = float(e.div_D) / float(before.iloc[-1])
            if not credit_dividends and frac < 0.12:
                continue
            f = 1.0 - frac
        else:   # relaunch: neutralise the ex-date move
            if e.ex_date not in c.index or before.empty:
                continue
            f = float(c.loc[e.ex_date] / before.iloc[-1])
        if not (0.02 < f <= 1.2):
            continue
        mask = adj.index < e.ex_date
        adj.loc[mask, e.symbol] = adj.loc[mask, e.symbol] * f
        applied.append((e.symbol, e.ex_date.date(), e.kind, round(f, 4)))
    return adj, pd.DataFrame(applied, columns=["symbol", "ex_date", "kind", "factor"])


if __name__ == "__main__":
    ev = detect_all()
    print(f"\n{len(ev)} events -> {EVENTS_CSV}")
