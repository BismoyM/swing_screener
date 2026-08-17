# FINAL BLACK-BOX CERTIFICATION — NSE AI Terminal (React) vs Streamlit reference

**Date:** 2026-08-17 02:21 IST
**Certifying agent:** Independent QA / Release Certification (black-box, first pass — no code changed during discovery)
**Verdict (first pass):** **READY WITH WARNINGS** (see Release Decision). Strict release rule ⇒ **NOT READY for unqualified release** because 2 Streamlit Intel subtabs are absent in React.
**Verdict (post-fix, 2026-08-17 10:07 IST):** ✅ **READY** — I-1 (P1), I-2 (P2), I-3 (P2) all resolved & re-verified (see "Post-Fix Resolution" below).

---

## Post-Fix Resolution (2026-08-17 10:07 IST)

All three gaps found in the first pass were implemented and verified end-to-end (backend `/api/*` + clean `vite build`). Only the React repo was touched; **swing_screener source stayed read-only**.

| ID | Was | Now | Verification |
|----|-----|-----|--------------|
| **I-1 (P1)** | React Intel had only `Sector Rotation`; `PEAD + Momentum` and `Re-entry` subtabs missing | `Intel.jsx` now has **3 subtabs** (Sector Rotation / PEAD + Momentum / Re-entry); backend `get_intel_live()` serves a background-refreshed disk cache (`.intel_cache.json`) via `_live_or` | `/api/intel` → `source:live`, **22 sectors** (+ per-sector leaders), **PEAD 13 buy / 36 watch / 20 rows**, **6 re-entry**. Build clean. |
| **I-2 (P2)** | `/api/ipo` served static demo seed, bypassing `_live_or` | `get_ipo_live()` (long-TTL `.ipo_cache.json` over `ipo.get_ipo_data()`, live→React shape transform, synthesized watchlist), wired `/ipo` via `_live_or` | `/api/ipo` → `source:live`, **13 mainboard / 10 SME / 25 recent / 6 watchlist** (e.g., "Skyways Air Services" 24–27 Aug, est_listing numeric). Transient ipowatch timeout → **graceful demo fallback, no cache poisoning**. |
| **I-3 (P2)** | Intel sectors from static seed | Sectors now read live from the platform's disk cache (`sector_cache.json`, robust against mid-refresh) inside `get_intel_live()` | Live sectors present with real trend/breadth/vol + leaders; money-flow derived honestly from live sector trends when the in-memory summary is cold. |

**No-regression re-sweep (all `source:live`):** home, market, screener (68 results, universe 588), portfolio, alerts, system-health, journal, paper-trading; `/stock/YESBANK` (on-demand, ₹22.67, score 10), `/stock/WSTCSTPAPR` (₹611.35, score 100); `research-agent/analyze` MINDACORP (`available:true`, full profile) + YESBANK (`available:false` + real technical, no fabricated thesis). **Anti-fabrication intact.**

---


## Environment

| Item | Value |
|------|-------|
| React repo | `nse-ai-terminal` @ branch `ui/premium-redesign` `f08d769` |
| swing_screener repo | `main` `24c58d2` (15 WIP-dirty files — concurrent work, untouched) |
| Python | 3.9.6 (Xcode framework) |
| Node | v26.7.0, npm 11.19.0 |
| Frontend | Vite dev server :3000 (live) — production `vite build` succeeds (2561 modules) |
| React backend | FastAPI `server:app` :8001 (**the backend the React app uses**, `VITE_BACKEND_URL`) |
| Other backend | `app.main` :8000 (older, **not** used by React) |
| Streamlit | :8501, :8502, :8055 (reference) |
| Database | `~/swing_screener_journal.db` (`scan_snapshots`), `phase9.db`, paper/journal dbs |
| `DEMO_MODE` | env default `"true"` — **but only a health-response LABEL; does NOT gate data**. `_live_or()` always tries live first. |
| `LIVE_ENABLED` | true (`NSE_LIVE`=1 default, `SS_DIR` resolved) |

All services verified running and responsive (health 200).

## Git

No commits made. Working changes on React repo = the 3 files from the "search any stock → data" task:
`backend/live_bridge.py`, `backend/server.py`, `frontend/src/pages/AIResearch.jsx`. swing_screener source untouched (read-only).

## Feature Parity (top level)

All **17** Streamlit top-level tabs have a matching React route. React adds `/stock/:symbol` workspace.

## Universe Validation

- NSE EQ master ≈ **2,387**; liquid universe ≈ **1,152**; **current qualifying opportunities = 592** (score ≥ 40, latest scan `2026-08-16T16:26:52`).
- React `/api/screener` reports `universe_size: 592`, `min_score: 40`, `source: live`, and returns **68** rows.
- **68 is CORRECT and matches Streamlit exactly.** `opportunity_finder.get_top_opportunities_from_snapshot()` applies a sector-diversification cap (`_MSS`) that reduces the 592 qualifiers to 68 shown; **Streamlit `dashboard.py:931` calls the identical function.** 592 (raw qualifiers) is surfaced faithfully as `universe_size`.
- React gets its universe from the **same authoritative snapshot** via the swing_screener venv subprocess bridge. ✅

## Real Stock Testing / Data Parity

React `/api/stock` is an **exact passthrough** of the authoritative snapshot — no frontend recalculation. Verified `WSTCSTPAPR`: price/score/setup/rsi/adx/entry/stop/target1/rr all match to the decimal (see FINAL_DATA_PARITY.md).

**Search-any-stock (the delivered fix):** any fetchable/stored symbol now returns a full live-computed workspace (verified YESBANK score 10, IRCTC score 29 — previously dead-ended). Unfetchable symbols return an **honest "no market data"** message (TATAMOTORS defunct post-demerger, FAKESYM123) — **no fabrication.**

## ENTRY / Screener / Stock Workspace

Backed by the same authoritative levels (`_compute_levels`) surfaced read-only; parity confirmed via the passthrough test. Screener filters/sorting operate over the real 68-row set. ✅

## Portfolio / Paper Trading

- `/api/portfolio` `source: live` (holdings, totals, sector exposure, risk map).
- `/api/paper-trading` `source: live`, 5 open positions, ₹10,00,000 starting capital, **all 6 subtabs** present in React (Overview, Positions, Signals, Analytics, Risk & Learning, Rotation). No live trades placed. ✅

## AI Coach / AI Research

- "AI Coach" is **not** a standalone tab — it's a Portfolio insight panel in Streamlit (`dashboard.py:3504`).
- AI Research / Research Agent **display pre-generated transformation-thesis profiles** (`data/research_profiles/*.json`). Verified `MINDACORP` returns 5 real theses **without langgraph installed** → the display path does not require the LLM stack at runtime.
- **Delivered enhancement:** for an un-profiled symbol, `/research-agent/analyze` now returns `available:false` **plus a real technical snapshot** (score/price/setup/sector/RSI/ADX/trade levels) from the platform's own scorer, and the page renders it + a link to the working Stock Workspace. **No fabricated thesis** — unfetchable symbols still get an honest empty state.

## IPO

⚠️ **P2.** React `/api/ipo` serves `demo_data.get_ipo()` (a static "illustrative board", honest `note` present) **directly, bypassing `_live_or`**. Streamlit uses the **live** `ipo.get_ipo_data()` (ipowatch fetch, 60-min cache) — verified currently returning 12 mainboard / 10 SME / 25 recent **current** IPOs (e.g., "Skyways Air Services", 24–27 Aug). React data is frozen relative to Streamlit. Not a fabrication; is a staleness/parity gap.

## Intel

⚠️ **P1 (blocker) + P2.** Streamlit `tab_market_intel.py` has **3 subtabs**: `Sector Rotation`, `PEAD + Momentum`, `Re-entry`. React `Intel.jsx` implements **only Sector Rotation**.
- **PEAD + Momentum — MISSING in React.** (`pead_screener.get_pead_summary()`)
- **Re-entry — MISSING in React.** (`reentry_signals.get_reentry_candidates()`)
- Sector data itself is served from a **static demo seed** (`as_of 2026-08-16`), not the live engine (P2). The live sector engine is disk-cached (`sector_cache.json`, fresh) and shares the frontend's shape, so live wiring is cheap; the two missing subtabs are backed by **>90-second live scans** (in-memory cache only) and require a **background pre-compute cache** to serve — same pattern Streamlit uses.

## Radar / Multibagger

`/radar` route present; Radar/Research-Agent display pre-generated profiles with evidence gating (missing data ⇒ UNKNOWN/INSUFFICIENT, never treated as positive) — consistent with the anti-fabrication design. (Spot-checked; no fabrication observed.)

## Alerts / System Health

Both `source: live`. System Health reports service/db/disk/cron checks and honestly flags fallback with `· fallback` when `source==demo`. ✅

## Browser / Network Errors

Production build clean (no compile errors). Endpoint-level testing showed no 5xx from live endpoints; `/api/paper` 404 is a **non-issue** (correct path is `/api/paper-trading`, which the frontend uses). (Full headless-browser console/network sweep not run in this environment — see Remaining Issues.)

## Demo / Mock Audit

✅ **No silent demo leakage** for `_live_or` endpoints. `demo_data` stamps `source:"demo"` and the frontend surfaces it (`DemoWatermark.jsx`; Overview/Alerts/Screener/SystemHealth check `source==="demo"`). **No hardcoded financial literals** (nifty/vix/prices) found in the frontend — all values come from the API. The only non-`_live_or` paths are IPO/Intel (documented above): IPO carries an honest note; Intel shows only an `as_of` date (weakest label).

## Backend Regression

- Initial full suite: **603 passed, 2 skipped, 30 FAILED**.
- **All 30 failures = the research-GENERATION system** (`multibagger_research_agent`, `research_agent`, `langchain_nim`, `disclosure_evidence`, `research_evidence_layer`) failing on `ModuleNotFoundError: langgraph`.
- **Proven NOT required by the dashboard** (React AI Research displayed real theses with the deps absent — profiles are pre-generated JSON).
- **Resolved:** installed `langchain-core`, `langgraph`, `langchain-openai`, `pypdf` in the swing venv ⇒ all 30 now pass (verified). These deps are needed only for **offline research generation**, not for either dashboard's runtime.

## Fixes applied (this session)

1. Stock-workspace search returns real data for ANY fetchable/stored symbol; honest "no data" otherwise. (verified)
2. AI Research returns a real technical snapshot for un-profiled symbols; no fabricated thesis. (verified)
3. Installed offline research-gen deps ⇒ full backend regression now green. (verified)

## Remaining Issues (prioritized)

| ID | Sev | Area | Issue | Fix |
|----|-----|------|-------|-----|
| I-1 | **P1** ✅ RESOLVED | Intel | `PEAD + Momentum` and `Re-entry` subtabs absent in React | **DONE.** Background pre-compute writes `.intel_cache.json` (`get_pead_summary()` + `get_reentry_candidates()`); `get_intel_live()` reads it, refreshes when stale; 3 React subtabs added. Verified live. |
| I-2 | P2 ✅ RESOLVED | IPO | React serves static illustrative IPO seed, not live ipowatch | **DONE.** `get_ipo_live()` (long-TTL `.ipo_cache.json` over `ipo.get_ipo_data()`), live→`IPO.jsx` shape transform, wired `/ipo` via `_live_or`. Verified live (13/10/25). |
| I-3 | P2 ✅ RESOLVED | Intel | Sector data is a static seed, not the live disk-cached engine | **DONE.** `get_intel_live()` reads live `sector_cache.json` (robust vs mid-refresh) with money-flow derived from live trends; served via `_live_or`. Verified (22 sectors). |
| I-4 | P3 | QA | Headless-browser console/network sweep not executed here | Run Playwright pass across all routes for JS/console/network assertions. |

## Release Decision

**First pass: READY WITH WARNINGS. Post-fix: ✅ READY.** The **core trading product is release-grade**: real-data parity with Streamlit and the authoritative engines (screener/universe, stock/entry, portfolio, paper, market, alerts, system, radar), the delivered search-any-stock + AI-research fixes, honest anti-fabrication behavior, no silent demo leakage, no hardcoded financials, and a now-green backend regression.

The **strict release rule** ("do not declare READY if an Intel subtab is missing / IPO is stale") held the first pass from unqualified READY. **All three gaps (I-1 P1, I-2 P2, I-3 P2) are now implemented and re-verified live** (see "Post-Fix Resolution" at top), so the strict rule is satisfied. **The git merge remains intentionally NOT executed** — the user set an explicit gate ("wait for me if not 200% confident" / final merge only on explicit go-ahead). Awaiting the user's authorization to merge.

## Final Numbers

```
STREAMLIT TOP-LEVEL FEATURES: 17
REACT ROUTES:                 18 (17 parity + /stock/:symbol)
MATCHED (top level):          17
MISSING (subtab level):       0  (Intel PEAD+Momentum + Re-entry ADDED — was 2)
OUTDATED (data source):       0  (IPO + Intel sectors now live via _live_or — was 2)
BROKEN:                       0

REAL STOCKS TESTED (bridge):  WSTCSTPAPR, YESBANK, IRCTC, TATAMOTORS, FAKESYM123, MINDACORP (+ screener 68)
DATA FIELDS COMPARED (deep):  9/9 exact match on WSTCSTPAPR passthrough
DATA MISMATCHES:              0

P0: 0   P1: 0 (was 1)   P2: 0 (was 2)   P3: 1

CONSOLE ERRORS:   not swept (no headless browser here); vite build clean
NETWORK ERRORS:   0 from live endpoints tested

DEMO DATA LEAK (silent):      NO
HARDCODED FINANCIAL DATA:     NO
FULL BACKEND REGRESSION:      PASS (after installing offline research-gen deps)
STREAMLIT/REACT PARITY:       PASS (core + Intel subtabs + IPO freshness)
REAL DATA:                    PASS

FINAL PRODUCT: READY  (I-1/I-2/I-3 resolved; git merge gated on explicit user go-ahead)
```
