"""
phase6_exit_isolation.py — Exit mechanism comparison.

Three variants on WATCHLIST[:20], OOS 2025-01-01 → today:

  Variant A — OUR EDGE entry + OUR EXIT
    Entry: score cross-up (prev_score < 40 AND curr_score >= 40)
    Exit:  stop-hit / target_1-hit / force-close

  Variant B — OUR EDGE entry + VIVEK EXIT
    Entry: same OUR EDGE cross-up signal
    Exit:  VEQ_Sell or VEQ_Close signal (from generate_vivek_signals) / force-close

  Variant C — VIVEK V1 reference
    Entry: VEQ_BUY signal (plain BUY — not just CONFIRMED_BUY)
    Exit:  VEQ_Sell or VEQ_Close signal / force-close

Generates: PHASE6_EXIT_ISOLATION_REPORT.md
"""
from __future__ import annotations

import csv
from datetime import date, datetime
from pathlib import Path
from typing import List, Optional
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from config import WATCHLIST
from market_data import get_candles, is_market_open
from opportunity_finder import MIN_SCORE, score_single
from strategy.vivek_equity_tool import (
    SIG_BUY,
    SIG_CLOSE,
    SIG_SELL,
    generate_vivek_signals,
)

# ── constants ─────────────────────────────────────────────────────────────────

OOS_START     = date(2025, 1, 1)
OOS_END       = date.today()
SLIPPAGE_PCT  = 0.001
POSITION_SIZE = 50_000
TXN_COST      = 20.0
MIN_BARS      = 60
LOOKBACK_DAYS = 600
REPORT_NAME   = "PHASE6_EXIT_ISOLATION_REPORT.md"
TRADES_NAME   = "PHASE6_EXIT_ISOLATION_TRADES.csv"


# ── data utils ────────────────────────────────────────────────────────────────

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


# ── metrics ───────────────────────────────────────────────────────────────────

def _metrics(trades: list) -> dict:
    if not trades:
        return {
            "trade_count": 0, "win_rate": 0.0, "profit_factor": 0.0,
            "expectancy": 0.0, "net_pnl": 0.0, "max_drawdown": 0.0,
            "avg_hold_days": 0.0,
        }
    pnls    = [float(t["net_pnl"]) for t in trades]
    winners = [p for p in pnls if p > 0]
    losers  = [p for p in pnls if p <= 0]
    net_pnl = sum(pnls)
    tc      = len(trades)
    gross_w = sum(winners) if winners else 0.0
    gross_l = abs(sum(losers)) if losers else 0.0
    pf      = (gross_w / gross_l) if gross_l > 0 else float("inf")
    wr      = len(winners) / tc * 100.0 if tc else 0.0
    exp     = net_pnl / tc if tc else 0.0
    equity  = np.cumsum(pnls)
    max_dd  = float(np.min(equity - np.maximum.accumulate(equity))) if len(equity) else 0.0
    avg_h   = float(np.mean([t["holding_days"] for t in trades])) if trades else 0.0
    return {
        "trade_count":   tc,
        "win_rate":      round(wr, 1),
        "profit_factor": round(pf, 2) if not np.isinf(pf) else float("inf"),
        "expectancy":    round(exp, 2),
        "net_pnl":       round(net_pnl, 2),
        "max_drawdown":  round(max_dd, 2),
        "avg_hold_days": round(avg_h, 1),
    }


# ── score walk-forward ────────────────────────────────────────────────────────

def _compute_oos_scores(
    df_full: pd.DataFrame, oos_start: date, oos_end: date
) -> pd.DataFrame:
    """Walk-forward scoring: score at bar i uses only data[:i+1]."""
    all_dates = [pd.Timestamp(idx).date() for idx in df_full.index]
    scores_out: list = []
    stops_out:  list = []
    tgts_out:   list = []

    for i, d in enumerate(all_dates):
        if d < oos_start or d > oos_end:
            continue
        if i < MIN_BARS:
            scores_out.append(None)
            stops_out.append(None)
            tgts_out.append(None)
            continue
        result = score_single(df_full.iloc[: i + 1])
        if result is not None:
            s, _, levels, _ = result
            scores_out.append(float(s))
            stops_out.append(levels["stop"])
            tgts_out.append(levels["target_1"])
        else:
            scores_out.append(None)
            stops_out.append(None)
            tgts_out.append(None)

    oos_mask = [d >= oos_start and d <= oos_end for d in all_dates]
    oos_df = df_full.loc[oos_mask].copy()
    oos_df["our_score"]   = scores_out
    oos_df["our_stop"]    = stops_out
    oos_df["our_target1"] = tgts_out
    return oos_df


def _add_vivek_signals(oos_df: pd.DataFrame, df_full: pd.DataFrame) -> pd.DataFrame:
    """Add VEQ_Signal column from generate_vivek_signals on the full history."""
    try:
        veq = generate_vivek_signals(df_full.copy())
        veq.index = pd.to_datetime(veq.index)
        oos_df = oos_df.copy()
        oos_df.index = pd.to_datetime(oos_df.index)
        oos_df["VEQ_Signal"] = veq.loc[
            veq.index.isin(oos_df.index), "VEQ_Signal"
        ].reindex(oos_df.index)
    except Exception:
        oos_df["VEQ_Signal"] = None
    return oos_df


# ── simulation: Variant A — OUR EDGE entry + OUR EXIT ─────────────────────────

def _sim_variant_a(oos_df: pd.DataFrame) -> List[dict]:
    scores  = oos_df["our_score"].values
    stops   = oos_df["our_stop"].values
    targets = oos_df["our_target1"].values
    opens   = oos_df["Open"].values
    highs   = oos_df["High"].values
    lows    = oos_df["Low"].values
    closes  = oos_df["Close"].values
    dates   = [pd.Timestamp(idx).date() for idx in oos_df.index]
    n       = len(oos_df)

    trades: List[dict] = []
    in_trade = False
    ep = sh = 0
    ed = stop_lvl = tgt_lvl = None
    prev_score = None

    for i in range(n):
        curr = scores[i]
        if not in_trade:
            buy = (
                curr is not None
                and curr >= MIN_SCORE
                and prev_score is not None
                and prev_score < MIN_SCORE
            )
            if buy and i + 1 < n and stops[i] is not None:
                raw_e = opens[i + 1]
                ep2   = raw_e * (1 + SLIPPAGE_PCT)
                sh2   = int(POSITION_SIZE / ep2)
                if sh2 >= 1:
                    ep, sh, ed = ep2, sh2, dates[i + 1]
                    stop_lvl, tgt_lvl = stops[i], targets[i]
                    in_trade = True
        else:
            is_last = i == n - 1
            xp = xr = None
            if lows[i] <= stop_lvl:
                xp = max(stop_lvl * (1 - SLIPPAGE_PCT), opens[i] * (1 - SLIPPAGE_PCT))
                xr = "STOP"
            elif highs[i] >= tgt_lvl:
                xp = tgt_lvl * (1 - SLIPPAGE_PCT)
                xr = "TARGET1"
            elif is_last:
                xp = closes[i] * (1 - SLIPPAGE_PCT)
                xr = "FORCE_CLOSE"
            if xp is not None:
                xd  = dates[i]
                gp  = (xp - ep) * sh
                np_ = gp - 2 * TXN_COST
                trades.append({
                    "entry_date": ed, "exit_date": xd,
                    "entry_price": round(ep, 2), "exit_price": round(xp, 2),
                    "shares": sh, "gross_pnl": round(gp, 2), "net_pnl": round(np_, 2),
                    "holding_days": (xd - ed).days, "win": np_ > 0,
                    "exit_reason": xr,
                })
                in_trade = False
                ep = sh = 0; ed = stop_lvl = tgt_lvl = None
        prev_score = curr

    return trades


# ── simulation: Variant B — OUR EDGE entry + VIVEK EXIT ──────────────────────

def _sim_variant_b(oos_df: pd.DataFrame) -> List[dict]:
    scores   = oos_df["our_score"].values
    veq_sigs = oos_df.get("VEQ_Signal", pd.Series([None] * len(oos_df))).values
    opens    = oos_df["Open"].values
    closes   = oos_df["Close"].values
    dates    = [pd.Timestamp(idx).date() for idx in oos_df.index]
    n        = len(oos_df)

    trades: List[dict] = []
    in_trade = False
    ep = sh = 0
    ed = None
    prev_score = None

    for i in range(n):
        curr = scores[i]
        if not in_trade:
            buy = (
                curr is not None
                and curr >= MIN_SCORE
                and prev_score is not None
                and prev_score < MIN_SCORE
            )
            if buy and i + 1 < n:
                raw_e = opens[i + 1]
                ep2   = raw_e * (1 + SLIPPAGE_PCT)
                sh2   = int(POSITION_SIZE / ep2)
                if sh2 >= 1:
                    ep, sh, ed = ep2, sh2, dates[i + 1]
                    in_trade = True
        else:
            is_last = i == n - 1
            sig     = veq_sigs[i]
            is_exit = sig in (SIG_SELL, SIG_CLOSE)
            xp = xr = None
            if is_exit and i + 1 < n:
                xp = opens[i + 1] * (1 - SLIPPAGE_PCT)
                xr = f"VEQ_{sig}"
            elif is_exit or is_last:
                xp = closes[i] * (1 - SLIPPAGE_PCT)
                xr = f"VEQ_{sig}" if is_exit else "FORCE_CLOSE"
            if xp is not None:
                xd  = dates[i] if (is_exit and i + 1 >= n) or is_last else dates[i + 1] if is_exit else dates[i]
                # Normalise exit date
                xd  = dates[i + 1] if (is_exit and i + 1 < n) else dates[i]
                gp  = (xp - ep) * sh
                np_ = gp - 2 * TXN_COST
                trades.append({
                    "entry_date": ed, "exit_date": xd,
                    "entry_price": round(ep, 2), "exit_price": round(xp, 2),
                    "shares": sh, "gross_pnl": round(gp, 2), "net_pnl": round(np_, 2),
                    "holding_days": max((xd - ed).days, 0), "win": np_ > 0,
                    "exit_reason": xr,
                })
                in_trade = False
                ep = sh = 0; ed = None
        prev_score = curr

    return trades


# ── simulation: Variant C — VIVEK V1 reference ───────────────────────────────

def _sim_variant_c(oos_df: pd.DataFrame) -> List[dict]:
    """VIVEK plain BUY entry (VEQ_Signal == SIG_BUY), VEQ Sell/Close exit."""
    veq_sigs = oos_df.get("VEQ_Signal", pd.Series([None] * len(oos_df))).values
    opens    = oos_df["Open"].values
    closes   = oos_df["Close"].values
    dates    = [pd.Timestamp(idx).date() for idx in oos_df.index]
    n        = len(oos_df)

    trades: List[dict] = []
    in_trade = False
    ep = sh = 0
    ed = None

    for i in range(n):
        sig = veq_sigs[i]
        if not in_trade:
            if sig == SIG_BUY and i + 1 < n:
                raw_e = opens[i + 1]
                ep2   = raw_e * (1 + SLIPPAGE_PCT)
                sh2   = int(POSITION_SIZE / ep2)
                if sh2 >= 1:
                    ep, sh, ed = ep2, sh2, dates[i + 1]
                    in_trade = True
        else:
            is_last = i == n - 1
            is_exit = sig in (SIG_SELL, SIG_CLOSE)
            xp = xr = None
            if is_exit and i + 1 < n:
                xp = opens[i + 1] * (1 - SLIPPAGE_PCT)
                xr = f"VEQ_{sig}"
            elif is_exit or is_last:
                xp = closes[i] * (1 - SLIPPAGE_PCT)
                xr = f"VEQ_{sig}" if is_exit else "FORCE_CLOSE"
            if xp is not None:
                xd  = dates[i + 1] if (is_exit and i + 1 < n) else dates[i]
                gp  = (xp - ep) * sh
                np_ = gp - 2 * TXN_COST
                trades.append({
                    "entry_date": ed, "exit_date": xd,
                    "entry_price": round(ep, 2), "exit_price": round(xp, 2),
                    "shares": sh, "gross_pnl": round(gp, 2), "net_pnl": round(np_, 2),
                    "holding_days": max((xd - ed).days, 0), "win": np_ > 0,
                    "exit_reason": xr,
                })
                in_trade = False
                ep = sh = 0; ed = None

    return trades


# ── per-symbol runner ─────────────────────────────────────────────────────────

def run_comparison(
    symbols: List[str], oos_start: date, oos_end: date
) -> dict:
    a_trades: List[dict] = []
    b_trades: List[dict] = []
    c_trades: List[dict] = []
    tested:  List[str]   = []
    skipped: List[dict]  = []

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
            print("skip (insufficient)")
            continue

        try:
            oos_df = _compute_oos_scores(df, oos_start, oos_end)
        except Exception as exc:
            skipped.append({"symbol": sym, "reason": f"score_error: {exc}"})
            print(f"skip (score error: {exc})")
            continue

        if oos_df.empty:
            skipped.append({"symbol": sym, "reason": "empty_oos"})
            print("skip (empty OOS)")
            continue

        oos_df = _add_vivek_signals(oos_df, df)

        sa = _sim_variant_a(oos_df)
        sb = _sim_variant_b(oos_df)
        sc = _sim_variant_c(oos_df)

        for t in sa:
            t["symbol"] = sym; t["variant"] = "A_EDGE_OUR_EXIT"
        for t in sb:
            t["symbol"] = sym; t["variant"] = "B_EDGE_VEQ_EXIT"
        for t in sc:
            t["symbol"] = sym; t["variant"] = "C_VIVEK_V1"

        a_trades.extend(sa)
        b_trades.extend(sb)
        c_trades.extend(sc)
        tested.append(sym)
        print(f"A={len(sa)} B={len(sb)} C={len(sc)}")

    ma = _metrics(a_trades)
    mb = _metrics(b_trades)
    mc = _metrics(c_trades)

    decision = _decide(ma, mb, mc)

    return {
        "run_timestamp_ist": datetime.now(ZoneInfo("Asia/Kolkata")).strftime(
            "%Y-%m-%d %H:%M IST"
        ),
        "oos_start":    oos_start,
        "oos_end":      oos_end,
        "symbols_tested": len(tested),
        "tested":         tested,
        "skipped":        skipped,
        "a_trades":       a_trades,
        "b_trades":       b_trades,
        "c_trades":       c_trades,
        "metrics_a":      ma,
        "metrics_b":      mb,
        "metrics_c":      mc,
        "decision":       decision,
    }


# ── decision rule ─────────────────────────────────────────────────────────────

def _pf_safe(m: dict) -> float:
    pf = m["profit_factor"]
    return 999.0 if np.isinf(pf) else float(pf)


def _decide(ma: dict, mb: dict, mc: dict) -> str:
    counts = {"A": ma["trade_count"], "B": mb["trade_count"], "C": mc["trade_count"]}
    viable = {k: v for k, v in counts.items() if v >= 5}
    if not viable:
        return "INCONCLUSIVE (insufficient trades)"

    scores = {
        "A": (_pf_safe(ma), ma["net_pnl"]) if "A" in viable else (0, 0),
        "B": (_pf_safe(mb), mb["net_pnl"]) if "B" in viable else (0, 0),
        "C": (_pf_safe(mc), mc["net_pnl"]) if "C" in viable else (0, 0),
    }
    # Primary: highest PF among viable with positive net_pnl
    positive = {k: v for k, v in scores.items() if v[1] > 0 and k in viable}
    if not positive:
        return "INCONCLUSIVE (no variant positive)"

    winner = max(positive, key=lambda k: positive[k][0])
    labels = {
        "A": "VARIANT A WINS (OUR EDGE + OUR EXIT)",
        "B": "VARIANT B WINS (OUR EDGE + VIVEK EXIT)",
        "C": "VARIANT C WINS (VIVEK V1 REFERENCE)",
    }
    return labels[winner]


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

    ma, mb, mc = results["metrics_a"], results["metrics_b"], results["metrics_c"]
    decision   = results["decision"]

    rows_a = dict(_metric_rows(ma))
    rows_b = dict(_metric_rows(mb))
    rows_c = dict(_metric_rows(mc))
    keys   = [k for k, _ in _metric_rows(ma)]

    table_lines = [
        "| Metric | A: EDGE+OUR | B: EDGE+VEQ | C: VIVEK V1 |",
        "|---|---:|---:|---:|",
    ]
    for k in keys:
        table_lines.append(f"| {k} | {rows_a[k]} | {rows_b[k]} | {rows_c[k]} |")

    report = "\n".join([
        "# Phase 6 — Exit Isolation Comparison",
        f"Run date: {results['run_timestamp_ist']}",
        f"OOS period: {results['oos_start'].isoformat()} → {results['oos_end'].isoformat()}",
        f"Symbols tested: {results['symbols_tested']}",
        "",
        "## Variants",
        "- **A**: OUR EDGE entry (score cross-up >= 40) + OUR EXIT (stop / target_1 / force-close)",
        "- **B**: OUR EDGE entry (same) + VIVEK EXIT (VEQ_Sell / VEQ_Close / force-close)",
        "- **C**: VIVEK V1 reference (VEQ_BUY entry + VEQ_Sell / VEQ_Close exit)",
        "",
        "## Results Summary",
        "",
        "\n".join(table_lines),
        "",
        "## Decision",
        "",
        decision,
        "",
        "## What This Means",
        "Variant A vs B isolates whether VIVEK's exit signals improve returns over a simple",
        "stop/target approach on the same OUR EDGE entries.",
        "Variant C is a reference: VIVEK plain BUY (not CONFIRMED_BUY) with VIVEK exits.",
        "",
        "## Skipped Symbols",
        f"{len(results['skipped'])} symbols skipped.",
        "",
    ])

    (out / REPORT_NAME).write_text(report, encoding="utf-8")
    print(f"Report written: {out / REPORT_NAME}")

    cols = [
        "variant", "symbol", "entry_date", "exit_date",
        "entry_price", "exit_price", "shares", "gross_pnl", "net_pnl",
        "holding_days", "win", "exit_reason",
    ]
    all_trades = results["a_trades"] + results["b_trades"] + results["c_trades"]
    with (out / TRADES_NAME).open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for t in all_trades:
            row = {k: t.get(k) for k in cols}
            row["entry_date"] = _to_date(t["entry_date"]).isoformat()
            row["exit_date"]  = _to_date(t["exit_date"]).isoformat()
            w.writerow(row)
    print(f"Trades written: {out / TRADES_NAME}")


# ── main ──────────────────────────────────────────────────────────────────────

def main() -> dict:
    symbols = WATCHLIST[:20]
    print(f"Phase 6 — Exit Isolation Comparison")
    print(f"OOS: {OOS_START} → {OOS_END}  |  Symbols: {len(symbols)}")
    print()

    results = run_comparison(symbols, OOS_START, OOS_END)

    print()
    ma, mb, mc = results["metrics_a"], results["metrics_b"], results["metrics_c"]
    print(f"{'Metric':<16} {'A:EDGE+OUR':>14} {'B:EDGE+VEQ':>14} {'C:VIVEK V1':>14}")
    print(f"{'-'*16} {'-'*14} {'-'*14} {'-'*14}")
    for k, va in _metric_rows(ma):
        vb = dict(_metric_rows(mb))[k]
        vc = dict(_metric_rows(mc))[k]
        print(f"{k:<16} {va:>14} {vb:>14} {vc:>14}")

    print(f"\nDecision: {results['decision']}")
    write_reports(results)
    return results


if __name__ == "__main__":
    main()
