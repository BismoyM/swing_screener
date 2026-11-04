"""
overnight_lib.py -- overnight momentum family (agent slug "overnight"); rules frozen in prereg.json.

Decide at the CLOSE of the 15:10 bar (slot 71) of day d, buy the top 2 liquid names by return vs NIFTY that pass
the close-location / relative-volume / market filters, enter at the OPEN of the first two-sided bar in slots
72..74 (15:15, else 15:20, else 15:25), sell in session d+1 at the 09:15 open, the 09:30 bar close or the 10:30 bar
close. DELIVERY costs via kit._nets(..., overnight=True) with kit's slippage (0.03% and 0.06% per side).

Memory: every feature is a (D, S) array built from per-slot slices of kit's memory-mapped panel (never a whole
(D, 75, S) copy). Features are cached in features.npz next to this file.
"""
import math
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
LAB = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, LAB)
import kit  # noqa: E402

K_DEC = kit.close_slot("1515")          # 71: the 15:10-15:15 bar, decision at its close
ENTRY_SLOTS = (72, 73, 74)               # 15:15, 15:20, 15:25 bars
LATE_SLOTS = (73, 74)                    # stress view: entry 5 minutes late
EXIT_K = {"X0930": kit.close_slot("0930"), "X1030": kit.close_slot("1030")}   # 2, 14
SPECIAL_MIN_BARS = 60
FEAT_PATH = os.path.join(HERE, "features.npz")


def _f(a):
    return np.asarray(a, dtype=np.float64)


def build_features(data, path=FEAT_PATH, force=False):
    if os.path.exists(path) and not force:
        z = np.load(path)
        return {k: z[k] for k in z.files}
    D, S, k = data.D, data.S, K_DEC
    F = {}
    pc = _f(data.pc)
    C71, H71, L71 = _f(data.C[:, k, :]), _f(data.H[:, k, :]), _f(data.L[:, k, :])
    O0 = _f(data.O[:, 0, :])
    dayH, dayL = _f(data.H[:, 0, :]), _f(data.L[:, 0, :])
    for j in range(1, k + 1):
        dayH = np.fmax(dayH, _f(data.H[:, j, :]))
        dayL = np.fmin(dayL, _f(data.L[:, j, :]))
    cv, nb = _f(data.cumv[:, k, :]), np.asarray(data.nbar[:, k, :]).astype(np.float64)
    hist = np.where(nb >= 36, cv, np.nan)
    rv = np.full((D, S), np.nan)
    for d in range(D):
        a = max(0, d - 10)
        if d - a < 5:
            continue
        h = hist[a:d]
        cnt = np.isfinite(h).sum(0)
        with np.errstate(all="ignore"):
            avg = np.where(cnt > 0, np.nansum(h, 0) / np.maximum(cnt, 1), np.nan)
            rv[d] = np.where((cnt >= 5) & (avg > 0), cv[d] / avg, np.nan)
    n_ret = _f(data.NC[:, k]) / _f(data.npc) - 1
    with np.errstate(all="ignore"):
        r = C71 / pc - 1
        rel = r - n_ret[:, None]
        clv = np.where(dayH > dayL, (C71 - dayL) / (dayH - dayL), np.nan)
        gap = O0 / pc - 1
    med = _f(data.med_to)
    base = (np.isfinite(C71) & np.isfinite(pc) & np.isfinite(O0) & (pc > 100) & (med >= 50e5)
            & (np.abs(gap) < 0.20) & (r < 0.18) & (H71 > L71) & np.isfinite(rv) & np.isfinite(clv)
            & np.isfinite(rel))
    F.update(rel=rel, clv=clv, rv=rv, r=r, n_ret=n_ret, base=base.astype(np.int8))
    # entry candidates on day d (slots 72..74)
    for j in ENTRY_SLOTS:
        F[f"O{j}"], F[f"H{j}"], F[f"L{j}"] = _f(data.O[:, j, :]), _f(data.H[:, j, :]), _f(data.L[:, j, :])
    # exit helpers for a session e: first valid open; last valid close <= k; first valid open after k
    fo = np.full((D, S), np.nan)
    lc = {k2: np.full((D, S), np.nan) for k2 in EXIT_K.values()}
    lcs = {k2: np.full((D, S), -1.0) for k2 in EXIT_K.values()}
    fa = {k2: np.full((D, S), np.nan) for k2 in EXIT_K.values()}
    fos = np.full((D, S), -1.0)
    for j in range(kit.NSLOT):
        o, c = _f(data.O[:, j, :]), _f(data.C[:, j, :])
        ok = np.isfinite(o) & np.isfinite(c)
        new = ok & np.isnan(fo)
        fo[new], fos[new] = o[new], j
        for k2 in EXIT_K.values():
            if j <= k2:
                lc[k2][ok], lcs[k2][ok] = c[ok], j
            else:
                nw = ok & np.isnan(fa[k2])
                fa[k2][nw] = o[nw]
    F["fo"], F["fos"] = fo, fos
    for k2 in EXIT_K.values():
        F[f"lc{k2}"], F[f"lcs{k2}"], F[f"fa{k2}"] = lc[k2], lcs[k2], fa[k2]
    F["nifty_bars"] = np.isfinite(_f(data.NC)).sum(1).astype(np.float64)
    F = {kk: (v.astype(np.float32) if v.dtype == np.float64 and v.ndim == 2 else v) for kk, v in F.items()}
    np.savez(path, **F)
    return F


def entry_fill(F, d, s, slots=ENTRY_SLOTS):
    """Open of the first two-sided bar (finite O/H/L, H > L) among `slots` of day d."""
    for j in slots:
        o, h, l = float(F[f"O{j}"][d, s]), float(F[f"H{j}"][d, s]), float(F[f"L{j}"][d, s])
        if np.isfinite(o) and np.isfinite(h) and np.isfinite(l) and h > l and o > 0:
            return o, j
    return None, None


def exit_fill(F, d, s, exit_mode, D):
    """Exit price, exit session index and slot for a position bought on day d."""
    e = d + 1
    if e >= D:
        return None, None, None
    if exit_mode == "X0915":
        v = float(F["fo"][e, s])
        if np.isfinite(v):
            return v, e, int(F["fos"][e, s])
    else:
        k2 = EXIT_K[exit_mode]
        v = float(F[f"lc{k2}"][e, s])
        if np.isfinite(v):
            return v, e, int(F[f"lcs{k2}"][e, s])
        v = float(F[f"fa{k2}"][e, s])
        if np.isfinite(v):
            return v, e, -2                      # first open after the target bar
    for e2 in range(e + 1, min(e + 6, D)):       # no bar at all in session d+1
        v = float(F["fo"][e2, s])
        if np.isfinite(v):
            return v, e2, int(F["fos"][e2, s])
    return None, None, None


def run(data, F, cfg, day_idx, end_date=None, entry_slots=ENTRY_SLOTS):
    """Trades for one config over decision days `day_idx`; trades exiting after end_date are dropped."""
    D = data.D
    rows = []
    base, rel, clv, rv, n_ret = F["base"], F["rel"], F["clv"], F["rv"], F["n_ret"]
    nb = F["nifty_bars"]
    for d in day_idx:
        if d + 1 >= D or nb[d + 1] < SPECIAL_MIN_BARS or not np.isfinite(n_ret[d]):
            continue
        if cfg["mkt"] == "up" and not n_ret[d] > 0:
            continue
        with np.errstate(invalid="ignore"):
            m = ((base[d] == 1) & (rel[d] >= cfg.get("rel_min", 0.03)) & (clv[d] >= cfg["clv_min"])
                 & (rv[d] >= cfg["rv_min"]))
        idx = np.where(m)[0]
        if len(idx) == 0:
            continue
        picks = idx[np.argsort(-rel[d, idx], kind="stable")][: cfg.get("k", 2)]
        notional = kit.DEPLOY / len(picks)
        for s in picks:
            entry, es = entry_fill(F, d, s, entry_slots)
            if entry is None:
                continue
            shares = int(notional // entry)
            if shares < 1:
                continue
            xp, xe, xs = exit_fill(F, d, s, cfg["exit"], D)
            if xp is None:
                continue
            if end_date is not None and data.dates[xe] > end_date:
                continue
            row = dict(date=data.dates[d], exit_date=data.dates[xe], sym=data.syms[s], side="long",
                       entry_slot=int(es), entry=round(entry, 2), exit=round(xp, 2), exit_slot=int(xs),
                       shares=shares, notional=round(notional), npicks=len(picks),
                       rel=round(float(rel[d, s]), 4), clv=round(float(clv[d, s]), 3), rvol=round(float(rv[d, s]), 2),
                       n_ret=round(float(n_ret[d]), 4), gross=shares * (xp - entry), ret_bps=1e4 * (xp / entry - 1))
            row.update(kit._nets("long", entry, xp, shares, overnight=True))
            rows.append(row)
    return pd.DataFrame(rows)


def period_run(data, F, cfg, period, **kw):
    a, b = kit.PERIODS[period]
    return run(data, F, cfg, kit.days(data, period), end_date=b, **kw)


def grid():
    out = []
    for ex in ("X0915", "X0930", "X1030"):
        for mkt in ("all", "up"):
            for cm in (0.0, 0.75, 0.9):
                for vm in (0.0, 1.5, 3.0):
                    out.append(dict(exit=ex, mkt=mkt, clv_min=cm, rv_min=vm, rel_min=0.03, k=2))
    return out


def cfg_id(c):
    return f"{c['exit']}_{c['mkt']}_clv{c['clv_min']}_rv{c['rv_min']}"


def neighbours(c, levels=None):
    levels = levels or {"exit": ["X0915", "X0930", "X1030"], "clv_min": [0.0, 0.75, 0.9], "rv_min": [0.0, 1.5, 3.0]}
    out = []
    for key, lv in levels.items():
        i = lv.index(c[key])
        for j in (i - 1, i + 1):
            if 0 <= j < len(lv):
                out.append({**c, key: lv[j]})
    out.append({**c, "mkt": "up" if c["mkt"] == "all" else "all"})
    return out


def stats(tr):
    s = kit.summary(tr)
    if len(tr):
        s["gross_bps"] = round(float(tr["ret_bps"].mean()), 1)
        s["cost_bps"] = round(float(1e4 * ((tr["gross"] - tr["net_0.0003"]) / (tr["shares"] * tr["entry"])).mean()), 1)
        s["days"] = int(tr["date"].nunique())
    return s


def halves(tr, cuts=(("H1", "2022-11-01", "2023-10-31"), ("H2", "2023-11-01", "2024-10-31"))):
    out = {}
    for name, a, b in cuts:
        t = tr[(tr["date"] >= a) & (tr["date"] <= b)] if len(tr) else tr
        out[name] = round(float(t["net_0.0003"].sum()), 0) if len(t) else 0.0
    return out


def yearly(tr, start_month="11"):
    """Rs2L yardstick per 12 months Nov..Oct (fixed Rs1.98L per decision, not compounded)."""
    if len(tr) == 0:
        return pd.DataFrame()
    t = tr.copy()
    dt = pd.to_datetime(t["date"])
    t["y"] = np.where(dt.dt.month >= int(start_month), dt.dt.year, dt.dt.year - 1)
    t["m"] = t["date"].str[:7]
    g = t.groupby("y")
    mon = t.groupby(["y", "m"])["net_0.0003"].sum()
    out = pd.DataFrame({"trades": g.size(), "win%": (100 * g["net_0.0003"].apply(lambda x: (x > 0).mean())).round(1),
                        "net": g["net_0.0003"].sum().round(0), "net_2x": g["net_0.0006"].sum().round(0),
                        "months+": mon.groupby(level=0).apply(lambda x: int((x > 0).sum())),
                        "months": mon.groupby(level=0).size()})
    out.index = [f"Nov{y}-Oct{y + 1}" for y in out.index]
    out["end_on_2L"] = (kit.CAPITAL + out["net"]).round(0)
    out["return%"] = (100 * out["net"] / kit.CAPITAL).round(1)
    return out


def calendar_years(tr):
    if len(tr) == 0:
        return pd.DataFrame()
    t = tr.assign(y=tr["date"].str[:4], m=tr["date"].str[:7])
    g = t.groupby("y")
    mon = t.groupby(["y", "m"])["net_0.0003"].sum()
    out = pd.DataFrame({"trades": g.size(), "win%": (100 * g["net_0.0003"].apply(lambda x: (x > 0).mean())).round(1),
                        "net": g["net_0.0003"].sum().round(0), "net_2x": g["net_0.0006"].sum().round(0),
                        "months+": mon.groupby(level=0).apply(lambda x: int((x > 0).sum())),
                        "months": mon.groupby(level=0).size()})
    out["end_on_2L"] = (kit.CAPITAL + out["net"]).round(0)
    out["return%"] = (100 * out["net"] / kit.CAPITAL).round(1)
    return out
