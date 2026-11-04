"""
vcore.py -- INDEPENDENT re-implementation (verifier) of the claimed 'weakness_short' rule,
written from the plain-English rule text only, using kit.py primitives (load, sim, summary).
Does NOT import or copy the researcher's code.

Rule (as claimed):
  decision at the CLOSE of slot k (default 11 = 10:10-10:15 bar); gate NIFTY ret since prior close < 0;
  universe: pc > 100, med_to >= 50e5, |O0/pc-1| < 0.20, C/pc-1 > -0.18, H[k] > L[k], finite C, pc, O0, RVOL;
  rel = (C/pc-1) - n_ret <= -X; RVOL >= Y (RVOL = cumv[d,k] / mean cumv[d',k] over the previous 10 sessions
  with nbar[d',k] >= (k+1)/2, need >= 5 such sessions and mean > 0);
  pick the top-N most negative rel; no substitute; short at OPEN of slot k+1 (skip frozen H==L entry bar,
  skip missing price/ATR); stop = round(min(e*(1+kATR*atr), e*1.05), 2); target = e*(1 - tgt*atr);
  exit at the close of the 15:10 bar; size 1.98L / N.
"""
import math
import os
import sys

import numpy as np
import pandas as pd

LAB = "/root/Bismoy_new/bismoy/swing_screener/research_lab/intraday_3y"
sys.path.insert(0, LAB)
import kit  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
SQ = kit.close_slot("1515")          # 71

_DATA = None
_RV = {}


def data():
    global _DATA
    if _DATA is None:
        _DATA = kit.load()
    return _DATA


def rvol_table(k, lookback=10, min_sess=5, frac=0.5):
    """(D, S) RVOL at slot k, built only from days < d (window of `lookback` prior sessions)."""
    key = (k, lookback, min_sess, frac)
    if key in _RV:
        return _RV[key]
    dt = data()
    cv = np.asarray(dt.cumv[:, k, :], dtype=np.float64)          # (D, S) small
    nb = np.asarray(dt.nbar[:, k, :], dtype=np.float64)
    present = nb >= (k + 1) * frac
    hist = np.where(present, cv, np.nan)
    D, S = cv.shape
    out = np.full((D, S), np.nan)
    with np.errstate(all="ignore"):
        for d in range(D):
            lo = max(0, d - lookback)
            if d - lo <= 0:
                continue
            blk = hist[lo:d]
            n = (~np.isnan(blk)).sum(0)
            sm = np.nansum(blk, 0)
            avg = np.where(n > 0, sm / np.maximum(n, 1), np.nan)
            ok = (n >= min_sess) & (avg > 0)
            out[d] = np.where(ok, cv[d] / np.where(ok, avg, 1.0), np.nan)
    _RV[key] = out
    return out


def candidates(d, k=11, X=0.03, Y=3.0, gate="down", minpx=100.0, minto=50e5, rv_lookback=10):
    """List of (s, rel, rvol, n_ret), most negative rel first. Uses slots <= k of day d + earlier days."""
    dt = data()
    npc, nck = float(dt.npc[d]), float(dt.NC[d, k])
    if not (np.isfinite(npc) and np.isfinite(nck)):
        return []
    n_ret = nck / npc - 1.0
    if gate == "down" and not (n_ret < 0):
        return []
    if gate == "up" and not (n_ret > 0):
        return []
    C = np.asarray(dt.C[d, k], dtype=np.float64)
    H = np.asarray(dt.H[d, k], dtype=np.float64)
    L = np.asarray(dt.L[d, k], dtype=np.float64)
    pc = np.asarray(dt.pc[d], dtype=np.float64)
    O0 = np.asarray(dt.O[d, 0], dtype=np.float64)
    mto = np.asarray(dt.med_to[d], dtype=np.float64)
    rv = rvol_table(k, lookback=rv_lookback)[d]
    with np.errstate(all="ignore"):
        r = C / pc - 1.0
        gap = O0 / pc - 1.0
        rel = r - n_ret
        ok = (np.isfinite(C) & np.isfinite(pc) & np.isfinite(O0) & np.isfinite(rv) & (pc > minpx)
              & (mto >= minto) & (np.abs(gap) < 0.20) & (r > -0.18) & (H > L)
              & (rel <= -X) & (rv >= Y))
    idx = sorted(np.where(ok)[0].tolist(), key=lambda i: rel[i])
    return [(int(i), float(rel[i]), float(rv[i]), float(n_ret)) for i in idx]


def trade(d, s, k=11, katr=2.0, tgt=1.0, entry_slot=None, notional=kit.DEPLOY, cap=0.05, atr_slot=None,
          simfn=None):
    dt = data()
    e = k + 1 if entry_slot is None else entry_slot
    a_slot = k if atr_slot is None else atr_slot
    entry = float(dt.O[d, e, s])
    if not (np.isfinite(entry) and entry > 0):
        return None, "noentry"
    if float(dt.H[d, e, s]) == float(dt.L[d, e, s]):
        return None, "frozen"
    a = float(dt.atr[d, a_slot, s])
    if not (np.isfinite(a) and a > 0):
        return None, "noatr"
    stop = round(min(entry * (1 + katr * a), entry * (1 + cap)), 2)
    target = entry * (1 - tgt * a) if tgt else None
    f = simfn or kit.sim
    t = f(dt, d, s, "short", e, stop=stop, target=target, notional=notional)
    if t is None:
        return None, "sim_none"
    t.update(stop0=stop, target0=(round(target, 2) if target else None), atr_pct=round(a, 5))
    return t, "ok"


def run(day_idx, k=11, X=0.03, Y=3.0, katr=2.0, tgt=1.0, top=1, gate="down", entry_delay=0, minpx=100.0,
        minto=50e5, rv_lookback=10, cap=0.05, simfn=None, size_split=True):
    rows, skips = [], {}
    for d in day_idx:
        c = candidates(d, k, X, Y, gate=gate, minpx=minpx, minto=minto, rv_lookback=rv_lookback)[:top]
        if not c:
            continue
        n = len(c) if size_split else top
        for rank, (s, rel, rv, nr) in enumerate(c, 1):
            t, why = trade(d, s, k=k, katr=katr, tgt=tgt, entry_slot=k + 1 + entry_delay,
                           notional=kit.DEPLOY / n, cap=cap, simfn=simfn)
            if t is None:
                skips[why] = skips.get(why, 0) + 1
                continue
            t.update(rank=rank, n_picks=len(c), rel=round(rel, 5), rvol=round(rv, 3), n_ret=round(nr, 5),
                     dec_slot=k)
            rows.append(t)
    tr = pd.DataFrame(rows)
    tr.attrs["skips"] = skips
    return tr


def period(name):
    return kit.days(data(), name)


def summ(tr, slip=0.0003):
    s = kit.summary(tr, slip=slip)
    if tr is not None and len(tr):
        s["gross_bps"] = round(float(tr["ret_bps"].mean()), 1)
        s["reasons"] = tr["reason"].value_counts().to_dict()
    return s


# ---------------------------------------------------------------- an independent simulator (cross-check)
def sim_strict(dt, d, s, side, entry_slot, stop=None, target=None, exit_slot=None, notional=kit.DEPLOY,
               target_mode="touch", tick=0.05, target_on_entry_bar=True, entry_price=None, **kw):
    """Short-only re-implementation of the bar walk, with switchable target-fill realism:
       target_mode 'touch'   : fill when low <= target (as kit.sim)
                   'through' : fill only when low <= target - tick (price traded THROUGH the limit)
    Stop wins a bar touching both; gap-through stop fill = max(stop, open) after the entry bar."""
    assert side == "short"
    exit_slot = SQ if exit_slot is None else exit_slot
    e_raw = float(dt.O[d, entry_slot, s]) if entry_price is None else float(entry_price)
    if not np.isfinite(e_raw) or e_raw <= 0:
        return None
    sh = int(notional // e_raw)
    if sh < 1:
        return None
    x, why, xs, lastc = None, None, None, None
    for j in range(entry_slot, exit_slot + 1):
        o, h, l, c = (float(dt.O[d, j, s]), float(dt.H[d, j, s]), float(dt.L[d, j, s]), float(dt.C[d, j, s]))
        if not np.isfinite(c):
            continue
        if stop is not None and h >= stop:
            x = max(stop, o) if (j > entry_slot and np.isfinite(o)) else stop
            why, xs = "stop", j
            break
        if target is not None and (j > entry_slot or target_on_entry_bar):
            hit = (l <= target) if target_mode == "touch" else (l <= target - tick + 1e-9)
            if hit:
                # a gap-down open below the target fills at the (better) open only for touch-mode; keep target
                x, why, xs = target, "target", j
                break
        lastc = c
    if x is None:
        if lastc is None:
            return None
        x, why, xs = lastc, "eod", exit_slot
    row = dict(date=dt.dates[d], sym=dt.syms[s], side="short", entry=round(e_raw, 2), exit=round(float(x), 2),
               shares=sh, reason=why, exit_slot=int(xs), gross=-sh * (x - e_raw), ret_bps=-1e4 * (x / e_raw - 1))
    from intraday_paper_engine import calculate_intraday_charges
    for sl in kit.SLIPS:
        sf, bf = e_raw * (1 - sl), x * (1 + sl)
        row[f"net_{sl}"] = sh * (sf - bf) - calculate_intraday_charges(bf, sf, sh)["total"]
    return row
