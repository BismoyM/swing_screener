"""
stockfi_lab.py — parametrized 5-min intraday backtest lab for hunting a >=70% win-rate
configuration. Reuses the exact indicators, sizing (1% risk, MIS 5x cap) and real
intraday charges of stockfi_backtest.py so results stay comparable.

Two entry families:
  'mom' : momentum break->retest->confirm (the original Stock.fi entry)
  'mr'  : mean-reversion — fade an RSI-extreme stretch away from session VWAP, exit
          back toward the mean. This family naturally hits high win rates (small,
          quick, high-probability reversions) and is the real shot at >=70%.

Config-driven target/stop/filters so a search can sweep the win-rate/expectancy
frontier. Supports IS/OOS date splits and symbol subsampling for fast, honest search.

CLI:
  python stockfi_lab.py --split is|oos|full --stride S --offset O
                        [--batch i/K | --indices 0,3,5] [--out out.json]
Prints one JSON line per config: {idx,name,trades,win,pf,net,avgR,bigwins,...}
and (with --out) dumps the list.
"""
import os, sys, json, glob, argparse
from datetime import time as dtime

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
sys.path.insert(0, _ROOT)

import numpy as np
import pandas as pd

from stockfi_backtest import (
    _prep, _nifty_bias, calculate_intraday_charges,
    CACHE_DIR, IST, SQUAREOFF, RISK_PER_TRADE, MAX_POS_VALUE,
)

SPLITS = {
    "is":   ("2026-03-18", "2026-06-18"),   # in-sample: first ~3 months
    "oos":  ("2026-06-18", "2026-09-19"),   # out-of-sample: last ~3 months
    "full": ("2026-03-18", "2026-09-19"),
}

DEFAULT = dict(
    entry="mom", side="both",
    t_start=(9, 20), t_end=(14, 30),
    regime="align",        # 'align' | 'off' | 'counter' (mkt-bias handling)
    regime_persist=1,      # >1 => require NIFTY bias steady this many bars (trend gate)
    vol_mult=1.5,          # breakout volume filter (0 = off)
    rsi_long=(55, 70), rsi_short=(30, 45),
    break_lookback=20,
    # mean-reversion params
    mr_stretch=0.003,      # min |close-vwap|/vwap to qualify as "stretched"
    mr_rsi_os=30, mr_rsi_ob=70,
    # stop
    stop_mode="swing",     # 'swing' | 'fixed'
    stop_lookback=6, stop_r=1.0,
    # target / exit
    target_mode="r",       # 'r' | 'vwap'
    t1_r=1.5, partial=True, t2_r=2.0, trail=False, trail_lb=3,
    max_hold=0,            # 0 = off; else exit at market after N bars
    max_trades_day=2, cooldown=3, retest_max=12, retest_tol=0.003,
)


def _cfg(**kw):
    c = dict(DEFAULT); c.update(kw); return c


# ── The search grid ─────────────────────────────────────────────────────────
def build_grid():
    g = []
    def add(name, **kw): g.append((name, _cfg(**kw)))

    # --- Ladder A: momentum, tight fixed-RR targets (win-rate via small target).
    #     With a fixed stop the reward:risk == t1_r, so smaller t1_r -> higher win. ---
    for tr in (0.25, 0.35, 0.5, 0.75):
        add(f"momA_t{tr}", entry="mom", target_mode="r", t1_r=tr, partial=False,
            stop_mode="fixed", stop_r=1.0, t_start=(11, 0), regime="align",
            regime_persist=6, vol_mult=2.0)

    # --- Ladder B: mean-reversion, tight fixed-RR targets ---
    for tr in (0.25, 0.35, 0.5, 0.75):
        add(f"mrB_t{tr}", entry="mr", target_mode="r", t1_r=tr, partial=False,
            stop_mode="fixed", stop_r=1.0, regime="off", vol_mult=0)

    # --- Ladder C: mean-reversion, exit at VWAP, sweep stretch x stop width ---
    for st in (0.002, 0.003, 0.005):
        for sr in (1.0, 1.5, 2.0):
            add(f"mrC_s{st}_sr{sr}", entry="mr", target_mode="vwap", stop_mode="fixed",
                stop_r=sr, mr_stretch=st, mr_rsi_os=30, mr_rsi_ob=70,
                regime="off", vol_mult=0)

    # --- Ladder D: aggressive scalps (very small target vs wide stop) + time-stop ---
    add("mrD_scalp_t0.3_sr2", entry="mr", target_mode="r", t1_r=0.3, partial=False,
        stop_mode="fixed", stop_r=2.0, regime="off", vol_mult=0, max_hold=10)
    add("mrD_scalp_t0.2_sr2", entry="mr", target_mode="r", t1_r=0.2, partial=False,
        stop_mode="fixed", stop_r=2.0, regime="off", vol_mult=0, max_hold=10)
    add("momD_scalp_t0.3_sr2", entry="mom", target_mode="r", t1_r=0.3, partial=False,
        stop_mode="fixed", stop_r=2.0, t_start=(11, 0), regime="align",
        regime_persist=6, vol_mult=2.0, max_hold=10)

    # --- extras: variants that might lift the reversion win rate ---
    add("mrE_align_deep", entry="mr", target_mode="vwap", stop_mode="fixed",
        stop_r=1.5, mr_stretch=0.005, mr_rsi_os=25, mr_rsi_ob=75, regime="align", vol_mult=0)
    add("mrE_volcnf", entry="mr", target_mode="vwap", stop_mode="fixed",
        stop_r=1.5, regime="off", vol_mult=1.5)
    add("mrE_pm_hold8", entry="mr", target_mode="vwap", stop_mode="fixed",
        stop_r=1.5, regime="off", vol_mult=0, t_start=(11, 0), max_hold=8)
    return g


# ── Data loading (subsample + date slice, prepped once) ─────────────────────
def load_data(stride, offset, date_from, date_to):
    files = sorted(f for f in glob.glob(os.path.join(CACHE_DIR, "*.pkl"))
                   if not f.endswith("__NIFTY50__.pkl"))
    files = files[offset::stride]
    df0 = pd.Timestamp(date_from).date(); df1 = pd.Timestamp(date_to).date()
    out = {}
    for f in files:
        sym = os.path.basename(f)[:-4]
        d = _prep(pd.read_pickle(f))
        if d.empty:
            continue
        d = d[(d["date"] >= df0) & (d["date"] < df1)]
        if not d.empty:
            d = d.copy()
            d["rsi_prev"] = d.groupby("date")["rsi"].shift(1)
            out[sym] = d
    # regime (steady NIFTY bias)
    bias = _nifty_bias()
    reg = {}
    for p in set(c["regime_persist"] for _, c in build_grid()):
        if p <= 1:
            reg[p] = bias
        else:
            roll = bias.rolling(p).sum()
            s = pd.Series(0, index=bias.index, dtype=int)
            s[roll == p] = 1; s[roll == -p] = -1
            reg[p] = s
    return out, bias, reg


# ── Simulation ───────────────────────────────────────────────────────────────
def _finalize(direction, entry, booked, shares, risk_ps, reason, exit_dt):
    gross = tot = 0.0
    for sh, px in booked:
        gross += (px - entry) * sh * direction
        tot += px * sh
    avg_exit = tot / shares if shares else entry
    net = gross - calculate_intraday_charges(entry, avg_exit, shares)["total"]
    actual_risk = shares * risk_ps
    return {"net": round(net, 2), "r": round(net / actual_risk, 3) if actual_risk else 0.0,
            "reason": reason, "exit_dt": exit_dt}


def simulate(day_df, i, direction, entry, stop, cfg):
    risk_ps = abs(entry - stop)
    if risk_ps <= 0:
        return None
    shares = int(min(RISK_PER_TRADE / risk_ps, MAX_POS_VALUE / entry))
    if shares < 2:
        return None
    partial = cfg["partial"] and cfg["target_mode"] == "r"
    half = shares // 2 if partial else 0
    rem = shares - half
    tmode = cfg["target_mode"]
    if tmode == "r":
        t1 = entry + cfg["t1_r"] * risk_ps * direction
        t2 = entry + cfg["t2_r"] * risk_ps * direction
    cur_stop = stop
    t1_done = False
    booked = []
    reason = "squareoff_eod"
    n = len(day_df)
    held = 0
    j = i + 1
    while j < n:
        b = day_df.iloc[j]
        if b["t"] >= SQUAREOFF:
            break
        hi, lo, edt = b["High"], b["Low"], b["datetime"]
        # target level for this bar
        if tmode == "vwap":
            tgt = b["vwap"]
        else:
            tgt = t1 if not t1_done else t2
        hit_stop = (lo <= cur_stop) if direction == 1 else (hi >= cur_stop)
        if direction == 1:
            hit_tgt = hi >= tgt
        else:
            hit_tgt = lo <= tgt
        if hit_stop:                                   # pessimistic: stop first
            booked.append((rem if (t1_done or not partial) else shares, cur_stop))
            reason = ("trail_stop" if cfg["trail"] else "be_stop") if t1_done else "stop_hit"
            return _finalize(direction, entry, booked, shares, risk_ps, reason, edt)
        if tmode == "vwap":
            if hit_tgt:
                booked.append((shares, tgt))
                return _finalize(direction, entry, booked, shares, risk_ps, "target_vwap", edt)
        elif not partial:
            if hit_tgt:
                booked.append((shares, t1))
                return _finalize(direction, entry, booked, shares, risk_ps, "target", edt)
        else:
            if not t1_done and hit_tgt:
                booked.append((half, t1)); t1_done = True
                cur_stop = entry
                if not cfg["trail"] and ((direction == 1 and hi >= t2) or (direction == -1 and lo <= t2)):
                    booked.append((rem, t2))
                    return _finalize(direction, entry, booked, shares, risk_ps, "target_t2", edt)
                j += 1; held += 1; continue
            if t1_done:
                if cfg["trail"]:
                    lb = cfg["trail_lb"]
                    if direction == 1:
                        cur_stop = max(cur_stop, day_df.iloc[max(i+1, j-lb+1):j+1]["Low"].min()*(1-0.0005))
                    else:
                        cur_stop = min(cur_stop, day_df.iloc[max(i+1, j-lb+1):j+1]["High"].max()*(1+0.0005))
                elif hit_tgt:
                    booked.append((rem, t2))
                    return _finalize(direction, entry, booked, shares, risk_ps, "target_t2", edt)
        held += 1
        if cfg["max_hold"] and held >= cfg["max_hold"]:
            booked.append((rem if (t1_done or not partial) else shares, b["Close"]))
            return _finalize(direction, entry, booked, shares, risk_ps, "time_stop", edt)
        j += 1
    so = day_df[day_df["t"] >= SQUAREOFF]
    so_row = so.iloc[0] if not so.empty else day_df.iloc[-1]
    booked.append((rem if (t1_done or not partial) else shares, so_row["Close"]))
    return _finalize(direction, entry, booked, shares, risk_ps, reason, so_row["datetime"])


# ── Entry generators ─────────────────────────────────────────────────────────
def _mkt_ok(reg_val, direction, mode):
    if mode == "off":
        return True
    if mode == "counter":
        return reg_val == -direction
    return reg_val == direction        # 'align'


def run_symbol(sym, df, regime, cfg):
    trades = []
    ts, te = dtime(*cfg["t_start"]), dtime(*cfg["t_end"])
    want_long = cfg["side"] in ("both", "long")
    want_short = cfg["side"] in ("both", "short")
    for day, day_df in df.groupby("date", sort=True):
        day_df = day_df.reset_index()
        n = len(day_df)
        n_tr = 0
        if cfg["entry"] == "mom":
            res_s = day_df["High"].rolling(cfg["break_lookback"], min_periods=3).max().shift(1)
            sup_s = day_df["Low"].rolling(cfg["break_lookback"], min_periods=3).min().shift(1)
            state = None; cooldown = -1; i = 0
            while i < n and n_tr < cfg["max_trades_day"]:
                b = day_df.iloc[i]; tm = b["t"]
                if (pd.isna(b["rsi"]) or pd.isna(b["vol_avg"]) or pd.isna(b["vwap"]) or i <= cooldown):
                    i += 1; continue
                reg = regime.asof(b["datetime"])
                vok = cfg["vol_mult"] == 0 or b["Volume"] >= cfg["vol_mult"] * b["vol_avg"]
                if state is None:
                    if tm < ts or tm > te:
                        i += 1; continue
                    res = res_s.iloc[i]; sup = sup_s.iloc[i]
                    if (want_long and _mkt_ok(reg, 1, cfg["regime"]) and pd.notna(res) and b["Close"] > res
                            and vok and b["Close"] > b["vwap"] and b["ema_f"] > b["ema_s"]
                            and cfg["rsi_long"][0] <= b["rsi"] <= cfg["rsi_long"][1]):
                        state = (1, res, i)
                    elif (want_short and _mkt_ok(reg, -1, cfg["regime"]) and pd.notna(sup) and b["Close"] < sup
                            and vok and b["Close"] < b["vwap"] and b["ema_f"] < b["ema_s"]
                            and cfg["rsi_short"][0] <= b["rsi"] <= cfg["rsi_short"][1]):
                        state = (-1, sup, i)
                else:
                    d, level, since = state
                    if i - since > cfg["retest_max"] or tm > te:
                        state = None; cooldown = i + cfg["cooldown"]
                    else:
                        tol = cfg["retest_tol"]
                        ok = ((d == 1 and b["Low"] <= level*(1+tol) and b["Close"] > level and b["Close"] > b["Open"])
                              or (d == -1 and b["High"] >= level*(1-tol) and b["Close"] < level and b["Close"] < b["Open"]))
                        if ok:
                            entry = b["Close"]
                            if cfg["stop_mode"] == "swing":
                                if d == 1:
                                    sl = min(day_df.iloc[max(0, i-cfg["stop_lookback"]):i+1]["Low"].min(), level)*(1-0.0005)
                                else:
                                    sl = max(day_df.iloc[max(0, i-cfg["stop_lookback"]):i+1]["High"].max(), level)*(1+0.0005)
                            else:
                                sl = entry*(1 - cfg["stop_r"]*0.003) if d == 1 else entry*(1 + cfg["stop_r"]*0.003)
                            if (d == 1 and sl < entry) or (d == -1 and sl > entry):
                                rt = simulate(day_df, i, d, entry, round(sl, 2), cfg)
                                if rt:
                                    rt.update(symbol=sym, date=str(day), dir=("LONG" if d == 1 else "SHORT"),
                                              entry_time=str(tm))
                                    trades.append(rt); n_tr += 1
                                    while i < n and day_df.iloc[i]["datetime"] < rt["exit_dt"]:
                                        i += 1
                            state = None; cooldown = i + cfg["cooldown"]
                i += 1
        else:  # mean-reversion
            cooldown = -1; i = 0
            while i < n and n_tr < cfg["max_trades_day"]:
                b = day_df.iloc[i]; tm = b["t"]
                if (pd.isna(b["rsi"]) or pd.isna(b["vwap"]) or pd.isna(b["rsi_prev"])
                        or pd.isna(b["vol_avg"]) or i <= cooldown or tm < ts or tm > te):
                    i += 1; continue
                reg = regime.asof(b["datetime"])
                vok = cfg["vol_mult"] == 0 or b["Volume"] >= cfg["vol_mult"] * b["vol_avg"]
                stretch = (b["Close"] - b["vwap"]) / b["vwap"]
                d = 0
                # long: oversold + stretched BELOW vwap + bullish reversal candle
                if (want_long and b["rsi"] <= cfg["mr_rsi_os"] and stretch <= -cfg["mr_stretch"]
                        and b["Close"] > b["Open"] and b["rsi"] > b["rsi_prev"] and vok
                        and _mkt_ok(reg, 1, cfg["regime"])):
                    d = 1
                elif (want_short and b["rsi"] >= cfg["mr_rsi_ob"] and stretch >= cfg["mr_stretch"]
                        and b["Close"] < b["Open"] and b["rsi"] < b["rsi_prev"] and vok
                        and _mkt_ok(reg, -1, cfg["regime"])):
                    d = -1
                if d != 0:
                    entry = b["Close"]
                    if cfg["stop_mode"] == "swing":
                        if d == 1:
                            sl = day_df.iloc[max(0, i-cfg["stop_lookback"]):i+1]["Low"].min()*(1-0.0005)
                        else:
                            sl = day_df.iloc[max(0, i-cfg["stop_lookback"]):i+1]["High"].max()*(1+0.0005)
                    else:
                        sl = entry*(1 - cfg["stop_r"]*0.003) if d == 1 else entry*(1 + cfg["stop_r"]*0.003)
                    # for vwap target the reward is fixed by mean distance; ensure stop valid
                    if (d == 1 and sl < entry) or (d == -1 and sl > entry):
                        rt = simulate(day_df, i, d, entry, round(sl, 2), cfg)
                        if rt:
                            rt.update(symbol=sym, date=str(day), dir=("LONG" if d == 1 else "SHORT"),
                                      entry_time=str(tm))
                            trades.append(rt); n_tr += 1
                            while i < n and day_df.iloc[i]["datetime"] < rt["exit_dt"]:
                                i += 1
                    cooldown = i + cfg["cooldown"]
                i += 1
    return trades


def evaluate(cfg, data, reg_map):
    regime = reg_map[cfg["regime_persist"]]
    all_t = []
    for sym, df in data.items():
        all_t.extend(run_symbol(sym, df, regime, cfg))
    if not all_t:
        return dict(trades=0, win=0, pf=0, net=0, avgR=0, totR=0, bigwins=0, losers=0)
    t = pd.DataFrame(all_t)
    w = t[t.net > 0]; l = t[t.net <= 0]
    gp = w.net.sum(); gl = -l.net.sum()
    return dict(trades=len(t), win=round(100*len(w)/len(t), 1),
                pf=round(gp/gl, 2) if gl else 999.0,
                net=round(t.net.sum(), 0), avgR=round(t.r.mean(), 3), totR=round(t.r.sum(), 1),
                bigwins=int((t.r >= 1.0).sum()), losers=int((t.r <= -0.9).sum()))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", default="is", choices=list(SPLITS))
    ap.add_argument("--stride", type=int, default=1)
    ap.add_argument("--offset", type=int, default=0)
    ap.add_argument("--batch", default="")      # "i/K"
    ap.add_argument("--indices", default="")     # "0,3,5"
    ap.add_argument("--out", default="")
    a = ap.parse_args()

    grid = build_grid()
    if a.indices:
        idxs = [int(x) for x in a.indices.split(",") if x != ""]
    elif a.batch:
        i, K = (int(x) for x in a.batch.split("/"))
        idxs = list(range(len(grid)))[i-1::K]
    else:
        idxs = list(range(len(grid)))

    d0, d1 = SPLITS[a.split]
    data, bias, reg_map = load_data(a.stride, a.offset, d0, d1)
    nsyms = len(data)
    results = []
    for idx in idxs:
        name, cfg = grid[idx]
        m = evaluate(cfg, data, reg_map)
        m.update(idx=idx, name=name, split=a.split, nsyms=nsyms)
        print(json.dumps(m), flush=True)
        results.append(m)
    if a.out:
        json.dump(results, open(a.out, "w"), indent=2)


if __name__ == "__main__":
    main()
