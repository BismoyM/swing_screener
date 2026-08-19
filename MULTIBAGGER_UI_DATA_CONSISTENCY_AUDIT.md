# Multibagger UI / Data-Consistency Audit

**Scope:** End-to-end trace of every data source feeding the Multibagger Radar
and the NSE-AI terminal, per the "FULL MULTIBAGGER / STREAMLIT DATA CONSISTENCY
AUDIT + FIX" master prompt.

| | |
|--|--|
| Branch | `feature/multibagger-selection-fix` |
| HEAD | `31db1c6` (unchanged — no commits made) |
| Audit date | 2026-08-18 IST |
| Timezone of record | `Asia/Kolkata` (IST) |
| Frontends | Streamlit (`dashboard.py` + `tab_*.py`) and React/Vite terminal (`nse-ai-terminal/`, FE :3000 / BE :8001, IPv6 `::1`) |

> This document is the **diagnosis / source-of-truth matrix**. Concrete fixes and
> their before/after are in `MULTIBAGGER_UI_DATA_CONSISTENCY_REPORT.md`.
> **No protected scoring/strategy module was changed.** HEAD is untouched.

---

## PHASE 0 — Freeze (recorded, no code changes)

* Git branch: `feature/multibagger-selection-fix`; HEAD `31db1c6`.
* Working tree: ~30 modified + several untracked files **left untouched**
  (prior/parallel WIP). No `reset`, no `clean`, no branch switch, no commit.
* **Decision (autopilot):** stay on the current branch to preserve uncommitted
  user work. A dedicated `feature/multibagger-ui-data-consistency` branch is
  *recommended* but not created, because switching would strand the dirty tree.
  Deliverables are added as new files only.

---

## PHASE 1 — Source-of-truth matrix (real data flow)

### Terminal (React) — backend routes → data source

| UI section | Route | Backend fn | Data source (system of record) | Timestamp field | Cohort/run key |
|--|--|--|--|--|--|
| Radar (all subtabs) | `GET /api/radar` | `demo_data.get_radar()` → `_live_radar()` | `./.radar_candidates_cache.json` (`{ts, data:[…]}`) written by the Streamlit scan | `data_timestamp` (per candidate); `ts` (cache wrapper → `as_of`) | wrapper `ts` = live run |
| Live Validation | `GET /api/radar/validation` | `demo_data.get_radar_validation()` → `radar_feed` | `data/outcomes/outcome_store.db` (`radar_top10` / `control`) | `snapshot_date` | cohort name (frozen) |
| IPO / PO Tracker | `GET /api/ipo` | `live_bridge.get_ipo_live()` | `./.ipo_cache.json` ← subprocess `_IPO_PRECOMPUTE` ← `ipo.get_ipo_data()` (scrapes ipowatch.in + yfinance) | cache mtime / precompute run | — |
| Research Agent | `GET /api/research-agent/profiles` | `live.get_research_agent` / `dd.get_research_agent` | `data/research_profiles/*.json` | `generated_at` | per-profile |
| Research sign-offs | `GET /api/research-agent/signoffs` | `dd.get_research_signoffs()` | `data/research_signoff.json` (shared with dashboard) | file mtime | — |
| Paper Trading | `GET /api/paper-trading[...]` | `server.py` + `paper_engine` | `~/paper_trading.db` / `~/intraday_paper_trading.db` | live | — |

### Streamlit (dashboard) — tab → data source

| UI section | File / fn | Data source | Notes |
|--|--|--|--|
| Multibagger Radar | `tab_multibagger_radar.py::_load_radar_candidates` | discovery queue `get_research_queue_symbols(80)` (fallback `opportunity_finder`) → writes `.radar_candidates_cache.json` | **Same cache** the terminal reads → single source of truth for the radar run |
| Section routing | `tab_multibagger_radar.py::_section_of` | candidate `multibagger_section` / `data_incomplete` | Mirrored by terminal `demo_data._radar_section_key` |
| IPO | `dashboard.py:959` | `ipo.get_ipo_data()` | **Same scraper** as terminal → the IPO fix benefits both UIs |
| Live Validation | outcome tab | `outcome_store.py` on `data/outcomes/outcome_store.db` | Frozen cohorts |
| Research profiles | research tab | `data/research_profiles/*.json` | Same files as terminal |

**Key finding (positive):** the Radar in both UIs already funnels through **one**
artifact — `.radar_candidates_cache.json`. The Streamlit tab is the *writer*; the
terminal `demo_data._live_radar()` is a faithful *reader*. This is the closest
thing to a canonical run object today and is why section/summary reconciliation
is achievable (see the test).

---

## PHASE 2 — Timestamp audit

| Meaning | Where it lives | Correct? |
|--|--|--|
| `generated_at` (pipeline ran) | research profiles; radar cache wrapper `ts` | ✅ present |
| `data_as_of` / `data_timestamp` (market data recency) | radar candidate `data_timestamp` | ✅ present, rendered as `as_of` in IST via `datetime.fromtimestamp(ts, IST)` |
| `evaluation_date` (recommendation date) | radar cohort / outcome `snapshot_date` | ✅ for frozen cohort |
| `snapshot_date` (frozen freeze date) | `outcome_store` snapshots | ✅ immutable, single-dated per cohort (test-enforced) |
| `source_publication_date` (evidence doc date) | research-profile `evidence[].date` | ⚠️ present but **not uniformly rendered with provenance** in the UI (see remaining issues) |

* **Timezone:** the terminal converts cache `ts`→IST explicitly (`IST` tz in
  `demo_data`). No naive-UTC display was found on the radar path.
* **No hardcoded "today" date** was found on the radar render path. (The IPO
  precompute uses a *simulated* system date 2026-08-18 for open/closed
  derivation — that is intentional demo-clock behaviour, documented in the report.)

---

## PHASE 3 — Cohort consistency

| Cohort | Source | Rule | Status |
|--|--|--|--|
| Live radar run | `.radar_candidates_cache.json` | must show CURRENT RUN | ✅ both UIs read the same cache |
| `radar_top10` (10) | `outcome_store.db` @ frozen date | immutable frozen historical | ✅ single `snapshot_date`; test-enforced |
| `control` (58) | `outcome_store.db` | immutable | ✅ |
| `radar_selection_v2` | corrected selection cohort | current-run selection | ✅ (separate from frozen `radar_top10`) |

**Confirmed earlier in-session:** a user-visible "why is the same stock still
showing" was the **frozen `radar_top10 @ 2026-08-16` cohort** (correctly
immutable) vs the live run — *not* a bug. The live tab was additionally stale
because a long-running Streamlit process served pre-fix cache; fixed by wiring
the tab to the corrected discovery queue and clearing the stale cache.

**Update (this pass):** explicit cohort badges are now rendered — **CURRENT RUN**
(run_id / eval date / status / versions) on the Radar in both UIs, and **FROZEN
HISTORICAL COHORT** + snapshot_date on Live Validation, all driven by the shared
`multibagger_run` metadata. Data isolation was already correct; the *labelling*
gap is closed for the primary surfaces. Remaining: extend the badge to *every*
subtab and add the `FORWARD VALIDATION COHORT` case.

---

## PHASE 4 — Cache audit

| Cache | Key | TTL / invalidation | Safe for today? |
|--|--|--|--|
| `.radar_candidates_cache.json` | wrapper `ts` (epoch) | rewritten on each Streamlit scan; terminal reads latest | ✅ once the writer runs post-fix (stale-process caveat below) |
| `.ipo_cache.json` | file + TTL gate in `live_bridge` | TTL-gated; bg refresh spawned on read | ✅ regenerated during fix |
| `st.cache_data` (tab) | Streamlit default keys | per-process | ⚠️ **stale-process risk**: a long-lived Streamlit process running pre-edit Python serves an old cache until restart |
| react-query (FE) | query keys | `staleTime:10000`; `invalidateQueries`/`refetch` | ✅ Paper refresh now awaits `refetch` |

**Root stale-cache mechanism (important):** Streamlit does **not** hot-reload
Python module edits. A running dashboard keeps executing pre-fix code and keeps
writing an old-schema `.radar_candidates_cache.json` (e.g. missing
`cyclicality`/`section`). The terminal then faithfully renders stale data. The
correct remediation is **restart the Streamlit process** (documented), not
disabling caching.

---

## PHASES 5–20 — Status of the larger architectural asks

The master prompt additionally specifies a canonical `MultibaggerRun` object,
per-tab run-metadata labels, a redesigned cache-key scheme, multi-day fixtures,
browser UI automation, AI-grounding provenance enforcement, and a live
data-health panel.

**Delivered this pass:** the canonical `MultibaggerRun` object + one shared loader
(`multibagger_run.py`), a self-describing `run_metadata` embedded in the shared
artifact, CURRENT-RUN / FROZEN-COHORT badges on the primary surfaces, and a
cache-key *contract* (`compute_cache_key`). **Still outstanding:** cache-key
*invalidation* wiring, AI-grounding provenance enforcement, the data-health panel,
multi-day fixtures, and headless-browser automation. What is done vs outstanding
is enumerated honestly in the companion **REPORT**. This audit did **not**
fabricate completion of the outstanding items.

---

## Reconciliation coverage added

`tests/test_multibagger_data_consistency.py` (9 tests, all green) enforces:

* **Section reconciliation** — Streamlit `_section_of` == terminal
  `_radar_section_key` for every candidate (dashboard == terminal).
* **Terminology invariant (Phase 9)** — every candidate has integer
  `transformation_count`; terminal enrich exposes `active_signals ==
  transformation_count` and **never** re-surfaces it as a numeric `ts_score`
  (the "TS 6/5" regression guard).
* **Summary parity** — terminal summary bar recomputes from the same cache.
* **Cohort isolation** — `radar_top10` is single-dated/immutable; live run
  timestamp is distinct from the frozen cohort's `snapshot_date`.
* **ts_score domain** — research-profile `ts_score ∈ 0..100`,
  `unknown_count ∈ 0..5`, proving it is a different scale from Active Signals.
