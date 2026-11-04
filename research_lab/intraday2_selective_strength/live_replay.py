"""
live_replay.py -- does the LIVE code (intraday_v2.py) pick the same trades as the research?

Replays every day through the live module's own functions (turnover_universe, last_close_before,
rvol_base, day_features, select, atr_pct on today's bars only -- as live, where today's bars come
from one Yahoo "1d" call -- and stop_for), enters at the 10:30 bar open with Rs1.98L split over the
picks, and simulates exactly like sel_core.sim_trade (stop on every bar's low from the entry bar,
fill min(stop, open); else the 15:10 bar close). Compares with the locked config's trade lists:
  IS    trades_IS_t1030_rs4_rv3_k2_atr3_up.csv     (Angel cache, 2026-03-18..09-17)
  FRESH trades_FRESH_t1030_rs4_rv3_k2_atr3_up.csv  (Yahoo, 2026-09-21..11-02)

  HOME=/root/Bismoy_new/bismoy ../../venv/bin/python3 live_replay.py
"""
import os
import sys
from datetime import datetime, time, timedelta

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = "/root/Bismoy_new/bismoy/swing_screener"
sys.path.insert(0, REPO)
import intraday_v2 as v2                                       # noqa: E402
from intraday_paper_engine import calculate_intraday_charges   # noqa: E402

NOTIONAL = 198_000.0
ENTRY_BAR, LAST_BAR = time(10, 30), time(15, 10)
SLIP = 0.0003
YAHOO = os.path.join(REPO, "research_lab", "intraday_early_strength", "fresh_oos", "yahoo_5m.pkl")


def load_angel():
    cache = os.path.join(REPO, "backtest_stockfi", "cache_5m")
    out = {}
    for s in v2.nifty500_symbols() + ["__NIFTY50__"]:
        p = os.path.join(cache, s + ".pkl")
        if os.path.exists(p):
            df = pd.read_pickle(p).copy()
            df.index = df.index.tz_convert("Asia/Kolkata").tz_localize(None)
            out["__NIFTY__" if s == "__NIFTY50__" else s] = df.sort_index()
    return out


def window(df, lo, hi):
    """Rows with lo <= index < hi (index sorted)."""
    i, j = df.index.searchsorted(lo), df.index.searchsorted(hi)
    return df.iloc[i:j]


def sim(df_day, entry, stop, shares):
    exit_raw, reason, last_close = None, None, None
    for ts, b in df_day[(df_day.index.time >= ENTRY_BAR) & (df_day.index.time <= LAST_BAR)].iterrows():
        if b["Low"] <= stop:
            exit_raw, reason = min(stop, b["Open"]), "stop"
            break
        last_close = float(b["Close"])
    if exit_raw is None:
        if last_close is None:
            return None
        exit_raw, reason = last_close, "eod"
    ef, xf = entry * (1 + SLIP), exit_raw * (1 - SLIP)
    net = shares * (xf - ef) - calculate_intraday_charges(ef, xf, shares)["total"]
    return exit_raw, reason, net


def replay(data, start, end):
    nifty = data["__NIFTY__"]
    stocks = {k: v for k, v in data.items() if k != "__NIFTY__"}
    ndays = sorted(set(nifty.index.normalize()))
    rows, gate_days = [], 0
    for day in [d for d in ndays if pd.Timestamp(start) <= d <= pd.Timestamp(end)]:
        hist = {s: window(df, day - timedelta(days=30), day) for s, df in stocks.items()}
        hist = {s: df for s, df in hist.items() if not df.empty}
        uni = v2.turnover_universe(hist, day)
        sessions = [d for d in ndays if d < day][-v2.RVOL_LOOKBACK:]
        base = v2.rvol_base({s: hist[s] for s in uni}, sessions)
        prev_close = {s: v2.last_close_before(hist[s], day) for s in uni}
        n_hist = window(nifty, day - timedelta(days=30), day)
        n_today = window(nifty, day, day + timedelta(days=1))
        nf = v2.day_features(n_today, day, v2.last_close_before(n_hist, day), None)
        if nf is None:
            continue
        today = {s: window(stocks[s], day, day + timedelta(days=1)) for s in uni}
        feats = {s: v2.day_features(today[s], day, prev_close.get(s), base.get(s)) for s in uni}
        qual = v2.select(feats, nf["ret"])
        if not (nf["ret"] > 0):
            continue
        gate_days += 1
        picks = qual[:v2.TOP_K]
        dec_time = datetime.combine(day.date(), v2.DECISION_WINDOW[0])
        for p in picks:
            s = p["symbol"]
            ent = today[s][today[s].index.time == ENTRY_BAR]
            if ent.empty:
                continue
            entry = float(ent["Open"].iloc[0])
            shares = int((NOTIONAL / len(picks)) // entry)
            a = v2.atr_pct(today[s], dec_time)
            if shares < 1 or a is None or a <= 0:
                continue
            stop = v2.stop_for(entry, a)
            r = sim(today[s], entry, stop, shares)
            if r:
                rows.append(dict(date=day.date().isoformat(), sym=s, entry=round(entry, 2),
                                 exit=round(r[0], 2), reason=r[1], shares=shares, stop0=stop,
                                 net=r[2], rel=round(p["rs"], 4), rvol=round(p["rvol"], 2)))
    return pd.DataFrame(rows), gate_days


def compare(tag, mine, ref_path):
    ref = pd.read_csv(os.path.join(HERE, ref_path))
    a = set(zip(mine.date, mine.sym)) if len(mine) else set()
    b = set(zip(ref.date, ref.sym))
    print(f"{tag}: live n={len(mine)} net={mine.net.sum() if len(mine) else 0:,.0f} | "
          f"research n={len(ref)} net={ref['net_0.0003'].sum():,.0f} | same picks {len(a & b)}")
    if a - b:
        print(f"  only live    : {sorted(a - b)}")
    if b - a:
        print(f"  only research: {sorted(b - a)}")
    both = mine.merge(ref, on=["date", "sym"], suffixes=("", "_ref")) if len(mine) else pd.DataFrame()
    if len(both):
        d = both[(both.entry - both.entry_ref).abs().gt(0.01) | (both.stop0 - both.stop0_ref).abs().gt(0.01)
                 | (both.net - both["net_0.0003"]).abs().gt(1.0)]
        print(f"  common trades with a different entry/stop/net: {len(d)}")
        if len(d):
            print(d[["date", "sym", "entry", "entry_ref", "stop0", "stop0_ref", "net", "net_0.0003"]].to_string())
    mine.to_csv(os.path.join(HERE, f"live_replay_{tag}.csv"), index=False)


def main():
    t0 = datetime.now()
    angel = load_angel()
    mine, g = replay(angel, "2026-03-18", "2026-09-17")
    compare("IS", mine, "trades_IS_t1030_rs4_rv3_k2_atr3_up.csv")
    print(f"  gate-open days {g}; {datetime.now() - t0}")
    yahoo = pd.read_pickle(YAHOO)
    mine, g = replay(yahoo, "2026-09-21", "2026-11-02")
    compare("FRESH", mine, "trades_FRESH_t1030_rs4_rv3_k2_atr3_up.csv")
    print(f"  gate-open days {g}; {datetime.now() - t0}")


if __name__ == "__main__":
    main()
