# ─────────────────────────────────────────────────────────────
# journal.py — Phase 7: Trading Journal (SQLite backend)
#
# Stores all swing trades for P&L tracking and learning.
# DB at ~/swing_screener_journal.db
#
# Usage:
#   from journal import add_trade, close_trade, get_open_trades, get_stats
# ─────────────────────────────────────────────────────────────

import json
import sqlite3
import os
from datetime import date

from config import CAPITAL as _CAPITAL

DB_PATH = os.path.expanduser("~/swing_screener_journal.db")


def _connect():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def _init_db(conn):
    conn.execute("""
        CREATE TABLE IF NOT EXISTS trades (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            symbol       TEXT    NOT NULL,
            entry_date   TEXT    NOT NULL,
            entry_price  REAL    NOT NULL,
            stop_loss    REAL    NOT NULL,
            target_1     REAL,
            target_2     REAL,
            target_3     REAL,
            shares       INTEGER NOT NULL,
            sector       TEXT,
            setup_notes  TEXT,
            score        INTEGER,
            exit_date    TEXT,
            exit_price   REAL,
            exit_reason  TEXT,
            pnl          REAL,
            pnl_pct      REAL,
            lesson       TEXT,
            status       TEXT    NOT NULL DEFAULT 'OPEN',
            setup_type   TEXT,
            risk_taken   REAL,
            r_multiple   REAL
        )
    """)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_trades_status ON trades(status)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_trades_symbol ON trades(symbol)")
    conn.commit()
    _migrate_db(conn)


def _migrate_db(conn):
    """Idempotent — adds V3.1 and V5.0 columns to existing DBs without touching existing data."""
    existing = {row[1] for row in conn.execute("PRAGMA table_info(trades)")}
    additions = [
        ('setup_type',       'TEXT'),
        ('risk_taken',       'REAL'),
        ('r_multiple',       'REAL'),
        ('pattern_snapshot', 'TEXT'),    # V5.0 — JSON snapshot of PatternResult at entry
        ('stage',            'INTEGER'), # V5.2 — Weinstein stage at entry (1–4)
        ('pattern_name',     'TEXT'),    # V5.2 — primary chart pattern name
        ('market_regime',    'TEXT'),    # V5.2 — BULL | SIDEWAYS | BEAR at entry
        ('sector_rank',      'INTEGER'), # V5.2 — candidate rank within sector at entry
    ]
    for col, col_type in additions:
        if col not in existing:
            conn.execute("ALTER TABLE trades ADD COLUMN " + col + " " + col_type)
    conn.commit()


def add_trade(symbol: str, entry_price: float, stop_loss: float, shares: int,
              target_1: float = None, target_2: float = None, target_3: float = None,
              sector: str = None, setup_notes: str = None, score: int = None,
              entry_date: str = None, setup_type: str = None,
              stage: int = None, pattern_name: str = None,
              market_regime: str = None, sector_rank: int = None) -> int:
    """
    Record a new open trade.

    Returns the trade ID (integer).
    entry_date defaults to today if not provided (format: YYYY-MM-DD).
    setup_type: PULLBACK | BREAKOUT | MOMENTUM | REVERSAL | MEAN_REVERSION | OTHER
    stage: Weinstein stage at entry (1–4)
    pattern_name: 'VCP' | 'EMA Pullback' | etc.
    market_regime: 'BULL' | 'SIDEWAYS' | 'BEAR'
    sector_rank: rank of this stock within its sector at entry time
    """
    if entry_date is None:
        entry_date = date.today().isoformat()

    risk_taken = round((entry_price - stop_loss) * shares, 2)
    stype      = setup_type.upper() if setup_type else None
    regime     = market_regime.upper() if market_regime else None

    with _connect() as conn:
        _init_db(conn)
        cur = conn.execute("""
            INSERT OR IGNORE INTO trades
                (symbol, entry_date, entry_price, stop_loss, target_1, target_2, target_3,
                 shares, sector, setup_notes, score, status, setup_type, risk_taken,
                 stage, pattern_name, market_regime, sector_rank)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,'OPEN',?,?,?,?,?,?)
        """, (symbol.upper(), entry_date, entry_price, stop_loss,
              target_1, target_2, target_3,
              shares, sector, setup_notes, score,
              stype, risk_taken,
              stage, pattern_name, regime, sector_rank))
        conn.commit()
        return cur.lastrowid


def close_trade(trade_id: int, exit_price: float, exit_reason: str = None,
                lesson: str = None, exit_date: str = None) -> dict:
    """
    Mark a trade as closed. Computes P&L automatically.

    exit_reason: 'T1', 'T2', 'T3', 'STOP', 'MANUAL'
    Returns updated trade dict.
    """
    if exit_date is None:
        exit_date = date.today().isoformat()

    with _connect() as conn:
        _init_db(conn)
        row = conn.execute("SELECT * FROM trades WHERE id=?", (trade_id,)).fetchone()
        if not row:
            raise ValueError(f"Trade #{trade_id} not found")
        if row['status'] != 'OPEN':
            raise ValueError(f"Trade #{trade_id} is already {row['status']}")

        pnl     = (exit_price - row['entry_price']) * row['shares']
        pnl_pct = (exit_price / row['entry_price'] - 1) * 100

        risk_taken = row['risk_taken']
        r_multiple = None
        if risk_taken and risk_taken != 0:
            r_multiple = round(pnl / risk_taken, 2)

        conn.execute("""
            UPDATE trades
            SET exit_date=?, exit_price=?, exit_reason=?, lesson=?,
                pnl=?, pnl_pct=?, r_multiple=?, status='CLOSED'
            WHERE id=?
        """, (exit_date, exit_price, exit_reason, lesson,
              round(pnl, 2), round(pnl_pct, 2), r_multiple, trade_id))
        conn.commit()

        return {
            'id':          trade_id,
            'symbol':      row['symbol'],
            'entry':       row['entry_price'],
            'exit':        exit_price,
            'shares':      row['shares'],
            'pnl':         round(pnl, 2),
            'pnl_pct':     round(pnl_pct, 2),
            'r_multiple':  r_multiple,
            'exit_reason': exit_reason,
        }


def get_open_trades() -> list:
    """Return all open trades as list of dicts."""
    with _connect() as conn:
        _init_db(conn)
        rows = conn.execute(
            "SELECT * FROM trades WHERE status='OPEN' ORDER BY entry_date DESC"
        ).fetchall()
        return [dict(r) for r in rows]


def get_all_trades(limit: int = 50) -> list:
    """Return the last N trades (open + closed) sorted newest first."""
    with _connect() as conn:
        _init_db(conn)
        rows = conn.execute(
            "SELECT * FROM trades ORDER BY entry_date DESC LIMIT ?", (limit,)
        ).fetchall()
        return [dict(r) for r in rows]


def get_trades_on_date(date_str: str) -> dict:
    """Return trades that were ENTERED or EXITED on the given date (YYYY-MM-DD).

    Used to enforce the 1-trade-a-day / no-re-buy discipline rule.
    Returns {'entered': [...], 'exited': [...]} lists of dicts.
    """
    with _connect() as conn:
        _init_db(conn)
        entered = conn.execute(
            "SELECT * FROM trades WHERE entry_date=? ORDER BY id", (date_str,)
        ).fetchall()
        exited = conn.execute(
            "SELECT * FROM trades WHERE exit_date=? ORDER BY id", (date_str,)
        ).fetchall()
        return {
            'entered': [dict(r) for r in entered],
            'exited':  [dict(r) for r in exited],
        }


def get_stats() -> dict:
    """
    Compute aggregate P&L stats from all closed trades.
    V3.1: R-multiple stats, setup breakdown, streaks, monthly P&L, max drawdown.
    All original keys preserved for backward compatibility.
    """
    with _connect() as conn:
        _init_db(conn)
        rows = conn.execute(
            "SELECT pnl, pnl_pct, symbol, risk_taken, r_multiple, setup_type, exit_date "
            "FROM trades WHERE status='CLOSED' ORDER BY exit_date ASC"
        ).fetchall()

    if not rows:
        return {
            'total_trades': 0, 'winners': 0, 'losers': 0,
            'win_rate': 0, 'win_rate_pct': 0, 'total_pnl': 0,
            'avg_win': 0, 'avg_loss': 0, 'profit_factor': 0,
            'best_trade': None, 'worst_trade': None,
            'avg_r': None, 'avg_win_r': None, 'avg_loss_r': None,
            'expectancy_r': None, 'setup_breakdown': {},
            'max_win_streak': 0, 'max_loss_streak': 0, 'current_streak': 0,
            'max_drawdown_pct': 0.0, 'monthly_pnl': {},
            'best_month': None, 'worst_month': None,
        }

    pnls    = [r['pnl'] for r in rows]
    winners = [p for p in pnls if p > 0]
    losers  = [p for p in pnls if p < 0]

    total_win  = sum(winners) if winners else 0
    total_loss = abs(sum(losers)) if losers else 0

    best_row  = max(rows, key=lambda r: r['pnl'])
    worst_row = min(rows, key=lambda r: r['pnl'])
    win_rate  = round(len(winners) / len(rows) * 100, 1)

    # ── R-multiple stats (trades recorded after V3.1) ──────────
    r_multiples = [r['r_multiple'] for r in rows if r['r_multiple'] is not None]
    win_rs      = [v for v in r_multiples if v > 0]
    loss_rs     = [v for v in r_multiples if v <= 0]
    avg_r      = round(sum(r_multiples) / len(r_multiples), 2) if r_multiples else None
    avg_win_r  = round(sum(win_rs)      / len(win_rs), 2)      if win_rs      else None
    avg_loss_r = round(sum(loss_rs)     / len(loss_rs), 2)     if loss_rs     else None

    # ── Setup breakdown ─────────────────────────────────────────
    setup_breakdown = {}
    for r in rows:
        stype = r['setup_type'] or 'UNCLASSIFIED'
        if stype not in setup_breakdown:
            setup_breakdown[stype] = {'trades': 0, 'wins': 0, '_rs': []}
        setup_breakdown[stype]['trades'] += 1
        if r['pnl'] > 0:
            setup_breakdown[stype]['wins'] += 1
        if r['r_multiple'] is not None:
            setup_breakdown[stype]['_rs'].append(r['r_multiple'])
    for stype, d in setup_breakdown.items():
        rm = d.pop('_rs')
        d['win_rate']    = round(d['wins'] / d['trades'] * 100, 1) if d['trades'] else 0
        d['expectancy_r'] = round(sum(rm) / len(rm), 2) if rm else None

    # ── Streak computation ──────────────────────────────────────
    max_win_streak = max_loss_streak = cur_win = cur_loss = 0
    for p in pnls:
        if p > 0:
            cur_win += 1
            cur_loss = 0
            if cur_win > max_win_streak:
                max_win_streak = cur_win
        else:
            cur_loss += 1
            cur_win  = 0
            if cur_loss > max_loss_streak:
                max_loss_streak = cur_loss
    current_streak = cur_win if cur_win > 0 else -cur_loss

    # ── Max drawdown from running equity curve ──────────────────
    equity = 0.0
    peak   = 0.0
    max_dd = 0.0
    for p in pnls:
        equity += p
        if equity > peak:
            peak = equity
        dd = peak - equity
        if dd > max_dd:
            max_dd = dd
    max_dd_pct = round(max_dd / _CAPITAL * 100, 2)

    # ── Monthly P&L ─────────────────────────────────────────────
    monthly_pnl = {}
    for r in rows:
        key = str(r['exit_date'])[:7] if r['exit_date'] else 'Unknown'
        monthly_pnl[key] = round(monthly_pnl.get(key, 0.0) + r['pnl'], 2)
    best_month  = max(monthly_pnl.items(), key=lambda x: x[1]) if monthly_pnl else None
    worst_month = min(monthly_pnl.items(), key=lambda x: x[1]) if monthly_pnl else None

    return {
        # Original keys (all preserved)
        'total_trades':     len(rows),
        'winners':          len(winners),
        'losers':           len(losers),
        'win_rate':         win_rate,
        'total_pnl':        round(sum(pnls), 2),
        'avg_win':          round(total_win / len(winners), 2) if winners else 0,
        'avg_loss':         round(total_loss / len(losers), 2) if losers  else 0,
        'profit_factor':    round(total_win / total_loss, 2)   if total_loss > 0 else float('inf'),
        'best_trade':       {'symbol': best_row['symbol'],  'pnl': best_row['pnl']},
        'worst_trade':      {'symbol': worst_row['symbol'], 'pnl': worst_row['pnl']},
        # V3.1 additions
        'win_rate_pct':     win_rate,
        'avg_r':            avg_r,
        'avg_win_r':        avg_win_r,
        'avg_loss_r':       avg_loss_r,
        'expectancy_r':     avg_r,
        'setup_breakdown':  setup_breakdown,
        'max_win_streak':   max_win_streak,
        'max_loss_streak':  max_loss_streak,
        'current_streak':   current_streak,
        'max_drawdown_pct': max_dd_pct,
        'monthly_pnl':      monthly_pnl,
        'best_month':       best_month,
        'worst_month':      worst_month,
    }


def get_stats_by_setup(pattern_name: str) -> dict:
    """
    Return performance analytics for a specific chart-pattern setup.

    Queries the pattern_snapshot JSON column (added in V5.0) and filters
    by pattern name.  Returns empty dict when fewer than 5 closed trades
    are recorded for the pattern — not enough sample size to be meaningful.

    Returned keys (12 metrics):
      total_trades, win_rate, profit_factor, avg_r, expectancy,
      avg_hold_days, median_hold_days, max_winner, max_loser,
      max_drawdown_pct, max_win_streak, max_loss_streak
    """
    with _connect() as conn:
        _init_db(conn)
        rows = conn.execute(
            "SELECT pnl, r_multiple, entry_date, exit_date, pattern_snapshot "
            "FROM trades WHERE status='CLOSED' AND pattern_snapshot IS NOT NULL"
        ).fetchall()

    matched = []
    for row in rows:
        try:
            snap = json.loads(row['pattern_snapshot'] or '{}')
            if snap.get('name') == pattern_name and snap.get('detected'):
                matched.append(row)
        except Exception:
            continue

    if len(matched) < 5:
        return {}

    pnls = [r['pnl'] for r in matched if r['pnl'] is not None]
    rs   = [r['r_multiple'] for r in matched if r['r_multiple'] is not None]

    winners = [p for p in pnls if p > 0]
    losers  = [p for p in pnls if p < 0]
    win_rate = round(len(winners) / len(pnls) * 100, 1) if pnls else 0.0

    total_win  = sum(winners) if winners else 0
    total_loss = abs(sum(losers)) if losers else 0
    profit_factor = round(total_win / total_loss, 2) if total_loss > 0 else float('inf')

    avg_r      = round(sum(rs) / len(rs), 2) if rs else None
    expectancy = avg_r

    # Hold duration
    hold_days = []
    for r in matched:
        try:
            from datetime import datetime
            e = datetime.strptime(r['entry_date'][:10], '%Y-%m-%d')
            x = datetime.strptime(r['exit_date'][:10],  '%Y-%m-%d')
            hold_days.append((x - e).days)
        except Exception:
            pass

    avg_hold    = round(sum(hold_days) / len(hold_days), 1) if hold_days else None
    sorted_hold = sorted(hold_days)
    median_hold = sorted_hold[len(sorted_hold) // 2] if sorted_hold else None

    max_winner = round(max(winners), 2) if winners else 0
    max_loser  = round(min(losers), 2)  if losers  else 0

    # Max drawdown from running equity
    equity = peak = max_dd = 0.0
    for p in pnls:
        equity += p
        if equity > peak:
            peak = equity
        dd = peak - equity
        if dd > max_dd:
            max_dd = dd
    max_dd_pct = round(max_dd / _CAPITAL * 100, 2)

    # Streaks
    max_win_streak = max_loss_streak = cur_win = cur_loss = 0
    for p in pnls:
        if p > 0:
            cur_win += 1; cur_loss = 0
            if cur_win > max_win_streak: max_win_streak = cur_win
        else:
            cur_loss += 1; cur_win = 0
            if cur_loss > max_loss_streak: max_loss_streak = cur_loss

    return {
        'total_trades':    len(matched),
        'win_rate':        win_rate,
        'profit_factor':   profit_factor,
        'avg_r':           avg_r,
        'expectancy':      expectancy,
        'avg_hold_days':   avg_hold,
        'median_hold_days': median_hold,
        'max_winner':      max_winner,
        'max_loser':       max_loser,
        'max_drawdown_pct': max_dd_pct,
        'max_win_streak':  max_win_streak,
        'max_loss_streak': max_loss_streak,
    }


def get_edge_analytics() -> dict:
    """
    Break down closed-trade performance by the four 'Why' dimensions added in V5.2.

    Requires at least 3 closed trades per group to report that group.
    Returns a dict with keys: by_stage, by_pattern, by_regime, by_sector_rank.

    Each value is a list of dicts sorted by expectancy_r descending:
        group, trades, win_rate, avg_r, profit_factor
    """
    _MIN_N = 3

    with _connect() as conn:
        _init_db(conn)
        rows = conn.execute(
            "SELECT pnl, r_multiple, risk_taken, "
            "stage, pattern_name, market_regime, sector_rank "
            "FROM trades WHERE status='CLOSED'"
        ).fetchall()

    def _summarise(groups):
        result = []
        for group_key, items in sorted(groups.items()):
            if len(items) < _MIN_N:
                continue
            pnls = [r[0] for r in items if r[0] is not None]
            rs   = [r[1] for r in items if r[1] is not None]
            if not pnls:
                continue
            winners = [p for p in pnls if p > 0]
            losers  = [p for p in pnls if p < 0]
            win_rate = round(len(winners) / len(pnls) * 100, 1)
            avg_r    = round(sum(rs) / len(rs), 2) if rs else None
            total_win  = sum(winners) if winners else 0
            total_loss = abs(sum(losers)) if losers else 0
            pf = round(total_win / total_loss, 2) if total_loss > 0 else None
            result.append({
                'group':         group_key,
                'trades':        len(pnls),
                'win_rate':      win_rate,
                'avg_r':         avg_r,
                'profit_factor': pf,
            })
        return sorted(result, key=lambda x: (x['avg_r'] or -99), reverse=True)

    by_stage   = {}
    by_pattern = {}
    by_regime  = {}
    by_srank   = {}

    for row in rows:
        pnl, rm, risk, stage, pattern, regime, srank = (
            row['pnl'], row['r_multiple'], row['risk_taken'],
            row['stage'], row['pattern_name'], row['market_regime'], row['sector_rank']
        )
        entry = (pnl, rm)

        if stage:
            by_stage.setdefault(f'Stage {stage}', []).append(entry)
        if pattern:
            by_pattern.setdefault(pattern, []).append(entry)
        if regime:
            by_regime.setdefault(regime, []).append(entry)
        if srank is not None:
            band = 'Rank 1–3' if srank <= 3 else ('Rank 4–7' if srank <= 7 else 'Rank 8+')
            by_srank.setdefault(band, []).append(entry)

    return {
        'by_stage':       _summarise(by_stage),
        'by_pattern':     _summarise(by_pattern),
        'by_regime':      _summarise(by_regime),
        'by_sector_rank': _summarise(by_srank),
    }


def delete_trade(trade_id: int):
    """Delete a trade by ID (use with caution — no undo)."""
    with _connect() as conn:
        _init_db(conn)
        conn.execute("DELETE FROM trades WHERE id=?", (trade_id,))
        conn.commit()


# ── Phase B: Trade status state machine ──────────────────────────────────────
# Valid transitions:
#   OPEN → WATCHING → PARTIAL → CLOSED
#   OPEN → PARTIAL  → CLOSED          (skip WATCHING)
#   OPEN → CLOSED                      (stop hit directly)
#   Any  → CANCELLED                   (pre-entry cancellation)

VALID_STATUSES  = frozenset(["OPEN", "WATCHING", "PARTIAL", "CLOSED", "CANCELLED"])

_ALLOWED_TRANSITIONS = {
    "OPEN":      {"WATCHING", "PARTIAL", "CLOSED", "CANCELLED"},
    "WATCHING":  {"PARTIAL", "CLOSED", "CANCELLED"},
    "PARTIAL":   {"CLOSED", "CANCELLED"},
    "CLOSED":    set(),
    "CANCELLED": set(),
}


def update_trade_status(trade_id: int, new_status: str, note: str = "") -> None:
    """
    Advance a trade to a new status following the allowed state machine.

    Args:
        trade_id:   row id in trades table
        new_status: one of VALID_STATUSES
        note:       optional reason stored in setup_notes (appended)

    Raises:
        ValueError  if trade_id not found or transition is invalid
    """
    new_status = new_status.upper()
    if new_status not in VALID_STATUSES:
        raise ValueError(f"Invalid status '{new_status}'. Must be one of {sorted(VALID_STATUSES)}")

    conn = _connect()
    _migrate_db(conn)
    try:
        row = conn.execute(
            "SELECT id, status, setup_notes FROM trades WHERE id = ?", (trade_id,)
        ).fetchone()
        if not row:
            raise ValueError(f"Trade #{trade_id} not found")

        current = row["status"]
        if new_status not in _ALLOWED_TRANSITIONS.get(current, set()):
            raise ValueError(
                f"Cannot transition trade #{trade_id} from {current} → {new_status}. "
                f"Allowed: {sorted(_ALLOWED_TRANSITIONS.get(current, set()))}"
            )

        # Append note to setup_notes
        existing_notes = row["setup_notes"] or ""
        import datetime as _dt
        ts = _dt.datetime.now().strftime("%Y-%m-%d %H:%M")
        appended = f"{existing_notes}\n[{ts}] Status → {new_status}" + (f": {note}" if note else "")

        conn.execute(
            "UPDATE trades SET status = ?, setup_notes = ? WHERE id = ?",
            (new_status, appended.strip(), trade_id),
        )
        conn.commit()
    finally:
        conn.close()


def get_trades_by_status(status: str) -> list:
    """Return all trades matching the given status, newest first."""
    status = status.upper()
    if status not in VALID_STATUSES:
        raise ValueError(f"Invalid status '{status}'")
    conn = _connect()
    _migrate_db(conn)
    try:
        rows = conn.execute(
            "SELECT * FROM trades WHERE status = ? ORDER BY entry_date DESC",
            (status,),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()
