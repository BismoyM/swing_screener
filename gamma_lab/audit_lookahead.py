#!/usr/bin/env python3
"""
gamma_lab/audit_lookahead.py — dedicated no-look-ahead validation (Phase 6).

RESEARCH TIER. Isolated from production. Read-only with respect to data.

Unit tests prove the *intent* of the anti-look-ahead design. This script
proves it on the REAL data, which is where off-by-one errors actually hide.

Checks
------
1. TRUNCATION INVARIANCE  Re-run signal generation on a series truncated at
   date T. Every signal dated <= T must be byte-identical to the signals the
   full-history run produced for those dates. If any future bar influences a
   past decision, the two disagree.

2. FUTURE-BAR POISONING   Replace every bar after date T with absurd values.
   Signals dated <= T must be unchanged.

3. SHIFT CORRECTNESS      Verify directly that oi_prev, vol_prev_ma,
   next_open and next_date reference the intended neighbouring sessions of
   the SAME contract, with no cross-contract bleed.

4. ENTRY-DATE ORDERING    Every filled trade must have
   entry_date > signal_date, and exit_date >= entry_date.

5. LOOK-AHEAD PROBE DELTA Quantify how much return the single most common
   error (filling at the signal bar's close) would have manufactured.
"""
from __future__ import annotations

import argparse
import json
import os
from dataclasses import replace
from typing import Dict, List

import numpy as np
import pandas as pd

import backtest as B
import data as D
from config import GammaConfig

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results")


def _sig_frame(sigs: List[Dict]) -> pd.DataFrame:
    if not sigs:
        return pd.DataFrame()
    cols = ["symbol", "signal_date", "option_type", "expiry", "strike",
            "oi_lots", "oi_change_pct", "volume_mult", "level"]
    return (pd.DataFrame(sigs)[cols]
            .sort_values(["signal_date", "option_type", "strike"])
            .reset_index(drop=True))


def check_truncation(symbols: List[str], cutoff: str, cfg: GammaConfig) -> Dict:
    """Signals up to `cutoff` must not change when later data is removed."""
    panel = pd.read_parquet(os.path.join(D.PARQ, "underlying_panel.parquet"))
    res = {"cutoff": cutoff, "symbols": [], "mismatches": 0, "compared": 0}

    for sym in symbols:
        opt_full = D.load_symbol(sym)
        if opt_full.empty:
            continue
        und_full = panel[panel["symbol"] == sym]
        rng = np.random.default_rng(cfg.seed)

        full = _sig_frame(B.signals_for_symbol(
            sym, B.prepare_symbol(opt_full), und_full, cfg,
            np.random.default_rng(cfg.seed)))

        opt_tr = opt_full[opt_full["trade_date"] <= cutoff]
        und_tr = und_full[und_full["trade_date"] <= cutoff]
        trunc = _sig_frame(B.signals_for_symbol(
            sym, B.prepare_symbol(opt_tr), und_tr, cfg,
            np.random.default_rng(cfg.seed)))

        if not full.empty:
            full = full[full["signal_date"] <= cutoff].reset_index(drop=True)
        if not trunc.empty:
            trunc = trunc[trunc["signal_date"] <= cutoff].reset_index(drop=True)

        # The final `pivot_k` sessions before the cutoff cannot yet have their
        # pivots confirmed in the truncated view, and the last session has no
        # next-day bar to enter on. Those edges are excluded by construction,
        # not by convenience: compare only signals at least pivot_k+1 sessions
        # inside the window.
        days = sorted(und_tr["trade_date"].unique())
        if len(days) <= cfg.pivot_k + 1:
            continue
        edge = days[-(cfg.pivot_k + 1)]
        full = full[full["signal_date"] < edge].reset_index(drop=True)
        trunc = trunc[trunc["signal_date"] < edge].reset_index(drop=True)

        same = full.equals(trunc)
        res["compared"] += len(full)
        if not same:
            res["mismatches"] += 1
        res["symbols"].append({"symbol": sym, "n_full": len(full),
                               "n_truncated": len(trunc), "identical": bool(same)})
    res["passed"] = res["mismatches"] == 0
    return res


def check_poisoning(symbols: List[str], cutoff: str, cfg: GammaConfig) -> Dict:
    """Corrupting future bars must not change past signals."""
    panel = pd.read_parquet(os.path.join(D.PARQ, "underlying_panel.parquet"))
    res = {"cutoff": cutoff, "symbols": [], "mismatches": 0}

    for sym in symbols:
        opt = D.load_symbol(sym)
        if opt.empty:
            continue
        und = panel[panel["symbol"] == sym]

        clean = _sig_frame(B.signals_for_symbol(
            sym, B.prepare_symbol(opt), und, cfg,
            np.random.default_rng(cfg.seed)))

        opt_p = opt.copy()
        m = opt_p["trade_date"] > cutoff
        for c in ("open", "high", "low", "close", "settle"):
            if c in opt_p.columns:
                opt_p.loc[m, c] = 1e6
        for c in ("oi_shares", "volume_lots"):
            if c in opt_p.columns:
                opt_p.loc[m, c] = 1e12
        und_p = und.copy()
        mu = und_p["trade_date"] > cutoff
        for c in ("open", "high", "low", "close"):
            und_p.loc[mu, c] = 1e6

        dirty = _sig_frame(B.signals_for_symbol(
            sym, B.prepare_symbol(opt_p), und_p, cfg,
            np.random.default_rng(cfg.seed)))

        a = clean[clean["signal_date"] <= cutoff].reset_index(drop=True) \
            if not clean.empty else clean
        b = dirty[dirty["signal_date"] <= cutoff].reset_index(drop=True) \
            if not dirty.empty else dirty
        same = a.equals(b)
        if not same:
            res["mismatches"] += 1
        res["symbols"].append({"symbol": sym, "n_clean": len(a),
                               "n_poisoned": len(b), "identical": bool(same)})
    res["passed"] = res["mismatches"] == 0
    return res


def check_shifts(symbol: str, cfg: GammaConfig, n: int = 3000) -> Dict:
    """oi_prev / vol_prev_ma / next_open must reference the right sessions."""
    opt = B.prepare_symbol(D.load_symbol(symbol))
    res = {"symbol": symbol, "checked": 0, "oi_prev_bad": 0,
           "next_open_bad": 0, "vol_ma_bad": 0, "cross_contract_bleed": 0}

    g = opt.sort_values("trade_date").groupby(
        ["expiry", "strike", "option_type"], sort=False)
    for _, grp in list(g)[:400]:
        grp = grp.reset_index(drop=True)
        if len(grp) < 5:
            continue
        for i in range(1, min(len(grp) - 1, 12)):
            res["checked"] += 1
            # oi_prev at row i must equal oi_lots at row i-1 of the SAME contract
            if not np.isclose(grp["oi_prev"].iloc[i], grp["oi_lots"].iloc[i - 1],
                              equal_nan=True):
                res["oi_prev_bad"] += 1
            # next_open at row i must equal open at row i+1
            if not np.isclose(grp["next_open"].iloc[i], grp["open"].iloc[i + 1],
                              equal_nan=True):
                res["next_open_bad"] += 1
            if grp["next_date"].iloc[i] != grp["trade_date"].iloc[i + 1]:
                res["next_open_bad"] += 1
            # vol_prev_ma must never include the current bar
            hist = grp["volume_lots"].iloc[max(0, i - 20):i]
            if len(hist) >= 3:
                exp = hist.tail(20).mean()
                if not np.isclose(grp["vol_prev_ma"].iloc[i], exp, rtol=1e-6,
                                  equal_nan=True):
                    res["vol_ma_bad"] += 1
        # first row of a contract must have no previous OI
        if np.isfinite(grp["oi_prev"].iloc[0]):
            res["cross_contract_bleed"] += 1
        if res["checked"] >= n:
            break
    res["passed"] = (res["oi_prev_bad"] == 0 and res["next_open_bad"] == 0
                     and res["vol_ma_bad"] == 0
                     and res["cross_contract_bleed"] == 0)
    return res


def check_ordering(cand: pd.DataFrame) -> Dict:
    res = {"n": int(len(cand))}
    if cand.empty:
        res["passed"] = True
        return res
    res["entry_not_after_signal"] = int((cand["entry_date"] <= cand["signal_date"]).sum())
    res["exit_before_entry"] = int((cand["exit_date"] < cand["entry_date"]).sum())
    res["exit_after_expiry"] = int((cand["exit_date"] > cand["expiry"]).sum())
    res["passed"] = (res["entry_not_after_signal"] == 0
                     and res["exit_before_entry"] == 0
                     and res["exit_after_expiry"] == 0)
    return res


def check_probe(base: GammaConfig, workers: int) -> Dict:
    """How much return would the classic same-session fill manufacture?"""
    import metrics as M
    cfg = replace(base, sizing="unit")
    honest = B.run(cfg, workers=workers, verbose=False)
    probe = B.run(replace(cfg, lookahead_probe=True), workers=workers,
                  verbose=False)
    a = M.summarise(honest["trades"], cfg.starting_capital, capital_bound=False)
    b = M.summarise(probe["trades"], cfg.starting_capital, capital_bound=False)
    return {
        "honest_entry_next_open": {k: a.get(k) for k in
                                   ("trades", "win_rate", "profit_factor",
                                    "net_pnl", "expectancy")},
        "biased_entry_signal_close": {k: b.get(k) for k in
                                      ("trades", "win_rate", "profit_factor",
                                       "net_pnl", "expectancy")},
        "win_rate_inflation_pp": (None if a.get("win_rate") is None
                                  else b["win_rate"] - a["win_rate"]),
        "pf_inflation": (None if not a.get("profit_factor")
                         else b["profit_factor"] - a["profit_factor"]),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--symbols", default="NIFTY,BANKNIFTY,RELIANCE,HDFCBANK,INFY")
    ap.add_argument("--cutoff", default="2024-06-28")
    a = ap.parse_args()

    cfg = GammaConfig()
    syms = a.symbols.split(",")
    out: Dict = {}

    print("[1/5] truncation invariance")
    out["truncation"] = check_truncation(syms, a.cutoff, cfg)
    print("      passed=%s compared=%d" % (out["truncation"]["passed"],
                                           out["truncation"]["compared"]))

    print("[2/5] future-bar poisoning")
    out["poisoning"] = check_poisoning(syms, a.cutoff, cfg)
    print("      passed=%s" % out["poisoning"]["passed"])

    print("[3/5] shift correctness")
    out["shifts"] = check_shifts("NIFTY", cfg)
    print("      passed=%s checked=%d" % (out["shifts"]["passed"],
                                          out["shifts"]["checked"]))

    print("[4/5] trade date ordering")
    cand = B.candidate_trades(cfg, workers=a.workers, verbose=False)
    out["ordering"] = check_ordering(cand)
    print("      passed=%s n=%d" % (out["ordering"]["passed"],
                                    out["ordering"]["n"]))

    print("[5/5] look-ahead probe magnitude")
    out["probe"] = check_probe(cfg, a.workers)
    print("      win-rate inflation = %s pp" %
          out["probe"]["win_rate_inflation_pp"])

    out["all_passed"] = all(out[k].get("passed", True)
                            for k in ("truncation", "poisoning", "shifts",
                                      "ordering"))
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "lookahead_audit.json"), "w") as f:
        json.dump(out, f, indent=2, default=str)
    print("\nALL PASSED: %s  -> results/lookahead_audit.json" % out["all_passed"])


if __name__ == "__main__":
    main()
