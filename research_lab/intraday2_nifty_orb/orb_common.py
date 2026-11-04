"""
orb_common.py -- NIFTY opening-range breakout (long only) simulator shared by the IS grid
and the fresh holdout test.

Signal instrument  : NIFTY 50 index 5-min bars (IS: Angel cache, FRESH: Yahoo ^NSEI).
Execution instrument: IS -> the index itself priced as a pseudo-ETF (index/87);
                      FRESH -> NIFTYBEES 5-min bars, stop/target carried over as % distances.

No look-ahead: OR uses only the OR bars; the decision uses the completed decision bar's
close; entry is the NEXT bar's open; ATR uses bars completed before the entry time; the
prior close / SMA20 use only earlier sessions.
"""
import os
import sys
import math
from dataclasses import dataclass, asdict
from datetime import time, timedelta
from typing import Optional

import numpy as np
import pandas as pd

REPO = "/root/Bismoy_new/bismoy/swing_screener"
sys.path.insert(0, REPO)
import intraday_v2 as v2                                       # noqa: E402
from intraday_paper_engine import calculate_intraday_charges   # noqa: E402

NOTIONAL = 198_000.0
PSEUDO_DIV = 87.0              # IS only: pseudo NIFTYBEES price = index / 87 (share rounding only)
SLIP = 0.0001                  # NIFTYBEES adverse slippage per side
LAST_BAR = time(15, 10)        # forced exit at the 15:10 bar close (15:15 square-off)
SESSION = (time(9, 15), time(15, 25))


@dataclass(frozen=True)
class Cfg:
    or_min: int = 30
    stop: str = "ORlow"        # ORlow | ORmid | ATR
    atr_k: float = 3.0
    target_r: float = 0.0      # 0 -> no target
    cutoff: str = "13:00"      # decision bar must END at/before this time
    filt: str = "none"         # none | gap_up | gap_down | above_pc | above_sma20

    def name(self):
        s = self.stop if self.stop != "ATR" else f"ATR{self.atr_k:g}"
        t = "none" if not self.target_r else f"{self.target_r:g}R"
        return f"OR{self.or_min}_{s}_T{t}_c{self.cutoff.replace(':', '')}_{self.filt}"


def to_ist_naive(df):
    df = df.copy()
    idx = df.index
    if getattr(idx, "tz", None) is not None:
        idx = idx.tz_convert("Asia/Kolkata").tz_localize(None)
    df.index = idx
    df = df[(df.index.time >= SESSION[0]) & (df.index.time <= SESSION[1])]
    return df[["Open", "High", "Low", "Close"]].astype(float).sort_index()


def load_is_nifty():
    df = pd.read_pickle(os.path.join(REPO, "backtest_stockfi", "cache_5m", "__NIFTY50__.pkl"))
    return to_ist_naive(df)


def daily_context(sig):
    """Per session: open, prior close, SMA20 of the prior 20 session closes (all from
    sessions strictly before the day)."""
    days = sorted(set(sig.index.normalize()))
    closes = sig.groupby(sig.index.normalize())["Close"].last()
    opens = sig.groupby(sig.index.normalize())["Open"].first()
    ctx = {}
    for i, d in enumerate(days):
        prev = closes.iloc[:i]
        ctx[d] = dict(open=float(opens.loc[d]),
                      prev_close=float(prev.iloc[-1]) if len(prev) else None,
                      sma20=float(prev.iloc[-20:].mean()) if len(prev) >= 20 else None)
    return ctx


def hhmm(s):
    h, m = s.split(":")
    return time(int(h), int(m))


def find_entry(sig_day, cfg: Cfg, c):
    """Return (entry_ts, decision_close, OR_high, OR_low) or None. sig_day = one session."""
    n_or = cfg.or_min // 5
    if len(sig_day) <= n_or + 1:
        return None
    or_bars = sig_day.iloc[:n_or]
    want = [(pd.Timestamp("2000-01-01 09:15") + timedelta(minutes=5 * k)).time() for k in range(n_or)]
    if list(or_bars.index.time) != want:
        return None                                   # incomplete opening range
    pc = c["prev_close"]
    if cfg.filt in ("gap_up", "gap_down", "above_pc") and pc is None:
        return None
    if cfg.filt == "gap_up" and not c["open"] > pc:
        return None
    if cfg.filt == "gap_down" and not c["open"] < pc:
        return None
    if cfg.filt == "above_sma20" and (c["sma20"] is None or pc is None or not pc > c["sma20"]):
        return None
    orh, orl = float(or_bars["High"].max()), float(or_bars["Low"].min())
    cut = hhmm(cfg.cutoff)
    for i in range(n_or, len(sig_day) - 1):
        ts = sig_day.index[i]
        if (ts + timedelta(minutes=5)).time() > cut:
            break
        cl = float(sig_day["Close"].iloc[i])
        if cl > orh and (cfg.filt != "above_pc" or cl > pc):
            nxt = sig_day.index[i + 1]
            if nxt - ts != timedelta(minutes=5) or nxt.time() >= LAST_BAR:
                return None
            return nxt, cl, orh, orl
    return None


def stop_level(cfg: Cfg, entry, orh, orl, atrp):
    if cfg.stop == "ORlow":
        return orl
    if cfg.stop == "ORmid":
        return 0.5 * (orh + orl)
    if cfg.stop == "ATR":
        if atrp is None or atrp <= 0:
            return None
        return entry * (1 - cfg.atr_k * atrp)
    raise ValueError(cfg.stop)


def run_exits(exe_day, entry_ts, stop, target):
    """Walk bars from the entry bar to the 15:10 bar. Returns (exit_raw, reason)."""
    bars = exe_day[(exe_day.index >= entry_ts) & (exe_day.index.time <= LAST_BAR)]
    if bars.empty:
        return None, None
    for ts, b in bars.iterrows():
        if b["Low"] <= stop:
            return min(stop, float(b["Open"])), "stop"
        if target is not None and b["High"] >= target:
            return float(target), "target"
    return float(bars["Close"].iloc[-1]), "eod"


def price_trade(entry_raw, exit_raw, shares, slip):
    ef, xf = entry_raw * (1 + slip), exit_raw * (1 - slip)
    ch = calculate_intraday_charges(ef, xf, shares)["total"]
    return shares * (xf - ef) - ch


def simulate(sig, cfg: Cfg, start, end, exe=None, exe_scale=None, slips=(SLIP, 2 * SLIP)):
    """sig: signal bars (index). exe: execution bars (None -> trade the index as a pseudo-ETF).
    Returns a trades DataFrame (one row per trade)."""
    ctx = daily_context(sig)
    days = [d for d in sorted(ctx) if pd.Timestamp(start) <= d <= pd.Timestamp(end)]
    sig_by = {d: x for d, x in sig.groupby(sig.index.normalize())}
    exe_by = {d: x for d, x in exe.groupby(exe.index.normalize())} if exe is not None else None
    rows = []
    for d in days:
        c = ctx[d]
        sd = sig_by[d]
        e = find_entry(sd, cfg, c)
        if e is None:
            continue
        entry_ts, dec_close, orh, orl = e
        idx_entry = float(sd.loc[entry_ts, "Open"])
        atrp = None
        if cfg.stop == "ATR":
            atrp = v2.atr_pct(sig[sig.index < entry_ts], entry_ts.to_pydatetime())
        stop_idx = stop_level(cfg, idx_entry, orh, orl, atrp)
        if stop_idx is None or stop_idx >= idx_entry:
            continue
        dstop = (idx_entry - stop_idx) / idx_entry               # stop distance as a fraction
        if exe is None:
            xd = sd / PSEUDO_DIV
            entry_raw = idx_entry / PSEUDO_DIV
        else:
            xd = exe_by.get(d)
            if xd is None or entry_ts not in xd.index:
                continue
            entry_raw = float(xd.loc[entry_ts, "Open"])
        stop = entry_raw * (1 - dstop)
        target = entry_raw * (1 + cfg.target_r * dstop) if cfg.target_r else None
        exit_raw, reason = run_exits(xd, entry_ts, stop, target)
        if exit_raw is None:
            continue
        shares = int(NOTIONAL // entry_raw)
        if shares < 1:
            continue
        row = dict(date=d.date().isoformat(), entry_time=entry_ts.strftime("%H:%M"),
                   or_high=round(orh, 2), or_low=round(orl, 2), idx_entry=round(idx_entry, 2),
                   entry=round(entry_raw, 4), stop=round(stop, 4),
                   target=round(target, 4) if target else None, exit=round(exit_raw, 4),
                   reason=reason, shares=shares, stop_bp=round(dstop * 1e4, 1),
                   ret_bp=round((exit_raw / entry_raw - 1) * 1e4, 2),
                   gross=shares * (exit_raw - entry_raw))
        for k, s in enumerate(slips):
            row["net" if k == 0 else f"net_s{k+1}"] = price_trade(entry_raw, exit_raw, shares, s)
        rows.append(row)
    return pd.DataFrame(rows)


IS_PERIODS = [("2026-03-18", "2026-04-17"), ("2026-04-18", "2026-05-17"), ("2026-05-18", "2026-06-17"),
              ("2026-06-18", "2026-07-17"), ("2026-07-18", "2026-08-17"), ("2026-08-18", "2026-09-17")]


def stats(t, periods=IS_PERIODS):
    if t is None or t.empty:
        return dict(trades=0, net=0.0, pf=0.0)
    wins, losses = t.loc[t.net > 0, "net"].sum(), -t.loc[t.net < 0, "net"].sum()
    w2, l2 = t.loc[t.net_s2 > 0, "net_s2"].sum(), -t.loc[t.net_s2 < 0, "net_s2"].sum()
    daily = t.groupby("date")["net"].sum()
    eq = daily.cumsum()
    per = []
    for a, b in periods or []:
        m = (t.date >= a) & (t.date <= b)
        per.append(round(float(t.loc[m, "net"].sum())))
    cal = t.groupby(t.date.str[:7])["net"].sum().round().astype(int).to_dict()
    n = len(t)
    tstat = (t.net.mean() / (t.net.std(ddof=1) / math.sqrt(n))) if n > 2 and t.net.std(ddof=1) > 0 else 0.0
    return dict(trades=n, win=round(100 * (t.net > 0).mean(), 1),
                pf=round(wins / losses, 3) if losses else float("inf"),
                net=round(float(t.net.sum())), gross=round(float(t.gross.sum())),
                avg_gross_bp=round(float(t.ret_bp.mean()), 2),
                net_slip2=round(float(t.net_s2.sum())),
                pf_slip2=round(w2 / l2, 3) if l2 else float("inf"),
                net_ex_top3=round(float(t.net.sum() - t.net.nlargest(3).sum())),
                periods=per, periods_pos=int(sum(p > 0 for p in per)), calendar=cal,
                maxdd=round(float((eq - eq.cummax()).min())), t_stat=round(tstat, 2),
                stops=int((t.reason == "stop").sum()), targets=int((t.reason == "target").sum()),
                eods=int((t.reason == "eod").sum()))


def passes_is(s):
    return (s["trades"] >= 60 and s["net"] > 0 and s["pf"] > 1.10 and s["periods_pos"] >= 4
            and s["net_slip2"] > 0 and s["net_ex_top3"] > 0)


def cfg_dict(cfg):
    return asdict(cfg)
