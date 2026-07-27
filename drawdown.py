#!/usr/bin/env python3
"""
drawdown.py — Portfolio Drawdown Tracker
Tracks cumulative P&L from closed journal trades, computes drawdown from peak,
and raises alerts when thresholds are crossed.

Alert levels:
    NORMAL       : drawdown < 3%  — full position sizing
    CAUTION      : drawdown 3–6%  — size down to 75%
    DANGER       : drawdown 6–10% — size down to 50%
    STOP_TRADING : drawdown > 10% — no new entries today

Imported by: morning_brief.py, pretrade_check.py
Run standalone: python3 drawdown.py
"""

import sqlite3
import os

DB_PATH = os.path.expanduser("~/swing_screener_journal.db")
CAPITAL = 300_000   # ₹3L — mirrors config.py


def get_drawdown_stats() -> dict:
    """
    Compute drawdown metrics from all closed journal trades.

    Returns:
        total_pnl          : sum of all closed trade P&L (₹)
        peak_pnl           : highest cumulative P&L ever reached (₹)
        drawdown           : peak_pnl - total_pnl, floored at 0 (₹)
        drawdown_pct       : drawdown as % of CAPITAL
        consecutive_losses : count of most recent losing trades in a row
        recent_trades      : last 5 closed trades [{symbol, pnl, exit_date}]
        alert_level        : 'NORMAL' / 'CAUTION' / 'DANGER' / 'STOP_TRADING'
        size_multiplier    : recommended position size factor (1.0 / 0.75 / 0.5 / 0.0)
        effective_risk     : ₹ max risk per trade given size_multiplier
        total_trades       : count of closed trades
    """
    try:
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT pnl, symbol, exit_date "
            "FROM trades WHERE status='CLOSED' "
            "ORDER BY exit_date ASC, id ASC"
        ).fetchall()
        conn.close()
    except Exception:
        rows = []

    if not rows:
        return _empty_stats()

    # Running cumulative P&L to find historical peak
    cum  = 0.0
    peak = 0.0
    for row in rows:
        cum += float(row['pnl'] or 0)
        if cum > peak:
            peak = cum

    drawdown     = max(0.0, peak - cum)
    drawdown_pct = drawdown / CAPITAL * 100

    # Consecutive losses counting backward from most recent
    pnls              = [float(r['pnl'] or 0) for r in rows]
    consecutive_losses = 0
    for pnl in reversed(pnls):
        if pnl < 0:
            consecutive_losses += 1
        else:
            break

    # Last 5 trades, newest first
    recent = [
        {
            'symbol':    r['symbol'],
            'pnl':       float(r['pnl'] or 0),
            'exit_date': r['exit_date'],
        }
        for r in list(rows)[-5:]
    ][::-1]

    # Alert level
    if drawdown_pct >= 10.0:
        alert_level     = 'STOP_TRADING'
        size_multiplier = 0.0
    elif drawdown_pct >= 6.0:
        alert_level     = 'DANGER'
        size_multiplier = 0.5
    elif drawdown_pct >= 3.0:
        alert_level     = 'CAUTION'
        size_multiplier = 0.75
    else:
        alert_level     = 'NORMAL'
        size_multiplier = 1.0

    base_risk      = CAPITAL * 0.01          # 1% = ₹3,000
    effective_risk = int(base_risk * size_multiplier)

    return {
        'total_pnl':          round(cum, 2),
        'peak_pnl':           round(peak, 2),
        'drawdown':           round(drawdown, 2),
        'drawdown_pct':       round(drawdown_pct, 2),
        'consecutive_losses': consecutive_losses,
        'recent_trades':      recent,
        'alert_level':        alert_level,
        'size_multiplier':    size_multiplier,
        'effective_risk':     effective_risk,
        'total_trades':       len(rows),
    }


def _empty_stats() -> dict:
    return {
        'total_pnl':          0.0,
        'peak_pnl':           0.0,
        'drawdown':           0.0,
        'drawdown_pct':       0.0,
        'consecutive_losses': 0,
        'recent_trades':      [],
        'alert_level':        'NORMAL',
        'size_multiplier':    1.0,
        'effective_risk':     3000,
        'total_trades':       0,
    }


def print_drawdown_panel(d: dict = None):
    """
    Print a compact capital-health panel.
    Pass the result of get_drawdown_stats() or let it be fetched automatically.
    """
    if d is None:
        d = get_drawdown_stats()

    alert = d['alert_level']
    icons = {
        'NORMAL':       '🟢',
        'CAUTION':      '🟡',
        'DANGER':       '🔴',
        'STOP_TRADING': '🚨',
    }
    icon = icons.get(alert, '⚪')

    pnl  = d['total_pnl']
    sign = '+' if pnl >= 0 else ''

    print(f"\n  ── CAPITAL HEALTH  {icon} {alert} {'─'*30}")
    print(f"  Closed trades      : {d['total_trades']}  |  "
          f"Total P&L: {sign}₹{pnl:,.0f}")

    if d['peak_pnl'] > 0:
        print(f"  Peak P&L           : ₹{d['peak_pnl']:,.0f}")

    if d['drawdown'] > 0:
        print(f"  Current drawdown   : ₹{d['drawdown']:,.0f}  "
              f"({d['drawdown_pct']:.1f}% of ₹3L capital)")

    if d['consecutive_losses'] >= 2:
        print(f"  ⚠  {d['consecutive_losses']} consecutive losses — "
              f"review setup quality before next entry")

    if d['recent_trades']:
        recent_str = '  '.join(
            f"{t['symbol']} {'+' if t['pnl'] >= 0 else ''}₹{t['pnl']:,.0f}"
            for t in d['recent_trades'][:3]
        )
        print(f"  Recent trades      : {recent_str}")

    # Action message
    if alert == 'STOP_TRADING':
        print(f"\n  🚨 DRAWDOWN > 10% — NO NEW TRADES TODAY")
        print(f"     Review your last {min(5, d['total_trades'])} trades and identify the pattern.")
        print(f"     Restart only after identifying what changed in your edge.")
    elif alert == 'DANGER':
        print(f"\n  🔴 DRAWDOWN {d['drawdown_pct']:.1f}% — position size → 50%  "
              f"(max ₹{d['effective_risk']:,} risk per trade)")
    elif alert == 'CAUTION':
        print(f"\n  🟡 DRAWDOWN {d['drawdown_pct']:.1f}% — position size → 75%  "
              f"(max ₹{d['effective_risk']:,} risk per trade)")
    else:
        print(f"  Max risk per trade : ₹{d['effective_risk']:,}  (1% of capital — full size)")


# ─────────────────────────────────────────────────────────────
# ENTRY POINT
# ─────────────────────────────────────────────────────────────

if __name__ == '__main__':
    stats = get_drawdown_stats()
    print_drawdown_panel(stats)
    print()
