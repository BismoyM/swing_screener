"""
vwap_pullback_htf.py — "Higher-Timeframe VWAP Pullback" on NIFTY 50, sweeping
15-min / 30-min / 60-min bars resampled from the cached 5-min data.

Same entry as vwap_pullback_lab.py (EMA9>EMA21, RVOL>thresh, dip-to-VWAP-and-hold,
enter at close; ATR stop 1.5x, target 3.0x = 1:2 RR) but recomputed per timeframe.
Hypothesis under test: a larger ATR on a higher TF => fewer shares for the same
Rs500 risk => smaller notional => the 0.12% round-trip friction eats a smaller
fraction of R.  We print a side-by-side Markdown table so the TFs are comparable.

Reuses the trade simulator, stats and config from vwap_pullback_lab; only the bar
construction + indicators are redone on the resampled frame.

  python vwap_pullback_htf.py [--split is|oos|full] [--rvol 1.5]
"""
import os, sys, argparse
from datetime import time as dtime

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _HERE)

import numpy as np
import pandas as pd

from stockfi_backtest import CACHE_DIR, IST
from vwap_pullback_lab import _simulate, run_symbol, _stats, NIFTY50_CSV, SPLITS

TIMEFRAMES = [15, 30, 60]

HTF_CONFIG = dict(
    side="both",
    rvol_thresh=1.5,
    atr_period=14,
    atr_stop_mult=1.5,
    atr_tp_mult=3.0,
    be_r=1.0,
    windows=[((9, 15), (14, 45))],     # whole day (minus room before 15:15 square-off)
    rvol_lookback=10,
    risk_rs=500.0,
    friction_bps=6.0,                  # 0.06%/side => 0.12% round trip
    max_trades_day=3,
    cooldown=1,
)

_AGG = {"Open": "first", "High": "max", "Low": "min", "Close": "last", "Volume": "sum"}


def build_tf(ist_df, minutes):
    """Resample intraday 5-min bars (IST-indexed) into `minutes` bars per session
    and compute VWAP, EMA9/21, ATR14, time-of-day RVOL on that timeframe."""
    freq = f"{minutes}min"
    parts = []
    for _, g in ist_df.groupby(ist_df.index.date):
        r = (g.resample(freq, origin=g.index[0], label="left", closed="left")
               .agg(_AGG).dropna(subset=["Open"]))
        parts.append(r)
    if not parts:
        return pd.DataFrame()
    df = pd.concat(parts)
    df.index.name = "datetime"
    df["date"] = df.index.date
    df["t"] = df.index.time
    tp = (df["High"] + df["Low"] + df["Close"]) / 3.0
    pv = tp * df["Volume"]
    df["vwap"] = (pv.groupby(df["date"]).cumsum()
                  / df["Volume"].groupby(df["date"]).cumsum().replace(0, np.nan))
    df["ema_f"] = df["Close"].ewm(span=9, adjust=False).mean()
    df["ema_s"] = df["Close"].ewm(span=21, adjust=False).mean()
    pc = df.groupby("date")["Close"].shift(1)
    tr = np.maximum(df["High"] - df["Low"],
                    np.maximum((df["High"] - pc).abs(), (df["Low"] - pc).abs())).fillna(df["High"] - df["Low"])
    df["atr"] = tr.ewm(alpha=1.0 / 14, adjust=False).mean()
    base = (df.groupby("t")["Volume"]
              .transform(lambda s: s.shift(1).rolling(10, min_periods=3).mean()))
    df["rvol"] = df["Volume"] / base.replace(0, np.nan)
    return df


def load_raw_ist(date_from, date_to):
    syms = pd.read_csv(NIFTY50_CSV)["Symbol"].astype(str).str.strip().tolist()
    d0 = pd.Timestamp(date_from).date(); d1 = pd.Timestamp(date_to).date()
    out = {}
    for s in syms:
        p = os.path.join(CACHE_DIR, f"{s}.pkl")
        if not os.path.exists(p):
            continue
        raw = pd.read_pickle(p)
        ist = raw.tz_convert(IST)
        ist = ist[(ist.index.time >= dtime(9, 15)) & (ist.index.time <= dtime(15, 30))]
        ist = ist.tz_localize(None)                       # naive IST, ordering only
        ist = ist[(pd.Series(ist.index.date, index=ist.index) >= d0)
                  & (pd.Series(ist.index.date, index=ist.index) < d1)]
        if not ist.empty:
            out[s] = ist
    return out


def run_tf(raw, minutes, cfg):
    trades = []
    for s, ist_df in raw.items():
        df = build_tf(ist_df, minutes)
        if df.empty:
            continue
        trades.extend(run_symbol(s, df, cfg))
    return pd.DataFrame(trades)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", default="full", choices=list(SPLITS))
    ap.add_argument("--rvol", type=float)
    a = ap.parse_args()
    cfg = dict(HTF_CONFIG)
    if a.rvol is not None:
        cfg["rvol_thresh"] = a.rvol

    d0, d1 = SPLITS[a.split]
    raw = load_raw_ist(d0, d1)
    print(f"loaded {len(raw)} NIFTY 50 symbols  split={a.split}  "
          f"rvol>{cfg['rvol_thresh']}  friction={cfg['friction_bps']}bps/side\n")

    rows = []
    for tf in TIMEFRAMES:
        t = run_tf(raw, tf, cfg)
        s = _stats(t)
        rows.append((tf, s))

    # comparative Markdown table
    print(f"| Timeframe | Total Trades | Win Rate (%) | Profit Factor | Average R | Net P&L (Rs) |")
    print(f"|---|---|---|---|---|---|")
    for tf, s in rows:
        print(f"| {tf}m | {s['trades']} | {s['win']} | {s['pf']} | {s['avgR']} | {int(s['net']):,} |")
    print()
    for tf, s in rows:
        verdict = "PROFITABLE" if s["net"] > 0 else "loss"
        print(f"  {tf}m: {verdict}  (totR {s['totR']})")


if __name__ == "__main__":
    main()
