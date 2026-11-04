"""
orb_core.py -- opening-range breakout (ORB) with volume + market filters, on the shared 4-year kit panel.
ai_assisted: true

Rules (exactly as pre-registered in prereg.json):
  universe   med_to[d] >= 50e5, pc[d] > 100, |O[d,0]/pc - 1| < 0.20, all r opening-range bars present
  range      r = 3 (15 min) or 6 (30 min) bars; RH/RL = max High / min Low of slots 0..r-1; W = RH - RL,
             W / mid >= 0.5 %
  break      first bar CLOSE k in r..32 (11:55-12:00 bar) above RH (long) / below RL (short); only the
             first break per side counts -- if it fails the filters the name is done on that side
  filters    NIFTY return since its prior close at the close of k > 0 (long) / < 0 (short);
             RVOL(k) = cumv[d,k] / mean cumv[., k] of the prior 10 sessions (nbar >= (k+1)/2, >= 5 sessions)
             >= RV_MIN; H[k] > L[k]; day return < +18 % (long) / > -18 % (short)
  decision   ONE per day: the first bar with >= 1 qualifying break; top 2 by RVOL(k); Rs1.98L split
  entry      OPEN of slot k+1;  stop = mid or opposite side, capped at 4 x kit ATR% (break bar);
             target = entry +/- m x W or none; exit via kit.sim (15:15 square-off)
No look-ahead: everything used at the close of slot k comes from slots <= k of day d and from days < d.
Memory: only per-day (75, S) slices and (10, K, S) history blocks are materialised.
"""
import os
import sys
import warnings

import numpy as np
import pandas as pd

KIT_DIR = "/root/Bismoy_new/bismoy/swing_screener/research_lab/intraday_3y"
sys.path.insert(0, KIT_DIR)
import kit  # noqa: E402

CUT = kit.close_slot("1200")          # 32: last break-bar close = 12:00
MIN_W = 0.005                         # opening range at least 0.5 % of its midpoint
ATR_CAP = 4.0                         # stop never further than 4 x kit ATR% from the entry
MAX_GAP, MAX_DAY_RET = 0.20, 0.18
MIN_TO, MIN_PX = 50e5, 100.0
RV_LOOKBACK, RV_MIN_SESS = 10, 5
K_MAX = 2                             # at most 2 positions per decision

EXITS = {                             # name -> (stop type, target multiple of W or None)
    "mid1": ("mid", 1.0), "mid2": ("mid", 2.0), "midE": ("mid", None),
    "opp05": ("opp", 0.5), "opp1": ("opp", 1.0), "opp2": ("opp", 2.0), "oppE": ("opp", None),
}


def rvol_block(data, d, k0, k1):
    """RVOL for slots k0..k1 of day d (shape (K, S)); the live book's convention (sel_core.Data.rvol)."""
    lo = max(0, d - RV_LOOKBACK)
    ks = np.arange(k0, k1 + 1)
    cv = np.asarray(data.cumv[d, k0:k1 + 1, :], dtype=np.float64)
    if d - lo < 1:
        return np.full_like(cv, np.nan)
    hist = np.asarray(data.cumv[lo:d, k0:k1 + 1, :], dtype=np.float64)
    nb = np.asarray(data.nbar[lo:d, k0:k1 + 1, :])
    hist = np.where(nb >= ((ks + 1) / 2.0)[None, :, None], hist, np.nan)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        cnt = (~np.isnan(hist)).sum(0)
        avg = np.nanmean(hist, axis=0)
    ok = (cnt >= RV_MIN_SESS) & (avg > 0)
    return np.where(ok, cv / np.where(ok, avg, 1.0), np.nan)


def day_features(data, d, r):
    """Everything the selection needs for day d and an r-bar opening range (all causal)."""
    O = np.asarray(data.O[d], dtype=np.float64)
    H = np.asarray(data.H[d], dtype=np.float64)
    L = np.asarray(data.L[d], dtype=np.float64)
    C = np.asarray(data.C[d], dtype=np.float64)
    pc = np.asarray(data.pc[d], dtype=np.float64)
    med = np.asarray(data.med_to[d], dtype=np.float64)
    nb = np.asarray(data.nbar[d, r - 1, :])
    with np.errstate(all="ignore"):
        RH = np.max(H[:r], axis=0)                        # NaN if any range bar missing (excluded by nb)
        RL = np.min(L[:r], axis=0)
        W = RH - RL
        mid = (RH + RL) / 2.0
        ok = ((med >= MIN_TO) & (pc > MIN_PX) & np.isfinite(O[0]) & (np.abs(O[0] / pc - 1) < MAX_GAP)
              & (nb == r) & np.isfinite(RH) & np.isfinite(RL) & (W / mid >= MIN_W))
        seg_c = C[r:CUT + 1]
        up_c, dn_c = seg_c > RH[None, :], seg_c < RL[None, :]      # close-confirm breaks
        seg_h, seg_l = H[r:CUT + 1], L[r:CUT + 1]
        up_h, dn_h = seg_h > RH[None, :], seg_l < RL[None, :]      # intrabar (stop-entry) breaks
    first = lambda m: np.where(m.any(0), r + m.argmax(0), -1)      # noqa: E731
    nret = np.full(kit.NSLOT, np.nan)
    if np.isfinite(data.npc[d]):
        with np.errstate(all="ignore"):
            nret = np.asarray(data.NC[d], dtype=np.float64) / float(data.npc[d]) - 1
    k0 = r - 1                                                      # RVOL from the last range bar on
    return dict(d=d, r=r, O=O, H=H, L=L, C=C, pc=pc, RH=RH, RL=RL, W=W, mid=mid, ok=ok,
                fl=first(up_c), fs=first(dn_c), fl_h=first(up_h), fs_h=first(dn_h),
                nret=nret, k0=k0, rv=rvol_block(data, d, k0, CUT),
                atr=np.asarray(data.atr[d, k0:CUT + 1, :], dtype=np.float64))


def _qualify(F, direction, ks, idx, rv_min, use_mkt):
    """Filter (name, signal-bar) pairs; returns a boolean mask and the RVOL at the signal bar."""
    rv = F["rv"][ks - F["k0"], idx]
    nr = F["nret"][ks]
    with np.errstate(all="ignore"):
        dr = F["C"][ks, idx] / F["pc"][idx] - 1
        q = np.isfinite(rv) & (rv >= rv_min) & (F["H"][ks, idx] > F["L"][ks, idx]) & np.isfinite(dr)
        if direction == "long":
            q &= dr < MAX_DAY_RET
            if use_mkt:
                q &= nr > 0
        else:
            q &= dr > -MAX_DAY_RET
            if use_mkt:
                q &= nr < 0
    return q, rv


def select(F, side, rv_min, use_mkt=True, mode="close"):
    """One decision per day. Returns (signal bar k, [(s, direction, rvol), ...]) or (None, []).
    mode 'close': break = bar CLOSE beyond the range, filters at that bar (entry next open).
    mode 'stop' : break = first bar trading beyond the range, filters at the bar BEFORE it (stop order)."""
    cands = []
    for direction in (("long",) if side == "long" else ("long", "short")):
        if mode == "close":
            brk = F["fl"] if direction == "long" else F["fs"]
        else:
            brk = F["fl_h"] if direction == "long" else F["fs_h"]
        idx = np.where(F["ok"] & (brk >= 0))[0]
        if len(idx) == 0:
            continue
        kb = brk[idx]
        ks = kb if mode == "close" else kb - 1                      # bar whose close carries the filters
        q, rv = _qualify(F, direction, ks, idx, rv_min, use_mkt)
        for s, k, v in zip(idx[q], kb[q], rv[q]):
            cands.append((int(k), int(s), direction, float(v)))
    if not cands:
        return None, []
    k_star = min(c[0] for c in cands)
    first = sorted([c for c in cands if c[0] == k_star], key=lambda c: -c[3])[:K_MAX]
    return k_star, [(s, dr, v) for (_, s, dr, v) in first]


def _scratch(data, d, s, direction, e, entry, notional):
    """Entry open already through the stop: entered and exited at the entry price (costs only)."""
    shares = int(notional // entry)
    if shares < 1:
        return None
    row = dict(date=data.dates[d], sym=data.syms[s], side=direction, entry=round(entry, 2), exit=round(entry, 2),
               shares=shares, reason="gapstop", exit_slot=int(e), gross=0.0, ret_bps=0.0)
    row.update(kit._nets(direction, entry, entry, shares))
    return row


def trade(data, F, s, direction, k, n_picks, exit_name, mode="close", late=0):
    """Simulate one pick with kit.sim. k = signal bar (close mode) or trigger bar (stop mode)."""
    d = F["d"]
    stop_type, m = EXITS[exit_name]
    notional = kit.DEPLOY / n_picks
    RH, RL, W, mid = F["RH"][s], F["RL"][s], F["W"][s], F["mid"][s]
    if mode == "close":
        e = k + 1 + late
        if e > kit.close_slot("1515"):
            return None
        entry = float(data.O[d, e, s])
        a = F["atr"][k - F["k0"], s]
        entry_price, tfn = None, False
    else:                                   # stop-entry inside trigger bar k, fill = worse of trigger and open
        e = k
        o = float(data.O[d, e, s])
        if not np.isfinite(o):
            return None
        entry = max(RH, o) if direction == "long" else min(RL, o)
        a = F["atr"][k - 1 - F["k0"], s]
        entry_price, tfn = entry, True
    if not (np.isfinite(entry) and entry > 0 and np.isfinite(a) and a > 0):
        return None
    if direction == "long":
        struct = mid if stop_type == "mid" else RL
        stop = round(max(struct, entry * (1 - ATR_CAP * a)), 2)
        tgt = entry + m * W if m else None
        if stop >= entry:
            row = _scratch(data, d, s, direction, e, entry, notional)
        else:
            row = kit.sim(data, d, s, "long", e, stop=stop, target=tgt, notional=notional,
                          entry_price=entry_price, target_from_next=tfn)
    else:
        struct = mid if stop_type == "mid" else RH
        stop = round(min(struct, entry * (1 + ATR_CAP * a)), 2)
        tgt = entry - m * W if m else None
        if stop <= entry:
            row = _scratch(data, d, s, direction, e, entry, notional)
        else:
            row = kit.sim(data, d, s, "short", e, stop=stop, target=tgt, notional=notional,
                          entry_price=entry_price, target_from_next=tfn)
    if row is None:
        return None
    row.update(sig_slot=int(k), entry_slot=int(e), n_picks=int(n_picks), stop=stop,
               target=round(tgt, 2) if tgt else None, w_pct=round(100 * W / mid, 3),
               nifty_ret=round(float(F["nret"][k if mode == "close" else k - 1]), 5))
    return row


def cfg_name(c):
    s = f"OR{c['or']}_{c['side']}_rv{c['rv']:g}_{c['exit']}"
    if c.get("mode", "close") != "close":
        s += f"_{c['mode']}"
    if c.get("late"):
        s += f"_late{c['late']}"
    if not c.get("mkt", True):
        s += "_nomkt"
    return s


def run_many(data, day_idx, cfgs, progress=False):
    """Run many configs sharing per-day features. cfg keys: or (15|30), side, rv, exit, [mode, late, mkt].
    Returns {cfg_name: DataFrame of trades}."""
    rows = {cfg_name(c): [] for c in cfgs}
    by_r = {}
    for c in cfgs:
        by_r.setdefault(c["or"] // 5, []).append(c)
    for i, d in enumerate(day_idx):
        for r, cs in by_r.items():
            F = day_features(data, d, r)
            sel_cache = {}
            for c in cs:
                key = (c["side"], c["rv"], c.get("mkt", True), c.get("mode", "close"))
                if key not in sel_cache:
                    sel_cache[key] = select(F, c["side"], c["rv"], use_mkt=key[2], mode=key[3])
                k, picks = sel_cache[key]
                for (s, direction, v) in picks:
                    t = trade(data, F, s, direction, k, len(picks), c["exit"], mode=key[3], late=c.get("late", 0))
                    if t:
                        t["rvol"] = round(v, 2)
                        rows[cfg_name(c)].append(t)
        if progress and i % 100 == 0:
            print(f"  day {i}/{len(day_idx)} {data.dates[d]}", flush=True)
    return {k: pd.DataFrame(v) for k, v in rows.items()}


def grid56():
    out = []
    for orm in (15, 30):
        for side in ("long", "both"):
            for rv in (2, 3):
                for ex in EXITS:
                    out.append(dict(or_=orm, side=side, rv=rv, exit=ex))
    return [{"or": c["or_"], "side": c["side"], "rv": c["rv"], "exit": c["exit"]} for c in out]
