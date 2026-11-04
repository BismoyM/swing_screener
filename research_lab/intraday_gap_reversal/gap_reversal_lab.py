#!/usr/bin/env python3
"""
gap_reversal_lab.py -- LONG-ONLY gap-down reversal, NIFTY 500 5-min bars (local cache only).

Setup
  * Stock opens (09:15 bar open) down >= X% vs the previous session's LAST bar close.
  * Trigger (decided on a bar CLOSE, bar must close <= 11:30 IST):
      or15 : first bar after 09:30 whose close > high of the 09:15-09:25 bars (first 15 min)
      or30 : first bar after 09:45 whose close > high of the 09:15-09:40 bars (first 30 min)
      vwap : first bar (from the 09:30 bar) whose close crosses above session VWAP
             (close[i] > vwap[i] and close[i-1] <= vwap[i-1])
    and the gap must still be open at the signal (signal close < prior close).
  * Entry : NEXT bar's open (+0.03% adverse slippage).
  * Stop  : day low as of the signal bar * (1 - 0.1%).  Skip if entry <= stop.
  * Target: g50  = open + 50% of the gap  (open + 0.5*(prior_close - open))
            g100 = prior close (full gap fill)
            none = no target, hold to 15:15 square-off
    For g50/g100 the trade is skipped if target < entry*(1+0.3%) (no room left).
  * Optional overlays: nifty = stock-specific gap filter (stock_gap - nifty_gap <= -X)
                       trail = engine ratchet (close >= +1R -> stop to entry;
                               close >= +1.6R -> stop to entry+0.8R), applied from next bar.
  * Exit checks bar-by-bar from the entry bar; STOP checked before TARGET (stop wins if a bar
    touches both); a bar opening through the stop fills at its open.  Square-off at the open
    of the 15:15 bar (or the last close before 15:15 if that bar is missing).
Engine constraints: Rs 2L, ~Rs 66k notional/trade, max 3 concurrent, max 4 new entries/day,
  daily loss halt -2% (engine rule).  Simultaneous signals: earliest first, then deeper gap.
Costs: intraday_paper_engine.calculate_intraday_charges (both legs) + 0.03% slippage per side.
Validation: choose on IS (2026-03-18..06-17) only; OOS = 2026-06-18..09-18.

Run:
  HOME=/root/Bismoy_new/bismoy /root/Bismoy_new/bismoy/swing_screener/venv/bin/python3 gap_reversal_lab.py
"""
import os
import sys
import glob
import json
import time
import argparse
from datetime import date

import numpy as np
import pandas as pd

SS = "/root/Bismoy_new/bismoy/swing_screener"
sys.path.insert(0, SS)
from intraday_paper_engine import calculate_intraday_charges  # pure fn; no DB access on import

OUT_DIR = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(SS, "backtest_stockfi", "cache_5m")
IST = "Asia/Kolkata"

CAPITAL = 200_000.0
NOTIONAL = 66_000.0
MAX_CONC = 3
MAX_ENTRIES = 4
DAILY_LOSS_LIMIT = 0.02 * CAPITAL
SLIP = 0.0003
STOP_BUF = 0.001
MIN_ROOM = 0.003
T_OPEN = 9 * 60 + 15        # 555
T_LAST_SIG = 11 * 60 + 25   # last decision bar START (its close = 11:30)
T_SQ = 15 * 60 + 15         # 915
MIN_GAP_LOAD = 0.015
MAX_GAP = 0.15              # ignore |gap| > 15% (corporate action / bad print guard)

IS_RANGE = (20260318, 20260617)
OOS_RANGE = (20260618, 20260918)

GAPS = [0.015, 0.025, 0.04]
REFS = ["or15", "or30", "vwap"]
TARGETS = ["g50", "g100", "none"]


# ─────────────────────────────── data ────────────────────────────────────────
def _bars(path):
    d = pd.read_pickle(path)
    if d.empty:
        return None
    d = d[~d.index.duplicated(keep="last")].sort_index()
    idx = d.index.tz_convert(IST)
    mins = (idx.hour * 60 + idx.minute).to_numpy()
    keep = (mins >= 555) & (mins <= 930)
    if not keep.any():
        return None
    dk = (idx.year * 10000 + idx.month * 100 + idx.day).to_numpy()[keep]
    df = pd.DataFrame({
        "dk": dk, "m": mins[keep],
        "o": d["Open"].to_numpy(float)[keep], "h": d["High"].to_numpy(float)[keep],
        "l": d["Low"].to_numpy(float)[keep], "c": d["Close"].to_numpy(float)[keep],
        "v": d["Volume"].to_numpy(float)[keep],
    })
    return df


def _day_bounds(dk):
    chg = np.r_[True, dk[1:] != dk[:-1]]
    s = np.flatnonzero(chg)
    e = np.r_[s[1:], len(dk)]
    return s, e


def load_nifty_gaps():
    df = _bars(os.path.join(CACHE, "__NIFTY50__.pkl"))
    dk = df["dk"].to_numpy(); o = df["o"].to_numpy(); c = df["c"].to_numpy()
    m = df["m"].to_numpy()
    s, e = _day_bounds(dk)
    out = {}
    for k in range(1, len(s)):
        if m[s[k]] != T_OPEN:
            continue
        out[int(dk[s[k]])] = o[s[k]] / c[e[k - 1] - 1] - 1.0
    return out


def load_events(stride=1):
    files = sorted(f for f in glob.glob(os.path.join(CACHE, "*.pkl"))
                   if not f.endswith("__NIFTY50__.pkl"))[::stride]
    ngap = load_nifty_gaps()
    events, n_days_total = [], 0
    for f in files:
        sym = os.path.basename(f)[:-4]
        df = _bars(f)
        if df is None:
            continue
        df["pv"] = (df["h"] + df["l"] + df["c"]) / 3.0 * df["v"]
        g = df.groupby("dk", sort=False)
        cv = g["v"].cumsum().to_numpy()
        cpv = g["pv"].cumsum().to_numpy()
        with np.errstate(invalid="ignore", divide="ignore"):
            vw = np.where(cv > 0, cpv / np.where(cv > 0, cv, 1), np.nan)
        dk = df["dk"].to_numpy(); m = df["m"].to_numpy()
        o = df["o"].to_numpy(); h = df["h"].to_numpy(); l = df["l"].to_numpy()
        c = df["c"].to_numpy(); v = df["v"].to_numpy()
        s, e = _day_bounds(dk)
        turn = np.array([np.sum(c[a:b] * v[a:b]) for a, b in zip(s, e)])
        n_days_total += len(s)
        for k in range(1, len(s)):
            a, b = s[k], e[k]
            if m[a] != T_OPEN:
                continue
            pc = c[e[k - 1] - 1]
            gap = o[a] / pc - 1.0
            if gap > -MIN_GAP_LOAD or gap < -MAX_GAP:
                continue
            d0 = int(dk[a])
            prior = turn[max(0, k - 20):k]
            events.append(dict(
                sym=sym, dk=d0, gap=gap, ngap=ngap.get(d0, np.nan), pc=pc,
                turn20=float(np.median(prior)) if len(prior) >= 5 else np.nan,
                m=m[a:b], o=o[a:b], h=h[a:b], l=l[a:b], c=c[a:b], vw=vw[a:b]))
    return events, len(files), n_days_total


# ─────────────────────────────── signal + trade ──────────────────────────────
def make_trade(ev, cfg):
    X = cfg["gap"]
    if ev["gap"] > -X:
        return None
    if cfg.get("nifty"):
        if not np.isfinite(ev["ngap"]) or (ev["gap"] - ev["ngap"]) > -X:
            return None
    m, o, h, l, c, vw = ev["m"], ev["o"], ev["h"], ev["l"], ev["c"], ev["vw"]
    pc, op = ev["pc"], o[0]
    ref = cfg["ref"]
    n_or = 6 if ref == "or30" else 3
    first_dec = T_OPEN + 5 * n_or          # 09:30 (or15/vwap) or 09:45 (or30) bar start
    lvl = h[m < first_dec].max() if ref in ("or15", "or30") else None
    sig = None
    for i in range(1, len(m)):
        mi = m[i]
        if mi < first_dec:
            continue
        if mi > T_LAST_SIG:
            break
        if ref == "vwap":
            if not (np.isfinite(vw[i]) and np.isfinite(vw[i - 1])):
                continue
            ok = c[i] > vw[i] and c[i - 1] <= vw[i - 1]
        else:
            ok = c[i] > lvl
        if ok:
            sig = i
            break
    if sig is None or c[sig] >= pc:
        return None
    en = sig + 1
    if en >= len(m) or m[en] >= T_SQ:
        return None
    entry = o[en]
    stop = l[:sig + 1].min() * (1.0 - STOP_BUF)
    if entry <= stop:
        return None
    tgt = None
    if cfg["target"] == "g50":
        tgt = op + 0.5 * (pc - op)
    elif cfg["target"] == "g100":
        tgt = pc
    if tgt is not None and tgt < entry * (1.0 + MIN_ROOM):
        return None

    R = entry - stop
    cur = stop
    xpx = reason = None
    xi = None
    for j in range(en, len(m)):
        if m[j] >= T_SQ:
            break
        if l[j] <= cur:
            xpx, reason, xi = min(o[j], cur), "stop", j
            break
        if tgt is not None and h[j] >= tgt:
            xpx, reason, xi = tgt, "target", j
            break
        if cfg.get("trail"):
            if c[j] >= entry + 1.6 * R:
                cur = max(cur, entry + 0.8 * R)
            elif c[j] >= entry + 1.0 * R:
                cur = max(cur, entry)
    if xpx is None:
        k = np.flatnonzero(m >= T_SQ)
        if len(k):
            xi = int(k[0]); xpx = o[xi]
        else:
            xi = int(np.flatnonzero(m < T_SQ)[-1]); xpx = c[xi]
        reason = "eod"

    shares = int(NOTIONAL / entry)
    if shares < 1:
        return None
    ef = entry * (1.0 + SLIP)
    xf = xpx * (1.0 - SLIP)
    ch = calculate_intraday_charges(ef, xf, shares)["total"]
    return dict(sym=ev["sym"], dk=ev["dk"], gap=round(ev["gap"], 5),
                ngap=round(float(ev["ngap"]), 5) if np.isfinite(ev["ngap"]) else None,
                sig_min=int(m[sig]), entry_min=int(m[en]), exit_min=int(m[xi]),
                entry=round(entry, 4), stop=round(stop, 4),
                target=round(tgt, 4) if tgt is not None else None,
                exit=round(float(xpx), 4), reason=reason, shares=shares,
                risk_pct=round(R / entry * 100, 3),
                gross=round((xpx - entry) * shares, 2),
                charges=round(ch, 2),
                net=round((xf - ef) * shares - ch, 2),
                turn20=ev["turn20"])


def portfolio(trades):
    """Engine constraints: 3 concurrent, 4 entries/day, -2% daily realized loss halt."""
    by = {}
    for t in trades:
        by.setdefault(t["dk"], []).append(t)
    taken = []
    for d in sorted(by):
        cands = sorted(by[d], key=lambda t: (t["entry_min"], t["gap"], t["sym"]))
        open_pos, closed, n = [], [], 0
        for t in cands:
            if n >= MAX_ENTRIES:
                break
            keep = []
            for p in open_pos:
                (closed if p["exit_min"] < t["entry_min"] else keep).append(p)
            open_pos = keep
            if sum(p["net"] for p in closed) < -DAILY_LOSS_LIMIT:
                break
            if len(open_pos) >= MAX_CONC:
                continue
            open_pos.append(t)
            taken.append(t)
            n += 1
    return taken


# ─────────────────────────────── stats ───────────────────────────────────────
def _split(trades, rng):
    return [t for t in trades if rng[0] <= t["dk"] <= rng[1]]


def stats(trades):
    n = len(trades)
    if n == 0:
        return dict(n=0, win=0, pf=0, net=0, avg=0, gross=0, gross_pf=0, maxdd=0,
                    net_ex_top3=0, avg_gross=0)
    tr = sorted(trades, key=lambda t: (t["dk"], t["exit_min"], t["sym"]))
    net = np.array([t["net"] for t in tr]); gr = np.array([t["gross"] for t in tr])
    gp, gl = net[net > 0].sum(), -net[net < 0].sum()
    ggp, ggl = gr[gr > 0].sum(), -gr[gr < 0].sum()
    eq = np.r_[0.0, np.cumsum(net)]
    dd = float((np.maximum.accumulate(eq) - eq).max())
    top3 = np.sort(net)[-3:].sum() if n >= 3 else net.sum()
    return dict(n=n, win=round(float((net > 0).mean() * 100), 1),
                pf=round(float(gp / gl), 3) if gl > 0 else 99.0,
                net=round(float(net.sum())), avg=round(float(net.mean()), 1),
                gross=round(float(gr.sum())), avg_gross=round(float(gr.mean()), 1),
                gross_pf=round(float(ggp / ggl), 3) if ggl > 0 else 99.0,
                maxdd=round(dd), net_ex_top3=round(float(net.sum() - top3)))


def monthly(trades):
    out = {}
    for t in trades:
        k = f"{t['dk'] // 10000}-{(t['dk'] // 100) % 100:02d}"
        out[k] = out.get(k, 0.0) + t["net"]
    return {k: round(v) for k, v in sorted(out.items())}


def cfg_name(c):
    s = f"gap{c['gap']*100:.1f}_{c['ref']}_{c['target']}"
    if c.get("nifty"):
        s += "_nifty"
    if c.get("trail"):
        s += "_trail"
    return s


def run_cfg(events, cfg):
    allt = [t for t in (make_trade(ev, cfg) for ev in events) if t is not None]
    port = portfolio(allt)
    res = dict(name=cfg_name(cfg), cfg=cfg)
    for lab, rng in (("is", IS_RANGE), ("oos", OOS_RANGE)):
        res[lab] = stats(_split(port, rng))
        res[lab + "_all"] = stats(_split(allt, rng))
    return res, port, allt


def _fmt(s):
    return (f"n={s['n']:4d} win={s['win']:5.1f}% PF={s['pf']:5.2f} net={s['net']:>8,} "
            f"avg={s['avg']:>7.1f} gross0={s['gross']:>8,} DD={s['maxdd']:>7,} exTop3={s['net_ex_top3']:>8,}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stride", type=int, default=1)
    args = ap.parse_args()
    t0 = time.time()
    events, nfiles, ndays = load_events(args.stride)
    print(f"loaded {nfiles} symbols, {ndays} symbol-days, {len(events)} gap-down(>=1.5%) events "
          f"in {time.time()-t0:.1f}s")

    # ── stage 1: core grid (27) ───────────────────────────────────────────────
    results, ports = {}, {}
    grid = [dict(gap=g, ref=r, target=tg, nifty=False, trail=False)
            for g in GAPS for r in REFS for tg in TARGETS]
    print("\n=== STAGE 1: core grid, IS (portfolio-constrained | all-signals) ===")
    for cfg in grid:
        res, port, _ = run_cfg(events, cfg)
        results[res["name"]] = res; ports[res["name"]] = port
        a = res["is_all"]
        print(f"{res['name']:<24} {_fmt(res['is'])} | ALL n={a['n']:4d} PF={a['pf']:5.2f} "
              f"avg={a['avg']:7.1f} avgGross0={a['avg_gross']:7.1f}")

    def eligible(r):
        return r["is"]["n"] >= 40 and r["is"]["pf"] > 1.05 and r["is"]["net"] > 0

    elig = [r for r in results.values() if eligible(r)]
    base = max(elig, key=lambda r: r["is"]["net"]) if elig else \
        max(results.values(), key=lambda r: r["is"]["net"])
    print(f"\nIS-best base config: {base['name']} (eligible configs: {len(elig)}/27)")

    # ── stage 2: overlays on the IS-best base (3) — IS-only adoption ─────────
    print("\n=== STAGE 2: overlays on IS-best base, IS ===")
    chosen = base
    for ov in (dict(nifty=True, trail=False), dict(nifty=False, trail=True),
               dict(nifty=True, trail=True)):
        cfg = dict(base["cfg"], **ov)
        res, port, _ = run_cfg(events, cfg)
        results[res["name"]] = res; ports[res["name"]] = port
        print(f"{res['name']:<30} {_fmt(res['is'])}")
        if eligible(res) and res["is"]["net"] > chosen["is"]["net"]:
            chosen = res
    print(f"\nCHOSEN (IS only): {chosen['name']}")

    # ── plateau: one-step neighbours of the base in the core grid ────────────
    bc = base["cfg"]
    neigh = []
    gi, ti = GAPS.index(bc["gap"]), TARGETS.index(bc["target"])
    for dg in (-1, 1):
        if 0 <= gi + dg < len(GAPS):
            neigh.append(dict(bc, gap=GAPS[gi + dg]))
    for dt in (-1, 1):
        if 0 <= ti + dt < len(TARGETS):
            neigh.append(dict(bc, target=TARGETS[ti + dt]))
    for r in REFS:
        if r != bc["ref"]:
            neigh.append(dict(bc, ref=r))
    print("\n=== PLATEAU (IS net of one-step neighbours of the base) ===")
    plateau = {}
    for nc in neigh:
        nm = cfg_name(nc)
        plateau[nm] = results[nm]["is"]["net"]
        print(f"  {nm:<24} IS net={results[nm]['is']['net']:>8,}  PF={results[nm]['is']['pf']:.2f} "
              f"n={results[nm]['is']['n']}")

    # ── final evaluation of the chosen config ────────────────────────────────
    port = ports[chosen["name"]]
    is_t, oos_t = _split(port, IS_RANGE), _split(port, OOS_RANGE)
    mon = monthly(port)
    print(f"\n=== CHOSEN {chosen['name']} ===")
    print("IS :", _fmt(chosen["is"]))
    print("OOS:", _fmt(chosen["oos"]))
    print("IS  all-signals:", _fmt(chosen["is_all"]))
    print("OOS all-signals:", _fmt(chosen["oos_all"]))
    print("monthly net:", mon)
    reasons = pd.Series([t["reason"] for t in port]).value_counts().to_dict()
    print("exit reasons:", reasons)
    print("risk% median/p90:", np.median([t["risk_pct"] for t in port]) if port else None,
          np.percentile([t["risk_pct"] for t in port], 90) if port else None)

    checks = {
        "net_is>0": chosen["is"]["net"] > 0,
        "net_oos>0": chosen["oos"]["net"] > 0,
        "n_is>=40": chosen["is"]["n"] >= 40,
        "n_oos>=40": chosen["oos"]["n"] >= 40,
        "pf_is>1.05": chosen["is"]["pf"] > 1.05,
        "pf_oos>1.05": chosen["oos"]["pf"] > 1.05,
        "plateau_all_neighbours_is>0": all(v > 0 for v in plateau.values()),
        "months_pos>=4": sum(1 for v in mon.values() if v > 0) >= 4,
        "ex_top3_is>0": chosen["is"]["net_ex_top3"] > 0,
        "ex_top3_oos>0": chosen["oos"]["net_ex_top3"] > 0,
    }
    print("\nPASS checks:", json.dumps(checks, indent=1))
    verdict = "PASS" if all(checks.values()) else "FAIL"
    print("VERDICT:", verdict)

    # diagnostic only (NOT used for selection): how many core configs are OOS-positive
    oos_pos = sum(1 for g in grid if results[cfg_name(g)]["oos"]["net"] > 0)
    is_pos = sum(1 for g in grid if results[cfg_name(g)]["is"]["net"] > 0)
    print(f"\n[diagnostic] core configs net>0: IS {is_pos}/27, OOS {oos_pos}/27")
    print("\n=== OOS of all core configs (diagnostic only, not used for selection) ===")
    for g in grid:
        r = results[cfg_name(g)]
        print(f"{r['name']:<24} OOS {_fmt(r['oos'])} | ALL PF={r['oos_all']['pf']:.2f} "
              f"avgGross0={r['oos_all']['avg_gross']:.1f}")

    out = dict(chosen=chosen["name"], base=base["name"], verdict=verdict, checks=checks,
               plateau=plateau, monthly=mon, exit_reasons=reasons,
               configs_tried=len(results), runtime_s=round(time.time() - t0, 1),
               results={k: {kk: vv for kk, vv in v.items()} for k, v in results.items()})
    with open(os.path.join(OUT_DIR, "results.json"), "w") as fh:
        json.dump(out, fh, indent=1, default=str)
    pd.DataFrame(port).drop(columns=["turn20"]).to_csv(
        os.path.join(OUT_DIR, f"trades_{chosen['name']}.csv"), index=False)
    print(f"\nconfigs tried: {len(results)}; runtime {time.time()-t0:.1f}s; "
          f"wrote results.json + trades_{chosen['name']}.csv")


if __name__ == "__main__":
    main()
