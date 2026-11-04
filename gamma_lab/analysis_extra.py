"""Phase 13 (session accounting) and a spot-source robustness check.

Run:  HOME=... python3 analysis_extra.py --workers 4
"""
from __future__ import annotations

import argparse
import json
import os
from dataclasses import replace

import numpy as np
import pandas as pd

import backtest as B
import data as D
import metrics as M
from config import GammaConfig

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results")


def session_accounting(cfg: GammaConfig, workers: int) -> dict:
    """Phase 13: sessions vs trades vs trades/session vs concurrency.

    The published claim reports 968 wins + 280 losses = 1,248 trades over
    "1,244 trading sessions".  We do not assume that is an error: we measure
    whether more than one trade can occur in a single session under these
    rules, and how many positions can be open at once.
    """
    cand = B.candidate_trades(cfg, workers=workers)
    r = B.run(cfg, workers=workers, cand=cand, verbose=False)
    tr = r["trades"]

    panel = pd.read_parquet(os.path.join(D.PARQ, "underlying_panel.parquet"))
    sess = pd.Series(pd.to_datetime(sorted(panel["trade_date"].unique())))
    sess = sess[(sess >= pd.Timestamp(cfg.start)) & (sess <= pd.Timestamp(cfg.end))]

    out = {
        "market_sessions_in_period": int(len(sess)),
        "first_session": str(pd.Timestamp(sess.iloc[0]).date()),
        "last_session": str(pd.Timestamp(sess.iloc[-1]).date()),
    }

    for label, df in (("candidates_unsized", cand), ("filled_trades", tr)):
        if not len(df):
            continue
        per = df.groupby("entry_date").size()
        out[label] = {
            "n": int(len(df)),
            "sessions_with_at_least_one": int(len(per)),
            "trades_per_active_session_mean": round(float(per.mean()), 3),
            "trades_per_active_session_max": int(per.max()),
            "sessions_with_exactly_one_pct": round(float((per == 1).mean() * 100), 2),
            "pct_of_market_sessions_active": round(
                100.0 * len(per) / max(1, len(sess)), 2),
        }

    # concurrency: how many positions are simultaneously open
    if len(tr):
        ev = []
        for _, t in tr.iterrows():
            ev.append((pd.Timestamp(t["entry_date"]), 1))
            ev.append((pd.Timestamp(t["exit_date"]) + pd.Timedelta(days=1), -1))
        ev.sort()
        cur = mx = 0
        for _, d in ev:
            cur += d
            mx = max(mx, cur)
        out["max_simultaneous_positions"] = int(mx)
        out["config_max_concurrent"] = cfg.max_concurrent
        out["config_max_trades_per_day"] = cfg.max_trades_per_day

    # Can the claim's shape (1,248 trades / 1,244 sessions ~= 1.003) occur?
    out["claim"] = {
        "wins": 968, "losses": 280, "implied_total_trades": 1248,
        "stated_sessions": 1244,
        "implied_trades_per_session": round(1248 / 1244, 4),
        "interpretation": (
            "1,248 trades across 1,244 sessions implies ~1.003 trades/session, "
            "i.e. essentially one trade per session with at most a handful of "
            "sessions carrying two. It is arithmetically consistent and need "
            "not be an error. It does however imply the claimed system took a "
            "trade on virtually EVERY trading session of the period."),
    }
    n_sess = out["market_sessions_in_period"]
    out["claim"]["sessions_available_in_our_data"] = n_sess
    out["claim"]["claimed_session_coverage_pct"] = round(100.0 * 1244 / n_sess, 1)
    return out


def spot_source_robustness(cfg: GammaConfig, workers: int) -> dict:
    """Re-run restricted to 2024-01-01+ where NSE publishes UndrlygPric.

    Before 2024 the underlying close is reconstructed by put-call parity on
    settlement prices (median abs error 0.153%).  This check confirms the
    conclusion does not depend on that reconstruction.
    """
    out = {}
    for label, (a, b) in (("published_spot_2024_2026", ("2024-01-01", cfg.end)),
                          ("reconstructed_spot_2021_2023", (cfg.start, "2023-12-31"))):
        c2 = replace(cfg, start=a, end=b)
        cand = B.candidate_trades(c2, workers=workers)
        r = B.run(c2, workers=workers, cand=cand, verbose=False)
        s = M.summarise(r["trades"], c2.starting_capital, capital_bound=False)
        out[label] = {k: s.get(k) for k in
                      ("trades", "win_rate", "profit_factor", "net_pnl",
                       "expectancy", "avg_win", "avg_loss")}
        out[label]["period"] = [a, b]
        print("  %-30s n=%-5d WR=%5.1f%% PF=%.2f" %
              (label, s["trades"], s["win_rate"], s["profit_factor"] or 0),
              flush=True)
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=4)
    a = ap.parse_args()

    base = GammaConfig()
    print("[phase13] session accounting")
    sa = session_accounting(base, a.workers)
    print(json.dumps(sa, indent=2, default=str))
    with open(os.path.join(OUT, "session_accounting.json"), "w") as f:
        json.dump(sa, f, indent=2, default=str)

    print("\n[robustness] spot source (published vs PCP-reconstructed)")
    sr = spot_source_robustness(replace(base, sizing="unit"), a.workers)
    with open(os.path.join(OUT, "spot_source.json"), "w") as f:
        json.dump(sr, f, indent=2, default=str)
    print("done")


if __name__ == "__main__":
    main()
