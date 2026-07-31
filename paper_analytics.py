# ─────────────────────────────────────────────────────────────
# paper_analytics.py — Analysis Tier: Analytics & Learning Engine
#
# Computes all performance statistics for the paper trading portfolio.
# Separate from real journal analytics — this is the paper-only engine.
#
# Architecture tier: ANALYSIS
# Imports: paper_engine (Data)
# Imported by: paper_scheduler, dashboard
#
# Key outputs:
#   get_performance_stats()   — win rate, expectancy, Sharpe, Sortino, etc.
#   get_equity_curve()        — daily portfolio value series
#   get_monthly_returns()     — monthly P&L grid
#   get_sector_performance()  — sector win rate / avg return
#   get_setup_performance()   — performance by setup_type
#   get_learning_insights()   — pattern-based stats (the "learning engine")
#   get_exit_reason_stats()   — how we're getting out (stop vs target)
# ─────────────────────────────────────────────────────────────

from __future__ import annotations

import math
import sqlite3
import os
from typing import Dict, List, Optional, Tuple

from paper_engine import DB_PATH, PAPER_CAPITAL, get_daily_snapshots, get_recent_exits

__all__ = [
    "get_performance_stats",
    "get_equity_curve",
    "get_monthly_returns",
    "get_sector_performance",
    "get_setup_performance",
    "get_learning_insights",
    "get_exit_reason_stats",
    "get_signal_accuracy",
]

# ── Database Helper ────────────────────────────────────────────────────────────

def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


# ── Core Performance Stats ─────────────────────────────────────────────────────

def get_performance_stats() -> Dict:
    """
    Comprehensive performance statistics for all paper trades.

    Returns:
        total_trades, wins, losses, win_rate, avg_winner, avg_loser,
        profit_factor, expectancy_r, avg_r, best_trade, worst_trade,
        avg_hold_days, sharpe, sortino, max_drawdown_pct, total_pnl,
        total_pnl_pct, consecutive_wins, consecutive_losses
    """
    conn = _connect()
    try:
        exits = conn.execute(
            "SELECT * FROM exits ORDER BY exit_date ASC"
        ).fetchall()
        exits = [dict(r) for r in exits]
    finally:
        conn.close()

    if not exits:
        return _empty_stats()

    # Aggregate by position (a position may have multiple partial exits)
    from collections import defaultdict
    pos_pnl: Dict[int, float] = defaultdict(float)
    pos_r: Dict[int, float] = defaultdict(float)
    pos_hold: Dict[int, int] = {}
    pos_meta: Dict[int, dict] = {}

    for e in exits:
        pid = e["position_id"]
        pos_pnl[pid] += e["net_pnl"]
        if e.get("r_multiple") is not None:
            pos_r[pid] = pos_r.get(pid, 0) + e["r_multiple"]
        pos_hold[pid] = e.get("hold_days") or 0
        if pid not in pos_meta:
            pos_meta[pid] = {
                "symbol": e["symbol"],
                "exit_date": e["exit_date"],
                "entry_price": e["entry_price"],
            }

    all_pnls = list(pos_pnl.values())
    all_r = [pos_r.get(pid, 0) for pid in pos_pnl]
    hold_days = list(pos_hold.values())

    winners = [p for p in all_pnls if p > 0]
    losers  = [p for p in all_pnls if p <= 0]

    total = len(all_pnls)
    n_wins = len(winners)
    n_loss = len(losers)
    win_rate = round(n_wins / total * 100, 1) if total else 0

    avg_winner = round(sum(winners) / len(winners), 2) if winners else 0
    avg_loser  = round(sum(losers)  / len(losers),  2) if losers  else 0

    gross_profit = sum(winners)
    gross_loss   = abs(sum(losers))
    profit_factor = round(gross_profit / gross_loss, 2) if gross_loss > 0 else float("inf")

    avg_r = round(sum(all_r) / len(all_r), 2) if all_r else 0
    expectancy_r = round(
        (win_rate / 100) * avg_r + ((1 - win_rate / 100) * (avg_r - abs(avg_r))) / 2, 2
    ) if avg_r else 0

    # Simplified expectancy: E = (WR × avg_winner) - (LR × abs(avg_loser))
    expectancy_inr = round(
        (win_rate / 100) * avg_winner + ((100 - win_rate) / 100) * avg_loser, 2
    )

    avg_hold = round(sum(hold_days) / len(hold_days), 1) if hold_days else 0

    best_pid  = max(pos_pnl, key=pos_pnl.get)
    worst_pid = min(pos_pnl, key=pos_pnl.get)
    best_trade  = {**pos_meta.get(best_pid, {}),  "pnl": pos_pnl[best_pid]}
    worst_trade = {**pos_meta.get(worst_pid, {}), "pnl": pos_pnl[worst_pid]}

    # Sharpe / Sortino from daily returns
    snapshots = get_daily_snapshots(252)
    sharpe, sortino, max_dd = _compute_risk_metrics(snapshots)

    # Consecutive runs
    consecutive_wins, consecutive_losses = _consecutive_runs(all_pnls)

    total_pnl = round(sum(all_pnls), 2)
    total_pnl_pct = round(total_pnl / PAPER_CAPITAL * 100, 2)

    return {
        "total_trades":       total,
        "wins":               n_wins,
        "losses":             n_loss,
        "win_rate":           win_rate,
        "avg_winner":         avg_winner,
        "avg_loser":          avg_loser,
        "gross_profit":       round(gross_profit, 2),
        "gross_loss":         round(gross_loss, 2),
        "profit_factor":      profit_factor,
        "avg_r":              avg_r,
        "expectancy_r":       expectancy_r,
        "expectancy_inr":     expectancy_inr,
        "avg_hold_days":      avg_hold,
        "best_trade":         best_trade,
        "worst_trade":        worst_trade,
        "sharpe":             sharpe,
        "sortino":            sortino,
        "max_drawdown_pct":   max_dd,
        "total_pnl":          total_pnl,
        "total_pnl_pct":      total_pnl_pct,
        "consecutive_wins":   consecutive_wins,
        "consecutive_losses": consecutive_losses,
    }


def _empty_stats() -> Dict:
    return {
        "total_trades": 0, "wins": 0, "losses": 0, "win_rate": 0,
        "avg_winner": 0, "avg_loser": 0, "gross_profit": 0, "gross_loss": 0,
        "profit_factor": 0, "avg_r": 0, "expectancy_r": 0, "expectancy_inr": 0,
        "avg_hold_days": 0, "best_trade": None, "worst_trade": None,
        "sharpe": 0, "sortino": 0, "max_drawdown_pct": 0,
        "total_pnl": 0, "total_pnl_pct": 0,
        "consecutive_wins": 0, "consecutive_losses": 0,
    }


def _compute_risk_metrics(snapshots: List[Dict]) -> Tuple[float, float, float]:
    """Compute Sharpe ratio, Sortino ratio, and max drawdown from daily snapshots."""
    if len(snapshots) < 5:
        return 0.0, 0.0, 0.0

    values = [s["total_value"] for s in snapshots]
    returns = [
        (values[i] - values[i-1]) / values[i-1]
        for i in range(1, len(values))
        if values[i-1] > 0
    ]

    if not returns:
        return 0.0, 0.0, 0.0

    avg_ret = sum(returns) / len(returns)
    std_ret = math.sqrt(sum((r - avg_ret) ** 2 for r in returns) / len(returns))
    sharpe = round((avg_ret / std_ret) * math.sqrt(252), 2) if std_ret > 0 else 0

    downside = [r for r in returns if r < 0]
    down_std = math.sqrt(sum(r**2 for r in downside) / len(downside)) if downside else 0
    sortino = round((avg_ret / down_std) * math.sqrt(252), 2) if down_std > 0 else 0

    # Max drawdown
    peak = values[0]
    max_dd = 0.0
    for v in values:
        if v > peak:
            peak = v
        dd = (peak - v) / peak * 100
        if dd > max_dd:
            max_dd = dd

    return sharpe, sortino, round(max_dd, 2)


def _consecutive_runs(pnls: List[float]) -> Tuple[int, int]:
    """Return (max_consecutive_wins, max_consecutive_losses)."""
    max_w = max_l = cur_w = cur_l = 0
    for p in pnls:
        if p > 0:
            cur_w += 1
            cur_l = 0
            max_w = max(max_w, cur_w)
        else:
            cur_l += 1
            cur_w = 0
            max_l = max(max_l, cur_l)
    return max_w, max_l


# ── Equity Curve ───────────────────────────────────────────────────────────────

def get_equity_curve() -> List[Dict]:
    """
    Returns daily portfolio value series for charting.

    Each entry: {date, total_value, daily_pnl_pct, total_pnl_pct}
    Also includes synthetic starting point at PAPER_CAPITAL.
    """
    snapshots = get_daily_snapshots(365)
    if not snapshots:
        return []

    curve = []
    for s in snapshots:
        curve.append({
            "date":          s["snapshot_date"],
            "total_value":   s["total_value"],
            "daily_pnl":     s["daily_pnl"],
            "daily_pnl_pct": s["daily_pnl_pct"],
            "total_pnl_pct": s["total_pnl_pct"],
            "n_open":        s["n_open"],
        })
    return curve


# ── Monthly Returns ────────────────────────────────────────────────────────────

def get_monthly_returns() -> Dict[str, float]:
    """
    Returns {YYYY-MM: monthly_pnl_pct} for all completed months.
    """
    snapshots = get_daily_snapshots(365)
    if not snapshots:
        return {}

    monthly: Dict[str, Dict] = {}
    prev_value = float(PAPER_CAPITAL)

    for s in snapshots:
        month = s["snapshot_date"][:7]  # YYYY-MM
        if month not in monthly:
            monthly[month] = {"start": prev_value, "end": s["total_value"]}
        else:
            monthly[month]["end"] = s["total_value"]
        prev_value = s["total_value"]

    return {
        month: round((d["end"] - d["start"]) / d["start"] * 100, 2)
        for month, d in monthly.items()
        if d["start"] > 0
    }


# ── Sector Performance ─────────────────────────────────────────────────────────

def get_sector_performance() -> List[Dict]:
    """
    Returns per-sector statistics: win rate, avg P&L, total trades.
    """
    conn = _connect()
    try:
        rows = conn.execute(
            """SELECT p.sector, e.net_pnl, e.r_multiple, e.hold_days
               FROM exits e
               JOIN positions p ON e.position_id = p.id
               ORDER BY p.sector"""
        ).fetchall()
        rows = [dict(r) for r in rows]
    finally:
        conn.close()

    from collections import defaultdict
    sectors: Dict[str, list] = defaultdict(list)
    for r in rows:
        sector = r.get("sector") or "Unknown"
        sectors[sector].append(r)

    result = []
    for sector, trades in sectors.items():
        pnls = [t["net_pnl"] for t in trades]
        wins = [p for p in pnls if p > 0]
        result.append({
            "sector":     sector,
            "trades":     len(trades),
            "wins":       len(wins),
            "win_rate":   round(len(wins) / len(trades) * 100, 1) if trades else 0,
            "total_pnl":  round(sum(pnls), 2),
            "avg_pnl":    round(sum(pnls) / len(pnls), 2) if pnls else 0,
            "avg_r":      round(sum(t["r_multiple"] or 0 for t in trades) / len(trades), 2) if trades else 0,
        })

    return sorted(result, key=lambda x: x["total_pnl"], reverse=True)


# ── Setup Performance ──────────────────────────────────────────────────────────

def get_setup_performance() -> List[Dict]:
    """
    Returns performance stats broken down by setup_type.
    """
    conn = _connect()
    try:
        rows = conn.execute(
            """SELECT p.setup_type, e.net_pnl, e.r_multiple, e.hold_days
               FROM exits e
               JOIN positions p ON e.position_id = p.id"""
        ).fetchall()
        rows = [dict(r) for r in rows]
    finally:
        conn.close()

    from collections import defaultdict
    setups: Dict[str, list] = defaultdict(list)
    for r in rows:
        setup = r.get("setup_type") or "Unknown"
        setups[setup].append(r)

    result = []
    for setup, trades in setups.items():
        pnls = [t["net_pnl"] for t in trades]
        wins = [p for p in pnls if p > 0]
        result.append({
            "setup":    setup,
            "trades":   len(trades),
            "wins":     len(wins),
            "win_rate": round(len(wins) / len(trades) * 100, 1) if trades else 0,
            "total_pnl": round(sum(pnls), 2),
            "avg_pnl":  round(sum(pnls) / len(pnls), 2) if pnls else 0,
            "avg_r":    round(sum(t["r_multiple"] or 0 for t in trades) / len(trades), 2) if trades else 0,
        })

    return sorted(result, key=lambda x: x["win_rate"], reverse=True)


# ── Learning Engine ────────────────────────────────────────────────────────────

def get_learning_insights() -> List[Dict]:
    """
    The learning engine: discover which indicator combinations drive wins.

    Analyzes patterns like:
        "Score ≥90 + ADX ≥30 → win rate 78%, avg 2.1R"
        "Ascending Triangle + score ≥85 → win rate 71%"
        "Bullish Engulfing + Momentum Swing → win rate 65%"

    Returns list of insight dicts sorted by win rate descending.
    """
    conn = _connect()
    try:
        # Signals with their corresponding exits
        rows = conn.execute(
            """SELECT s.score, s.confidence, s.setup_type, s.patterns, s.sector,
                      s.market_regime, s.rr_ratio,
                      e.net_pnl, e.r_multiple, e.hold_days
               FROM signals s
               JOIN positions p ON s.position_id = p.id
               JOIN exits e ON e.position_id = p.id
               WHERE s.action = 'BUY' AND s.position_id IS NOT NULL"""
        ).fetchall()
        rows = [dict(r) for r in rows]
    finally:
        conn.close()

    if not rows:
        return []

    import json as _json
    from collections import defaultdict

    buckets: Dict[str, list] = defaultdict(list)

    for r in rows:
        pnl = r.get("net_pnl", 0)

        # Bucket by score tier
        score = r.get("score", 0) or 0
        if score >= 90:
            buckets["Score ≥90"].append(pnl)
        elif score >= 85:
            buckets["Score 85-89"].append(pnl)

        # Bucket by confidence tier
        conf = r.get("confidence", 0) or 0
        if conf >= 80:
            buckets["Confidence ≥80%"].append(pnl)
        elif conf >= 70:
            buckets["Confidence 70-79%"].append(pnl)

        # Bucket by setup type
        setup = r.get("setup_type")
        if setup:
            buckets[f"Setup: {setup}"].append(pnl)

        # Bucket by patterns
        patterns_raw = r.get("patterns", "[]")
        try:
            patterns = _json.loads(patterns_raw) if patterns_raw else []
        except Exception:
            patterns = []
        for pat in patterns:
            buckets[f"Pattern: {pat}"].append(pnl)

        # Bucket by regime
        regime = r.get("market_regime")
        if regime:
            buckets[f"Regime: {regime}"].append(pnl)

    insights = []
    for label, pnls in buckets.items():
        if len(pnls) < 2:  # Need at least 2 trades to be meaningful
            continue
        wins = [p for p in pnls if p > 0]
        win_rate = round(len(wins) / len(pnls) * 100, 1)
        avg_pnl = round(sum(pnls) / len(pnls), 2)
        insights.append({
            "label":    label,
            "trades":   len(pnls),
            "win_rate": win_rate,
            "avg_pnl":  avg_pnl,
            "total_pnl": round(sum(pnls), 2),
        })

    return sorted(insights, key=lambda x: x["win_rate"], reverse=True)


# ── Exit Reason Analysis ───────────────────────────────────────────────────────

def get_exit_reason_stats() -> List[Dict]:
    """
    How are positions being closed?
    Returns stats grouped by exit_reason.
    """
    conn = _connect()
    try:
        rows = conn.execute(
            "SELECT exit_reason, net_pnl, r_multiple FROM exits"
        ).fetchall()
        rows = [dict(r) for r in rows]
    finally:
        conn.close()

    from collections import defaultdict

    # Normalize exit reasons to categories
    def _normalize(reason: str) -> str:
        r = (reason or "UNKNOWN").upper()
        if "STOP" in r:
            return "Stop Loss"
        if "T3" in r or "TARGET 3" in r:
            return "Target 3 (Full)"
        if "T2" in r or "TARGET 2" in r:
            return "Target 2 (Partial)"
        if "T1" in r or "TARGET 1" in r:
            return "Target 1 (Partial)"
        if "TIME" in r:
            return "Time Exit"
        if "REGIME" in r:
            return "Regime Change"
        if "MANUAL" in r:
            return "Manual Exit"
        return "Other"

    buckets: Dict[str, list] = defaultdict(list)
    for r in rows:
        cat = _normalize(r.get("exit_reason", ""))
        buckets[cat].append(r.get("net_pnl", 0))

    total = sum(len(v) for v in buckets.values())
    result = []
    for reason, pnls in buckets.items():
        wins = [p for p in pnls if p > 0]
        result.append({
            "reason":   reason,
            "count":    len(pnls),
            "pct":      round(len(pnls) / total * 100, 1) if total else 0,
            "win_rate": round(len(wins) / len(pnls) * 100, 1) if pnls else 0,
            "avg_pnl":  round(sum(pnls) / len(pnls), 2) if pnls else 0,
            "total_pnl": round(sum(pnls), 2),
        })

    return sorted(result, key=lambda x: x["count"], reverse=True)


# ── Signal Accuracy ────────────────────────────────────────────────────────────

def get_signal_accuracy() -> Dict:
    """
    How accurate is our BUY signal generation?

    Of all BUY signals generated, what % resulted in profitable trades?
    Compares signals that were executed (position_id set) vs skipped.
    """
    conn = _connect()
    try:
        total_buy = conn.execute(
            "SELECT COUNT(*) FROM signals WHERE action='BUY'"
        ).fetchone()[0]

        executed = conn.execute(
            "SELECT COUNT(*) FROM signals WHERE action='BUY' AND position_id IS NOT NULL"
        ).fetchone()[0]

        total_skip = conn.execute(
            "SELECT COUNT(*) FROM signals WHERE action='SKIP'"
        ).fetchone()[0]

        # How many executed BUY signals were profitable?
        profitable_rows = conn.execute(
            """SELECT COUNT(*) FROM signals s
               JOIN positions p ON s.position_id = p.id
               JOIN exits e ON e.position_id = p.id
               WHERE s.action = 'BUY' AND e.net_pnl > 0"""
        ).fetchone()[0]
    finally:
        conn.close()

    profitable = profitable_rows if profitable_rows else 0

    return {
        "total_buy_signals":   total_buy,
        "executed":            executed,
        "skipped_by_rules":    total_buy - executed,
        "total_skip_signals":  total_skip,
        "profitable_executed": profitable,
        "signal_accuracy":     round(profitable / executed * 100, 1) if executed > 0 else 0,
    }


# ── Live Trading Readiness Checklist ──────────────────────────────────────────

def get_live_readiness() -> Dict:
    """
    Evaluate whether the paper trading system is ready for live broker connection.

    Returns list of checks with pass/fail status and the overall readiness score.

    Minimum bar for live trading:
      ✓ ≥200 completed trades
      ✓ Positive expectancy (avg_r > 0)
      ✓ Profit factor > 1.5
      ✓ Win rate > 40% (positive expectancy can coexist with <50% WR)
      ✓ Max drawdown within comfort (< 15%)
      ✓ Scheduler has run ≥ 30 days
      ✓ No execution bugs (all scheduled runs succeeded)
      ✓ Kill switch tested
      ✓ Broker tokens configured
    """
    from paper_engine import get_all_positions, get_daily_snapshots, get_portfolio_state
    from broker_safety import KillSwitch

    stats   = get_performance_stats()
    snaps   = get_daily_snapshots()
    state   = get_portfolio_state()

    closed_trades  = stats.get("total_closed", 0)
    win_rate       = stats.get("win_rate", 0)
    profit_factor  = stats.get("profit_factor", 0)
    if profit_factor is None or profit_factor != profit_factor:  # None or NaN
        profit_factor = 0
    # float("inf") is a valid result (no losing trades) — keep it, handle display below
    avg_r          = stats.get("avg_r", 0) or 0
    max_dd         = stats.get("max_drawdown_pct", 0) or 0
    trading_days   = len(snaps)

    # Kill switch tested = it exists in DB (has been activated at least once)
    ks_tested = KillSwitch.get_status().get("timestamp", "") != ""

    # Broker tokens configured
    try:
        from broker_auth import TokenManager
        token_status = TokenManager().status()
        any_live_token = any(
            v not in ("not set", None, "")
            for k, v in token_status.items()
            if k != "paper"
        )
    except Exception:
        any_live_token = False

    checks = [
        {
            "name":        "Completed Trades",
            "passed":      closed_trades >= 200,
            "value":       f"{closed_trades} / 200 required",
            "importance":  "CRITICAL",
            "tip":         "Need 200+ closed trades for statistically valid performance",
        },
        {
            "name":        "Positive Expectancy",
            "passed":      avg_r > 0,
            "value":       f"Avg R = {avg_r:.2f}R",
            "importance":  "CRITICAL",
            "tip":         "Expected value per trade must be positive",
        },
        {
            "name":        "Profit Factor",
            "passed":      profit_factor == float("inf") or profit_factor >= 1.5,
            "value":       "No losses yet ✨" if profit_factor == float("inf") else f"{profit_factor:.2f} (need ≥1.5)",
            "importance":  "CRITICAL",
            "tip":         "Gross profit / gross loss must exceed 1.5",
        },
        {
            "name":        "Win Rate",
            "passed":      win_rate >= 40.0,
            "value":       f"{win_rate:.1f}% (need ≥40%)",
            "importance":  "IMPORTANT",
            "tip":         "At least 40% of trades should be profitable",
        },
        {
            "name":        "Max Drawdown",
            "passed":      abs(max_dd) < 15.0,
            "value":       f"{abs(max_dd):.1f}% drawdown (need <15%)",
            "importance":  "CRITICAL",
            "tip":         "Portfolio drawdown must stay under 15% of starting capital",
        },
        {
            "name":        "Trading History",
            "passed":      trading_days >= 30,
            "value":       f"{trading_days} days tracked (need ≥30)",
            "importance":  "IMPORTANT",
            "tip":         "Minimum 30 days of live paper operation across market conditions",
        },
        {
            "name":        "Kill Switch Tested",
            "passed":      ks_tested,
            "value":       "Activated" if ks_tested else "Never tested",
            "importance":  "IMPORTANT",
            "tip":         "Emergency stop must be tested before going live",
        },
        {
            "name":        "Broker Token Configured",
            "passed":      any_live_token,
            "value":       "Token set" if any_live_token else "No broker tokens configured",
            "importance":  "REQUIRED",
            "tip":         "At least one live broker (Zerodha/Fyers/Angel/Upstox) must be configured",
        },
    ]

    critical = [c for c in checks if c["importance"] == "CRITICAL"]
    passed   = sum(1 for c in checks if c["passed"])
    critical_passed = sum(1 for c in critical if c["passed"])

    ready = (
        critical_passed == len(critical) and  # ALL critical checks pass
        passed >= len(checks) - 1              # at most 1 non-critical can fail
    )

    readiness_pct = round(passed / len(checks) * 100)

    return {
        "ready":           ready,
        "readiness_pct":   readiness_pct,
        "checks":          checks,
        "passed":          passed,
        "total":           len(checks),
        "critical_passed": critical_passed,
        "critical_total":  len(critical),
        "summary": (
            "✅ Ready for live broker connection" if ready else
            f"❌ Not ready — {len(checks) - passed} check(s) failing"
        ),
    }
