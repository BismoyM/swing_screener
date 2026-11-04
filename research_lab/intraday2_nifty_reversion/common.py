"""
common.py -- shared code for the NIFTY intraday mean-reversion study (long NIFTYBEES only).

Signals are computed on the NIFTY 50 index 5-min bars (the only IS data); trades are
simulated on an ETF price series:
  * IS     : NIFTY index bars scaled to an ETF-like price (index x IS_RATIO) -- proxy
  * FRESH  : signals on ^NSEI bars, fills/stops/targets on real NIFTYBEES.NS bars

Timing (no look-ahead): a decision uses only bars whose label is <= the decision bar
(the decision bar is complete at label+5 min) plus PRIOR-day daily data. Entry is the
NEXT bar's open. Stop and target are fixed at entry; checked on every bar from the entry
bar (stop first = stop wins ties; stop fill = min(stop, bar open)); target fill = target
(conservative: no credit for gapping through it). Otherwise exit at the 15:10 bar close.

Costs: intraday_paper_engine.calculate_intraday_charges on slipped fills
(entry x (1+slip), exit x (1-slip)), slip = 0.01%/side for NIFTYBEES.
"""
import os
import sys
import math
from datetime import time

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = "/root/Bismoy_new/bismoy/swing_screener"
sys.path.insert(0, REPO)
from intraday_paper_engine import calculate_intraday_charges   # noqa: E402

IS_START, IS_END = "2026-03-18", "2026-09-17"
FRESH_START, FRESH_END = "2026-09-19", "2026-11-02"
DAILY_CACHE = os.path.join(REPO, "ohlcv_cache", "ohlcv_450d_1d_2026-11-03.pkl")
NIFTY_5M = os.path.join(REPO, "backtest_stockfi", "cache_5m", "__NIFTY50__.pkl")

IS_RATIO = 1.0 / 86.0          # ETF-like price for the IS proxy (~Rs 270); only affects share rounding
SLIP = 0.0001                   # 0.01%/side adverse slippage (NIFTYBEES)
NOTIONAL = 200_000.0            # one position at a time, the whole Rs 2L intraday pool
LAST_BAR = time(15, 10)         # forced exit = 15:10 bar close (square-off at 15:15)


def _ist_naive(df):
    df = df.copy()
    idx = df.index
    if getattr(idx, "tz", None) is not None:
        idx = idx.tz_convert("Asia/Kolkata").tz_localize(None)
    df.index = idx
    return df.sort_index()


def session_bars(df):
    t = df.index.time
    return df[(t >= time(9, 15)) & (t <= time(15, 25))]


def load_is_nifty():
    df = session_bars(_ist_naive(pd.read_pickle(NIFTY_5M)))
    d = df.index.normalize()
    return df[(d >= pd.Timestamp(IS_START)) & (d <= pd.Timestamp(IS_END))]


def daily_features(day_list):
    """Prior-day info for each trading date D, from the daily ^NSEI cache, using ONLY rows
    strictly before D: prev_close, sma20 (last 20 closes incl. D-1), adr20 (mean (H-L)/C of
    the last 20 sessions), ret20 (D-1 close vs 20 sessions earlier)."""
    dd = pd.read_pickle(DAILY_CACHE)["^NSEI"][["Open", "High", "Low", "Close"]].astype(float)
    dd = dd.dropna()
    dd.index = pd.DatetimeIndex(dd.index).normalize()
    out = {}
    for D in day_list:
        prev = dd[dd.index < pd.Timestamp(D).normalize()].tail(21)
        if len(prev) < 21:
            continue
        last20 = prev.tail(20)
        out[pd.Timestamp(D).normalize()] = {
            "prev_close": float(last20["Close"].iloc[-1]),
            "sma20": float(last20["Close"].mean()),
            "adr20": float(((last20["High"] - last20["Low"]) / last20["Close"]).mean()),
            "ret20": float(last20["Close"].iloc[-1] / prev["Close"].iloc[0] - 1),
        }
    return out


def day_arrays(sig_day, trade_day=None):
    """numpy views of one session. sig_day: index bars (signal); trade_day: ETF bars aligned
    on the same timestamps (fresh) or None (IS proxy = index bars scaled by IS_RATIO)."""
    t = np.array([x.hour * 60 + x.minute for x in sig_day.index.time])
    o, h, l, c = (sig_day[k].to_numpy(float) for k in ("Open", "High", "Low", "Close"))
    tp = (h + l + c) / 3.0
    twap = np.cumsum(tp) / np.arange(1, len(tp) + 1)
    a = {"t": t, "o": o, "h": h, "l": l, "c": c, "twap": twap, "open0": o[0]}
    if trade_day is None:
        a.update(eo=o * IS_RATIO, eh=h * IS_RATIO, el=l * IS_RATIO, ec=c * IS_RATIO)
    else:
        a.update(eo=trade_day["Open"].to_numpy(float), eh=trade_day["High"].to_numpy(float),
                 el=trade_day["Low"].to_numpy(float), ec=trade_day["Close"].to_numpy(float))
    return a


def hm(s):
    hh, mm = s.split(":")
    return int(hh) * 60 + int(mm)


def signal_fires(a, i, f, cfg):
    """Entry condition evaluated on the CLOSE of bar i (complete) -- uses bars <= i only."""
    c = a["c"][i]
    k = cfg["k"]
    if cfg["sig"] == "open":          # down from today's 09:15 open by k x ADR20
        return c / a["open0"] - 1 <= -k * f["adr20"]
    if cfg["sig"] == "twap":          # below the session TWAP by k x ADR20
        return c / a["twap"][i] - 1 <= -k * f["adr20"]
    if cfg["sig"] == "always":        # CONTROL: unconditional entry at the first window bar
        return True
    raise ValueError(cfg["sig"])


def sim_day(a, f, cfg, slip=SLIP, notional=NOTIONAL):
    """At most cfg['max_trades'] (default 1) sequential trades per day (never overlapping)."""
    if cfg.get("trend") and not (f["prev_close"] > f["sma20"]):
        return []
    w0, w1, last = hm(cfg.get("w0", "10:55")), hm(cfg.get("w1", "13:55")), LAST_BAR.hour * 60 + LAST_BAR.minute
    t = a["t"]
    n = len(t)
    trades = []
    i = 0
    max_trades = cfg.get("max_trades", 1)
    while i < n - 1 and len(trades) < max_trades:
        if not (w0 <= t[i] <= w1) or not signal_fires(a, i, f, cfg):
            i += 1
            continue
        j0 = i + 1
        if t[j0] > last:
            break
        # ---- fixed at entry, from info available at bar i close ----
        sig_px = a["c"][i]
        entry = a["eo"][j0]
        stop_frac = cfg["stop_k"] * f["adr20"]
        stop = entry * (1 - stop_frac)
        tgt_kind = cfg.get("tgt", "none")
        if tgt_kind == "twap":                     # revert to the TWAP seen at decision time
            frac = max(a["twap"][i] / sig_px - 1, cfg.get("min_tgt_k", 0.1) * f["adr20"])
            target = entry * (1 + frac)
        elif tgt_kind == "open":                   # revert to today's open
            frac = max(a["open0"] / sig_px - 1, cfg.get("min_tgt_k", 0.1) * f["adr20"])
            target = entry * (1 + frac)
        elif tgt_kind == "R":
            target = entry * (1 + cfg["R"] * stop_frac)
        else:
            target = math.inf
        exit_px, reason, jx = None, None, None
        for j in range(j0, n):
            if t[j] > last:
                break
            if a["el"][j] <= stop:
                exit_px, reason, jx = min(stop, a["eo"][j]), "stop", j
                break
            if a["eh"][j] >= target:
                exit_px, reason, jx = target, "target", j
                break
            exit_px, reason, jx = a["ec"][j], "eod", j
        if exit_px is None:
            break
        shares = int(notional // entry)
        if shares < 1:
            break
        ef, xf = entry * (1 + slip), exit_px * (1 - slip)
        ch = calculate_intraday_charges(ef, xf, shares)["total"]
        trades.append({"entry_t": int(t[j0]), "exit_t": int(t[jx]), "entry": entry, "exit": exit_px,
                       "shares": shares, "reason": reason, "stop": stop,
                       "target": (target if math.isfinite(target) else np.nan),
                       "ret_bp": (exit_px / entry - 1) * 1e4,
                       "gross": shares * (exit_px - entry),
                       "net": shares * (xf - ef) - ch, "charges": ch})
        if reason == "eod":
            break
        i = jx + 1                                  # next decision strictly after the exit bar
    return trades


def run(days, feats, cfg, slip=SLIP, notional=NOTIONAL):
    """days: list of (day, arrays). Returns a trades DataFrame."""
    rows = []
    for d, a in days:
        f = feats.get(d)
        if f is None:
            continue
        for tr in sim_day(a, f, cfg, slip=slip, notional=notional):
            rows.append({"date": d.date().isoformat(), **tr})
    return pd.DataFrame(rows)


def stats(t, n_days=None):
    if t is None or t.empty:
        return {"trades": 0, "net": 0.0, "pf": 0.0}
    wins, losses = t.loc[t.net > 0, "net"].sum(), -t.loc[t.net < 0, "net"].sum()
    daily = t.groupby("date")["net"].sum()
    nd = len(daily)
    sd = daily.std(ddof=1) if nd > 1 else 0.0
    eq = daily.cumsum()
    month = t.assign(m=t["date"].str[:7]).groupby("m")["net"].sum()
    return {"trades": int(len(t)), "win%": round(100 * (t.net > 0).mean(), 1),
            "pf": round(wins / losses, 3) if losses > 0 else float("inf"),
            "net": round(float(t.net.sum()), 0), "gross": round(float(t.gross.sum()), 0),
            "gross_bp": round(float(t.ret_bp.mean()), 2),
            "net_ex_top3": round(float(t.net.sum() - t.net.nlargest(3).sum()), 0),
            "per_day_t": round(float(daily.mean() / (sd / math.sqrt(nd))), 2) if sd > 0 else 0.0,
            "maxdd": round(float((eq - eq.cummax()).min()), 0),
            "months_pos": int((month > 0).sum()), "months": int(len(month)),
            "monthly": {k: round(float(v)) for k, v in month.items()},
            "reasons": t.reason.value_counts().to_dict()}


def cfg_name(c):
    s = f"{c['sig']}_k{c['k']}_{'T' if c.get('trend') else 'all'}_w{c.get('w0','10:55')}-{c.get('w1','13:55')}"
    s += f"_s{c['stop_k']}_{c.get('tgt','none')}"
    if c.get("tgt") == "R":
        s += str(c["R"])
    if c.get("max_trades", 1) != 1:
        s += f"_x{c['max_trades']}"
    return s
