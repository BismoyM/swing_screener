"""a6_execution.py -- execution-cost realism checks for the chosen config:
  (1) price drift between the ranking price (10:10 bar close) and the fill (10:15 bar open) for picks
  (2) entry latency: same ranking, fill one bar later (10:20 open) -- an upper bound on live latency
  (3) Corwin-Schultz spread estimate (5-min H/L pairs) for picked names at entry and at the 15:10 exit,
      vs the 0.03%/side (= 6 bps round-trip spread) assumption -- indicative only
  (4) live sizing incl. the paper pool's current cash (Rs168,939 read read-only from the ledger)
"""
import math
import numpy as np
import pandas as pd
import vlib as V
from vlib import L, calculate_intraday_charges

D = V.data()
c = V.cfg()
dec = L.DEC_SLOTS["1015"]
e = dec + 1


def cs_spread(h1, l1, h2, l2):
    beta = math.log(h1 / l1) ** 2 + math.log(h2 / l2) ** 2
    gam = math.log(max(h1, h2) / min(l1, l2)) ** 2
    k = 3 - 2 * math.sqrt(2)
    alpha = (math.sqrt(2 * beta) - math.sqrt(beta)) / k - math.sqrt(gam / k)
    s = 2 * (math.exp(alpha) - 1) / (1 + math.exp(alpha))
    return max(s, 0.0)


def sim_offset(d, s, off=0, slip=0.0003, sizing="fixed", cash=None):
    ee = e + off
    entry_raw = float(D.O[d, ee, s])
    if not np.isfinite(entry_raw):
        return None
    a = float(D.atr_pct[d, dec, s])
    stop = max(entry_raw * (1 - L.DISASTER_STOP), entry_raw * (1 - 3 * a))
    if stop >= entry_raw:
        return None
    if sizing == "fixed":
        sh = int(66000 // entry_raw)
    else:
        sh = min(int(2000 / (entry_raw - stop)), int(66000 / entry_raw))
        if cash is not None:
            sh = min(sh, int(cash / entry_raw))
    if sh < 1:
        return None
    R = entry_raw - stop
    exit_raw = last = None
    for j in range(ee, L.SQ_SLOT + 1):
        o, h, l, cc = D.O[d, j, s], D.H[d, j, s], D.L[d, j, s], D.C[d, j, s]
        if np.isnan(cc):
            continue
        if l <= stop:
            exit_raw = min(stop, o) if not np.isnan(o) else stop
            break
        last = cc
        if cc >= entry_raw + 1.6 * R:
            stop = max(stop, entry_raw + 0.8 * R)
        elif cc >= entry_raw + R:
            stop = max(stop, entry_raw)
    if exit_raw is None:
        if last is None:
            return None
        exit_raw = float(last)
    ef, xf = entry_raw * (1 + slip), exit_raw * (1 - slip)
    ch = calculate_intraday_charges(ef, xf, sh)["total"]
    return dict(net=sh * (xf - ef) - ch, notional=sh * entry_raw, date=D.dates[d])


for split in ("IS", "OOS"):
    dl = V.days(split)
    gaps, cs_in, cs_out, cs_univ = [], [], [], []
    for d in dl:
        for s in L.pick(D, d, c):
            gaps.append(1e4 * (D.O[d, e, s] / D.C[d, dec, s] - 1))
            vals = [D.H[d, dec, s], D.L[d, dec, s], D.H[d, e, s], D.L[d, e, s]]
            if np.all(np.isfinite(vals)) and min(vals) > 0:
                cs_in.append(1e4 * cs_spread(*vals))
            vals = [D.H[d, 70, s], D.L[d, 70, s], D.H[d, 71, s], D.L[d, 71, s]]
            if np.all(np.isfinite(vals)) and min(vals) > 0:
                cs_out.append(1e4 * cs_spread(*vals))
        ok = (D.med_to[d] >= L.MIN_MED_TURNOVER) & (D.pc[d] > L.MIN_PRICE)
        for s in np.where(ok)[0][::5]:
            vals = [D.H[d, dec, s], D.L[d, dec, s], D.H[d, e, s], D.L[d, e, s]]
            if np.all(np.isfinite(vals)) and min(vals) > 0:
                cs_univ.append(1e4 * cs_spread(*vals))
    print(f"{split}: picks' 10:10-close -> 10:15-open drift: mean {np.mean(gaps):+.1f} bps, median {np.median(gaps):+.1f}")
    print(f"{split}: Corwin-Schultz spread (bps), median [mean]: picks@entry {np.median(cs_in):.1f} [{np.mean(cs_in):.1f}], "
          f"picks@15:10 exit {np.median(cs_out):.1f} [{np.mean(cs_out):.1f}], universe@entry {np.median(cs_univ):.1f}; "
          f"model assumes 6.0 bps round-trip spread (0.03%/side)")
    for off, tag in ((0, "fill 10:15 open (lab)"), (1, "fill 10:20 open (+5 min latency)")):
        for sl in (0.0003, 0.0006):
            rows = [sim_offset(d, s, off, sl) for d in dl for s in L.pick(D, d, c)]
            tr = pd.DataFrame([r for r in rows if r is not None])
            ds = V.daily_series(tr, split)
            print(f"   {tag:<34} slip {100*sl:.2f}%: net {tr.net.sum():>8,.0f}  t_day {ds.mean()/(ds.std(ddof=1)/math.sqrt(len(ds))):5.2f}")
    # live sizing with the ledger's current cash, positions opened in rank order
    for sl in (0.0003, 0.0006):
        rows = []
        for d in dl:
            cash = 168_939.0
            for s in L.pick(D, d, c):
                r = sim_offset(d, s, 0, sl, sizing="live", cash=cash)
                if r is not None:
                    cash -= r["notional"]
                    rows.append(r)
        tr = pd.DataFrame(rows)
        ds = V.daily_series(tr, split)
        print(f"   live sizing + current cash Rs168,939, slip {100*sl:.2f}%: net {tr.net.sum():>8,.0f}  "
              f"t_day {ds.mean()/(ds.std(ddof=1)/math.sqrt(len(ds))):5.2f}  mean notional {tr.notional.mean():,.0f}")
