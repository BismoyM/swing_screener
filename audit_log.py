# ─────────────────────────────────────────────────────────────
# audit_log.py — Structured audit log for every signal & decision
#
# Architecture tier: DATA (pure I/O, no business logic)
# Imported by: opportunity_finder.py, paper_engine.py, decision_engine.py
#
# Every BUY/SKIP/EXIT/HOLD decision is recorded with:
#   timestamp, symbol, action, score, confidence, reason, source module
#
# Schema is append-only (never deletes rows) to preserve audit trail.
# ─────────────────────────────────────────────────────────────
from __future__ import annotations

import os
import sqlite3
import datetime
from typing import Optional

_DIR      = os.path.dirname(os.path.abspath(__file__))
_DB_PATH  = os.path.join(_DIR, "audit_log.db")


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(_DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def _init(conn: sqlite3.Connection) -> None:
    conn.execute("""
        CREATE TABLE IF NOT EXISTS audit_log (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            ts          TEXT    NOT NULL,
            symbol      TEXT    NOT NULL,
            action      TEXT    NOT NULL,
            score       INTEGER,
            confidence  REAL,
            regime      TEXT,
            source      TEXT,
            reason      TEXT,
            extra_json  TEXT
        )
    """)
    conn.execute("CREATE INDEX IF NOT EXISTS ix_audit_ts     ON audit_log(ts)")
    conn.execute("CREATE INDEX IF NOT EXISTS ix_audit_symbol ON audit_log(symbol)")
    conn.commit()


def log(
    symbol: str,
    action: str,
    *,
    score: Optional[int]   = None,
    confidence: Optional[float] = None,
    regime: Optional[str]  = None,
    source: Optional[str]  = None,
    reason: Optional[str]  = None,
    extra: Optional[dict]  = None,
) -> None:
    """
    Append one audit record. Never raises — failures are silently swallowed
    so a logging bug never takes down the trading engine.

    Args:
        symbol:     NSE symbol (e.g. "GHCLTEXTIL")
        action:     BUY | SKIP | EXIT | HOLD | SCAN | ERROR | INFO
        score:      opportunity score (0-100)
        confidence: confidence % (0-100)
        regime:     market regime at decision time
        source:     calling module name (e.g. "paper_engine", "opportunity_finder")
        reason:     human-readable explanation
        extra:      any additional data (serialised to JSON)
    """
    try:
        import json
        conn = _connect()
        _init(conn)
        conn.execute(
            """
            INSERT INTO audit_log (ts, symbol, action, score, confidence, regime, source, reason, extra_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                datetime.datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
                symbol.upper() if symbol else "",
                (action or "").upper(),
                score,
                confidence,
                regime,
                source,
                reason,
                json.dumps(extra) if extra else None,
            ),
        )
        conn.commit()
        conn.close()
    except Exception:
        pass   # audit failure is never fatal


def log_batch(records: list) -> None:
    """
    Bulk-insert a list of dicts, each with the same keys as log().
    Faster than calling log() in a loop for large scans.
    """
    if not records:
        return
    try:
        import json
        now = datetime.datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
        rows = []
        for r in records:
            sym = r.get("symbol", "")
            rows.append((
                r.get("ts") or now,
                sym.upper() if sym else "",
                (r.get("action") or "").upper(),
                r.get("score"),
                r.get("confidence"),
                r.get("regime"),
                r.get("source"),
                r.get("reason"),
                json.dumps(r.get("extra")) if r.get("extra") else None,
            ))
        conn = _connect()
        _init(conn)
        conn.executemany(
            """
            INSERT INTO audit_log (ts, symbol, action, score, confidence, regime, source, reason, extra_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            rows,
        )
        conn.commit()
        conn.close()
    except Exception:
        pass


def get_recent(limit: int = 100, symbol: Optional[str] = None) -> list:
    """
    Return recent audit records, newest first.

    Args:
        limit:  max rows to return
        symbol: filter by symbol (case-insensitive); None = all symbols
    """
    try:
        conn = _connect()
        _init(conn)
        if symbol:
            rows = conn.execute(
                "SELECT * FROM audit_log WHERE symbol = ? ORDER BY ts DESC LIMIT ?",
                (symbol.upper(), limit),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM audit_log ORDER BY ts DESC LIMIT ?",
                (limit,),
            ).fetchall()
        conn.close()
        return [dict(r) for r in rows]
    except Exception:
        return []


def get_daily_summary(date_str: Optional[str] = None) -> dict:
    """
    Return a summary of audit activity for a given date (YYYY-MM-DD).
    Defaults to today.
    """
    date_str = date_str or datetime.date.today().isoformat()
    try:
        conn = _connect()
        _init(conn)
        rows = conn.execute(
            "SELECT action, COUNT(*) as cnt FROM audit_log WHERE ts LIKE ? GROUP BY action",
            (f"{date_str}%",),
        ).fetchall()
        conn.close()
        return {r["action"]: r["cnt"] for r in rows}
    except Exception:
        return {}
