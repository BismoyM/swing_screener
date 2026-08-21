"""Tests for the canonical Multibagger *run* contract (``multibagger_run``).

These lock the run-identity / metadata invariants that make one authoritative
"current run" possible across the dashboard and the terminal:

  * every ``RunMetadata`` field is present and typed;
  * ``run_id`` is deterministic for a given (ts, symbol-set) and moves when the
    symbol set changes;
  * ``evaluation_date`` is the IST calendar date of the run;
  * ``status`` reflects completeness (EMPTY / PARTIAL / COMPLETE);
  * ``compute_cache_key`` changes when identity or a stage version changes, so a
    stale cache from an earlier run can never satisfy the current run;
  * a stored metadata blob keeps its identity but always recomputes the volatile
    ``cache_age_seconds`` (freshness is never served stale).
"""

import os
import sys

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

import multibagger_run as mr  # noqa: E402


_TS = 1_770_000_000.0  # fixed epoch for deterministic assertions
_CANDS = [
    {"symbol": "AAA", "data_completeness_pct": 100, "data_timestamp": "2026-08-18 09:00"},
    {"symbol": "BBB", "data_completeness_pct": 80, "data_timestamp": "2026-08-18 09:05"},
]


def test_metadata_has_full_contract():
    meta = mr.build_run_metadata(_TS, _CANDS, source="live_scan", now=_TS + 10)
    d = meta.to_dict()
    required = {
        "run_id", "evaluation_date", "generated_at", "data_as_of", "price_as_of",
        "discovery_version", "research_version", "conviction_version",
        "selection_version", "outcome_snapshot_version", "kronos_version",
        "status", "source", "cache_age_seconds", "completeness", "cohort_label",
    }
    assert required.issubset(d.keys()), "missing: %r" % (required - set(d.keys()))
    assert isinstance(d["cache_age_seconds"], int)
    assert 0.0 <= d["completeness"] <= 1.0
    assert d["source"] == "live_scan"


def test_run_id_deterministic_and_symbol_sensitive():
    a = mr.build_run_metadata(_TS, _CANDS).run_id
    b = mr.build_run_metadata(_TS, list(reversed(_CANDS))).run_id  # order-insensitive
    assert a == b
    c = mr.build_run_metadata(_TS, _CANDS + [{"symbol": "CCC"}]).run_id
    assert c != a, "run_id must change when the symbol set changes"


def test_evaluation_date_is_ist():
    from datetime import datetime
    meta = mr.build_run_metadata(_TS, _CANDS)
    expected = datetime.fromtimestamp(_TS, mr.IST).strftime("%Y-%m-%d")
    assert meta.evaluation_date == expected


def test_status_logic():
    assert mr.build_run_metadata(_TS, []).status == "EMPTY"
    partial = mr.build_run_metadata(
        _TS, [{"symbol": "X", "data_incomplete": True, "data_completeness_pct": 100}]
    )
    assert partial.status == "PARTIAL"
    low = mr.build_run_metadata(_TS, [{"symbol": "X", "data_completeness_pct": 10}])
    assert low.status == "PARTIAL"
    complete = mr.build_run_metadata(
        _TS, [{"symbol": "X", "data_completeness_pct": 90}]
    )
    assert complete.status == "COMPLETE"


def test_status_tolerates_a_few_flaky_symbols_in_a_large_batch():
    """One or two transient failures out of ~30 must not flip the run to PARTIAL."""
    cands = [{"symbol": "S%d" % i, "data_completeness_pct": 90} for i in range(30)]
    cands[0]["data_incomplete"] = True   # 1/30 = 3% incomplete
    cands[0]["data_completeness_pct"] = 40
    meta = mr.build_run_metadata(_TS, cands)
    assert meta.status == "COMPLETE"


def test_status_partial_when_degradation_is_broad():
    """Above the tolerated ratio, the run is honestly reported as PARTIAL."""
    cands = [{"symbol": "S%d" % i, "data_completeness_pct": 90} for i in range(30)]
    for c in cands[:6]:                   # 6/30 = 20% incomplete (> 15%)
        c["data_incomplete"] = True
    meta = mr.build_run_metadata(_TS, cands)
    assert meta.status == "PARTIAL"


def test_completeness_is_fraction():
    meta = mr.build_run_metadata(_TS, _CANDS)  # (100 + 80) / 2 / 100 = 0.9
    assert meta.completeness == 0.9


def test_cache_key_moves_with_identity_and_version():
    meta = mr.build_run_metadata(_TS, _CANDS)
    k1 = mr.compute_cache_key(meta)
    # same metadata → same key
    assert mr.compute_cache_key(meta) == k1
    # a different data_version → different key
    assert mr.compute_cache_key(meta, data_version="v9") != k1
    # a different run identity → different key
    other = mr.build_run_metadata(_TS + 3600, _CANDS)
    assert mr.compute_cache_key(other) != k1


def test_stored_metadata_keeps_identity_but_refreshes_age():
    stored = mr.build_run_metadata(_TS, _CANDS, source="live_scan", now=_TS + 5).to_dict()
    blob = {"ts": _TS, "data": _CANDS, "run_metadata": stored}
    # Load "much later": identity preserved, cache_age recomputed to the new now.
    meta = mr.metadata_from_blob(blob, source="disk_cache", now=_TS + 10_000)
    assert meta.run_id == stored["run_id"]
    assert meta.source == "disk_cache"
    assert meta.cache_age_seconds >= 10_000 - 1


def test_load_current_run_roundtrip(tmp_path):
    import json
    p = tmp_path / "cache.json"
    p.write_text(json.dumps({"ts": _TS, "data": _CANDS}))
    run = mr.load_current_run(str(p))
    assert run is not None
    assert run.run_id.startswith("run-")
    assert len(run.candidates) == 2
    assert run.metadata.cohort_label == mr.COHORT_CURRENT


def test_load_current_run_missing_returns_none(tmp_path):
    assert mr.load_current_run(str(tmp_path / "nope.json")) is None
    empty = tmp_path / "empty.json"
    empty.write_text('{"ts": 1, "data": []}')
    assert mr.load_current_run(str(empty)) is None
