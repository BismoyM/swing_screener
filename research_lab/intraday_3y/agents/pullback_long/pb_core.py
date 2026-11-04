"""
pb_core.py -- "pullback inside strength" (limit-order dip buying) on the shared 4-year kit panel.

Decision at the CLOSE of the 10:25-10:30 bar (slot 14).  Candidates = liquid names strong vs NIFTY with heavy
09:15-10:30 volume.  For each pick a resting BUY LIMIT is worked from the 10:30-10:35 bar (slot 15) through the
13:25-13:30 bar (slot 50); the limit for bar j is computed only from bars <= j-1 (no look-ahead):
    vwap   : session VWAP through bar j-1   (typical price (H+L+C)/3, volume-weighted, from 09:15)
    hod<z> : day's high through bar j-1  x (1 - z * ATR%)   (ATR% measured at the decision bar)
Fill when bar j's LOW trades through the limit by at least one tick (low <= limit - 0.05) -> fill price
min(limit, open of bar j).  Then kit.sim(..., entry_slot=j, entry_price=fill, target_from_next=True):
stop k x ATR% below the fill (capped at 5%), target either a fraction f of the way from the fill back to the
day's high through bar j-1 ("hodf") or +m x ATR% ("atr") or none, square-off at the 15:15 close.
Sizing: Rs1.98L split equally across the names that received an order at the decision (<= 2), not compounded.

All P&L comes from kit.sim / the kit cost model so this family is comparable with the others.
"""
import os
import sys
import warnings

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
LAB = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, LAB)
import kit  # noqa: E402

K_DEC = kit.close_slot("1030")          # 14: decision bar 10:25-10:30
FILL_FIRST = K_DEC + 1                  # 15: 10:30-10:35, first bar the resting limit can fill
FILL_LAST = kit.close_slot("1330")      # 50: 13:25-13:30, last bar the limit is live (cancel at 13:30)
EXIT_SLOT = kit.close_slot("1515")      # 71: 15:10-15:15 bar close = square-off
TICK = 0.05
MIN_PRICE, MIN_TO = 100.0, 50e5
MAX_GAP, MAX_DAY_RET, MAX_STOP_FRAC = 0.20, 0.18, 0.05
RV_LOOK, RV_MIN = 10, 5


def decision_features(data, k=K_DEC):
    """Per day (D, S) decision-time features at the close of slot k, using slots <= k of day d and prior days.
    Returns dict of (D,S) float arrays: rel, r_pc, rv, ok (liquidity + live guards), plus n_ret (D,)."""
    D, S = data.D, data.S
    cv = data.cumv[:, k, :]
    present = np.asarray(data.nbar[:, k, :]) >= (k + 1) / 2.0
    rv = np.full((D, S), np.nan, dtype=np.float64)
    rel = np.full((D, S), np.nan)
    r_pc = np.full((D, S), np.nan)
    ok = np.zeros((D, S), dtype=bool)
    n_ret = np.full(D, np.nan)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        for d in range(D):
            lo = max(0, d - RV_LOOK)
            if d > lo:
                blk = np.where(present[lo:d], cv[lo:d], np.nan).astype(np.float64)
                cnt = (~np.isnan(blk)).sum(0)
                avg = np.nanmean(blk, axis=0)
                good = (cnt >= RV_MIN) & (avg > 0)
                rv[d] = np.where(good, np.asarray(cv[d], dtype=np.float64) / np.where(good, avg, 1.0), np.nan)
            if not (np.isfinite(data.npc[d]) and np.isfinite(data.NC[d, k])):
                continue
            nr = float(data.NC[d, k]) / float(data.npc[d]) - 1
            n_ret[d] = nr
            c = np.asarray(data.C[d, k], dtype=np.float64)
            pc = np.asarray(data.pc[d], dtype=np.float64)
            o0 = np.asarray(data.O[d, 0], dtype=np.float64)
            r = c / pc - 1
            gap = o0 / pc - 1
            r_pc[d] = r
            rel[d] = r - nr
            ok[d] = (np.isfinite(c) & np.isfinite(pc) & np.isfinite(o0) & np.isfinite(rv[d]) & (pc > MIN_PRICE)
                     & (np.asarray(data.med_to[d]) >= MIN_TO) & (np.abs(gap) < MAX_GAP) & (r < MAX_DAY_RET)
                     & (np.asarray(data.H[d, k]) > np.asarray(data.L[d, k])))
    return dict(rel=rel, r_pc=r_pc, rv=rv, ok=ok, n_ret=n_ret)


class DayCache:
    """Per (day, symbol) bar arrays (slots 0..74) + running VWAP / high, read once per day block."""

    def __init__(self, data):
        self.data = data
        self._c = {}

    def get(self, d, s):
        key = (d, s)
        if key not in self._c:
            dt = self.data
            o = np.asarray(dt.O[d, :, s], dtype=np.float64)
            h = np.asarray(dt.H[d, :, s], dtype=np.float64)
            l = np.asarray(dt.L[d, :, s], dtype=np.float64)
            c = np.asarray(dt.C[d, :, s], dtype=np.float64)
            v = np.asarray(dt.V[d, :, s], dtype=np.float64)
            good = np.isfinite(h) & np.isfinite(l) & np.isfinite(c) & np.isfinite(v)
            tp = np.where(good, (h + l + c) / 3.0, 0.0)
            vv = np.where(good, v, 0.0)
            cpv, cv = np.cumsum(tp * vv), np.cumsum(vv)
            with np.errstate(all="ignore"):
                vwap = np.where(cv > 0, cpv / cv, np.nan)            # VWAP through slot t (inclusive)
            hod = np.fmax.accumulate(np.where(np.isfinite(h), h, -np.inf))
            hod = np.where(np.isfinite(hod), hod, np.nan)           # day's high through slot t (inclusive)
            self._c[key] = dict(o=o, h=h, l=l, c=c, vwap=vwap, hod=hod)
        return self._c[key]

    def clear(self):
        self._c.clear()


def limit_series(bars, kind, z, a):
    """Limit price for fill bars FILL_FIRST..FILL_LAST (index 0 -> slot 15), each from bars <= j-1."""
    prev = np.arange(FILL_FIRST - 1, FILL_LAST)            # j-1 for j = 15..50
    if kind == "vwap":
        lim = bars["vwap"][prev]
    else:                                                   # 'hod'
        lim = bars["hod"][prev] * (1.0 - z * a)
    return np.round(lim, 2)


def find_fill(bars, lim, tick=TICK, last=FILL_LAST):
    """First bar j in 15..last whose low trades through its limit by >= tick. Returns (j, fill, idx) or None."""
    n = last - FILL_FIRST + 1
    o = bars["o"][FILL_FIRST:last + 1]
    l = bars["l"][FILL_FIRST:last + 1]
    lim = lim[:n]
    with np.errstate(invalid="ignore"):
        hit = np.isfinite(l) & np.isfinite(lim) & (l <= lim - tick)
    if not hit.any():
        return None
    i = int(np.argmax(hit))
    j = FILL_FIRST + i
    fill = float(lim[i]) if not np.isfinite(o[i]) else float(min(lim[i], o[i]))
    return j, fill, i


def pick_names(feat, d, cfg, cache, k=K_DEC):
    """Names that receive a resting limit at the decision on day d (<= 2), best relative strength first."""
    if cfg.get("gate") == "up":
        nr = feat["n_ret"][d]
        if not (np.isfinite(nr) and nr > 0):
            return []
    ok = feat["ok"][d]
    rel, rv = feat["rel"][d], feat["rv"][d]
    with np.errstate(invalid="ignore"):
        m = ok & (rel >= cfg["rs"]) & (rv >= cfg["rvol"])
    idx = np.where(m)[0]
    if len(idx) == 0:
        return []
    idx = idx[np.argsort(-rel[idx], kind="stable")]
    out = []
    a_all = cache.data.atr[d, k]
    for s in idx:
        a = float(a_all[s])
        if not (np.isfinite(a) and a > 0):
            continue
        b = cache.get(d, int(s))
        c_dec = b["c"][k]
        # the order must REST below the market at placement (limit for bar 15 < decision close)
        if cfg.get("rest", True):
            lim0 = b["vwap"][k] if cfg["lim"] == "vwap" else b["hod"][k] * (1.0 - cfg["z"] * a)
            if not (np.isfinite(lim0) and np.isfinite(c_dec) and c_dec > lim0):
                continue
        out.append((int(s), a))
        if len(out) >= cfg.get("k", 2):
            break
    return out


def run(data, feat, cfg, day_idx, cache=None, keep_unfilled=False):
    """Simulate one config over day_idx. Returns trades DataFrame (kit.sim rows + extras)."""
    cache = cache or DayCache(data)
    rows = []
    for d in day_idx:
        picks = pick_names(feat, d, cfg, cache)
        if not picks:
            continue
        n = len(picks)
        for (s, a) in picks:
            b = cache.get(d, s)
            lim = limit_series(b, cfg["lim"], cfg.get("z", 0.0), a)
            if cfg.get("market"):                          # control: buy at the open of the first bar after the decision
                o15 = b["o"][FILL_FIRST]
                f = (FILL_FIRST, float(o15), 0) if np.isfinite(o15) and o15 > 0 else None
            else:
                f = find_fill(b, lim, cfg.get("tick", TICK), cfg.get("last", FILL_LAST))
            if f is None:
                if keep_unfilled:
                    rows.append(dict(date=data.dates[d], sym=data.syms[s], filled=False))
                continue
            j, fill, i = f
            stop = round(max(fill * (1 - cfg["stop"] * a), fill * (1 - MAX_STOP_FRAC)), 2)
            ref_high = float(b["hod"][j - 1])
            tgt = None
            if cfg["tgt"] == "hodf":
                tgt = fill + cfg["f"] * (ref_high - fill)
            elif cfg["tgt"] == "atr":
                tgt = fill * (1 + cfg["m"] * a)
            if tgt is not None:
                tgt = round(tgt, 2)
                if tgt <= fill:
                    tgt = None
            if cfg.get("market"):                          # market fill at the bar open: kit default semantics
                t = kit.sim(data, d, s, "long", j, stop=stop, target=tgt, exit_slot=EXIT_SLOT, notional=kit.DEPLOY / n)
            else:
                t = kit.sim(data, d, s, "long", j, stop=stop, target=tgt, exit_slot=EXIT_SLOT,
                            notional=kit.DEPLOY / n, entry_price=fill, target_from_next=True)
            if t is None:
                continue
            t.update(filled=True, fill_slot=j, limit=float(lim[i]), stop=stop, target=tgt,
                     atr_dec=round(a, 5), ref_high=round(ref_high, 2), rel=round(float(feat["rel"][d, s]), 4),
                     rvol=round(float(feat["rv"][d, s]), 2), n_ret=round(float(feat["n_ret"][d]), 4), n_picks=n)
            rows.append(t)
    return pd.DataFrame(rows)


def cfg_name(c):
    lim = "vwap" if c["lim"] == "vwap" else f"hod{c['z']:g}"
    tgt = {"hodf": f"f{c.get('f', 0):g}", "atr": f"m{c.get('m', 0):g}", None: "eod"}[c["tgt"]]
    return f"rs{c['rs'] * 100:g}_rv{c['rvol']:g}_{c.get('gate', 'all')}_{lim}_{tgt}_s{c['stop']:g}"
