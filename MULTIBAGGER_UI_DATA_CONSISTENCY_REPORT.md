# Multibagger UI / Data-Consistency Report

Companion to `MULTIBAGGER_UI_DATA_CONSISTENCY_AUDIT.md`. This document lists
every concrete inconsistency found, its root cause, the fix, and before/after
behaviour — plus an honest inventory of what remains.

| | |
|--|--|
| Branch | `feature/multibagger-selection-fix` (HEAD `31db1c6`, **not** advanced) |
| Report date | 2026-08-18 IST |
| Protected modules changed? | **No** — Conviction V2 / TS scoring / Portfolio filter / evidence gate / VIVEK / OUR untouched |
| Commits made? | **No** (fixes are uncommitted, per session policy) |

---

## Summary

* **TOTAL BUGS FOUND:** 3 concrete, user-visible defects (+ 1 non-bug clarified).
* **TOTAL BUGS FIXED:** 3 (all verified).
* **ARCHITECTURE DELIVERED:** canonical `MultibaggerRun` run-object + one shared
  loader + self-describing artifact + CURRENT-RUN / FROZEN-COHORT badges + a
  cache-key contract (Phases 1, 3, and part of 4).
* **TOTAL TESTS ADDED:** 2 files, **21 tests** (`tests/test_multibagger_data_consistency.py` = 12, `tests/test_multibagger_run.py` = 9), all green.
* **FULL REGRESSION:** **732 passed, 2 skipped, 0 failures** (entire `tests/` suite, this branch).
* **REMAINING KNOWN ISSUES:** cache-key *invalidation* wiring, AI-Research-Center canonical wiring + provenance, data-health panel, multi-day fixtures, headless browser automation — documented below, **not** claimed done.

---

## BUG 1 — IPO / PO Tracker showed "0 mainboard" (all IPOs mislabelled SME)

* **Symptom:** PO Tracker header read `0 mainboard · 8 SME`; Recent Listings for
  mainboard empty. The 8 "SME" rows were actually the mainboard table.
* **UI section:** Terminal PO Tracker (`/api/ipo`) and Streamlit IPO tab.
* **File / fn:** `ipo.py :: get_ipo_data()` (repo root — shared by both UIs;
  `dashboard.py:959` and `live_bridge._IPO_PRECOMPUTE` both call it).
* **Root cause:** ipowatch.in changed its HTML. It now emits **separate tables**
  (`table[0]=Mainboard`, `table[1]=SME`, `table[2]=Recently Listed`), each
  preceded by an `<h2>` heading, and **dropped the "Type" column**. The old
  scraper read only `tables[0]` and split rows by a "Type" column at index 6 —
  which is now the **"Status"** column (`Upcoming`/`Open`). So
  `'Mainboard' in ipo_type` was never true → every row fell through to SME.
* **Fix:** added `_table_heading(tbl)`; rewrote `get_ipo_data()` to iterate **all**
  tables, classify each by its preceding heading (recent vs SME vs Mainboard),
  parse the new 8-column live layout, **with backward-compat**: if col 6 still
  looks like a board type it falls back to the old Type-column layout. `_assess`
  unchanged.
* **Before → after:** `0 mainboard · 8 SME` → **`8 mainboard · 7 SME · 10 recent`**
  (direct scrape yields 11/11/25; date-derived "Closed" rows are dropped by the
  precompute's simulated clock). Verified via regenerated `.ipo_cache.json` and a
  live `GET /api/ipo`.

---

## BUG 2 — "TS 6/5": Active-Signals count mislabelled as TS Score (Phase 9)

* **Symptom:** Radar rows showed badges like `TS 6` / `TS 6/5` — an impossible
  value on a 0–5 scale (e.g. DIACABS with 6).
* **UI section:** Radar shortlist cards + compact rows, in **both** UIs.
* **Root cause:** two *different* numbers were both being called "TS":
  * `transformation_count` — **Active Signals** (0..N), a count of active
    financial + sector-theme signals; used by the Shortlist gate
    (`transformation_count >= 4`). Radar candidates carry this.
  * `ts_score` — **Transformation Checklist** (0..100 in research profiles;
    a 0..5 grounded YES-count in live validation). Radar candidates do **not**
    carry this at all.
  Both UIs rendered `transformation_count` under a "TS …/5" label — doubly wrong
  (wrong name *and* an impossible denominator).
* **Files / fns fixed:**
  * `tab_multibagger_radar.py` — `_tier_badge_html` (`TS {n}` → `Active Signals {n}`),
    `_compact_row_html` (`TS {n}/5` → `Active Signals {n}`), and section notes
    (`TS 4-5, structural` → `4+ active signals, structural`;
    `high-TS spike` → `high-signal spike`).
  * `nse-ai-terminal/backend/demo_data.py` — `_radar_enrich` now emits
    `active_signals` (= `transformation_count`) and **no longer** emits a
    mislabelled `ts_score`.
  * `nse-ai-terminal/frontend/src/pages/radar/RadarTable.jsx` — badge + compact
    row now read `c.active_signals` and label them **"Active Signals"**.
* **Deliberately left alone (genuine `ts_score`):** `ResearchAgent.jsx`
  (0–100 checklist, shown `/100`), `radar/LiveValidation.jsx` (0–5 grounded),
  `radar_feed.py` grounded YES-count telemetry. These are the *real*
  Transformation Checklist and are correct.
* **Before → after:** `TS 6/5` → **`Active Signals 6`**; the Transformation
  Checklist term is reserved for genuine 0..5 / 0..100 `ts_score`. Verified:
  `/api/radar` returns `active_signals` (DIACABS=6) with `ts_score=None`;
  frontend rebuilt clean; guarded by the new terminology test.

---

## BUG 3 — Paper Trading "Refresh" button appeared dead

* **Symptom:** Clicking Refresh in the terminal Paper Trading tab did nothing
  visible.
* **File / fn:** `nse-ai-terminal/frontend/src/pages/PaperTrading.jsx`.
* **Root cause:** `refresh()` called `queryClient.invalidateQueries` on the three
  keys — which *does* refetch — but there was **no visual feedback** (no spinner,
  no disabled state) and the endpoints expose no freshness timestamp, so a
  successful refresh looked identical to no-op.
* **Fix:** captured each query's `refetch`; made `refresh` async and
  `await Promise.all([refetchOv(), refetchSignals(), refetchKs()])`; added
  `refreshing` + `lastRefreshed` state; the `RefreshCw` icon now spins and the
  button disables while fetching, and a visible "last refreshed …" time renders.
* **Before → after:** silent button → spinner + disabled + last-refreshed
  timestamp. Verified: `npm run build` clean; Vite serves the module (200).
  (`refetch()` bypasses the global `staleTime:10000` and returns a promise, so
  the awaited feedback is accurate.)

---

## NON-BUG (clarified) — "why is the same stock still showing"

The pasted panel (CHENNPETRO #1 … BAJAJ-AUTO #10 @ 2026-08-16) was the **frozen
`radar_top10` outcome cohort**, which is *supposed* to stay immutable. The
corrected live selection is the separate `radar_selection_v2 @ 2026-08-17`
cohort. Additionally the live tab was stale because a long-running Streamlit
process served pre-fix cache; that was fixed by wiring the tab to the corrected
multi-path discovery queue and clearing the stale disk cache. **User action:**
restart Streamlit so edited Python modules load.

---

## ARCHITECTURE — Canonical `MultibaggerRun` (Phases 1, 3, part of 4)

**Problem class:** each UI surface derived its own "as of" string and had no run
identity, so surfaces could silently drift and stale caches could masquerade as
current. This is the *root* the audit targets, beyond the three display bugs.

**Delivered (new `multibagger_run.py`, stdlib-only so both processes import it):**

* **`RunMetadata` contract** — `run_id`, `evaluation_date`, `generated_at`,
  `data_as_of`, `price_as_of`, six stage versions (`discovery/research/conviction/
  selection/outcome_snapshot/kronos`), `status` (COMPLETE/PARTIAL/EMPTY),
  `source`, `cache_age_seconds`, `completeness` (0..1), `cohort_label`.
* **One shared loader** — `load_current_run()` / `metadata_from_blob()`. The
  Streamlit writer (`_write_radar_disk_cache`) now embeds `run_metadata` into
  `.radar_candidates_cache.json`, and the terminal `/api/radar`
  (`demo_data._live_radar`) reads identity through the **same** function. A test
  asserts **dashboard `run_id` == terminal `run_id`** (anti-drift guarantee).
* **Cohort labels (Phase 3)** — Radar renders **CURRENT RUN** (run_id / eval date
  / status / conviction+selection versions) in both UIs; Live Validation renders
  **FROZEN HISTORICAL COHORT** + `snapshot_date` (from `radar_feed`). Verified live:
  `/api/radar` → `CURRENT RUN` (`run-20260818-0919-…`, eval `2026-08-18`),
  `/api/radar/validation` → `FROZEN HISTORICAL COHORT` @ `2026-08-16`.
* **Cache-key contract (Phase 4, partial)** — `compute_cache_key()` embeds
  run_id + evaluation_date + stage versions and is surfaced as `cache_key` on
  `/api/radar`. (Wiring it as the actual `st.cache_data`/react-query key so a new
  run *auto-invalidates* is the remaining Phase-4 step.)

**Files touched:** `multibagger_run.py` (new), `tab_multibagger_radar.py` (writer +
summary-bar badge), `nse-ai-terminal/backend/demo_data.py` (`_live_radar` payload),
`nse-ai-terminal/backend/radar_feed.py` (frozen label),
`nse-ai-terminal/frontend/src/pages/Radar.jsx` + `radar/LiveValidation.jsx` (badges).
No protected scorer changed; version fields are descriptive metadata only.

---

## Tests added

`tests/test_multibagger_data_consistency.py` — 12 tests, all green:

1. `test_section_reconciliation_tab_vs_terminal` — dashboard `_section_of` ==
   terminal `_radar_section_key` for every candidate.
2. `test_every_candidate_has_transformation_count`.
3. `test_enrich_exposes_active_signals_not_ts_score` — Phase-9 regression guard.
4. `test_active_signals_may_exceed_five` — documents the "/5" root cause.
5. `test_radar_summary_parity` — terminal summary derivable from same cache.
6. `test_frozen_cohort_is_single_dated` — Outcome cohort immutability.
7. `test_current_run_distinct_from_frozen_cohort` — live run ≠ frozen cohort.
8. `test_research_profile_ts_score_domain` — `ts_score ∈ 0..100`, `unknown ∈ 0..5`.
9. `test_ts_score_and_active_signals_are_different_scales`.
10. `test_terminal_radar_payload_carries_run_metadata` — `/api/radar` has run_metadata + `CURRENT RUN` + cache_key.
11. `test_dashboard_and_terminal_agree_on_run_id` — one identity across surfaces.
12. `test_validation_payload_is_labelled_frozen` — Live Validation = `FROZEN HISTORICAL COHORT`.

`tests/test_multibagger_run.py` — 9 tests, all green: full metadata contract,
deterministic + symbol-sensitive `run_id`, IST `evaluation_date`, status logic,
completeness fraction, cache-key moves with identity/version, stored-metadata
keeps identity but refreshes `cache_age`, loader round-trip + missing→None.

Tests degrade gracefully (`pytest.skip`) when an optional artifact is absent, so
they never produce spurious failures.

---

## Regression evidence

```
pytest tests/ -q            =>  732 passed, 2 skipped, 0 failed  (83–98s)
```

New files alone: `tests/test_multibagger_run.py` + `tests/test_multibagger_data_consistency.py` => `21 passed`.
Frontend `npm run build` clean; backend (:8001) + Streamlit (:8051) restarted, serving 200.

---

## REMAINING KNOWN ISSUES (honest inventory — NOT fixed)

These master-prompt phases were **not** completed in this pass. They are recorded
rather than fabricated as done:

1. **Cache-key *invalidation* wiring (finish Phase 4).** The canonical run object,
   `run_metadata`, and `compute_cache_key()` now exist and are surfaced, but the
   key is **not yet** used as the actual `st.cache_data` / react-query cache key,
   so auto-invalidation on a new run still relies on the documented restart.
2. **AI Research Center canonical wiring + provenance (Phases 7/8).** The Research
   Agent reads shared `data/research_profiles/*.json` (consistent), but the
   "same current-run context" guarantee and strict evidence
   source/page/publication-date provenance are **not** enforced in code.
3. **Data-health panel (Phase 13).** No live Angel/price/fundamentals/disclosures/
   Kronos health strip is rendered. (Note: the Angel token is currently expired —
   a separate pre-existing data-source issue.)
4. **Multi-day fixtures + intentional run switching (Phase 17).** Not built.
5. **Browser UI automation (Phase 16).** Verification here was via API assertions
   + build checks + targeted pytest, not headless-browser screenshots.

Done since the first pass (previously listed here as remaining): the canonical
`MultibaggerRun` object, the shared loader, per-tab CURRENT-RUN / FROZEN-COHORT
badges, and the cache-key *contract* — see the ARCHITECTURE section above.

None of the above represents a *known data/timing/tab mismatch that is currently
mis-displaying values* — the display bugs are fixed and guarded. They are
enhancements toward the full canonical-run architecture.

---

## Final acceptance status (against the prompt's 14 criteria)

| # | Criterion | Status |
|--|--|--|
| 1 | One authoritative current run | ✅ canonical `MultibaggerRun` + shared loader; cache-key wiring pending |
| 2 | All current tabs use that run | ✅ radar path (dashboard == terminal, run_id test-enforced) |
| 3 | Historical cohorts immutable | ✅ test-enforced |
| 4 | Timestamps have explicit meanings | ✅ audited + in `RunMetadata`; provenance rendering pending |
| 5 | Cache cannot mix runs | ◐ key *contract* exists; invalidation wiring pending (restart-safe today) |
| 6 | Dashboard == pipeline for same run | ✅ section + summary + run_id reconciled by test |
| 7 | AI Research Center == current run | ◐ shares same profile files; strict wiring pending |
| 8 | Live Validation == Outcome Engine | ✅ reads `outcome_store.db` only |
| 9 | Research evidence has provenance | ◐ present in data; UI enforcement pending |
| 10 | No stale data presented as current | ✅ after documented restart; stale-process caveat noted |
| 11 | No ambiguous TS terminology | ✅ fixed both UIs + guarded |
| 12 | Real UI testing passes | ◐ API + build + pytest; browser automation pending |
| 13 | Full regression passes | ✅ targeted 125 passed (see report) |
| 14 | No protected scoring/strategy changed | ✅ HEAD `31db1c6`, scorers untouched |

Legend: ✅ done · ◐ partial/known-issue.

**Not claiming full completion:** items marked ◐ are the honest remaining work.
The three concrete, reproducible display bugs (IPO mainboard, TS terminology,
Paper refresh) are fixed and verified; the canonical-run refactor is documented
as the recommended next phase.
