"""
trend_core.py -- shared logic for the NIFTY trend-day continuation lab (long only, NIFTYBEES).

Bars: 5-min, bar-START labels, IST naive, session slots 0..74 = 09:15..15:25.
A decision is taken on the CLOSE of a completed bar d; the entry fills at the OPEN of bar d+1.
Slot 71 = the 15:10 bar; its close is the 15:15 forced-exit price.

Signal series (index, no volume):
  prev_close = close of the previous session's last available 5-min bar
  TWAP[d]    = mean of typical price (H+L+C)/3 over session bars 0..d   (time-weighted)
  HOD[d]     = max High over bars 0..d ;  LOD[d] = min Low over bars 0..d

Families
  "A" (decision time): at decision bar d = slot(entry) - 1, enter if
        C[d]/prev_close - 1 > X  and  C[d] > TWAP[d]  and  C[d] >= HOD[d] * (1 - N)
  "B" (HOD breakout): first decision bar d with start in [b_start, b_end] such that
        C[d] > max(High[0..d-1])  and  C[d] > TWAP[d]  and  C[d]/prev_close - 1 > X
  stop (fixed at entry): "twap" -> TWAP[d], "lod" -> LOD[d]   (index level)
  one entry per day; exit on stop (bar Low <= stop, fill min(stop, bar Open); stop checked from
  the entry bar) or at the 15:10 bar close.

Execution instrument: in-sample the index itself is the proxy for NIFTYBEES (price scaled by
1/90 only so that integer share rounding is realistic); in the fresh test the trade is filled
on NIFTYBEES bars and the index stop is mapped to an ETF stop at the same % distance:
  stop_etf = entry_etf * stop_idx / index_open[entry bar].
Costs: intraday_paper_engine.calculate_intraday_charges on slipped fills + adverse slippage
per side (0.01% NIFTYBEES). Notional Rs 1,98,000 per trade.
"""
import math
import os
import sys
from datetime import date

import numpy as np
import pandas as pd

REPO = "/root/Bismoy_new/bismoy/swing_screener"
sys.path.insert(0, REPO)
from intraday_paper_engine import calculate_intraday_charges  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(REPO, "backtest_stockfi", "cache_5m")
NSLOT = 75
S1510 = 71
NOTIONAL = 198_000.0
IS_PROXY_SCALE = 1.0 / 90.0        # index -> NIFTYBEES-like price (share rounding only)
SLIP = 0.0001                      # NIFTYBEES adverse slippage per side

IS_START, IS_END = date(2026, 3, 18), date(2026, 9, 17)
# six equal IS "months" anchored on the 18th (IS = 2026-03-18 .. 2026-09-17)
IS_MONTHS = [(date(2026, 3, 18), date(2026, 4, 17)), (date(2026, 4, 18), date(2026, 5, 17)),
             (date(2026, 5, 18), date(2026, 6, 17)), (date(2026, 6, 18), date(2026, 7, 17)),
             (date(2026, 7, 18), date(2026, 8, 17)), (date(2026, 8, 18), date(2026, 9, 17))]


def slot_of(hhmm):
    h, m = (int(x) for x in hhmm.split(":"))
    return (h * 60 + m - (9 * 60 + 15)) // 5


def to_grid(df):
    """IST-naive 5-min frame -> (days[list of date], dict O/H/L/C -> ndarray[n_days, 75])."""
    df = df[~df.index.duplicated(keep="last")].sort_index()
    mins = df.index.hour * 60 + df.index.minute
    keep = (mins >= 9 * 60 + 15) & (mins <= 15 * 60 + 25) & (((mins - 555) % 5) == 0)
    df = df.loc[keep]
    mins = mins[keep]
    slot = np.asarray((mins - 555) // 5, dtype=int)
    d = np.asarray(df.index.date)
    days = sorted(set(d))
    pos = {x: i for i, x in enumerate(days)}
    rows = np.array([pos[x] for x in d], dtype=int)
    g = {}
    for f in ("Open", "High", "Low", "Close"):
        a = np.full((len(days), NSLOT), np.nan)
        a[rows, slot] = df[f].to_numpy(dtype=float)
        g[f] = a
    return days, g


def prev_closes(C):
    last = np.full(C.shape[0], np.nan)
    for i in range(C.shape[0]):
        nz = np.where(~np.isnan(C[i]))[0]
        if len(nz):
            last[i] = C[i, nz[-1]]
    prev = np.full(C.shape[0], np.nan)
    prev[1:] = last[:-1]
    return prev


def load_is_index():
    df = pd.read_pickle(os.path.join(CACHE, "__NIFTY50__.pkl"))
    df.index = df.index.tz_convert("Asia/Kolkata").tz_localize(None)
    return df


def day_features(O, H, L, C):
    """Cumulative TWAP / HOD / LOD per slot for one day (NaN-safe; NaN where no bar yet)."""
    tp = (H + L + C) / 3.0
    ok = ~np.isnan(tp)
    cnt = np.cumsum(ok)
    csum = np.cumsum(np.where(ok, tp, 0.0))
    with np.errstate(invalid="ignore", divide="ignore"):
        twap = np.where(cnt > 0, csum / np.maximum(cnt, 1), np.nan)
    hod = np.fmax.accumulate(np.where(np.isnan(H), -np.inf, H))
    lod = np.fmin.accumulate(np.where(np.isnan(L), np.inf, L))
    hod = np.where(np.isinf(hod), np.nan, hod)
    lod = np.where(np.isinf(lod), np.nan, lod)
    return twap, hod, lod


def find_signal(cfg, O, H, L, C, pc):
    """Return (decision_slot d, stop_idx) for the day's single entry, or None. Uses bars <= d only."""
    if not np.isfinite(pc):
        return None
    twap, hod, lod = day_features(O, H, L, C)
    X, stop_kind = cfg["X"], cfg["stop"]
    if cfg["fam"] == "A":
        cands = [slot_of(cfg["entry"]) - 1]
    else:
        cands = range(slot_of(cfg["b_start"]), slot_of(cfg["b_end"]) + 1)
    for d in cands:
        c = C[d]
        if np.isnan(c) or d + 1 > S1510 or np.isnan(O[d + 1]):
            continue
        if not (c / pc - 1.0 > X and c > twap[d]):
            continue
        if cfg["fam"] == "A":
            if not (c >= hod[d] * (1.0 - cfg["N"])):
                continue
        else:
            prior_high = np.nanmax(H[:d]) if d > 0 and np.any(~np.isnan(H[:d])) else np.nan
            if not (np.isfinite(prior_high) and c > prior_high):
                continue
        stop_idx = twap[d] if stop_kind == "twap" else lod[d]
        return d, float(stop_idx)
    return None


def sim_exec(eO, eH, eL, eC, e, stop_px):
    """Walk exec bars from entry slot e to 15:10. Returns (exit_px, reason) or None."""
    last_close = None
    for k in range(e, S1510 + 1):
        if np.isnan(eO[k]):
            continue
        if eL[k] <= stop_px:
            return min(stop_px, eO[k]), "stop"
        last_close = eC[k]
    if last_close is None:
        return None
    return float(last_close), "eod"


def pnl(entry_px, exit_px, slip):
    shares = int(NOTIONAL // entry_px)
    if shares < 1:
        return None
    ef, xf = entry_px * (1 + slip), exit_px * (1 - slip)
    charges = calculate_intraday_charges(ef, xf, shares)["total"]
    return shares, shares * (exit_px - entry_px), shares * (xf - ef) - charges


def run_config(cfg, sig_days, sg, exec_days=None, eg=None, d0=None, d1=None,
               exec_scale=None, slips=(SLIP, 2 * SLIP)):
    """sig = signal grid (index); eg = execution grid (None -> index itself, scaled by exec_scale).
    Returns a trades DataFrame (one row per trade per slippage level)."""
    pcs = prev_closes(sg["Close"])
    epos = {x: i for i, x in enumerate(exec_days)} if exec_days is not None else None
    rows = []
    for i, day in enumerate(sig_days):
        if (d0 and day < d0) or (d1 and day > d1):
            continue
        O, H, L, C = (sg[f][i] for f in ("Open", "High", "Low", "Close"))
        sig = find_signal(cfg, O, H, L, C, pcs[i])
        if sig is None:
            continue
        d, stop_idx = sig
        e = d + 1
        idx_entry = O[e]
        if eg is None:
            sc = exec_scale or 1.0
            eO, eH, eL, eC = O * sc, H * sc, L * sc, C * sc
            entry_px = idx_entry * sc
            stop_px = stop_idx * sc
        else:
            j = epos.get(day)
            if j is None:
                continue
            eO, eH, eL, eC = (eg[f][j] for f in ("Open", "High", "Low", "Close"))
            if np.isnan(eO[e]):
                continue
            entry_px = eO[e]
            stop_px = entry_px * stop_idx / idx_entry
        if not (stop_px < entry_px):
            continue                                  # opened at/below the stop: no trade
        ex = sim_exec(eO, eH, eL, eC, e, stop_px)
        if ex is None:
            continue
        exit_px, reason = ex
        for slip in slips:
            r = pnl(entry_px, exit_px, slip)
            if r is None:
                continue
            shares, gross, net = r
            rows.append(dict(date=day.isoformat(), slip=slip, dec_slot=d,
                             entry_time=f"{(555 + 5 * e) // 60:02d}:{(555 + 5 * e) % 60:02d}",
                             entry=round(entry_px, 4), stop=round(stop_px, 4),
                             stop_dist_bp=round(1e4 * (1 - stop_px / entry_px), 1),
                             exit=round(exit_px, 4), reason=reason, shares=shares,
                             gross=gross, net=net,
                             gross_bp=1e4 * (exit_px / entry_px - 1)))
    return pd.DataFrame(rows)


def stats(t, months=None):
    if t is None or t.empty:
        return {"trades": 0, "net": 0, "pf": 0.0, "gross": 0}
    daily = t.groupby("date")["net"].sum()
    n = len(daily)
    sd = daily.std(ddof=1) if n > 1 else 0.0
    tstat = daily.mean() / (sd / math.sqrt(n)) if n > 1 and sd > 0 else 0.0
    wins, losses = t.loc[t.net > 0, "net"].sum(), -t.loc[t.net < 0, "net"].sum()
    eq = daily.cumsum()
    out = {"trades": len(t), "win%": round(100 * (t.net > 0).mean(), 1),
           "pf": round(wins / losses, 3) if losses else float("inf"),
           "net": round(t.net.sum()), "gross": round(t.gross.sum()),
           "avg_gross_bp": round(t.gross_bp.mean(), 1),
           "net_ex_top3": round(t.net.sum() - t.net.nlargest(3).sum()),
           "per_day_t": round(tstat, 2), "maxdd": round(float((eq - eq.cummax()).min())),
           "stops": int((t.reason == "stop").sum())}
    if months:
        dd = pd.to_datetime(t["date"]).dt.date
        mnet = [round(t.loc[(dd >= a) & (dd <= b), "net"].sum()) for a, b in months]
        out["month_net"] = mnet
        out["months_pos"] = int(sum(1 for m in mnet if m > 0))
    cal = t.groupby(t["date"].str[:7])["net"].sum().round().astype(int).to_dict()
    out["cal_month_net"] = cal
    return out


def cfg_name(c):
    if c["fam"] == "A":
        return f"A_e{c['entry'].replace(':', '')}_X{c['X']*100:.2f}_N{c['N']*100:.2f}_{c['stop']}"
    return f"B_{c['b_start'].replace(':', '')}-{c['b_end'].replace(':', '')}_X{c['X']*100:.2f}_{c['stop']}"
