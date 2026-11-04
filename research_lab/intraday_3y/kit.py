"""
kit.py -- shared research kit for the 4-year intraday study (used by every strategy agent).

DATA: 4 years of Angel 5-minute bars (split/bonus-ADJUSTED), today's NIFTY 500 list + NIFTY 50, stored as
float32 .npy files in panel4y/ and opened memory-mapped, so several processes share one copy through the
page cache. Use kit.load(); never np.array()/copy a whole (D, 75, S) array -- slice per day or per slot.
  O H L C V    (D, 75, S)  slot t = the bar STARTING at 09:15 + 5t min (slot 14 = 10:25-10:30); NaN = no bar
  NO NH NL NC  (D, 75)     NIFTY 50
  pc   (D, S)   prior session's last 5-min close          npc (D,)  NIFTY's
  med_to (D, S) median 5-min turnover (C*V) over the prior 10 sessions; the live universe needs >= Rs50 lakh
  atr  (D, 75, S) mean (H-L)/C of the last 14 existing bars up to AND INCLUDING slot t (continuous across days)
  cumv (D, 75, S) cumulative volume 09:15..slot t          nbar (D, 75, S) bars so far
  dates (D,) 'YYYY-MM-DD'                                  syms (S,)
No look-ahead rule: a decision at the CLOSE of slot k may use slots <= k of day d and anything from days < d;
the fill is the OPEN of slot k+1 or later.

PERIODS (pre-registered, see prereg_win70.json): DEV = explore here; HOLDOUT = look ONCE at the end with the
final pick; SEEN = already used by earlier research (info only, never for choosing).

COSTS: intraday (MIS) = intraday_paper_engine.calculate_intraday_charges on slipped fills, adverse slippage
SLIP per side (base 0.03%; always also report 0.06%). Overnight/delivery = delivery_charges() (approximate,
conservative). Shorts: intraday only (MIS), charges on the same legs (STT on the sell leg).

  HOME=/root/Bismoy_new/bismoy ../../venv/bin/python3 kit.py --selftest
"""
import math
import os
import sys
from types import SimpleNamespace

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = "/root/Bismoy_new/bismoy/swing_screener"
sys.path.insert(0, REPO)
sys.path.insert(0, os.path.join(HERE, "..", "intraday2_selective_strength"))
from intraday_paper_engine import calculate_intraday_charges   # noqa: E402

PANEL_DIR = os.path.join(HERE, "panel4y")
PERIODS = {"DEV": ("2022-11-01", "2024-10-31"), "HOLDOUT": ("2024-11-01", "2026-02-28"),
           "SEEN": ("2026-03-01", "2026-11-03")}
SLIPS = (0.0003, 0.0006)
CAPITAL = 200_000.0
DEPLOY = 198_000.0           # Rs2L pool, 1% left for charges
NSLOT = 75
ARRAYS = ["O", "H", "L", "C", "V", "NO", "NH", "NL", "NC", "pc", "npc", "med_to", "atr", "cumv", "nbar"]


def slot(hhmm: str) -> int:
    """Slot of the bar that STARTS at hhmm ('1030' -> 15)."""
    return (int(hhmm[:2]) * 60 + int(hhmm[2:]) - 555) // 5


def close_slot(hhmm: str) -> int:
    """Slot of the bar that CLOSES at hhmm ('1030' -> 14)."""
    return slot(hhmm) - 1


def load(panel_dir: str = PANEL_DIR) -> SimpleNamespace:
    d = {k: np.load(os.path.join(panel_dir, f"{k}.npy"), mmap_mode="r") for k in ARRAYS}
    d["dates"] = [str(x) for x in np.load(os.path.join(panel_dir, "dates.npy"))]
    d["syms"] = [str(x) for x in np.load(os.path.join(panel_dir, "syms.npy"))]
    d["D"], d["S"] = len(d["dates"]), len(d["syms"])
    return SimpleNamespace(**d)


def days(data, period: str):
    a, b = PERIODS[period]
    return [i for i, x in enumerate(data.dates) if a <= x <= b]


def export(panel_npz: str, out_dir: str = PANEL_DIR) -> None:
    """Build the memory-mappable panel from a sel_core panel (run once by the coordinator)."""
    import sel_core as sc
    data = sc.Data(sc.load_panel(panel_npz))
    os.makedirs(out_dir, exist_ok=True)
    src = {"O": data.O, "H": data.H, "L": data.L, "C": data.C, "V": data.V, "NO": data.NO,
           "NH": None, "NL": None, "NC": data.NC, "pc": data.pc, "npc": data.npc, "med_to": data.med_to,
           "atr": data.atr_pct, "cumv": data.cumV, "nbar": data.nbar}
    p = sc.load_panel(panel_npz)
    src["NH"], src["NL"] = p["NH"], p["NL"]
    for k, v in src.items():
        np.save(os.path.join(out_dir, f"{k}.npy"), np.asarray(v, dtype=np.int16 if k == "nbar" else np.float32))
    np.save(os.path.join(out_dir, "dates.npy"), np.array(data.dates))
    np.save(os.path.join(out_dir, "syms.npy"), np.array(data.syms))


def daily(data) -> SimpleNamespace:
    """Daily bars rebuilt from the 5-minute panel (exact, split-adjusted, with volume), (D, S) float32:
    O = first open, H/L = session high/low, C = last close, V = summed volume; NC = NIFTY's daily close.
    Same function works on the vault panel, so frozen swing code can be re-run there unchanged."""
    import warnings
    D, S = data.D, data.S
    out = {k: np.full((D, S), np.nan, dtype=np.float32) for k in ("O", "H", "L", "C", "V")}
    nc = np.full(D, np.nan, dtype=np.float32)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        for d in range(D):
            o, h, l, c, v = (np.asarray(x[d]) for x in (data.O, data.H, data.L, data.C, data.V))
            ok = ~np.isnan(c)
            first = np.where(ok.any(0), np.argmax(ok, axis=0), -1)
            last = np.where(ok.any(0), c.shape[0] - 1 - np.argmax(ok[::-1], axis=0), -1)
            cols = np.arange(S)
            out["O"][d] = np.where(first >= 0, o[np.clip(first, 0, None), cols], np.nan)
            out["C"][d] = np.where(last >= 0, c[np.clip(last, 0, None), cols], np.nan)
            out["H"][d], out["L"][d] = np.nanmax(h, axis=0), np.nanmin(l, axis=0)
            out["V"][d] = np.where(ok.any(0), np.nansum(v, axis=0), np.nan)
            n = np.asarray(data.NC[d])
            nc[d] = n[~np.isnan(n)][-1] if (~np.isnan(n)).any() else np.nan
    return SimpleNamespace(**out, NC=nc, dates=data.dates, syms=data.syms, D=D, S=S)


def delivery_charges(buy: float, sell: float, shares: int) -> float:
    """Approximate CNC (delivery) round trip, conservative: brokerage min(0.1%, Rs20)/order, STT 0.1% both
    legs, NSE 0.00297%, SEBI Rs10/cr, stamp 0.015% buy, GST 18%, DP Rs15.93 on the sell."""
    bv, sv = buy * shares, sell * shares
    brk = min(0.001 * bv, 20.0) + min(0.001 * sv, 20.0)
    exch = 0.0000297 * (bv + sv)
    return brk + 0.001 * (bv + sv) + exch + 0.000001 * (bv + sv) + 0.00015 * bv + 0.18 * (brk + exch) + 15.93


def _nets(side, entry_raw, exit_raw, shares, overnight=False):
    out = {}
    for sl in SLIPS:
        if side == "long":
            ef, xf = entry_raw * (1 + sl), exit_raw * (1 - sl)
            ch = delivery_charges(ef, xf, shares) if overnight else calculate_intraday_charges(ef, xf, shares)["total"]
            out[f"net_{sl}"] = shares * (xf - ef) - ch
        else:                                     # short: sell first (entry), buy back (exit)
            sf, bf = entry_raw * (1 - sl), exit_raw * (1 + sl)
            out[f"net_{sl}"] = shares * (sf - bf) - calculate_intraday_charges(bf, sf, shares)["total"]
    return out


def sim(data, d, s, side, entry_slot, stop=None, target=None, exit_slot=None, notional=DEPLOY, entry_price=None,
        target_from_next=False):
    """One intraday trade on day d, symbol index s. Fill at the OPEN of entry_slot (or entry_price if given,
    e.g. a limit level reached inside that bar). Stop/target checked on every bar from entry_slot (stop wins
    a bar that touches both; stop fill = worse of stop and the bar open). Else exit at the CLOSE of
    exit_slot (default: the 15:10 bar = the 15:15 square-off). Returns None if untradeable.
    LIMIT ENTRIES (entry_price reached inside entry_slot): pass target_from_next=True -- the stop still counts
    in the fill bar, but a target touched in that bar may have printed before the fill, so it is not credited."""
    exit_slot = close_slot("1515") if exit_slot is None else exit_slot
    entry_raw = float(entry_price if entry_price is not None else data.O[d, entry_slot, s])
    if not np.isfinite(entry_raw) or entry_raw <= 0:
        return None
    shares = int(notional // entry_raw)
    if shares < 1:
        return None
    exit_raw, reason, xs, last_close = None, None, None, None
    for j in range(entry_slot, exit_slot + 1):
        o, h, l, c = (float(data.O[d, j, s]), float(data.H[d, j, s]), float(data.L[d, j, s]), float(data.C[d, j, s]))
        if not np.isfinite(c):
            continue
        if side == "long":
            if stop is not None and l <= stop:
                exit_raw, reason, xs = (min(stop, o) if np.isfinite(o) and j > entry_slot else stop), "stop", j
                break
            if target is not None and (j > entry_slot or not target_from_next) and h >= target:
                exit_raw, reason, xs = target, "target", j
                break
        else:
            if stop is not None and h >= stop:
                exit_raw, reason, xs = (max(stop, o) if np.isfinite(o) and j > entry_slot else stop), "stop", j
                break
            if target is not None and (j > entry_slot or not target_from_next) and l <= target:
                exit_raw, reason, xs = target, "target", j
                break
        last_close = c
    if exit_raw is None:
        if last_close is None:
            return None
        exit_raw, reason, xs = last_close, "eod", exit_slot
    sign = 1 if side == "long" else -1
    row = dict(date=data.dates[d], sym=data.syms[s], side=side, entry=round(entry_raw, 2), exit=round(float(exit_raw), 2),
               shares=shares, reason=reason, exit_slot=int(xs), gross=sign * shares * (exit_raw - entry_raw),
               ret_bps=sign * 1e4 * (exit_raw / entry_raw - 1))
    row.update(_nets(side, entry_raw, exit_raw, shares))
    return row


def summary(tr, slip=0.0003, capital=CAPITAL):
    """Owner's yardsticks: win rate, Rs per year on Rs2L, share of positive months, worst month, PF, t."""
    if tr is None or len(tr) == 0:
        return dict(n=0, win=0.0, net=0.0, per_year=0.0, months_pos=0.0, worst_month=0.0, pf=0.0, t_day=0.0)
    col = f"net_{slip}"
    net = tr[col].values
    dts = pd.to_datetime(tr["date"])
    years = max((dts.max() - dts.min()).days / 365.25, 1 / 12)
    m = tr.assign(m=tr["date"].str[:7]).groupby("m")[col].sum()
    daily = tr.groupby("date")[col].sum()
    sd = daily.std(ddof=1)
    pos, neg = net[net > 0].sum(), -net[net < 0].sum()
    return dict(n=int(len(tr)), win=round(100 * float((net > 0).mean()), 1), net=round(float(net.sum())),
                net_2x=round(float(tr[f"net_{round(2 * slip, 6)}"].sum())) if f"net_{round(2 * slip, 6)}" in tr else None,
                per_year=round(float(net.sum()) / years), months_pos=round(100 * float((m > 0).mean()), 1),
                worst_month=round(float(m.min())), pf=round(pos / neg, 2) if neg else float("inf"),
                t_day=round(float(daily.mean() / (sd / math.sqrt(len(daily)))), 2) if len(daily) > 1 and sd > 0 else 0.0)


def monthly(tr, slip=0.0003):
    col = f"net_{slip}"
    t = tr.assign(month=tr["date"].str[:7], win=tr[col] > 0)
    g = t.groupby("month")
    out = pd.DataFrame({"trades": g.size(), "wins": g["win"].sum(), "win%": (100 * g["win"].mean()).round(1),
                        "net": g[col].sum().round(0)})
    out["cum"] = out["net"].cumsum()
    return out


def _selftest():
    """The kit must reproduce the live selective-strength research trades (92, +Rs43,349) on the IS panel."""
    tmp = "/tmp/v2mut/panel_is_kit"
    export(os.path.join(HERE, "..", "intraday2_selective_strength", "panel_is.npz"), tmp)
    data = load(tmp)
    k, rows = close_slot("1030"), []
    for d in range(data.D):
        if not (np.isfinite(data.npc[d]) and np.isfinite(data.NC[d, k])):
            continue
        n_ret = data.NC[d, k] / data.npc[d] - 1
        if not n_ret > 0:
            continue
        c, pc, o0 = data.C[d, k], data.pc[d], data.O[d, 0]
        with np.errstate(all="ignore"):
            rel, gap, r = c / pc - 1 - n_ret, o0 / pc - 1, c / pc - 1
            n = np.asarray(data.nbar[d, k]) >= 8
            lo = max(0, d - 10)
            hist = np.where(np.asarray(data.nbar[lo:d, k]) >= 7.5, data.cumv[lo:d, k], np.nan)
            cnt, avg = (~np.isnan(hist)).sum(0), np.nanmean(hist, axis=0) if d > lo else np.full(data.S, np.nan)
            rv = np.where((cnt >= 5) & (avg > 0), data.cumv[d, k] / avg, np.nan)
            ok = (np.isfinite(c) & np.isfinite(pc) & np.isfinite(o0) & np.isfinite(rv) & (pc > 100)
                  & (data.med_to[d] >= 50e5) & (np.abs(gap) < 0.2) & (r < 0.18) & (data.H[d, k] > data.L[d, k])
                  & (rel >= 0.04) & (rv >= 3))
        idx = sorted(np.where(ok)[0], key=lambda i: -rel[i])[:2]
        for s in idx:
            e = k + 1
            entry = float(data.O[d, e, s])
            a = float(data.atr[d, k, s])
            if not (np.isfinite(entry) and np.isfinite(a) and a > 0):
                continue
            stop = round(max(entry * (1 - 3 * a), entry * 0.95), 2)
            t = sim(data, d, s, "long", e, stop=stop, notional=DEPLOY / len(idx))
            if t:
                rows.append(t)
    tr = pd.DataFrame(rows)
    print(f"kit selftest: n={len(tr)} net={tr['net_0.0003'].sum():,.0f}  (research: 92, 43,349)")
    assert len(tr) == 92 and abs(tr["net_0.0003"].sum() - 43349) < 2


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        _selftest()
