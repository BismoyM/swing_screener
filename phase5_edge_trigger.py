"""
phase5_edge_trigger.py — OUR V1 vs OUR EDGE trigger comparison.

OUR V1   : BUY when score >= MIN_SCORE on any bar (if not in trade)
OUR EDGE : BUY only when prev_score < MIN_SCORE AND curr_score >= MIN_SCORE
           (score cross-up — eliminates repeated signals while score stays elevated)

Exit for both variants:
  - Stop hit  : daily Low <= stop  → exit at stop price
  - Target hit: daily High >= target_1 → exit at target_1 price
  - Force close: last OOS bar → exit at that bar's Close

Generates: PHASE5_EDGE_TRIGGER_REPORT.md
"""
from __future__ import annotations

import csv
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import List, Optional, Tuple
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from config import WATCHLIST
from market_data import get_candles, is_market_open
from opportunity_finder import MIN_SCORE, score_single

# ── constants ─────────────────────────────────────────────────────────────────

OOS_START      = date(2025, 1, 1)
OOS_END        = date.today()
SLIPPAGE_PCT   = 0.001
POSITION_SIZE  = 50_000
TXN_COST       = 20.0
MIN_BARS       = 60        # bars required before scoring is reliable
LOOKBACK_DAYS  = 600
REPORT_NAME    = "PHASE5_EDGE_TRIGGER_REPORT.md"
TRADES_NAME    = "PHASE5_EDGE_TRIGGER_TRADES.csv"


# ── data utils (copied from phase10 pattern) ─────────────────────────────────

def _normalize_candles(df: Optional[pd.DataFrame]) -> Optional[pd.DataFrame]:
    if df is None or df.empty:
        return None
    result = df.copy()
    if "date" in result.columns:
        result["date"] = pd.to_datetime(result["date"])
        result = result.set_index("date")
    elif "datetime" in result.columns:
        result["datetime"] = pd.to_datetime(result["datetime"])
        result = result.set_index("datetime")
    else:
        result.index = pd.to_datetime(result.index)
    keep = [c for c in ["Open", "High", "Low", "Close", "Volume"] if c in result.columns]
    result = result[keep].sort_index()
    return result if not result.empty else None


def _strip_live_candle(df: pd.DataFrame, today: Optional[date] = None) -> pd.DataFrame:
    if df.empty:
        return df
    today = today or date.today()
    if pd.Timestamp(df.index[-1]).date() == today and is_market_open():
        return df.iloc[:-1].copy()
    return df


def _to_date(value) -> date:
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    return pd.Timestamp(value).date()


def _format_currency(value) -> str:
    if value is None:
        return "—"
    if isinstance(value, float) and np.isinf(value):
        return "∞"
    return f"₹{float(value):,.0f}"


def _format_number(value, decimals: int = 2) -> str:
    if value is None:
        return "—"
    if isinstance(value, float) and np.isinf(value):
        return "inf"
    if isinstance(value, (int, np.integer)):
        return f"{int(value):,}"
    return f"{float(value):,.{decimals}f}"


# ── metrics (same as phase10) ─────────────────────────────────────────────────

def _metrics(trades: list) -> dict:
    if not trades:
        return {
            "trade_count": 0, "win_rate": 0.0, "profit_factor": 0.0,
            "expectancy": 0.0, "net_pnl": 0.0, "max_drawdown": 0.0,
            "avg_hold_days": 0.0,
        }
    pnls = [float(t["net_pnl"]) for t in trades]
    winners = [p for p in pnls if p > 0]
    losers  = [p for p in pnls if p <= 0]
    net_pnl = sum(pnls)
    tc      = len(trades)
    gross_w = sum(winners) if winners else 0.0
    gross_l = abs(sum(losers)) if losers else 0.0
    pf      = (gross_w / gross_l) if gross_l > 0 else float("inf")
    wr      = len(winners) / tc * 100.0 if tc else 0.0
    exp     = net_pnl / tc if tc else 0.0

    equity   = np.cumsum(pnls)
    peak     = np.maximum.accumulate(equity)
    max_dd   = float(np.min(equity - peak)) if len(equity) else 0.0
    avg_hold = float(np.mean([t["holding_days"] for t in trades])) if trades else 0.0

    return {
        "trade_count": tc,
        "win_rate":      round(wr, 1),
        "profit_factor": round(pf, 2) if not np.isinf(pf) else float("inf"),
        "expectancy":    round(exp, 2),
        "net_pnl":       round(net_pnl, 2),
        "max_drawdown":  round(max_dd, 2),
        "avg_hold_days": round(avg_hold, 1),
    }


# ── score walk-forward helper ─────────────────────────────────────────────────

def _compute_oos_scores(
    df_full: pd.DataFrame, oos_start: date, oos_end: date
) -> pd.DataFrame:
    """
    For each bar in the OOS window, run score_single on all history up to
    that bar (walk-forward — no look-ahead). Return OOS sub-DataFrame with
    extra columns: our_score, our_stop, our_target1.
    """
    all_dates = [pd.Timestamp(idx).date() for idx in df_full.index]
    scores_out: List[Optional[float]] = []
    stops_out:  List[Optional[float]] = []
    tgts_out:   List[Optional[float]] = []

    for i, d in enumerate(all_dates):
        if d < oos_start or d > oos_end:
            continue
        # Need at least MIN_BARS of history
        if i < MIN_BARS:
            scores_out.append(None)
            stops_out.append(None)
            tgts_out.append(None)
            continue

        slice_df = df_full.iloc[: i + 1]
        result = score_single(slice_df)
        if result is not None:
            s, _, levels, _ = result
            scores_out.append(float(s))
            stops_out.append(levels["stop"])
            tgts_out.append(levels["target_1"])
        else:
            scores_out.append(None)
            stops_out.append(None)
            tgts_out.append(None)

    oos_mask = [
        (d >= oos_start and d <= oos_end) for d in all_dates
    ]
    oos_df = df_full.loc[oos_mask].copy()
    oos_df["our_score"]   = scores_out
    oos_df["our_stop"]    = stops_out
    oos_df["our_target1"] = tgts_out
    return oos_df


# ── trade simulation ──────────────────────────────────────────────────────────

def _simulate_our(oos_df: pd.DataFrame, use_crossup: bool = False) -> List[dict]:
    """
    Simulate OUR V1 (use_crossup=False) or OUR EDGE (use_crossup=True).
    Entry: next bar's open after signal bar.
    Exit: stop-hit / target1-hit / force-close (last bar).
    """
    scores   = oos_df["our_score"].values
    stops    = oos_df["our_stop"].values
    targets  = oos_df["our_target1"].values
    opens    = oos_df["Open"].values
    highs    = oos_df["High"].values
    lows     = oos_df["Low"].values
    closes   = oos_df["Close"].values
    dates    = [pd.Timestamp(idx).date() for idx in oos_df.index]
    n        = len(oos_df)

    trades: List[dict] = []
    in_trade   = False
    entry_price = 0.0
    entry_date  = None
    shares      = 0
    stop_lvl    = None
    tgt_lvl     = None
    prev_score  = None

    for i in range(n):
        curr = scores[i]

        if not in_trade:
            buy = False
            if curr is not None and curr >= MIN_SCORE:
                if not use_crossup:
                    buy = True                               # V1: any qualifying bar
                elif prev_score is not None and prev_score < MIN_SCORE:
                    buy = True                               # EDGE: cross-up only

            if buy and i + 1 < n and stops[i] is not None:
                raw_e = opens[i + 1]
                ep    = raw_e * (1 + SLIPPAGE_PCT)
                sh    = int(POSITION_SIZE / ep)
                if sh >= 1:
                    entry_price  = ep
                    shares       = sh
                    entry_date   = dates[i + 1]
                    stop_lvl     = stops[i]
                    tgt_lvl      = targets[i]
                    in_trade     = True
        else:
            is_last   = i == n - 1
            exit_p    = None
            exit_r    = None

            if lows[i] <= stop_lvl:
                exit_p = max(stop_lvl * (1 - SLIPPAGE_PCT), opens[i] * (1 - SLIPPAGE_PCT))
                exit_r = "STOP"
            elif highs[i] >= tgt_lvl:
                exit_p = tgt_lvl * (1 - SLIPPAGE_PCT)
                exit_r = "TARGET1"
            elif is_last:
                exit_p = closes[i] * (1 - SLIPPAGE_PCT)
                exit_r = "FORCE_CLOSE"

            if exit_p is not None:
                xd    = dates[i]
                gp    = (exit_p - entry_price) * shares
                np_   = gp - 2 * TXN_COST
                hold  = (xd - entry_date).days
                trades.append({
                    "entry_date":   entry_date,
                    "exit_date":    xd,
                    "entry_price":  round(entry_price, 2),
                    "exit_price":   round(exit_p, 2),
                    "shares":       shares,
                    "gross_pnl":    round(gp, 2),
                    "net_pnl":      round(np_, 2),
                    "holding_days": hold,
                    "win":          np_ > 0,
                    "exit_reason":  exit_r,
                })
                in_trade    = False
                entry_price = 0.0
                entry_date  = None
                shares      = 0
                stop_lvl    = None
                tgt_lvl     = None

        prev_score = curr

    return trades


# ── per-symbol runner ─────────────────────────────────────────────────────────

def run_comparison(
    symbols: List[str], oos_start: date, oos_end: date
) -> dict:
    v1_trades:   List[dict] = []
    edge_trades: List[dict] = []
    tested: List[str]  = []
    skipped: List[dict] = []

    for sym in symbols:
        print(f"  {sym}…", end=" ", flush=True)
        df = _normalize_candles(get_candles(sym, interval="1d", days=LOOKBACK_DAYS))
        if df is None:
            skipped.append({"symbol": sym, "reason": "no_data"})
            print("skip (no data)")
            continue

        df = _strip_live_candle(df, today=oos_end)
        if len(df) < MIN_BARS + 20:
            skipped.append({"symbol": sym, "reason": "insufficient_data"})
            print("skip (< MIN_BARS)")
            continue

        try:
            oos_df = _compute_oos_scores(df, oos_start, oos_end)
        except Exception as exc:
            skipped.append({"symbol": sym, "reason": f"score_error: {exc}"})
            print(f"skip ({exc})")
            continue

        if oos_df.empty:
            skipped.append({"symbol": sym, "reason": "empty_oos"})
            print("skip (empty OOS)")
            continue

        sym_v1   = _simulate_our(oos_df, use_crossup=False)
        sym_edge = _simulate_our(oos_df, use_crossup=True)

        for t in sym_v1:
            t["symbol"] = sym
            t["variant"] = "OUR_V1"
        for t in sym_edge:
            t["symbol"] = sym
            t["variant"] = "OUR_EDGE"

        v1_trades.extend(sym_v1)
        edge_trades.extend(sym_edge)
        tested.append(sym)
        print(f"v1={len(sym_v1)} edge={len(sym_edge)}")

    m_v1   = _metrics(v1_trades)
    m_edge = _metrics(edge_trades)

    decision = _decide(m_v1, m_edge)

    return {
        "run_timestamp_ist": datetime.now(ZoneInfo("Asia/Kolkata")).strftime(
            "%Y-%m-%d %H:%M IST"
        ),
        "oos_start":    oos_start,
        "oos_end":      oos_end,
        "symbols_tested": len(tested),
        "tested":         tested,
        "skipped":        skipped,
        "v1_trades":      v1_trades,
        "edge_trades":    edge_trades,
        "metrics_v1":     m_v1,
        "metrics_edge":   m_edge,
        "decision":       decision,
    }


# ── decision rule ─────────────────────────────────────────────────────────────

def _decide(m_v1: dict, m_edge: dict) -> str:
    tc_v1   = m_v1["trade_count"]
    tc_edge = m_edge["trade_count"]

    if tc_v1 < 5 and tc_edge < 5:
        return "INCONCLUSIVE (insufficient trades)"

    pf_v1   = m_v1["profit_factor"]   if not np.isinf(m_v1["profit_factor"])   else 999.0
    pf_edge = m_edge["profit_factor"] if not np.isinf(m_edge["profit_factor"]) else 999.0

    # EDGE wins: higher PF by margin AND positive net P&L
    if (
        tc_edge >= 5
        and m_edge["net_pnl"] > 0
        and pf_edge > pf_v1 + 0.1
    ):
        return "OUR EDGE PREFERRED"

    # V1 wins: V1 has more trades and meaningfully higher PF
    if (
        tc_v1 >= 5
        and m_v1["net_pnl"] > 0
        and pf_v1 > pf_edge + 0.1
    ):
        return "OUR V1 PREFERRED"

    return "INCONCLUSIVE"


# ── report writer ─────────────────────────────────────────────────────────────

def _metric_rows(m: dict) -> list:
    pf_str = _format_number(m["profit_factor"], 2)
    return [
        ("trade_count",   _format_number(m["trade_count"], 0)),
        ("win_rate",      f"{m['win_rate']}%"),
        ("profit_factor", pf_str),
        ("expectancy",    _format_currency(m["expectancy"])),
        ("net_pnl",       _format_currency(m["net_pnl"])),
        ("max_drawdown",  _format_currency(m["max_drawdown"])),
        ("avg_hold_days", _format_number(m["avg_hold_days"], 1)),
    ]


def write_reports(results: dict, output_dir: str = ".") -> None:
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)

    m_v1   = results["metrics_v1"]
    m_edge = results["metrics_edge"]
    decision = results["decision"]

    rows_v1   = dict(_metric_rows(m_v1))
    rows_edge = dict(_metric_rows(m_edge))
    all_keys  = [k for k, _ in _metric_rows(m_v1)]

    table_lines = [
        "| Metric | OUR V1 | OUR EDGE |",
        "|---|---:|---:|",
    ]
    for k in all_keys:
        table_lines.append(f"| {k} | {rows_v1[k]} | {rows_edge[k]} |")

    decision_color = {
        "OUR EDGE PREFERRED": "Edge trigger reduces noise — EDGE fires fewer, higher-quality entries.",
        "OUR V1 PREFERRED":   "Cross-up filter is too selective — V1 captures more valid entries.",
    }.get(decision, "Insufficient signal to prefer either approach; gather more OOS data.")

    report = "\n".join([
        "# Phase 5 — OUR Edge Trigger Comparison",
        f"Run date: {results['run_timestamp_ist']}",
        f"OOS period: {results['oos_start'].isoformat()} → {results['oos_end'].isoformat()}",
        f"Symbols tested: {results['symbols_tested']}",
        "",
        "## What This Tests",
        "OUR V1 fires a BUY whenever score >= 40 on any bar (if not already in a trade).",
        "OUR EDGE fires only when the score just crossed up through 40 (prev_score < 40 AND curr_score >= 40).",
        "Both use identical exit logic: stop from levels['stop'], target from levels['target_1'], or force-close.",
        "",
        "## Results Summary",
        "",
        "\n".join(table_lines),
        "",
        "## Decision",
        "",
        decision,
        "",
        f"Reasoning: {decision_color}",
        "",
        "## Skipped Symbols",
        f"{len(results['skipped'])} symbols skipped: "
        f"{', '.join(s['symbol'] + '(' + s['reason'] + ')' for s in results['skipped'][:10])}",
        "",
    ])

    (out / REPORT_NAME).write_text(report, encoding="utf-8")
    print(f"Report written: {out / REPORT_NAME}")

    trade_cols = [
        "variant", "symbol", "entry_date", "exit_date",
        "entry_price", "exit_price", "shares", "gross_pnl", "net_pnl",
        "holding_days", "win", "exit_reason",
    ]
    with (out / TRADES_NAME).open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=trade_cols, extrasaction="ignore")
        w.writeheader()
        for t in results["v1_trades"] + results["edge_trades"]:
            row = {k: t.get(k) for k in trade_cols}
            row["entry_date"] = _to_date(t["entry_date"]).isoformat()
            row["exit_date"]  = _to_date(t["exit_date"]).isoformat()
            w.writerow(row)
    print(f"Trades written: {out / TRADES_NAME}")


# ── main ──────────────────────────────────────────────────────────────────────

def main() -> dict:
    symbols = WATCHLIST[:20]
    print(f"Phase 5 — OUR Edge Trigger Comparison")
    print(f"OOS: {OOS_START} → {OOS_END}  |  Symbols: {len(symbols)}")
    print()

    results = run_comparison(symbols, OOS_START, OOS_END)

    print()
    m_v1   = results["metrics_v1"]
    m_edge = results["metrics_edge"]
    print(f"{'Metric':<16} {'OUR V1':>12} {'OUR EDGE':>12}")
    print(f"{'-'*16} {'-'*12} {'-'*12}")
    for k, v_v1 in _metric_rows(m_v1):
        v_edge = dict(_metric_rows(m_edge))[k]
        print(f"{k:<16} {v_v1:>12} {v_edge:>12}")

    print(f"\nDecision: {results['decision']}")
    write_reports(results)
    return results


if __name__ == "__main__":
    main()
