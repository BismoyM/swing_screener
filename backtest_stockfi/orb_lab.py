"""
orb_lab.py — Opening-Range Breakout (ORB) intraday backtest for NIFTY 500 5-min bars.

A genuinely DIFFERENT entry concept from the Stock.fi break->retest->confirm entry
(which was proven to have no edge after costs). ORB:
  * define the opening range (OR) = high/low of the first N bars of the session,
  * trade the BREAK of that range (long above OR-high, short below OR-low),
  * use deliberately LARGER targets (2-3R / trailing) so a winning move can clear the
    intraday cost drag that killed the 5-min scalps.

Reuses the exact data prep, NIFTY bias anchor, sizing (1% risk, MIS 5x cap), the real
intraday charge model and the trade simulator from stockfi_backtest / stockfi_lab, so
results are directly comparable and validated on the SAME cached data.

Honest validation: search on the first ~3 months (in-sample), verify survivors on the
last ~3 months (out-of-sample). Same CLI shape as stockfi_lab.

  python orb_lab.py --split is|oos|full --stride S [--indices 0,3 | --batch i/K] [--out f.json]
"""
import os, sys, json, argparse
from datetime import time as dtime, datetime, timedelta

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _HERE)

import numpy as np
import pandas as pd

from stockfi_backtest import (
    _nifty_bias, calculate_intraday_charges,
    CACHE_DIR, IST, SQUAREOFF, RISK_PER_TRADE, MAX_POS_VALUE,
)
from stockfi_lab import load_data, simulate, SPLITS


# ── ORB config ───────────────────────────────────────────────────────────────
DEFAULT = dict(
    side="both",
    or_bars=3,             # opening-range length in 5-min bars (3=15min, 6=30min)
    entry_end=(13, 30),    # last time a fresh breakout may be taken
    break_buffer=0.0005,   # close must clear the OR level by this fraction (0.05%)
    vol_mult=0.0,          # breakout-bar volume filter (0 = off)
    regime="off",          # 'off' | 'align' (require NIFTY bias == trade direction)
    min_or_pct=0.002,      # skip day if OR width/price < this (no range / illiquid)
    max_or_pct=0.03,       # skip day if OR width/price > this (already blown out)
    retest=False,          # True = wait for pullback to the broken OR edge, then confirm
    retest_tol=0.002, retest_max=8,
    # stop
    stop_mode="opp",       # 'opp' (opposite OR edge) | 'half' (OR midpoint) | 'frac'
    stop_frac=0.004,       # for stop_mode='frac': stop = entry*(1 -/+ stop_frac)
    # target / exit  (consumed by stockfi_lab.simulate)
    target_mode="r",
    t1_r=2.0, partial=False, t2_r=3.0, trail=False, trail_lb=3,
    max_hold=0,
    max_trades_day=2, cooldown=2,
)


def _cfg(**kw):
    c = dict(DEFAULT); c.update(kw); return c


def build_grid():
    g = []
    def add(name, **kw): g.append((name, _cfg(**kw)))

    # --- A: classic ORB, opposite-edge stop, fixed R targets --------------------
    add("orb15_opp_2r", or_bars=3, stop_mode="opp", t1_r=2.0)
    add("orb15_opp_3r", or_bars=3, stop_mode="opp", t1_r=3.0)
    add("orb30_opp_2r", or_bars=6, stop_mode="opp", t1_r=2.0)
    add("orb30_opp_3r", or_bars=6, stop_mode="opp", t1_r=3.0)

    # --- B: tighter half-range stop (better RR per breakout) ---------------------
    add("orb15_half_2r", or_bars=3, stop_mode="half", t1_r=2.0)
    add("orb15_half_3r", or_bars=3, stop_mode="half", t1_r=3.0)
    add("orb30_half_2r", or_bars=6, stop_mode="half", t1_r=2.0)

    # --- C: let winners run — book half at 1R, trail the rest --------------------
    add("orb15_opp_trail", or_bars=3, stop_mode="opp", t1_r=1.0, partial=True,
        trail=True, trail_lb=3)
    add("orb30_opp_trail", or_bars=6, stop_mode="opp", t1_r=1.0, partial=True,
        trail=True, trail_lb=4)
    add("orb15_half_trail", or_bars=3, stop_mode="half", t1_r=1.0, partial=True,
        trail=True, trail_lb=3)

    # --- D: quality filters (volume + NIFTY alignment) --------------------------
    add("orb15_opp_2r_vol", or_bars=3, stop_mode="opp", t1_r=2.0, vol_mult=1.5)
    add("orb15_opp_2r_align", or_bars=3, stop_mode="opp", t1_r=2.0, regime="align")
    add("orb30_half_trail_q", or_bars=6, stop_mode="half", t1_r=1.0, partial=True,
        trail=True, trail_lb=4, vol_mult=1.5, regime="align")

    # --- E: break + retest (avoid buying the exact spike) -----------------------
    add("orb15_retest_2r", or_bars=3, stop_mode="opp", t1_r=2.0, retest=True)
    return g


# ── ORB entry generator ──────────────────────────────────────────────────────
def run_symbol(sym, df, bias, cfg):
    trades = []
    te = dtime(*cfg["entry_end"])
    want_long = cfg["side"] in ("both", "long")
    want_short = cfg["side"] in ("both", "short")
    buf = cfg["break_buffer"]
    for day, day_df in df.groupby("date", sort=True):
        day_df = day_df.reset_index()
        n = len(day_df)
        if n < cfg["or_bars"] + 2:
            continue
        # opening range = first or_bars bars of the session
        orw = day_df.iloc[:cfg["or_bars"]]
        or_high = orw["High"].max()
        or_low = orw["Low"].min()
        or_ref = orw.iloc[0]["Open"]
        if or_ref <= 0:
            continue
        or_pct = (or_high - or_low) / or_ref
        if or_pct < cfg["min_or_pct"] or or_pct > cfg["max_or_pct"]:
            continue

        n_tr = 0
        done_side = set()          # don't re-enter the same side after it breaks
        armed = None               # for retest mode: (direction, level, since_i)
        cooldown = -1
        i = cfg["or_bars"]
        while i < n and n_tr < cfg["max_trades_day"]:
            b = day_df.iloc[i]; tm = b["t"]
            if tm > te or i <= cooldown:
                i += 1; continue
            reg = bias.asof(b["datetime"]) if pd.notna(b["datetime"]) else 0
            vok = cfg["vol_mult"] == 0 or (pd.notna(b["vol_avg"]) and b["Volume"] >= cfg["vol_mult"] * b["vol_avg"])

            def _regok(d):
                return cfg["regime"] == "off" or reg == d

            if not cfg["retest"]:
                d = 0
                if (want_long and 1 not in done_side and b["Close"] > or_high * (1 + buf)
                        and vok and _regok(1)):
                    d = 1
                elif (want_short and -1 not in done_side and b["Close"] < or_low * (1 - buf)
                        and vok and _regok(-1)):
                    d = -1
                if d != 0:
                    done_side.add(d)
                    entry = b["Close"]
                    sl = _stop(entry, d, or_high, or_low, cfg)
                    if (d == 1 and sl < entry) or (d == -1 and sl > entry):
                        rt = simulate(day_df, i, d, entry, round(sl, 2), cfg)
                        if rt:
                            rt.update(symbol=sym, date=str(day),
                                      dir=("LONG" if d == 1 else "SHORT"), entry_time=str(tm))
                            trades.append(rt); n_tr += 1
                            while i < n and day_df.iloc[i]["datetime"] < rt["exit_dt"]:
                                i += 1
                    cooldown = i + cfg["cooldown"]
            else:
                # break -> arm; then wait for pullback to the level + confirmation close
                if armed is None:
                    if (want_long and 1 not in done_side and b["Close"] > or_high * (1 + buf)
                            and vok and _regok(1)):
                        armed = (1, or_high, i); done_side.add(1)
                    elif (want_short and -1 not in done_side and b["Close"] < or_low * (1 - buf)
                            and vok and _regok(-1)):
                        armed = (-1, or_low, i); done_side.add(-1)
                else:
                    d, level, since = armed
                    if i - since > cfg["retest_max"]:
                        armed = None; cooldown = i + cfg["cooldown"]
                    else:
                        tol = cfg["retest_tol"]
                        ok = ((d == 1 and b["Low"] <= level * (1 + tol) and b["Close"] > level and b["Close"] > b["Open"])
                              or (d == -1 and b["High"] >= level * (1 - tol) and b["Close"] < level and b["Close"] < b["Open"]))
                        if ok:
                            entry = b["Close"]
                            sl = _stop(entry, d, or_high, or_low, cfg)
                            if (d == 1 and sl < entry) or (d == -1 and sl > entry):
                                rt = simulate(day_df, i, d, entry, round(sl, 2), cfg)
                                if rt:
                                    rt.update(symbol=sym, date=str(day),
                                              dir=("LONG" if d == 1 else "SHORT"), entry_time=str(tm))
                                    trades.append(rt); n_tr += 1
                                    while i < n and day_df.iloc[i]["datetime"] < rt["exit_dt"]:
                                        i += 1
                            armed = None; cooldown = i + cfg["cooldown"]
            i += 1
    return trades


def _stop(entry, d, or_high, or_low, cfg):
    m = cfg["stop_mode"]
    if m == "opp":
        return (or_low if d == 1 else or_high) * (1 - 0.0005 * d)
    if m == "half":
        mid = (or_high + or_low) / 2.0
        return mid * (1 - 0.0005 * d)
    # 'frac'
    return entry * (1 - cfg["stop_frac"] * d)


# ── Evaluate ─────────────────────────────────────────────────────────────────
def evaluate(cfg, data, bias):
    all_t = []
    for sym, df in data.items():
        all_t.extend(run_symbol(sym, df, bias, cfg))
    if not all_t:
        return dict(trades=0, win=0, pf=0, net=0, avgR=0, totR=0, bigwins=0, losers=0)
    t = pd.DataFrame(all_t)
    w = t[t.net > 0]; l = t[t.net <= 0]
    gp = w.net.sum(); gl = -l.net.sum()
    return dict(trades=len(t), win=round(100 * len(w) / len(t), 1),
                pf=round(gp / gl, 2) if gl else 999.0,
                net=round(t.net.sum(), 0), avgR=round(t.r.mean(), 3), totR=round(t.r.sum(), 1),
                bigwins=int((t.r >= 1.5).sum()), losers=int((t.r <= -0.9).sum()))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", default="is", choices=list(SPLITS))
    ap.add_argument("--stride", type=int, default=1)
    ap.add_argument("--offset", type=int, default=0)
    ap.add_argument("--batch", default="")
    ap.add_argument("--indices", default="")
    ap.add_argument("--out", default="")
    a = ap.parse_args()

    grid = build_grid()
    if a.indices:
        idxs = [int(x) for x in a.indices.split(",") if x != ""]
    elif a.batch:
        i, K = (int(x) for x in a.batch.split("/"))
        idxs = list(range(len(grid)))[i - 1::K]
    else:
        idxs = list(range(len(grid)))

    d0, d1 = SPLITS[a.split]
    data, bias, _ = load_data(a.stride, a.offset, d0, d1)   # reuse prep + date slice
    nsyms = len(data)
    results = []
    for idx in idxs:
        name, cfg = grid[idx]
        m = evaluate(cfg, data, bias)
        m.update(idx=idx, name=name, split=a.split, nsyms=nsyms)
        print(json.dumps(m), flush=True)
        results.append(m)
    if a.out:
        json.dump(results, open(a.out, "w"), indent=2)


if __name__ == "__main__":
    main()
