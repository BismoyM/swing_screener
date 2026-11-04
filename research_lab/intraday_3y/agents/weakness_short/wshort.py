"""
wshort.py -- engine for the "selective weakness" SHORT family (agents/weakness_short).

Mirror of the live selective-strength LONG rule for the days it sits out: at the close of a decision bar,
only if NIFTY is DOWN since its prior close, short the weakest liquid names (return since the prior close
minus NIFTY's <= -X, morning volume >= Y x its 10-session average for the same window), buy-stop at
kATR x ATR% (cap 5%), optional target, cover at 15:15. Rules are frozen in prereg.json.

The same candidate code serves the live LONG rule (side="long", X=0.04, Y=3, slot 14, top 2, stop 3 ATR),
which must reproduce ~661 trades / +Rs30.5k over 2022-11-01..2026-11-03 (report_4y_locked.txt).

Every trade goes through kit.sim (engine charges + 0.03% / 0.06% slippage per side). No look-ahead: a
decision at the CLOSE of slot k uses slots <= k of day d and earlier days only; the fill is the OPEN of
slot k+1 (k+2 for the late-entry diagnostic). Memory: only (D,S) slices of one slot are ever copied.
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

MIN_PRICE = 100.0
MIN_TO = 50e5
MAX_GAP = 0.20
MAX_DAY_RET = 0.18
MAX_STOP = 0.05
RV_LOOKBACK, RV_MIN = 10, 5
LONG_SLOT = kit.close_slot("1030")          # 14: the live rule decides at the close of the 10:25 bar
EXIT_SLOT = kit.close_slot("1515")          # 71


class Ctx:
    """Per-slot RVOL cache on top of kit.load()."""

    def __init__(self, data):
        self.data = data
        self._rv = {}

    def rvol(self, k):
        """cumv 09:15..slot k today / mean of the same window over the previous 10 sessions in which the
        name had >= (k+1)/2 bars by slot k (>= 5 such sessions, mean > 0) -- as sel_core.Data.rvol."""
        if k in self._rv:
            return self._rv[k]
        d = self.data
        cv = np.asarray(d.cumv[:, k, :], dtype=np.float64)              # (D, S): one slot only
        present = np.asarray(d.nbar[:, k, :]) >= (k + 1) / 2.0
        hist = np.where(present, cv, np.nan)
        out = np.full((d.D, d.S), np.nan)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            for i in range(d.D):
                lo = max(0, i - RV_LOOKBACK)
                if i == lo:
                    continue
                blk = hist[lo:i]
                n = (~np.isnan(blk)).sum(0)
                avg = np.nanmean(blk, axis=0)
                ok = (n >= RV_MIN) & (avg > 0)
                out[i] = np.where(ok, cv[i] / np.where(ok, avg, 1.0), np.nan)
        self._rv[k] = out
        return out


def nifty_ret(data, d, k):
    npc, nc = float(data.npc[d]), float(data.NC[d, k])
    if not (np.isfinite(npc) and np.isfinite(nc) and npc > 0):
        return None
    return nc / npc - 1.0


def cands(ctx, d, k, side, X, Y):
    """Names qualifying at the CLOSE of slot k on day d: [(s, rel, rvol, n_ret)], best first
    (long: highest rel; short: most negative rel). Ties keep symbol order (stable, as sel_core)."""
    data = ctx.data
    n_ret = nifty_ret(data, d, k)
    if n_ret is None:
        return []
    if side == "long" and not n_ret > 0:
        return []
    if side == "short" and not n_ret < 0:
        return []
    Ck = np.asarray(data.C[d, k], dtype=np.float64)
    pc = np.asarray(data.pc[d], dtype=np.float64)
    O0 = np.asarray(data.O[d, 0], dtype=np.float64)
    Hk = np.asarray(data.H[d, k], dtype=np.float64)
    Lk = np.asarray(data.L[d, k], dtype=np.float64)
    mto = np.asarray(data.med_to[d], dtype=np.float64)
    rv = ctx.rvol(k)[d]
    with np.errstate(all="ignore"):
        r = Ck / pc - 1.0
        gap = O0 / pc - 1.0
        rel = r - n_ret
        ok = np.isfinite(Ck) & np.isfinite(pc) & np.isfinite(O0) & np.isfinite(rv)
        ok &= pc > MIN_PRICE
        ok &= mto >= MIN_TO
        ok &= np.abs(gap) < MAX_GAP
        ok &= Hk > Lk
        ok &= rv >= Y
        if side == "long":
            ok &= (r < MAX_DAY_RET) & (rel >= X)
        else:
            ok &= (r > -MAX_DAY_RET) & (rel <= -X)
    idx = np.where(ok)[0]
    key = -rel[idx] if side == "long" else rel[idx]
    idx = idx[np.argsort(key, kind="stable")]
    return [(int(i), float(rel[i]), float(rv[i]), float(n_ret)) for i in idx]


def trade(ctx, d, s, side, k, notional, katr, tgt=None, delay=0, frozen_guard=True):
    """One trade decided at the close of slot k, filled at the OPEN of slot k+1+delay, via kit.sim."""
    data = ctx.data
    e = k + 1 + delay
    if e > EXIT_SLOT:
        return None
    entry = float(data.O[d, e, s])
    a = float(data.atr[d, k, s])
    if not (np.isfinite(entry) and entry > 0 and np.isfinite(a) and a > 0):
        return None
    if frozen_guard:                          # entry bar locked at a price band -> an order would not fill
        h, l = float(data.H[d, e, s]), float(data.L[d, e, s])
        if np.isfinite(h) and np.isfinite(l) and not h > l:
            return None
    if side == "short":
        stop = round(min(entry * (1 + katr * a), entry * (1 + MAX_STOP)), 2)
        if stop <= entry:
            return None
        target = entry * (1 - tgt * a) if tgt else None
    else:
        stop = round(max(entry * (1 - katr * a), entry * (1 - MAX_STOP)), 2)
        if stop >= entry:
            return None
        target = entry * (1 + tgt * a) if tgt else None
    t = kit.sim(data, d, s, side, e, stop=stop, target=target, notional=notional)
    if t:
        t.update(entry_slot=int(e), dec_slot=int(k), stop0=stop,
                 target0=(round(target, 2) if target is not None else np.nan), atr_pct=round(a, 5))
    return t


def cfg_name(c):
    tg = "none" if not c.get("tgt") else f"{c['tgt']:g}"
    return f"t{c['t']}_X{c['X'] * 100:g}_Y{c['Y']:g}_k{c['katr']:g}_tgt{tg}_top{c['top']}"


def run_short(ctx, cfg, day_idx, delay=0):
    k = kit.close_slot(cfg["t"])
    rows = []
    for d in day_idx:
        picks = cands(ctx, d, k, "short", cfg["X"], cfg["Y"])[: cfg["top"]]
        if not picks:
            continue
        n = len(picks)
        for rank, (s, rel, rv, nr) in enumerate(picks, 1):
            t = trade(ctx, d, s, "short", k, kit.DEPLOY / n, cfg["katr"], cfg.get("tgt"), delay=delay)
            if t:
                t.update(rank=rank, n_picks=n, rel=round(rel, 4), rvol=round(rv, 2), n_ret=round(nr, 4),
                         sleeve="short")
                rows.append(t)
    return pd.DataFrame(rows)


def run_long_live(ctx, day_idx):
    """The live selective-strength long rule (kit selftest / sel_core): slot 14, NIFTY up, rel >= 4%,
    RVOL >= 3, top 2, stop max(entry*(1-3*ATR), entry*0.95), no target, exit 15:15, no frozen-bar guard."""
    k = LONG_SLOT
    rows = []
    for d in day_idx:
        picks = cands(ctx, d, k, "long", 0.04, 3)[:2]
        if not picks:
            continue
        n = len(picks)
        for rank, (s, rel, rv, nr) in enumerate(picks, 1):
            t = trade(ctx, d, s, "long", k, kit.DEPLOY / n, 3, None, frozen_guard=False)
            if t:
                t.update(rank=rank, n_picks=n, rel=round(rel, 4), rvol=round(rv, 2), n_ret=round(nr, 4),
                         sleeve="long")
                rows.append(t)
    return pd.DataFrame(rows)


def stats(tr):
    """kit.summary plus a few diagnostics."""
    s = kit.summary(tr)
    if tr is None or len(tr) == 0:
        s.update(net_2x=0.0, gross_bps=0.0, stop_pct=0.0, tgt_pct=0.0, days=0)
        return s
    s.update(gross_bps=round(float(tr["ret_bps"].mean()), 1),
             stop_pct=round(100 * float((tr["reason"] == "stop").mean()), 1),
             tgt_pct=round(100 * float((tr["reason"] == "target").mean()), 1),
             days=int(tr["date"].nunique()))
    return s


def year_tables(tr, slip=0.0003):
    """What Rs2L becomes per calendar year and per Nov..Oct year (fixed Rs1.98L per decision, not compounded)."""
    col = f"net_{slip}"
    t = tr.assign(m=tr["date"].str[:7], win=tr[col] > 0)
    t["y"] = t["date"].str[:4]
    yr = t["date"].str[:4].astype(int)
    mo = t["date"].str[5:7].astype(int)
    t["novoct"] = np.where(mo >= 11, "Nov" + yr.astype(str) + "-Oct" + (yr + 1).astype(str),
                           "Nov" + (yr - 1).astype(str) + "-Oct" + yr.astype(str))
    out = {}
    for key in ("y", "novoct"):
        g = t.groupby(key)
        mon = t.groupby([key, "m"])[col].sum()
        tab = pd.DataFrame({"trades": g.size(), "win%": (100 * g["win"].mean()).round(1),
                            "net": g[col].sum().round(0),
                            "months+": mon.groupby(level=0).apply(lambda x: int((x > 0).sum())),
                            "months": mon.groupby(level=0).size()})
        tab["end_on_2L"] = (kit.CAPITAL + tab["net"]).round(0)
        tab["return%"] = (100 * tab["net"] / kit.CAPITAL).round(1)
        out[key] = tab
    return out
