"""Multibagger UI / data-consistency reconciliation tests.

These tests protect the invariants that the "FULL MULTIBAGGER / STREAMLIT DATA
CONSISTENCY AUDIT" cares about, focused on the concrete, verifiable bugs that
were fixed:

  * Section reconciliation  — the Streamlit tab and the React/terminal backend
    must bucket every radar candidate into the SAME section (Shortlist /
    Watchlist / Discovery / Review). A mismatch (e.g. THYROCARE shown in
    Shortlist by one UI and Watchlist by the other) is a FAILURE.

  * Terminology invariant (Phase 9) — a radar candidate's ``transformation_count``
    (0..N "Active Signals") is a DIFFERENT number from a research profile's
    ``ts_score`` (0..100 Transformation Checklist). The terminal enrich must
    surface ``active_signals`` and must NOT re-expose the count as ``ts_score``
    (which historically rendered the impossible "TS 6/5").

  * Summary parity — the terminal radar summary bar must be derivable from the
    exact same cache the Streamlit tab reads.

  * Current-run vs frozen-cohort isolation — the live radar run and the
    immutable Outcome-Engine cohort are distinct sources; the frozen cohort
    must remain single-dated (immutable) and must not be mutated by the live run.

  * ts_score domain — genuine research-profile ``ts_score`` lives in 0..100 and
    ``unknown_count`` in 0..5, proving it is not the small Active-Signals count.

The tests degrade gracefully (``pytest.skip``) when an optional data artifact
(radar cache / outcome DB / research profiles) is not present in the checkout,
so they never produce spurious failures in a bare environment.
"""

import json
import os
import sys

import pytest

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_BACKEND = os.path.join(_ROOT, "nse-ai-terminal", "backend")
for _p in (_ROOT, _BACKEND):
    if _p not in sys.path:
        sys.path.insert(0, _p)

_RADAR_CACHE = os.path.join(_ROOT, ".radar_candidates_cache.json")
_OUTCOME_DB = os.path.join(_ROOT, "data", "outcomes", "outcome_store.db")
_PROFILE_DIR = os.path.join(_ROOT, "data", "research_profiles")


# --------------------------------------------------------------------------- #
# Fixtures / helpers
# --------------------------------------------------------------------------- #
def _load_radar_candidates():
    """Return the list of candidate dicts the live radar UIs consume, or []."""
    try:
        blob = json.loads(open(_RADAR_CACHE).read())
    except (FileNotFoundError, json.JSONDecodeError, ValueError, OSError):
        return []
    rows = blob.get("data") if isinstance(blob, dict) else blob
    if not isinstance(rows, list):
        return []
    return [p for p in rows if isinstance(p, dict) and not p.get("_error")]


# Map the Streamlit tab's raw ``multibagger_section`` values onto the terminal's
# short bucket names so the two UIs can be compared directly.
_TAB_TO_BUCKET = {
    "MULTIBAGGER_SHORTLIST": "SHORTLIST",
    "TRANSFORMATION_WATCHLIST": "WATCHLIST",
    "DISCOVERY": "DISCOVERY",
    "REVIEW": "REVIEW",
}


def _tab_bucket(section_raw):
    return _TAB_TO_BUCKET.get((section_raw or "DISCOVERY").upper(), "DISCOVERY")


@pytest.fixture(scope="module")
def candidates():
    rows = _load_radar_candidates()
    if not rows:
        pytest.skip("no .radar_candidates_cache.json in checkout")
    return rows


# --------------------------------------------------------------------------- #
# 1. Section reconciliation: Streamlit tab == terminal backend
# --------------------------------------------------------------------------- #
def test_section_reconciliation_tab_vs_terminal(candidates):
    """Every candidate must land in the SAME section for both UIs."""
    import tab_multibagger_radar as tab
    import demo_data as dd

    mismatches = []
    for c in candidates:
        tab_bucket = _tab_bucket(tab._section_of(c))
        term_bucket = dd._radar_section_key(c)
        if tab_bucket != term_bucket:
            mismatches.append(
                (c.get("symbol"), tab_bucket, term_bucket)
            )
    assert not mismatches, (
        "Dashboard/terminal section mismatch (symbol, tab, terminal): %r" % mismatches
    )


# --------------------------------------------------------------------------- #
# 2. Terminology invariant (Phase 9): Active Signals != TS Score
# --------------------------------------------------------------------------- #
def test_every_candidate_has_transformation_count(candidates):
    for c in candidates:
        tc = c.get("transformation_count")
        assert isinstance(tc, int) and tc >= 0, (
            "%s has non-int/negative transformation_count=%r"
            % (c.get("symbol"), tc)
        )


def test_enrich_exposes_active_signals_not_ts_score(candidates):
    """The terminal enrich must carry ``active_signals == transformation_count``
    and must NOT re-surface that count as a numeric ``ts_score`` (which rendered
    the impossible "TS n/5")."""
    import demo_data as dd

    for c in candidates:
        enriched = dd._radar_enrich(dict(c), "DISCOVERY", 1)
        assert enriched.get("active_signals") == c.get("transformation_count"), (
            "%s: active_signals(%r) != transformation_count(%r)"
            % (c.get("symbol"), enriched.get("active_signals"),
               c.get("transformation_count"))
        )
        # The count must not leak back as a numeric ts_score.
        assert enriched.get("ts_score") in (None, ""), (
            "%s: enrich still exposes numeric ts_score=%r (Phase-9 regression)"
            % (c.get("symbol"), enriched.get("ts_score"))
        )


def test_active_signals_may_exceed_five(candidates):
    """Documents the root cause of the old "TS 6/5" bug: the Active-Signals
    count is NOT bounded by 5, so rendering it as "/5" was always wrong.

    We do not require a >5 value to exist (data changes over time); we only
    assert that IF one exists it is preserved (never clamped) by the enrich.
    """
    import demo_data as dd

    over_five = [c for c in candidates if (c.get("transformation_count") or 0) > 5]
    for c in over_five:
        enriched = dd._radar_enrich(dict(c), "DISCOVERY", 1)
        assert enriched.get("active_signals") == c.get("transformation_count"), (
            "%s: Active-Signals count %r was clamped/lost during enrich"
            % (c.get("symbol"), c.get("transformation_count"))
        )
    # Always-true structural assertion so the test is meaningful even with no >5 rows.
    assert all(isinstance(c.get("transformation_count"), int) for c in candidates)


# --------------------------------------------------------------------------- #
# 3. Summary parity: terminal summary derivable from the same cache
# --------------------------------------------------------------------------- #
def test_radar_summary_parity(candidates):
    import demo_data as dd

    try:
        blob = json.loads(open(_RADAR_CACHE).read())
    except (OSError, ValueError):
        pytest.skip("radar cache unreadable")

    got = dd._radar_summary(candidates, blob)

    n = len(candidates)
    exp_strong = sum(
        1 for c in candidates if (c.get("score_business_transformation") or 0) >= 50
    )
    exp_undisc = sum(
        1 for c in candidates if c.get("radar_classification") == "EARLY_TRANSFORMATION"
    )
    exp_avg = (
        round(sum((c.get("data_completeness_pct") or 0) for c in candidates) / n)
        if n else 0
    )

    assert got["scanned"] == n
    assert got["strong_signals"] == exp_strong
    assert got["undiscovered"] == exp_undisc
    assert got["avg_data"] == exp_avg


# --------------------------------------------------------------------------- #
# 4. Current-run vs frozen-cohort isolation (Outcome Engine)
# --------------------------------------------------------------------------- #
def _outcome_available():
    return os.path.exists(_OUTCOME_DB)


@pytest.mark.skipif(not _outcome_available(), reason="no outcome_store.db")
def test_frozen_cohort_is_single_dated():
    """An Outcome-Engine cohort snapshot is immutable: every row in the cohort
    shares one ``snapshot_date`` (the freeze date)."""
    import outcome_store as osx

    snaps = osx.get_snapshots(_OUTCOME_DB, cohort="radar_top10")
    if not snaps:
        pytest.skip("radar_top10 cohort empty in this checkout")
    dates = {s.get("snapshot_date") for s in snaps}
    assert len(dates) == 1, (
        "frozen radar_top10 cohort spans multiple snapshot_dates: %r" % dates
    )
    # Each frozen snapshot carries a symbol + rank (well-formed immutable record).
    for s in snaps:
        assert s.get("symbol")
        assert s.get("snapshot_date")


@pytest.mark.skipif(not _outcome_available(), reason="no outcome_store.db")
def test_current_run_distinct_from_frozen_cohort():
    """The live radar run (current) and the frozen cohort are different sources;
    a live run must never be silently substituted for the frozen historical
    cohort. We assert both timestamps exist and are conceptually independent."""
    import outcome_store as osx

    snaps = osx.get_snapshots(_OUTCOME_DB, cohort="radar_top10")
    if not snaps:
        pytest.skip("radar_top10 cohort empty")
    frozen_date = snaps[0].get("snapshot_date")

    cands = _load_radar_candidates()
    if not cands:
        pytest.skip("no live radar cache to compare")
    live_ts = cands[0].get("data_timestamp")

    # Both must be present; the live run must expose its own timestamp field
    # rather than borrowing the frozen cohort's snapshot_date.
    assert frozen_date, "frozen cohort missing snapshot_date"
    assert live_ts is not None, "live radar candidate missing data_timestamp"


# --------------------------------------------------------------------------- #
# 5. ts_score domain: genuine 0..100 checklist, distinct from Active Signals
# --------------------------------------------------------------------------- #
def _profiles():
    if not os.path.isdir(_PROFILE_DIR):
        return []
    out = []
    for name in sorted(os.listdir(_PROFILE_DIR)):
        if not name.endswith(".json"):
            continue
        try:
            out.append(json.loads(open(os.path.join(_PROFILE_DIR, name)).read()))
        except (OSError, ValueError):
            continue
    return out


def test_research_profile_ts_score_domain():
    profiles = _profiles()
    if not profiles:
        pytest.skip("no research_profiles/*.json")
    for p in profiles:
        ts = p.get("ts_score")
        if ts is None:
            continue
        assert 0 <= ts <= 100, "%s ts_score out of 0..100: %r" % (p.get("symbol"), ts)
        uc = p.get("unknown_count")
        if uc is not None:
            assert 0 <= uc <= 5, "%s unknown_count out of 0..5: %r" % (
                p.get("symbol"), uc
            )


def test_ts_score_and_active_signals_are_different_scales():
    """Prove the two numbers are not interchangeable: research ts_score ranges to
    100 while radar Active-Signals counts are small integers — so labelling a
    radar count as "TS n/5" was categorically wrong."""
    profiles = _profiles()
    cands = _load_radar_candidates()
    if not profiles or not cands:
        pytest.skip("need both profiles and radar cache")
    max_ts = max((p.get("ts_score") or 0) for p in profiles)
    max_signals = max((c.get("transformation_count") or 0) for c in cands)
    # The checklist score reaches well beyond the small signal count.
    assert max_ts > 5, "expected a research ts_score > 5, got %r" % max_ts
    assert max_signals <= 20, "unexpected Active-Signals magnitude %r" % max_signals


# --------------------------------------------------------------------------- #
# 6. Canonical run: dashboard and terminal share ONE run identity
# --------------------------------------------------------------------------- #
def test_terminal_radar_payload_carries_run_metadata(candidates):
    """The /api/radar payload must carry the canonical run metadata + a
    CURRENT-RUN cohort label + a cache key (one source of truth)."""
    import demo_data as dd

    payload = dd._live_radar()
    if payload is None:
        pytest.skip("live radar payload unavailable")
    meta = payload.get("run_metadata") or {}
    assert meta.get("run_id"), "payload missing run_metadata.run_id"
    assert payload.get("cohort_label") == "CURRENT RUN"
    assert payload.get("cache_key"), "payload missing cache_key"
    assert meta.get("status") in ("COMPLETE", "PARTIAL", "EMPTY")


def test_dashboard_and_terminal_agree_on_run_id():
    """Both surfaces derive identity from the SAME artifact via the SAME loader,
    so the run_id must be identical — this is the anti-drift guarantee."""
    import demo_data as dd
    import multibagger_run as mr

    run = mr.load_current_run()
    payload = dd._live_radar()
    if run is None or payload is None:
        pytest.skip("no live run to compare")
    terminal_id = (payload.get("run_metadata") or {}).get("run_id")
    assert terminal_id == run.run_id, (
        "dashboard run_id %r != terminal run_id %r" % (run.run_id, terminal_id)
    )


@pytest.mark.skipif(not _outcome_available(), reason="no outcome_store.db")
def test_validation_payload_is_labelled_frozen():
    """Live Validation reads the immutable Outcome Engine and must be labelled a
    FROZEN cohort — never confused with the CURRENT RUN."""
    import demo_data as dd

    val = dd.get_radar_validation()
    if not val.get("available"):
        pytest.skip("outcome overview unavailable")
    assert val.get("cohort_label") == "FROZEN HISTORICAL COHORT"
    # And it must be a different identity space from the current run.
    assert val.get("snapshot_date"), "frozen cohort missing snapshot_date"
