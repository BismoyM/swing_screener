"""
rs_core.py -- engine for the regime-switching family (agents/r2_regime_switch). Rules: prereg.json.

Slow regime (known before the open, from kit.daily closes of days < d) picks the side for the day:
UP -> the live selective-strength LONG entry (10:25-bar decision, rel >= 4%, RVOL >= 3, top 2);
DOWN -> the round-1 weakness SHORT entry (10:10-bar decision, rel <= -3%, RVOL >= 3, top 1);
NEUTRAL / undefined -> no trade. Exit packages T (3 ATR stop, no target) and H (2 ATR stop, 1 ATR target),
both capped at 5%, exit 15:15. Every trade goes through kit.sim.

No look-ahead: a decision at the CLOSE of slot k uses slots <= k of day d and days < d; the fill is the
OPEN of slot k+1 (k+2 for the late-entry diagnostic). Memory: only (D,S) slices of one slot are copied.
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

MIN_PRICE, MIN_TO, MAX_GAP, MAX_DAY_RET, MAX_STOP = 100.0, 50e5, 0.20, 0.18, 0.05
RV_LOOKBACK, RV_MIN = 10, 5
EXIT_SLOT = kit.close_slot("1515")                     # 71 = the 15:10 bar, closed at 15:15
SLEEVES = {"long": dict(side="long", k=kit.close_slot("1030"), X=0.04, Y=3.0, top=2),     # k = 14
           "short": dict(side="short", k=kit.close_slot("1015"), X=0.03, Y=3.0, top=1)}   # k = 11
PKG = {"T": dict(katr=3.0, tgt=None), "H": dict(katr=2.0, tgt=1.0)}
BANDS = {"SMA20": 0.010, "SMA50": 0.015, "SMA100": 0.020, "TR10": 0.010, "BR50": 0.10}
INDICATORS = list(BANDS)
A_PERIOD = ("2022-11-01", "2024-10-31")
B_PERIOD = ("2024-11-01", "2026-11-03")
UP, DOWN, NEUTRAL, UNDEF = 1, -1, 0, 9


class Ctx:
    """kit.load() + per-slot RVOL cache + daily bars."""

    def __init__(self, data, dl=None):
        self.data = data
        self.dl = dl
        self._rv = {}

    def rvol(self, k):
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


# ----------------------------------------------------------------------------------------------- regime
def regime_x(data, dl):
    """Raw regime indicator per day d, using kit.daily closes of days < d only. NaN = undefined."""
    D = data.D
    NC = np.asarray(dl.NC, dtype=np.float64)
    out = {}
    for name, N in (("SMA20", 20), ("SMA50", 50), ("SMA100", 100)):
        x = np.full(D, np.nan)
        for d in range(N, D):
            w = NC[d - N:d]
            if np.isfinite(w).all():
                x[d] = NC[d - 1] / w.mean() - 1.0
        out[name] = x
    x = np.full(D, np.nan)
    for d in range(11, D):
        if np.isfinite(NC[d - 1]) and np.isfinite(NC[d - 11]) and NC[d - 11] > 0:
            x[d] = NC[d - 1] / NC[d - 11] - 1.0
    out["TR10"] = x
    C = np.asarray(dl.C, dtype=np.float64)
    x = np.full(D, np.nan)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        for d in range(50, D):
            w = C[d - 50:d]
            full = np.isfinite(w).all(0)
            liq = (np.asarray(data.med_to[d]) >= MIN_TO) & (np.asarray(data.pc[d]) > MIN_PRICE) & full
            if liq.sum() >= 50:
                x[d] = float((C[d - 1, liq] > w[:, liq].mean(0)).mean()) - 0.5
    out["BR50"] = x
    return out


def regime_state(x, band):
    st = np.full(len(x), UNDEF, dtype=np.int8)
    ok = np.isfinite(x)
    st[ok & (x > band)] = UP
    st[ok & (x < -band)] = DOWN
    st[ok & (x >= -band) & (x <= band)] = NEUTRAL
    return st


# ----------------------------------------------------------------------------------------------- sleeves
def nifty_ret(data, d, k):
    npc, nc = float(data.npc[d]), float(data.NC[d, k])
    if not (np.isfinite(npc) and np.isfinite(nc) and npc > 0):
        return None
    return nc / npc - 1.0


def universe_mask(data, d, k, side):
    """Guards only (no rel / RVOL): finite prices, pc > 100, med_to >= 50 lakh, |gap| < 20%,
    decision bar traded, circuit guard. Returns (mask, rel) or (None, None) when NIFTY is missing."""
    n_ret = nifty_ret(data, d, k)
    if n_ret is None:
        return None, None, None
    Ck = np.asarray(data.C[d, k], dtype=np.float64)
    pc = np.asarray(data.pc[d], dtype=np.float64)
    O0 = np.asarray(data.O[d, 0], dtype=np.float64)
    Hk = np.asarray(data.H[d, k], dtype=np.float64)
    Lk = np.asarray(data.L[d, k], dtype=np.float64)
    mto = np.asarray(data.med_to[d], dtype=np.float64)
    with np.errstate(all="ignore"):
        r = Ck / pc - 1.0
        rel = r - n_ret
        ok = np.isfinite(Ck) & np.isfinite(pc) & np.isfinite(O0)
        ok &= pc > MIN_PRICE
        ok &= mto >= MIN_TO
        ok &= np.abs(O0 / pc - 1.0) < MAX_GAP
        ok &= Hk > Lk
        ok &= (r < MAX_DAY_RET) if side == "long" else (r > -MAX_DAY_RET)
    return ok, rel, n_ret


def cands(ctx, d, sleeve, gate):
    """Names qualifying at the CLOSE of slot k on day d, best first: [(s, rel, rvol, n_ret)]."""
    side, k, X, Y = sleeve["side"], sleeve["k"], sleeve["X"], sleeve["Y"]
    ok, rel, n_ret = universe_mask(ctx.data, d, k, side)
    if ok is None:
        return []
    if gate and side == "long" and not n_ret > 0:
        return []
    if gate and side == "short" and not n_ret < 0:
        return []
    rv = ctx.rvol(k)[d]
    with np.errstate(all="ignore"):
        ok = ok & np.isfinite(rv) & (rv >= Y)
        ok &= (rel >= X) if side == "long" else (rel <= -X)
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
        t.update(di=int(d), entry_slot=int(e), dec_slot=int(k), stop0=stop,
                 target0=(round(target, 2) if target is not None else np.nan), atr_pct=round(a, 5))
    return t


def run_sleeve(ctx, name, pkg, gate, days, frozen_guard=True, delay=0):
    sl, p = SLEEVES[name], PKG[pkg]
    rows = []
    for d in days:
        picks = cands(ctx, d, sl, gate)[: sl["top"]]
        if not picks:
            continue
        n = len(picks)
        for rank, (s, rel, rv, nr) in enumerate(picks, 1):
            t = trade(ctx, d, s, sl["side"], sl["k"], kit.DEPLOY / n, p["katr"], p["tgt"], delay=delay,
                      frozen_guard=frozen_guard)
            if t:
                t.update(rank=rank, n_picks=n, rel=round(rel, 4), rvol=round(rv, 2), n_ret=round(nr, 4),
                         sleeve=name)
                rows.append(t)
    return pd.DataFrame(rows)


# ----------------------------------------------------------------------------------------------- configs
def cfg_name(ind, banded, pkg, gate):
    return f"{ind}_{'band' if banded else 'b0'}_{pkg}_{'gON' if gate else 'gOFF'}"


def grid():
    out = []
    for ind in INDICATORS:
        for banded in (False, True):
            for pkg in ("T", "H"):
                for gate in (True, False):
                    out.append(dict(ind=ind, banded=banded, pkg=pkg, gate=gate, name=cfg_name(ind, banded, pkg, gate)))
    return out


def neighbours(c):
    return [cfg_name(c["ind"], not c["banded"], c["pkg"], c["gate"]),
            cfg_name(c["ind"], c["banded"], c["pkg"], not c["gate"])]


def compose(long_tr, short_tr, state):
    """UP day -> that day's long-sleeve trades; DOWN day -> short-sleeve trades; else nothing."""
    parts = []
    if long_tr is not None and len(long_tr):
        parts.append(long_tr[state[long_tr["di"].values] == UP])
    if short_tr is not None and len(short_tr):
        parts.append(short_tr[state[short_tr["di"].values] == DOWN])
    if not parts:
        return pd.DataFrame()
    tr = pd.concat(parts, ignore_index=True)
    return tr.sort_values(["di", "entry_slot", "rank"], kind="stable").reset_index(drop=True)


def compose_noreg(long_tr, short_tr):
    """One book, no regime: the 10:10 short decision comes first; if it opened a position the 10:30 long
    is skipped that day."""
    sdays = set(short_tr["di"].values) if len(short_tr) else set()
    lt = long_tr[~long_tr["di"].isin(sdays)] if len(long_tr) else long_tr
    tr = pd.concat([lt, short_tr], ignore_index=True)
    return tr.sort_values(["di", "entry_slot", "rank"], kind="stable").reset_index(drop=True)


# ----------------------------------------------------------------------------------------------- metrics
def period_days(data, a, b):
    return [i for i, x in enumerate(data.dates) if a <= x <= b]


def sel(tr, a, b):
    if tr is None or len(tr) == 0:
        return tr
    return tr[(tr["date"] >= a) & (tr["date"] <= b)]


def stats(tr):
    s = kit.summary(tr)
    if tr is None or len(tr) == 0:
        s.update(net_2x=0, gross_bps=0.0, stop_pct=0.0, tgt_pct=0.0, days=0)
        return s
    s.update(gross_bps=round(float(tr["ret_bps"].mean()), 1),
             stop_pct=round(100 * float((tr["reason"] == "stop").mean()), 1),
             tgt_pct=round(100 * float((tr["reason"] == "target").mean()), 1),
             days=int(tr["date"].nunique()))
    return s


def twelve_month_periods(start, end):
    """[(label, a, b)] 12-month periods anchored at start; a trailing stub < 31 days is merged."""
    s, e = pd.Timestamp(start), pd.Timestamp(end)
    out, a = [], s
    while a <= e:
        b = a + pd.DateOffset(years=1) - pd.Timedelta(days=1)
        out.append([a, min(b, e)])
        a = b + pd.Timedelta(days=1)
    if len(out) > 1 and (out[-1][1] - out[-1][0]).days < 31:
        out[-2][1] = out[-1][1]
        out.pop()
    return [(f"{x.strftime('%Y-%m-%d')}..{y.strftime('%Y-%m-%d')}", x.strftime("%Y-%m-%d"), y.strftime("%Y-%m-%d"))
            for x, y in out]


def year_table(tr, start, end, slip=0.0003):
    rows = []
    for lab, a, b in twelve_month_periods(start, end):
        t = sel(tr, a, b)
        s = stats(t)
        months = t["date"].str[:7].nunique() if len(t) else 0
        mpos = int((t.assign(m=t["date"].str[:7]).groupby("m")[f"net_{slip}"].sum() > 0).sum()) if len(t) else 0
        rows.append(dict(period=lab, trades=s["n"], win=s["win"], net=s["net"], net_2x=s.get("net_2x"),
                         months_traded=months, months_pos=mpos, end_on_2L=round(kit.CAPITAL + s["net"])))
    return pd.DataFrame(rows)
