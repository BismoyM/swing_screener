"""
vault_test.py -- run the FROZEN market-neutral long/short spread rule (agents/r2_ls_neutral) on any kit panel.

    HOME=/root/Bismoy_new/bismoy /root/Bismoy_new/bismoy/swing_screener/venv/bin/python3 vault_test.py \
        --panel <kit panel dir> --start YYYY-MM-DD [--end YYYY-MM-DD]

FROZEN RULE (selection.json: t1045_Y3_X3_N1_ks1.5_tgnone; chosen on 2022-11..2024-10 by the prereg fallback
clause because no config was eligible -- the family FAILED its own design test; this file documents it):
  * Decision at the CLOSE of the 10:40 bar (slot 17 = kit.close_slot("1045")), every day, no NIFTY direction gate.
  * n_ret = NIFTY close at slot 17 / NIFTY prior close - 1 (skip the day if not finite).
  * Universe: finite C[d,17], pc, O[d,0] and RVOL; pc > Rs100; med_to >= Rs50 lakh; |O[d,0]/pc - 1| < 20%;
    decision bar H > L. rel = C[d,17]/pc - 1 - n_ret. RVOL = cumv[d,17] / mean cumv[.,17] over the previous 10
    sessions with >= 9 bars by slot 17 (>= 5 sessions, mean > 0).
  * Long candidates: RVOL >= 3, rel >= +3%, day return < +18%; best = highest rel.
    Short candidates: RVOL >= 3, rel <= -3%, day return > -18%; best = lowest rel. Ties: symbol order.
  * Trade only if BOTH sides have a candidate: long the best long, short the best short, Rs99,000 each
    (DEPLOY Rs1.98L / 2), market fill at the OPEN of slot 18 (10:45). Leg skipped if its entry bar is frozen
    (H == L) or entry / ATR% missing.
  * Per-leg stop 1.5 x ATR%(slot 17), capped at 5% (long: max(e*(1-1.5a), e*0.95); short: min(e*(1+1.5a), e*1.05),
    rounded to 2 decimals). No target. Cover at the 15:15 square-off (close of slot 71). kit.sim, costs at
    0.03%/side (headline) and 0.06%/side.
Prints kit.summary (legs), the day-level spread summary, per-12-month blocks from --start (a trailing block shorter
than 31 days is merged into the previous one) with what Rs2L becomes, and kit.monthly; saves the trades CSV here.
"""
import argparse
import os
import sys
import warnings

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
LAB = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, LAB)
import kit  # noqa: E402

FROZEN = dict(t="1045", Y=3.0, X=0.03, N=1, ks=1.5, tg=None)
MIN_PRICE, MIN_TO, MAX_GAP, MAX_DAY_RET, MAX_STOP = 100.0, 50e5, 0.20, 0.18, 0.05
RV_LOOKBACK, RV_MIN = 10, 5
EXIT_SLOT = kit.close_slot("1515")


def rvol_slot(data, k):
    cv = np.asarray(data.cumv[:, k, :], dtype=np.float64)
    present = np.asarray(data.nbar[:, k, :]) >= (k + 1) / 2.0
    hist = np.where(present, cv, np.nan)
    out = np.full((data.D, data.S), np.nan)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        for i in range(data.D):
            lo = max(0, i - RV_LOOKBACK)
            if i == lo:
                continue
            blk = hist[lo:i]
            n = (~np.isnan(blk)).sum(0)
            avg = np.nanmean(blk, axis=0)
            ok = (n >= RV_MIN) & (avg > 0)
            out[i] = np.where(ok, cv[i] / np.where(ok, avg, 1.0), np.nan)
    return out


def candidates(data, rv_all, d, k, X, Y):
    npc, nc = float(data.npc[d]), float(data.NC[d, k])
    if not (np.isfinite(npc) and np.isfinite(nc) and npc > 0):
        return [], [], None
    n_ret = nc / npc - 1.0
    Ck = np.asarray(data.C[d, k], dtype=np.float64)
    pc = np.asarray(data.pc[d], dtype=np.float64)
    O0 = np.asarray(data.O[d, 0], dtype=np.float64)
    Hk = np.asarray(data.H[d, k], dtype=np.float64)
    Lk = np.asarray(data.L[d, k], dtype=np.float64)
    mto = np.asarray(data.med_to[d], dtype=np.float64)
    rv = rv_all[d]
    with np.errstate(all="ignore"):
        r = Ck / pc - 1.0
        gap = O0 / pc - 1.0
        rel = r - n_ret
        base = np.isfinite(Ck) & np.isfinite(pc) & np.isfinite(O0) & np.isfinite(rv)
        base &= pc > MIN_PRICE
        base &= mto >= MIN_TO
        base &= np.abs(gap) < MAX_GAP
        base &= Hk > Lk
        heavy = base & (rv >= Y)
        lo = heavy & (r < MAX_DAY_RET) & (rel > 0) & (rel >= X)
        sh = heavy & (r > -MAX_DAY_RET) & (rel < 0) & (rel <= -X)
    li = np.where(lo)[0]
    li = li[np.argsort(-rel[li], kind="stable")]
    si = np.where(sh)[0]
    si = si[np.argsort(rel[si], kind="stable")]
    return ([(int(i), float(rel[i]), float(rv[i])) for i in li], [(int(i), float(rel[i]), float(rv[i])) for i in si],
            n_ret)


def leg(data, d, s, side, k, notional, ks, tg):
    e = k + 1
    entry = float(data.O[d, e, s])
    a = float(data.atr[d, k, s])
    if not (np.isfinite(entry) and entry > 0 and np.isfinite(a) and a > 0):
        return None
    h, l = float(data.H[d, e, s]), float(data.L[d, e, s])
    if np.isfinite(h) and np.isfinite(l) and not h > l:
        return None
    if side == "long":
        stop = round(max(entry * (1 - ks * a), entry * (1 - MAX_STOP)), 2)
        if stop >= entry:
            return None
        target = entry * (1 + tg * a) if tg else None
    else:
        stop = round(min(entry * (1 + ks * a), entry * (1 + MAX_STOP)), 2)
        if stop <= entry:
            return None
        target = entry * (1 - tg * a) if tg else None
    t = kit.sim(data, d, s, side, e, stop=stop, target=target, notional=notional)
    if t:
        t.update(entry_slot=int(e), dec_slot=int(k), stop0=stop, atr_pct=round(a, 5))
    return t


def run(data, day_idx, cfg=FROZEN):
    k = kit.close_slot(cfg["t"])
    rv_all = rvol_slot(data, k)
    rows = []
    for d in day_idx:
        longs, shorts, n_ret = candidates(data, rv_all, d, k, cfg["X"], cfg["Y"])
        n = min(cfg["N"], len(longs), len(shorts))
        if n == 0:
            continue
        notional = kit.DEPLOY / (2 * n)
        for side, picks in (("long", longs[:n]), ("short", shorts[:n])):
            for rank, (s, rel, rv) in enumerate(picks, 1):
                t = leg(data, d, s, side, k, notional, cfg["ks"], cfg["tg"])
                if t:
                    t.update(rank=rank, n_pairs=n, rel=round(rel, 5), rvol=round(rv, 2), n_ret=round(n_ret, 5))
                    rows.append(t)
    return pd.DataFrame(rows)


def day_frame(tr):
    g = tr.groupby("date")
    return pd.DataFrame({"net_0.0003": g["net_0.0003"].sum(), "net_0.0006": g["net_0.0006"].sum(),
                         "legs": g.size()}).reset_index()


def blocks(tr, start, end):
    """Consecutive 12-month blocks from start; a trailing block shorter than 31 days merges into the previous."""
    s0 = pd.Timestamp(start)
    e0 = pd.Timestamp(end)
    edges = [s0]
    while edges[-1] + pd.DateOffset(months=12) <= e0:
        edges.append(edges[-1] + pd.DateOffset(months=12))
    if edges[-1] < e0 + pd.Timedelta(days=1):
        edges.append(e0 + pd.Timedelta(days=1))
    if len(edges) >= 3 and (edges[-1] - edges[-2]).days < 31:
        edges.pop(-2)
    dts = pd.to_datetime(tr["date"])
    rows = []
    for a, b in zip(edges[:-1], edges[1:]):
        g = tr[(dts >= a) & (dts < b)]
        if len(g) == 0:
            rows.append(dict(block=f"{a.date()}..{(b - pd.Timedelta(days=1)).date()}", legs=0, days=0, leg_win=0.0,
                             day_win=0.0, net=0, net_2x=0, months_pos="0/0", end_on_2L=round(kit.CAPITAL)))
            continue
        dfr = day_frame(g)
        mon = g.assign(m=g["date"].str[:7]).groupby("m")["net_0.0003"].sum()
        net = float(g["net_0.0003"].sum())
        rows.append(dict(block=f"{a.date()}..{(b - pd.Timedelta(days=1)).date()}", legs=len(g), days=len(dfr),
                         leg_win=round(100 * float((g["net_0.0003"] > 0).mean()), 1),
                         day_win=round(100 * float((dfr["net_0.0003"] > 0).mean()), 1),
                         net=round(net), net_2x=round(float(g["net_0.0006"].sum())),
                         months_pos=f"{int((mon > 0).sum())}/{len(mon)}", end_on_2L=round(kit.CAPITAL + net)))
    return pd.DataFrame(rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--panel", required=True)
    ap.add_argument("--start", required=True)
    ap.add_argument("--end", default=None)
    ap.add_argument("--out", default=None, help="trades CSV path (default: next to this file)")
    a = ap.parse_args()
    data = kit.load(a.panel)
    end = a.end or data.dates[-1]
    idx = [i for i, x in enumerate(data.dates) if a.start <= x <= end]
    if not idx:
        sys.exit("no trading days in the requested window")
    print(f"panel {a.panel}: {data.D} days {data.dates[0]}..{data.dates[-1]}, {data.S} syms; "
          f"window {data.dates[idx[0]]}..{data.dates[idx[-1]]} ({len(idx)} sessions)")
    print("frozen rule:", FROZEN)
    tr = run(data, idx)
    tag = os.path.basename(os.path.normpath(a.panel))
    out = a.out or os.path.join(HERE, f"vault_trades_{tag}_{a.start}_{end}.csv")
    tr.to_csv(out, index=False)
    if len(tr) == 0:
        print("no trades")
        return
    pd.set_option("display.width", 200)
    print("\nkit.summary (legs = trades), 0.03%/side; net_2x = 0.06%/side:")
    print(kit.summary(tr))
    dfr = day_frame(tr)
    print("day-level spread (both legs together):", kit.summary(dfr))
    for side in ("long", "short"):
        print(f"{side} legs:", kit.summary(tr[tr["side"] == side]))
    print("exit reasons:", tr["reason"].value_counts().to_dict())
    print("\nper 12-month block (Rs2L -> end_on_2L; fixed Rs1.98L deployed per day, not compounded):")
    print(blocks(tr, a.start, end).to_string(index=False))
    print("\nmonthly (legs):")
    print(kit.monthly(tr).to_string())
    print(f"\ntrades saved: {out}")


if __name__ == "__main__":
    main()
