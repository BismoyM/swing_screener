"""
stockfi_backtest.py — Backtest the Stock.fi 5-min intraday momentum strategy on
~6 months of NIFTF 500 data (long + short), using cached Angel One 5-min bars.

Codified rules (each discretionary condition made concrete + no-lookahead):
  Market filter (NIFTY 50 spot, per 5m bar):
      BUY bias : NIFTY close > NIFTY session-VWAP AND NIFTY EMA9 > EMA21
      SELL bias: NIFTY close < NIFTY session-VWAP AND NIFTY EMA9 < EMA21
      else     : no-trade (choppy) — longs need BUY bias, shorts need SELL bias
  Stock setup (long; short mirrors):
      price > session-VWAP, EMA9 > EMA21, RSI14 in 55-70,
      close breaks the most recent confirmed intraday swing high (pivot, k=3),
      breakout candle volume >= 1.5x 20-bar avg  -> "break pending retest"
      then within 12 bars: price pulls back to within 0.3% of the broken level,
      holds above it, and a bullish confirmation candle closes back above it -> ENTRY
  Risk: stop beyond recent swing low (6-bar), T1 = 1.5R (book half + SL->breakeven),
        T2 = 2.0R. Same-bar stop+target -> assume stop first (pessimistic).
  Window: entries 09:20-14:30 IST; force square-off 15:15 IST.
  Sizing: fixed 1% risk (Rs 2,000) per trade, value capped at capital; real
        intraday charges via intraday_paper_engine.calculate_intraday_charges.

NOTE: the sector "leading/lagging" filter is omitted (no historical heat-map feed).

Output: trades.csv, summary.json, and a printed report.
"""
import os, sys, json, glob, math
from datetime import time as dtime

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
sys.path.insert(0, _ROOT)

import numpy as np
import pandas as pd
from intraday_paper_engine import calculate_intraday_charges

CACHE_DIR = os.path.join(_HERE, "cache_5m")

# ── Parameters ────────────────────────────────────────────────────────────────
EMA_FAST, EMA_SLOW   = 9, 21
RSI_PERIOD           = 14
RSI_LONG             = (55, 70)
RSI_SHORT            = (30, 45)
VOL_LOOKBACK         = 20
VOL_MULT             = 1.5
BREAK_LOOKBACK       = 20         # structure = break of the prior 20-bar (~100min) high/low
MAX_TRADES_SYM_DAY   = 2          # selectivity: at most N setups per symbol per day
COOLDOWN_BARS        = 3          # bars to wait after a setup resolves before re-arming
RETEST_MAX_BARS      = 12         # retest must occur within N bars of the break
RETEST_TOL           = 0.003      # pullback within 0.3% of the broken level
STOP_LOOKBACK        = 6          # swing stop = extreme of last N bars
T1_RR, T2_RR         = 1.5, 2.0
RISK_PER_TRADE       = 2_000.0    # 1% of a Rs 2,00,000 intraday pool
CAPITAL              = 200_000.0
MAX_POS_VALUE        = 5 * CAPITAL  # intraday MIS ~5x leverage cap on notional/trade
ENTRY_START          = dtime(9, 20)
ENTRY_END            = dtime(14, 30)
SQUAREOFF            = dtime(15, 15)
IST                  = "Asia/Kolkata"
MAX_CONCURRENT       = 8          # for the capital-constrained equity simulation


def _rsi(close: pd.Series, period: int = RSI_PERIOD) -> pd.Series:
    delta = close.diff()
    gain  = delta.clip(lower=0)
    loss  = (-delta).clip(lower=0)
    ag = gain.ewm(com=period - 1, adjust=False).mean()
    al = loss.ewm(com=period - 1, adjust=False).mean()
    rs = ag / al.replace(0, np.nan)
    return 100 - (100 / (1 + rs))


def _prep(df: pd.DataFrame) -> pd.DataFrame:
    """Add IST time, per-session VWAP, continuous EMA9/21 & RSI14, vol avg, pivots."""
    df = df.copy()
    idx_ist = df.index.tz_convert(IST)
    df["date"] = idx_ist.date
    df["t"]    = idx_ist.time
    # keep only regular session bars
    df = df[(df["t"] >= dtime(9, 15)) & (df["t"] <= dtime(15, 30))]
    if df.empty:
        return df
    # session VWAP (reset daily)
    tp = (df["High"] + df["Low"] + df["Close"]) / 3.0
    pv = tp * df["Volume"]
    grp = df.groupby("date", sort=False)
    df["vwap"] = pv.groupby(df["date"]).cumsum() / df["Volume"].groupby(df["date"]).cumsum().replace(0, np.nan)
    # continuous EMAs / RSI (chart-accurate)
    df["ema_f"] = df["Close"].ewm(span=EMA_FAST, adjust=False).mean()
    df["ema_s"] = df["Close"].ewm(span=EMA_SLOW, adjust=False).mean()
    df["rsi"]   = _rsi(df["Close"])
    df["vol_avg"] = df["Volume"].rolling(VOL_LOOKBACK).mean()
    return df


def _nifty_bias() -> pd.Series:
    p = os.path.join(CACHE_DIR, "__NIFTY50__.pkl")
    if not os.path.exists(p):
        raise SystemExit("NIFTY index cache missing — run fetch_5m.py first")
    df = _prep(pd.read_pickle(p))
    # Angel index candles carry NO volume, so the volume-VWAP is undefined.
    # Substitute a session TWAP (cumulative mean of typical price, reset daily)
    # as the "NIFTY vs its intraday average" anchor — same intent as VWAP.
    tp = (df["High"] + df["Low"] + df["Close"]) / 3.0
    anchor = tp.groupby(df["date"]).cumsum() / tp.groupby(df["date"]).cumcount().add(1)
    bias = pd.Series(0, index=df.index, dtype=int)
    bias[(df["Close"] > anchor) & (df["ema_f"] > df["ema_s"])] = 1
    bias[(df["Close"] < anchor) & (df["ema_f"] < df["ema_s"])] = -1
    return bias.sort_index()


def _simulate_trade(day_df, entry_i, direction, entry, stop):
    """Walk forward within the day; return (exit_price_blend, exit_reason, shares, r_mult, net)."""
    risk_ps = abs(entry - stop)
    if risk_ps <= 0:
        return None
    shares = int(min(RISK_PER_TRADE / risk_ps, MAX_POS_VALUE / entry))
    if shares < 2:
        return None
    half = shares // 2
    rem  = shares - half
    if direction == 1:
        t1 = entry + T1_RR * risk_ps
        t2 = entry + T2_RR * risk_ps
    else:
        t1 = entry - T1_RR * risk_ps
        t2 = entry - T2_RR * risk_ps

    cur_stop = stop
    t1_done = False
    booked = []   # (shares, exit_price)
    exit_reason = "squareoff_eod"
    bars = day_df.iloc[entry_i + 1:]
    for _, b in bars.iterrows():
        if b["t"] >= SQUAREOFF:
            break
        hi, lo, edt = b["High"], b["Low"], b["datetime"]
        if direction == 1:
            # pessimistic: stop before target within the same bar
            if lo <= cur_stop:
                booked.append((rem if t1_done else shares, cur_stop))
                exit_reason = "be_stop" if t1_done else "stop_hit"
                return _finalize(direction, entry, booked, half, t1_done, exit_reason, shares, risk_ps, edt)
            if not t1_done and hi >= t1:
                booked.append((half, t1)); t1_done = True; cur_stop = entry
                if hi >= t2:  # same bar can also reach T2
                    booked.append((rem, t2))
                    return _finalize(direction, entry, booked, half, t1_done, "target_t2", shares, risk_ps, edt)
                continue
            if t1_done and hi >= t2:
                booked.append((rem, t2))
                return _finalize(direction, entry, booked, half, t1_done, "target_t2", shares, risk_ps, edt)
        else:
            if hi >= cur_stop:
                booked.append((rem if t1_done else shares, cur_stop))
                exit_reason = "be_stop" if t1_done else "stop_hit"
                return _finalize(direction, entry, booked, half, t1_done, exit_reason, shares, risk_ps, edt)
            if not t1_done and lo <= t1:
                booked.append((half, t1)); t1_done = True; cur_stop = entry
                if lo <= t2:
                    booked.append((rem, t2))
                    return _finalize(direction, entry, booked, half, t1_done, "target_t2", shares, risk_ps, edt)
                continue
            if t1_done and lo <= t2:
                booked.append((rem, t2))
                return _finalize(direction, entry, booked, half, t1_done, "target_t2", shares, risk_ps, edt)
    # square-off remainder at last available bar close (<= SQUAREOFF or day end)
    so = day_df[day_df["t"] >= SQUAREOFF]
    so_row = so.iloc[0] if not so.empty else day_df.iloc[-1]
    booked.append((rem if t1_done else shares, so_row["Close"]))
    return _finalize(direction, entry, booked, half, t1_done, exit_reason, shares, risk_ps, so_row["datetime"])


def _finalize(direction, entry, booked, half, t1_done, reason, shares, risk_ps, exit_dt):
    gross = 0.0
    tot_exit_val = 0.0
    for sh, px in booked:
        gross += (px - entry) * sh * direction
        tot_exit_val += px * sh
    avg_exit = tot_exit_val / shares if shares else entry
    charges = calculate_intraday_charges(entry, avg_exit, shares)["total"]
    net = gross - charges
    actual_risk = shares * risk_ps          # true rupee risk (value-cap may shrink it)
    r_mult = net / actual_risk if actual_risk else 0.0
    return {"shares": shares, "risk_rs": round(actual_risk, 0), "avg_exit": round(avg_exit, 2),
            "gross": round(gross, 2), "charges": round(charges, 2), "net": round(net, 2),
            "r": round(r_mult, 3), "reason": reason, "exit_dt": exit_dt}


def backtest_symbol(sym, df, bias):
    trades = []
    df = _prep(df)
    if df.empty:
        return trades
    for day, day_df in df.groupby("date", sort=True):
        day_df = day_df.reset_index()
        n = len(day_df)
        # rolling structure: prior BREAK_LOOKBACK-bar high/low (shift(1) = no lookahead)
        res_s = day_df["High"].rolling(BREAK_LOOKBACK, min_periods=3).max().shift(1)
        sup_s = day_df["Low"].rolling(BREAK_LOOKBACK, min_periods=3).min().shift(1)
        state = None      # None | ("L"/"S", level, since_i)
        cooldown_until = -1
        n_trades = 0
        i = 0
        while i < n:
            if n_trades >= MAX_TRADES_SYM_DAY:
                break
            b = day_df.iloc[i]
            tm = b["t"]
            if (pd.isna(b["rsi"]) or pd.isna(b["vol_avg"]) or pd.isna(b["vwap"])
                    or i <= cooldown_until):
                i += 1; continue
            res = res_s.iloc[i]; sup = sup_s.iloc[i]
            mkt = bias.asof(b["datetime"]) if pd.notna(b["datetime"]) else 0
            vol_ok = b["Volume"] >= VOL_MULT * b["vol_avg"]

            if state is None:
                if tm < ENTRY_START or tm > ENTRY_END:
                    i += 1; continue
                # LONG break of prior 20-bar high
                if (mkt == 1 and pd.notna(res) and b["Close"] > res and vol_ok
                        and b["Close"] > b["vwap"] and b["ema_f"] > b["ema_s"]
                        and RSI_LONG[0] <= b["rsi"] <= RSI_LONG[1]):
                    state = ("L", res, i)
                # SHORT break of prior 20-bar low
                elif (mkt == -1 and pd.notna(sup) and b["Close"] < sup and vol_ok
                        and b["Close"] < b["vwap"] and b["ema_f"] < b["ema_s"]
                        and RSI_SHORT[0] <= b["rsi"] <= RSI_SHORT[1]):
                    state = ("S", sup, i)
            else:
                side, level, since = state
                if i - since > RETEST_MAX_BARS or tm > ENTRY_END:
                    state = None; cooldown_until = i + COOLDOWN_BARS
                elif side == "L":
                    # retest: dip near broken level, hold above, bullish confirm close
                    if b["Low"] <= level * (1 + RETEST_TOL) and b["Close"] > level and b["Close"] > b["Open"]:
                        entry = b["Close"]
                        swing_low = day_df.iloc[max(0, i - STOP_LOOKBACK):i + 1]["Low"].min()
                        stop = min(swing_low, level) * (1 - 0.0005)
                        if stop < entry:
                            rt = _simulate_trade(day_df, i, 1, entry, round(stop, 2))
                            if rt:
                                rt.update({"symbol": sym, "date": str(day), "dir": "LONG",
                                           "entry_time": str(tm), "entry": round(entry, 2),
                                           "stop": round(stop, 2)})
                                trades.append(rt); n_trades += 1
                                # no overlapping same-symbol position: jump past the exit
                                while i < n and day_df.iloc[i]["datetime"] < rt["exit_dt"]:
                                    i += 1
                        state = None; cooldown_until = i + COOLDOWN_BARS
                else:
                    if b["High"] >= level * (1 - RETEST_TOL) and b["Close"] < level and b["Close"] < b["Open"]:
                        entry = b["Close"]
                        swing_high = day_df.iloc[max(0, i - STOP_LOOKBACK):i + 1]["High"].max()
                        stop = max(swing_high, level) * (1 + 0.0005)
                        if stop > entry:
                            rt = _simulate_trade(day_df, i, -1, entry, round(stop, 2))
                            if rt:
                                rt.update({"symbol": sym, "date": str(day), "dir": "SHORT",
                                           "entry_time": str(tm), "entry": round(entry, 2),
                                           "stop": round(stop, 2)})
                                trades.append(rt); n_trades += 1
                                while i < n and day_df.iloc[i]["datetime"] < rt["exit_dt"]:
                                    i += 1
                        state = None; cooldown_until = i + COOLDOWN_BARS
            i += 1
    return trades


def main():
    bias = _nifty_bias()
    files = [f for f in glob.glob(os.path.join(CACHE_DIR, "*.pkl"))
             if not f.endswith("__NIFTY50__.pkl")]
    all_trades = []
    for j, f in enumerate(sorted(files), 1):
        sym = os.path.basename(f)[:-4]
        try:
            df = pd.read_pickle(f)
            all_trades.extend(backtest_symbol(sym, df, bias))
        except Exception as e:
            print(f"  ! {sym}: {e}")
        if j % 50 == 0:
            print(f"  ...{j}/{len(files)} symbols, {len(all_trades)} trades so far", flush=True)

    if not all_trades:
        print("No trades generated."); return
    t = pd.DataFrame(all_trades)
    t["entry_dt"] = pd.to_datetime(t["date"] + " " + t["entry_time"])
    # exit_dt is UTC tz-aware -> convert to naive IST to match entry_dt
    t["exit_dt"] = pd.to_datetime(t["exit_dt"], utc=True).dt.tz_convert(IST).dt.tz_localize(None)
    t = t.sort_values("entry_dt").reset_index(drop=True)
    t.to_csv(os.path.join(_HERE, "trades.csv"), index=False)
    report(t)


def _dd(equity):
    peak = -1e18; mdd = 0.0
    for v in equity:
        peak = max(peak, v); mdd = min(mdd, v - peak)
    return mdd


def report(t: pd.DataFrame):
    def stats(df):
        n = len(df); wins = df[df.net > 0]; losses = df[df.net <= 0]
        gp = wins.net.sum(); gl = -losses.net.sum()
        return {
            "trades": n,
            "net": round(df.net.sum(), 0),
            "win_rate": round(100 * len(wins) / n, 1) if n else 0,
            "avg_win": round(wins.net.mean(), 0) if len(wins) else 0,
            "avg_loss": round(losses.net.mean(), 0) if len(losses) else 0,
            "profit_factor": round(gp / gl, 2) if gl else float("inf"),
            "avg_R": round(df.r.mean(), 3),
            "expectancy_rs": round(df.net.mean(), 0),
        }

    overall = stats(t)
    longs = stats(t[t.dir == "LONG"]); shorts = stats(t[t.dir == "SHORT"])
    by_reason = t.groupby("reason").agg(n=("net", "size"), net=("net", "sum")).round(0).sort_values("net")
    t["month"] = t.entry_dt.dt.to_period("M").astype(str)
    by_month = t.groupby("month").agg(n=("net", "size"), net=("net", "sum")).round(0)
    days = t.date.nunique()
    tpd = len(t) / days if days else 0

    # capital-constrained equity sim: true concurrency — take a signal only if
    # fewer than MAX_CONCURRENT positions are open at its entry time; a slot frees
    # when a held position exits (using real exit timestamps). First-come per bar.
    open_exits = []          # exit datetimes of currently-held positions
    cap_taken = []           # net P&L of trades actually taken
    for _, r in t.sort_values("entry_dt").iterrows():
        now = r["entry_dt"]
        open_exits = [x for x in open_exits if x > now]   # release finished slots
        if len(open_exits) < MAX_CONCURRENT:
            cap_taken.append(r["net"])
            open_exits.append(r["exit_dt"])
    cap_net = sum(cap_taken)
    cap_equity = np.cumsum(cap_taken)
    cap_mdd = _dd(cap_equity)
    equity = np.cumsum(t.net.values)
    mdd = _dd(equity)

    print("\n" + "=" * 70)
    print(" STOCK.FI 5-MIN INTRADAY BACKTEST — NIFTY 500, long+short")
    print(" Period: 2026-03-18 → 2026-09-18  (~6 months)")
    print("=" * 70)
    def prow(label, s):
        print(f" {label:<10} {s['trades']:>6}  net Rs{int(s['net']):>10,}  "
              f"win {s['win_rate']:>5}%  PF {s['profit_factor']:>5}  "
              f"avgR {s['avg_R']:>6}  exp Rs{int(s['expectancy_rs']):>6}")
    print(f" {'segment':<10} {'trades':>6}  {'net':>13}  {'winrate':>9}  {'PF':>8}  {'avgR':>10}  {'exp/trade':>9}")
    prow("ALL", overall); prow("LONG", longs); prow("SHORT", shorts)
    print("-" * 70)
    total_R = t.r.sum()
    print(f" Trading days: {days}   avg trades/day: {tpd:.1f}   "
          f"max DD (all-signals): Rs{int(mdd):,}")
    print(f" EDGE (sizing-free): total {total_R:+.1f}R over {len(t)} trades  "
          f"=> ~Rs{int(total_R*RISK_PER_TRADE):,} at flat Rs{int(RISK_PER_TRADE):,}/trade")
    print(f" Fixed risk/trade: Rs{int(RISK_PER_TRADE):,}  |  capital base: Rs{int(CAPITAL):,}")
    print(f" Capital-capped ({MAX_CONCURRENT} concurrent): "
          f"net Rs{int(cap_net):,}  on {len(cap_taken)} trades  "
          f"({round(100*cap_net/CAPITAL,1)}% of pool)  maxDD Rs{int(cap_mdd):,}")
    print("\n Exit-reason breakdown:")
    for reason, row in by_reason.iterrows():
        print(f"   {reason:<14} n={int(row['n']):>5}  net Rs{int(row['net']):>10,}")
    print("\n Monthly (all signals):")
    for m, row in by_month.iterrows():
        print(f"   {m}   n={int(row['n']):>5}  net Rs{int(row['net']):>10,}")
    # entry hour-of-day (IST) — current live system's known weak spot is ~2pm
    t["hr"] = t.entry_dt.dt.hour
    by_hr = t.groupby("hr").agg(n=("net", "size"), net=("net", "sum"),
                                win=("net", lambda s: round(100*(s > 0).mean(), 1)))
    print("\n Entry hour (IST):")
    for hr, row in by_hr.iterrows():
        print(f"   {hr:02d}:xx  n={int(row['n']):>5}  net Rs{int(row['net']):>10,}  win {row['win']}%")
    # symbol extremes
    sym_net = t.groupby("symbol").net.sum().sort_values()
    print("\n Worst 5 symbols:", {k: int(v) for k, v in sym_net.head(5).items()})
    print(" Best  5 symbols:", {k: int(v) for k, v in sym_net.tail(5).items()})
    # R-multiple shape
    print(f"\n R-multiples: big wins (>=+1.5R) {int((t.r>=1.5).sum())}  "
          f"| small +ve {int(((t.r>0)&(t.r<1.5)).sum())}  "
          f"| full losers (<=-0.9R) {int((t.r<=-0.9).sum())}  "
          f"| scratch {int(((t.r>-0.9)&(t.r<=0)).sum())}")
    print("=" * 70)

    summary = {"overall": overall, "long": longs, "short": shorts,
               "trading_days": int(days), "avg_trades_per_day": round(tpd, 2),
               "max_drawdown_all": round(float(mdd), 0),
               "capital_capped_net": round(float(cap_net), 0),
               "capital_capped_trades": int(len(cap_taken)),
               "capital_capped_maxdd": round(float(cap_mdd), 0),
               "by_reason": {k: int(v) for k, v in by_reason["net"].items()},
               "by_month": {k: int(v) for k, v in by_month["net"].items()}}
    json.dump(summary, open(os.path.join(_HERE, "summary.json"), "w"), indent=2)


if __name__ == "__main__":
    main()
