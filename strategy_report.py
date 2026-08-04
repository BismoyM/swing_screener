# ─────────────────────────────────────────────────────────────
# strategy_report.py — Auto strategy performance report
#
# Architecture tier: ANALYTICS (reads DB, no Streamlit)
#
# Generates:
#   - Strategy version metadata
#   - Replay results (win rate, EV, profit factor, drawdown)
#   - Average hold period
#   - Sector distribution of signals
#   - Top 10 winners and failures
#
# Usage:
#   python3 strategy_report.py              # last 30 days, print
#   python3 strategy_report.py --days 90    # last 90 days
#   python3 strategy_report.py --json       # JSON output
#   from strategy_report import generate_strategy_report
# ─────────────────────────────────────────────────────────────
from __future__ import annotations

import argparse
import datetime
import json
import os
import sys

__all__ = ["generate_strategy_report"]

# ── Version constants (mirrors snapshot.py) ───────────────────────────────────
INDICATOR_VERSION = "v3"
SCORE_VERSION     = "v5"
STRATEGY_VERSION  = "v5.4"


def generate_strategy_report(days: int = 30, min_score: int = 65) -> dict:
    """
    Generate a complete strategy performance report.

    Args:
        days:      look-back window in calendar days
        min_score: minimum score threshold (mirrors live screener)

    Returns:
        dict with keys: meta, replay, sector_distribution,
                        top_winners, top_failures, exit_breakdown,
                        drawdown, generated_at
    """
    from replay import run_replay, MIN_SCORE_DEFAULT

    date_from = datetime.date.today() - datetime.timedelta(days=days)
    date_to   = datetime.date.today()

    result = run_replay(days, min_score=min_score)
    trades = result.trades

    # ── Expected Value ────────────────────────────────────────────────────────
    # EV = (win_rate × avg_win) + (loss_rate × avg_loss)
    wr   = result.win_rate / 100
    lr   = result.losses / result.total if result.total else 0
    ev   = round(wr * result.avg_win_pct + lr * result.avg_loss_pct, 2) if result.total else 0

    # ── Profit Factor ────────────────────────────────────────────────────────
    # PF = total gross profit / total gross loss
    gross_profit = sum(t["pnl_pct"] for t in trades if t.get("pnl_pct", 0) > 0)
    gross_loss   = abs(sum(t["pnl_pct"] for t in trades if t.get("pnl_pct", 0) < 0))
    profit_factor = round(gross_profit / gross_loss, 2) if gross_loss > 0 else float("inf")

    # ── Drawdown (simulated equity curve assuming equal-weight trades) ────────
    # Running sum of pnl_pct, find max peak-to-trough
    equity     = 0.0
    peak       = 0.0
    max_dd     = 0.0
    for t in trades:
        pnl = t.get("pnl_pct", 0) or 0
        equity += pnl
        if equity > peak:
            peak = equity
        dd = peak - equity
        if dd > max_dd:
            max_dd = dd
    max_drawdown = round(-max_dd, 2)

    # ── Average hold period ───────────────────────────────────────────────────
    bars = [t.get("bars_held", 0) for t in trades if t.get("bars_held")]
    avg_hold = round(sum(bars) / len(bars), 1) if bars else 0

    # ── Sector distribution ───────────────────────────────────────────────────
    sector_counts: dict[str, int] = {}
    for t in trades:
        s = t.get("sector") or "Unknown"
        sector_counts[s] = sector_counts.get(s, 0) + 1
    sector_dist = dict(sorted(sector_counts.items(), key=lambda x: -x[1])[:10])

    # ── Top winners / failures ────────────────────────────────────────────────
    settled = [t for t in trades if t.get("pnl_pct") is not None and t.get("exit_reason") != "NO_DATA"]
    top_winners  = sorted(settled, key=lambda x: x.get("pnl_pct", 0), reverse=True)[:10]
    top_failures = sorted(settled, key=lambda x: x.get("pnl_pct", 0))[:10]

    def _fmt_trade(t: dict) -> dict:
        return {
            "symbol":      t.get("symbol"),
            "signal_date": t.get("signal_date"),
            "exit_date":   t.get("exit_date"),
            "pnl_pct":     t.get("pnl_pct"),
            "exit_reason": t.get("exit_reason"),
            "bars_held":   t.get("bars_held"),
            "r_multiple":  t.get("r_multiple"),
            "sector":      t.get("sector"),
            "score":       t.get("score"),
        }

    return {
        "meta": {
            "strategy_version":  STRATEGY_VERSION,
            "indicator_version": INDICATOR_VERSION,
            "score_version":     SCORE_VERSION,
            "lookback_days":     days,
            "min_score":         min_score,
            "date_from":         date_from.isoformat(),
            "date_to":           date_to.isoformat(),
        },
        "replay": {
            "total_signals":  result.total,
            "settled_trades": len(settled),
            "wins":           result.wins,
            "losses":         result.losses,
            "break_even":     result.break_even,
            "pending":        result.pending,
            "win_rate_pct":   result.win_rate,
            "avg_pnl_pct":    result.avg_pnl_pct,
            "avg_win_pct":    result.avg_win_pct,
            "avg_loss_pct":   result.avg_loss_pct,
            "avg_r_multiple": result.avg_r,
            "expected_value": ev,
            "profit_factor":  profit_factor,
            "max_drawdown_pct": max_drawdown,
            "avg_hold_bars":  avg_hold,
        },
        "exit_breakdown":    result.exit_breakdown,
        "sector_distribution": sector_dist,
        "top_winners":  [_fmt_trade(t) for t in top_winners],
        "top_failures": [_fmt_trade(t) for t in top_failures],
        "generated_at": datetime.datetime.now().isoformat(),
    }


def _print_report(r: dict) -> None:
    m  = r["meta"]
    rp = r["replay"]

    print(f"\n{'='*60}")
    print(f"  STRATEGY PERFORMANCE REPORT")
    print(f"  Strategy {m['strategy_version']} | Indicators {m['indicator_version']} | Score {m['score_version']}")
    print(f"  Period: {m['date_from']} → {m['date_to']}  ({m['lookback_days']}d, min_score≥{m['min_score']})")
    print(f"{'='*60}")

    print(f"\n  REPLAY RESULTS  ({rp['total_signals']} signals, {rp['settled_trades']} settled)")
    print(f"  {'Win rate':<22}: {rp['win_rate_pct']}%  ({rp['wins']}W / {rp['losses']}L / {rp['break_even']}BE / {rp['pending']} pending)")
    print(f"  {'Avg P&L':<22}: {rp['avg_pnl_pct']:+.2f}%")
    print(f"  {'Avg win':<22}: {rp['avg_win_pct']:+.2f}%")
    print(f"  {'Avg loss':<22}: {rp['avg_loss_pct']:+.2f}%")
    print(f"  {'Avg R':<22}: {rp['avg_r_multiple']:.2f}R")
    print(f"  {'Expected Value':<22}: {rp['expected_value']:+.2f}%  per trade")
    pf = rp['profit_factor']
    pf_str = f"{pf:.2f}" if pf != float('inf') else "∞ (no losses)"
    print(f"  {'Profit Factor':<22}: {pf_str}")
    print(f"  {'Max Drawdown':<22}: {rp['max_drawdown_pct']:.2f}%  (simulated equal-weight)")
    print(f"  {'Avg Hold':<22}: {rp['avg_hold_bars']:.1f} bars")

    print(f"\n  EXIT BREAKDOWN")
    total = rp['total_signals']
    for reason, count in r["exit_breakdown"].items():
        pct = round(count / total * 100) if total else 0
        bar = "█" * (pct // 5)
        print(f"  {reason:<16} {count:4}  ({pct:3}%) {bar}")

    print(f"\n  SECTOR DISTRIBUTION  (top 10 by signal count)")
    for sector, count in r["sector_distribution"].items():
        pct = round(count / total * 100) if total else 0
        print(f"  {sector:<25} {count:4}  ({pct}%)")

    print(f"\n  TOP 10 WINNERS")
    for t in r["top_winners"]:
        print(f"  {t['symbol']:<12} {t['signal_date']}→{t['exit_date'] or '?':<10}  "
              f"{t['pnl_pct']:+6.2f}%  {t['exit_reason']:<12} {t['bars_held']}d  "
              f"score={t['score']:.0f}")

    print(f"\n  TOP 10 FAILURES")
    for t in r["top_failures"]:
        print(f"  {t['symbol']:<12} {t['signal_date']}→{t['exit_date'] or '?':<10}  "
              f"{t['pnl_pct']:+6.2f}%  {t['exit_reason']:<12} {t['bars_held']}d  "
              f"score={t['score']:.0f}")

    print(f"\n  Generated: {r['generated_at']}")
    print()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Strategy performance report")
    parser.add_argument("--days",      type=int, default=30)
    parser.add_argument("--min-score", type=int, default=65)
    parser.add_argument("--json",      action="store_true")
    args = parser.parse_args()

    report = generate_strategy_report(args.days, args.min_score)
    if args.json:
        print(json.dumps(report, indent=2, default=str))
    else:
        _print_report(report)
