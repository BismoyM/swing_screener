# Outcome / Forward-Validation Engine — Implementation Report

**Branch:** `feature/multibagger-outcome-engine` (not merged, not committed)
**Status:** Implementation + tests + schema verification complete. **STOP point reached.**
**Scope:** Step 3 of the approved 4-step sequence. Kronos display integration (Step 4) **not** started.

---

## 1. Purpose

Move the project from *"can the agent research better?"* to *"do the recommendations
actually perform better?"* — by recording an **immutable snapshot** of each
recommendation at time *T* and measuring **forward outcomes** across fixed horizons,
compared against a market-cap-matched control and the Nifty / Midcap benchmarks.

This is a **measurement system, kept structurally separate from the strategy.**

### Hard guarantees (telemetry only)

- Reads existing scores (`multibagger_radar_score`, ResearchProfile TS answers) and
  stores them **verbatim**. It never computes or modifies any trading score.
- Snapshots are taken **after** scoring, so nothing here can feed back into
  Discovery / Conviction V2 / TS / VIVEK / portfolio sizing.
- **Kronos state is metadata only** — recorded, never used to alter conviction.
- No stored outcome is ever used to auto-optimise any model.
- Its own standalone SQLite DB (`data/outcomes/outcome_store.db`) — **not** the
  paper-trading DB, **not** any scoring store. (`*.db` is gitignored.)

---

## 2. Deliverables

| File | Role |
|---|---|
| `outcome_store.py` | Persistence: 3 tables, immutable snapshots (insert-only), upsert-able outcomes, benchmark cache, CRUD. Plus fill-once `attach_research`. |
| `outcome_tracker.py` | Engine: `snapshot_today` / `snapshot_control` / `attach_research` / `update_outcomes` / `update_benchmarks` + pure helpers. Injectable providers. |
| `outcome_report.py` | **Read-only** analysis: cohort stats, control/benchmark comparison, Kronos segmentation, text report. |
| `tests/test_outcome_engine.py` | 17 network-free tests (all providers mocked). |
| `OUTCOME_ENGINE_IMPLEMENTATION_REPORT.md` | This document. |

The scoring models were **not** touched.

---

## 3. Schema (`data/outcomes/outcome_store.db`)

**`snapshots`** — immutable observations (INSERT-ONLY; `UNIQUE(snapshot_date, symbol, cohort)`;
no `update_snapshot` API exists):

```
snapshot_id, snapshot_date, symbol, cohort, rank, conviction_score, ts_score,
ts_unknown_count, discovery_status, research_profile_json, kronos_state,
kronos_score, market_cap_cr, market_cap_bucket, sector, entry_price,
entry_price_source, meta_json, created_at
```

**`outcomes`** — recomputable derived telemetry (`UNIQUE(snapshot_id, horizon_days)`,
upsert as prices arrive):

```
outcome_id, snapshot_id, horizon_days, target_date, as_of_date, future_price,
future_price_source, return_pct, max_drawdown_pct,
hit_30, hit_40, hit_50, hit_100, hit_200, hit_300, status, computed_at
```

> `hit_40` was added in the outcome-ladder update. `init_db()` runs an **idempotent
> additive migration** (`_migrate`) that `ALTER TABLE`s any missing `hit_*` column
> onto an existing `outcomes` table — recomputable telemetry only, never touching an
> immutable snapshot. Raw `return_pct` is preserved untouched, so all report metrics
> (distribution + cumulative rates) are re-derived from it on historical rows.

**`benchmark_prices`** — index close cache (`PRIMARY KEY(index_name, price_date)`).

> **Immutability model:** snapshots are recommendations frozen at *T* and never
> change. Outcomes are derived from prices that accrue over time, so they *are*
> recomputable — that split is deliberate.

---

## 4. Cohorts, control & metrics

- **Cohorts snapshotted:** `radar_top10` (Radar Top-10 / Conviction V2, with optional
  ResearchProfile/TS telemetry attached) and `control` (market-cap-matched basket).
- **Market-cap buckets (₹cr, configurable):** `large ≥ 20000`, `mid 5000–20000`,
  `small < 5000`, `unknown` (no cap).
- **Forward horizons:** 30 / 90 / 180 / 365 / 730 days.
- **Cumulative return thresholds (≥):** +30 / **+40** / +50 / +100 / +200 / +300 %.
- **Benchmarks:** Nifty (`^NSEI`) and Midcap (`^NSEMDCP50`), compared over each
  snapshot's *own* window (apples-to-apples), then averaged.
- **Report answers:** Top-5 / Top-10 "2x" (≥+100%) rate, cumulative ≥30/40/50/100/200/300%
  rates, the full mutually-exclusive **outcome-ladder distribution**, median / average /
  worst / best return, average & worst max-drawdown; α vs control, α vs Nifty, α vs Midcap;
  per-rung cumulative **hit-rate edge** (pp) vs control/Nifty/Midcap; Kronos-confirmed vs
  non-confirmed segmentation.

### Forward-return distribution ladder — success ≠ only 2x

The engine judges a pick by **where its forward return lands**, not solely on the
+100% (2x) bucket. A +30–50% forward return is already a *meaningful win*; the
2x+/3x+ buckets are preserved as the **exceptional** outcome, not the minimum bar.

| Forward return | Band (`classify_distribution_bucket`) | Label |
|---|---|---|
| < 0% | `loss` | ❌ Loss |
| 0–20% | `flat` | ⚪ Weak / no meaningful win |
| 20–30% | `positive` | 🟡 Positive |
| 30–40% | `good_win` | 🟢 Good win |
| 40–50% | `strong_win` | 🟢 Strong win |
| 50–100% | `major_winner` | 🔥 Major winner |
| 100–200% | `multibagger` | 💎 Multibagger / 2×+ |
| 200–300% | `three_x` | 🚀 3×+ |
| 300%+ | `exceptional` | 🚀🚀 Exceptional |

Bands are `[low, high)` (low inclusive, high exclusive) and **partition** the cohort.
`MEANINGFUL_WIN_MIN_PCT = 30` is the primary success bar; `MULTIBAGGER_MIN_PCT = 100`
is preserved as the exceptional bar.

- **`cohort_stats`** now returns `meaningful_win_rate` (≥30%), `multibagger_rate` (≥100%),
  `rate_40`, a `cumulative` map `{threshold: rate}`, and a `distribution` histogram
  (per-band `n` / `pct` / `label`). Cumulative rates are derived from raw `return_pct`
  so they are correct on every stored row.
- **`benchmark_ladder`** produces the same cumulative + distribution for Nifty/Midcap
  over each cohort window, so the index can be laddered on the exact measured horizons.
- **`compare`** adds `hit_edge_vs_control` / `hit_edge_vs_nifty` / `hit_edge_vs_midcap`
  — the per-rung cumulative hit-rate edge in percentage points (Radar − other).
- **`format_ladder_report`** renders the distribution histogram (Radar vs Control) plus
  the cumulative hit-rate ladder with edges vs control/Nifty/Midcap.

> **Measurement only.** This is a pure reporting/labelling layer. It computes no score
> and never feeds back into Discovery / Conviction V2 / TS / Portfolio Filter / VIVEK /
> OUR / Kronos. Existing frozen cohorts and raw outcomes are preserved; the new metrics
> apply to reporting over both historical and future data.

### `ts_score` clarification
The research agent deliberately emits **no numeric TS score** (only YES/NO/UNKNOWN
per question). `ts_score` stored here is a pure **telemetry derivation** = count of
YES answers (0–5), with `ts_unknown_count` alongside. It is **not** a strategy score
and is never fed back.

### ResearchProfile enrichment (fill-once, immutability-preserving)
The ResearchProfile / TS1–TS5 state is part of the recommendation context at time *T*.
It can be captured atomically in `snapshot_today` (pass a `research_provider`) **or**
attached to already-frozen snapshots via `outcome_tracker.attach_research` →
`outcome_store.attach_research`. The latter is **fill-once**:

- writes **only** the three research columns (`research_profile_json`, `ts_score`,
  `ts_unknown_count`) and **only when they are empty** (no overwrite unless an explicit
  `overwrite=True` is passed);
- **never** touches the frozen recommendation fields (date, symbol, conviction, entry
  price, cap, sector, Kronos);
- runs the research **point-in-time-capped to the snapshot's own recommendation date**,
  so it reflects the qualitative state that produced the score even if attached slightly
  later;
- one failing symbol never aborts the batch.

This preserves the immutability guarantee (a recorded value never changes) while letting
the explanatory research state be recorded on the recommendation date — so we can later
ask *"which TS patterns preceded the 2×/3× winners?"*

---

## 5. Outcome status lifecycle

Each `(snapshot, horizon)` gets exactly one status:

| Status | Meaning | Counts toward rates? |
|---|---|---|
| `pending` | Horizon not yet elapsed (`target_date > as_of`). An **interim** return may be stored (informational), but **no threshold hits** are set. | No |
| `complete` | Window elapsed and priced within `COMPLETE_TOLERANCE_DAYS` (7d) of the target. | **Yes** |
| `partial` | Window elapsed and priced, but the nearest candle is materially before the target (e.g. delisting / data gap). Return is computed from the last available price. | Opt-in |
| `missing_data` | Window elapsed but no usable price on/before the target (no data). | No |

Only `complete` outcomes count toward rates by default; `pending` and `missing_data`
are always excluded, so an in-progress window can never leak into a hit-rate denominator.

---

## 6. Testability — injectable providers

All network / scoring access is behind providers so the engine is 100% unit-testable
offline. Defaults lazily import the real services:

| Provider | Default | Used by |
|---|---|---|
| `radar_provider(top_n)` | `services.multibagger_service.get_radar_candidates` | `snapshot_today` |
| `price_provider(symbol, days)` | `market_data.get_candles_with_source` → `(df, source)` | all |
| `research_provider(symbol)` | `None` (opt-in; expensive) | `snapshot_today` |
| `kronos_provider(symbol, df)` | `{'state':'unavailable','score':None}` (metadata only) | `snapshot_today` |

---

## 7. How to run

```python
import outcome_tracker as tr, outcome_report as rep

# 1. Snapshot today's Top-10 (immutable, post-scoring):
tr.snapshot_today(top_n=10)

# 2. (Optional) record a market-cap-matched control basket:
tr.snapshot_control(basket=[{"symbol": "X", "market_cap_cr": 24000, "sector": "EMS"}, ...])

# 3. Later (and repeatedly), as prices accrue:
tr.update_benchmarks()   # cache Nifty / Midcap closes
tr.update_outcomes()     # recompute returns / thresholds / status

# 4. Read the analysis (never writes):
print(rep.format_report())
```

Steps 1–2 are done **once per snapshot date**; steps 3–4 are safe to re-run daily
(idempotent — verified by test).

---

## 8. Edge cases handled (mapped to tests)

| Edge case (from spec) | Test |
|---|---|
| Threshold classification (+30/50/100/200/300) | `test_pct_return_and_thresholds`, `test_threshold_classification_via_update` |
| Benchmark calculation (Nifty / Midcap) | `test_benchmark_calculation`, `test_benchmark_window_return_helper` |
| Market-cap control (bucket + cohort) | `test_control_basket_snapshot_and_bucketing`, `test_classify_bucket_boundaries` |
| Missing future data | `test_pending_and_missing_and_partial` (`missing_data`) |
| Partially-completed windows | `test_pending_and_missing_and_partial` (`pending`/`partial`), `test_pending_window_has_no_threshold_hits` |
| Snapshot immutability | `test_snapshot_is_immutable`, `test_outcome_is_upsertable` |
| Kronos metadata isolation | `test_kronos_is_metadata_only`, `test_kronos_segmentation_report` |
| Report math | `test_cohort_stats_math`, `test_max_drawdown` |
| Idempotent re-runs | `test_update_outcomes_is_idempotent` |

---

## 9. Verification results

- **New suite:** `tests/test_outcome_engine.py` → **17 passed.**
- **Full regression:** `python3 -m pytest tests/ -q` → **585 passed, 2 skipped**
  (= prior baseline 568 + 17 new; **zero breakage**).
- **Schema:** `init_db()` creates `snapshots`, `outcomes`, `benchmark_prices` with the
  expected columns, UNIQUE constraints, and indexes (verified by inspection).

### Illustrative report output (synthetic data)
```
   H   n  top5_2x  top10_2x   +30%   +50%  +100%  +200%  +300%  median     avg   αctrl  αnifty
  30   3     0.0%      0.0%   0.0%   0.0%   0.0%   0.0%   0.0%   +0.0%   +1.0%   +0.3%   +0.4%
 365   3     0.0%      0.0%  33.3%  33.3%   0.0%   0.0%   0.0%   +0.0%  +12.4%   +3.9%   +5.1%
 730   3    33.3%     33.3%  33.3%  33.3%  33.3%   0.0%   0.0%   +0.0%  +24.8%   +7.8%  +10.2%
  Kronos segmentation (metadata only — never used in scoring):
    h= 365 confirmed    n=  1 avg= +56.8% 2x_rate=  0.0%
    h= 365 unavailable  n=  2 avg=  -9.8% 2x_rate=  0.0%
```

---

## 10. Live baseline captured (2026-08-16)

The first live snapshot has been taken — the experiment is now running:

- **`radar_top10`:** 10 immutable recommendations (Conviction/radar score, cap bucket,
  sector, entry price + source, Kronos=`unavailable` metadata).
- **`control`:** 58 non-selected same-universe candidates, cap-bucketed
  (large 24 / mid 27 / small 5 / unknown 2), 56/58 priced — a size-matched control that
  answers *"did the Top-10 beat comparable stocks the system did **not** select?"*
- **Benchmarks:** Nifty + Midcap closes cached.
- **Outcomes:** 340 rows (68 × 5 horizons), all `pending` on day 0 (correct).
- **ResearchProfile / TS1–TS5 attached to all 10** (fill-once, PIT-capped to 2026-08-16):
  YES-count spread `{0:3, 1:1, 2:3, 3:1, 4:1, 5:1}` — e.g. THYROCARE 5/5, BHARTIARTL 4/5;
  cyclicals (CHENNPETRO/GPPL/MANALIPETC) correctly stay 0/5 UNKNOWN (safety: no fabrication).

**Next maturity:** first 30D window ≈ **2026-09-15**. Re-run `update_outcomes()` +
`update_benchmarks()` then (and periodically) to fill windows.

---

## 11. Known limitations / data-availability notes

- **Forward outcomes start mostly `pending`.** Today's recommendations are current-
  dated, so 30D+ windows have not elapsed. Real telemetry accrues over time; the engine
  handles this gracefully (interim returns stored, excluded from rates). A live snapshot
  is optional/demonstrative right now.
- **Control basket population is a data task.** The engine provides the *mechanism*
  (`cohort='control'` + size buckets). Building a genuinely size-matched basket requires
  a cap-classified universe with prices, supplied by the caller.
- **Kronos weights are not wired**, so state defaults to `unavailable`. When a real
  Kronos provider is passed, the segmentation report will populate — still metadata only.
- **Price provenance** is preserved (`entry_price_source` / `future_price_source`) via
  `get_candles_with_source` (angel / ohlcv_cache / marketstack / yfinance / none).

---

## 12. What this explicitly does NOT do

- Does **not** modify Discovery Funnel, Conviction V2, TS, VIVEK, Kronos, or Portfolio
  Filter.
- Does **not** auto-optimise anything from stored outcomes.
- Does **not** start Kronos display integration (Step 4).
- Does **not** commit or merge. All changes are uncommitted on the feature branch,
  awaiting explicit direction.

---

## 13. Next steps (await user direction)

1. (Optional) take a first live `snapshot_today()` to begin the forward clock, and
   populate a size-matched control basket.
2. Schedule `update_benchmarks()` + `update_outcomes()` to run periodically as prices
   accrue.
3. On explicit request: proceed to **Step 4 — Kronos display-only** (record a real
   Kronos state via `kronos_provider`, still metadata only), and/or commit.
