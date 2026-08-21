"""Canonical Multibagger *run* contract — ONE source of truth per pipeline run.

Both frontends (the Streamlit dashboard and the React/terminal backend) share a
single on-disk artifact for the live radar run: ``.radar_candidates_cache.json``
(written by the Streamlit scan, read by the terminal ``demo_data._live_radar``).
Historically each surface derived its own "as of" string and had no run identity,
which is the class of bug the data-consistency audit targets.

This module makes that artifact *self-describing*: a small, dependency-light
(stdlib-only) run-metadata contract plus a single loader that both surfaces call.
It intentionally does **not** import Streamlit, FastAPI, pandas, or any scoring
module, so it is safe to import from either process.

Contract (``RunMetadata``):

    run_id                    stable id for this run (derived from ts + symbols)
    evaluation_date           IST calendar date the run represents (YYYY-MM-DD)
    generated_at              ISO-8601 IST — when the pipeline produced the run
    data_as_of                ISO-8601 IST — recency of the market/fundamental data
    price_as_of               ISO-8601 IST — recency of the price snapshot used
    discovery_version         pipeline stage versions (descriptive tags, not scores)
    research_version
    conviction_version
    selection_version
    outcome_snapshot_version
    kronos_version
    status                    COMPLETE | PARTIAL | EMPTY
    source                    live_scan | disk_cache
    cache_age_seconds         now - ts
    completeness              0..1 (avg candidate data completeness)
    cohort_label              human label, e.g. "CURRENT RUN"

Nothing here changes any score. Version fields are descriptive metadata only.
"""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass, field, asdict
from datetime import datetime
from typing import Any, Dict, List, Optional

from ist import IST

# Default location of the shared live-run artifact (repo root).
DEFAULT_CACHE_PATH = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), ".radar_candidates_cache.json"
)

# Descriptive stage-version tags (NOT scores). Bump when a stage's contract
# changes so cache keys and displayed provenance move with it.
PIPELINE_VERSIONS: Dict[str, str] = {
    "discovery_version": "multipath-v1",
    "research_version": "langgraph-v1",
    "conviction_version": "v2",
    "selection_version": "v2",
    "outcome_snapshot_version": "v1",
    "kronos_version": "research-only",
}

COHORT_CURRENT = "CURRENT RUN"
COHORT_FROZEN = "FROZEN HISTORICAL COHORT"
COHORT_FORWARD = "FORWARD VALIDATION COHORT"


# --------------------------------------------------------------------------- #
# Dataclasses
# --------------------------------------------------------------------------- #
@dataclass
class RunMetadata:
    run_id: str
    evaluation_date: str
    generated_at: str
    data_as_of: str
    price_as_of: str
    status: str
    source: str
    cache_age_seconds: int
    completeness: float
    cohort_label: str = COHORT_CURRENT
    discovery_version: str = PIPELINE_VERSIONS["discovery_version"]
    research_version: str = PIPELINE_VERSIONS["research_version"]
    conviction_version: str = PIPELINE_VERSIONS["conviction_version"]
    selection_version: str = PIPELINE_VERSIONS["selection_version"]
    outcome_snapshot_version: str = PIPELINE_VERSIONS["outcome_snapshot_version"]
    kronos_version: str = PIPELINE_VERSIONS["kronos_version"]

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class MultibaggerRun:
    metadata: RunMetadata
    candidates: List[dict] = field(default_factory=list)

    @property
    def run_id(self) -> str:
        return self.metadata.run_id

    def to_dict(self) -> Dict[str, Any]:
        return {"metadata": self.metadata.to_dict(), "candidates": self.candidates}


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def _symbols(candidates: List[dict]) -> List[str]:
    return sorted(
        str(c.get("symbol"))
        for c in candidates
        if isinstance(c, dict) and c.get("symbol")
    )


def _run_id(ts: float, candidates: List[dict]) -> str:
    """Stable id: IST minute of the run + a short hash of its symbol set.

    Deterministic for a given (ts, symbols) pair so the same artifact always
    yields the same run_id (safe cache key), while a new scan (new ts / new
    symbol set) yields a new id.
    """
    try:
        stamp = datetime.fromtimestamp(float(ts), IST).strftime("%Y%m%d-%H%M")
    except (ValueError, OSError, TypeError, OverflowError):
        stamp = "unknown"
    digest = hashlib.sha1(
        ("|".join(_symbols(candidates))).encode("utf-8")
    ).hexdigest()[:6]
    return "run-%s-%s" % (stamp, digest)


def _iso_ist(ts: Optional[float]) -> str:
    if ts is None:
        return ""
    try:
        return datetime.fromtimestamp(float(ts), IST).isoformat(timespec="seconds")
    except (ValueError, OSError, TypeError, OverflowError):
        return ""


def _completeness(candidates: List[dict]) -> float:
    vals = [
        (c.get("data_completeness_pct") or 0)
        for c in candidates
        if isinstance(c, dict)
    ]
    if not vals:
        return 0.0
    return round(sum(vals) / len(vals) / 100.0, 3)


# A run is downgraded to PARTIAL only when data degradation is *broad*. A handful
# of flaky symbols (transient yfinance failures) in a large scan must not
# invalidate the whole run — that previously happened on nearly every scan and
# left the dashboard perpetually "PARTIAL / stale". One incomplete row out of ~30
# is noise, not a degraded run.
_PARTIAL_INCOMPLETE_RATIO = 0.15    # tolerate up to ~15% incomplete candidates
_PARTIAL_COMPLETENESS_FLOOR = 0.6   # ...unless overall data quality is poor


def _status(candidates: List[dict], completeness: float) -> str:
    if not candidates:
        return "EMPTY"
    incomplete = sum(
        1 for c in candidates if isinstance(c, dict) and c.get("data_incomplete")
    )
    incomplete_ratio = incomplete / len(candidates)
    if (
        incomplete_ratio > _PARTIAL_INCOMPLETE_RATIO
        or completeness < _PARTIAL_COMPLETENESS_FLOOR
    ):
        return "PARTIAL"
    return "COMPLETE"


def _data_as_of(candidates: List[dict], fallback_iso: str) -> str:
    """Best-effort recency of the market data — the max candidate data_timestamp."""
    stamps = [
        str(c.get("data_timestamp"))
        for c in candidates
        if isinstance(c, dict) and c.get("data_timestamp")
    ]
    if stamps:
        return max(stamps)
    return fallback_iso


# --------------------------------------------------------------------------- #
# Public API
# --------------------------------------------------------------------------- #
def build_run_metadata(
    ts: float,
    candidates: List[dict],
    *,
    source: str = "disk_cache",
    now: Optional[float] = None,
    cohort_label: str = COHORT_CURRENT,
) -> RunMetadata:
    """Derive the canonical run metadata from a raw cache ``ts`` + candidate list."""
    import time as _time

    now = _time.time() if now is None else now
    generated = _iso_ist(ts)
    completeness = _completeness(candidates)
    data_as_of = _data_as_of(candidates, generated)
    try:
        eval_date = datetime.fromtimestamp(float(ts), IST).strftime("%Y-%m-%d")
    except (ValueError, OSError, TypeError, OverflowError):
        eval_date = ""
    try:
        age = int(max(0, now - float(ts)))
    except (ValueError, TypeError):
        age = 0
    return RunMetadata(
        run_id=_run_id(ts, candidates),
        evaluation_date=eval_date,
        generated_at=generated,
        data_as_of=data_as_of,
        price_as_of=data_as_of,
        status=_status(candidates, completeness),
        source=source,
        cache_age_seconds=age,
        completeness=completeness,
        cohort_label=cohort_label,
    )


def metadata_from_blob(
    blob: dict, *, source: str = "disk_cache", now: Optional[float] = None
) -> RunMetadata:
    """Return the run metadata for a loaded cache blob.

    If the blob already carries a stored ``run_metadata`` (written by the
    canonical writer) it is trusted for identity/versions, but the volatile
    ``cache_age_seconds`` is always recomputed so freshness is never stale.
    """
    ts = blob.get("ts") if isinstance(blob, dict) else None
    rows = blob.get("data") if isinstance(blob, dict) else blob
    candidates = [c for c in (rows or []) if isinstance(c, dict) and not c.get("_error")]
    stored = blob.get("run_metadata") if isinstance(blob, dict) else None
    if isinstance(stored, dict) and stored.get("run_id"):
        meta = build_run_metadata(ts or 0, candidates, source=source, now=now)
        # Prefer stored identity/versions; keep freshly-computed volatile fields.
        merged = {**meta.to_dict(), **stored}
        merged["cache_age_seconds"] = meta.cache_age_seconds
        merged["source"] = source
        return RunMetadata(**{k: merged[k] for k in RunMetadata.__dataclass_fields__})
    return build_run_metadata(ts or 0, candidates, source=source, now=now)


def load_current_run(
    cache_path: str = DEFAULT_CACHE_PATH, *, now: Optional[float] = None
) -> Optional[MultibaggerRun]:
    """THE single loader for the current live run, shared by both frontends.

    Returns ``None`` when the artifact is missing/invalid/empty so callers fall
    back to their own seed/empty state.
    """
    try:
        with open(cache_path, "r") as fh:
            blob = json.load(fh)
    except (FileNotFoundError, json.JSONDecodeError, ValueError, OSError):
        return None
    rows = blob.get("data") if isinstance(blob, dict) else blob
    if not isinstance(rows, list) or not rows:
        return None
    candidates = [c for c in rows if isinstance(c, dict) and not c.get("_error")]
    if not candidates:
        return None
    meta = metadata_from_blob(blob, source="disk_cache", now=now)
    return MultibaggerRun(metadata=meta, candidates=candidates)


def compute_cache_key(meta: RunMetadata, *, data_version: Optional[str] = None) -> str:
    """A cache key that changes whenever the run identity or its versions change.

    Embeds ``run_id`` + ``evaluation_date`` + the stage versions, so a stale
    cache from a previous run can never satisfy a request for the current run.
    """
    parts = [
        meta.run_id,
        meta.evaluation_date,
        meta.discovery_version,
        meta.research_version,
        meta.conviction_version,
        meta.selection_version,
        data_version or "",
    ]
    return "mbrun:" + hashlib.sha1("|".join(parts).encode("utf-8")).hexdigest()[:12]
