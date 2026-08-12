"""
vivek_monitor.py — Read-only daily monitor for VIVEK forward paper trades.

Usage:
    python3 vivek_monitor.py               # full report
    python3 vivek_monitor.py --open        # open positions only
    python3 vivek_monitor.py --stats       # forward statistics only
    python3 vivek_monitor.py --trades      # trade-by-trade log only

Reads swing_paper_trading.db in read-only mode.
Never modifies any data.
Never changes strategy parameters.
"""

import argparse
import math
import sqlite3
import sys
from pathlib import Path
from typing import Dict, List, Optional

DB_PATH = Path(__file__).parent / "swing_paper_trading.db"
STRATEGY_VERSION = "vivek_v1"
# Don't judge until we have at least this many closed trades
MIN_SAMPLE_SIZE = 20

# ── DB helpers ────────────────────────────────────────────────────────────────

def _connect() -> sqlite3.Connection:
    if not DB_PATH.exists():
        print(f"[vivek_monitor] {DB_PATH} not found — no paper trades yet.")
        sys.exit(0)
    uri = f"file:{DB_PATH}?mode=ro"
    return sqlite3.connect(uri, uri=True)


def _rows(conn: sqlite3.Connection, sql: str, params=()) -> List[Dict]:
    conn.row_factory = sqlite3.Row
    try:
        cur = conn.execute(sql, params)
        return [dict(r) for r in cur.fetchall()]
    except sqlite3.OperationalError as exc:
        if "no such table" in str(exc):
            return []  # DB exists but paper_engine hasn't run yet
        raise


# ── Queries ───────────────────────────────────────────────────────────────────

OPEN_SQL = """
SELECT
    p.id,
    p.symbol,
    COALESCE(s.signal_date, '')      AS signal_date,
    p.entry_date,
    p.entry_price,
    p.stop_loss                      AS stop,
    p.target_1,
    p.target_2,
    p.shares                         AS quantity,
    p.risk_amount                    AS risk_inr,
    p.last_price,
    p.unrealised_pnl                 AS unrealised_pnl,
    p.unrealised_pct                 AS unrealised_pct,
    CAST(
        (julianday('now','localtime') - julianday(p.entry_date))
        AS INTEGER
    )                                AS days_held,
    CASE
        WHEN p.stop_loss IS NOT NULL AND p.stop_loss > 0
        THEN ROUND((COALESCE(p.last_price,p.entry_price) - p.entry_price)
             / (p.entry_price - p.stop_loss), 2)
        ELSE NULL
    END                              AS live_r
FROM positions p
LEFT JOIN signals s ON s.id = p.signal_id
WHERE p.strategy_version = ?
  AND p.status = 'OPEN'
ORDER BY p.entry_date DESC
"""

CLOSED_SQL = """
SELECT
    p.symbol,
    COALESCE(s.signal_date, '')      AS signal_date,
    p.entry_date,
    p.entry_price,
    p.stop_loss                      AS stop,
    p.target_1,
    p.target_2,
    p.shares                         AS quantity,
    p.risk_amount                    AS risk_inr,
    e.exit_date,
    e.exit_price,
    e.exit_reason,
    e.net_pnl                        AS pnl,
    e.r_multiple,
    COALESCE(e.hold_days, 0)         AS holding_days
FROM positions p
JOIN exits e      ON e.position_id = p.id
LEFT JOIN signals s ON s.id = p.signal_id
WHERE p.strategy_version = ?
ORDER BY e.exit_date DESC
"""


# ── Formatting helpers ────────────────────────────────────────────────────────

def _inr(v: Optional[float]) -> str:
    if v is None:
        return "  —"
    sign = "+" if v >= 0 else ""
    return f"{sign}₹{v:,.0f}"


def _pct(v: Optional[float]) -> str:
    if v is None:
        return "  —"
    return f"{v:+.1f}%"


def _r(v: Optional[float]) -> str:
    if v is None:
        return "  —"
    return f"{v:+.2f}R"


def _fmt_row(row: Dict, keys: List[str], widths: List[int]) -> str:
    parts = []
    for k, w in zip(keys, widths):
        val = str(row.get(k, "—") or "—")
        parts.append(val[:w].ljust(w))
    return "  ".join(parts)


def _header(keys: List[str], widths: List[int]) -> str:
    titles = {
        "symbol": "SYMBOL", "signal_date": "SIGNAL", "entry_date": "ENTRY",
        "entry_price": "ENTRY₹", "stop": "STOP", "target_1": "T1",
        "target_2": "T2", "quantity": "QTY", "risk_inr": "RISK₹",
        "last_price": "LTP", "unrealised_pnl": "UNRL P&L",
        "unrealised_pct": "UNRL%", "days_held": "DAYS",
        "live_r": "LIVE R", "exit_date": "EXIT DATE",
        "exit_price": "EXIT₹", "exit_reason": "REASON",
        "pnl": "NET P&L", "r_multiple": "R", "holding_days": "HELD",
    }
    parts = [titles.get(k, k.upper())[:w].ljust(w) for k, w in zip(keys, widths)]
    return "  ".join(parts)


def _divider(widths: List[int]) -> str:
    return "  ".join("─" * w for w in widths)


# ── Report sections ───────────────────────────────────────────────────────────

def show_open(positions: List[Dict]) -> None:
    print("\n╔══════════════════════════════════════════════════════╗")
    print("║  VIVEK PAPER — OPEN POSITIONS                        ║")
    print("╚══════════════════════════════════════════════════════╝")

    if not positions:
        print("  (none — CONFIRMED_BUY not yet fired)\n")
        return

    keys   = ["symbol","signal_date","entry_date","entry_price","stop",
               "target_1","quantity","risk_inr","last_price",
               "unrealised_pnl","unrealised_pct","days_held","live_r"]
    widths = [8, 10, 10, 8, 8, 8, 4, 8, 8, 10, 8, 4, 8]

    print(f"\n  {_header(keys, widths)}")
    print(f"  {_divider(widths)}")
    for pos in positions:
        display = dict(pos)
        display["entry_price"] = f"₹{pos['entry_price']:.2f}" if pos["entry_price"] else "—"
        display["stop"]        = f"₹{pos['stop']:.2f}"        if pos["stop"]        else "—"
        display["target_1"]    = f"₹{pos['target_1']:.2f}"    if pos["target_1"]    else "—"
        display["last_price"]  = f"₹{pos['last_price']:.2f}"  if pos["last_price"]  else "—"
        display["unrealised_pnl"] = _inr(pos.get("unrealised_pnl"))
        display["unrealised_pct"] = _pct(pos.get("unrealised_pct"))
        display["live_r"]      = _r(pos.get("live_r"))
        display["risk_inr"]    = f"₹{pos['risk_inr']:.0f}"    if pos["risk_inr"]    else "—"
        print(f"  {_fmt_row(display, keys, widths)}")
    print()


def show_closed(trades: List[Dict]) -> None:
    print("\n╔══════════════════════════════════════════════════════╗")
    print("║  VIVEK PAPER — CLOSED TRADES (most recent first)     ║")
    print("╚══════════════════════════════════════════════════════╝")

    if not trades:
        print("  (no closed trades yet)\n")
        return

    keys   = ["symbol","signal_date","entry_date","entry_price","stop",
               "exit_date","exit_price","exit_reason","pnl","r_multiple","holding_days"]
    widths = [8, 10, 10, 8, 8, 10, 8, 16, 10, 6, 4]

    print(f"\n  {_header(keys, widths)}")
    print(f"  {_divider(widths)}")
    for t in trades:
        display = dict(t)
        display["entry_price"] = f"₹{t['entry_price']:.2f}" if t["entry_price"] else "—"
        display["stop"]        = f"₹{t['stop']:.2f}"        if t["stop"]        else "—"
        display["exit_price"]  = f"₹{t['exit_price']:.2f}"  if t["exit_price"]  else "—"
        display["pnl"]         = _inr(t.get("pnl"))
        display["r_multiple"]  = _r(t.get("r_multiple"))
        print(f"  {_fmt_row(display, keys, widths)}")
    print()


def show_stats(trades: List[Dict]) -> None:
    print("\n╔══════════════════════════════════════════════════════╗")
    print("║  VIVEK FORWARD STATISTICS                            ║")
    print("╚══════════════════════════════════════════════════════╝\n")

    n = len(trades)
    if n == 0:
        print("  No closed trades yet.\n")
        return

    pnls      = [t["pnl"]        for t in trades if t["pnl"]        is not None]
    r_vals    = [t["r_multiple"] for t in trades if t["r_multiple"] is not None]
    hold_days = [t["holding_days"] for t in trades if t["holding_days"] is not None]

    winners   = [p for p in pnls if p > 0]
    losers    = [p for p in pnls if p <= 0]
    win_rate  = len(winners) / n * 100 if n else 0

    gross_profit = sum(winners) if winners else 0
    gross_loss   = abs(sum(losers)) if losers else 0
    pf           = (gross_profit / gross_loss) if gross_loss > 0 else float("inf")

    net_pnl     = sum(pnls)
    expectancy  = net_pnl / n if n else 0

    r_avg    = sum(r_vals) / len(r_vals) if r_vals else None
    r_sorted = sorted(r_vals)
    r_med    = r_sorted[len(r_sorted) // 2] if r_sorted else None
    r_max    = max(r_vals)  if r_vals else None
    r_min    = min(r_vals)  if r_vals else None

    avg_hold = sum(hold_days) / len(hold_days) if hold_days else None

    # Max drawdown (on cumulative P&L series)
    cum_pnl = []
    total = 0.0
    for p in [t["pnl"] for t in sorted(trades, key=lambda x: x["exit_date"]) if t["pnl"] is not None]:
        total += p
        cum_pnl.append(total)

    peak = -math.inf
    max_dd = 0.0
    for v in cum_pnl:
        if v > peak:
            peak = v
        dd = peak - v
        if dd > max_dd:
            max_dd = dd

    # Adequacy warning
    adequate = n >= MIN_SAMPLE_SIZE
    flag = "✅" if adequate else f"⚠️  SAMPLE TOO SMALL (need {MIN_SAMPLE_SIZE}+)"

    lines = [
        ("Trades (closed)",     str(n)),
        ("Win rate",            f"{win_rate:.1f}%"),
        ("Profit factor",       f"{pf:.2f}" if not math.isinf(pf) else "∞ (no losses)"),
        ("Expectancy / trade",  _inr(expectancy)),
        ("Net P&L",             _inr(net_pnl)),
        ("Max drawdown",        f"-₹{max_dd:,.0f}" if max_dd > 0 else "₹0"),
        ("Average R",           _r(r_avg)),
        ("Median R",            _r(r_med)),
        ("Largest winner",      _inr(max(winners)) if winners else "—"),
        ("Largest loser",       _inr(min(losers))  if losers  else "—"),
        ("Avg holding period",  f"{avg_hold:.1f} days" if avg_hold is not None else "—"),
        ("Sample adequacy",     flag),
    ]

    for label, value in lines:
        print(f"  {label:<28}  {value}")

    if not adequate:
        print(f"\n  Do not draw strategy conclusions until {MIN_SAMPLE_SIZE}+ closed trades.")
        print("  Do NOT loosen CONFIRMED_BUY to generate more trades.\n")
    else:
        print()


# ── Entry point ───────────────────────────────────────────────────────────────

def main() -> None:
    ap = argparse.ArgumentParser(description="VIVEK paper trade daily monitor")
    ap.add_argument("--open",   action="store_true", help="Open positions only")
    ap.add_argument("--trades", action="store_true", help="Closed trade log only")
    ap.add_argument("--stats",  action="store_true", help="Forward statistics only")
    args = ap.parse_args()

    show_all = not (args.open or args.trades or args.stats)

    conn   = _connect()
    open_p = _rows(conn, OPEN_SQL,   (STRATEGY_VERSION,))
    closed = _rows(conn, CLOSED_SQL, (STRATEGY_VERSION,))
    conn.close()

    print(f"\n{'=' * 60}")
    print(f"  VIVEK PAPER MONITOR  —  strategy_version = {STRATEGY_VERSION}")
    print(f"{'=' * 60}")

    if show_all or args.open:
        show_open(open_p)

    if show_all or args.trades:
        show_closed(closed)

    if show_all or args.stats:
        show_stats(closed)


if __name__ == "__main__":
    main()
