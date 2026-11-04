"""
vwap_pullback_lab.py — "Anticipatory VWAP Pullback" intraday strategy on NIFTY 50
5-min bars.  A different concept from breakout/retest: buy strength that dips to VWAP
and closes back above it (anticipatory, not confirmation-lagged), with an RVOL
institutional-participation gate and ATR-based risk.

Rules (long; short mirrors):
  Trend    : EMA9 > EMA21 (strict)
  Urgency  : RVOL > 2.0  (this-bar volume / rolling 10-day avg vol at the SAME 5-min slot)
  Pullback : bar Low <= VWAP  AND  Close > VWAP     -> enter LONG at Close
  Stop     : entry - atr_stop_mult * ATR14          (default 1.5)
  Target   : entry + atr_tp_mult  * ATR14           (default 3.0  => 1:2 R:R)
  Breakeven: when +1R reached (be_r * risk), move stop to entry
  Windows  : entries only 09:20-10:45 and 13:30-14:45 IST; square-off 15:15
  Frictions: flat friction_bps per side (default 6bps => 0.12% round trip)
  Sizing   : fixed RISK_RS (default 500) per trade; shares = RISK_RS / (atr_stop_mult*ATR)

All knobs (rvol, ATR mults, windows, friction, side) are in the CONFIG dict so they
can be swept.  Reuses _prep from stockfi_backtest for the shared indicators/VWAP.

  python vwap_pullback_lab.py [--split is|oos|full] [--rvol 2.0] [--stop 1.5] [--tp 3.0]
"""
import os, sys, json, argparse
from datetime import time as dtime

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _HERE)

import numpy as np
import pandas as pd

from stockfi_backtest import _prep, CACHE_DIR, IST, SQUAREOFF, EMA_FAST, EMA_SLOW

NIFTY50_CSV = os.path.join(os.path.dirname(_HERE), "data", "fallback_nifty50.csv")
SPLITS = {"is": ("2026-03-18", "2026-06-18"),
          "oos": ("2026-06-18", "2026-09-19"),
          "full": ("2026-03-18", "2026-09-19")}

CONFIG = dict(
    side="both",
    rvol_thresh=2.0,
    atr_period=14,
    atr_stop_mult=1.5,
    atr_tp_mult=3.0,
    be_r=1.0,                 # move to breakeven at +1R
    windows=[((9, 20), (10, 45)), ((13, 30), (14, 45))],
    rvol_lookback=10,         # trading days for the time-of-day volume average
    risk_rs=500.0,
    friction_bps=6.0,         # per side; 6bps = 0.06% (=> 0.12% round trip)
    max_trades_day=3,
    cooldown=2,
)

RSQ = dtime(15, 15)


# ── indicators ───────────────────────────────────────────────────────────────
def _add_atr(df, period):
    pc = df.groupby("date")["Close"].shift(1)               # prev close, reset per day
    hl = df["High"] - df["Low"]
    tr = np.maximum(hl, np.maximum((df["High"] - pc).abs(), (df["Low"] - pc).abs()))
    tr = tr.fillna(hl)                                       # first bar of each day
    df["atr"] = tr.ewm(alpha=1.0 / period, adjust=False).mean()
    return df


def _add_rvol(df, lookback):
    # RVOL = this-bar volume / mean volume over the prior `lookback` days at the same slot.
    # groupby time-of-day keeps date order (df is time-sorted); shift(1) drops today.
    base = (df.groupby("t")["Volume"]
              .transform(lambda s: s.shift(1).rolling(lookback, min_periods=3).mean()))
    df["rvol"] = df["Volume"] / base.replace(0, np.nan)
    return df


# ── data ─────────────────────────────────────────────────────────────────────
def load_nifty50(date_from, date_to, cfg, limit=None):
    syms = pd.read_csv(NIFTY50_CSV)["Symbol"].astype(str).str.strip().tolist()
    if limit:
        syms = syms[:limit]
    df0 = pd.Timestamp(date_from).date(); df1 = pd.Timestamp(date_to).date()
    out = {}
    missing = []
    for s in syms:
        p = os.path.join(CACHE_DIR, f"{s}.pkl")
        if not os.path.exists(p):
            missing.append(s); continue
        d = _prep(pd.read_pickle(p))
        if d.empty:
            continue
        d = _add_atr(d, cfg["atr_period"])
        d = _add_rvol(d, cfg["rvol_lookback"])
        d = d[(d["date"] >= df0) & (d["date"] < df1)]
        if not d.empty:
            out[s] = d.copy()
    return out, missing


# ── simulate one trade forward within the day ────────────────────────────────
def _simulate(day_df, i, d, entry, atr, cfg):
    risk_ps = cfg["atr_stop_mult"] * atr
    if risk_ps <= 0:
        return None
    shares = int(cfg["risk_rs"] / risk_ps)
    if shares < 1:
        return None
    stop = entry - d * cfg["atr_stop_mult"] * atr
    target = entry + d * cfg["atr_tp_mult"] * atr
    be_trig = entry + d * cfg["be_r"] * risk_ps
    cur_stop = stop
    moved = False
    n = len(day_df)
    exit_px = None; reason = "squareoff"; exit_dt = None
    j = i + 1
    while j < n:
        b = day_df.iloc[j]
        if b["t"] >= RSQ:
            break
        hi, lo = b["High"], b["Low"]
        hit_stop = (lo <= cur_stop) if d == 1 else (hi >= cur_stop)
        hit_tgt = (hi >= target) if d == 1 else (lo <= target)
        if hit_stop:                                       # pessimistic: stop first
            exit_px = cur_stop; reason = "be_stop" if moved else "stop"; exit_dt = b["datetime"]; break
        if hit_tgt:
            exit_px = target; reason = "target"; exit_dt = b["datetime"]; break
        if not moved:
            reached_be = (hi >= be_trig) if d == 1 else (lo <= be_trig)
            if reached_be:
                cur_stop = entry; moved = True
        j += 1
    if exit_px is None:                                    # square-off at EOD
        so = day_df[day_df["t"] >= RSQ]
        row = so.iloc[0] if not so.empty else day_df.iloc[-1]
        exit_px = row["Close"]; exit_dt = row["datetime"]; reason = "squareoff"
    gross = (exit_px - entry) * shares * d
    fr = cfg["friction_bps"] / 10000.0
    friction = fr * (entry * shares + exit_px * shares)
    net = gross - friction
    actual_risk = shares * risk_ps
    return dict(net=round(net, 2), r=round(net / actual_risk, 3) if actual_risk else 0.0,
                reason=reason, exit_dt=exit_dt, shares=shares,
                dir=("LONG" if d == 1 else "SHORT"))


# ── per-symbol scan ──────────────────────────────────────────────────────────
def run_symbol(sym, df, cfg):
    trades = []
    wins = [(dtime(*a), dtime(*b)) for a, b in cfg["windows"]]
    want_long = cfg["side"] in ("both", "long")
    want_short = cfg["side"] in ("both", "short")

    def in_win(tm):
        return any(a <= tm <= b for a, b in wins)

    for day, day_df in df.groupby("date", sort=True):
        day_df = day_df.reset_index()
        n = len(day_df)
        n_tr = 0; cooldown = -1; i = 0
        while i < n and n_tr < cfg["max_trades_day"]:
            b = day_df.iloc[i]; tm = b["t"]
            if (i <= cooldown or not in_win(tm)
                    or pd.isna(b["vwap"]) or pd.isna(b["atr"]) or pd.isna(b["rvol"])
                    or pd.isna(b["ema_f"]) or pd.isna(b["ema_s"])):
                i += 1; continue
            d = 0
            if (want_long and b["ema_f"] > b["ema_s"] and b["rvol"] > cfg["rvol_thresh"]
                    and b["Low"] <= b["vwap"] and b["Close"] > b["vwap"]):
                d = 1
            elif (want_short and b["ema_f"] < b["ema_s"] and b["rvol"] > cfg["rvol_thresh"]
                    and b["High"] >= b["vwap"] and b["Close"] < b["vwap"]):
                d = -1
            if d != 0:
                rt = _simulate(day_df, i, d, b["Close"], b["atr"], cfg)
                if rt:
                    rt.update(symbol=sym, date=str(day), entry_time=str(tm))
                    trades.append(rt); n_tr += 1
                    while i < n and day_df.iloc[i]["datetime"] < rt["exit_dt"]:
                        i += 1
                cooldown = i + cfg["cooldown"]
            i += 1
    return trades


def _stats(t):
    if t.empty:
        return dict(trades=0, win=0.0, pf=0.0, avgR=0.0, net=0.0, totR=0.0)
    w = t[t.net > 0]; l = t[t.net <= 0]
    gp = w.net.sum(); gl = -l.net.sum()
    return dict(trades=len(t), win=round(100 * len(w) / len(t), 1),
                pf=round(gp / gl, 2) if gl else 999.0,
                avgR=round(t.r.mean(), 3), net=round(t.net.sum(), 0), totR=round(t.r.sum(), 1))


def report(t, cfg, split, nsyms, missing):
    print("=" * 78)
    print(f" ANTICIPATORY VWAP PULLBACK — NIFTY 50 ({nsyms} symbols)  split={split}")
    print(f" rvol>{cfg['rvol_thresh']}  stop={cfg['atr_stop_mult']}ATR  tp={cfg['atr_tp_mult']}ATR"
          f"  friction={cfg['friction_bps']}bps/side  risk=Rs{int(cfg['risk_rs'])}")
    print("=" * 78)
    hdr = f" {'segment':<8}{'trades':>7}{'win%':>7}{'PF':>7}{'avgR':>8}{'netP&L':>13}{'totR':>9}"
    print(hdr)
    for label, sub in (("ALL", t), ("LONG", t[t.dir == "LONG"]), ("SHORT", t[t.dir == "SHORT"])):
        s = _stats(sub)
        print(f" {label:<8}{s['trades']:>7}{s['win']:>7}{s['pf']:>7}{s['avgR']:>8}"
              f"{int(s['net']):>13,}{s['totR']:>9}")
    if not t.empty:
        print("-" * 78)
        by = t.groupby("reason").agg(n=("net", "size"), net=("net", "sum"))
        for r, row in by.iterrows():
            print(f"   exit={r:<10} n={int(row['n']):>5}  net Rs{int(row['net']):>10,}")
    if missing:
        print(f" (missing from cache: {len(missing)} -> {missing[:6]}{'...' if len(missing)>6 else ''})")
    print("=" * 78)
    return _stats(t)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", default="full", choices=list(SPLITS))
    ap.add_argument("--rvol", type=float)
    ap.add_argument("--stop", type=float)
    ap.add_argument("--tp", type=float)
    ap.add_argument("--side", default=None)
    ap.add_argument("--limit", type=int, default=None)
    a = ap.parse_args()

    cfg = dict(CONFIG)
    if a.rvol is not None: cfg["rvol_thresh"] = a.rvol
    if a.stop is not None: cfg["atr_stop_mult"] = a.stop
    if a.tp is not None: cfg["atr_tp_mult"] = a.tp
    if a.side: cfg["side"] = a.side

    d0, d1 = SPLITS[a.split]
    data, missing = load_nifty50(d0, d1, cfg, limit=a.limit)
    all_t = []
    for s, df in data.items():
        all_t.extend(run_symbol(s, df, cfg))
    t = pd.DataFrame(all_t)
    report(t, cfg, a.split, len(data), missing)


if __name__ == "__main__":
    main()
