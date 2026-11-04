"""
ob_core.py -- "oversold bounce" intraday mean-reversion family (LONG ONLY) on the shared kit panel.

One decision per day: scan the bar CLOSES from 11:00 (slot 20) to 14:00 (slot 56). At the FIRST bar where at
least one liquid name qualifies, buy the top 2 qualifiers (most stretched below VWAP, in ATR units) at the
OPEN of the next bar; Rs1.98L split equally over the picks; stop / target fixed at the decision; exit 15:15
(close of the 15:10 bar) via kit.sim. Nothing after slot k of day d is used to decide.

Features at the close of slot k (day d), all from slots <= k of day d plus prior-session values:
  ret    C_k / pc - 1                         (pc = prior session's last 5-min close)
  nret   NIFTY NC_k / npc - 1
  vwap   session VWAP 09:15..k on typical price (H+L+C)/3
  z      (C_k / vwap_k - 1) / atr_k           (stretch below VWAP in ATR units; atr = kit atr, fraction)
  rsi    Wilder RSI(14) of the day's 5-min closes (changes from slot 1 on; seeded with the mean of the
         first 14 changes, defined from slot 14)
  dlow   lowest low 09:15..k
Universe / guards: med_to >= 50e5, pc > 100, |09:15 open / pc - 1| < 20 %, ret > -15 % (lower-circuit
guard), decision bar finite with H > L, traded >= 80 % of the bars so far.
"""
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
LAB = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, LAB)
import kit  # noqa: E402

K0, K1 = kit.close_slot("1100"), kit.close_slot("1400")       # 20 .. 56 (decision bar closes)
MIN_TO, MIN_PX, MAX_GAP, MIN_RET = 50e5, 100.0, 0.20, -0.15
MAX_STOP_FRAC = 0.05
NIFTY_MIN = -0.005


def day_features(data, d):
    """Per-day feature arrays (75, S) + per-symbol masks. Uses day d's own bars and prior-day pc/med_to."""
    O = np.asarray(data.O[d], dtype=np.float64)
    H = np.asarray(data.H[d], dtype=np.float64)
    L = np.asarray(data.L[d], dtype=np.float64)
    C = np.asarray(data.C[d], dtype=np.float64)
    V = np.asarray(data.V[d], dtype=np.float64)
    atr = np.asarray(data.atr[d], dtype=np.float64)
    nbar = np.asarray(data.nbar[d], dtype=np.float64)
    pc = np.asarray(data.pc[d], dtype=np.float64)
    mto = np.asarray(data.med_to[d], dtype=np.float64)
    npc = float(data.npc[d])
    NC = np.asarray(data.NC[d], dtype=np.float64)
    with np.errstate(all="ignore"):
        tp = (H + L + C) / 3.0
        v = np.where(np.isfinite(V) & np.isfinite(tp), V, 0.0)
        ctpv = np.cumsum(np.where(v > 0, tp, 0.0) * v, axis=0)
        cv = np.cumsum(v, axis=0)
        vwap = np.where(cv > 0, ctpv / cv, np.nan)
        ret = C / pc[None, :] - 1.0
        z = (C / vwap - 1.0) / atr
        dlow = np.fmin.accumulate(np.where(np.isfinite(L), L, np.inf), axis=0)
        dlow = np.where(np.isfinite(dlow), dlow, np.nan)
        nret = NC / npc - 1.0 if np.isfinite(npc) and npc > 0 else np.full(NC.shape, np.nan)
        # RSI(14), Wilder, within the day
        cf = pd.DataFrame(C).ffill().values
        ch = np.diff(cf, axis=0)                         # (74, S): change into slot t = ch[t-1]
        ch = np.where(np.isfinite(ch), ch, 0.0)
        g, l_ = np.maximum(ch, 0.0), np.maximum(-ch, 0.0)
        rsi = np.full(C.shape, np.nan)
        ag, al = g[:14].mean(0), l_[:14].mean(0)          # changes into slots 1..14
        for t in range(14, C.shape[0]):
            if t > 14:
                ag = (ag * 13.0 + g[t - 1]) / 14.0
                al = (al * 13.0 + l_[t - 1]) / 14.0
            rs_ok = al > 0
            rsi[t] = np.where(rs_ok, 100.0 - 100.0 / (1.0 + ag / np.where(rs_ok, al, 1.0)),
                              np.where(ag > 0, 100.0, 50.0))
        base = (np.isfinite(pc) & (pc > MIN_PX) & np.isfinite(mto) & (mto >= MIN_TO)
                & np.isfinite(O[0]) & (np.abs(O[0] / pc - 1.0) < MAX_GAP))
    return dict(O=O, H=H, L=L, C=C, atr=atr, nbar=nbar, vwap=vwap, ret=ret, z=z, dlow=dlow, rsi=rsi,
                nret=nret, base=base)


TRIGGERS = ("V2", "V3", "R25")


def qualify(f, k, trig, X, confirm="none"):
    """Boolean mask (S,) of names qualifying at the close of slot k.
    confirm: "none" | "green" (decision bar closes above its open: C_k > O_k)."""
    if not (np.isfinite(f["nret"][k]) and f["nret"][k] > NIFTY_MIN):
        return np.zeros(f["base"].shape, dtype=bool)
    C, H, L, a = f["C"][k], f["H"][k], f["L"][k], f["atr"][k]
    ret, z, rsi = f["ret"][k], f["z"][k], f["rsi"][k]
    with np.errstate(all="ignore"):
        ok = (f["base"] & np.isfinite(C) & np.isfinite(a) & (a > 0) & (H > L) & np.isfinite(z)
              & (f["nbar"][k] >= 0.8 * (k + 1)) & (ret > MIN_RET) & (ret <= -X))
        if trig == "V2":
            ok &= z <= -2.0
        elif trig == "V3":
            ok &= z <= -3.0
        elif trig == "R25":
            ok &= (z <= -1.0) & np.isfinite(rsi) & (rsi <= 25.0)
        else:
            raise ValueError(trig)
        if confirm == "green":
            ok &= f["C"][k] > f["O"][k]
        elif confirm != "none":
            raise ValueError(confirm)
    return ok


def decide(f, trig, X, confirm="none", kmax=2):
    """First decision bar in [K0, K1] with >= 1 qualifier -> (k, [sym idx, most stretched first])."""
    for k in range(K0, K1 + 1):
        ok = qualify(f, k, trig, X, confirm)
        if ok.any():
            idx = np.where(ok)[0]
            idx = idx[np.argsort(f["z"][k][idx], kind="stable")][:kmax]
            return k, [int(i) for i in idx]
    return None, []


def _void_row(data, d, s, e, entry, shares, reason):
    """Order cancelled-equivalent: entered and exited at the same open (zero gross, full costs)."""
    row = dict(date=data.dates[d], sym=data.syms[s], side="long", entry=round(entry, 2), exit=round(entry, 2),
               shares=shares, reason=reason, exit_slot=int(e), gross=0.0, ret_bps=0.0)
    row.update(kit._nets("long", entry, entry, shares))
    return row


def trade(data, d, s, k, notional, f, tgt_mode, stop_mode, delay=0):
    """Enter at the OPEN of slot k+1+delay; stop/target levels fixed from decision-time values."""
    e = k + 1 + delay
    entry = float(data.O[d, e, s])
    if not np.isfinite(entry) or entry <= 0:
        return None
    shares = int(notional // entry)
    if shares < 1:
        return None
    a, ck, vw, dl = float(f["atr"][k][s]), float(f["C"][k][s]), float(f["vwap"][k][s]), float(f["dlow"][k][s])
    if stop_mode == "atr3":
        stop = entry * (1 - 3.0 * a)
    elif stop_mode == "dlow":
        stop = dl - 0.5 * a * ck
    else:
        raise ValueError(stop_mode)
    stop = round(max(stop, entry * (1 - MAX_STOP_FRAC)), 2)
    if tgt_mode == "vwap":
        tgt = vw
    elif tgt_mode == "half":
        tgt = entry + 0.5 * (vw - entry)
    elif tgt_mode == "none":
        tgt = None
    else:
        raise ValueError(tgt_mode)
    if stop >= entry:
        return _void_row(data, d, s, e, entry, shares, "void_stop")
    if tgt is not None and tgt <= entry:
        return _void_row(data, d, s, e, entry, shares, "void_tgt")
    row = kit.sim(data, d, s, "long", e, stop=stop, target=tgt, notional=notional)
    if row is not None:
        row.update(stop=stop, target=(round(tgt, 2) if tgt is not None else None))
    return row
