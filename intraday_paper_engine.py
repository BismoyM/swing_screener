"""
intraday_paper_engine.py — Self-contained INTRADAY paper-trading ledger.

This is a deliberately isolated module: it owns its OWN SQLite database
(~/intraday_paper_trading.db) and its OWN capital pool (₹1,00,000 by default),
completely separate from the swing paper engine (paper_engine.py /
~/swing_paper_trading.db). Nothing here touches or depends on the swing
portfolio, so the existing swing paper track record is never disturbed.

Scope: cash accounting + open/closed intraday positions + realized P&L.
Intraday positions never carry overnight — the runner squares them off at EOD.

Public API
    ensure_db()
    get_portfolio_state()      -> dict (cash, positions_value, realized_pnl, ...)
    get_open_positions()       -> list[dict]
    get_position_by_symbol(s)  -> dict | None
    open_position(...)         -> int position_id | None
    close_position(pid, px, reason) -> dict | None
    get_closed_trades(limit)   -> list[dict]
    reset(confirm=True)
"""
from __future__ import annotations

import os
import sqlite3
from datetime import datetime
from typing import Dict, List, Optional

DB_PATH = os.path.expanduser("~/intraday_paper_trading.db")

# Separate paper capital pool for the intraday portion (kept apart from swing).
INTRADAY_CAPITAL = 100_000.0

_DB_INITIALIZED = False


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def _init_db() -> None:
    conn = _connect()
    try:
        cur = conn.cursor()
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS id_settings (
                key   TEXT PRIMARY KEY,
                value TEXT
            )
            """
        )
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS id_portfolio (
                id           INTEGER PRIMARY KEY CHECK (id = 1),
                cash         REAL NOT NULL,
                realized_pnl REAL NOT NULL DEFAULT 0,
                updated_at   TEXT
            )
            """
        )
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS id_positions (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                symbol      TEXT    NOT NULL,
                status      TEXT    NOT NULL DEFAULT 'OPEN',
                entry_price REAL    NOT NULL,
                shares      INTEGER NOT NULL,
                stop_loss   REAL,
                target      REAL,
                entry_time  TEXT,
                entry_date  TEXT,
                ics         INTEGER,
                decision    TEXT,
                setup_type  TEXT,
                sector      TEXT,
                entry_reason TEXT,
                exit_price  REAL,
                exit_time   TEXT,
                exit_reason TEXT,
                pnl         REAL,
                pnl_pct     REAL
            )
            """
        )

        # Seed initial capital + portfolio cash exactly once.
        cur.execute("SELECT value FROM id_settings WHERE key = 'initial_capital'")
        if cur.fetchone() is None:
            cur.execute(
                "INSERT INTO id_settings (key, value) VALUES ('initial_capital', ?)",
                (str(INTRADAY_CAPITAL),),
            )
        cur.execute("SELECT id FROM id_portfolio WHERE id = 1")
        if cur.fetchone() is None:
            cur.execute(
                "INSERT INTO id_portfolio (id, cash, realized_pnl, updated_at) "
                "VALUES (1, ?, 0, ?)",
                (INTRADAY_CAPITAL, datetime.now().isoformat(timespec="seconds")),
            )
        conn.commit()
    finally:
        conn.close()


def ensure_db() -> None:
    global _DB_INITIALIZED
    if not _DB_INITIALIZED:
        _init_db()
        _DB_INITIALIZED = True


def _get_initial_capital(conn: sqlite3.Connection) -> float:
    row = conn.execute(
        "SELECT value FROM id_settings WHERE key = 'initial_capital'"
    ).fetchone()
    try:
        return float(row["value"]) if row else INTRADAY_CAPITAL
    except (TypeError, ValueError):
        return INTRADAY_CAPITAL


def _live_price(symbol: str) -> Optional[float]:
    try:
        from market_data import get_ltp

        ltp = get_ltp(symbol)
        return float(ltp) if ltp is not None else None
    except Exception:
        return None


def get_open_positions() -> List[Dict]:
    ensure_db()
    conn = _connect()
    try:
        rows = conn.execute(
            "SELECT * FROM id_positions WHERE status = 'OPEN' ORDER BY id"
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def get_position_by_symbol(symbol: str) -> Optional[Dict]:
    ensure_db()
    conn = _connect()
    try:
        row = conn.execute(
            "SELECT * FROM id_positions WHERE symbol = ? AND status = 'OPEN' "
            "ORDER BY id DESC LIMIT 1",
            (symbol,),
        ).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def get_closed_trades(limit: int = 100) -> List[Dict]:
    ensure_db()
    conn = _connect()
    try:
        rows = conn.execute(
            "SELECT * FROM id_positions WHERE status = 'CLOSED' "
            "ORDER BY exit_time DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def get_portfolio_state() -> Dict:
    """Cash + open-position mark-to-market + realized P&L snapshot."""
    ensure_db()
    conn = _connect()
    try:
        prow = conn.execute(
            "SELECT cash, realized_pnl FROM id_portfolio WHERE id = 1"
        ).fetchone()
        cash = float(prow["cash"]) if prow else INTRADAY_CAPITAL
        realized_pnl = float(prow["realized_pnl"]) if prow else 0.0
        initial_capital = _get_initial_capital(conn)

        open_rows = conn.execute(
            "SELECT symbol, entry_price, shares FROM id_positions WHERE status = 'OPEN'"
        ).fetchall()
    finally:
        conn.close()

    positions_value = 0.0
    unrealized_pnl = 0.0
    for r in open_rows:
        ltp = _live_price(r["symbol"])
        px = ltp if ltp is not None else float(r["entry_price"])
        positions_value += px * int(r["shares"])
        unrealized_pnl += (px - float(r["entry_price"])) * int(r["shares"])

    total_value = cash + positions_value
    total_pnl = round(total_value - initial_capital, 2)
    return {
        "initial_capital": round(initial_capital, 2),
        "cash": round(cash, 2),
        "positions_value": round(positions_value, 2),
        "total_value": round(total_value, 2),
        "realized_pnl": round(realized_pnl, 2),
        "unrealized_pnl": round(unrealized_pnl, 2),
        "total_pnl": total_pnl,
        "total_pnl_pct": round(total_pnl / initial_capital * 100, 4) if initial_capital else 0.0,
        "open_positions": len(open_rows),
    }


def open_position(
    symbol: str,
    entry_price: float,
    shares: int,
    stop_loss: Optional[float] = None,
    target: Optional[float] = None,
    ics: Optional[int] = None,
    decision: Optional[str] = None,
    setup_type: Optional[str] = None,
    sector: Optional[str] = None,
    entry_reason: Optional[str] = None,
) -> Optional[int]:
    """Open an intraday paper position. Rejects if cost exceeds available cash."""
    ensure_db()
    shares = int(shares)
    if shares < 1 or entry_price <= 0:
        return None
    cost = entry_price * shares

    conn = _connect()
    try:
        prow = conn.execute("SELECT cash FROM id_portfolio WHERE id = 1").fetchone()
        cash = float(prow["cash"]) if prow else 0.0
        if cost > cash + 1e-6:
            return None  # insufficient intraday cash

        now = datetime.now()
        cur = conn.cursor()
        cur.execute(
            """
            INSERT INTO id_positions
                (symbol, status, entry_price, shares, stop_loss, target,
                 entry_time, entry_date, ics, decision, setup_type, sector, entry_reason)
            VALUES (?, 'OPEN', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                symbol, round(float(entry_price), 2), shares,
                round(float(stop_loss), 2) if stop_loss is not None else None,
                round(float(target), 2) if target is not None else None,
                now.isoformat(timespec="seconds"), now.date().isoformat(),
                int(ics) if ics is not None else None,
                decision, setup_type, sector, entry_reason,
            ),
        )
        position_id = cur.lastrowid
        cur.execute(
            "UPDATE id_portfolio SET cash = cash - ?, updated_at = ? WHERE id = 1",
            (cost, now.isoformat(timespec="seconds")),
        )
        conn.commit()
        return position_id
    finally:
        conn.close()


def close_position(position_id: int, exit_price: float, reason: str = "manual") -> Optional[Dict]:
    """Close an open intraday position at exit_price; realize P&L into cash."""
    ensure_db()
    conn = _connect()
    try:
        row = conn.execute(
            "SELECT * FROM id_positions WHERE id = ? AND status = 'OPEN'",
            (position_id,),
        ).fetchone()
        if row is None:
            return None

        shares = int(row["shares"])
        entry_price = float(row["entry_price"])
        exit_price = round(float(exit_price), 2)
        proceeds = exit_price * shares
        pnl = round((exit_price - entry_price) * shares, 2)
        pnl_pct = round((exit_price - entry_price) / entry_price * 100, 4) if entry_price else 0.0
        now = datetime.now().isoformat(timespec="seconds")

        cur = conn.cursor()
        cur.execute(
            """
            UPDATE id_positions
               SET status = 'CLOSED', exit_price = ?, exit_time = ?,
                   exit_reason = ?, pnl = ?, pnl_pct = ?
             WHERE id = ?
            """,
            (exit_price, now, reason, pnl, pnl_pct, position_id),
        )
        cur.execute(
            "UPDATE id_portfolio SET cash = cash + ?, realized_pnl = realized_pnl + ?, "
            "updated_at = ? WHERE id = 1",
            (proceeds, pnl, now),
        )
        conn.commit()
        return {
            "id": position_id,
            "symbol": row["symbol"],
            "shares": shares,
            "entry_price": entry_price,
            "exit_price": exit_price,
            "pnl": pnl,
            "pnl_pct": pnl_pct,
            "exit_reason": reason,
        }
    finally:
        conn.close()


def reset(confirm: bool = False) -> None:
    """Wipe all intraday positions and restore the cash pool to initial capital."""
    if not confirm:
        raise ValueError("reset() requires confirm=True")
    ensure_db()
    conn = _connect()
    try:
        cur = conn.cursor()
        cur.execute("DELETE FROM id_positions")
        cap = _get_initial_capital(conn)
        cur.execute(
            "UPDATE id_portfolio SET cash = ?, realized_pnl = 0, updated_at = ? WHERE id = 1",
            (cap, datetime.now().isoformat(timespec="seconds")),
        )
        conn.commit()
    finally:
        conn.close()


if __name__ == "__main__":
    ensure_db()
    import json

    print(json.dumps(get_portfolio_state(), indent=2))
