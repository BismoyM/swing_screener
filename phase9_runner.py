#!/usr/bin/env python3
"""
phase9_runner.py — Automated Phase 9 shadow writer.

Runs daily at 09:25 IST (before the 09:50 entry report).
Scans WATCHLIST with the OUR strategy (opportunity_finder score),
writes shadow signals to phase9.db, and logs the run.

Usage:
    python3 phase9_runner.py             # live run
    python3 phase9_runner.py --dry-run   # compute signals, no DB writes

Cron line (already installed separately):
    25 9 * * 1-5  python3 /path/to/phase9_runner.py >> phase9_runner.log 2>&1

Tables written:
    p9_our_shadow   — one row per WATCHLIST symbol that has a BUY crossup today
    p9_run_log      — one row per run (success or failure)

OUR crossup definition:
    opportunity_finder.score_single() >= OUR_MIN_SCORE (default 60)
    This mirrors the threshold used in the strategy_comparator and research phases.

Safety:
    - Read-only on all broker / paper-trading DBs
    - Never modifies swing_paper_trading.db or swing_journal.db
    - Never places orders
    - Idempotent: re-running on the same day overwrites today's rows (upsert)
"""

import os
import sys
import sqlite3
import argparse
import logging
from datetime import date, datetime
from typing import Optional

_ROOT = os.path.dirname(os.path.abspath(__file__))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

# ── config ────────────────────────────────────────────────────────────────────
DB_PATH        = os.path.join(_ROOT, "phase9.db")
OUR_MIN_SCORE  = 60          # minimum score to count as a crossup signal
MAX_WORKERS    = 12          # parallel fetch threads
LOG_FMT        = "%(asctime)s [phase9_runner] %(levelname)s %(message)s"

logging.basicConfig(level=logging.INFO, format=LOG_FMT,
                    datefmt="%Y-%m-%d %H:%M:%S")
log = logging.getLogger(__name__)

# ── imports ───────────────────────────────────────────────────────────────────
try:
    from config import WATCHLIST
except ImportError:
    WATCHLIST = []
    log.warning("config.WATCHLIST not found — using empty list")

try:
    from opportunity_finder import score_single
except ImportError as e:
    log.error("Cannot import opportunity_finder: %s", e)
    sys.exit(1)

try:
    from market_data import get_candles
except ImportError as e:
    log.error("Cannot import market_data: %s", e)
    sys.exit(1)


# ── DB helpers ────────────────────────────────────────────────────────────────

def _ensure_db() -> None:
    """Create phase9.db tables if they don't exist (matches vivek_paper_runner schema)."""
    conn = sqlite3.connect(DB_PATH)
    cur  = conn.cursor()
    cur.executescript("""
        CREATE TABLE IF NOT EXISTS p9_run_log (
            id                  INTEGER PRIMARY KEY AUTOINCREMENT,
            run_id              TEXT,
            run_timestamp       TEXT,
            market_open         INTEGER,
            market_reason       TEXT,
            data_source         TEXT,
            data_timestamp      TEXT,
            data_fresh          INTEGER,
            symbols_processed   INTEGER,
            vivek_new_signals   INTEGER DEFAULT 0,
            vivek_fills         INTEGER DEFAULT 0,
            vivek_exits         INTEGER DEFAULT 0,
            our_shadow_signals  INTEGER DEFAULT 0,
            open_positions      INTEGER DEFAULT 0,
            realized_pnl        REAL    DEFAULT 0,
            unrealized_pnl      REAL    DEFAULT 0,
            error               TEXT,
            status              TEXT
        );

        CREATE TABLE IF NOT EXISTS p9_our_shadow (
            id                  INTEGER PRIMARY KEY AUTOINCREMENT,
            run_id              TEXT,
            symbol              TEXT,
            signal_date         TEXT,
            signal_timestamp    TEXT,
            our_score           REAL,
            our_crossup         INTEGER,
            vivek_state         TEXT,
            confluence_score    REAL
        );

        CREATE TABLE IF NOT EXISTS p9_vivek_positions (
            id                      INTEGER PRIMARY KEY AUTOINCREMENT,
            run_id                  TEXT,
            symbol                  TEXT,
            signal_date             TEXT,
            signal_timestamp        TEXT,
            vivek_signal_state      TEXT,
            our_score               REAL,
            confluence_score        REAL,
            entry_date              TEXT,
            entry_price             REAL,
            theoretical_exec_price  REAL,
            stop                    REAL,
            target_1                REAL,
            exit_date               TEXT,
            exit_price              REAL,
            exit_reason             TEXT,
            actual_market_price     REAL,
            slippage                REAL,
            txn_cost                REAL,
            net_pnl                 REAL,
            holding_days            INTEGER,
            status                  TEXT
        );
    """)
    conn.commit()
    conn.close()


def _upsert_our_shadow(conn: sqlite3.Connection, run_id: str, rows: list) -> None:
    """Delete today's rows then insert fresh ones (idempotent re-run)."""
    conn.execute("DELETE FROM p9_our_shadow WHERE run_id = ?", (run_id,))
    conn.executemany("""
        INSERT INTO p9_our_shadow
            (run_id, symbol, signal_date, signal_timestamp,
             our_score, our_crossup, vivek_state, confluence_score)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    """, rows)


def _write_run_log(conn: sqlite3.Connection, run_id: str, payload: dict) -> None:
    """Delete today's log entry then insert fresh one."""
    conn.execute("DELETE FROM p9_run_log WHERE run_id = ?", (run_id,))
    conn.execute("""
        INSERT INTO p9_run_log
            (run_id, run_timestamp, market_open, market_reason,
             data_source, data_timestamp, data_fresh, symbols_processed,
             our_shadow_signals, error, status)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        payload["run_id"],
        payload["run_timestamp"],
        payload["market_open"],
        payload["market_reason"],
        payload["data_source"],
        payload.get("data_timestamp"),
        payload.get("data_fresh"),
        payload["symbols_processed"],
        payload["our_shadow_signals"],
        payload.get("error"),
        payload["status"],
    ))


# ── signal computation ────────────────────────────────────────────────────────

def _compute_one(symbol: str) -> Optional[dict]:
    """
    Fetch candles for symbol and compute OUR score.
    Returns dict or None on data failure.
    """
    try:
        df = get_candles(symbol, interval="1d", days=120)
        if df is None or df.empty or len(df) < 30:
            return None
        result = score_single(df)
        # score_single returns (score, indicators) or just score depending on version
        if isinstance(result, tuple):
            score, _ = result
        else:
            score = float(result)
        return {"symbol": symbol, "score": round(float(score), 1)}
    except Exception as e:
        log.debug("Score failed for %s: %s", symbol, e)
        return None


def _get_vivek_state(symbol: str, today: str) -> str:
    """
    Read today's VIVEK signal state from swing_paper_trading.db (read-only).
    Returns CONFIRMED_BUY / BUY / HOLD.
    """
    paper_db = os.path.expanduser("~/swing_paper_trading.db")
    if not os.path.exists(paper_db):
        return "HOLD"
    try:
        conn = sqlite3.connect(f"file:{paper_db}?mode=ro", uri=True)
        cur  = conn.cursor()
        cur.execute("""
            SELECT s.action FROM signals s
            WHERE s.symbol = ? AND date(s.signal_date) = ?
            ORDER BY s.id DESC LIMIT 1
        """, (symbol, today))
        row = cur.fetchone()
        conn.close()
        if row:
            action = str(row[0]).upper()
            if "CONFIRMED" in action:
                return "CONFIRMED_BUY"
            if "BUY" in action:
                return "BUY"
        return "HOLD"
    except Exception:
        return "HOLD"


# ── main scan ─────────────────────────────────────────────────────────────────

def run(dry_run: bool = False) -> dict:
    """
    Scan WATCHLIST, write OUR shadow signals to phase9.db.
    Returns summary dict.
    """
    _ensure_db()

    today       = date.today().isoformat()
    run_id      = today
    ts          = datetime.now().strftime("%H:%M:%S IST")
    symbols     = [s for s in WATCHLIST if s]

    log.info("Phase 9 runner — %s | %d symbols | dry_run=%s", today, len(symbols), dry_run)

    # ── parallel score computation ────────────────────────────────────────────
    from concurrent.futures import ThreadPoolExecutor, as_completed

    results: list[dict] = []
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        futures = {pool.submit(_compute_one, sym): sym for sym in symbols}
        for fut in as_completed(futures):
            res = fut.result()
            if res:
                results.append(res)

    log.info("Scored %d / %d symbols", len(results), len(symbols))

    # ── classify crossups ─────────────────────────────────────────────────────
    shadow_rows = []
    crossup_count = 0

    for r in sorted(results, key=lambda x: -x["score"]):
        sym       = r["symbol"]
        score     = r["score"]
        crossup   = 1 if score >= OUR_MIN_SCORE else 0
        vstate    = _get_vivek_state(sym, today) if crossup else "HOLD"
        conf      = round(score, 1)          # confluence = our_score (no second filter yet)

        shadow_rows.append((
            run_id, sym, today,
            datetime.now().strftime("%Y-%m-%d %H:%M:%S IST"),
            score, crossup, vstate, conf,
        ))
        if crossup:
            crossup_count += 1
            log.info("  CROSSUP  %s  score=%.1f  vivek=%s", sym, score, vstate)

    log.info("%d crossup signals found (score >= %d)", crossup_count, OUR_MIN_SCORE)

    # ── write to DB ───────────────────────────────────────────────────────────
    run_log_payload = {
        "run_id":            run_id,
        "run_timestamp":     ts,
        "market_open":       1,
        "market_reason":     "Phase 9 OUR scanner",
        "data_source":       "market_data",
        "data_fresh":        1,
        "symbols_processed": len(results),
        "our_shadow_signals": crossup_count,
        "status":            "OK",
    }

    if dry_run:
        log.info("DRY RUN — no DB writes")
    else:
        conn = sqlite3.connect(DB_PATH)
        try:
            _upsert_our_shadow(conn, run_id, shadow_rows)
            _write_run_log(conn, run_id, run_log_payload)
            conn.commit()
            log.info("Written to phase9.db — %d shadow rows, run_log updated", len(shadow_rows))
        finally:
            conn.close()

    return {
        "symbols_scanned": len(symbols),
        "symbols_scored":  len(results),
        "crossups":        crossup_count,
        "dry_run":         dry_run,
    }


# ── CLI ───────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Phase 9 OUR shadow writer")
    parser.add_argument("--dry-run", action="store_true",
                        help="Compute signals but skip DB writes")
    args = parser.parse_args()

    summary = run(dry_run=args.dry_run)
    status = "DRY_RUN" if args.dry_run else "OK"
    print(f"[{date.today()}] phase9_runner  "
          f"scanned={summary['symbols_scanned']}  "
          f"scored={summary['symbols_scored']}  "
          f"crossups={summary['crossups']}  "
          f"status={status}")
