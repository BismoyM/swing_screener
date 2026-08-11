# ─────────────────────────────────────────────────────────────
# paper_engine.py — Data Tier: Paper Trading Engine
#
# Virtual trading platform for NSE swing trading simulation.
# Maintains all state in a dedicated SQLite database.
#
# Architecture tier: DATA (no business logic, no scoring, no indicators)
# Imports:  nothing from Analysis or Decision tiers
# Imported by: paper_risk, paper_analytics, paper_scheduler, dashboard
#
# Database: ~/swing_paper_trading.db
# Virtual capital: ₹10,00,000
#
# Tables:
#   portfolio         — current cash + equity snapshot
#   positions         — open/closed positions
#   orders            — every order event
#   signals           — every scanned signal with BUY/SKIP decision
#   exits             — every exit event (partial or full)
#   daily_snapshots   — end-of-day portfolio state
#   paper_settings    — key-value config store
# ─────────────────────────────────────────────────────────────

from __future__ import annotations

import json
import math
import os
import sqlite3
import ssl
from datetime import date, datetime
from typing import Dict, List, Optional, Tuple
import urllib.request

__all__ = [
    "PAPER_CAPITAL",
    "get_portfolio_state",
    "get_open_positions",
    "get_all_positions",
    "open_position",
    "close_position",
    "partial_close_position",
    "record_signal",
    "record_order",
    "take_daily_snapshot",
    "get_daily_snapshots",
    "get_recent_exits",
    "get_signals_today",
    "get_position_by_symbol",
    "reset_portfolio",
    "get_live_price",
    "refresh_open_position_prices",
    "mark_position_stop_updated",
    "update_trade_status",
    "get_bought_today",
    "get_sector_stock_counts",
    # Approval queue (SEMI_AUTO mode)
    "add_pending_approval",
    "get_pending_approvals",
    "update_approval_status",
    "get_pending_approval",
]

# ── Constants ──────────────────────────────────────────────────────────────────

PAPER_CAPITAL: int = 1_000_000  # ₹10,00,000 virtual capital
DB_PATH = os.path.expanduser("~/swing_paper_trading.db")

# Commission model (Zerodha NSE delivery)
BROKERAGE_PER_ORDER: float = 20.0   # ₹20 flat per order
STT_PCT: float = 0.001              # 0.1% STT on sell side (delivery)
SLIPPAGE_PCT: float = 0.001         # 0.1% assumed slippage

# ── Database ───────────────────────────────────────────────────────────────────

def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=5000")
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def _init_db() -> None:
    """Create all tables if they don't exist. Idempotent."""
    conn = _connect()
    try:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS portfolio (
                id              INTEGER PRIMARY KEY CHECK (id = 1),
                cash            REAL    NOT NULL DEFAULT 1000000,
                equity_value    REAL    NOT NULL DEFAULT 0,
                total_value     REAL    NOT NULL DEFAULT 1000000,
                total_pnl       REAL    NOT NULL DEFAULT 0,
                total_pnl_pct   REAL    NOT NULL DEFAULT 0,
                updated_at      TEXT    NOT NULL DEFAULT (datetime('now','localtime'))
            );

            INSERT OR IGNORE INTO portfolio (id, cash, equity_value, total_value)
            VALUES (1, 1000000, 0, 1000000);

            CREATE TABLE IF NOT EXISTS positions (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                symbol          TEXT    NOT NULL,
                entry_date      TEXT    NOT NULL,
                entry_price     REAL    NOT NULL,
                stop_loss       REAL    NOT NULL,
                trailing_stop   REAL,
                target_1        REAL    NOT NULL,
                target_2        REAL    NOT NULL,
                target_3        REAL,
                shares          INTEGER NOT NULL,
                shares_open     INTEGER NOT NULL,
                sector          TEXT,
                score           INTEGER,
                confidence      INTEGER,
                atr             REAL,
                market_regime   TEXT,
                setup_type      TEXT,
                entry_reason    TEXT,
                signal_id       INTEGER,
                position_value  REAL    NOT NULL,
                risk_amount     REAL    NOT NULL,
                status          TEXT    NOT NULL DEFAULT 'OPEN',
                t1_hit          INTEGER NOT NULL DEFAULT 0,
                t2_hit          INTEGER NOT NULL DEFAULT 0,
                last_price      REAL,
                unrealised_pnl  REAL,
                unrealised_pct  REAL,
                updated_at      TEXT    NOT NULL DEFAULT (datetime('now','localtime'))
            );

            CREATE TABLE IF NOT EXISTS orders (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                position_id     INTEGER,
                symbol          TEXT    NOT NULL,
                order_type      TEXT    NOT NULL,
                price           REAL    NOT NULL,
                shares          INTEGER NOT NULL,
                gross_value     REAL    NOT NULL,
                commission      REAL    NOT NULL DEFAULT 0,
                net_value       REAL    NOT NULL,
                timestamp       TEXT    NOT NULL DEFAULT (datetime('now','localtime')),
                reason          TEXT,
                status          TEXT    NOT NULL DEFAULT 'EXECUTED',
                FOREIGN KEY (position_id) REFERENCES positions(id)
            );

            CREATE TABLE IF NOT EXISTS signals (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                symbol          TEXT    NOT NULL,
                signal_date     TEXT    NOT NULL,
                score           INTEGER,
                confidence      INTEGER,
                grade           TEXT,
                entry_low       REAL,
                entry_high      REAL,
                stop_loss       REAL,
                target_1        REAL,
                target_2        REAL,
                atr             REAL,
                rr_ratio        REAL,
                sector          TEXT,
                market_regime   TEXT,
                setup_type      TEXT,
                patterns        TEXT,
                action          TEXT    NOT NULL DEFAULT 'SKIP',
                skip_reason     TEXT,
                position_id     INTEGER,
                created_at      TEXT    NOT NULL DEFAULT (datetime('now','localtime'))
            );

            CREATE TABLE IF NOT EXISTS exits (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                position_id     INTEGER NOT NULL,
                symbol          TEXT    NOT NULL,
                exit_date       TEXT    NOT NULL,
                entry_price     REAL    NOT NULL,
                exit_price      REAL    NOT NULL,
                shares_exited   INTEGER NOT NULL,
                gross_pnl       REAL    NOT NULL,
                commission      REAL    NOT NULL DEFAULT 0,
                net_pnl         REAL    NOT NULL,
                pnl_pct         REAL    NOT NULL,
                r_multiple      REAL,
                hold_days       INTEGER,
                exit_reason     TEXT    NOT NULL,
                market_regime   TEXT,
                notes           TEXT,
                created_at      TEXT    NOT NULL DEFAULT (datetime('now','localtime')),
                FOREIGN KEY (position_id) REFERENCES positions(id)
            );

            CREATE TABLE IF NOT EXISTS daily_snapshots (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                snapshot_date   TEXT    NOT NULL UNIQUE,
                cash            REAL    NOT NULL,
                equity_value    REAL    NOT NULL,
                total_value     REAL    NOT NULL,
                daily_pnl       REAL    NOT NULL DEFAULT 0,
                daily_pnl_pct   REAL    NOT NULL DEFAULT 0,
                total_pnl       REAL    NOT NULL DEFAULT 0,
                total_pnl_pct   REAL    NOT NULL DEFAULT 0,
                n_open          INTEGER NOT NULL DEFAULT 0,
                created_at      TEXT    NOT NULL DEFAULT (datetime('now','localtime'))
            );

            CREATE TABLE IF NOT EXISTS paper_settings (
                key     TEXT PRIMARY KEY,
                value   TEXT NOT NULL,
                updated_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
            );

            CREATE TABLE IF NOT EXISTS pending_approvals (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                symbol          TEXT    NOT NULL,
                action          TEXT    NOT NULL DEFAULT 'BUY',
                shares          INTEGER NOT NULL,
                entry_price     REAL    NOT NULL,
                stop_loss       REAL    NOT NULL,
                target_1        REAL    NOT NULL,
                target_2        REAL    NOT NULL,
                score           INTEGER,
                confidence      INTEGER,
                sector          TEXT,
                setup_type      TEXT,
                market_regime   TEXT,
                entry_reason    TEXT,
                signal_data     TEXT,
                status          TEXT    NOT NULL DEFAULT 'PENDING',
                decided_at      TEXT,
                created_at      TEXT    NOT NULL DEFAULT (datetime('now','localtime'))
            );

            CREATE INDEX IF NOT EXISTS idx_positions_status
                ON positions(status);

            CREATE INDEX IF NOT EXISTS idx_positions_symbol
                ON positions(symbol);

            CREATE INDEX IF NOT EXISTS idx_signals_symbol_date
                ON signals(symbol, signal_date);

            CREATE INDEX IF NOT EXISTS idx_orders_position_id
                ON orders(position_id);

            CREATE INDEX IF NOT EXISTS idx_orders_symbol
                ON orders(symbol);

            CREATE INDEX IF NOT EXISTS idx_exits_symbol
                ON exits(symbol);
        """)
        conn.execute(
            "INSERT OR IGNORE INTO paper_settings (key, value) VALUES (?, ?)",
            ("initial_capital", str(PAPER_CAPITAL)),
        )
        conn.commit()
        _migrate_db(conn)
    finally:
        conn.close()


def _migrate_db(conn: sqlite3.Connection) -> None:
    """Idempotent schema migrations — safe to run on every startup."""
    existing = {r[1] for r in conn.execute("PRAGMA table_info(positions)")}

    if 'trailing_stop' not in existing:
        conn.execute("ALTER TABLE positions ADD COLUMN trailing_stop REAL")

    # Trade status lifecycle: NEW → ACTIVE → HOLDING → PARTIAL_EXIT → TRAILING → CLOSED
    if 'trade_status' not in existing:
        conn.execute("ALTER TABLE positions ADD COLUMN trade_status TEXT DEFAULT 'NEW'")
        # Back-fill existing open positions to ACTIVE
        conn.execute(
            "UPDATE positions SET trade_status='ACTIVE' WHERE status='OPEN' AND trade_status IS NULL"
        )
        conn.execute(
            "UPDATE positions SET trade_status='CLOSED' WHERE status='CLOSED' AND trade_status IS NULL"
        )

    if 'strategy_version' not in existing:
        conn.execute("ALTER TABLE positions ADD COLUMN strategy_version TEXT")

    if 'holding_notes' not in existing:
        conn.execute("ALTER TABLE positions ADD COLUMN holding_notes TEXT")

    conn.commit()


_DB_INITIALIZED = False


def _ensure_db() -> None:
    """Call _init_db() exactly once per process lifetime."""
    global _DB_INITIALIZED
    if not _DB_INITIALIZED:
        _init_db()
        _DB_INITIALIZED = True


# Ensure DB exists on import
_ensure_db()


# ── Live Price ─────────────────────────────────────────────────────────────────

def get_live_price(symbol: str) -> Optional[float]:
    """
    Fetch latest price for an NSE symbol.

    Uses market_data layer (Angel One real-time if configured, else yfinance ~1-min).
    """
    try:
        from market_data import get_ltp
        return get_ltp(symbol)
    except Exception:
        pass
    # Last-resort fallback: direct Yahoo Finance v8 REST
    try:
        url = f"https://query2.finance.yahoo.com/v8/finance/chart/{symbol}.NS?interval=1m&range=1d"
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, context=ctx, timeout=8) as resp:
            data = json.loads(resp.read())
        price = data["chart"]["result"][0]["meta"]["regularMarketPrice"]
        return float(price) if price else None
    except Exception:
        return None


# ── Portfolio ──────────────────────────────────────────────────────────────────

def _get_initial_capital(conn: sqlite3.Connection) -> float:
    """Return configured initial capital, falling back to PAPER_CAPITAL."""
    try:
        row = conn.execute(
            "SELECT value FROM paper_settings WHERE key='initial_capital'"
        ).fetchone()
        if row and row[0] is not None:
            return float(row[0])
    except Exception:
        pass
    return float(PAPER_CAPITAL)


def get_portfolio_state() -> Dict:
    """
    Returns current virtual portfolio state.
    Recomputes and persists equity_value / total_value from open positions.
    """
    conn = _connect()
    try:
        row = conn.execute("SELECT * FROM portfolio WHERE id=1").fetchone()
        state = dict(row) if row else {
            "cash": float(PAPER_CAPITAL), "equity_value": 0.0,
            "total_value": float(PAPER_CAPITAL), "total_pnl": 0.0,
            "total_pnl_pct": 0.0,
        }
        state.update(_recalculate_portfolio_totals(conn))
        conn.commit()
        positions = [
            dict(r) for r in conn.execute(
                "SELECT * FROM positions WHERE status='OPEN' ORDER BY entry_date DESC"
            ).fetchall()
        ]
        state["n_positions"] = len(positions)
        capital_base = _get_initial_capital(conn)
        state["capital_deployed_pct"] = (
            round(state["equity_value"] / capital_base * 100, 1) if capital_base else 0.0
        )
        return state
    finally:
        conn.close()


def _update_portfolio_cash(conn: sqlite3.Connection, cash_delta: float) -> None:
    """Adjust cash by delta (positive = add cash, negative = spend cash)."""
    conn.execute(
        "UPDATE portfolio SET cash = cash + ?, updated_at = datetime('now','localtime') WHERE id=1",
        (cash_delta,)
    )


def _recalculate_portfolio_totals(conn: sqlite3.Connection) -> Dict:
    """Persist portfolio equity / total / P&L from current open positions."""
    row = conn.execute("SELECT cash FROM portfolio WHERE id=1").fetchone()
    cash = float(row["cash"]) if row else float(PAPER_CAPITAL)
    eq_row = conn.execute(
        """SELECT COALESCE(SUM(COALESCE(last_price, entry_price) * shares_open), 0) AS equity
           FROM positions
           WHERE status='OPEN'"""
    ).fetchone()
    equity = float(eq_row["equity"]) if eq_row else 0.0
    initial_capital = _get_initial_capital(conn)
    total_value = round(cash + equity, 2)
    total_pnl = round(total_value - initial_capital, 2)
    total_pnl_pct = round(total_pnl / initial_capital * 100, 4) if initial_capital else 0.0
    conn.execute(
        """UPDATE portfolio
           SET equity_value=?, total_value=?, total_pnl=?, total_pnl_pct=?,
               updated_at=datetime('now','localtime')
           WHERE id=1""",
        (round(equity, 2), total_value, total_pnl, total_pnl_pct)
    )
    return {
        "cash": round(cash, 2),
        "equity_value": round(equity, 2),
        "total_value": total_value,
        "total_pnl": total_pnl,
        "total_pnl_pct": total_pnl_pct,
    }


def refresh_open_position_prices() -> int:
    """
    Refresh all open-position prices from the live market-data layer.

    Also persists position_value and portfolio totals so the DB remains in sync
    even before the scheduler runs again.
    """
    positions = get_open_positions()
    updated = 0
    for pos in positions:
        price = get_live_price(pos["symbol"])
        if price is None:
            continue
        update_position_price(pos["id"], float(price))
        updated += 1

    conn = _connect()
    try:
        _recalculate_portfolio_totals(conn)
        conn.commit()
    finally:
        conn.close()
    return updated


# ── Positions ──────────────────────────────────────────────────────────────────

def get_open_positions() -> List[Dict]:
    """Return all OPEN positions, most recent first."""
    conn = _connect()
    try:
        rows = conn.execute(
            "SELECT * FROM positions WHERE status='OPEN' ORDER BY entry_date DESC"
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def get_all_positions(limit: int = 200) -> List[Dict]:
    """Return all positions (open + closed), most recent first."""
    conn = _connect()
    try:
        rows = conn.execute(
            "SELECT * FROM positions ORDER BY entry_date DESC LIMIT ?", (limit,)
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def get_position_by_symbol(symbol: str) -> Optional[Dict]:
    """Return the open position for a symbol, or None."""
    conn = _connect()
    try:
        row = conn.execute(
            "SELECT * FROM positions WHERE symbol=? AND status='OPEN'", (symbol,)
        ).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def open_position(
    symbol: str,
    entry_price: float,
    stop_loss: float,
    target_1: float,
    target_2: float,
    shares: int,
    sector: str = None,
    score: int = None,
    confidence: int = None,
    atr: float = None,
    market_regime: str = None,
    setup_type: str = None,
    entry_reason: str = None,
    target_3: float = None,
    signal_id: int = None,
    strategy_version: str = None,
) -> Dict:
    """
    Open a new paper position.
    Deducts position value from cash.
    Returns the created position dict.
    """
    risk_per_share = entry_price - stop_loss
    position_value = round(entry_price * shares, 2)
    risk_amount = round(risk_per_share * shares, 2)

    # Apply slippage (assume we buy slightly above signal price)
    exec_price = round(entry_price * (1 + SLIPPAGE_PCT), 2)
    exec_value = round(exec_price * shares, 2)
    commission = round(BROKERAGE_PER_ORDER, 2)
    net_cost = round(exec_value + commission, 2)

    today = date.today().isoformat()

    conn = _connect()
    try:
        existing = conn.execute(
            "SELECT id FROM positions WHERE symbol=? AND status='OPEN'", (symbol,)
        ).fetchone()
        if existing:
            print(f"[paper_engine] Position for {symbol} already OPEN (id={existing['id']}), skipping")
            return None

        cur = conn.execute(
            """INSERT INTO positions
               (symbol, entry_date, entry_price, stop_loss, target_1, target_2, target_3,
                shares, shares_open, sector, score, confidence, atr, market_regime,
                setup_type, entry_reason, signal_id, position_value, risk_amount,
                last_price, unrealised_pnl, unrealised_pct, strategy_version)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (symbol, today, exec_price, stop_loss, target_1, target_2, target_3,
             shares, shares, sector, score, confidence, atr, market_regime,
             setup_type, entry_reason, signal_id, exec_value, risk_amount,
             exec_price, 0.0, 0.0, strategy_version)
        )
        position_id = cur.lastrowid

        # Record buy order
        conn.execute(
            """INSERT INTO orders
               (position_id, symbol, order_type, price, shares, gross_value, commission, net_value, reason)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            (position_id, symbol, "BUY", exec_price, shares, exec_value, commission, net_cost, entry_reason)
        )

        # Deduct from cash
        _update_portfolio_cash(conn, -net_cost)
        _recalculate_portfolio_totals(conn)
        conn.commit()

        row = conn.execute("SELECT * FROM positions WHERE id=?", (position_id,)).fetchone()
        return dict(row) if row else {}
    finally:
        conn.close()


def close_position(
    position_id: int,
    exit_price: float,
    exit_reason: str,
    market_regime: str = None,
    notes: str = None,
) -> Dict:
    """
    Fully close an open position.
    Adds proceeds to cash.
    Returns exit record dict.
    """
    conn = _connect()
    try:
        pos = conn.execute("SELECT * FROM positions WHERE id=?", (position_id,)).fetchone()
        if not pos or pos["status"] != "OPEN":
            return {}

        pos = dict(pos)
        shares_open = pos["shares_open"]

        # Apply slippage (sell slightly below market)
        exec_price = round(exit_price * (1 - SLIPPAGE_PCT), 2)
        exec_value = round(exec_price * shares_open, 2)
        commission = round(BROKERAGE_PER_ORDER, 2)
        stt = round(exec_value * STT_PCT, 2)
        total_cost = commission + stt
        proceeds = round(exec_value - total_cost, 2)

        entry_price = pos["entry_price"]
        gross_pnl = round((exec_price - entry_price) * shares_open, 2)
        net_pnl = round(gross_pnl - total_cost, 2)
        pnl_pct = round((exec_price - entry_price) / entry_price * 100, 2)
        risk = entry_price - pos["stop_loss"]
        r_multiple = round((exec_price - entry_price) / risk, 2) if risk > 0 else None

        today = date.today().isoformat()
        entry_date = pos["entry_date"]
        hold_days = _days_between(entry_date, today)

        # Record exit
        cur = conn.execute(
            """INSERT INTO exits
               (position_id, symbol, exit_date, entry_price, exit_price, shares_exited,
                gross_pnl, commission, net_pnl, pnl_pct, r_multiple, hold_days,
                exit_reason, market_regime, notes)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (position_id, pos["symbol"], today, entry_price, exec_price, shares_open,
             gross_pnl, total_cost, net_pnl, pnl_pct, r_multiple, hold_days,
             exit_reason, market_regime, notes)
        )
        exit_id = cur.lastrowid

        # Record sell order
        conn.execute(
            """INSERT INTO orders
               (position_id, symbol, order_type, price, shares, gross_value, commission, net_value, reason)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            (position_id, pos["symbol"], "SELL", exec_price, shares_open, exec_value, total_cost, proceeds, exit_reason)
        )

        # Update position to CLOSED
        conn.execute(
            """UPDATE positions SET status='CLOSED', shares_open=0, last_price=?,
               unrealised_pnl=0, unrealised_pct=0, updated_at=datetime('now','localtime')
               WHERE id=?""",
            (exec_price, position_id)
        )

        # Add proceeds to cash
        _update_portfolio_cash(conn, proceeds)
        _recalculate_portfolio_totals(conn)
        conn.commit()

        row = conn.execute("SELECT * FROM exits WHERE id=?", (exit_id,)).fetchone()
        return dict(row) if row else {}
    finally:
        conn.close()


def partial_close_position(
    position_id: int,
    exit_price: float,
    shares_to_exit: int,
    exit_reason: str,
    update_stop: float = None,
    market_regime: str = None,
) -> Dict:
    """
    Partially close a position (e.g., take profit at T1, trail remaining).
    If shares_to_exit == shares_open, delegates to close_position().
    """
    conn = _connect()
    try:
        pos = conn.execute("SELECT * FROM positions WHERE id=?", (position_id,)).fetchone()
        if not pos or pos["status"] != "OPEN":
            return {}
        pos = dict(pos)

        if shares_to_exit >= pos["shares_open"]:
            conn.close()
            return close_position(position_id, exit_price, exit_reason, market_regime)

        exec_price = round(exit_price * (1 - SLIPPAGE_PCT), 2)
        exec_value = round(exec_price * shares_to_exit, 2)
        commission = round(BROKERAGE_PER_ORDER, 2)
        stt = round(exec_value * STT_PCT, 2)
        total_cost = commission + stt
        proceeds = round(exec_value - total_cost, 2)

        entry_price = pos["entry_price"]
        gross_pnl = round((exec_price - entry_price) * shares_to_exit, 2)
        net_pnl = round(gross_pnl - total_cost, 2)
        pnl_pct = round((exec_price - entry_price) / entry_price * 100, 2)
        risk = entry_price - pos["stop_loss"]
        r_multiple = round((exec_price - entry_price) / risk, 2) if risk > 0 else None

        today = date.today().isoformat()
        hold_days = _days_between(pos["entry_date"], today)
        new_shares_open = pos["shares_open"] - shares_to_exit

        # Determine if T1 or T2 hit for tracking
        t1_hit = pos["t1_hit"]
        t2_hit = pos["t2_hit"]
        if "T1" in exit_reason.upper():
            t1_hit = 1
        if "T2" in exit_reason.upper():
            t2_hit = 1

        # Record partial exit
        cur = conn.execute(
            """INSERT INTO exits
               (position_id, symbol, exit_date, entry_price, exit_price, shares_exited,
                gross_pnl, commission, net_pnl, pnl_pct, r_multiple, hold_days,
                exit_reason, market_regime)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (position_id, pos["symbol"], today, entry_price, exec_price, shares_to_exit,
             gross_pnl, total_cost, net_pnl, pnl_pct, r_multiple, hold_days,
             exit_reason, market_regime)
        )
        exit_id = cur.lastrowid

        # Record sell order
        conn.execute(
            """INSERT INTO orders
               (position_id, symbol, order_type, price, shares, gross_value, commission, net_value, reason)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            (position_id, pos["symbol"], "PARTIAL_SELL", exec_price, shares_to_exit,
             exec_value, total_cost, proceeds, exit_reason)
        )

        # Update position
        new_stop = update_stop if update_stop else pos["stop_loss"]
        conn.execute(
            """UPDATE positions SET shares_open=?, stop_loss=?, trailing_stop=?,
               t1_hit=?, t2_hit=?, status='OPEN',
               updated_at=datetime('now','localtime') WHERE id=?""",
            (new_shares_open, new_stop, new_stop, t1_hit, t2_hit, position_id)
        )

        # Return cash
        _update_portfolio_cash(conn, proceeds)
        _recalculate_portfolio_totals(conn)
        conn.commit()

        row = conn.execute("SELECT * FROM exits WHERE id=?", (exit_id,)).fetchone()
        return dict(row) if row else {}
    finally:
        conn.close()


def mark_position_stop_updated(position_id: int, new_stop: float) -> None:
    """Update the trailing stop loss on an open position."""
    conn = _connect()
    try:
        conn.execute(
            "UPDATE positions SET stop_loss=?, trailing_stop=?, updated_at=datetime('now','localtime') WHERE id=?",
            (new_stop, new_stop, position_id)
        )
        conn.commit()
    finally:
        conn.close()


def update_position_price(position_id: int, current_price: float) -> None:
    """Refresh last_price and unrealised P&L for an open position."""
    conn = _connect()
    try:
        pos = conn.execute("SELECT * FROM positions WHERE id=?", (position_id,)).fetchone()
        if not pos:
            return
        pos = dict(pos)
        entry = pos["entry_price"]
        shares = pos["shares_open"]
        pnl = round((current_price - entry) * shares, 2)
        pnl_pct = round((current_price - entry) / entry * 100, 2)
        position_value = round(current_price * shares, 2)
        conn.execute(
            """UPDATE positions SET last_price=?, unrealised_pnl=?, unrealised_pct=?,
               position_value=?,
               updated_at=datetime('now','localtime') WHERE id=?""",
            (round(current_price, 2), pnl, pnl_pct, position_value, position_id)
        )
        _recalculate_portfolio_totals(conn)
        conn.commit()
    finally:
        conn.close()


# ── Signals ────────────────────────────────────────────────────────────────────

def record_signal(
    symbol: str,
    score: int,
    confidence: int,
    grade: str,
    entry_low: float,
    entry_high: float,
    stop_loss: float,
    target_1: float,
    target_2: float,
    atr: float,
    sector: str,
    market_regime: str,
    setup_type: str,
    patterns: List[str],
    action: str,
    skip_reason: str = None,
    position_id: int = None,
) -> int:
    """Record a scanned signal. Returns the signal ID."""
    today = date.today().isoformat()
    rr = round((target_2 - entry_high) / (entry_high - stop_loss), 2) if (entry_high - stop_loss) > 0 else 0

    conn = _connect()
    try:
        cur = conn.execute(
            """INSERT OR IGNORE INTO signals
               (symbol, signal_date, score, confidence, grade, entry_low, entry_high,
                stop_loss, target_1, target_2, atr, rr_ratio, sector, market_regime,
                setup_type, patterns, action, skip_reason, position_id)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (symbol, today, score, confidence, grade, entry_low, entry_high,
             stop_loss, target_1, target_2, atr, rr,
             sector, market_regime, setup_type, json.dumps(patterns),
             action, skip_reason, position_id)
        )
        sig_id = cur.lastrowid
        conn.commit()
        return sig_id
    finally:
        conn.close()


def record_order(
    symbol: str,
    order_type: str,
    price: float,
    shares: int,
    reason: str = None,
    position_id: int = None,
) -> None:
    """Record an order event (utility for external callers)."""
    gross = round(price * shares, 2)
    commission = round(BROKERAGE_PER_ORDER, 2)
    net = round(gross + commission if order_type == "BUY" else gross - commission, 2)
    conn = _connect()
    try:
        conn.execute(
            """INSERT INTO orders
               (position_id, symbol, order_type, price, shares, gross_value, commission, net_value, reason)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            (position_id, symbol, order_type, price, shares, gross, commission, net, reason)
        )
        conn.commit()
    finally:
        conn.close()


def get_signals_today() -> List[Dict]:
    """Return all signals generated today."""
    today = date.today().isoformat()
    conn = _connect()
    try:
        rows = conn.execute(
            "SELECT * FROM signals WHERE signal_date=? ORDER BY score DESC", (today,)
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


# ── Daily Snapshots ────────────────────────────────────────────────────────────

def take_daily_snapshot() -> Dict:
    """
    Record end-of-day portfolio state.
    Should be called at market close (~3:30 PM).
    """
    state = get_portfolio_state()
    today = date.today().isoformat()

    # Get yesterday's snapshot for daily P&L
    conn = _connect()
    try:
        prev = conn.execute(
            "SELECT total_value FROM daily_snapshots ORDER BY snapshot_date DESC LIMIT 1"
        ).fetchone()
        prev_value = dict(prev)["total_value"] if prev else float(PAPER_CAPITAL)

        total_value = state["total_value"]
        daily_pnl = round(total_value - prev_value, 2)
        daily_pnl_pct = round(daily_pnl / prev_value * 100, 2) if prev_value else 0
        total_pnl = round(total_value - PAPER_CAPITAL, 2)
        total_pnl_pct = round(total_pnl / PAPER_CAPITAL * 100, 2)

        conn.execute(
            """INSERT OR REPLACE INTO daily_snapshots
               (snapshot_date, cash, equity_value, total_value, daily_pnl, daily_pnl_pct,
                total_pnl, total_pnl_pct, n_open)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            (today, state["cash"], state["equity_value"], total_value,
             daily_pnl, daily_pnl_pct, total_pnl, total_pnl_pct,
             state["n_positions"])
        )
        conn.commit()

        return {
            "date": today,
            "total_value": total_value,
            "daily_pnl": daily_pnl,
            "daily_pnl_pct": daily_pnl_pct,
            "total_pnl": total_pnl,
            "total_pnl_pct": total_pnl_pct,
        }
    finally:
        conn.close()


def get_daily_snapshots(days: int = 90) -> List[Dict]:
    """Return recent daily snapshots for equity curve."""
    conn = _connect()
    try:
        rows = conn.execute(
            "SELECT * FROM daily_snapshots ORDER BY snapshot_date ASC LIMIT ?", (days,)
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def get_recent_exits(limit: int = 50) -> List[Dict]:
    """Return recent exit records, most recent first."""
    conn = _connect()
    try:
        rows = conn.execute(
            "SELECT * FROM exits ORDER BY exit_date DESC, created_at DESC LIMIT ?", (limit,)
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


# ── Settings ───────────────────────────────────────────────────────────────────

def get_setting(key: str, default: str = None) -> Optional[str]:
    conn = _connect()
    try:
        row = conn.execute("SELECT value FROM paper_settings WHERE key=?", (key,)).fetchone()
        return row["value"] if row else default
    finally:
        conn.close()


def set_setting(key: str, value: str) -> None:
    conn = _connect()
    try:
        conn.execute(
            "INSERT OR REPLACE INTO paper_settings (key, value, updated_at) VALUES (?,?,datetime('now','localtime'))",
            (key, str(value))
        )
        conn.commit()
    finally:
        conn.close()


# ── Reset ──────────────────────────────────────────────────────────────────────

def reset_portfolio(confirm: bool = False) -> None:
    """
    DANGER: Wipes all paper trading data and resets to fresh ₹10L.
    Requires explicit confirm=True.
    """
    if not confirm:
        raise ValueError("Pass confirm=True to reset paper portfolio. This cannot be undone.")
    conn = _connect()
    try:
        conn.executescript("""
            DELETE FROM exits;
            DELETE FROM orders;
            DELETE FROM signals;
            DELETE FROM positions;
            DELETE FROM daily_snapshots;
            UPDATE portfolio SET cash=1000000, equity_value=0, total_value=1000000,
                                 total_pnl=0, total_pnl_pct=0,
                                 updated_at=datetime('now','localtime')
            WHERE id=1;
        """)
        conn.execute(
            "INSERT OR REPLACE INTO paper_settings (key, value, updated_at) VALUES (?,?,datetime('now','localtime'))",
            ("initial_capital", str(PAPER_CAPITAL))
        )
        conn.commit()
    finally:
        conn.close()


# ── Helpers ────────────────────────────────────────────────────────────────────

def _days_between(date_str_a: str, date_str_b: str) -> int:
    try:
        a = datetime.strptime(date_str_a, "%Y-%m-%d").date()
        b = datetime.strptime(date_str_b, "%Y-%m-%d").date()
        return abs((b - a).days)
    except Exception:
        return 0


# ── Approval Queue (SEMI_AUTO mode) ───────────────────────────────────────────

def add_pending_approval(req: object) -> int:
    """
    Queue an OrderRequest for manual approval (SEMI_AUTO mode).
    Returns the approval ID.
    """
    import json as _json

    # Serialize the full OrderRequest as JSON for later reconstruction
    try:
        signal_data = _json.dumps({
            "symbol":          req.symbol,
            "shares":          req.shares,
            "entry_price":     req.entry_price,
            "stop_loss":       req.stop_loss,
            "target_1":        req.target_1,
            "target_2":        req.target_2,
            "target_3":        req.target_3,
            "sector":          req.sector,
            "score":           req.score,
            "confidence":      req.confidence,
            "atr":             req.atr,
            "market_regime":   req.market_regime,
            "setup_type":      req.setup_type,
            "entry_reason":    req.entry_reason,
            "strategy_version": req.strategy_version,
            "score_components": req.score_components,
            "patterns":        req.patterns,
            "candlestick_pats": req.candlestick_pats,
        })
    except Exception:
        signal_data = "{}"

    conn = _connect()
    try:
        cur = conn.execute(
            """INSERT INTO pending_approvals
               (symbol, action, shares, entry_price, stop_loss, target_1, target_2,
                score, confidence, sector, setup_type, market_regime,
                entry_reason, signal_data)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                req.symbol, "BUY", req.shares, req.entry_price, req.stop_loss,
                req.target_1, req.target_2, req.score, req.confidence,
                req.sector, req.setup_type, req.market_regime,
                req.entry_reason, signal_data,
            ),
        )
        conn.commit()
        return cur.lastrowid
    finally:
        conn.close()


def get_pending_approvals(status: str = "PENDING") -> List[Dict]:
    """Return all approvals with the given status (default: PENDING)."""
    conn = _connect()
    try:
        rows = conn.execute(
            "SELECT * FROM pending_approvals WHERE status=? ORDER BY created_at DESC",
            (status,),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def get_pending_approval(approval_id: int) -> Optional[Dict]:
    """Return a single approval by ID, or None."""
    conn = _connect()
    try:
        row = conn.execute(
            "SELECT * FROM pending_approvals WHERE id=?", (approval_id,)
        ).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def update_approval_status(approval_id: int, status: str) -> None:
    """Update approval status to APPROVED, REJECTED, or FAILED."""
    conn = _connect()
    try:
        conn.execute(
            "UPDATE pending_approvals SET status=?, decided_at=datetime('now','localtime') "
            "WHERE id=?",
            (status, approval_id),
        )
        conn.commit()
    finally:
        conn.close()


# ── Trade Status ───────────────────────────────────────────────────────────────

def update_trade_status(position_id: int, new_status: str, notes: str = None) -> None:
    """
    Update the lifecycle status of a position.

    Status flow: NEW → ACTIVE → HOLDING → PARTIAL_EXIT → TRAILING → CLOSED
    """
    conn = _connect()
    try:
        conn.execute(
            "UPDATE positions SET trade_status=?, holding_notes=?, "
            "updated_at=datetime('now','localtime') WHERE id=?",
            (new_status, notes, position_id),
        )
        conn.commit()
    finally:
        conn.close()


# ── Bought Today ───────────────────────────────────────────────────────────────

def get_bought_today() -> List[str]:
    """
    Return symbols of stocks for which a BUY order was placed today.
    Used to prevent same-day duplicate entries.
    """
    today = date.today().isoformat()
    conn = _connect()
    try:
        rows = conn.execute(
            "SELECT DISTINCT symbol FROM orders "
            "WHERE order_type='BUY' AND date(timestamp)=?",
            (today,),
        ).fetchall()
        return [r[0] for r in rows]
    finally:
        conn.close()


# ── Sector Stock Counts ────────────────────────────────────────────────────────

def get_sector_stock_counts() -> Dict[str, int]:
    """
    Return {sector: num_open_positions} for all open positions.
    Used to enforce max N stocks per sector (vs pure % cap).
    """
    conn = _connect()
    try:
        rows = conn.execute(
            "SELECT sector, COUNT(*) FROM positions WHERE status='OPEN' GROUP BY sector"
        ).fetchall()
        return {(r[0] or "Unknown"): r[1] for r in rows}
    finally:
        conn.close()
