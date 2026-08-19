"""outcome_store.py — persistence for the forward-validation (outcome) engine.

TELEMETRY ONLY. This module stores immutable *recommendation snapshots* taken at
time T and the *forward outcomes* that are later computed for each snapshot. It is
completely isolated from the trading system:

  * It is its OWN standalone SQLite database (data/outcomes/outcome_store.db) —
    NOT the paper-trading DB, NOT any scoring store.
  * `snapshots` are INSERT-ONLY (immutable observations). There is deliberately no
    update path for a snapshot: once a recommendation is recorded it never changes.
  * `outcomes` are recomputable derived telemetry (prices arrive over time), so they
    are upserted per (snapshot, horizon).
  * Nothing in here ever writes back into Discovery / Conviction / TS / VIVEK /
    portfolio logic. Reading these tables must never influence a live recommendation.

Schema
------
snapshots(snapshot_id, snapshot_date, symbol, cohort, rank, conviction_score,
          ts_score, ts_unknown_count, discovery_status, research_profile_json,
          kronos_state, kronos_score, market_cap_cr, market_cap_bucket, sector,
          entry_price, entry_price_source, meta_json, created_at)
outcomes(outcome_id, snapshot_id, horizon_days, target_date, as_of_date,
         future_price, future_price_source, return_pct, max_drawdown_pct,
         hit_30, hit_40, hit_50, hit_100, hit_200, hit_300, status, computed_at)
benchmark_prices(index_name, price_date, close)
"""
from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

DEFAULT_DB = os.path.join("data", "outcomes", "outcome_store.db")

# columns a caller may supply for a snapshot (snapshot_id/created_at are managed)
_SNAPSHOT_COLS = (
    "snapshot_date", "symbol", "cohort", "rank", "conviction_score", "ts_score",
    "ts_unknown_count", "discovery_status", "research_profile_json", "kronos_state",
    "kronos_score", "market_cap_cr", "market_cap_bucket", "sector", "entry_price",
    "entry_price_source", "meta_json",
)
_OUTCOME_UPDATE_COLS = (
    "target_date", "as_of_date", "future_price", "future_price_source", "return_pct",
    "max_drawdown_pct", "hit_30", "hit_40", "hit_50", "hit_100", "hit_200", "hit_300",
    "status", "computed_at",
)

# Cumulative return-% hit columns on the outcomes table (>= threshold).
_HIT_COLS = ("hit_30", "hit_40", "hit_50", "hit_100", "hit_200", "hit_300")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS snapshots (
    snapshot_id           INTEGER PRIMARY KEY AUTOINCREMENT,
    snapshot_date         TEXT    NOT NULL,
    symbol                TEXT    NOT NULL,
    cohort                TEXT    NOT NULL,
    rank                  INTEGER,
    conviction_score      REAL,
    ts_score              REAL,
    ts_unknown_count      INTEGER,
    discovery_status      TEXT,
    research_profile_json TEXT,
    kronos_state          TEXT,
    kronos_score          REAL,
    market_cap_cr         REAL,
    market_cap_bucket     TEXT,
    sector                TEXT,
    entry_price           REAL,
    entry_price_source    TEXT,
    meta_json             TEXT,
    created_at            TEXT    NOT NULL,
    UNIQUE(snapshot_date, symbol, cohort)
);

CREATE TABLE IF NOT EXISTS outcomes (
    outcome_id          INTEGER PRIMARY KEY AUTOINCREMENT,
    snapshot_id         INTEGER NOT NULL,
    horizon_days        INTEGER NOT NULL,
    target_date         TEXT,
    as_of_date          TEXT,
    future_price        REAL,
    future_price_source TEXT,
    return_pct          REAL,
    max_drawdown_pct    REAL,
    hit_30              INTEGER,
    hit_40              INTEGER,
    hit_50              INTEGER,
    hit_100             INTEGER,
    hit_200             INTEGER,
    hit_300             INTEGER,
    status              TEXT    NOT NULL,
    computed_at         TEXT,
    FOREIGN KEY(snapshot_id) REFERENCES snapshots(snapshot_id),
    UNIQUE(snapshot_id, horizon_days)
);

CREATE TABLE IF NOT EXISTS benchmark_prices (
    index_name TEXT NOT NULL,
    price_date TEXT NOT NULL,
    close      REAL NOT NULL,
    PRIMARY KEY(index_name, price_date)
);

CREATE INDEX IF NOT EXISTS idx_snapshots_cohort ON snapshots(cohort, snapshot_date);
CREATE INDEX IF NOT EXISTS idx_outcomes_snap    ON outcomes(snapshot_id);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@contextmanager
def connect(db_path: str = DEFAULT_DB):
    """Yield a sqlite3 connection with Row factory + FK enforcement."""
    parent = os.path.dirname(db_path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db(db_path: str = DEFAULT_DB) -> None:
    with connect(db_path) as conn:
        conn.executescript(_SCHEMA)
        _migrate(conn)


def _migrate(conn) -> None:
    """Idempotent additive migrations for RECOMPUTABLE outcome telemetry only.

    Never touches immutable snapshot rows. Adds later-introduced cumulative hit
    columns (e.g. hit_40) to an already-existing outcomes table so historical
    databases keep working; the values are re-derived on the next
    ``update_outcomes`` run (raw return_pct is preserved untouched)."""
    existing = {r["name"] for r in conn.execute("PRAGMA table_info(outcomes)").fetchall()}
    for col in _HIT_COLS:
        if col not in existing:
            conn.execute("ALTER TABLE outcomes ADD COLUMN %s INTEGER" % col)


# ── snapshots (IMMUTABLE, insert-only) ──────────────────────────────────────
def insert_snapshot(db_path: str = DEFAULT_DB, **fields: Any) -> int:
    """Insert an immutable recommendation snapshot. Idempotent per
    (snapshot_date, symbol, cohort): a repeated insert does NOT mutate or
    duplicate the existing row — it returns the existing snapshot_id. There is
    intentionally no `update_snapshot` in this module."""
    row = {c: fields.get(c) for c in _SNAPSHOT_COLS}
    if not row.get("snapshot_date") or not row.get("symbol") or not row.get("cohort"):
        raise ValueError("snapshot requires snapshot_date, symbol and cohort")
    # normalise JSON-ish fields
    for jc in ("research_profile_json", "meta_json"):
        v = row.get(jc)
        if v is not None and not isinstance(v, str):
            row[jc] = json.dumps(v, default=str)
    with connect(db_path) as conn:
        cur = conn.execute(
            "SELECT snapshot_id FROM snapshots WHERE snapshot_date=? AND symbol=? AND cohort=?",
            (row["snapshot_date"], row["symbol"], row["cohort"]),
        )
        existing = cur.fetchone()
        if existing:
            return int(existing["snapshot_id"])
        cols = list(_SNAPSHOT_COLS) + ["created_at"]
        placeholders = ",".join("?" for _ in cols)
        vals = [row[c] for c in _SNAPSHOT_COLS] + [_now()]
        cur = conn.execute(
            "INSERT INTO snapshots (%s) VALUES (%s)" % (",".join(cols), placeholders), vals)
        return int(cur.lastrowid)


def get_snapshots(db_path: str = DEFAULT_DB, cohort: Optional[str] = None,
                  snapshot_date: Optional[str] = None, symbol: Optional[str] = None,
                  market_cap_bucket: Optional[str] = None) -> List[Dict[str, Any]]:
    q = "SELECT * FROM snapshots WHERE 1=1"
    args: List[Any] = []
    for col, val in (("cohort", cohort), ("snapshot_date", snapshot_date),
                     ("symbol", symbol), ("market_cap_bucket", market_cap_bucket)):
        if val is not None:
            q += " AND %s=?" % col
            args.append(val)
    q += " ORDER BY snapshot_date, cohort, rank"
    with connect(db_path) as conn:
        return [dict(r) for r in conn.execute(q, args).fetchall()]


def get_snapshot(db_path: str = DEFAULT_DB, *, snapshot_id: int) -> Optional[Dict[str, Any]]:
    with connect(db_path) as conn:
        r = conn.execute("SELECT * FROM snapshots WHERE snapshot_id=?",
                         (snapshot_id,)).fetchone()
    return dict(r) if r else None


def attach_research(db_path: str = DEFAULT_DB, *, snapshot_id: int,
                    research_profile: Any, ts_score: Optional[float],
                    ts_unknown_count: Optional[int], overwrite: bool = False) -> bool:
    """FILL-ONCE enrichment of a snapshot's research telemetry.

    Immutability is preserved: this only ever writes the three research columns
    (research_profile_json, ts_score, ts_unknown_count) and ONLY when they are
    currently empty (unless overwrite=True is explicitly passed). It never touches
    the frozen recommendation fields (date, symbol, conviction_score, entry_price,
    etc.). A snapshot whose research is already set is left unchanged and this
    returns False. This lets the ResearchProfile captured on the recommendation
    date be attached to an already-frozen snapshot without mutating it.

    Returns True if written, False if skipped (already populated)."""
    if research_profile is not None and not isinstance(research_profile, str):
        research_profile = json.dumps(research_profile, default=str)
    with connect(db_path) as conn:
        row = conn.execute(
            "SELECT research_profile_json, ts_score, ts_unknown_count "
            "FROM snapshots WHERE snapshot_id=?", (snapshot_id,)).fetchone()
        if row is None:
            raise ValueError("no snapshot with id %s" % snapshot_id)
        already_set = any(row[c] is not None for c in
                          ("research_profile_json", "ts_score", "ts_unknown_count"))
        if already_set and not overwrite:
            return False
        conn.execute(
            "UPDATE snapshots SET research_profile_json=?, ts_score=?, ts_unknown_count=? "
            "WHERE snapshot_id=?",
            (research_profile, ts_score, ts_unknown_count, snapshot_id))
    return True


# ── outcomes (recomputable telemetry, upsert) ───────────────────────────────
def upsert_outcome(db_path: str = DEFAULT_DB, *, snapshot_id: int, horizon_days: int,
                   status: str, **fields: Any) -> None:
    """Insert-or-update the outcome for (snapshot_id, horizon_days). Outcomes are
    derived from prices that arrive over time, so they ARE recomputable — unlike
    snapshots."""
    data = {c: fields.get(c) for c in _OUTCOME_UPDATE_COLS}
    data["status"] = status
    if not data.get("computed_at"):
        data["computed_at"] = _now()
    for bc in _HIT_COLS:
        if data.get(bc) is not None:
            data[bc] = 1 if data[bc] else 0
    with connect(db_path) as conn:
        cur = conn.execute(
            "SELECT outcome_id FROM outcomes WHERE snapshot_id=? AND horizon_days=?",
            (snapshot_id, horizon_days))
        existing = cur.fetchone()
        if existing:
            sets = ",".join("%s=?" % c for c in data)
            conn.execute("UPDATE outcomes SET %s WHERE outcome_id=?" % sets,
                         list(data.values()) + [existing["outcome_id"]])
        else:
            cols = ["snapshot_id", "horizon_days"] + list(data.keys())
            conn.execute(
                "INSERT INTO outcomes (%s) VALUES (%s)" % (
                    ",".join(cols), ",".join("?" for _ in cols)),
                [snapshot_id, horizon_days] + list(data.values()))


def get_outcomes(db_path: str = DEFAULT_DB, snapshot_id: Optional[int] = None,
                 horizon_days: Optional[int] = None,
                 status: Optional[str] = None) -> List[Dict[str, Any]]:
    q = "SELECT * FROM outcomes WHERE 1=1"
    args: List[Any] = []
    for col, val in (("snapshot_id", snapshot_id), ("horizon_days", horizon_days),
                     ("status", status)):
        if val is not None:
            q += " AND %s=?" % col
            args.append(val)
    with connect(db_path) as conn:
        return [dict(r) for r in conn.execute(q, args).fetchall()]


def get_outcome_rows(db_path: str = DEFAULT_DB, cohort: Optional[str] = None,
                     horizon_days: Optional[int] = None,
                     status: Optional[str] = None) -> List[Dict[str, Any]]:
    """Joined snapshot+outcome rows — the workhorse the report reads from."""
    q = ("SELECT s.*, o.horizon_days, o.target_date, o.as_of_date, o.future_price, "
         "o.future_price_source, o.return_pct, o.max_drawdown_pct, o.hit_30, o.hit_40, "
         "o.hit_50, o.hit_100, o.hit_200, o.hit_300, o.status AS outcome_status "
         "FROM outcomes o JOIN snapshots s ON s.snapshot_id = o.snapshot_id WHERE 1=1")
    args: List[Any] = []
    if cohort is not None:
        q += " AND s.cohort=?"
        args.append(cohort)
    if horizon_days is not None:
        q += " AND o.horizon_days=?"
        args.append(horizon_days)
    if status is not None:
        q += " AND o.status=?"
        args.append(status)
    q += " ORDER BY s.cohort, s.rank, s.symbol"
    with connect(db_path) as conn:
        return [dict(r) for r in conn.execute(q, args).fetchall()]


# ── benchmark price cache ───────────────────────────────────────────────────
def record_benchmark(db_path: str = DEFAULT_DB, *, index_name: str,
                     price_date: str, close: float) -> None:
    with connect(db_path) as conn:
        conn.execute(
            "INSERT INTO benchmark_prices (index_name, price_date, close) VALUES (?,?,?) "
            "ON CONFLICT(index_name, price_date) DO UPDATE SET close=excluded.close",
            (index_name, price_date, float(close)))


def get_benchmark_close(db_path: str = DEFAULT_DB, *, index_name: str,
                        on_or_before: str) -> Optional[float]:
    """Latest stored close for index_name with price_date <= on_or_before."""
    with connect(db_path) as conn:
        r = conn.execute(
            "SELECT close FROM benchmark_prices WHERE index_name=? AND price_date<=? "
            "ORDER BY price_date DESC LIMIT 1", (index_name, on_or_before)).fetchone()
    return float(r["close"]) if r else None
