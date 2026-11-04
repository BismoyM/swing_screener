"""
lsn_core.py -- engine for the market-neutral intraday LONG/SHORT spread family (agents/r2_ls_neutral).

Every day, at the CLOSE of one decision bar k: long the strongest n names by return-vs-NIFTY (heavy morning
volume) and short the weakest n names, n = min(N, #long candidates, #short candidates) (both sides required),
Rs1.98L / (2n) per leg, per-leg stop ks x ATR% (cap 5%) and optional target tg x ATR%, everything covered at
the 15:15 square-off. Rules are frozen in prereg.json (written before any backtest).

Every leg goes through kit.sim (engine charges + 0.03% / 0.06% slippage per side). No look-ahead: the decision
at the CLOSE of slot k uses slots <= k of day d and earlier days only; fills are at the OPEN of slot k+1 (k+2 for
the late-entry diagnostic). Memory: only (D, S) slices of a single slot or (75, S)/(S,) slices of one day are
ever materialised.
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
EXIT_SLOT = kit.close_slot("1515")          # 71: close of the 15:10 bar = the 15:15 square-off

PERIODS = {"A": ("2022-11-01", "2024-10-31"), "B": ("2024-11-01", "2026-11-03"),
           "A1": ("2022-11-01", "2023-10-31"), "A2": ("2023-11-01", "2024-10-31"),
           "B1": ("2024-11-01", "2025-10-31"), "B2": ("2025-11-01", "2026-11-03")}

# prereg grid
T_GRID = ["1015", "1030", "1045"]
Y_GRID = [2, 3]
X_GRID = [0.0, 0.03]
N_GRID = [1, 2]
KS_GRID = [1.5, 2, 3, "cap5"]
TG_GRID = [0.75, 1.0, 1.5, 2.0, None]


def period_days(data, name=None, a=None, b=None):
    if name is not None:
        a, b = PERIODS[name]
    return [i for i, x in enumerate(data.dates) if a <= x <= (b or "9999-99-99")]


class Ctx:
    """Per-slot RVOL cache on top of kit.load() (same definition as round 1 / sel_core.Data.rvol)."""

    def __init__(self, data):
        self.data = data
        self._rv = {}

    def rvol(self, k):
        """cumv 09:15..slot k today / mean of the same window over the previous 10 sessions in which the
        name had >= (k+1)/2 bars by slot k (>= 5 such sessions, mean > 0)."""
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


def guarded(ctx, d, k):
    """Universe at the close of slot k (no rel / RVOL condition): returns (base mask, r, rel, rv, n_ret)."""
    data = ctx.data
    n_ret = nifty_ret(data, d, k)
    if n_ret is None:
        return None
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
        base = np.isfinite(Ck) & np.isfinite(pc) & np.isfinite(O0) & np.isfinite(rv)
        base &= pc > MIN_PRICE
        base &= mto >= MIN_TO
        base &= np.abs(gap) < MAX_GAP
        base &= Hk > Lk
    return base, r, rel, rv, n_ret


def candidates(ctx, d, k, X, Y):
    """(longs, shorts, n_ret) at the CLOSE of slot k on day d; each list = [(s, rel, rvol)], best first."""
    g = guarded(ctx, d, k)
    if g is None:
        return [], [], None
    base, r, rel, rv, n_ret = g
    with np.errstate(all="ignore"):
        heavy = base & (rv >= Y)
        lo = heavy & (r < MAX_DAY_RET) & (rel > 0) & (rel >= X)
        sh = heavy & (r > -MAX_DAY_RET) & (rel < 0) & (rel <= -X)
    li = np.where(lo)[0]
    li = li[np.argsort(-rel[li], kind="stable")]
    si = np.where(sh)[0]
    si = si[np.argsort(rel[si], kind="stable")]
    longs = [(int(i), float(rel[i]), float(rv[i])) for i in li]
    shorts = [(int(i), float(rel[i]), float(rv[i])) for i in si]
    return longs, shorts, n_ret


def leg(ctx, d, s, side, k, notional, ks, tg, delay=0):
    """One leg decided at the close of slot k, filled at the OPEN of slot k+1+delay, simulated by kit.sim."""
    data = ctx.data
    e = k + 1 + delay
    if e > EXIT_SLOT:
        return None
    entry = float(data.O[d, e, s])
    a = float(data.atr[d, k, s])
    if not (np.isfinite(entry) and entry > 0 and np.isfinite(a) and a > 0):
        return None
    h, l = float(data.H[d, e, s]), float(data.L[d, e, s])
    if np.isfinite(h) and np.isfinite(l) and not h > l:      # entry bar locked at a band -> unfilled
        return None
    if side == "long":
        raw = entry * (1 - MAX_STOP) if ks == "cap5" else max(entry * (1 - ks * a), entry * (1 - MAX_STOP))
        stop = round(raw, 2)
        if stop >= entry:
            return None
        target = entry * (1 + tg * a) if tg else None
    else:
        raw = entry * (1 + MAX_STOP) if ks == "cap5" else min(entry * (1 + ks * a), entry * (1 + MAX_STOP))
        stop = round(raw, 2)
        if stop <= entry:
            return None
        target = entry * (1 - tg * a) if tg else None
    t = kit.sim(data, d, s, side, e, stop=stop, target=target, notional=notional)
    if t:
        t.update(entry_slot=int(e), dec_slot=int(k), stop0=stop,
                 target0=(round(target, 2) if target is not None else np.nan), atr_pct=round(a, 5))
    return t


def cfg_name(c):
    tg = "none" if not c.get("tg") else f"{c['tg']:g}"
    ks = c["ks"] if c["ks"] == "cap5" else f"{c['ks']:g}"
    return f"t{c['t']}_Y{c['Y']:g}_X{c['X'] * 100:g}_N{c['N']}_ks{ks}_tg{tg}"


def run(ctx, cfg, day_idx, delay=0, picker=None):
    """All legs of config cfg over day_idx. picker(d, longs, shorts, n) may replace the picks (benchmarks)."""
    k = kit.close_slot(cfg["t"])
    rows = []
    for d in day_idx:
        longs, shorts, n_ret = candidates(ctx, d, k, cfg["X"], cfg["Y"])
        n = min(cfg["N"], len(longs), len(shorts))
        if n == 0:
            continue
        lp, sp = longs[:n], shorts[:n]
        if picker is not None:
            lp, sp = picker(d, k, lp, sp, n)
        notional = kit.DEPLOY / (2 * n)
        for side, picks in (("long", lp), ("short", sp)):
            for rank, (s, rel, rv) in enumerate(picks, 1):
                t = leg(ctx, d, s, side, k, notional, cfg["ks"], cfg["tg"], delay=delay)
                if t:
                    t.update(rank=rank, n_pairs=n, rel=round(rel, 5), rvol=round(rv, 2), n_ret=round(n_ret, 5))
                    rows.append(t)
    return pd.DataFrame(rows)


def day_frame(tr):
    """One row per traded day: summed net of all legs (the spread's P&L)."""
    g = tr.groupby("date")
    out = pd.DataFrame({"net_0.0003": g["net_0.0003"].sum(), "net_0.0006": g["net_0.0006"].sum(),
                        "legs": g.size()}).reset_index()
    return out


def stats(tr):
    """kit.summary on the leg rows + day-level (spread) yardsticks + per-side diagnostics."""
    s = kit.summary(tr)
    if tr is None or len(tr) == 0:
        s.update(net_2x=0.0, days=0, day_win=0.0, day_pf=0.0, gross_bps=0.0, stop_pct=0.0, tgt_pct=0.0,
                 long_n=0, long_win=0.0, long_net=0.0, short_n=0, short_win=0.0, short_net=0.0)
        return s
    sd = kit.summary(day_frame(tr))
    lo, sh = tr[tr["side"] == "long"], tr[tr["side"] == "short"]
    s.update(days=sd["n"], day_win=sd["win"], day_pf=sd["pf"],
             gross_bps=round(float(tr["ret_bps"].mean()), 1),
             stop_pct=round(100 * float((tr["reason"] == "stop").mean()), 1),
             tgt_pct=round(100 * float((tr["reason"] == "target").mean()), 1),
             long_n=int(len(lo)), long_win=round(100 * float((lo["net_0.0003"] > 0).mean()), 1) if len(lo) else 0.0,
             long_net=round(float(lo["net_0.0003"].sum())),
             long_gross_bps=round(float(lo["ret_bps"].mean()), 1) if len(lo) else 0.0,
             short_n=int(len(sh)), short_win=round(100 * float((sh["net_0.0003"] > 0).mean()), 1) if len(sh) else 0.0,
             short_net=round(float(sh["net_0.0003"].sum())),
             short_gross_bps=round(float(sh["ret_bps"].mean()), 1) if len(sh) else 0.0)
    return s


def block_of(date):
    for b in ("A1", "A2", "B1", "B2"):
        a, z = PERIODS[b]
        if a <= date <= z:
            return b
    return "other"


def block_table(tr, slip=0.0003):
    """Per 12-month block: legs, days, leg win %, day win %, net, net_2x, positive months, what Rs2L becomes."""
    col, col2 = f"net_{slip}", f"net_{round(2 * slip, 6)}"
    rows = []
    t = tr.assign(block=tr["date"].map(block_of), m=tr["date"].str[:7])
    for b, g in t.groupby("block"):
        dfr = day_frame(g)
        mon = g.groupby("m")[col].sum()
        net = float(g[col].sum())
        rows.append(dict(block=b, start=g["date"].min(), end=g["date"].max(), legs=len(g), days=len(dfr),
                         leg_win=round(100 * float((g[col] > 0).mean()), 1),
                         day_win=round(100 * float((dfr[col] > 0).mean()), 1),
                         net=round(net), net_2x=round(float(g[col2].sum())),
                         months_pos=int((mon > 0).sum()), months=int(len(mon)),
                         end_on_2L=round(kit.CAPITAL + net), ret_pct=round(100 * net / kit.CAPITAL, 1)))
    return pd.DataFrame(rows)
