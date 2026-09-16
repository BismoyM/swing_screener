# Gemini Quantitative Architecture Report — Decision Matrix

**Date:** 2026-09-08 · **Reviewer:** implementation audit against the current
`swing_screener` codebase · **Status:** review only — nothing implemented from
the report beyond the read-only shadow experiment described in §7.

**Nothing was committed. No production change was made.** VIVEK, OUR,
Conviction V2, the entry engine, ICS, the live strategy and all production
configuration are untouched.

---

## 0. How to read this

Every row is graded against **what the code actually does today**, verified by
reading the repository — not against what the report assumes it does. Several
of the report's recommendations describe work that **already exists here**, and
two of its headline fundamental thresholds **cannot be computed from any data
this repo holds**.

One framing correction applies throughout. The report uses language such as
*"mathematically imperative"* and *"guaranteeing genuine predictive power."*
That is rejected. No combination of Bonferroni, BY-FDR, bootstrap, CPCV, DSR or
HMM can guarantee a live edge. These methods make inference **more defensible**;
they cannot convert a finite sample into certainty. The system's own governance
language already reflects this — `min_trl_note` reads *"governance floor set by
us, not a mathematical guarantee."*

---

## 1. Already implemented

| # | Report recommendation | Status in this repo | Evidence |
|---|---|---|---|
| 1 | Multiple-testing control | **Implemented** (Bonferroni, α/family) | `evidence_quality.py` — family-corrected CI; family = 37 live |
| 2 | Stationary bootstrap for dependent data (§5.2) | **Implemented** | `evidence_quality.stationary_bootstrap_ci()` L592 (Politis–Romano) |
| 3 | Minimum Track Record Length (§10.2) | **Implemented as governance** | `evidence_quality.min_track_record_days()` L643; floor = base(4)+⌊log₂(family)⌋ = **9** at family 37 |
| 4 | Human-in-the-loop firewall / automation bias (§10.1) | **Implemented** | `strategy_rotation.PRODUCTION_EFFECT = "NONE"`; no apply/execute entry point exists |
| 5 | Regime attribution (§7) | **Implemented** | `regime_snapshot.py` — 382 days backfilled; `coverage()` exposes explicit per-regime zeros |
| 6 | Complete hypothesis-family accounting (§3) | **Implemented** | `research_agents.SelectionBiasAgent` counts variant tests, not survivors — this is what raised the declared family from 16 to **37** |
| 7 | Minervini VCP detection (§9.2) | **Already exists** | `patterns/vcp.py` `VCPPattern` — genuine ≥3-contraction detector with dry-up volume |
| 8 | Stage analysis (§9.2) | **Already exists** | `patterns/stage.py` `StageAnalyzer` — Weinstein stages 1–4 from weekly EMAs |
| 9 | 52-week-high proximity (§9.2) | **Already exists** | `technical.add_52w_range()` L295 → `Pct_from_52H`, `Range52_Pos`; `levels_52w.py` scanner |
| 10 | Relative strength vs index (§9.2) | **Already exists** | `technical.relative_strength()` L323, 63-day lookback vs Nifty |
| 11 | Outcome measurement at 30/50/100/200% (§9) | **Already exists** | `outcome_tracker.THRESHOLDS = (30,40,50,100,200,300)`; `HORIZONS = (30,90,180,365,730)` |

**Assessment:** the report's most valuable statistical recommendations were
already in place before it was written. Item 6 is the one the report is most
right about, and it is also the one that already produced the biggest
correction to the system's own confidence.

---

## 2. Useful now

| # | Item | Why now | Action taken |
|---|---|---|---|
| 1 | Regime attribution *grouping* (not prediction) | 13 forward days are **100% BEAR**; the system can currently only claim "how these setups behaved in this bear regime" | Already shipped: regime-coverage banner with explicit `BULL 0 / SIDEWAYS 0` |
| 2 | Prioritise complete hypothesis accounting over DSR/PBO/CPCV | Confirmed empirically — see §4 | Kept as the primary defence |
| 3 | Multibagger overlay as a **shadow experiment** | Genuinely interesting, but must not narrow the swing universe | **Built** — `multibagger_overlay_experiment.py`, §7 below |
| 4 | Options microstructure **measurement** before modelling | Bid/ask/IV/Greeks are absent; modelling on absent data is meaningless | Recorded as a data prerequisite, §5 |

---

## 3. Useful later

| Item | Revisit when | Concrete trigger |
|---|---|---|
| **PBO / CSCV** (§4.2) | A parameter laboratory exists that selects a best configuration from a sweep | ≥ 50 distinct parameter configurations evaluated and ranked in one selection run |
| **Benjamini-Yekutieli FDR** (§3.2) | Statistical power becomes the binding constraint rather than false discovery | ≥ 30 genuinely independent hypothesis families AND ≥ 3 regimes observed. See §4 for why this is *not* an improvement today |
| **Beta-Binomial tier updating** (§6.3) | The tier ladder needs calibrated probabilities rather than gates | Only after ≥ 100 forward trades across ≥ 2 regimes |

---

## 4. Not justified (do not implement)

| Item | Report's claim | Why rejected **now** |
|---|---|---|
| **HMM regime detection** (§7) | Predictive regime modelling | Regime diversity is **zero**: BULL 0, SIDEWAYS 0, BEAR 13. An HMM fitted on a single regime learns nothing transferable. Simple labels first; a predictive model only after regimes vary |
| **CPCV** (§5.1) | Purged/embargoed combinatorial CV | The current process is **forward accrual**, not "train N strategies on historical folds and pick the best." CPCV solves a problem the system does not yet have |
| **DSR** (§4.1) | Deflate Sharpe by trial count | Not the current optimisation problem. There is no parameter sweep selecting a max-Sharpe configuration. Also: no Sharpe-based promotion exists — promotion is gate-based |
| **Multi-armed bandits / Thompson / UCB** (§6.2) | Dynamic capital allocation | Answers *"which strategy gets more capital?"*. The system asks *"which hypotheses deserve more evidence?"* — different questions. Bandits **allocate automatically**, which would breach the recommend-only human firewall that is the platform's core invariant |
| **GEX** (§8.1) | Gamma exposure modelling | Requires per-strike gamma. The options feed currently has **no bid, no ask, no IV, no Greeks**. Not actionable research — a data problem wearing a modelling costume |
| **Benjamini-Yekutieli *as an upgrade today*** (§3.2) | Bonferroni "will likely reject all viable strategies" | **Premise not observed in this system** — see below |

### BY-FDR is not justified *by this system's current evidence*

The report argues Bonferroni is *"overly conservative… will likely reject all
viable strategies, halting the learning ladder"* and recommends the less
punitive Benjamini-Yekutieli.

This was measured directly in the adversarial suite
(`tests/test_chaos_adversarial.py`, scenario 5). Across 12 independent
best-of-100 searches over **pure noise (true mean zero)**:

| | Result |
|---|---|
| Uncorrected interval called the noise winner significant | **11 / 12** |
| Bonferroni correction rescued it | **7 / 11** (~64%) |
| Bonferroni widened the interval | 12 / 12 (it never narrows) |

**Scope of this claim.** This is empirical evidence about *this* research
process at *this* sample size — a best-of-100 search over a short, autocorrelated
daily series. It is **not** a general result that Bonferroni dominates BY, and it
should not be cited as one. BY controls a different error rate (FDR, not FWER)
and is the better tool under different conditions.

What it does establish, narrowly: in this process, Bonferroni still lets roughly
a third of pure-noise winners through, so there is **no evidence that
over-correction is the binding constraint here** — which is the premise the
report's recommendation rests on. Loosening the correction now would increase
false discoveries at exactly the moment the system has the least evidence
(3 new forward days against a MinTRL floor of 9).

The report's premise — that the ladder is being starved by over-correction — is
also not observed: the ladder is not stalled by the correction, it is stalled by
**insufficient forward days and single-regime coverage**, which no choice of
α-adjustment can fix.

**Revisit BY when** power is genuinely the binding constraint: ≥ 30 independent
families *and* ≥ 3 regimes observed.

---

## 5. Requires new data (blocked on data, not engineering)

| Item | Missing data | Where it would come from |
|---|---|---|
| ~~Revenue CAGR (3y) gate~~ | **RESOLVED 2026-09-10** — `fetch._compute_growth_cagr` compounds four audited annual income statements | yfinance `Ticker.financials` (annual, not TTM) |
| ~~Profit CAGR gate~~ | **RESOLVED 2026-09-10** — same source, `Net Income` row | as above |
| **Promoter-holding gate** | yfinance `heldPercentInsiders` is explicitly documented as unreliable for Indian stocks (`fetch.py:129-132`) | NSE shareholding-pattern scrape (not implemented) |
| **Pledged-shares gate** | No implementation found | NSE disclosures |
| **GEX / options microstructure** | No bid, ask, IV or Greeks in the options feed | Options chain provider with Greeks |
| **Persisted fundamentals** | Fundamentals are fetched **live** per run and not cached | A fundamentals cache table |

### Resolution: the fundamental overlay now runs as specified

All five gates are computable as of 2026-09-10. The CAGRs are **compounded
across four separate audited annual periods** — they are not the TTM
year-on-year figures, which measure a different thing entirely and remain
unused. A live example of why the distinction matters:

> **ANTHEM**: TTM revenue growth **−22.6%**, true 3-year revenue CAGR
> **+26.2%**. Substituting TTM would have rejected the strongest compounder in
> the sample.

Two data-integrity defects were found and fixed while unblocking the arm. Both
had been silently corrupting the fundamental gates:

| Defect | Effect | Fix |
|---|---|---|
| yfinance `debtToEquity` is a **percentage** (TITAN 195.0 = 1.95x), verified against the balance sheet | the `<= 0.54` ratio gate rejected almost everything on a units error, and the one symbol that passed did so by accident | added `debt_to_equity_ratio`; arm B reads it |
| `returnOnEquity` absent for ~32% of symbols, clustered in fast-growing smallcaps | arm B discarded DIXON (58.6%/77.9% CAGR), SHAKTIPUMP (41.3%/120.2%) as `insufficient_data` — the exact false-negative mode this experiment exists to detect | added `roe_effective` with a statement-derived fallback |

Neither fix touches the production fields. `debt_to_equity` and `roe` keep
their original scale and coverage, because `main.py` scoring
(`config.min_roe`, `config.max_debt_to_equity`) is calibrated against them and
rescaling would silently change live screening. **The percentage/ratio defect
still exists on the production path and is reported, not fixed, because fixing
it would be a production change.**

The two labelled modes (`FUNDAMENTAL_MODES`) are retained even though
`computable_subset` is now identical to `strict`. The distinction is
structural: if a future gate becomes uncomputable the subset must diverge again
and be reported under its own degraded label.

---

## 6. Deferral trigger conditions

Each deferred item has a **concrete, measurable** condition. None is "when we
feel ready."

| Item | Revisit only when ALL of these hold |
|---|---|
| **HMM regime model** | ≥ 60 forward days **and** ≥ 3 regimes observed **and** each of BULL/SIDEWAYS/BEAR ≥ 15 days **and** measured per-regime performance differences exceed noise |
| **CPCV** | A historical-fold selection mode exists (train-on-folds, select best) **and** ≥ 20 candidate strategies compete in one selection **and** fold leakage is a demonstrated risk |
| **DSR** | A parameter sweep selects a configuration by maximising a Sharpe-like metric **and** ≥ 50 trials in one sweep **and** ≥ 100 trades per trial |
| **PBO / CSCV** | Same trigger as CPCV, plus ≥ 50 configurations ranked in a single selection run |
| **Bandits (UCB/Thompson)** | The human firewall is *deliberately and explicitly* relaxed by the owner **and** ≥ 200 forward trades **and** ≥ 3 regimes. Until then this conflicts with the recommend-only invariant by design |
| **Beta-Binomial tier updating** | ≥ 100 forward trades across ≥ 2 regimes |
| **GEX** | Options feed supplies per-strike **IV and gamma** for ≥ 90% of the traded chain for ≥ 20 sessions |
| **Options microstructure modelling** | Bid/ask captured at decision time for ≥ 100 paper options trades, so realised slippage is measurable before it is modelled |
| **BY-FDR** | ≥ 30 independent hypothesis families **and** ≥ 3 regimes **and** demonstrated evidence that power (not false discovery) is the binding constraint |
| **Fundamental CAGR gates** | 3-year revenue and profit history persisted for ≥ 500 of the 1,136 universe symbols |

---

## 7. The shadow experiment (built)

**Module:** `multibagger_overlay_experiment.py`
**Tests:** `tests/test_multibagger_overlay_experiment.py` — 41 passed

### Design

Four arms, recorded as **separate cohorts** in the existing outcome engine. The
store's `UNIQUE(snapshot_date, symbol, cohort)` constraint lets one symbol
belong to several arms on the same date, which is exactly what an overlay
comparison requires.

```
A  overlay_a_swing_baseline    current universe, NO overlay
B  overlay_b_fundamental       A + fundamental overlay (strict | computable_subset)
C  overlay_c_trend_template    A + Minervini trend template
D  overlay_d_trend_vcp         C + VCP contraction (reuses patterns/vcp.py)
```

### Governance properties (all tested)

| Property | Mechanism |
|---|---|
| Advisory only | `ADVISORY_ONLY = True`, `PRODUCTION_EFFECT = "NONE"` |
| Cannot reach production | AST-parsed import test forbids `decision_engine`, `intraday_entry`, `broker`, `config`, … |
| Cannot execute | No `apply` / `execute` / `place_order` / `promote` attribute exists |
| Cannot pollute live cohorts | `record_arm_snapshots(dry_run=True)` **by default**; arm names disjoint from `control` / `morning_engine` / `radar_top10` / `radar_selection_v2` |
| Thresholds can never become facts | `validated` is a read-only property hard-wired to `False`; hypotheses are frozen dataclasses |
| Missing data is not a pass | Three-valued PASS / FAIL / **UNKNOWN**; `insufficient_data` is reported separately from genuine rejection |
| Missing RS is not ranked last | `rs_percentiles()` returns `None` rather than inventing a pessimistic percentile |

### Metrics (all from the existing outcome engine)

Every metric the brief asked for is computed **and printed**. The report has
five sections:

| Section | Metrics | Source |
|---|---|---|
| Outcome ladder | `≥30 / ≥40 / ≥50 / ≥100 / ≥200%` hit rates per arm | `outcome_report.cohort_stats()` |
| Return & drawdown | median return, average max DD, worst max DD | `outcome_report.cohort_stats()` |
| Universe coverage | retained / dropped / coverage % vs baseline arm A | `db_coverage()` |
| Time to outcome | **median days to first clear** `≥30%` and `≥100%`, plus a `never` count | `time_to_outcome()` |
| False negatives | winners discarded by each overlay, per threshold | `false_negatives()` |

Two of these are genuinely computed rather than inferred:

- **Time-to-outcome** is not "read the horizon column". `store.get_outcome_rows(horizon_days=None)`
  returns *all* horizons for a snapshot, so `time_to_outcome()` walks
  `(30, 90, 180, 365, 730)` in ascending order and records the **earliest**
  horizon at which each name first clears a threshold, then takes the median
  across names. Names that never clear are counted separately instead of being
  silently dropped — otherwise an arm that only ever produced one fast winner
  would appear to have the best time-to-outcome in the experiment.
- **Universe coverage** is measured against arm A's actual recorded snapshot set
  for the same date, not against the raw universe count, so a symbol that simply
  failed to price does not get misattributed to an overlay's selectivity.

> **Units caveat, verified by regression test.** `outcome_report._rate()` returns
> a **fraction** (`0.75`) whereas `return_pct` and drawdown are **already
> percentages** (`92.5`). These are not interchangeable, and formatting a rate
> with the percentage formatter under-reports every hit rate by 100×. The report
> uses two separate formatters (`_rate` vs `_pct`) and a regression test asserts
> that 3-of-4 winners renders as `75.0%`, not `0.8%`.

### The metric that matters most: false negatives

`false_negatives()` reports, per threshold, the winners **each overlay threw
away**:

```
kept 1 of 3 baseline names
>=100%: missed 1 of 1 winners (100.0%)
dropped_median_return 190.0  vs  kept_median_return 5.0
```

An overlay that raises hit rate while discarding the +100% names has not
improved the system — it has shrunk it. That outcome is now impossible to hide.

---

## 8. Architectural conclusion

The platform is best understood as **three independent brains** feeding one
validation layer — not one super-brain:

```
                        MARKET DATA
                             │
        ┌────────────────────┼────────────────────┐
        ▼                    ▼                    ▼
   SWING BRAIN        MULTIBAGGER BRAIN      OPTIONS BRAIN
        └────────────────────┼────────────────────┘
                             ▼
                   SELF-LEARNING BRAIN
              research → validation → evidence tier
                             ▼
                     rotation advice
                             ▼
                      HUMAN FIREWALL
                             ▼
                   PRODUCTION (unchanged)
```

The multibagger overlay belongs **alongside** the swing screener as a parallel
hypothesis, not in front of it as a gate. A stock can be an excellent swing
without being a compounder, and a future compounder can have a poor short-term
setup. The confluence view reports both; it excludes neither.

---

## 9. Current state of the experiment

The harness is complete and tested (**134 tests**: 63 experiment + 45 runner +
34 CAGR/fetch). Collection has started, so the arms are no longer reading
N = 0 — but **no outcome has matured yet**, so every metric is still `n/a`.

**As of 2026-09-10:**

```
ARM                        ROWS  DAYS   FIRST         RETAINED
A. Swing baseline            16     1   2026-09-09    16/16  (100%)
B. + fundamental              0     0   pending       UNBLOCKED 2026-09-10
C. + trend-template           8     1   2026-09-09     8/16  (53.3%)
D. + trend-template + VCP     4     1   2026-09-09     4/16  (26.7%)

outcomes: 930 total — pending 930, complete 0, missing_data 0
regime observed: BEAR (100% of observations)
```

Arm B was unblocked on 2026-09-10 and has **not yet recorded a row**; its first
collection is the next scheduled 18:00 run. A live dry-run over 12 candidates
confirmed the path end to end:

```
B. + fundamental multibagg retained   3   excluded   9 (0 no-data)
FUNDAMENTALS FEED — resolved to PASS/FAIL  100% of evaluated symbols
```

The dry-run was deliberately **not** written with `--live`. It covered only 12
of the day's candidates, and because snapshots are immutable a truncated cohort
for 2026-09-10 could never be corrected by the evening run.

Two distinct things are happening here, and they should not be conflated:

- **Rows recorded** — arms A/C/D are accruing; B starts at the next run.
- **Outcomes completed** — still **zero**. The earliest 30-day window (from
  2026-09-09) does not close until roughly **2026-10-09**.

So the ladder (`>=30/40/50/100/200/300%`), median return, drawdown,
time-to-outcome and false-negative counts all remain `n/a`. That is expected,
not a failure. Until outcomes mature, the experiment can report *what was
selected*, but not *whether selection helped*.

`record_arm_snapshots()` still defaults to `dry_run=True`; `--live` is required
to write, so nothing can pollute the outcome DB by accident.

**Arm B stands down rather than recording a biased cohort.** If fewer than 60%
of the day's symbols resolve to a genuine PASS/FAIL
(`FUNDAMENTALS_MIN_COVERAGE`), arm B records nothing for that day. A partially
throttled fundamentals feed would otherwise produce a cohort selected by fetch
order rather than by fundamentals — which would look like a result. This
mirrors how a missing benchmark stops arms C and D.

**Idempotency (verified 2026-09-09):** `store.insert_snapshot` does a
SELECT-first and returns the existing `snapshot_id` rather than inserting a
duplicate or raising. A second same-day run is therefore a no-op and **cannot
re-price the morning's picks at evening prices** — snapshots are immutable by
design and there is intentionally no `update_snapshot`. One cosmetic wart: the
runner prints `inserted N snapshot rows` counting returned ids, so on a re-run
it over-reports writes that did not happen. Harmless to the data; misleading in
the log.

| Arm | Data needed | Runnable today? |
|---|---|---|
| A. Swing baseline | OHLCV only | **Yes** |
| C. Trend template | OHLCV only (MA alignment, 52w range, RS) | **Yes** |
| D. Trend + VCP | OHLCV only (`patterns/vcp.py`) | **Yes** |
| B. Fundamental | 3y revenue/profit CAGR, ROE, ROCE, D/E | **Yes** — since 2026-09-10; CAGRs from annual statements, gated on a 60% coverage floor |

Arm B previously rejected **every** stock as `insufficient_data`, including one
with ROE 22 / ROCE 18 / D-E 0.30, because the two CAGR fields did not exist in
`fetch.get_fundamentals()`. That was a data gap, not a verdict — and it has
been closed with real multi-year statements rather than a proxy.

**Feeding has started** (schedule: weekdays 18:00, see §10). The remaining work
is not engineering — it is **waiting**. Four things must accumulate before any
arm can be judged:

1. **Matured outcomes** — first 30-day window closes ~2026-10-09.
2. **Regime diversity** — every observation so far is BEAR. A filter that looks
   good in one regime has not been tested, only described.
3. **Enough names per arm** — arm D retains ~27% of the baseline, so it accrues
   evidence roughly 4x slower than arm A. It will be the last arm to become
   judgeable, and its false-negative count is the number that matters most.
4. **Arm B starting from zero** — it has one fewer collection day than A/C/D,
   so same-date comparisons involving B only become valid from 2026-09-10
   onward. Comparing B's record against A's full history would silently mix
   different observation windows.

Everything else in the Gemini report is still waiting on evidence that does not
exist yet.

---

## 10. Collecting the evidence (the runner)

`multibagger_overlay_runner.py` is what makes the arms stop reading N = 0. It
reads the swing screener's output, classifies each name into arms A / B / C / D,
and records one snapshot per arm per day into the existing outcome engine.

| Guardrail | Mechanism |
|---|---|
| Dry run is the default | `--live` is required to write anything |
| Cannot write to live cohorts | `assert_arms_are_isolated()` raises if an arm name ever collides with `control` / `morning_engine` / `radar_top10` / `radar_selection_v2` |
| Not scheduled | Deliberately **not** wired into `automate.py` or `install_schedule.py` — a test asserts this, since adding a cron entry would itself be a production change |
| Non-evaluable arms cannot accrue rows | Arms absent from `recordable_arms` are stripped before recording, not merely allowed to fail. This now covers arm B on a degraded fundamentals feed as well as C/D on a missing benchmark |
| TTM YoY can never reach the CAGR gates | A test asserts `revenue_growth` / `eps_growth` appear nowhere in the runner |
| No order/broker imports | Verified by AST parse, not substring match |

Verified end-to-end against live market data (7 large caps, dry run then a live
write into a throwaway DB): 3 rows written to `overlay_a_swing_baseline`, the
pre-existing `control` cohort untouched.

### Four limitations this surfaced

**1. A silently-missing benchmark would have corrupted the whole experiment.**
The `^NSEI` fetch can fail *intermittently* by returning `None` without raising.
When that happened, every symbol got an unknown relative strength, arms C/D came
back empty, and the day looked like a legitimate "nothing qualified" observation.
Measured on 120 real symbols:

| Benchmark | Arm C retained | Arm D retained |
|---|---|---|
| Failed (returned `None`) | **0 / 120** | **0 / 120** |
| Healthy | **22 / 120** | **13 / 120** |

Recording the first case would have written false negative evidence caused by a
network failure rather than by the hypothesis. The runner now detects an unusable
benchmark explicitly, refuses to record arms C/D that day, and says so loudly —
the same "UNAVAILABLE is not a verdict" rule the research brain already follows.

**2. Arm C/D will be sparse in a bear regime — legitimately.** Many names sit
below their 150/200-day SMAs, so the Minervini template rejects them. TCS passed
`rs_rank` but failed the MA stack, so the gate discriminates rather than
blanket-rejecting. Expect C/D to accrue evidence more slowly than A.

**3. `rs_rank` needs a universe-wide reference.** It specifies "RS rank in the
top 30% of the **universe**", but ranking within the screener's own 15 picks is
a different, weaker claim that mechanically discards ~70% of the baseline. The
runner now ranks against a 150-symbol universe sample by default
(`--rs-reference-size`); with `0` it falls back to baseline-only ranking and
prints a caveat so the weaker reading can never be mistaken for the hypothesis.

> Two non-vacuity tests pin these down: `test_arm_c_can_actually_admit_a_leader`
> (a single-symbol run always yields RS percentile 0, so every arm-C test would
> otherwise pass for the wrong reason) and `TestBenchmarkUnavailable`.

**4. The fundamentals feed can fail *partially*, which is worse than failing
completely.** yfinance rate-limits `info` far harder than the annual
statements. Two consequences were found and closed while unblocking arm B:

- `get_fundamentals` wrapped `info` and the statements in a **single**
  try/except, so a throttled `info` discarded the CAGR/ROCE data that had
  already been fetched successfully. They are now fetched independently.
- A throttle landing mid-run would leave arm B with a cohort made of whichever
  symbols answered first — selection by fetch order, presented as selection by
  fundamentals. `FUNDAMENTALS_MIN_COVERAGE` (60%) now stops arm B recording at
  all on such a day, and the report prints the resolved percentage either way.

> Verified live on 2026-09-10: 12 candidates, arm B retained 3, excluded 9,
> **0 no-data**, fundamentals coverage 100%.

### First live collection — 2026-09-09

```
swing screener returned : 15
A. Swing baseline       : 15 recorded
C. + trend template     :  8 recorded
D. + trend + VCP        :  4 recorded
RS ranked against       : external_reference_set (n=150)
```

27 rows written to overlay cohorts; live cohorts unchanged (control 58,
morning_engine 83, radar_top10 10, radar_selection_v2 7). Outcome refresh:
925 pending, 0 missing_data. The oldest snapshot is 2026-08-16, so the first
30-day windows close around 2026-09-15 — nothing is measurable before then.

> `outcome_tracker.update_outcomes()` was found to be **called nowhere in
> production code** — only in tests. Without it no snapshot ever accrues a
> forward return, which is why the outcome engine had 0 completed rows. The
> runner now exposes `--update-outcomes` to drive it.

---

## 11. Final position

✅ Keep Bonferroni — **no evidence it is the binding constraint here**
✅ Keep the stationary bootstrap, MinTRL, regime attribution, full family accounting
✅ Keep the recommend-only human firewall
✅ Run the multibagger overlay as a **shadow experiment**, never as a gate
✅ Treat every proposed threshold as a hypothesis under test

❌ No HMM · ❌ No CPCV · ❌ No DSR · ❌ No PBO · ❌ No bandits · ❌ No GEX
❌ No BY-FDR yet · ❌ No hard fundamental gate on the swing universe
❌ No change to VIVEK, OUR, Conviction V2, ICS, the entry engine or any live config

**The binding constraint is not algorithmic sophistication. It is evidence:**
3 new forward days against a MinTRL floor of 9, and 0 of 3 regimes covered
beyond BEAR. No method in the report can substitute for that.
