# Multibagger Discovery V2 — Implementation & Validation Report

**Branch:** `feature/multibagger-selection-fix` (uncommitted)
**Date:** 2026-08-17
**Scope:** Fix the two confirmed issues from the ChatGPT-mismatch diagnostic —
**(1)** the cyclicality production bug and **(2)** the too-narrow Discovery Funnel —
plus restore Angel authentication and add a data-health check.

> **Frozen / untouched:** Conviction V2, TS scoring, Portfolio Filter, VIVEK, OUR,
> Kronos, Outcome Engine. No reference stock is hard-coded anywhere. No commit made.

---

## 1. Executive summary

| Issue | Status | Evidence |
|---|---|---|
| Angel auth expired | **RESTORED → HEALTHY** | fresh TOTP login; RELIANCE 6 candles, LTP live |
| Cyclicality bug (financial theme → STRUCTURAL) | **FIXED** | 4 regression tests + real-data proof (CHENNPETRO, MANINDS, THYROCARE demote) |
| Discovery Funnel too narrow | **REDESIGNED (multi-path)** | 20-stock diagnostic: **1/20 → 9/20** reach Conviction V2 |
| Data-health check | **ADDED** | `data_health()` → `ANGEL = HEALTHY / EXPIRED / UNAVAILABLE` |

**Full regression: 697 passed, 2 skipped, 0 failures.**

The diagnostic's central claim is confirmed and now corrected: the system was
**not incapable** of finding the benchmark names — a single cheap-score triage was
discarding high-growth structural mid-caps *before* deep research. Multi-path
discovery removes that upstream false-negative bottleneck while the frozen
downstream scorers still decide the final shortlist.

---

## 2. Fix 1 — Angel authentication + data-health check

**Auth:** the stored JWT was stale. Forced a fresh TOTP re-login
(`_invalidate_token()` → `_connect()`) → **SUCCESS** (RELIANCE last close ₹1320 @
2026-08-16, live LTP fetched). Angel is now **HEALTHY**.

**New health API (`market_data.py`):**
- `_AngelDataProvider.health(probe=True)` — self-healing: probes `get_ltp("RELIANCE")`;
  if the token self-invalidated it performs one fresh `_connect()` and re-probes, so a
  recoverable expiry reports **HEALTHY**, an unrecoverable one **EXPIRED**, and missing
  credentials / SmartApi **UNAVAILABLE**.
- `angel_health(probe=True)`, `data_health(probe=True)` →
  `{angel, price_source, price_stale, checked_at}`, `MarketDataProvider.health()`, and a
  line in the CLI `status` command.
- Constants `ANGEL_HEALTHY` / `ANGEL_EXPIRED` / `ANGEL_UNAVAILABLE`.

Stale/unavailable data is now surfaced explicitly rather than silently treated as fresh.
Tests: `tests/test_data_health.py` (7 network-free tests, monkeypatched state machine).

---

## 3. Fix 2 — Cyclicality production bug

### Root cause
`finalize_profile` sets `primary_theme = financial_signals[0].label`
("Revenue Acceleration") whenever there are no *sector* signals — so **every** scored
name had a truthy `primary_theme`. The old `classify_cyclicality` inferred
`STRUCTURAL` from that truthiness, so it returned **STRUCTURAL for everything** and the
cyclical-demotion gate was dead code. That let financial-only TS4/5 spikes
(e.g. **CHENNPETRO**) into the Multibagger shortlist.

### Fix (`research/transformation_engine.py`)
`classify_cyclicality` now keys on *genuine evidence*, never on theme truthiness:

| Evidence | Result |
|---|---|
| a real `SECTOR_CLASSIFIED` structural signal | **STRUCTURAL** |
| explicit cyclical sector/industry (Metals, Oil-Gas, refinery, steel, cement, sugar…) | **CYCLICAL** |
| financial acceleration **only** (no structural, no cyclical evidence) | **UNKNOWN** |

### Coupled section rule (`research/radar_scorer.py`)
Changed `structural = cyclicality != CYCLICAL` → `structural = cyclicality == STRUCTURAL`,
so **both** CYCLICAL *and* UNKNOWN (financial-only) high-TS names demote from Shortlist →
Watchlist. Changing the classifier alone was insufficient — UNKNOWN would still have
slipped through.

### Proof on real profiles
- **CHENNPETRO** (financial-only refinery spike) → CYCLICAL → **Watchlist** (was leaking to Shortlist).
- **MANINDS** → CYCLICAL → **Watchlist**.
- **THYROCARE** → UNKNOWN (financial-only) → **Watchlist**.
- **NETWEB / SYRMA / APOLLO / WABAG / PRECWIRE** → STRUCTURAL → eligible for Shortlist.

Regression tests (`tests/test_multibagger_selection_v2.py`): financial-only-spike,
genuine-structural, genuine-cyclical, missing/unknown-theme. **TS scoring unchanged.**

---

## 4. Fix 3 — Discovery Funnel redesign (multi-path)

### Before
A single cheap-score triage (`rev·.30 + earn·.25 + size·.20 + valuation·.15 +
roce·.10`) ranked the whole universe and kept the top slice. It is structurally biased
toward **low-PE small-caps**, so premium high-growth structural mid-caps ranked below
the cutoff and never reached deep research.

### After — union of five archetype paths (`discovery_funnel.py`)
The same Gates 2–5 run first; every survivor is then scored on **each archetype it
qualifies for**, and discovery returns the **deduplicated UNION** with provenance:

| Path | Intent | Guard (qualify) | Score weights |
|---|---|---|---|
| **VALUE** | cheap / re-rating | `0<PE≤40`, ROCE≥12/None, not shrinking | cheap·.45 + quality·.30 + rev·.15 + size·.10 |
| **GROWTH** | earnings inflection | profitable, qpv≥20 **or** qsv≥20 (PE/size-tolerant) | earn·.45 + rev·.35 + quality·.20 |
| **STRUCTURAL** | transformation | has-growth **and** (structural-theme **or** ROCE≥20) | quality·.30 + rev·.25 + earn·.20 + theme·.25 |
| **THEMATIC** | capacity expansion | structural-theme **and** qsv≥10 | theme·.40 + rev·.35 + earn·.25 |
| **TURNAROUND** | profit inflection | profitable, qpv≥50, base guarded | earn·.55 + quality·.25 + rev·.20 |

- **PE- and size-tolerance** on GROWTH/STRUCTURAL/THEMATIC/TURNAROUND (within the frozen
  size gate) is exactly what lets premium structural names survive.
- Each path takes its **own top-80** — no single ranking dominates.
- `discovered_by` records every path that surfaced a name; `priority_score = best-path
  score + 4·(n_paths−1)` gives a small multi-path robustness lift (ordering only — **not**
  a conviction score).
- `MultiPathTelemetry` records gate losses, per-path qualified/selected, overlap
  histogram, union size, elapsed. Persisted to `discovery_queue.json` in the shape the
  pipeline already reads (Stage 2 consumes it unchanged). New CLI: `--multipath [--per-path N]`.

### Candidate counts (full ~1,132-name universe)

| Metric | Before (cheap-score) | After (multi-path) |
|---|---|---|
| Queue / union size | 113 | **205** |
| Gated-pass survivors | — | 702 |
| Gate losses | — | size 142 · no-signal 196 · cyclical 12 · valuation 22 · no-path 58 |
| Per-path qualified | — | VALUE 324 · GROWTH 604 · STRUCTURAL 316 · THEMATIC 171 · TURNAROUND 302 |
| Per-path selected | — | 80 each |
| Overlap (paths → names) | — | 5→1 · 4→25 · 3→28 · 2→60 · 1→91 |

The union stays **broad but manageable** (205, under the 250 cap), not an unrestricted
universe.

---

## 5. 20-stock diagnostic — before vs after

> Benchmark only. The list is **not** hard-coded anywhere; it is used purely to measure
> upstream false-negative reduction.

**Reaching Conviction V2 (i.e., surviving discovery into deep research):
`1/20 → 9/20`.** Before, only MANINDS (rank 23) was in the cheap-score queue.

| Stock | Before | After (discovery) | `discovered_by` | Stage-2 section (new logic) |
|---|---|---|---|---|
| NETWEB | ✗ | **IN UNION** | GROWTH·STRUCTURAL·THEMATIC·TURNAROUND | **SHORTLIST** (STRUCTURAL) |
| SYRMA | ✗ | **IN UNION** | GROWTH·STRUCTURAL·THEMATIC·TURNAROUND | **SHORTLIST** (STRUCTURAL) |
| PRECWIRE | ✗ | **IN UNION** | GROWTH·STRUCTURAL·THEMATIC·TURNAROUND | **SHORTLIST** (STRUCTURAL) |
| APOLLO (micro) | ✗ | **IN UNION** | STRUCTURAL·THEMATIC | **SHORTLIST** (STRUCTURAL) |
| WABAG | ✗ | **IN UNION** | STRUCTURAL·THEMATIC | **SHORTLIST** (STRUCTURAL) |
| APARINDS | ✗ | **IN UNION** | GROWTH·STRUCTURAL·THEMATIC·TURNAROUND | Watchlist (early-TS) |
| VOLTAMP (GE T&D proxy) | ✗ | **IN UNION** | STRUCTURAL | Watchlist (early-TS) |
| MANINDS | rank 23 | **IN UNION** | GROWTH·TURNAROUND | Watchlist (**CYCLICAL — demoted**) |
| THYROCARE | ✗ | **IN UNION** | STRUCTURAL·THEMATIC | Watchlist (**UNKNOWN/financial — demoted**) |
| MTARTECH | ✗ | ✗ | — | **universe-gap** (not in base tradeable universe) |
| DATAPATTNS | ✗ | ✗ | qualifies STRUCTURAL/THEMATIC | path-rank (weak qtr, qpv −13%) |
| CYIENTDLM | ✗ | ✗ | qualifies GROWTH/TURNAROUND | path-rank (low ROCE 10) |
| ASTRAMICRO | ✗ | ✗ | — | **no-path** (negative qtr: qsv −12 / qpv −24) |
| SOLARINDS | ✗ | ✗ | — | **GATE size** (₹1.81L Cr > 75k) |
| WAAREEENER | ✗ | ✗ | — | **GATE size** (₹77.4k Cr > 75k) |
| POWERINDIA (Hitachi) | ✗ | ✗ | — | **GATE size** (₹1.58L Cr > 75k) |
| CGPOWER | ✗ | ✗ | — | **GATE size** (₹1.41L Cr > 75k) |
| LAURUSLABS | ✗ | ✗ | — | **GATE size** (₹97.1k Cr > 75k) |
| DIXON | ✗ | ✗ | — | **GATE size** (₹86.3k Cr > 75k) |
| E2E | ✗ | ✗ | — | **GATE valuation** (PE 442 > 200) |

**Stage-2 outcome on the 9 surfaced (real run, new cyclicality logic):
5 SHORTLIST + 4 WATCHLIST.**

---

## 6. False-negative reduction & remaining exclusions

**Upstream false negatives removed: 8** (the 9 surfaced minus MANINDS, which was already
in the old queue). Discovery reach improved **9×** (1 → 9 of the benchmark).

Remaining 11 exclusions, classified:

- **Correct behavior (8):**
  - 6 **size-gate** (mega/large-caps > ₹75k Cr — outside the asymmetric-multibagger band): SOLARINDS, WAAREEENER, POWERINDIA, CGPOWER, LAURUSLABS, DIXON.
  - 1 **valuation-gate** (PE 442 > 200): E2E.
  - 1 **no-path** (negative current quarter): ASTRAMICRO.
- **Data gap (1):** **MTARTECH** — a genuine liquid ₹21.7k Cr defence name absent from the
  base tradeable universe (`universe.get_universe()`), so discovery never sees it. This is a
  **universe-source coverage gap**, not a funnel defect; fix by refreshing the universe list
  (out of scope for this change — flagged, not hacked).
- **Borderline path-rank (2):** DATAPATTNS (profit −13% this quarter) and CYIENTDLM
  (ROCE 10) qualify archetypes but rank just below the per-path top-80. Raising `--per-path`
  would admit them at the cost of a larger union; left at the manageable default.

---

## 7. Is the pipeline too strict or too loose?

- **Discovery** was **too strict** upstream (single cheap-score) — now corrected to
  broad-but-bounded multi-path (205 candidates).
- **Downstream (Conviction V2 / evidence gate / cyclicality)** is **appropriately strict**:
  it correctly keeps mega-caps out, demotes cyclical/financial-only spikes, and requires
  genuine structural evidence for the Shortlist. The 5 Shortlist / 4 Watchlist split on the
  surfaced names is sensible, not arbitrary.

No downstream loosening was needed or made.

---

## 8. Tests & regression

- **New:** `tests/test_discovery_multipath.py` (10 tests) — path qualification;
  structural-high-PE survives; growth-only & value-only single-path; financial-only ≠
  structural; union/dedup/provenance; multi-path priority lift & sort; cyclical-no-growth
  dropped; size/valuation gate telemetry. All **network-free** (synthetic snapshot rows).
- **New:** `tests/test_data_health.py` (7 tests) — Angel health state machine.
- **Updated:** `tests/test_multibagger_selection_v2.py` (+4 cyclicality tests, 1 assertion
  flipped to UNKNOWN), `tests/test_multibagger_pipeline.py` (helper).
- **Full suite: 697 passed, 2 skipped, 0 failures.**

---

## 9. What was NOT changed (safety)

Conviction V2 · TS scoring · Portfolio Filter · VIVEK · OUR · Kronos · Outcome Engine —
**unmodified**. The 20 reference names are **not** hard-coded anywhere. No thresholds were
tuned on any validation period. **No commit was made.**

### Operational note
Because the cyclicality gate is now live, a shortlist built from a *stale* queue of
financial-only names will correctly shrink until multi-path discovery repopulates it with
genuine-structural candidates (which carry the sector evidence that survives the gate) —
this is the intended coupling of Fix 2 and Fix 3, demonstrated above (5 new STRUCTURAL
Shortlist names).
