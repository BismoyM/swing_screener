"""
sel_core.py -- shared core for the "selective strength" intraday study (LONG ONLY).

One code path for BOTH data sources, so the in-sample (Angel cache) and the fresh
holdout (Yahoo) are evaluated identically:
  build_panel()   dict of IST-naive 5-min frames -> dense (day x slot x symbol) arrays
  Features        prior close, 10-session median 5-min turnover, cumulative first-N-minute
                  volume vs its 10-session average for the SAME window (RVOL), ATR% of the
                  last 14 completed bars (as intraday_v2.atr_pct)
  pick()/run()    selection at a decision bar CLOSE, entry at the NEXT bar's OPEN
  sim_trade()     stop checked on every bar's low from the entry bar (fill min(stop, open)),
                  optional target (stop wins ties), else exit at the 15:10 bar close (15:15
                  square-off); costs = intraday_paper_engine.calculate_intraday_charges on
                  slipped fills + adverse slippage per side.

No look-ahead: every feature used at decision slot k is built from bars <= k of the
same day plus prior sessions only.  Slot k = bar starting 09:15 + 5k minutes; the
decision "at 10:15" is the CLOSE of slot 11 (10:10-10:15 bar); entry = OPEN of slot 12.
"""
import os
import sys
import math
import warnings

import numpy as np
import pandas as pd

REPO = "/root/Bismoy_new/bismoy/swing_screener"
sys.path.insert(0, REPO)
from intraday_paper_engine import calculate_intraday_charges   # noqa: E402

SLOT0 = 9 * 60 + 15
NSLOT = 75                      # 09:15 .. 15:25 bar starts
SQ_SLOT = 71                    # 15:10 bar; its CLOSE is the 15:15 square-off price
CAPITAL_DEPLOY = 198_000.0      # Rs 2L pool, 1% left for charges
MIN_PRICE = 100.0
MIN_MED_TURNOVER = 50e5         # Rs 50 lakh median 5-min turnover (intraday_v2.turnover_universe)
TO_LOOKBACK, TO_MIN_SESS = 10, 3
RVOL_LOOKBACK, RVOL_MIN_SESS = 10, 5
MAX_DAY_RET, MAX_GAP = 0.18, 0.20      # intraday_v2 circuit / corporate-action guards
MAX_STOP_FRAC = 0.05                   # intraday_v2.stop_for cap
ATR_N = 14


def hhmm_to_dec_slot(hhmm):
    """'1015' -> slot whose CLOSE is 10:15 (=11)."""
    h, m = int(hhmm[:2]), int(hhmm[2:])
    return (h * 60 + m - SLOT0) // 5 - 1


# --------------------------------------------------------------------------- panel
def _to_slots(df):
    idx = df.index
    mins = idx.hour * 60 + idx.minute
    off = mins - SLOT0
    ok = (off >= 0) & (off < NSLOT * 5) & (off % 5 == 0) & (idx.second == 0)
    df, idx = df[ok], idx[ok]
    out = pd.DataFrame({"date": idx.normalize(), "slot": (idx.hour * 60 + idx.minute - SLOT0) // 5,
                        "O": df["Open"].values.astype(float), "H": df["High"].values.astype(float),
                        "L": df["Low"].values.astype(float), "C": df["Close"].values.astype(float),
                        "V": df["Volume"].values.astype(float)})
    return out.drop_duplicates(subset=["date", "slot"], keep="last")


def build_panel(frames, nifty, end=None):
    """frames: {sym: IST-naive 5-min OHLCV}; nifty: same for the index. Trading days =
    days on which NIFTY has bars (<= end)."""
    nf = _to_slots(nifty)
    if end is not None:
        nf = nf[nf["date"] <= pd.Timestamp(end)]
    dates = sorted(set(nf["date"]))
    di = {d: i for i, d in enumerate(dates)}
    syms = sorted(frames)
    D, S = len(dates), len(syms)
    arr = {k: np.full((D, NSLOT, S), np.nan) for k in "OHLCV"}
    for j, s in enumerate(syms):
        f = _to_slots(frames[s])
        f = f[f["date"].isin(di)]
        if f.empty:
            continue
        r = f["date"].map(di).values
        c = f["slot"].values.astype(int)
        for k in "OHLCV":
            arr[k][r, c, j] = f[k].values
    narr = {k: np.full((D, NSLOT), np.nan) for k in "OHLC"}
    r = nf["date"].map(di).values
    c = nf["slot"].values.astype(int)
    for k in "OHLC":
        narr[k][r, c] = nf[k].values
    return dict(O=arr["O"], H=arr["H"], L=arr["L"], C=arr["C"], V=arr["V"],
                NO=narr["O"], NH=narr["H"], NL=narr["L"], NC=narr["C"],
                dates=np.array([d.strftime("%Y-%m-%d") for d in dates]), syms=np.array(syms))


def save_panel(p, path):
    np.savez_compressed(path, **p)


def load_panel(path):
    z = np.load(path, allow_pickle=False)
    return {k: z[k] for k in z.files}


# --------------------------------------------------------------------------- features
def _last_valid(x2d):
    """x2d: (T, S) -> last non-nan value per column (nan if none)."""
    ok = ~np.isnan(x2d)
    T = x2d.shape[0]
    idx = np.where(ok.any(0), T - 1 - np.argmax(ok[::-1], axis=0), -1)
    return np.where(idx >= 0, x2d[np.clip(idx, 0, T - 1), np.arange(x2d.shape[1])], np.nan)


class Data:
    def __init__(self, p):
        self.O, self.H, self.L, self.C, self.V = p["O"], p["H"], p["L"], p["C"], p["V"]
        self.NO, self.NC = p["NO"], p["NC"]
        self.dates = [str(d) for d in p["dates"]]
        self.syms = [str(s) for s in p["syms"]]
        D, T, S = self.C.shape
        self.D, self.T, self.S = D, T, S
        # prior close = previous session's last 5-min close (as in the backtest + live)
        last = np.vstack([_last_valid(self.C[d])[None, :] for d in range(D)])
        self.pc = np.vstack([np.full((1, S), np.nan), last[:-1]])
        nlast = np.array([_last_valid(self.NC[d][:, None])[0] for d in range(D)])
        self.npc = np.concatenate([[np.nan], nlast[:-1]])
        self.n_open = self.NO[:, 0]
        # 10-session median 5-min turnover, prior sessions only
        TO = self.C * self.V
        med = np.full((D, S), np.nan)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            for d in range(D):
                lo = max(0, d - TO_LOOKBACK)
                if d - lo < TO_MIN_SESS:
                    continue
                med[d] = np.nanmedian(TO[lo:d].reshape(-1, S), axis=0)
        self.med_to = med
        # cumulative volume from 09:15 through slot k, and bar counts
        Vz = np.where(np.isnan(self.V), 0.0, self.V)
        self.cumV = np.cumsum(Vz, axis=1)
        self.nbar = np.cumsum(~np.isnan(self.C), axis=1)
        # ATR% = mean (H-L)/C of the last 14 completed (existing) bars, continuous across days
        rng = ((self.H - self.L) / self.C).reshape(D * T, S)
        atr = np.full((D * T, S), np.nan)
        for j in range(S):
            sr = pd.Series(rng[:, j])
            v = sr.dropna()
            if len(v) < ATR_N:
                continue
            atr[:, j] = v.rolling(ATR_N, min_periods=ATR_N).mean().reindex(sr.index).ffill().values
        self.atr_pct = atr.reshape(D, T, S)
        self._rvol_cache = {}

    def rvol(self, k):
        """cum volume 09:15..slot k today / mean of the same window over the previous
        RVOL_LOOKBACK sessions in which the symbol traded at least half the bars."""
        if k in self._rvol_cache:
            return self._rvol_cache[k]
        cv = self.cumV[:, k, :]
        present = self.nbar[:, k, :] >= (k + 1) / 2.0
        hist = np.where(present, cv, np.nan)
        out = np.full((self.D, self.S), np.nan)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            for d in range(self.D):
                lo = max(0, d - RVOL_LOOKBACK)
                blk = hist[lo:d]
                n = (~np.isnan(blk)).sum(0) if len(blk) else np.zeros(self.S)
                avg = np.nanmean(blk, axis=0) if len(blk) else np.full(self.S, np.nan)
                ok = (n >= RVOL_MIN_SESS) & (avg > 0)
                out[d] = np.where(ok, cv[d] / np.where(ok, avg, 1.0), np.nan)
        self._rvol_cache[k] = out
        return out


# --------------------------------------------------------------------------- strategy
def candidates(data, d, k, cfg, exclude=()):
    """Names qualifying at the CLOSE of slot k on day d, best relative strength first."""
    if not (np.isfinite(data.npc[d]) and np.isfinite(data.NC[d, k])):
        return []
    n_ret = data.NC[d, k] / data.npc[d] - 1
    if cfg.get("mkt", "up") == "up" and not (n_ret > 0):
        return []
    Ck, pc, O0 = data.C[d, k], data.pc[d], data.O[d, 0]
    with np.errstate(all="ignore"):
        r_pc = Ck / pc - 1
        gap = O0 / pc - 1
        rel = r_pc - n_ret
    use_rv = cfg.get("rvol") is not None              # None only for the reference-rule validation
    rv = data.rvol(k)[d] if use_rv else np.full(data.S, np.nan)
    ok = np.isfinite(Ck) & np.isfinite(pc) & np.isfinite(O0)
    if use_rv:
        ok &= np.isfinite(rv)
    with np.errstate(all="ignore"):
        ok &= pc > MIN_PRICE
        ok &= data.med_to[d] >= MIN_MED_TURNOVER
        ok &= np.abs(gap) < MAX_GAP
        ok &= r_pc < MAX_DAY_RET
        ok &= data.H[d, k] > data.L[d, k]                  # decision bar traded (not frozen)
        ok &= rel >= cfg["rs"]
        if use_rv:
            ok &= rv >= cfg["rvol"]
    idx = [i for i in np.where(ok)[0] if i not in exclude]
    idx.sort(key=lambda i: -rel[i])
    return [(i, float(rel[i]), float(rv[i]), float(n_ret)) for i in idx]


def sim_trade(data, d, s, e, notional, cfg, slips):
    """Enter at OPEN of slot e; returns dict with net at each slippage level."""
    entry_raw = data.O[d, e, s]
    if not np.isfinite(entry_raw) or entry_raw <= 0:
        return None
    shares = int(notional // entry_raw)
    if shares < 1:
        return None
    a = data.atr_pct[d, e - 1, s]
    if not np.isfinite(a) or a <= 0:
        return None
    stop = round(max(entry_raw * (1 - cfg["atr"] * a), entry_raw * (1 - MAX_STOP_FRAC)), 2)
    if stop >= entry_raw:
        return None
    tgt = None
    if cfg.get("tgt"):
        tgt = entry_raw * (1 + cfg["tgt"] * a)
    exit_raw, reason, xslot, last_close = None, None, None, None
    for j in range(e, SQ_SLOT + 1):
        o, h, l, c = data.O[d, j, s], data.H[d, j, s], data.L[d, j, s], data.C[d, j, s]
        if not np.isfinite(c):
            continue
        if l <= stop:                                     # stop wins ties
            exit_raw = min(stop, o) if np.isfinite(o) else stop
            reason, xslot = "stop", j
            break
        if tgt is not None and h >= tgt:
            exit_raw, reason, xslot = tgt, "target", j
            break
        last_close = c
    if exit_raw is None:
        if last_close is None:
            return None
        exit_raw, reason, xslot = float(last_close), "eod", SQ_SLOT
    row = dict(date=data.dates[d], sym=data.syms[s], entry_slot=int(e), entry=round(float(entry_raw), 2),
               exit=round(float(exit_raw), 2), shares=shares, notional=round(shares * entry_raw, 0),
               stop0=stop, atr_pct=round(float(a), 5), reason=reason, exit_slot=int(xslot),
               gross=shares * (exit_raw - entry_raw),
               ret_bps=1e4 * (exit_raw / entry_raw - 1))
    for sl in slips:
        ef, xf = entry_raw * (1 + sl), exit_raw * (1 - sl)
        ch = calculate_intraday_charges(ef, xf, shares)["total"]
        row[f"net_{sl}"] = shares * (xf - ef) - ch
    return row


def run(data, cfg, day_idx, slips=(0.0003, 0.0006)):
    """cfg keys: mode ('fixed' with t='1015' | 'scan' with t0/t1), rs, rvol, k, atr,
    mkt ('up'|'all'), tgt (None or ATR multiple), size ('split' = 1.98L/n picked at the
    decision, 'fixedk' = 1.98L/k)."""
    rows = []
    for d in day_idx:
        if cfg["mode"] == "fixed":
            k = hhmm_to_dec_slot(cfg["t"])
            picks = candidates(data, d, k, cfg)[: cfg["k"]]
            if not picks:
                continue
            n = len(picks) if cfg.get("size", "split") == "split" else cfg["k"]
            for (s, rel, rv, nr) in picks:
                t = sim_trade(data, d, s, k + 1, CAPITAL_DEPLOY / n, cfg, slips)
                if t:
                    t.update(rel=round(rel, 4), rvol=round(rv, 2), n_ret=round(nr, 4), dec_slot=k)
                    rows.append(t)
        else:                                            # scan window, first triggers
            taken = []
            for k in range(hhmm_to_dec_slot(cfg["t0"]), hhmm_to_dec_slot(cfg["t1"]) + 1):
                if len(taken) >= cfg["k"]:
                    break
                for (s, rel, rv, nr) in candidates(data, d, k, cfg, exclude=taken)[: cfg["k"] - len(taken)]:
                    taken.append(s)
                    t = sim_trade(data, d, s, k + 1, CAPITAL_DEPLOY / cfg["k"], cfg, slips)
                    if t:
                        t.update(rel=round(rel, 4), rvol=round(rv, 2), n_ret=round(nr, 4), dec_slot=k)
                        rows.append(t)
    return pd.DataFrame(rows)


# --------------------------------------------------------------------------- metrics
IS_MONTHS = [("2026-03-18", "2026-04-17"), ("2026-04-18", "2026-05-17"), ("2026-05-18", "2026-06-17"),
             ("2026-06-18", "2026-07-17"), ("2026-07-18", "2026-08-17"), ("2026-08-18", "2026-09-17")]


def metrics(tr, slip=0.0003, months=None):
    if tr is None or len(tr) == 0:
        return dict(n=0, win=0.0, pf=0.0, net=0.0, net_2x=0.0, gross=0.0, gross_bps=0.0,
                    net_ex_top3=0.0, months_pos=0, days=0, t_day=0.0, maxdd=0.0, monthly={})
    net = tr[f"net_{slip}"].values
    pos, neg = net[net > 0].sum(), -net[net < 0].sum()
    daily = tr.groupby("date")[f"net_{slip}"].sum().sort_index()
    nd = len(daily)
    sd = daily.std(ddof=1) if nd > 1 else 0.0
    t_day = daily.mean() / (sd / math.sqrt(nd)) if nd > 1 and sd > 0 else 0.0
    eq = daily.cumsum().values
    dd = float((eq - np.maximum.accumulate(np.concatenate([[0.0], eq]))[1:]).min())
    mo = {}
    if months:
        for a, b in months:
            m = tr[(tr["date"] >= a) & (tr["date"] <= b)]
            mo[f"{a[5:]}..{b[5:]}"] = round(float(m[f"net_{slip}"].sum()), 0)
    s2 = f"net_{round(slip * 2, 6)}"
    return dict(n=int(len(tr)), win=round(100 * float((net > 0).mean()), 1),
                pf=round(pos / neg, 3) if neg > 0 else float("inf"),
                net=round(float(net.sum()), 0),
                net_2x=round(float(tr[s2].sum()), 0) if s2 in tr else None,
                gross=round(float(tr["gross"].sum()), 0),
                gross_bps=round(float(tr["ret_bps"].mean()), 1),
                net_ex_top3=round(float(np.sort(net)[:-3].sum()) if len(net) > 3 else 0.0, 0),
                months_pos=int(sum(v > 0 for v in mo.values())), days=nd, t_day=round(float(t_day), 2),
                maxdd=round(min(dd, 0.0), 0), monthly=mo)


def calendar_months(tr, slip=0.0003):
    if tr is None or len(tr) == 0:
        return {}
    g = tr.assign(m=tr["date"].str[:7]).groupby("m")[f"net_{slip}"].sum().round(0)
    return {k: float(v) for k, v in g.items()}


def cfg_name(c):
    if c["mode"] == "fixed":
        s = f"t{c['t']}"
    else:
        s = f"scan{c['t0']}-{c['t1']}"
    s += f"_rs{c['rs']*100:g}_rv{c['rvol']:g}_k{c['k']}_atr{c['atr']:g}_{c.get('mkt', 'up')}"
    if c.get("tgt"):
        s += f"_tgt{c['tgt']:g}"
    if c.get("size", "split") != "split":
        s += f"_{c['size']}"
    return s
