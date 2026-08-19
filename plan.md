# Multibagger UI / Data-Consistency — Plan & Progress

**Branch:** `feature/multibagger-selection-fix` (HEAD `31db1c6`, uncommitted; no commits per session policy)
**Timezone of record:** Asia/Kolkata (IST)
**Goal:** one authoritative "current run", consistent across the Streamlit dashboard,
the React/terminal, the AI Research Center, and the Outcome Engine — so the
original class of stale/mismatched-data bugs cannot recur.

---

## DONE (fixed + verified)

### Concrete UI bugs
- [x] **IPO mainboard** (`ipo.py`) — ipowatch.in layout change; classify all tables by heading + 8-col parse (backward-compat). `0 mainboard·8 SME` → `8·7·10`. Both UIs.
- [x] **"TS 6/5"** terminology — `transformation_count` (Active Signals, 0..N) vs `ts_score` (Transformation Checklist, 0..5/0..100). Fixed labels in `tab_multibagger_radar.py`, `demo_data.py`, `RadarTable.jsx`. Genuine `ts_score` uses left intact.
- [x] **Paper Refresh UX** (`PaperTrading.jsx`) — async `await` all refetches + spinner + last-refreshed time.

### Architecture — Phase 1 (canonical run) foundation
- [x] **Canonical `MultibaggerRun` object** — new stdlib-only `multibagger_run.py`:
  `RunMetadata` contract (run_id, evaluation_date, generated_at, data_as_of,
  price_as_of, 6 stage versions, status, source, cache_age_seconds, completeness,
  cohort_label) + `MultibaggerRun` + `load_current_run()` (the ONE shared loader)
  + `build_run_metadata()` + `metadata_from_blob()` + `compute_cache_key()`.
- [x] **Self-describing artifact** — writer (`tab_multibagger_radar._write_radar_disk_cache`)
  now embeds `run_metadata` in `.radar_candidates_cache.json`.
- [x] **One identity across surfaces** — terminal `/api/radar` (`demo_data._live_radar`)
  surfaces `run_metadata` + `cohort_label` + `cache_key` via the SAME loader;
  test asserts dashboard `run_id` == terminal `run_id`.
- [x] **Cohort badges (Phase 3)** — Radar shows **CURRENT RUN** (run_id/eval/status/
  versions) in both UIs; Live Validation shows **FROZEN HISTORICAL COHORT** + snapshot_date
  (terminal `radar_feed.build_outcome_overview` → `cohort_label`; `Radar.jsx`,
  `LiveValidation.jsx` badges; Streamlit summary-bar badge).
- [x] **Cache-key contract (Phase 4, partial)** — `compute_cache_key()` embeds
  run_id + evaluation_date + stage versions; surfaced as `cache_key` in `/api/radar`.

### Tests / regression
- [x] `tests/test_multibagger_run.py` (9) + `tests/test_multibagger_data_consistency.py` (12) — all green.
- [x] **Full regression: 732 passed, 2 skipped, 0 failures.**
- [x] Frontend `npm run build` clean; backend (:8001) + Streamlit (:8051) restarted & serving 200.

---

## REMAINING (ordered — do next, do NOT add new features first)

1. **Cache-key invalidation wiring (finish Phase 4).** Use `compute_cache_key`
   to key the Streamlit `st.cache_data` / react-query so a new run auto-invalidates
   (today: correct after restart; identity/key exists but isn't the cache key yet).
2. **AI Research Center canonical wiring + provenance (Phases 7/8).** Make the
   Research Center consume `load_current_run()` context; enforce evidence
   source/page/publication-date; `UNKNOWN` stays `UNKNOWN`.
3. **Live data-health panel (Phase 13).** Angel / price / fundamentals / disclosures
   / Kronos health strip; never show stale as current (note: Angel token currently expired).
4. **Multi-day fixtures + intentional run switching (Phase 17).** Runs A/B/C; assert
   no cross-run bleed; "current" == latest valid completed run.
5. **Headless browser tests (Phase 16).** Playwright assertions on the run badge,
   cohort labels, Active-Signals label, and per-subtab freshness.

---

## Notes / operational
- Streamlit does **not** hot-reload Python — restart after edits (done this session).
- Backend binds IPv6 `::1` only → `curl http://[::1]:8001/...`.
- Protected scorers untouched (Conviction V2 / TS / Portfolio / evidence gate / VIVEK / OUR).
- No commits; work is uncommitted on `feature/multibagger-selection-fix`.
