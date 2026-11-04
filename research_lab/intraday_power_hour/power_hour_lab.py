#!/usr/bin/env python3
"""
power_hour_lab.py -- "Power hour" late-day continuation, LONG-ONLY intraday backtest
on NIFTY 500 5-min bars (local cache, 2026-03-18 .. 2026-09-18).

Concept: between 14:00 and 14:45 IST (decision on a completed bar's CLOSE) buy stocks that
are up strongly on the day vs the previous session's last close, trading within a small
distance of their intraday high, with last-hour volume above its recent same-time average
and NIFTY not falling.  Enter at the NEXT bar's OPEN.  Stop just below the low of the last
30 minutes (6 completed bars).  Hold to the 15:15 square-off.

Engine constraints modelled: long only, Rs 2,00,000 capital, max 3 concurrent, max 4 new
entries/day, ~Rs 66,000 notional per trade, stop checked on each bar's low (stop wins if a
bar touches stop and target), optional trailing, force close at 15:15.

Square-off price = CLOSE of the 15:10 bar (= last traded price at 15:15:00).  The 15:15 and
15:20 bars are missing on ~34 Aug/Sep days in this cache, so the 15:10 close is both exact
and robust.  2026-09-18 is excluded (partial day: NIFTY ends 13:40, stock fetch in progress).

Costs per trade: intraday_paper_engine.calculate_intraday_charges (both legs) on slipped
fills + 0.03% adverse slippage per side.  Gross (0-cost) result also reported.

IS = 2026-03-18..2026-06-17 (selection ONLY here); OOS = 2026-06-18..2026-09-18.

Run:  HOME=/root/Bismoy_new/bismoy /root/Bismoy_new/bismoy/swing_screener/venv/bin/python3 power_hour_lab.py
"""
import os
import sys
import json
import time
import glob

import numpy as np
import pandas as pd

SS = "/root/Bismoy_new/bismoy/swing_screener"
sys.path.insert(0, SS)
from intraday_paper_engine import calculate_intraday_charges  # noqa: E402

CACHE = os.path.join(SS, "backtest_stockfi", "cache_5m")
OUT = os.path.join(SS, "research_lab", "intraday_power_hour")

IS_FROM, IS_TO = pd.Timestamp("2026-03-18"), pd.Timestamp("2026-06-17")
OOS_FROM, OOS_TO = pd.Timestamp("2026-06-18"), pd.Timestamp("2026-09-18")
EXCLUDE_DAYS = {pd.Timestamp("2026-09-18")}

NOTIONAL = 66_000.0
SLIP = 0.0003            # adverse, per side
MAX_CONC = 3
MAX_NEW = 4
SQ_MIN = 15 * 60 + 10    # 15:10 bar start; its close is the 15:15 square-off price
STOP_BUF = 0.001         # stop = 30-min low * (1 - 0.1%)

# fixed universe filters (not optimised)
MIN_TURNOVER = 1e8       # avg daily traded value over prior 20 sessions >= Rs 10 crore
MIN_PRICE = 50.0
MAX_RET = 0.10           # skip > +10% on day (circuit-band names: fills unreliable)

# loosest pre-filter (every config is a subset of this)
PRE_RET, PRE_DIST, PRE_RV = 0.015, 0.005, 1.0
DEC_LO, DEC_HI = 13 * 60 + 55, 14 * 60 + 40   # decision bar STARTS 13:55..14:40 => closes 14:00..14:45


def mins_of(idx):
    return (idx.hour * 60 + idx.minute).values


# ─────────────────────────────────────────────────────────────────── NIFTY ──
def load_nifty():
    n = pd.read_pickle(os.path.join(CACHE, "__NIFTY50__.pkl"))
    n = n.set_axis(n.index.tz_convert("Asia/Kolkata").tz_localize(None))
    n = n[~n.index.duplicated(keep="last")].sort_index()
    m = mins_of(n.index)
    n = n[(m >= 555) & (m <= 925)]
    ts = n.index.values
    day = n.index.normalize().values
    _, di = np.unique(day, return_inverse=True)
    c = n["Close"].values.astype(float)
    last = pd.Series(c).groupby(di).last().values
    prev = np.r_[np.nan, last[:-1]][di]
    c6 = np.r_[np.full(6, np.nan), c[:-6]]
    ok6 = np.r_[np.full(6, False), (ts[6:] - ts[:-6]) == np.timedelta64(30, "m")]
    c6[~ok6] = np.nan
    return pd.DataFrame({"n_day": c / prev - 1.0, "n_30": c / c6 - 1.0}, index=n.index)


# ─────────────────────────────────────────────────────────────── per stock ──
def build_stock(sym, path, nifty):
    df = pd.read_pickle(path)
    if df is None or df.empty:
        return None
    df = df.set_axis(df.index.tz_convert("Asia/Kolkata").tz_localize(None))
    df = df[~df.index.duplicated(keep="last")].sort_index()
    m = mins_of(df.index)
    df = df[(m >= 555) & (m <= 925)]
    df = df[(df[["Open", "High", "Low", "Close"]] > 0).all(axis=1)]
    if len(df) < 500:
        return None
    ts = df.index.values
    mins = mins_of(df.index)
    dayv = df.index.normalize().values
    days, di = np.unique(dayv, return_inverse=True)
    o = df["Open"].values.astype(float)
    h = df["High"].values.astype(float)
    l = df["Low"].values.astype(float)
    c = df["Close"].values.astype(float)
    v = df["Volume"].values.astype(float)
    n = len(df)

    g_c = pd.Series(c).groupby(di)
    last_close = g_c.last().values
    prev_close = np.r_[np.nan, last_close[:-1]][di]
    hod = pd.Series(h).groupby(di).cummax().values

    def contig(k):  # row i and row i-k exactly k*5 minutes apart (same day, no gaps)
        out = np.zeros(n, dtype=bool)
        out[k:] = (ts[k:] - ts[:-k]) == np.timedelta64(5 * k, "m")
        return out

    low30 = pd.Series(l).rolling(6).min().values
    low30[~contig(5)] = np.nan
    low60 = pd.Series(l).rolling(12).min().values
    low60[~contig(11)] = np.nan

    # same-slot average volume over the prior 10 sessions (today excluded)
    V = pd.DataFrame({"d": di, "s": mins, "v": v}).pivot(index="d", columns="s", values="v")
    A = V.shift(1).rolling(10, min_periods=5).mean()
    col = {s: k for k, s in enumerate(A.columns)}
    slot_avg = A.values[di, np.array([col[s] for s in mins])]
    vol12 = pd.Series(v).rolling(12).sum().values
    avg12 = pd.Series(slot_avg).rolling(12, min_periods=12).sum().values
    rv60 = vol12 / np.where(avg12 > 0, avg12, np.nan)
    rv60[~contig(11)] = np.nan

    # liquidity: prior-20-session average daily traded value
    dval = pd.Series(c * v).groupby(di).sum()
    turn20 = dval.shift(1).rolling(20, min_periods=10).mean().values[di]

    # last bar index of the day with start <= 15:10 (square-off reference)
    last_sq = np.full(len(days), -1)
    sq_rows = np.where(mins <= SQ_MIN)[0]
    mx = pd.Series(sq_rows).groupby(di[sq_rows]).max()
    last_sq[mx.index.values] = mx.values
    end_idx = last_sq[di]

    # candidate decision rows
    nxt_ok = np.zeros(n, dtype=bool)
    nxt_ok[:-1] = (ts[1:] - ts[:-1]) == np.timedelta64(5, "m")
    ret = c / prev_close - 1.0
    dist = 1.0 - c / hod
    cand = ((mins >= DEC_LO) & (mins <= DEC_HI) & nxt_ok
            & (ret >= PRE_RET) & (ret <= MAX_RET) & (dist <= PRE_DIST)
            & (rv60 >= PRE_RV) & (turn20 >= MIN_TURNOVER) & (c >= MIN_PRICE)
            & (h > l) & np.isfinite(low30))
    idx = np.where(cand)[0]
    idx = idx[np.array([pd.Timestamp(dayv[i]) not in EXCLUDE_DAYS for i in idx], dtype=bool)] if len(idx) else idx
    if len(idx) == 0:
        return None

    nf = nifty.reindex(df.index[idx])
    rows = []
    for k, i in enumerate(idx):
        e = i + 1
        end = end_idx[i]
        if end < e:
            continue
        rec = dict(sym=sym, day=pd.Timestamp(dayv[i]), dec_min=int(mins[i]), entry_min=int(mins[e]),
                   ret=ret[i], dist=dist[i], rv60=rv60[i], turn20=turn20[i],
                   n_day=nf["n_day"].values[k], n_30=nf["n_30"].values[k],
                   entry=o[e], low30=low30[i], low60=low60[i])
        # exit variants
        for name, stop0, tgt_r, trail in (
                ("base", low30[i] * (1 - STOP_BUF), None, None),
                ("ratchet", low30[i] * (1 - STOP_BUF), None, "ratchet"),
                ("trail3", low30[i] * (1 - STOP_BUF), None, "trail3"),
                ("tgt2R", low30[i] * (1 - STOP_BUF), 2.0, None),
                ("stop60", (low60[i] * (1 - STOP_BUF)) if np.isfinite(low60[i]) else np.nan, None, None)):
            res = simulate(o, h, l, c, mins, e, end, stop0, tgt_r, trail)
            if res is None:
                rec[name + "_px"] = np.nan
                rec[name + "_xm"] = -1
                rec[name + "_why"] = "invalid"
                rec[name + "_stop"] = stop0
            else:
                rec[name + "_px"], rec[name + "_xm"], rec[name + "_why"] = res
                rec[name + "_stop"] = stop0
        rows.append(rec)
    return rows


def simulate(o, h, l, c, mins, e, end, stop, tgt_r, trail):
    """Forward-simulate a long entered at o[e]. Returns (exit_px_raw, exit_bar_min, reason)."""
    entry = o[e]
    if not np.isfinite(stop) or not (entry > stop):
        return None                               # engine rejects plan: stop >= entry
    R = entry - stop
    target = entry + tgt_r * R if tgt_r else None
    cur = stop
    moved = False
    for j in range(e, end + 1):
        if l[j] <= cur:                           # stop first (pessimistic)
            return min(cur, o[j]), int(mins[j]), ("trail_stop" if moved else "stop")
        if target is not None and h[j] >= target:
            return target, int(mins[j]), "target"
        if trail == "ratchet":                    # engine's ratchet, evaluated on bar close
            px = c[j]
            if px >= entry + 1.6 * R and entry + 0.8 * R > cur:
                cur = entry + 0.8 * R; moved = True
            elif px >= entry + 1.0 * R and entry > cur:
                cur = entry; moved = True
        elif trail == "trail3":                   # trail to low of last 3 completed bars
            lo3 = l[max(0, j - 2): j + 1].min() * (1 - STOP_BUF)
            if lo3 > cur:
                cur = lo3; moved = True
    return c[end], int(mins[end]), "eod"


# ───────────────────────────────────────────────────────── trade economics ──
def economics(entry_raw, exit_raw):
    shares = int(NOTIONAL // entry_raw)
    if shares < 1:
        return None
    ef = entry_raw * (1 + SLIP)
    xf = exit_raw * (1 - SLIP)
    ch = calculate_intraday_charges(ef, xf, shares)["total"]
    gross = (exit_raw - entry_raw) * shares
    net = (xf - ef) * shares - ch
    return shares, gross, net, ch, (ef - entry_raw + exit_raw - xf) * shares


# ─────────────────────────────────────────────────────── portfolio select ──
def select(c, rank):
    """Engine constraints: max 3 concurrent, max 4 new/day, one entry per symbol per day."""
    if c.empty:
        return c
    c = c.sort_values(["day", "entry_min", rank, "sym"], ascending=[True, True, False, True])
    keep = []
    for _, g in c.groupby("day", sort=True):
        open_x = []
        n_new = 0
        used = set()
        for em, gg in g.groupby("entry_min", sort=True):
            open_x = [x for x in open_x if x >= em]   # exits during a bar >= em block the slot
            for r in gg.itertuples():
                if n_new >= MAX_NEW or len(open_x) >= MAX_CONC:
                    break
                if r.sym in used:
                    continue
                keep.append(r.Index)
                used.add(r.sym)
                n_new += 1
                open_x.append(r.xm)
    return c.loc[keep]


def run_config(cands, cfg):
    ex = cfg["exit"]
    c = cands[(cands.ret >= cfg["ret"]) & (cands.dist <= cfg["dist"]) & (cands.rv60 >= cfg["rv"])
              & (cands.dec_min >= cfg["dlo"]) & (cands.dec_min <= cfg["dhi"])]
    if cfg["nifty"] == "n30":
        c = c[c.n_30 >= 0]
    elif cfg["nifty"] == "n30_day":
        c = c[(c.n_30 >= 0) & (c.n_day >= 0)]
    elif cfg["nifty"] == "none":
        pass
    c = c[c[ex + "_why"] != "invalid"].copy()
    c["xpx"] = c[ex + "_px"]
    c["xm"] = c[ex + "_xm"]
    c["why"] = c[ex + "_why"]
    c["stop"] = c[ex + "_stop"]
    t = select(c, cfg["rank"]).copy()
    if t.empty:
        return t
    econ = [economics(a, b) for a, b in zip(t.entry.values, t.xpx.values)]
    t["shares"] = [x[0] for x in econ]
    t["gross"] = [x[1] for x in econ]
    t["net"] = [x[2] for x in econ]
    t["charges"] = [x[3] for x in econ]
    t["slip_rs"] = [x[4] for x in econ]
    t["half"] = np.where(t.day <= IS_TO, "IS", "OOS")
    return t


def stats(t):
    if t is None or len(t) == 0:
        return dict(trades=0, win=0.0, pf=0.0, net=0.0, avg=0.0, gross=0.0, gpf=0.0, maxdd=0.0,
                    avg_gross_bps=0.0, avg_cost_rs=0.0, net_ex_top3=0.0)
    w = t.net > 0
    gl = -t.net[~w].sum()
    gw = t.net[w].sum()
    ggl = -t.gross[t.gross <= 0].sum()
    ggw = t.gross[t.gross > 0].sum()
    eq = t.sort_values(["day", "xm"]).net.cumsum().values
    peak = np.maximum.accumulate(np.r_[0.0, eq])[1:]
    dd = float((eq - peak).min())
    notional = (t.entry * t.shares)
    return dict(trades=int(len(t)), win=round(100 * w.mean(), 1),
                pf=round(gw / gl, 3) if gl > 0 else 999.0,
                net=round(float(t.net.sum()), 0), avg=round(float(t.net.mean()), 1),
                gross=round(float(t.gross.sum()), 0),
                gpf=round(ggw / ggl, 3) if ggl > 0 else 999.0,
                maxdd=round(dd, 0),
                avg_gross_bps=round(float((t.gross / notional).mean() * 1e4), 1),
                avg_cost_rs=round(float((t.charges + t.slip_rs).mean()), 1),
                net_ex_top3=round(float(t.net.sum() - t.net.nlargest(3).sum()), 0))


# ───────────────────────────────────────────────────────────────── grid ──
BASE = dict(ret=0.02, dist=0.005, rv=1.5, nifty="n30", exit="base", rank="ret",
            dlo=DEC_LO, dhi=DEC_HI)


def core_grid():
    out = []
    for r in (0.015, 0.02, 0.03):
        for d in (0.003, 0.005):
            for v in (1.0, 1.5, 2.0):
                cfg = dict(BASE, ret=r, dist=d, rv=v)
                cfg["name"] = f"core_r{r*100:.1f}_d{d*100:.1f}_v{v:.1f}"
                out.append(cfg)
    return out


def variants(best):
    vs = []
    def add(tag, **kw):
        cfg = dict(best, **kw)
        cfg["name"] = best["name"] + "|" + tag
        vs.append(cfg)
    add("nifty_none", nifty="none")
    add("nifty_30+day", nifty="n30_day")
    add("rank_rv60", rank="rv60")
    add("trail_ratchet", exit="ratchet")
    add("trail_3barlow", exit="trail3")
    add("target_2R", exit="tgt2R")
    add("stop_60minlow", exit="stop60")
    add("window_early(14:00-14:20)", dlo=13 * 60 + 55, dhi=14 * 60 + 15)
    add("window_late(14:25-14:45)", dlo=14 * 60 + 20, dhi=14 * 60 + 40)
    return vs


def neighbours(cfg, grid):
    rs, ds, vs = (0.015, 0.02, 0.03), (0.003, 0.005), (1.0, 1.5, 2.0)
    out = []
    for g in grid:
        steps = 0
        diff = 0
        for key, axis in (("ret", rs), ("dist", ds), ("rv", vs)):
            a, b = axis.index(cfg[key]), axis.index(g[key])
            if a != b:
                diff += 1
                steps += abs(a - b)
        if diff == 1 and steps == 1:
            out.append(g["name"])
    return out


def main():
    t0 = time.time()
    log_lines = []

    def log(s=""):
        print(s, flush=True)
        log_lines.append(str(s))

    nifty = load_nifty()
    cache_file = os.path.join(OUT, "candidates.pkl")
    if os.path.exists(cache_file) and "--rebuild" not in sys.argv:
        cands = pd.read_pickle(cache_file)
        log(f"loaded cached candidates: {len(cands)}")
    else:
        paths = sorted(p for p in glob.glob(os.path.join(CACHE, "*.pkl"))
                       if not os.path.basename(p).startswith("__"))
        rows = []
        for k, p in enumerate(paths):
            sym = os.path.basename(p)[:-4]
            try:
                r = build_stock(sym, p, nifty)
            except Exception as exc:  # keep going, report
                log(f"  ! {sym}: {exc}")
                r = None
            if r:
                rows.extend(r)
            if (k + 1) % 100 == 0:
                log(f"  built {k+1}/{len(paths)} symbols, candidates so far {len(rows)}  ({time.time()-t0:.0f}s)")
        cands = pd.DataFrame(rows)
        cands.to_pickle(cache_file)
        log(f"candidates (loosest filter): {len(cands)}  syms={cands.sym.nunique()}  ({time.time()-t0:.0f}s)")

    # ── raw-edge event study on the loosest pool (first signal per stock-day, no portfolio caps)
    log("\n=== RAW EDGE: loosest pool (ret>=1.5%, dist<=0.5%, rv60>=1.0, NIFTY 30m>=0), first signal per stock-day, base exit ===")
    pool = cands[(cands.n_30 >= 0) & (cands.base_why != "invalid")].sort_values(["day", "sym", "entry_min"])
    pool = pool.groupby(["day", "sym"]).head(1)
    pool = pool.assign(half=np.where(pool.day <= IS_TO, "IS", "OOS"),
                       gret_bps=(pool.base_px / pool.entry - 1) * 1e4)
    for hname, g in pool.groupby("half"):
        log(f"  {hname}: n={len(g)}  mean gross {g.gret_bps.mean():+.1f} bps  median {g.gret_bps.median():+.1f} bps"
            f"  win(gross) {100*(g.gret_bps>0).mean():.1f}%   stop-outs {100*(g.base_why=='stop').mean():.1f}%")
    log("  cost per round trip at Rs66k ~= charges ~Rs70 + slippage ~Rs40 => ~16.5 bps needed to break even")

    grid = core_grid()
    results = []
    trades_by = {}
    for cfg in grid:
        t = run_config(cands, cfg)
        trades_by[cfg["name"]] = t
        s_is = stats(t[t.half == "IS"]) if len(t) else stats(None)
        s_oos = stats(t[t.half == "OOS"]) if len(t) else stats(None)
        results.append((cfg, s_is, s_oos))

    def fmt(s):
        return (f"{s['trades']:>4} {s['win']:>5.1f} {s['pf']:>6.2f} {s['net']:>9.0f} {s['avg']:>7.1f}"
                f" {s['gross']:>9.0f} {s['gpf']:>5.2f} {s['avg_gross_bps']:>6.1f}")

    hdr = (f"{'config':<44}| {'n':>4} {'win%':>5} {'PF':>6} {'net':>9} {'avg':>7} {'gross0':>9} {'gPF':>5} {'gbps':>6}"
           f" || OOS {'n':>4} {'win%':>5} {'PF':>6} {'net':>9} {'avg':>7} {'gross0':>9} {'gPF':>5} {'gbps':>6}")
    log("\n=== CORE GRID (selection on IS only) ===")
    log(hdr)
    for cfg, a, b in results:
        log(f"{cfg['name']:<44}| {fmt(a)} || OOS {fmt(b)}")

    # selection: best IS net among core configs with >= 40 IS trades
    elig = [(cfg, a, b) for cfg, a, b in results if a["trades"] >= 40]
    best = max(elig, key=lambda x: x[1]["net"])[0] if elig else results[0][0]
    log(f"\nbest core by IS net: {best['name']}")

    vres = []
    for cfg in variants(best):
        t = run_config(cands, cfg)
        trades_by[cfg["name"]] = t
        vres.append((cfg, stats(t[t.half == "IS"]) if len(t) else stats(None),
                     stats(t[t.half == "OOS"]) if len(t) else stats(None)))
    log("\n=== VARIANTS around best core ===")
    log(hdr)
    for cfg, a, b in vres:
        log(f"{cfg['name'][-44:]:<44}| {fmt(a)} || OOS {fmt(b)}")

    allres = results + vres
    elig = [(cfg, a, b) for cfg, a, b in allres if a["trades"] >= 40]
    chosen, cis, coos = max(elig, key=lambda x: x[1]["net"]) if elig else allres[0]
    log(f"\nCHOSEN (highest IS net, >=40 IS trades): {chosen['name']}")

    # plateau: core-grid neighbours of the chosen config's (ret, dist, rv)
    nb = neighbours(chosen, grid)
    resd = {cfg["name"]: (a, b) for cfg, a, b in allres}
    # neighbour configs keep the chosen config's non-core settings
    nb_res = []
    for g in grid:
        if g["name"] in nb:
            ncfg = dict(chosen, ret=g["ret"], dist=g["dist"], rv=g["rv"])
            t = run_config(cands, ncfg)
            nb_res.append((g["name"], stats(t[t.half == "IS"]), stats(t[t.half == "OOS"])))
    log("plateau neighbours (IS net / OOS net):")
    for nm, a, b in nb_res:
        log(f"  {nm:<40} IS n={a['trades']} net={a['net']:.0f} PF={a['pf']:.2f} | OOS n={b['trades']} net={b['net']:.0f} PF={b['pf']:.2f}")
    plateau_ok = all(a["net"] > 0 for _, a, _ in nb_res) and len(nb_res) > 0

    t = trades_by[chosen["name"]].copy()
    t["month"] = t.day.dt.strftime("%Y-%m")
    monthly = t.groupby("month").net.sum().round(0)
    monthly_gross = t.groupby("month").gross.sum().round(0)
    log("\nmonthly net (gross0):")
    for mth in monthly.index:
        log(f"  {mth}: {monthly[mth]:>9.0f}   ({monthly_gross[mth]:>9.0f})   n={int((t.month==mth).sum())}")
    is_t, oos_t = t[t.half == "IS"], t[t.half == "OOS"]
    ex3_is = is_t.net.sum() - is_t.net.nlargest(3).sum()
    ex3_oos = oos_t.net.sum() - oos_t.net.nlargest(3).sum()
    log(f"exit reasons: {t.why.value_counts().to_dict()}")
    log(f"avg stop distance: {(1 - t.stop / t.entry).mean()*100:.2f}%   avg hold to exit min: {(t.xm - t.entry_min).mean():.0f} min")
    # by-symbol concentration
    bysym = t.groupby("sym").net.sum().sort_values()
    log(f"top-5 symbols by net: {bysym.tail(5).round(0).to_dict()}")
    log(f"worst-5 symbols by net: {bysym.head(5).round(0).to_dict()}")

    checks = {
        "net_IS>0": cis["net"] > 0, "net_OOS>0": coos["net"] > 0,
        "trades_IS>=40": cis["trades"] >= 40, "trades_OOS>=40": coos["trades"] >= 40,
        "PF_IS>1.05": cis["pf"] > 1.05, "PF_OOS>1.05": coos["pf"] > 1.05,
        "plateau_IS_neighbours_net>0": plateau_ok,
        "months_profitable>=4of6": int((monthly > 0).sum()) >= 4,
        "ex_top3_IS>0": ex3_is > 0, "ex_top3_OOS>0": ex3_oos > 0,
    }
    verdict = "PASS" if all(checks.values()) else "FAIL"
    log("\nCHECKS: " + json.dumps({k: bool(v) for k, v in checks.items()}))
    log(f"VERDICT: {verdict}")

    # liquidity sensitivity (reporting only, not selection)
    liq = cands[cands.turn20 >= 5e8]
    tl = run_config(liq, chosen)
    if len(tl):
        log(f"sensitivity turn20>=Rs50cr: IS {stats(tl[tl.half=='IS'])}  OOS {stats(tl[tl.half=='OOS'])}")

    # outputs
    rows = []
    for cfg, a, b in allres:
        rows.append({"name": cfg["name"], **{f"IS_{k}": v for k, v in a.items()},
                     **{f"OOS_{k}": v for k, v in b.items()}})
    pd.DataFrame(rows).to_csv(os.path.join(OUT, "grid_results.csv"), index=False)
    cols = ["sym", "day", "dec_min", "entry_min", "ret", "dist", "rv60", "n_30", "n_day", "entry", "stop",
            "xpx", "xm", "why", "shares", "gross", "charges", "slip_rs", "net", "half"]
    t[cols].to_csv(os.path.join(OUT, "chosen_trades.csv"), index=False)
    summ = dict(chosen=chosen, IS=cis, OOS=coos, monthly=monthly.to_dict(), monthly_gross=monthly_gross.to_dict(),
                ex_top3_IS=round(ex3_is, 0), ex_top3_OOS=round(ex3_oos, 0), neighbours=nb_res,
                checks={k: bool(v) for k, v in checks.items()}, verdict=verdict,
                configs_tried=len(allres), runtime_s=round(time.time() - t0, 1))
    with open(os.path.join(OUT, "summary.json"), "w") as f:
        json.dump(summ, f, indent=2, default=str)
    log(f"\nconfigs tried: {len(allres)}   runtime {time.time()-t0:.0f}s")
    with open(os.path.join(OUT, "run_output.txt"), "w") as f:
        f.write("\n".join(log_lines) + "\n")


if __name__ == "__main__":
    main()
