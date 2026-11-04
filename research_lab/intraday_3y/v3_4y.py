"""
v3_4y.py -- the existing 70%-win-rate candidate "ropen+ / open strength" (intraday_v3.py, research in
../intraday_hwr_meanrev) re-run, rule unchanged, on 4 years of Angel 5-minute data.

That study saw only 2026-03-18..2026-09-18 (k=2: 244 trades, 70.49% win, +Rs46,448). Everything from
2022-11 to 2026-03-17 and after 2026-09-18 is out of sample for it -- the rule is fixed, nothing is tuned.

Rule (intraday_v3.py): at 10:15 (close of the 10:10 bar) rank liquid names by return since the 09:15 open,
buy the top 2 (Rs1L each). Target = entry x (1 + 0.25 x prevRange) sells 50%; stop = max(entry x (1 - 0.8 x
prevRange), entry x 0.95); once the first half fills the runner's stop moves to breakeven; the rest exits
at the 15:10 bar close. prevRange = prior session (high - low) / close. Universe: prior close > Rs100,
median over the prior 10 sessions of each session's mean 5-min turnover >= Rs50 lakh (>= 3 sessions),
|gap| <= 20%. Stop checked before target in a bar (stop wins ties); gaps fill at the bar open.
Costs exactly as final.book_side: one buy + up to two sell orders, engine charges, slippage per side.

Entry variants: "close" = the 10:15 close (as originally backtested -- optimistic, nobody trades the
closing print); "open" = the 10:15 bar's OPEN (the next tradeable price, used for every other family).

  HOME=/root/Bismoy_new/bismoy ../../venv/bin/python3 v3_4y.py
"""
import os
import sys
import warnings

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import kit                                                    # noqa: E402
import intraday_paper_engine as eng                           # noqa: E402

DEC, ENTRY_OPEN, LAST = kit.close_slot("1015"), kit.slot("1015"), kit.close_slot("1515")
K, NOTIONAL, T1, STOP, FRAC, DISASTER = 2, 100_000.0, 0.25, 0.8, 0.5, 0.05


def prep(data):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        D, S = data.D, data.S
        day_h = np.full((D, S), np.nan, dtype=np.float32)
        day_l = np.full((D, S), np.nan, dtype=np.float32)
        sess_to = np.full((D, S), np.nan, dtype=np.float32)
        for d in range(D):
            h, l, c, v = data.H[d], data.L[d], data.C[d], data.V[d]
            day_h[d], day_l[d] = np.nanmax(h, axis=0), np.nanmin(l, axis=0)
            sess_to[d] = np.nanmean(c * v, axis=0)
        prev_range = np.full((D, S), np.nan, dtype=np.float32)
        prev_range[1:] = (day_h[:-1] - day_l[:-1]) / data.pc[1:]
        med_to = np.full((D, S), np.nan, dtype=np.float32)
        for d in range(D):
            blk = sess_to[max(0, d - 10):d]
            if len(blk) >= 3:
                ok = (~np.isnan(blk)).sum(0) >= 3
                med_to[d] = np.where(ok, np.nanmedian(blk, axis=0), np.nan)
    return prev_range, med_to


def book(entry, px1, rest, t1done, slip):
    shares = max(np.floor(NOTIONAL / entry), 1.0)
    sh1 = np.floor(shares * FRAC) if t1done else 0.0
    sh2 = shares - sh1
    ef, f1, f2 = entry * (1 + slip), (px1 * (1 - slip) if t1done else 0.0), rest * (1 - slip)
    ev, xv = ef * shares, f1 * sh1 + f2 * sh2
    turnover = ev + xv
    brk = min(eng._INTR_BROKERAGE_PCT * ev, eng._INTR_BROKERAGE_MAX)
    brk += min(eng._INTR_BROKERAGE_PCT * f1 * sh1, eng._INTR_BROKERAGE_MAX) if sh1 > 0 else 0.0
    brk += min(eng._INTR_BROKERAGE_PCT * f2 * sh2, eng._INTR_BROKERAGE_MAX) if sh2 > 0 else 0.0
    exch, ipft = eng._INTR_EXCHANGE_PCT * turnover, eng._INTR_IPFT_PCT * turnover
    charges = (brk + eng._INTR_STT_PCT * xv + exch + ipft + eng._INTR_SEBI_PCT * turnover
               + eng._INTR_STAMP_PCT * ev + eng._INTR_GST_PCT * (brk + exch + ipft))
    return (xv - ev) - charges, shares


def simulate(data, d, s, entry, first_slot):
    t1 = entry * (1 + T1 * prev_range_g[d, s])
    stop = max(entry * (1 - STOP * prev_range_g[d, s]), entry * (1 - DISASTER))
    cur, t1done, px1, rest = stop, False, None, None
    last_close = None
    for j in range(first_slot, LAST + 1):
        o, h, l, c = float(data.O[d, j, s]), float(data.H[d, j, s]), float(data.L[d, j, s]), float(data.C[d, j, s])
        if not np.isfinite(c):
            continue
        if l <= cur:
            rest = o if o < cur else cur
            break
        if not t1done and h >= t1:
            px1, t1done, cur = (o if o > t1 else t1), True, entry
        last_close = c
    if rest is None:
        if last_close is None:
            return None
        rest = last_close
    return px1, rest, t1done


def run(data, days, entry_mode):
    rows = []
    k = DEC
    for d in days:
        o0, c, pc = data.O[d, 0], data.C[d, k], data.pc[d]
        with np.errstate(all="ignore"):
            ropen, gap = c / o0 - 1, o0 / pc - 1
            ok = (np.isfinite(ropen) & np.isfinite(pc) & (pc > 100) & (med_to_g[d] >= 50e5)
                  & (np.abs(gap) <= 0.20) & (prev_range_g[d] > 0))
        idx = np.where(ok)[0]
        if not len(idx):
            continue
        pick = idx[np.argsort(-ropen[idx], kind="stable")[:K]]
        for s in pick:
            if entry_mode == "close":
                entry, first = float(c[s]), k + 1
            else:
                entry, first = float(data.O[d, ENTRY_OPEN, s]), ENTRY_OPEN
            if not np.isfinite(entry) or entry <= 0:
                continue
            r = simulate(data, d, s, entry, first)
            if r is None:
                continue
            px1, rest, t1done = r
            row = dict(date=data.dates[d], sym=data.syms[s], entry=entry, t1=bool(t1done), rest=rest,
                       ropen=float(ropen[s]))
            for sl in kit.SLIPS:
                row[f"net_{sl}"] = book(entry, px1 if t1done else 0.0, rest, t1done, sl)[0]
            gross_px = FRAC * px1 + (1 - FRAC) * rest if t1done else rest
            row["gross"] = (gross_px - entry) * np.floor(NOTIONAL / entry)
            rows.append(row)
    return pd.DataFrame(rows)


def years(tr):
    d = pd.to_datetime(tr["date"])
    key = np.where(d.dt.month >= 11, d.dt.year + 1, d.dt.year)
    out = []
    for y in sorted(set(key)):
        t = tr[key == y]
        s = kit.summary(t)
        out.append(dict(year=f"Nov{y - 1}-Oct{y}", trades=s["n"], win=s["win"], net=s["net"], net_2x=s["net_2x"],
                        months_pos=s["months_pos"], end_value_on_2L=round(200_000 + s["net"])))
    return pd.DataFrame(out).set_index("year")


if __name__ == "__main__":
    data = kit.load()
    prev_range_g, med_to_g = prep(data)
    pd.set_option("display.width", 220)
    orig = [i for i, x in enumerate(data.dates) if "2026-03-18" <= x <= "2026-09-18"]
    allp = [i for i, x in enumerate(data.dates) if x >= "2022-11-01"]
    for mode in ("close", "open"):
        tr_o = run(data, orig, mode)
        print(f"[{mode}] original window 2026-03-18..09-18 (study: 244 trades, 70.49% win, +46,448): {kit.summary(tr_o)}")
        tr = run(data, allp, mode)
        tr.to_csv(os.path.join(HERE, f"v3_trades_{mode}.csv"), index=False)
        print(f"[{mode}] 4 years 2022-11..2026-11: {kit.summary(tr)}")
        for p in kit.PERIODS:
            print(f"   {p:8s} {kit.summary(tr[(tr.date >= kit.PERIODS[p][0]) & (tr.date <= kit.PERIODS[p][1])])}")
        print(years(tr).to_string())
        print()
