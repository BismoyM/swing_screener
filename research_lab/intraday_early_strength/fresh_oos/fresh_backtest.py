"""
fresh_backtest.py -- backtest the LIVE early-strength rules (intraday_v2.py, no-trail config)
on data the strategy has never seen.

Selection uses the live module's own functions (turnover_universe, rank_candidates, atr_pct,
stop_for); trade simulation mirrors early_strength_lab.sim_trade exactly: enter at the 10:15
bar open, shares = floor(66,000 / entry), stop checked on every bar from the entry bar (fill
at min(stop, bar open)), otherwise exit at the 15:10 bar close; costs = engine charges on
slipped fills (SLIP per side).

Data sources:
  angel : backtest_stockfi/cache_5m (2026-03-18 .. 2026-09-18) -- validation against the lab
  yahoo : one Yahoo bulk 5-min download (last ~60 days), cached in this folder as yahoo_5m.pkl

  HOME=/root/Bismoy_new/bismoy venv/bin/python3 fresh_backtest.py --source yahoo --start 2026-09-19
"""
import os
import sys
import math
import argparse
import warnings
from datetime import datetime, time, timedelta

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = "/root/Bismoy_new/bismoy/swing_screener"
sys.path.insert(0, REPO)
import intraday_v2 as v2                                       # noqa: E402
from intraday_paper_engine import calculate_intraday_charges   # noqa: E402

NOTIONAL = 66_000.0
TOP_K = 3                      # early strength's K (intraday_v2.TOP_K is now selective strength's 2)
DEC_BAR = time(10, 10)
ENTRY_BAR = time(10, 15)
LAST_BAR = time(15, 10)


def load_angel():
    cache = os.path.join(REPO, "backtest_stockfi", "cache_5m")
    out = {}
    for s in v2.nifty500_symbols() + ["__NIFTY50__"]:
        p = os.path.join(cache, s + ".pkl")
        if not os.path.exists(p):
            continue
        df = pd.read_pickle(p).copy()
        df.index = df.index.tz_convert("Asia/Kolkata").tz_localize(None)
        out["__NIFTY__" if s == "__NIFTY50__" else s] = df
    return out


def load_yahoo(refresh=False):
    path = os.path.join(HERE, "yahoo_5m.pkl")
    if os.path.exists(path) and not refresh:
        return pd.read_pickle(path)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        data = v2.yahoo_5m(v2.nifty500_symbols() + ["__NIFTY__"], period="60d")
    pd.to_pickle(data, path)
    return data


def session(df, day):
    d = df[df.index.normalize() == day]
    return d[(d.index.time >= time(9, 15)) & (d.index.time <= time(15, 25))]


def sim_trade(sym, df_day, stop, entry_raw, slip):
    shares = int(NOTIONAL // entry_raw)
    if shares < 1 or stop >= entry_raw:
        return None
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
    ef, xf = entry_raw * (1 + slip), exit_raw * (1 - slip)
    charges = calculate_intraday_charges(ef, xf, shares)["total"]
    return dict(sym=sym, entry=round(entry_raw, 2), exit=round(exit_raw, 2), shares=shares,
                stop0=round(stop, 2), reason=reason, gross=shares * (exit_raw - entry_raw),
                net=shares * (xf - ef) - charges)


def run(data, start, end, slips=(0.0003, 0.0006)):
    nifty = data["__NIFTY__"]
    stocks = {k: v for k, v in data.items() if k != "__NIFTY__"}
    days = sorted(d for d in set(nifty.index.normalize()) if pd.Timestamp(start) <= d <= pd.Timestamp(end))
    rows = []
    for day in days:
        uni = v2.turnover_universe(stocks, day)
        if not uni:
            continue
        nday = session(nifty, day)
        nprev = nifty[nifty.index.normalize() < day]
        dec = day + pd.Timedelta(hours=10, minutes=10)
        if dec not in nday.index or nprev.empty:
            continue
        quotes = {"__NIFTY__": {"ltp": float(nday.loc[dec, "Close"]), "open": float(nday["Open"].iloc[0]),
                                "prev_close": float(nprev["Close"].iloc[-1])}}
        today = {}
        for s in uni:
            df = stocks[s]
            sd = session(df, day)
            prev = df[df.index.normalize() < day]
            if dec not in sd.index or prev.empty:
                continue
            b = sd.loc[dec]
            quotes[s] = {"ltp": float(b["Close"]), "open": float(sd["Open"].iloc[0]),
                         "prev_close": float(prev["Close"].iloc[-1]),
                         "high": float(b["High"]), "low": float(b["Low"])}   # H==L==C -> frozen bar
            today[s] = sd
        picks = v2.rank_candidates(quotes)[:TOP_K]
        now = datetime.combine(day.date(), time(10, 15))
        for r in picks:
            s = r["symbol"]
            sd = today[s]
            ent = sd[sd.index.time == ENTRY_BAR]
            if ent.empty:
                continue
            entry_raw = float(ent["Open"].iloc[0])
            a = v2.atr_pct(stocks[s][stocks[s].index < now + timedelta(seconds=1)], now)
            if a is None or a <= 0:
                continue
            stop = v2.stop_for(entry_raw, a)
            for slip in slips:
                t = sim_trade(s, sd, stop, entry_raw, slip)
                if t:
                    rows.append({**t, "date": day.date().isoformat(), "slip": slip, "rel": r["score"]})
    return pd.DataFrame(rows)


def stats(t):
    if t.empty:
        return {"trades": 0}
    daily = t.groupby("date")["net"].sum()
    n = len(daily)
    tstat = daily.mean() / (daily.std(ddof=1) / math.sqrt(n)) if n > 1 and daily.std(ddof=1) > 0 else 0.0
    wins, losses = t.loc[t.net > 0, "net"].sum(), -t.loc[t.net < 0, "net"].sum()
    eq = daily.cumsum()
    return {"days": n, "trades": len(t), "win%": round(100 * (t.net > 0).mean(), 1),
            "pf": round(wins / losses, 2) if losses else float("inf"),
            "net": round(t.net.sum()), "gross": round(t.gross.sum()),
            "per_trade": round(t.net.mean(), 1), "per_day_t": round(tstat, 2),
            "maxdd": round(float((eq - eq.cummax()).min())),
            "net_ex_top3": round(t.net.sum() - t.net.nlargest(3).sum()),
            "stops": int((t.reason == "stop").sum())}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", choices=["angel", "yahoo"], required=True)
    ap.add_argument("--start", required=True)
    ap.add_argument("--end", default=None)
    ap.add_argument("--refresh", action="store_true")
    a = ap.parse_args()
    data = load_angel() if a.source == "angel" else load_yahoo(a.refresh)
    end = a.end or (datetime.now().date() - timedelta(days=1)).isoformat()   # never the live session
    t = run(data, a.start, end)
    tag = f"{a.source}_{a.start}_{end}"
    t.to_csv(os.path.join(HERE, f"trades_{tag}.csv"), index=False)
    print(f"source={a.source} {a.start}..{end}")
    for slip in sorted(t.slip.unique()) if not t.empty else []:
        print(f"  slippage {slip*100:.2f}%/side:", stats(t[t.slip == slip]))


if __name__ == "__main__":
    main()
