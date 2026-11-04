"""
sp_core.py -- swing pullback in long-term uptrends (Round 2).  See prereg.json for the rules.

precompute(data)        -> per-session (D, S) arrays built from the 5-minute panel, one session at a time
indicators(pre, timing) -> decision price, SMA200, RSI2, ATR%, SMA5, depth, NIFTY filter for timing C or O/L
simulate(...)           -> one continuous portfolio run (K slots, fixed slices), list of trade dicts

No look-ahead:
  timing C : decision on the 15:10 bar close (slot 71), fills at the first open in slots 72..74
  timing O : decision on the full-session close of d, fills at the first open of d+1
  timing L : decision on the full close of d, buy limit C_d*(1-0.5*atr) live during d+1 only
Stops are resting orders checked on every 5-minute bar after the fill (the fill bar counts, as in kit.sim).
"""
import math
import os
import sys
from types import SimpleNamespace

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
LAB = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, LAB)
import kit  # noqa: E402

DEC_SLOT = 71          # the 15:10 bar (closes 15:15)
FILL_SLOT = 72         # the 15:15 bar
LAST_SLOT = 74
SLIPS = kit.SLIPS


# ----------------------------------------------------------------------------------------------- precompute
def precompute(data, verbose=False):
    """Per-session arrays (D, S) float32 from the 5-minute panel; reads one session at a time."""
    import warnings
    D, S = data.D, data.S
    names = ["O", "H", "L", "C", "P71", "O72", "Lpre", "Lpost"]
    out = {k: np.full((D, S), np.nan, dtype=np.float32) for k in names}
    out["FS"] = np.full((D, S), -1, dtype=np.int16)      # slot of the first bar of the session
    out["S72"] = np.full((D, S), -1, dtype=np.int16)     # slot of the first bar in 72..74
    NC = np.full(D, np.nan, dtype=np.float32)
    N71 = np.full(D, np.nan, dtype=np.float32)
    cols = np.arange(S)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        for d in range(D):
            o = np.asarray(data.O[d]); h = np.asarray(data.H[d]); l = np.asarray(data.L[d]); c = np.asarray(data.C[d])
            ok = ~np.isnan(c) & ~np.isnan(o)
            anyok = ok.any(0)
            first = np.where(anyok, np.argmax(ok, axis=0), -1)
            last = np.where(anyok, c.shape[0] - 1 - np.argmax(ok[::-1], axis=0), -1)
            out["O"][d] = np.where(first >= 0, o[np.clip(first, 0, None), cols], np.nan)
            out["C"][d] = np.where(last >= 0, c[np.clip(last, 0, None), cols], np.nan)
            out["H"][d] = np.where(anyok, np.nanmax(np.where(ok, h, np.nan), axis=0), np.nan)
            out["L"][d] = np.where(anyok, np.nanmin(np.where(ok, l, np.nan), axis=0), np.nan)
            out["FS"][d] = first
            # decision price: latest close at a slot <= 71
            okp = ok[:DEC_SLOT + 1]
            anyp = okp.any(0)
            lastp = np.where(anyp, DEC_SLOT - np.argmax(okp[::-1], axis=0), -1)
            out["P71"][d] = np.where(lastp >= 0, c[np.clip(lastp, 0, None), cols], np.nan)
            out["Lpre"][d] = np.where(anyp, np.nanmin(np.where(okp, l[:DEC_SLOT + 1], np.nan), axis=0), np.nan)
            okq = ok[FILL_SLOT:]
            anyq = okq.any(0)
            fq = np.where(anyq, FILL_SLOT + np.argmax(okq, axis=0), -1)
            out["O72"][d] = np.where(fq >= 0, o[np.clip(fq, 0, None), cols], np.nan)
            out["S72"][d] = fq
            out["Lpost"][d] = np.where(anyq, np.nanmin(np.where(okq, l[FILL_SLOT:], np.nan), axis=0), np.nan)
            n = np.asarray(data.NC[d])
            nv = ~np.isnan(n)
            NC[d] = n[nv][-1] if nv.any() else np.nan
            nv71 = nv[:DEC_SLOT + 1]
            N71[d] = n[:DEC_SLOT + 1][nv71][-1] if nv71.any() else np.nan
            if verbose and d % 200 == 0:
                print(f"  precompute {d}/{D} {data.dates[d]}", flush=True)
    out.update(NC=NC, N71=N71, med_to=np.asarray(data.med_to, dtype=np.float32).copy(),
               dates=list(data.dates), syms=list(data.syms), D=D, S=S)
    return SimpleNamespace(**out)


def save_pre(pre, path):
    np.savez(path, **{k: v for k, v in vars(pre).items() if isinstance(v, np.ndarray)},
             dates=np.array(pre.dates), syms=np.array(pre.syms))


def load_pre(path):
    z = np.load(path, allow_pickle=False)
    d = {k: z[k] for k in z.files}
    d["dates"] = [str(x) for x in d["dates"]]
    d["syms"] = [str(x) for x in d["syms"]]
    d["D"], d["S"] = len(d["dates"]), len(d["syms"])
    return SimpleNamespace(**d)


# ----------------------------------------------------------------------------------------------- indicators
def _ffill(a):
    """Forward-fill NaNs down axis 0 (last valid value at or before each row)."""
    out = a.copy()
    for d in range(1, a.shape[0]):
        m = np.isnan(out[d])
        out[d, m] = out[d - 1, m]
    return out


def _shift(a, k, fill=np.nan):
    out = np.full_like(a, fill)
    if k > 0:
        out[k:] = a[:-k]
    return out


def _rsi(ag, al):
    with np.errstate(all="ignore"):
        r = 100.0 - 100.0 / (1.0 + ag / al)
    r = np.where(al == 0, np.where(ag > 0, 100.0, 50.0), r)
    return np.where(np.isnan(ag) | np.isnan(al), np.nan, r)


def _rsi_state(C):
    """Wilder RSI(2) state after each session (alpha 1/2), carried through missing sessions."""
    D, S = C.shape
    AG = np.full((D, S), np.nan)
    AL = np.full((D, S), np.nan)
    ag = np.full(S, np.nan); al = np.full(S, np.nan); prev = np.full(S, np.nan)
    for d in range(D):
        c = C[d].astype(np.float64)
        valid = ~np.isnan(c)
        hp = valid & ~np.isnan(prev)
        chg = np.where(hp, c - prev, 0.0)
        g, lo = np.maximum(chg, 0.0), np.maximum(-chg, 0.0)
        seed = hp & np.isnan(ag)
        upd = hp & ~np.isnan(ag)
        ag = np.where(seed, g, np.where(upd, (ag + g) / 2.0, ag))
        al = np.where(seed, lo, np.where(upd, (al + lo) / 2.0, al))
        prev = np.where(valid, c, prev)
        AG[d], AL[d] = ag, al
    return AG, AL


def _window_sum(a, n):
    """Sum and count of valid values of a over the n rows ending at each row (inclusive)."""
    v = np.nan_to_num(a.astype(np.float64))
    cnt = (~np.isnan(a)).astype(np.int32)
    cs = np.cumsum(v, axis=0)
    cc = np.cumsum(cnt, axis=0)
    s = cs.copy(); c = cc.copy()
    s[n:] -= cs[:-n]; c[n:] -= cc[:-n]
    return s, c


def indicators(pre, timing):
    """All decision-time quantities for timing 'C' (15:10 decision) or 'O'/'L' (full-close decision)."""
    C = pre.C.astype(np.float64)
    H = pre.H.astype(np.float64)
    L = pre.L.astype(np.float64)
    LC = _ffill(C)                       # last valid close at or before d
    prevC = _shift(LC, 1)                # last valid close strictly before d
    # true range in % of the previous close (completed sessions)
    with np.errstate(all="ignore"):
        TRp = (np.maximum(H, prevC) - np.minimum(L, prevC)) / prevC
    trs, trc = _window_sum(TRp, 14)
    atr_full = np.where(trc == 14, trs / 14.0, np.nan)          # sessions d-13..d
    AG, AL = _rsi_state(C)
    s200, c200 = _window_sum(C, 200)
    nc = pre.NC.astype(np.float64)[:, None]
    ns200, nc200 = _window_sum(nc, 200)
    if timing == "C":
        P = pre.P71.astype(np.float64)
        atr = _shift(atr_full, 1)                                  # sessions d-14..d-1
        ag0, al0 = _shift(AG, 1), _shift(AL, 1)
        with np.errstate(all="ignore"):
            chg = P - prevC
        g, lo = np.maximum(chg, 0.0), np.maximum(-chg, 0.0)
        rsi = _rsi((ag0 + g) / 2.0, (al0 + lo) / 2.0)
        # sum of the 199 previous closes = window_sum(C,199) at d-1
        s199, c199 = _window_sum(C, 199)
        s199, c199 = _shift(s199, 1, 0.0), _shift(c199.astype(np.float64), 1, 0.0)
        sma200 = np.where((c199 == 199) & ~np.isnan(P), (s199 + np.nan_to_num(P)) / 200.0, np.nan)
        s4, c4 = _window_sum(C, 4)
        s4, c4 = _shift(s4, 1, 0.0), _shift(c4.astype(np.float64), 1, 0.0)
        sma5 = np.where((c4 >= 3) & ~np.isnan(P), (s4 + np.nan_to_num(P)) / (c4 + 1.0), np.nan)
        NP = pre.N71.astype(np.float64)
        n199, nc199 = _window_sum(nc, 199)
        n199, nc199 = _shift(n199, 1, 0.0)[:, 0], _shift(nc199.astype(np.float64), 1, 0.0)[:, 0]
        nsma = np.where((nc199 == 199) & ~np.isnan(NP), (n199 + np.nan_to_num(NP)) / 200.0, np.nan)
    else:
        P = C
        atr = atr_full
        rsi = _rsi(AG, AL)
        sma200 = np.where(c200 == 200, s200 / 200.0, np.nan)
        s5, c5 = _window_sum(C, 5)
        sma5 = np.where((c5 >= 3) & ~np.isnan(P), s5 / np.maximum(c5, 1), np.nan)
        NP = pre.NC.astype(np.float64)
        nsma = np.where(nc200[:, 0] == 200, ns200[:, 0] / 200.0, np.nan)
    with np.errstate(all="ignore"):
        depth = np.log(P / _shift(LC, 3)) / atr
        market = NP > nsma
        elig = ((pre.med_to >= 5e6) & (P > 100) & (P > sma200) & np.isfinite(sma200) & np.isfinite(atr)
                & (atr > 0) & np.isfinite(rsi) & np.isfinite(depth))
    return SimpleNamespace(P=P, atr=atr, rsi=rsi, sma200=sma200, sma5=sma5, depth=depth, market=market,
                           elig=elig, NP=NP, nsma=nsma, timing=timing)


# ----------------------------------------------------------------------------------------------- simulator
def _bars(data, d, s, j0, j1):
    o = np.asarray(data.O[d, j0:j1 + 1, s], dtype=np.float64)
    lo = np.asarray(data.L[d, j0:j1 + 1, s], dtype=np.float64)
    c = np.asarray(data.C[d, j0:j1 + 1, s], dtype=np.float64)
    return o, lo, c


def stop_scan(data, d, s, j0, j1, stop, fill_bar=None):
    """First bar in [j0, j1] whose low <= stop. Fill = stop in the fill bar itself, else min(stop, bar open).
    Returns (price, slot) or None."""
    o, lo, c = _bars(data, d, s, j0, j1)
    for k in range(len(c)):
        if not np.isfinite(c[k]) or not np.isfinite(lo[k]):
            continue
        if lo[k] <= stop:
            j = j0 + k
            if fill_bar is not None and j == fill_bar:
                return float(stop), j
            return float(min(stop, o[k])) if np.isfinite(o[k]) else float(stop), j
    return None


def limit_scan(data, d, s, limit):
    """Buy limit live for the whole session d: first bar with low <= limit fills at min(limit, bar open)."""
    o, lo, c = _bars(data, d, s, 0, LAST_SLOT)
    for k in range(len(c)):
        if not np.isfinite(c[k]) or not np.isfinite(lo[k]) or not np.isfinite(o[k]):
            continue
        if lo[k] <= limit:
            return float(min(limit, o[k])), k
    return None


def _trade(pre, pos, exit_day, exit_raw, reason, exit_slot):
    entry_raw, shares = pos["entry"], pos["shares"]
    row = dict(date=pre.dates[exit_day], entry_date=pre.dates[pos["f"]], decision_date=pre.dates[pos["dd"]],
               sym=pre.syms[pos["s"]], side="long", entry=round(entry_raw, 2), exit=round(float(exit_raw), 2),
               shares=shares, reason=reason, entry_slot=int(pos["fslot"]), exit_slot=int(exit_slot),
               hold=int(exit_day - pos["f"]), stop=round(pos["stop"], 2) if pos["stop"] else None,
               rsi2=round(float(pos["rsi"]), 2), score=round(float(pos["score"]), 3), atr=round(float(pos["atr"]), 4),
               gross=shares * (exit_raw - entry_raw), ret_bps=1e4 * (exit_raw / entry_raw - 1))
    row.update(kit._nets("long", entry_raw, float(exit_raw), shares, overnight=True))
    return row


def simulate(data, pre, ind, X, timing, stop_mult, rank, K=5, start=None, end=None, max_hold=10,
             limit_atr=0.5, slice_rs=None):
    """One continuous run. start/end are 'YYYY-MM-DD' (first decision day >= start; last session <= end).
    Returns a DataFrame of trades (date = exit date)."""
    assert timing in ("C", "O", "L") and rank in ("rsi", "depth")
    slice_rs = kit.DEPLOY / K if slice_rs is None else slice_rs
    dates = pre.dates
    d0 = next(i for i, x in enumerate(dates) if x >= (start or dates[0]))
    d1 = max(i for i, x in enumerate(dates) if x <= (end or dates[-1]))
    score_arr = ind.rsi if rank == "rsi" else ind.depth
    held = []            # open positions
    pend_exit = []       # O/L: positions to sell at the next first open (also C: postponed exits)
    pend_entry = []      # O: (s, info) to buy at the next first open ; L: limit orders for the next session
    trades = []

    def new_pos(s, d_dec, f, fslot, fill, info):
        shares = int(slice_rs // fill)
        if shares < 1:
            return None
        stop = fill * (1 - stop_mult * info["atr"]) if stop_mult else None
        return dict(s=s, dd=d_dec, f=f, fslot=fslot, entry=fill, shares=shares, stop=stop, **info)

    def info_of(d, s):
        return dict(rsi=ind.rsi[d, s], score=score_arr[d, s], atr=ind.atr[d, s])

    def candidates(d, exclude):
        if not ind.market[d]:
            return []
        m = ind.elig[d] & (ind.rsi[d] < X)
        idx = np.where(m)[0]
        idx = [i for i in idx if i not in exclude]
        return sorted(idx, key=lambda i: (score_arr[d, i], i))

    for d in range(d0, d1 + 1):
        # ---- 1. exits scheduled for this session's first open (O/L decisions, or postponed C exits)
        still = []
        for pos in pend_exit:
            s = pos["s"]
            px = pre.O[d, s]
            if np.isfinite(px):
                trades.append(_trade(pre, pos, d, float(px), pos["why"], int(pre.FS[d, s])))
            else:
                still.append(pos)
        pend_exit = still

        if timing in ("O", "L"):
            # ---- 2. fills of yesterday's entry decisions
            for s, d_dec, info in pend_entry:
                if timing == "O":
                    px = pre.O[d, s]
                    if not np.isfinite(px):
                        continue
                    pos = new_pos(s, d_dec, d, int(pre.FS[d, s]), float(px), info)
                else:
                    lim = info["limit"]
                    if not (np.isfinite(pre.L[d, s]) and pre.L[d, s] <= lim):
                        continue
                    hit = limit_scan(data, d, s, lim)
                    if hit is None:
                        continue
                    pos = new_pos(s, d_dec, d, hit[1], hit[0], {k: v for k, v in info.items() if k != "limit"})
                if pos:
                    held.append(pos)
            pend_entry = []
            # ---- 3. resting stops during the session
            keep = []
            for pos in held:
                s = pos["s"]
                if pos["stop"] is not None and np.isfinite(pre.L[d, s]) and pre.L[d, s] <= pos["stop"]:
                    j0 = pos["fslot"] if pos["f"] == d else 0
                    hit = stop_scan(data, d, s, j0, LAST_SLOT, pos["stop"], fill_bar=pos["fslot"] if pos["f"] == d else None)
                    if hit is not None:
                        trades.append(_trade(pre, pos, d, hit[0], "stop", hit[1]))
                        continue
                keep.append(pos)
            held = keep
            # ---- 4. decisions at the close of d
            keep = []
            for pos in held:
                s = pos["s"]
                n_dec = d - pos["f"] + 1
                px, sma = ind.P[d, s], ind.sma5[d, s]
                sig = np.isfinite(px) and np.isfinite(sma) and px > sma
                if sig or n_dec >= max_hold:
                    pos["why"] = "sma5" if sig else "time"
                    pend_exit.append(pos)
                else:
                    keep.append(pos)
            held = keep
            # positions in pend_exit are sold at the same next open the new entries are bought (exits first),
            # so their slots are reusable there
            free = K - len(held)
            if d < d1 and free > 0:
                excl = {p["s"] for p in held} | {p["s"] for p in pend_exit}
                for s in candidates(d, excl)[:free]:
                    info = info_of(d, s)
                    if timing == "L":
                        info["limit"] = float(ind.P[d, s]) * (1 - limit_atr * float(ind.atr[d, s]))
                    pend_entry.append((s, d, info))
        else:
            # ---- timing C. 2. stops before the 15:15 decision (bars 0..71)
            keep = []
            for pos in held:
                s = pos["s"]
                if pos["stop"] is not None and np.isfinite(pre.Lpre[d, s]) and pre.Lpre[d, s] <= pos["stop"]:
                    hit = stop_scan(data, d, s, 0, DEC_SLOT, pos["stop"])
                    if hit is not None:
                        trades.append(_trade(pre, pos, d, hit[0], "stop", hit[1]))
                        continue
                keep.append(pos)
            held = keep
            # ---- 3. 15:15 exit decisions
            keep, exited_today = [], set()
            for pos in held:
                s = pos["s"]
                n_opp = d - pos["f"]
                px, sma = ind.P[d, s], ind.sma5[d, s]
                sig = np.isfinite(px) and np.isfinite(sma) and px > sma
                if sig or n_opp >= max_hold:
                    why = "sma5" if sig else "time"
                    fx = pre.O72[d, s]
                    exited_today.add(s)
                    if np.isfinite(fx):
                        trades.append(_trade(pre, pos, d, float(fx), why, int(pre.S72[d, s])))
                    else:
                        pos["why"] = why + "_late"
                        pend_exit.append(pos)
                    continue
                keep.append(pos)
            held = keep
            # ---- 4. 15:15 entries
            free = K - len(held) - len(pend_exit)
            new = []
            if d < d1 and free > 0:
                excl = {p["s"] for p in held} | {p["s"] for p in pend_exit} | exited_today
                for s in candidates(d, excl)[:free]:
                    fx = pre.O72[d, s]
                    if not np.isfinite(fx):
                        continue
                    pos = new_pos(s, d, d, int(pre.S72[d, s]), float(fx), info_of(d, s))
                    if pos:
                        new.append(pos)
            # ---- 5. stops after 15:15 (bars 72..74) for old and new positions
            keep = []
            for pos in held + new:
                s = pos["s"]
                if pos["stop"] is not None and np.isfinite(pre.Lpost[d, s]) and pre.Lpost[d, s] <= pos["stop"]:
                    j0 = pos["fslot"] if pos["f"] == d else FILL_SLOT
                    hit = stop_scan(data, d, s, j0, LAST_SLOT, pos["stop"], fill_bar=pos["fslot"] if pos["f"] == d else None)
                    if hit is not None:
                        trades.append(_trade(pre, pos, d, hit[0], "stop", hit[1]))
                        continue
                keep.append(pos)
            held = keep

    # ---- end of data: close what is still open at the last valid close
    for pos in held + pend_exit:
        s = pos["s"]
        col = pre.C[: d1 + 1, s]
        ok = np.where(np.isfinite(col))[0]
        dl = int(ok[-1]) if len(ok) else d1
        trades.append(_trade(pre, pos, dl, float(pre.C[dl, s]), "end", LAST_SLOT))
    tr = pd.DataFrame(trades)
    if len(tr):
        tr = tr.sort_values(["date", "entry_date", "sym"]).reset_index(drop=True)
    return tr


def config_id(X, T, S, R):
    return f"X{X}_T{T}_S{'atr3' if S else 'none'}_R{R}"


GRID = [(X, T, S, R) for X in (5, 10, 15) for T in ("C", "O", "L") for S in (0, 3) for R in ("rsi", "depth")]


# ----------------------------------------------------------------------------------------------- reporting
def per_window(tr, start, end, months=12, slip=0.0003, capital=kit.CAPITAL):
    """Consecutive 12-month windows from start (by exit date): trades, win%, net, Rs2L -> 2L + net."""
    rows = []
    a = pd.Timestamp(start)
    endt = pd.Timestamp(end)
    col = f"net_{slip}"
    dts = pd.to_datetime(tr["date"]) if len(tr) else pd.Series([], dtype="datetime64[ns]")
    while a <= endt:
        b = a + pd.DateOffset(months=months) - pd.Timedelta(days=1)
        m = (dts >= a) & (dts <= b)
        t = tr[m] if len(tr) else tr
        net = float(t[col].sum()) if len(t) else 0.0
        net2 = float(t["net_0.0006"].sum()) if len(t) else 0.0
        rows.append(dict(window=f"{a.date()}..{min(b, endt).date()}", trades=int(len(t)),
                         win=round(100 * float((t[col] > 0).mean()), 1) if len(t) else 0.0,
                         net=round(net), net_2x=round(net2), rs2L_becomes=round(capital + net),
                         rs2L_becomes_2x=round(capital + net2)))
        a = b + pd.Timedelta(days=1)
    return pd.DataFrame(rows)
