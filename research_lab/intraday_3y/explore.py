"""
explore.py -- extended selective-strength engine for the win-rate study (owner's goal: ~70% winning
trades, judged by what Rs2L becomes each year). Built on sel_core.Data; with default settings it must
reproduce sel_core.run exactly (checked by `python3 explore.py --selftest`).

Extra levers (cfg keys, all optional):
  mkt_min    NIFTY's return since its prior close must be > mkt_min (default 0.0 with mkt="up")
  nifty_dma  only trade when NIFTY's prior close is above its N-session average of daily closes
  near_high  decision close must sit in the top part of the day's range so far: (C-L)/(H-L) >= near_high
  above_vwap decision close above the session VWAP so far
  rs_max     skip names already up too much vs NIFTY (RS > rs_max)
  tgt        profit target, ATR multiple (stop wins a bar that touches both)
  tgt_pct    profit target, fraction of entry
  exit       square-off time hhmm (default "1515" = close of the 15:10 bar)
  be         move the stop to entry once the high reaches entry + be x ATR (checked from the next bar)
"""
import math
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "intraday2_selective_strength"))
import sel_core as sc                                          # noqa: E402

SLIPS = (0.0003, 0.0006)


class Ext:
    """Day-level helpers on top of sel_core.Data, computed once."""

    def __init__(self, data):
        self.data = data
        # NIFTY daily closes (last valid 5-min close) for trend filters
        nclose = np.array([sc._last_valid(data.NC[d][:, None])[0] for d in range(data.D)])
        self.nclose = nclose
        self._dma = {}
        self._dayhl = {}
        self._vwap = {}

    def dma_ok(self, d, n):
        """NIFTY's prior close above the average of the n daily closes before day d."""
        if d < n + 1:
            return False
        key = (n, d)
        if key not in self._dma:
            prev = self.nclose[d - n - 1:d - 1]          # sessions d-n-1 .. d-2 (all before the prior close)
            pc = self.nclose[d - 1]
            self._dma[key] = bool(np.isfinite(pc) and np.isfinite(prev).all() and pc > prev.mean())
        return self._dma[key]

    def day_hl(self, k):
        if k not in self._dayhl:
            with np.errstate(all="ignore"):
                self._dayhl[k] = (np.nanmax(self.data.H[:, :k + 1, :], axis=1),
                                  np.nanmin(self.data.L[:, :k + 1, :], axis=1))
        return self._dayhl[k]

    def vwap(self, k):
        if k not in self._vwap:
            d = self.data
            tp = (d.H[:, :k + 1, :] + d.L[:, :k + 1, :] + d.C[:, :k + 1, :]) / 3.0
            v = np.where(np.isnan(d.V[:, :k + 1, :]), 0.0, d.V[:, :k + 1, :])
            with np.errstate(all="ignore"):
                self._vwap[k] = np.nansum(np.where(np.isnan(tp), 0.0, tp) * v, axis=1) / v.sum(axis=1)
        return self._vwap[k]


def candidates(ext, d, k, cfg):
    data = ext.data
    base = sc.candidates(data, d, k, {**cfg, "mkt": "all"})       # all of sel_core's guards, no gate yet
    if not base:
        return []
    n_ret = base[0][3]
    if cfg.get("mkt", "up") == "up" and not (n_ret > cfg.get("mkt_min", 0.0)):
        return []
    if cfg.get("nifty_dma") and not ext.dma_ok(d, cfg["nifty_dma"]):
        return []
    out = []
    for (s, rel, rv, nr) in base:
        if cfg.get("rs_max") is not None and rel > cfg["rs_max"]:
            continue
        c = data.C[d, k, s]
        if cfg.get("near_high") is not None:
            hi, lo = ext.day_hl(k)
            h, l = hi[d, s], lo[d, s]
            if not (h > l) or (c - l) / (h - l) < cfg["near_high"]:
                continue
        if cfg.get("above_vwap") and not (c > ext.vwap(k)[d, s]):
            continue
        out.append((s, rel, rv, nr))
    return out


def sim_trade(data, d, s, e, notional, cfg, slips=SLIPS):
    entry_raw = data.O[d, e, s]
    if not np.isfinite(entry_raw) or entry_raw <= 0:
        return None
    shares = int(notional // entry_raw)
    if shares < 1:
        return None
    a = data.atr_pct[d, e - 1, s]
    if not np.isfinite(a) or a <= 0:
        return None
    stop = round(max(entry_raw * (1 - cfg["atr"] * a), entry_raw * (1 - sc.MAX_STOP_FRAC)), 2)
    if stop >= entry_raw:
        return None
    tgt = None
    if cfg.get("tgt"):
        tgt = entry_raw * (1 + cfg["tgt"] * a)
    elif cfg.get("tgt_pct"):
        tgt = entry_raw * (1 + cfg["tgt_pct"])
    be_level = entry_raw * (1 + cfg["be"] * a) if cfg.get("be") else None
    last = sc.hhmm_to_dec_slot(cfg.get("exit", "1515"))
    exit_raw, reason, xslot, last_close, armed = None, None, None, None, False
    for j in range(e, last + 1):
        o, h, l, c = data.O[d, j, s], data.H[d, j, s], data.L[d, j, s], data.C[d, j, s]
        if not np.isfinite(c):
            continue
        if l <= stop:                                     # stop wins ties
            exit_raw = min(stop, o) if np.isfinite(o) else stop
            reason, xslot = ("breakeven" if armed else "stop"), j
            break
        if tgt is not None and h >= tgt:
            exit_raw, reason, xslot = tgt, "target", j
            break
        if be_level is not None and not armed and h >= be_level:
            stop, armed = max(stop, round(entry_raw, 2)), True   # effective from the next bar
        last_close = c
    if exit_raw is None:
        if last_close is None:
            return None
        exit_raw, reason, xslot = float(last_close), "eod", last
    row = dict(date=data.dates[d], sym=data.syms[s], entry=round(float(entry_raw), 2), exit=round(float(exit_raw), 2),
               shares=shares, stop0=round(max(entry_raw * (1 - cfg["atr"] * a), entry_raw * (1 - sc.MAX_STOP_FRAC)), 2),
               atr_pct=round(float(a), 5), reason=reason, exit_slot=int(xslot),
               gross=shares * (exit_raw - entry_raw), ret_bps=1e4 * (exit_raw / entry_raw - 1))
    for sl in slips:
        ef, xf = entry_raw * (1 + sl), exit_raw * (1 - sl)
        row[f"net_{sl}"] = shares * (xf - ef) - sc.calculate_intraday_charges(ef, xf, shares)["total"]
    return row


def run(ext, cfg, day_idx, notional_total=sc.CAPITAL_DEPLOY):
    data = ext.data
    k = sc.hhmm_to_dec_slot(cfg.get("t", "1030"))
    rows = []
    for d in day_idx:
        picks = candidates(ext, d, k, cfg)[: cfg.get("k", 2)]
        if not picks:
            continue
        n = len(picks)
        for (s, rel, rv, nr) in picks:
            t = sim_trade(data, d, s, k + 1, notional_total / n, cfg)
            if t:
                t.update(rel=round(rel, 4), rvol=round(rv, 2), n_ret=round(nr, 4))
                rows.append(t)
    return pd.DataFrame(rows)


def summary(tr, slip=0.0003, capital=200_000.0):
    """Owner's yardsticks: win rate, Rs per year on Rs2L, share of positive months, worst month."""
    if tr is None or len(tr) == 0:
        return dict(n=0, win=0.0, net=0.0, per_year=0.0, months_pos=0.0, worst_month=0.0, pf=0.0, t_day=0.0)
    col = f"net_{slip}"
    net = tr[col].values
    days = pd.to_datetime(tr["date"])
    years = max((days.max() - days.min()).days / 365.25, 1 / 12)
    m = tr.assign(m=tr["date"].str[:7]).groupby("m")[col].sum()
    daily = tr.groupby("date")[col].sum()
    sd = daily.std(ddof=1)
    pos, neg = net[net > 0].sum(), -net[net < 0].sum()
    return dict(n=int(len(tr)), win=round(100 * float((net > 0).mean()), 1), net=round(float(net.sum())),
                per_year=round(float(net.sum()) / years), months_pos=round(100 * float((m > 0).mean()), 1),
                worst_month=round(float(m.min())), pf=round(pos / neg, 2) if neg else float("inf"),
                t_day=round(float(daily.mean() / (sd / math.sqrt(len(daily)))), 2) if len(daily) > 1 and sd > 0 else 0.0)


def _selftest():
    p = sc.load_panel(os.path.join(HERE, "..", "intraday2_selective_strength", "panel_is.npz"))
    data = sc.Data(p)
    ext = Ext(data)
    days = list(range(data.D))
    cfg = {"mode": "fixed", "t": "1030", "rs": 0.04, "rvol": 3, "k": 2, "atr": 3, "mkt": "up", "tgt": None, "size": "split"}
    ref = sc.run(data, cfg, days)
    mine = run(ext, cfg, days)
    same = (len(ref) == len(mine) and (ref["sym"].values == mine["sym"].values).all()
            and np.allclose(ref["net_0.0003"].values, mine["net_0.0003"].values))
    print(f"selftest: sel_core n={len(ref)} net={ref['net_0.0003'].sum():,.0f} | explore n={len(mine)} "
          f"net={mine['net_0.0003'].sum():,.0f} | identical={same}")
    for t in (1.0, 2.0):
        a = sc.run(data, {**cfg, "tgt": t}, days)
        b = run(ext, {**cfg, "tgt": t}, days)
        print(f"  tgt {t}: sel_core {len(a)} {a['net_0.0003'].sum():,.0f} | explore {len(b)} {b['net_0.0003'].sum():,.0f}")
    assert same


if __name__ == "__main__":
    _selftest()
