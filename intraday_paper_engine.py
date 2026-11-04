"""
intraday_paper_engine.py — Self-contained INTRADAY paper-trading ledger.

This is a deliberately isolated module: it owns its OWN SQLite database
(~/intraday_paper_trading.db) and its OWN capital pool (₹2,00,000 by default),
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

import json
import os
import sqlite3
import sys
from datetime import datetime
from typing import Dict, List, Optional

# Force UTF-8 stdout/stderr on Windows for the same reason as the runner/entry
# scripts (₹ formatting when this module is invoked directly via __main__).
if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

DB_PATH = os.path.expanduser("~/intraday_paper_trading.db")

# Separate paper capital pool for the intraday portion (kept apart from swing).
INTRADAY_CAPITAL = 200_000.0

_DB_INITIALIZED = False

# ── Intraday NSE equity charge rates (2026) ────────────────────────────────
# Source: Zerodha charges page + Finance Act 2020 stamp duty schedule
# These differ from delivery rates in charges.py:
#   STT:        0.025% sell-side only   (delivery: 0.1% sell-side)
#   Stamp duty: 0.003% buy-side only    (delivery: 0.015% buy-side)
#   No DP charge                        (delivery: ₹15.93/scrip)
_INTR_BROKERAGE_PCT   = 0.0003       # 0.03% per order, capped at ₹20
_INTR_BROKERAGE_MAX   = 20.0         # ₹20 cap per order (Zerodha/Angel One flat)
_INTR_STT_PCT         = 0.00025      # 0.025% on sell value only
_INTR_EXCHANGE_PCT    = 0.0000325    # 0.00325% on turnover (NSE equity)
_INTR_IPFT_PCT        = 0.000001     # 0.0001% on turnover
_INTR_GST_PCT         = 0.18         # 18% on (brokerage + exchange + IPFT)
_INTR_SEBI_PCT        = 0.000001     # ₹10/crore = 0.000001 on turnover
_INTR_STAMP_PCT       = 0.00003      # 0.003% on buy value only


def calculate_intraday_charges(
    entry_price: float, exit_price: float, shares: int
) -> Dict:
    """
    Compute all NSE intraday equity charges for a round-trip trade.

    Returns a dict with each charge component and 'total'.
    Brokerage is capped at ₹20 per order (Zerodha/Angel One style).
    STT applies on sell side only at 0.025% (intraday, not delivery 0.1%).
    Stamp duty on buy side only at 0.003% (intraday, not delivery 0.015%).
    No DP charge (intraday positions never debit the demat account).
    """
    shares = int(shares)
    entry_value = entry_price * shares
    exit_value  = exit_price  * shares
    turnover    = entry_value + exit_value

    brokerage_buy  = min(_INTR_BROKERAGE_PCT * entry_value, _INTR_BROKERAGE_MAX)
    brokerage_sell = min(_INTR_BROKERAGE_PCT * exit_value,  _INTR_BROKERAGE_MAX)
    brokerage      = brokerage_buy + brokerage_sell

    stt             = _INTR_STT_PCT      * exit_value   # sell side only
    exchange_charge = _INTR_EXCHANGE_PCT * turnover
    ipft            = _INTR_IPFT_PCT     * turnover
    sebi_fee        = _INTR_SEBI_PCT     * turnover
    stamp_duty      = _INTR_STAMP_PCT    * entry_value  # buy side only
    gst             = _INTR_GST_PCT      * (brokerage + exchange_charge + ipft)

    total = brokerage + stt + exchange_charge + ipft + sebi_fee + stamp_duty + gst

    return {
        "entry_value":     round(entry_value,     2),
        "exit_value":      round(exit_value,      2),
        "turnover":        round(turnover,         2),
        "brokerage_buy":   round(brokerage_buy,   4),
        "brokerage_sell":  round(brokerage_sell,  4),
        "brokerage":       round(brokerage,        4),
        "stt":             round(stt,              4),
        "exchange_charge": round(exchange_charge,  4),
        "ipft":            round(ipft,             4),
        "sebi_fee":        round(sebi_fee,         4),
        "stamp_duty":      round(stamp_duty,       4),
        "gst":             round(gst,              4),
        "total":           round(total,            4),
    }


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
                id             INTEGER PRIMARY KEY AUTOINCREMENT,
                symbol         TEXT    NOT NULL,
                status         TEXT    NOT NULL DEFAULT 'OPEN',
                entry_price    REAL    NOT NULL,
                shares         INTEGER NOT NULL,
                stop_loss      REAL,
                initial_stop_loss REAL,
                target         REAL,
                entry_time     TEXT,
                entry_date     TEXT,
                ics            INTEGER,
                decision       TEXT,
                setup_type     TEXT,
                sector         TEXT,
                entry_reason   TEXT,
                exit_price     REAL,
                exit_time      TEXT,
                exit_reason    TEXT,
                pnl            REAL,
                pnl_pct        REAL,
                gross_pnl      REAL,
                net_pnl        REAL,
                charges_total  REAL,
                charges_detail TEXT
            )
            """
        )
        # Migrate existing DBs: add charge columns if absent.
        # initial_stop_loss preserves the entry-time stop. `stop_loss` is mutated by
        # the trailing ratchet, so it is NOT the original risk — any analysis using
        # (entry_price - stop_loss) after the fact is circular: winners trail into
        # profit and appear to have had a tiny/negative stop distance.
        for _col, _typedef in [
            ("gross_pnl",      "REAL"),
            ("net_pnl",        "REAL"),
            ("charges_total",  "REAL"),
            ("charges_detail", "TEXT"),
            ("initial_stop_loss", "REAL"),
            # when `stop_loss` last changed (entry, or each ratchet move). The monitor
            # tests a stop only against prices printed AFTER it took effect -- testing a
            # raised stop against earlier lows books false stop-outs.
            ("stop_updated_at", "TEXT"),
        ]:
            try:
                cur.execute(f"ALTER TABLE id_positions ADD COLUMN {_col} {_typedef}")
            except sqlite3.OperationalError:
                pass  # column already exists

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


def _expected_db_beside_repo() -> str:
    """Where the DB lives when HOME is set the way systemd/cron set it."""
    repo_parent = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(repo_parent, "intraday_paper_trading.db")


def _warn_if_db_path_looks_wrong() -> Optional[str]:
    """Catch the wrong-HOME misconfiguration before it silently splits the dataset.

    DB_PATH comes from expanduser("~"). systemd units and the crontab set
    HOME=<repo parent>, but an interactive shell defaults to /root — in which case
    this module quietly CREATES a second, empty database rather than failing. That
    has already happened once (a stray empty DB under /root) and it is invisible:
    the process runs fast and returns confident, wrong numbers.

    Only warns when the DB is missing here AND an existing one sits beside the
    repo, so a genuine first run stays silent. Returns the message (for tests).
    """
    if os.path.exists(DB_PATH):
        return None
    sibling = _expected_db_beside_repo()
    if not os.path.exists(sibling):
        return None
    if os.path.abspath(sibling) == os.path.abspath(DB_PATH):
        return None
    msg = (
        "WRONG HOME: about to create a NEW EMPTY database at %s, but the real one "
        "is at %s. Re-run with HOME=%s — otherwise this process reads an empty "
        "dataset and every number it reports will be wrong."
        % (DB_PATH, sibling, os.path.dirname(sibling))
    )
    print("WARNING: " + msg, file=sys.stderr)
    return msg


def ensure_db() -> None:
    global _DB_INITIALIZED
    if not _DB_INITIALIZED:
        _warn_if_db_path_looks_wrong()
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

        # Daily P&L computed from the full DB — not the truncated closed-trades list
        today_str = datetime.now().date().isoformat()
        day_rows = conn.execute(
            """
            SELECT date(exit_time) AS d, SUM(pnl) AS dpnl, COUNT(*) AS n
            FROM id_positions
            WHERE status = 'CLOSED' AND exit_time IS NOT NULL
            GROUP BY date(exit_time)
            ORDER BY d DESC
            LIMIT 7
            """,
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

    # Build per-day summary from full history
    daily = [{"date": r["d"], "pnl": round(float(r["dpnl"] or 0), 2), "n": int(r["n"])} for r in day_rows]
    today_day  = next((d for d in daily if d["date"] == today_str), {"pnl": 0.0, "n": 0})
    prev_days  = [d for d in daily if d["date"] < today_str]
    prev_day   = prev_days[0] if prev_days else None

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
        "today_pnl":    today_day["pnl"],
        "today_trades": today_day["n"],
        "prev_day_pnl":    prev_day["pnl"] if prev_day else None,
        "prev_day_trades": prev_day["n"]   if prev_day else None,
        "prev_day_date":   prev_day["date"] if prev_day else None,
        "daily_history": daily,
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
        _entry_stop = round(float(stop_loss), 2) if stop_loss is not None else None
        cur = conn.cursor()
        cur.execute(
            """
            INSERT INTO id_positions
                (symbol, status, entry_price, shares, stop_loss, initial_stop_loss, target,
                 entry_time, entry_date, ics, decision, setup_type, sector, entry_reason,
                 stop_updated_at)
            VALUES (?, 'OPEN', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                symbol, round(float(entry_price), 2), shares,
                _entry_stop,
                _entry_stop,
                round(float(target), 2) if target is not None else None,
                now.isoformat(timespec="seconds"), now.date().isoformat(),
                int(ics) if ics is not None else None,
                decision, setup_type, sector, entry_reason,
                now.isoformat(timespec="seconds"),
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

        charges     = calculate_intraday_charges(entry_price, exit_price, shares)
        gross_pnl   = round((exit_price - entry_price) * shares, 2)
        net_pnl     = round(gross_pnl - charges["total"], 2)
        pnl         = gross_pnl   # backward-compat: pnl column keeps gross value
        pnl_pct     = round((exit_price - entry_price) / entry_price * 100, 4) if entry_price else 0.0

        # Cash returned = exit proceeds minus all round-trip charges.
        # open_position already deducted entry_price * shares; here we return
        # exit proceeds net of all statutory costs so the pool reflects true economics.
        proceeds_net = round(exit_price * shares - charges["total"], 2)
        now = datetime.now().isoformat(timespec="seconds")

        cur = conn.cursor()
        cur.execute(
            """
            UPDATE id_positions
               SET status = 'CLOSED', exit_price = ?, exit_time = ?,
                   exit_reason = ?, pnl = ?, pnl_pct = ?,
                   gross_pnl = ?, net_pnl = ?,
                   charges_total = ?, charges_detail = ?
             WHERE id = ?
            """,
            (exit_price, now, reason, pnl, pnl_pct,
             gross_pnl, net_pnl,
             charges["total"], json.dumps(charges),
             position_id),
        )
        cur.execute(
            "UPDATE id_portfolio SET cash = cash + ?, realized_pnl = realized_pnl + ?, "
            "updated_at = ? WHERE id = 1",
            (proceeds_net, net_pnl, now),
        )
        conn.commit()
        return {
            "id":           position_id,
            "symbol":       row["symbol"],
            "shares":       shares,
            "entry_price":  entry_price,
            "exit_price":   exit_price,
            "gross_pnl":    gross_pnl,
            "net_pnl":      net_pnl,
            "charges":      charges,
            "pnl":          pnl,        # kept for backward compat (= gross_pnl)
            "pnl_pct":      pnl_pct,
            "exit_reason":  reason,
        }
    finally:
        conn.close()


def update_stop(position_id: int, new_stop: float) -> bool:
    """Adjust the stop-loss on an OPEN intraday position (used for trailing/breakeven).

    Invariant: this mutates `stop_loss` ONLY. `initial_stop_loss` records the
    entry-time risk and must never be rewritten, otherwise the original R is lost
    and any post-hoc risk analysis becomes circular.
    """
    ensure_db()
    conn = _connect()
    try:
        cur = conn.cursor()
        cur.execute(
            "UPDATE id_positions SET stop_loss = ?, stop_updated_at = ? "
            "WHERE id = ? AND status = 'OPEN'",
            (round(float(new_stop), 2), datetime.now().isoformat(timespec="seconds"),
             int(position_id)),
        )
        conn.commit()
        return cur.rowcount > 0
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
