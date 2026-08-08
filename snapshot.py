# ─────────────────────────────────────────────────────────────
# snapshot.py — Scan Snapshot Infrastructure (Phase 1)
#
# Single Source of Truth for all indicator and scoring data.
#
# The morning scanner (opportunity_finder) calculates indicators
# exactly ONCE and writes them here.  All downstream modules
# (pretrade_check, entry_report, dashboard, paper_engine) will
# read from this table instead of recalculating independently.
#
# Architecture tier: DATA
# Imports: stdlib only (no circular imports possible)
# Imported by: opportunity_finder (write), any consumer module (read)
#
# Database: ~/swing_screener_journal.db
#   (same DB as journal.py / drawdown.py — the "market" database.
#    Kept separate from swing_paper_trading.db which stores
#    paper positions and executions.)
#
# Phase 1: Infrastructure + write path (this file)
# Phase 2: opportunity_finder.py writes after scan
# Phases 3–6: consumer modules migrate to reads (future)
# ─────────────────────────────────────────────────────────────

from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

# ── Database path (same DB as journal/drawdown) ───────────────
DB_PATH = os.path.expanduser("~/swing_screener_journal.db")

# ── Snapshot freshness policy (single source of truth for all consumers) ──────
# All modules must import these — never hardcode hour values elsewhere.
FRESH_THRESHOLD_HRS = 2    # < 2h  → "fresh"   — use snapshot directly
STALE_THRESHOLD_HRS = 6    # > 6h  → "stale"   — scheduler should have re-scanned by now
# 2–6h                     → "warning" — still usable, but scheduler may have missed a run

# ── Strategy versioning ───────────────────────────────────────
STRATEGY_VERSION  = "v5.4"
INDICATOR_VERSION = "v3"     # bump when EMA/RSI/ADX formula changes (v3: ADX Wilder cross-filter aligned with pretrade)
SCORE_VERSION     = "v5"     # bump when scoring weights change


# ─────────────────────────────────────────────────────────────
# DATABASE INIT
# ─────────────────────────────────────────────────────────────

def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")   # safe for concurrent readers
    conn.execute("PRAGMA synchronous=NORMAL")
    return conn


def init_db() -> None:
    """
    Create scan_snapshots table and indexes if they don't exist.
    Idempotent — safe to call on every startup.
    """
    conn = _connect()
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS scan_snapshots (
            -- Identity
            id                  INTEGER PRIMARY KEY AUTOINCREMENT,
            symbol              TEXT    NOT NULL,
            scan_time           TEXT    NOT NULL,   -- ISO8601 of the scan run
            data_timestamp      TEXT,               -- last completed candle date

            -- OHLCV (last completed candle)
            open                REAL,
            high                REAL,
            low                 REAL,
            close               REAL,
            volume              INTEGER,

            -- Indicators (authoritative — calculated by opportunity_finder)
            ema21               REAL,
            ema50               REAL,
            ema200              REAL,
            rsi                 REAL,
            adx                 REAL,
            atr                 REAL,
            volume_ratio        REAL,   -- 3-day avg / 20-day avg
            stoch_k             REAL,
            stoch_d             REAL,
            ret_1m              REAL,   -- 1-month return %
            rs_pos              INTEGER, -- 1 = outperforming Nifty, 0 = not

            -- Entry levels (calculated by opportunity_finder)
            entry_zone_low      REAL,
            entry_zone_high     REAL,
            stop                REAL,
            target_1            REAL,
            target_2            REAL,
            target_3            REAL,
            risk_per_unit       REAL,
            rr_ratio            REAL,
            rr_t1               REAL,
            rr_t2               REAL,
            support             REAL,
            resistance          REAL,

            -- Scoring (calculated by opportunity_finder)
            score               INTEGER,
            confidence          INTEGER,
            setup_type          TEXT,
            recommendation      TEXT,   -- ENTRY_READY / WAIT / WATCH / SKIP
            risk_level          TEXT,
            expected_holding    TEXT,

            -- Score breakdown
            score_ema           INTEGER,
            score_rsi           INTEGER,
            score_vol           INTEGER,
            score_adx           INTEGER,
            score_rs            INTEGER,

            -- Market context
            market_regime       TEXT,   -- BULL / SIDEWAYS / BEAR
            nifty_ret_1m        REAL,   -- Nifty 1M return at scan time

            -- Metadata
            sector              TEXT,
            listing_date        TEXT,   -- first candle date (proxy for IPO date)
            ipo_age_days        INTEGER, -- days between first and last candle in 80d window
            strategy_version    TEXT    DEFAULT 'v5.4',
            indicator_version   TEXT    DEFAULT 'v3',
            score_version       TEXT    DEFAULT 'v5',
            provider            TEXT    DEFAULT 'yfinance',
            provider_timestamp  TEXT,   -- timestamp of data from provider
            download_timestamp  TEXT,   -- when yf.download() was called
            snapshot_created_at TEXT    NOT NULL DEFAULT (datetime('now','localtime')),
            snapshot_status     TEXT    DEFAULT 'ok',  -- ok / partial / error

            -- Rich display fields (lists/narratives) stored as JSON blob
            details_json        TEXT,   -- why_narrative, why_fail, patterns, close_30d, etc.

            -- Uniqueness: one snapshot per symbol per scan run
            UNIQUE(symbol, scan_time)
        );

        CREATE INDEX IF NOT EXISTS idx_snap_symbol
            ON scan_snapshots(symbol);
        CREATE INDEX IF NOT EXISTS idx_snap_scantime
            ON scan_snapshots(scan_time DESC);
        CREATE INDEX IF NOT EXISTS idx_snap_score
            ON scan_snapshots(score DESC);
        CREATE INDEX IF NOT EXISTS idx_snap_sym_time
            ON scan_snapshots(symbol, scan_time DESC);
    """)
    conn.commit()

    # ── Schema migrations (additive only — safe on existing DBs) ────────────
    # Each ALTER TABLE is wrapped in a try/except because SQLite raises an
    # error if the column already exists; there is no "ADD COLUMN IF NOT EXISTS"
    # in SQLite < 3.37.  Ignore the error — the column is already there.
    _migrations = [
        "ALTER TABLE scan_snapshots ADD COLUMN listing_date  TEXT",
        "ALTER TABLE scan_snapshots ADD COLUMN ipo_age_days  INTEGER",
        "ALTER TABLE scan_snapshots ADD COLUMN company_name  TEXT",
    ]
    for _sql in _migrations:
        try:
            conn.execute(_sql)
            conn.commit()
        except Exception:
            pass  # column already exists

    conn.close()


# ─────────────────────────────────────────────────────────────
# WRITE
# ─────────────────────────────────────────────────────────────

def _coerce(v: Any) -> Any:
    """Convert lists/dicts to JSON strings for SQLite storage."""
    if isinstance(v, (list, dict)):
        return json.dumps(v)
    return v


def write_snapshot(row: Dict[str, Any], scan_time: Optional[str] = None) -> int:
    """
    Insert or replace one snapshot row.

    Args:
        row:       dict from opportunity_finder (get_top_opportunities output)
        scan_time: ISO8601 string for this scan run; defaults to now

    Returns:
        inserted row id
    """
    init_db()   # BUG-6 fix: ensure table exists regardless of call order
    st   = scan_time or datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    conn = _connect()
    try:                                   # BUG-1 fix: connection always closed
        _write_one(conn, row, st)          # BUG-2 fix: delegate to _write_one (no dict copy)
        conn.commit()
        return conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def write_batch(rows: List[Dict[str, Any]], scan_time: Optional[str] = None) -> int:
    """
    Bulk-insert a list of opportunity dicts (from get_top_opportunities).

    Uses a single transaction for performance.
    All rows in the batch share the same scan_time.

    Returns:
        number of rows written
    """
    if not rows:
        return 0

    init_db()   # ensure table exists before writing
    st = scan_time or datetime.now().strftime("%Y-%m-%dT%H:%M:%S")

    conn  = _connect()
    count = 0
    try:
        for row in rows:
            _write_one(conn, row, st)
            count += 1
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    return count


def _write_one(conn: sqlite3.Connection, row: Dict[str, Any], scan_time: str) -> None:
    """
    Internal: write a single row within an existing connection.
    This is the CANONICAL field mapping — write_snapshot() delegates here.
    Add new fields only in this function.
    """
    # Rich display fields stored as a JSON blob (lists/narratives not in main columns)
    details = {
        "why_narrative":        row.get("why_narrative") or [],
        "why_fail":             row.get("why_fail") or [],
        "close_30d":            row.get("close_30d") or [],
        "close_30d_dates":      row.get("close_30d_dates") or [],
        "patterns":             row.get("patterns") or [],
        "candlestick_patterns": row.get("candlestick_patterns") or [],
        "position_size":        row.get("position_size"),
        "position_value":       row.get("position_value"),
        "rr_t3":                row.get("rr_t3"),
        "days_since_breakout":  row.get("days_since_breakout"),
    }

    data = {
        "symbol":             row.get("symbol", ""),
        "scan_time":          scan_time,
        "data_timestamp":     row.get("data_timestamp"),
        "open":               row.get("open"),
        "high":               row.get("high"),
        "low":                row.get("low"),
        "close":              row.get("close"),
        "volume":             row.get("volume"),
        "ema21":              row.get("ema21"),
        "ema50":              row.get("ema50"),
        "ema200":             row.get("ema200"),
        "rsi":                row.get("rsi"),
        "adx":                row.get("adx"),
        "atr":                row.get("atr"),
        "volume_ratio":       row.get("vol_ratio"),
        "stoch_k":            row.get("stoch_k"),
        "stoch_d":            row.get("stoch_d"),
        "ret_1m":             row.get("ret_1m"),
        "rs_pos":             int(bool(row.get("rs_pos", 0))),
        "entry_zone_low":     row.get("entry_zone_low"),
        "entry_zone_high":    row.get("entry_zone_high"),
        "stop":               row.get("stop"),
        "target_1":           row.get("target_1"),
        "target_2":           row.get("target_2"),
        "target_3":           row.get("target_3"),
        "risk_per_unit":      row.get("risk_per_unit"),
        "rr_ratio":           row.get("rr_ratio"),
        "rr_t1":              row.get("rr_t1"),
        "rr_t2":              row.get("rr_t2"),
        "support":            row.get("support"),
        "resistance":         row.get("resistance"),
        "score":              row.get("score"),
        "confidence":         row.get("confidence_pct") or row.get("confidence"),
        "setup_type":         row.get("setup_type"),
        "recommendation":     row.get("recommendation") or _infer_recommendation(row),
        "risk_level":         row.get("risk_level"),
        "expected_holding":   row.get("expected_holding_days"),
        "score_ema":          row.get("score_ema"),
        "score_rsi":          row.get("score_rsi"),
        "score_vol":          row.get("score_vol"),
        "score_adx":          row.get("score_adx"),
        "score_rs":           row.get("score_rs"),
        "market_regime":      row.get("market_regime"),
        "nifty_ret_1m":       row.get("nifty_ret_1m"),
        "sector":             row.get("sector"),
        "listing_date":       row.get("listing_date"),
        "ipo_age_days":       row.get("ipo_age_days"),
        "company_name":       row.get("company_name"),
        "strategy_version":   STRATEGY_VERSION,
        "indicator_version":  INDICATOR_VERSION,
        "score_version":      SCORE_VERSION,
        "provider":           row.get("provider", "yfinance"),
        "provider_timestamp": row.get("provider_timestamp"),
        "download_timestamp": row.get("download_timestamp"),
        "snapshot_status":    row.get("snapshot_status", "ok"),
        "details_json":       json.dumps(details),
    }
    # Guard: a stop at or above the close price is an invalid setup — mark it so
    if data.get('stop') and data.get('close') and float(data['stop']) >= float(data['close']):
        data['recommendation'] = 'SKIP'
        data['snapshot_status'] = 'invalid_stop'

    cols   = ", ".join(data.keys())
    ph     = ", ".join(["?"] * len(data))
    values = [_coerce(v) for v in data.values()]
    conn.execute(
        f"INSERT OR REPLACE INTO scan_snapshots ({cols}) VALUES ({ph})",
        values,
    )


def _infer_recommendation(row: Dict[str, Any]) -> str:
    """Derive recommendation from confidence if not explicitly provided."""
    conf  = row.get("confidence_pct") or row.get("confidence") or 0
    score = row.get("score", 0)
    if score >= 85 and conf >= 70:
        return "ENTRY_READY"
    if score >= 70 and conf >= 50:
        return "WATCH"
    if score >= 55:
        return "WAIT"
    return "SKIP"


# ─────────────────────────────────────────────────────────────
# READ
# ─────────────────────────────────────────────────────────────

def get_latest(symbol: str) -> Optional[Dict[str, Any]]:
    """
    Return the most recent snapshot for a symbol, or None if not found.

    Raises RuntimeError if the DB cannot be read (corrupt/missing) so callers
    can distinguish "never scanned" (returns None) from "DB failure" (raises).
    """
    conn = _connect()
    try:
        row = conn.execute(
            """
            SELECT * FROM scan_snapshots
            WHERE symbol = ?
            ORDER BY scan_time DESC
            LIMIT 1
            """,
            (symbol.upper(),),
        ).fetchone()
        return dict(row) if row else None
    except sqlite3.OperationalError as e:
        raise RuntimeError(f"snapshot DB read failed for {symbol}: {e}") from e
    finally:
        conn.close()


def get_latest_scan_time() -> Optional[str]:
    """Return the most recent scan_time across all symbols."""
    try:
        conn = _connect()
        row  = conn.execute(
            "SELECT MAX(scan_time) as t FROM scan_snapshots"
        ).fetchone()
        conn.close()
        return row["t"] if row else None
    except Exception:
        return None


def get_all_latest() -> List[Dict[str, Any]]:
    """
    Return all snapshots from the most recent scan run that match the
    current INDICATOR_VERSION and SCORE_VERSION.

    If the latest scan was produced with an older version, returns [] so
    callers know a rescan is needed rather than silently serving stale scores.
    Sorted by score descending.
    """
    try:
        conn      = _connect()
        scan_time = conn.execute(
            "SELECT MAX(scan_time) as t FROM scan_snapshots"
        ).fetchone()
        if not scan_time or not scan_time["t"]:
            conn.close()
            return []
        rows = conn.execute(
            """
            SELECT * FROM scan_snapshots
            WHERE scan_time = ?
              AND indicator_version = ?
              AND score_version     = ?
            ORDER BY score DESC
            """,
            (scan_time["t"], INDICATOR_VERSION, SCORE_VERSION),
        ).fetchall()
        conn.close()
        return [dict(r) for r in rows]
    except Exception:
        return []


def get_latest_scan() -> Dict[str, Any]:
    """
    Return metadata about the most recent scan run.

    Returns dict with:
        scan_time, symbol_count, top_score, avg_score, freshness, is_stale
    """
    try:
        conn      = _connect()
        scan_time = conn.execute(
            "SELECT MAX(scan_time) as t FROM scan_snapshots"
        ).fetchone()
        if not scan_time or not scan_time["t"]:
            conn.close()
            return {"scan_time": None, "symbol_count": 0, "is_stale": True}

        st   = scan_time["t"]
        meta = conn.execute(
            """
            SELECT COUNT(*) as cnt,
                   MAX(score) as top_score,
                   AVG(score) as avg_score
            FROM scan_snapshots WHERE scan_time = ?
            """,
            (st,),
        ).fetchone()
        # Detect version mismatch — tells dashboard a rescan is needed
        version_row = conn.execute(
            """
            SELECT indicator_version, score_version
            FROM scan_snapshots WHERE scan_time = ? LIMIT 1
            """,
            (st,),
        ).fetchone()
        conn.close()

        stored_iv = version_row["indicator_version"] if version_row else None
        stored_sv = version_row["score_version"]     if version_row else None
        version_ok = (stored_iv == INDICATOR_VERSION and stored_sv == SCORE_VERSION)

        freshness, is_stale = snapshot_freshness(st)
        return {
            "scan_time":        st,
            "symbol_count":     meta["cnt"],
            "top_score":        meta["top_score"],
            "avg_score":        round(meta["avg_score"] or 0, 1),
            "freshness":        freshness,
            "is_stale":         is_stale or not version_ok,
            "version_ok":       version_ok,
            "indicator_version": stored_iv,
            "score_version":    stored_sv,
        }
    except Exception:
        return {"scan_time": None, "symbol_count": 0, "is_stale": True}


# ─────────────────────────────────────────────────────────────
# FRESHNESS
# ─────────────────────────────────────────────────────────────

def snapshot_freshness(scan_time_str: str) -> tuple[str, bool]:
    """
    Given a scan_time ISO string, return (freshness_label, is_stale).

    freshness_label: "fresh" | "warning" | "stale"
    is_stale:        True if age > STALE_THRESHOLD_HRS

    Thresholds (see module-level constants):
      fresh   < FRESH_THRESHOLD_HRS  (2h)
      warning   2h – STALE_THRESHOLD_HRS (6h)
      stale   > STALE_THRESHOLD_HRS  (6h)
    """
    try:
        scan_dt = datetime.fromisoformat(scan_time_str)
        age_hrs = (datetime.now() - scan_dt).total_seconds() / 3600

        if age_hrs < FRESH_THRESHOLD_HRS:
            return "fresh", False
        if age_hrs < STALE_THRESHOLD_HRS:
            return "warning", False
        return "stale", True
    except (ValueError, TypeError):
        return "stale", True


def is_snapshot_stale(symbol: str) -> bool:
    """
    Quick check: is the latest snapshot for this symbol stale?
    Returns True if stale or not found.
    """
    snap = get_latest(symbol)
    if not snap:
        return True
    _, stale = snapshot_freshness(snap.get("scan_time", ""))
    return stale


def get_snapshot_age_str(symbol: str) -> str:
    """Return a human-readable age string, e.g. '1h 23m ago'."""
    snap = get_latest(symbol)
    if not snap or not snap.get("scan_time"):
        return "no snapshot"
    try:
        dt      = datetime.fromisoformat(snap["scan_time"])
        delta   = datetime.now() - dt
        total_s = int(delta.total_seconds())
        if total_s < 60:
            return f"{total_s}s ago"
        m = total_s // 60
        h = m // 60
        m = m % 60
        if h > 0:
            return f"{h}h {m}m ago"
        return f"{m}m ago"
    except (ValueError, TypeError):
        return "unknown"


# ─────────────────────────────────────────────────────────────
# MAINTENANCE
# ─────────────────────────────────────────────────────────────

def purge_old(days: int = 30) -> int:
    """
    Delete snapshots older than `days` days.
    Returns number of rows deleted.
    Raises RuntimeError on DB failure so callers can detect and alert.
    """
    cutoff = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%S")
    conn   = _connect()
    try:
        cur     = conn.execute(
            "DELETE FROM scan_snapshots WHERE scan_time < ?", (cutoff,)
        )
        deleted = cur.rowcount
        conn.commit()
        return deleted
    except sqlite3.OperationalError as e:
        conn.rollback()
        raise RuntimeError(f"snapshot purge failed: {e}") from e
    finally:
        conn.close()


def get_snapshot_count() -> int:
    """Return total number of rows in scan_snapshots."""
    try:
        conn  = _connect()
        count = conn.execute("SELECT COUNT(*) FROM scan_snapshots").fetchone()[0]
        conn.close()
        return count
    except Exception:
        return 0


# ─────────────────────────────────────────────────────────────
# SELF-TEST
# ─────────────────────────────────────────────────────────────

if __name__ == "__main__":
    print("Initialising scan_snapshots table...")
    init_db()
    print(f"DB: {DB_PATH}")
    print(f"Rows: {get_snapshot_count()}")

    meta = get_latest_scan()
    if meta["scan_time"]:
        print(f"Latest scan : {meta['scan_time']}")
        print(f"Symbols     : {meta['symbol_count']}")
        print(f"Top score   : {meta['top_score']}")
        print(f"Freshness   : {meta['freshness']}")
    else:
        print("No snapshots yet — run a morning scan to populate.")
