"""vlib.py -- verification helpers (scratch). Reuses the lab's Data loader + pick() (selection
is not this lens), and RE-IMPLEMENTS the trade simulation with knobs for slippage, extra stop
slippage and sizing so the cost/overfit sensitivities can be run. The re-implementation is
checked against the lab's own sim_trade at default settings (see check_repro).
Read-only w.r.t. the lab: imports it with bytecode writing disabled.
"""
import os, sys, importlib.util
import numpy as np
import pandas as pd

sys.dont_write_bytecode = True
LAB = "/root/Bismoy_new/bismoy/swing_screener/research_lab/intraday_early_strength"
sys.path.insert(0, "/root/Bismoy_new/bismoy/swing_screener")
_spec = importlib.util.spec_from_file_location("early_strength_lab", os.path.join(LAB, "early_strength_lab.py"))
L = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(L)
from intraday_paper_engine import calculate_intraday_charges  # noqa: E402

_DATA = None


def data():
    global _DATA
    if _DATA is None:
        _DATA = L.Data()
    return _DATA


def days(split):
    d = data()
    return L.day_index(d, L.IS_RANGE if split == "IS" else L.OOS_RANGE)


def sim(d_, d, s, cfg, slip=0.0003, stop_extra=0.0, sizing="fixed", notional=66_000.0,
        risk_rs=2_000.0):
    """Mirror of L.sim_trade with knobs. sizing='fixed' (lab: Rs66k) or 'live'
    (intraday_paper_runner._build_plan_v2: min(1% of 2L risk / risk-per-share, 33% of 2L / px))."""
    dec = L.DEC_SLOTS[cfg["t"]]
    e = dec + 1
    entry_raw = float(d_.O[d, e, s])
    disaster = entry_raw * (1 - L.DISASTER_STOP)
    stop_mode = cfg["stop"]
    if stop_mode == "none":
        stop = disaster
    elif stop_mode == "daylow":
        stop = max(disaster, float(d_.daylow[d, dec, s]) * (1 - 0.001))
    elif stop_mode.startswith("atr"):
        k = float(stop_mode[3:])
        a = float(d_.atr_pct[d, dec, s])
        if not np.isfinite(a) or a <= 0:
            return None
        stop = max(disaster, entry_raw * (1 - k * a))
    else:
        raise ValueError(stop_mode)
    if stop >= entry_raw:
        return None
    if sizing == "fixed":
        shares = int(notional // entry_raw)
    else:
        shares = min(int(risk_rs / (entry_raw - stop)), int(notional / entry_raw))
    if shares < 1:
        return None
    init_stop = stop
    R = entry_raw - init_stop
    trail = cfg.get("trail", "none")
    atr_entry = float(d_.atr_pct[d, dec, s]) * entry_raw
    hh = -np.inf
    exit_raw = reason = exit_slot = last_close = None
    for j in range(e, L.SQ_SLOT + 1):
        o, h, l, c = d_.O[d, j, s], d_.H[d, j, s], d_.L[d, j, s], d_.C[d, j, s]
        if np.isnan(c):
            continue
        if l <= stop:
            exit_raw = min(stop, o) if not np.isnan(o) else stop
            reason, exit_slot = "stop", j
            break
        last_close = c
        hh = max(hh, h)
        if trail == "ratchet":
            if c >= entry_raw + 1.6 * R:
                stop = max(stop, entry_raw + 0.8 * R)
            elif c >= entry_raw + 1.0 * R:
                stop = max(stop, entry_raw)
        elif trail.startswith("chand"):
            kk = float(trail[5:])
            stop = max(stop, hh - kk * atr_entry)
    if exit_raw is None:
        if last_close is None:
            return None
        exit_raw = float(last_close)
        reason, exit_slot = "eod", L.SQ_SLOT
    xs = slip + (stop_extra if reason == "stop" else 0.0)
    entry_fill = entry_raw * (1 + slip)
    exit_fill = exit_raw * (1 - xs)
    charges = calculate_intraday_charges(entry_fill, exit_fill, shares)["total"]
    gross = shares * (exit_raw - entry_raw)
    net = shares * (exit_fill - entry_fill) - charges
    return dict(date=d_.dates[d], sym=d_.syms[s], entry=entry_raw, exit=exit_raw, shares=shares,
                stop0=init_stop, reason=reason, exit_slot=exit_slot, gross=gross, charges=charges,
                net=net, notional=shares * entry_raw, ret_gross_bps=1e4 * (exit_raw / entry_raw - 1))


def run(cfg, split, **kw):
    d_ = data()
    rows = []
    for d in days(split):
        for s in L.pick(d_, d, cfg):
            t = sim(d_, d, s, cfg, **kw)
            if t is not None:
                rows.append(t)
    return pd.DataFrame(rows)


def daily_series(tr, split):
    """Per-day net P&L over ALL days of the split on which the strategy could trade
    (days with no trade count as 0)."""
    d_ = data()
    alld = [d_.dates[i] for i in days(split) if not np.all(np.isnan(d_.med_to[i]))]
    s = tr.groupby("date")["net"].sum() if len(tr) else pd.Series(dtype=float)
    return s.reindex(alld, fill_value=0.0)


def stats(tr, split):
    if tr is None or len(tr) == 0:
        return dict(n=0, net=0.0, pf=np.nan, gross=0.0, t_day=np.nan, mean_day=np.nan, ex3=0.0)
    net = tr["net"].values
    pos, neg = net[net > 0].sum(), -net[net < 0].sum()
    ds = daily_series(tr, split)
    sd = ds.std(ddof=1)
    return dict(n=len(tr), net=net.sum(), pf=pos / neg if neg > 0 else np.inf,
                gross=tr["gross"].sum(), mean_day=ds.mean(),
                t_day=ds.mean() / (sd / np.sqrt(len(ds))) if sd > 0 else np.nan,
                ex3=np.sort(net)[:-3].sum(), days=len(ds))


def name(c):
    return L.cfg_name(c)


def cfg(t="1015", win="pc", mkt="all", k=3, stop="atr3", trail="ratchet"):
    return dict(t=t, win=win, mkt=mkt, k=k, stop=stop, trail=trail)


def check_repro():
    """Re-implementation must reproduce the lab's saved trade CSVs exactly."""
    c = cfg()
    out = {}
    for split in ("IS", "OOS"):
        mine = run(c, split)
        lab = pd.read_csv(os.path.join(LAB, f"trades_{split}_t1015_pc_all_k3_atr3_ratchet.csv"))
        same = (len(mine) == len(lab) and (mine["sym"].values == lab["sym"].values).all()
                and np.allclose(mine["net"].values, lab["net"].values, atol=1e-6))
        out[split] = (same, len(mine), round(mine["net"].sum(), 1), round(lab["net"].sum(), 1))
    return out
