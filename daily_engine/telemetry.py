"""
daily_engine.telemetry — Phase 16: immutable outcome snapshot of the morning cohort.

Reuses the EXISTING ``outcome_store`` (no schema change): a new free-form cohort
tag ``morning_engine``, the native ``kronos_state`` / ``kronos_score`` columns, and
``meta_json`` for the discovery source + all three engine states. The store's
``UNIQUE(snapshot_date, symbol, cohort)`` guarantees the original snapshot is never
mutated. Kronos is recorded as METADATA only — it never contributes to any score.
"""
from __future__ import annotations

import datetime as _dt
from typing import Dict, List, Optional

from daily_engine import settings


def _today() -> str:
    return _dt.date.today().isoformat()


def _meta_for(rec: Dict, regime_label: str) -> Dict:
    our = rec.get("our") or {}
    kro = rec.get("kronos") or {}
    by_h = kro.get("by_h") or {}

    def prob(h):
        cell = by_h.get(h) or by_h.get(str(h))
        return cell.get("prob_up") if cell else None

    levels = our.get("levels") or {}
    risk = rec.get("risk") or {}
    return {
        "discovery_source": rec.get("discovery_source", []),
        "category": rec.get("category"),
        "tier": rec.get("tier"),
        "vivek_state": rec.get("vivek"),
        "our_score": our.get("score"),
        "our_state": our.get("state"),
        "kronos_state": kro.get("state"),
        "kronos_5d": prob(5),
        "kronos_10d": prob(10),
        "kronos_20d": prob(20),
        "kronos_contradictory": kro.get("contradictory"),
        "regime": regime_label,
        "entry_low": levels.get("entry_low"),
        "entry_high": levels.get("entry_high"),
        "stop": risk.get("stop") or levels.get("stop"),
        "target_1": levels.get("target_1"),
        "final_entry_state": rec.get("entry_status"),
        "gap_pct": rec.get("gap_pct"),
        "data_quality": rec.get("freshness"),
    }


def snapshot_records(
    records: List[Dict],
    regime_label: str,
    db_path: Optional[str] = None,
    snapshot_date: Optional[str] = None,
    dry_run: bool = False,
) -> int:
    """
    Persist one immutable snapshot row per union record. Returns rows written.

    ``dry_run=True`` computes rows but writes nothing (used by tests / previews).
    Never raises on a per-row failure — telemetry must not break the morning run.
    """
    snapshot_date = snapshot_date or _today()
    try:
        import outcome_store
    except Exception:
        return 0

    kwargs = {}
    if db_path:
        kwargs["db_path"] = db_path

    if not dry_run:
        try:
            outcome_store.init_db(**kwargs)  # idempotent (CREATE TABLE IF NOT EXISTS)
        except Exception:
            return 0

    written = 0
    for rec in records:
        our = rec.get("our") or {}
        kro = rec.get("kronos") or {}
        risk = rec.get("risk") or {}
        entry_price = risk.get("entry") or rec.get("last_close")
        row = dict(
            snapshot_date=snapshot_date,
            symbol=rec["symbol"],
            cohort=settings.COHORT,
            rank=rec.get("rank"),
            kronos_state=kro.get("state"),
            kronos_score=kro.get("score"),
            entry_price=entry_price,
            entry_price_source=("live" if rec.get("live_price") else "close"),
            meta_json=_meta_for(rec, regime_label),
        )
        if dry_run:
            written += 1
            continue
        try:
            outcome_store.insert_snapshot(**dict(row, **kwargs))
            written += 1
        except Exception:
            continue
    return written
