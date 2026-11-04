#!/usr/bin/env python3
"""
gamma_lab/run_all.py — the full experiment battery.

RESEARCH TIER. Isolated from production. Writes only to gamma_lab/results/.

Every block writes its own JSON as soon as it finishes, so a long run can be
inspected (and resumed) without waiting for the whole battery.

Blocks
    headline     primary variant, full period
    exits        stop_only / stop_1d / stop_2d, both stop triggers
    sizing       fixed_capital / fixed_risk / compounding
    costs        gross vs net, and the isolated slippage effect
    splits       in-sample, out-of-sample, per-year, walk-forward
    regime       BULL / BEAR / SIDEWAYS breakdown, filter on vs off
    sensitivity  nearby values of the undefined thresholds
    placebo      falsification battery (random strike, no-OI, look-ahead probe)
    liquidity    executability diagnostics
"""
from __future__ import annotations

import argparse
import json
import os
from dataclasses import replace
from typing import Dict, List, Optional

import numpy as np
import pandas as pd

import backtest as B
import metrics as M
import regime as R
import data as D
from config import GammaConfig, PARAM_PROVENANCE

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results")
os.makedirs(OUT, exist_ok=True)


def _clean(o):
    if isinstance(o, dict):
        return {k: _clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_clean(v) for v in o]
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating,)):
        v = float(o)
        return None if (np.isnan(v) or np.isinf(v)) else v
    if isinstance(o, float):
        return None if (np.isnan(o) or np.isinf(o)) else o
    if isinstance(o, (np.bool_,)):
        return bool(o)
    return o


def save(name: str, obj) -> None:
    p = os.path.join(OUT, name + ".json")
    with open(p, "w") as f:
        json.dump(_clean(obj), f, indent=2, default=str)
    print("  -> %s" % os.path.basename(p), flush=True)


def stat(trades: pd.DataFrame, cfg: GammaConfig, nav=None, **extra) -> Dict:
    s = M.summarise(trades, cfg.starting_capital,
                    capital_bound=(cfg.sizing != "unit"), nav=nav,
                    period=(cfg.start, cfg.end))
    s.update(extra)
    return s


def brief(s: Dict) -> str:
    pf = s.get("profit_factor")
    pf = "inf" if pf is None or (isinstance(pf, float) and np.isinf(pf)) else "%.2f" % pf
    if s.get("capital_bound") is False:
        return ("n=%-5d WR=%5.1f%% PF=%-5s netPnL=%11.0f exp/trade=%8.0f"
                % (s["trades"], s["win_rate"], pf, s["net_pnl"],
                   s["expectancy"]))
    return ("n=%-5d WR=%5.1f%% PF=%-5s net=%11.0f end=%11.0f DD=%6.1f%%"
            % (s["trades"], s["win_rate"], pf, s["net_pnl"],
               s["ending_capital"], s["max_dd_pct"]))


# ── blocks ─────────────────────────────────────────────────────────────────
def block_exits(base: GammaConfig, workers: int) -> Dict:
    print("\n[exits] holding-period and stop-trigger variants")
    out = {}
    for trig in ("low", "close"):
        cand = B.candidate_trades(replace(base, stop_trigger=trig),
                                  workers=workers)
        for var in ("stop_1d", "stop_2d", "stop_only"):
            cfg = replace(base, stop_trigger=trig, exit_variant=var)
            c2 = B.candidate_trades(cfg, workers=workers)
            r = B.run(cfg, workers=workers, cand=c2, verbose=False)
            s = stat(r["trades"], cfg, rejections=r["rejections"],
                     candidates=r["candidate_trades"])
            out["%s|%s" % (trig, var)] = s
            print("  %-14s %s" % ("%s|%s" % (trig, var), brief(s)))
    return out


def block_sizing(base: GammaConfig, cand: pd.DataFrame, workers: int) -> Dict:
    print("\n[sizing] position-sizing models")
    out = {}
    models = [
        ("unit", dict(sizing="unit")),
        ("fixed_capital", dict(sizing="fixed_capital")),
        # Audit finding 3: the headline model permits ONE lot up to
        # max_trade_risk_pct, so it is not a strict risk_pct model. Both are
        # reported under names that say what they actually do.
        ("fixed_risk_strict_2pct", dict(sizing="fixed_risk",
                                        allow_single_lot=False)),
        ("fixed_risk_1lot_upto_5pct", dict(sizing="fixed_risk",
                                           allow_single_lot=True)),
        ("compounding", dict(sizing="compounding")),
    ]
    for name, kw in models:
        cfg = replace(base, **kw)
        r = B.run(cfg, workers=workers, cand=cand, verbose=False)
        s = stat(r["trades"], cfg, nav=r.get("nav"), rejections=r["rejections"])
        tr = r["trades"]
        if len(tr) and "over_risk_budget" in tr.columns:
            s["pct_trades_over_risk_budget"] = round(
                100.0 * float(tr["over_risk_budget"].mean()), 2)
        if len(tr) and "risk_pct_of_nav" in tr.columns:
            s["median_risk_pct_of_nav"] = round(
                float(tr["risk_pct_of_nav"].median()), 3)
        out[name] = s
        print("  %-26s %s" % (name, brief(s)))
    return out


def block_ordering(base: GammaConfig, cand: pd.DataFrame, workers: int,
                   n: int = 40) -> Dict:
    """Audit finding 2: how much does the tie-break order matter?

    When a daily or concurrency cap binds, some candidate must be dropped and
    the source supplies no rule for choosing. Rather than hide behind one
    arbitrary order, the pre-registered economic rankings are reported and the
    randomised orderings are used to BOUND the result.
    """
    print("\n[ordering] tie-break sensitivity (capacity caps bind)")
    out: Dict = {"named": {}, "random": {}}
    for rank in ("volume", "wall", "oi_drop", "symbol"):
        for sz in ("unit", "fixed_risk"):
            cfg = replace(base, entry_rank=rank, sizing=sz)
            r = B.run(cfg, workers=workers, cand=cand, verbose=False)
            s = stat(r["trades"], cfg, nav=r.get("nav"))
            out["named"]["%s|%s" % (rank, sz)] = s
            print("  %-22s %s" % ("%s|%s" % (rank, sz), brief(s)))
    for sz in ("unit", "fixed_risk"):
        pfs, nets, ends = [], [], []
        for i in range(n):
            cfg = replace(base, entry_rank="random", seed=1000 + i, sizing=sz)
            r = B.run(cfg, workers=workers, cand=cand, verbose=False)
            s = M.summarise(r["trades"], cfg.starting_capital,
                            capital_bound=(sz != "unit"), nav=r.get("nav"))
            if s["trades"]:
                pfs.append(s["profit_factor"])
                nets.append(s["net_pnl"])
                if s.get("ending_capital") is not None:
                    ends.append(s["ending_capital"])
        if pfs:
            pfs = [p for p in pfs if np.isfinite(p)]
            out["random"][sz] = {
                "n_orderings": n,
                "pf_min": min(pfs), "pf_median": float(np.median(pfs)),
                "pf_max": max(pfs),
                "pf_ge_1_count": int(sum(1 for p in pfs if p >= 1.0)),
                "net_pnl_min": min(nets), "net_pnl_median": float(np.median(nets)),
                "net_pnl_max": max(nets),
                "net_pnl_positive_count": int(sum(1 for x in nets if x > 0)),
                "ending_capital_min": min(ends) if ends else None,
                "ending_capital_max": max(ends) if ends else None,
            }
            print("  random|%-8s PF %.2f..%.2f (median %.2f)  net %.0f..%.0f  "
                  "profitable %d/%d"
                  % (sz, min(pfs), max(pfs), float(np.median(pfs)),
                     min(nets), max(nets),
                     out["random"][sz]["net_pnl_positive_count"], len(nets)))
    return out


def block_expiry_settle(base: GammaConfig, workers: int) -> Dict:
    """Audit finding 5: stale expiry-day close vs intrinsic settlement."""
    print("\n[expiry] settlement valuation")
    out = {}
    for mode in ("intrinsic", "close"):
        cfg = replace(base, expiry_settle_mode=mode, sizing="unit")
        c = B.candidate_trades(cfg, workers=workers)
        r = B.run(cfg, workers=workers, cand=c, verbose=False)
        s = stat(r["trades"], cfg)
        tr = r["trades"]
        if len(tr):
            s["expiry_exits"] = int((tr["exit_reason"] == "expiry").sum())
        out[mode] = s
        print("  %-12s %s" % (mode, brief(s)))
    return out


def block_costs(base: GammaConfig, workers: int) -> Dict:
    print("\n[costs] gross vs net, and slippage isolated")
    out = {}
    variants = [
        ("gross_no_costs_no_slip", dict(apply_costs=False, slippage_pct=0.0)),
        ("costs_only", dict(apply_costs=True, slippage_pct=0.0)),
        ("slippage_1pct", dict(apply_costs=True, slippage_pct=1.0)),
        ("slippage_2pct", dict(apply_costs=True, slippage_pct=2.0)),
        ("slippage_3pct", dict(apply_costs=True, slippage_pct=3.0)),
        ("slippage_5pct", dict(apply_costs=True, slippage_pct=5.0)),
    ]
    for name, kw in variants:
        cfg = replace(base, **kw)
        c = B.candidate_trades(cfg, workers=workers)
        r = B.run(cfg, workers=workers, cand=c, verbose=False)
        s = stat(r["trades"], cfg)
        out[name] = s
        print("  %-24s %s" % (name, brief(s)))
    return out


def block_splits(base: GammaConfig, cand: pd.DataFrame, workers: int) -> Dict:
    print("\n[splits] in-sample / out-of-sample / yearly / walk-forward")
    out: Dict = {}

    for name, (a, b) in (("in_sample", (base.start, base.is_end)),
                         ("out_of_sample", (base.oos_start, base.end))):
        cfg = replace(base, start=a, end=b)
        r = B.run(cfg, workers=workers, cand=cand, verbose=False)
        s = stat(r["trades"], cfg, period=[a, b])
        out[name] = s
        print("  %-14s %s" % (name, brief(s)))

    years = {}
    for y in range(int(base.start[:4]), int(base.end[:4]) + 1):
        cfg = replace(base, start="%d-01-01" % y, end="%d-12-31" % y)
        r = B.run(cfg, workers=workers, cand=cand, verbose=False)
        if len(r["trades"]):
            years[y] = stat(r["trades"], cfg)
            print("  %-14s %s" % (y, brief(years[y])))
    out["yearly"] = years

    # Walk-forward: each fold is evaluated ONLY on the segment that follows
    # the data used to reach it. No parameter is fitted here, so this measures
    # stability across regimes rather than optimisation decay.
    folds = []
    bounds = [("2021-01-01", "2022-06-30"), ("2022-07-01", "2023-12-31"),
              ("2024-01-01", "2025-03-31"), ("2025-04-01", base.end)]
    for a, b in bounds:
        cfg = replace(base, start=a, end=b)
        r = B.run(cfg, workers=workers, cand=cand, verbose=False)
        if len(r["trades"]):
            s = stat(r["trades"], cfg, period=[a, b])
            folds.append(s)
            print("  wf %-11s %s" % (a[:7], brief(s)))
    out["walk_forward"] = folds
    return out


def block_regime(base: GammaConfig, cand: pd.DataFrame, workers: int) -> Dict:
    print("\n[regime] market-cycle breakdown and filter comparison")
    out: Dict = {}
    panel = pd.read_parquet(os.path.join(D.PARQ, "underlying_panel.parquet"))
    rmap = R.build_regime_map(panel, base.regime_symbol,
                              base.supertrend_period, base.supertrend_mult)

    for name, flag in (("no_filter", False), ("regime_filter", True)):
        cfg = replace(base, regime_filter=flag)
        r = B.run(cfg, workers=workers, cand=cand, verbose=False)
        out[name] = stat(r["trades"], cfg)
        print("  %-14s %s" % (name, brief(out[name])))

    r = B.run(replace(base, regime_filter=False), workers=workers,
              cand=cand, verbose=False)
    t = r["trades"]
    per = {}
    if len(t):
        t = t.copy()
        t["regime"] = [rmap.get(d, "UNKNOWN") for d in t["signal_date"]]
        for reg, g in t.groupby("regime"):
            per[reg] = stat(g, base)
            print("  %-14s %s" % (reg, brief(per[reg])))
        out["by_regime_trades"] = per
        out["regime_day_counts"] = pd.Series(list(rmap.values())
                                             ).value_counts().to_dict()
    return out


def block_sensitivity(base: GammaConfig, workers: int) -> Dict:
    print("\n[sensitivity] nearby values of the undefined thresholds")
    out: Dict = {}
    grid = {
        "oi_decline_pct": [10.0, 15.0, 20.0, 25.0, 30.0],
        "volume_mult": [1.5, 2.0, 2.5, 3.0],
        "near_level_pct": [1.0, 1.5, 2.0, 3.0],
        "wall_ratio": [1.25, 1.5, 2.0, 3.0],
    }
    for param, vals in grid.items():
        out[param] = {}
        for v in vals:
            cfg = replace(base, **{param: v})
            c = B.candidate_trades(cfg, workers=workers, verbose=False)
            r = B.run(cfg, workers=workers, cand=c, verbose=False)
            s = stat(r["trades"], cfg)
            out[param][str(v)] = s
            print("  %-16s=%-5s %s" % (param, v, brief(s)))
    return out


def block_placebo(base: GammaConfig, workers: int) -> Dict:
    """Falsification battery.

    If the real strategy cannot beat these, the OI condition is carrying no
    information and any apparent edge is coming from something else.
    """
    print("\n[placebo] falsification battery")
    out: Dict = {}
    variants = [
        ("real", {}),
        ("no_oi_condition", dict(disable_oi_condition=True)),
        ("random_strike", dict(placebo_random_strike=True)),
        ("lookahead_probe", dict(lookahead_probe=True)),
    ]
    for name, kw in variants:
        cfg = replace(base, **kw)
        c = B.candidate_trades(cfg, workers=workers, verbose=False)
        r = B.run(cfg, workers=workers, cand=c, verbose=False)
        s = stat(r["trades"], cfg)
        out[name] = s
        print("  %-18s %s" % (name, brief(s)))
    return out


def block_liquidity(cand: pd.DataFrame, trades: pd.DataFrame) -> Dict:
    print("\n[liquidity] executability diagnostics")
    out: Dict = {}
    if len(cand):
        out["candidate_volume_lots"] = {
            k: float(np.percentile(cand["signal_volume_lots"], p))
            for k, p in (("p10", 10), ("p50", 50), ("p90", 90))}
        out["candidate_entry_premium"] = {
            k: float(np.percentile(cand["entry_price"], p))
            for k, p in (("p10", 10), ("p50", 50), ("p90", 90))}
    if len(trades):
        out["filled_lots"] = {k: float(np.percentile(trades["lots"], p))
                              for k, p in (("p50", 50), ("p90", 90),
                                           ("max", 100))}
        out["participation_pct"] = float(
            (trades["lots"] / trades["signal_volume_lots"] * 100).median())
        out["mae_pct"] = {k: float(np.nanpercentile(trades["mae_pct"], p))
                          for k, p in (("p10", 10), ("p50", 50), ("p90", 90))}
        out["mfe_pct"] = {k: float(np.nanpercentile(trades["mfe_pct"], p))
                          for k, p in (("p10", 10), ("p50", 50), ("p90", 90))}
        out["charges_pct_of_gross"] = float(
            trades["charges"].sum() / max(abs(trades["gross_pnl"]).sum(), 1e-9) * 100)
    print("  " + json.dumps(_clean(out))[:400])
    return out


def block_claim(headline: Dict) -> Dict:
    """Phase 13 comparison table against the published claim."""
    claim = {"starting_capital": 100000.0, "ending_capital": 3842650.0,
             "roi_pct": 3742.6, "win_rate": 77.56, "profit_factor": 3.84,
             "max_dd_pct": -8.42, "wins": 968, "losses": 280,
             "trades": 1248, "sessions": 1244}
    rows = []
    for k, label in (("starting_capital", "Starting Capital"),
                     ("ending_capital", "Ending Capital"),
                     ("roi_pct", "ROI %"), ("cagr_pct", "CAGR %"),
                     ("win_rate", "Win Rate %"),
                     ("profit_factor", "Profit Factor"),
                     ("max_dd_pct", "Max Drawdown %"),
                     ("wins", "Winning Trades"), ("losses", "Losing Trades"),
                     ("trades", "Total Trades"), ("sessions", "Sessions")):
        rows.append({"metric": label, "claim": claim.get(k),
                     "independent": headline.get(k)})
    return {"claim": claim, "rows": rows}


# ── driver ─────────────────────────────────────────────────────────────────
def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=7)
    ap.add_argument("--universe", default="all")
    ap.add_argument("--blocks", default="all")
    a = ap.parse_args()

    base = GammaConfig(universe=a.universe)
    # Comparisons run on path-independent "unit" sizing so that win rate,
    # profit factor and trade counts reflect the SIGNAL rather than the
    # equity path. The Rs 1,00,000 capital simulation is reported separately
    # by the sizing block.
    cmp_base = replace(base, sizing="unit")
    want = set(a.blocks.split(",")) if a.blocks != "all" else None

    def run_block(name):
        return want is None or name in want

    print("=" * 72)
    print("GAMMA MOVE STRATEGY -- experiment battery")
    print("period %s .. %s   universe=%s" % (base.start, base.end, base.universe))
    print("=" * 72)

    cand = B.candidate_trades(base, workers=a.workers)
    print("\n[headline] primary variant")
    r = B.run(base, workers=a.workers, cand=cand, verbose=False)
    head = stat(r["trades"], base, nav=r.get("nav"), rejections=r["rejections"],
                candidates=r["candidate_trades"], sessions_in_period=r["sessions"])
    print("  %s" % brief(head))
    save("headline", {"config": base.to_dict(), "stats": head,
                      "provenance": PARAM_PROVENANCE})
    if len(r["trades"]):
        r["trades"].to_csv(os.path.join(OUT, "trades_headline.csv"), index=False)
        M.equity_curve(r["trades"], base.starting_capital).to_csv(
            os.path.join(OUT, "equity_headline.csv"), index=False)
        save("periods", {"yearly": M.by_period(r["trades"], "Y").to_dict("records"),
                         "monthly": M.by_period(r["trades"], "M").to_dict("records")})
    if r.get("nav") is not None and len(r["nav"]):
        r["nav"].to_csv(os.path.join(OUT, "nav_headline.csv"), index=False)

    save("claim_comparison", block_claim(head))
    if run_block("liquidity"):
        save("liquidity", block_liquidity(cand, r["trades"]))
    if run_block("sizing"):
        save("sizing", block_sizing(base, cand, a.workers))
    if run_block("ordering"):
        save("ordering", block_ordering(base, cand, a.workers))
    if run_block("expiry"):
        save("expiry_settle", block_expiry_settle(base, a.workers))
    if run_block("splits"):
        save("splits", block_splits(cmp_base, cand, a.workers))
    if run_block("regime"):
        save("regime", block_regime(cmp_base, cand, a.workers))
    if run_block("exits"):
        save("exits", block_exits(cmp_base, a.workers))
    if run_block("costs"):
        save("costs", block_costs(cmp_base, a.workers))
    if run_block("placebo"):
        save("placebo", block_placebo(cmp_base, a.workers))
    if run_block("sensitivity"):
        save("sensitivity", block_sensitivity(cmp_base, a.workers))

    print("\nall blocks complete -> %s" % OUT)


if __name__ == "__main__":
    main()
