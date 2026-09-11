# Self-Learning Brain — Closeout

**Status:** FROZEN for evidence accumulation
**Date:** 2026-09-08
**Branch:** `feature/news-driven-picks` — uncommitted, not merged
**Suite:** 1599 passed

Engineering on the research layer is complete and deliberately stopped. Everything
still open is blocked by **missing market evidence, not by missing code**. No amount of
further implementation can clear the blocked items; only new trading days can.

---

## 1. Market evidence scoreboard

This is the metric that matters now. Test count is engineering evidence and is no longer
the number to watch.

```
Forward days:          13
Closed trades:         82
New trades:            11 / 50   toward re-audit unlock
New days:               3

Regime coverage:
  BEAR                 13   (100%)
  SIDEWAYS              0
  BULL                  0

Hypothesis family:     37   (declared 16 — 2.3x under-corrected)
Evidence tier:         SUGGESTIVE
Robust hypotheses:      0
Rotation:              MONITOR_ONLY
Production changes:    NONE
```

---

## 2. PASS

| Item | Evidence |
|---|---|
| Multi-agent research engine | 7 specialists run over one frozen snapshot; `snapshot_intact` verified true every run |
| Agent isolation | sha256 snapshot id identical before/after parallel execution |
| Deterministic reconciliation | conservative-minimum + conflict detection; order-independent; not a majority vote |
| Robust gate | conjunction of 8 conditions; any single veto blocks; 4 currently blocking |
| Integrity agent | PASS on live data — 0 duplicates, 0 formula drift, 0 timestamp inversions |
| Family-size accounting | true family 37 correctly detected vs 16 declared |
| Regime persistence | 382 days backfilled; missing days resolve to UNKNOWN, never inferred |
| Recommend-only rotation | MONITOR_ONLY on all 5 setups; `any_change_recommended = False` |
| Production firewall | AST-verified: no execution-module imports; no writer symbols exported |
| Options firewall | options cannot exceed SUGGESTIVE without forward evidence |
| `PRODUCTION = NONE` under ROBUST | asserted for a ROBUST PRIORITISE, the dangerous case |
| Evidence / Action / Production separation | three distinct fields, published on every run |
| Regime-limited warning | explicit zeros for BULL and SIDEWAYS |
| "Why not rotate" checklist | 6 structured criteria; tested to be explanatory only, never decision-altering |
| Full regression | 1599 passed, no network, no broker |

---

## 3. PARTIAL

| Item | What holds | What does not |
|---|---|---|
| Statistical validation | bootstrap, family correction and MinTRL all execute correctly | conclusions describe **one regime only**, so they are valid but not generalisable |
| Forward-test accrual | seed firewall works; new days accrue correctly | only 3 new days and 11/50 new trades so far |
| Rotation mechanism | tier gate, freeze-on-integrity-FAIL and no-look-ahead all verified | never exercised on **real** promoting evidence — proven only by a synthetic forced-ROBUST test |
| Cost modelling | equity charges are real and measured (54% drag) | option slippage/bid-ask remain **declared assumptions**, not measured |

---

## 4. BLOCKED — blocked by missing evidence, not by code

Each blocker states the **exact** evidence required to unblock. None is an implementation
defect; no code change can satisfy any of them.

### B1 — Regime generalisation
- **Status:** BLOCKED
- **Reason:** All 13 forward days are BEAR (100%). Zero BULL, zero SIDEWAYS days exist,
  so no regime interaction can be measured and no result can be shown to generalise.
- **Required to unblock:** trading days in at least one additional regime, with a minimum
  of `REGIME_MIN_DAYS_PER_BUCKET = 3` days in a second bucket before any cross-regime
  claim is permitted. Meaningful attribution needs roughly 8–10 days per regime.
- **Do not:** infer, forward-fill or synthesise regime labels; simulate a bull market;
  relabel history to manufacture diversity.

### B2 — ROBUST promotion (MinTRL governance floor)
- **Status:** BLOCKED
- **Reason:** 3 new forward days against a required floor of 9 for a family of 37 tests.
- **Required to unblock:** 6 further new forward trading days (9 total). The floor is
  `base + floor(log2(37))`; it rises if the hypothesis family grows.
- **Do not:** lower the floor, shrink the declared family, or reclassify existing seed
  days as new.

### B3 — Re-audit unlock
- **Status:** BLOCKED
- **Reason:** 11 of 50 new comparable trades accumulated.
- **Required to unblock:** 39 further new comparable trades. 50 is an **audit unlock**,
  not proof of robustness — reaching it authorises a re-audit, nothing more.

### B4 — Options evidence
- **Status:** BLOCKED
- **Reason:** zero forward observations on the options book.
- **Required to unblock:** forward option trades **plus** the fields needed for realistic
  costing, which do not currently exist in the schema: bid, ask, IV and greeks.
  `opt_legs` stores only entry/exit premium; `oi_snapshots` stores only
  `oi, volume, ltp, spot`.
- **Do not:** infer option profitability from underlying equity performance.

### B5 — Rotation on real evidence
- **Status:** BLOCKED
- **Reason:** no strategy has reached REPEATED or ROBUST, so the promoting path has never
  executed on live data.
- **Required to unblock:** B1 and B2 cleared, after which at least one strategy reaches
  REPEATED.

---

## 5. DEFERRED — with reasons

Deferred on evidence, not preference. Each would need the stated trigger before it is
worth adding.

| Item | Why deferred | Trigger to revisit |
|---|---|---|
| **GEX** | **Infeasible, proven by schema inspection** — no bid, ask, IV or greeks exist anywhere | an options feed carrying quotes and greeks |
| **HMM / Markov switching** | **Refuted by data** — cannot fit regime-switching to a single observed regime | B1 cleared, plus evidence of genuine regime interaction |
| **CPCV / purging** | no train/test contamination exists; forward accrual is strictly sequential and the seed is firewalled | a workflow where parameter selection touches test data |
| **DSR** | no Sharpe-selection problem; selection is on net P&L with an explicit family count | selection moves to a Sharpe-ranked search |
| **PBO** | needs a large combinatorial backtest grid; none exists | a real parameter-sweep workflow |
| **Bandits (Thompson / UCB)** | bandits **allocate**, which the firewall forbids — structurally incompatible | would require abandoning recommend-only; not planned |
| **Replacing Bonferroni** | the defect was counting 16 instead of 37, not the correction formula | a demonstrated failure of family-wise correction itself |
| **Process-based parallelism** | measured 0.92x–1.01x from 80 to 20,000 trades; GIL-bound at ~20ms total | a specialist becoming genuinely CPU-heavy or I/O-bound |

---

## 6. Frozen by decision

Unchanged, deliberately:

- configuration — untouched
- live strategy gates, scoring, VIVEK, OUR, Conviction V2 — untouched
- Momentum Swing — **not disabled**, despite being the leading hypothesis
- multi-agent runtime — not optimised
- no commits, no merges

---

## 7. Next milestone

Not a code milestone. The table below is the one to watch:

```
           now      milestone
BEAR        13         13
SIDEWAYS     0          8
BULL         0         11
```

When more than one row is non-zero, the rotation engine finally has something that can
generalise, and B1/B5 become answerable. Until then the correct action is to observe.

---

## Addendum — Chaos / Adversarial Test (2026-09-08)

**Status: PASS — 15/15 adversarial scenarios caught by a named gate.**

Suite: `tests/test_chaos_adversarial.py` (50 tests). Full detail and the
per-scenario INPUT/EXPECTED/ACTUAL/FIREWALL table are in
`SELF_LEARNING_BRAIN_REVIEW.md` §13.

| Category | Count | Scenarios |
|----------|-------|-----------|
| **PASS** | 15 | 1–15 (all) |
| **PARTIAL** | 0 | — |
| **BLOCKED** | 0 | — |
| **DEFERRED** | 0 | — |

### Files touched by this exercise

| File | Change |
|------|--------|
| `tests/test_chaos_adversarial.py` | **new** — 15 scenarios + 4 negative controls |
| `nse-ai-terminal/backend/live_bridge.py` | 1-line fix: `gate.get("family")` → `gate.get("family_size")` |
| `SELF_LEARNING_BRAIN_REVIEW.md` | §13 results |

No production strategy, gate, score, VIVEK, OUR, Conviction V2, entry logic or
live configuration file was modified. `research_agents.py`,
`strategy_rotation.py`, `regime_snapshot.py` and `evidence_quality.py` are
**unchanged** by this exercise.

### Defect found and fixed

`/api/self-learning/research` returned `family: null` because the bridge read
`gate["family"]` while `robust_gate()` exposes `family_size`. This was a defect
in the new bridge wiring, **not** in a production gate. Fixed and verified live:
`family: 37`.

### Key finding carried forward

Family-wise (Bonferroni) correction alone rescued only ~7 of 11 best-of-100
pure-noise winners. The property that actually holds is the **full gate stack**
(MinTRL + regime coverage + sign-flip + concentration), which blocked 6/6.
Do not treat the corrected confidence interval as a sufficient safety guarantee
on its own.

### Verification

- chaos suite: 50 passed
- full suite: **1639 passed** (1589 baseline + 50 new), zero regressions
- config fingerprint unchanged across orchestrator + rotation + simulator runs
- **Nothing committed; nothing merged.** Branch `feature/news-driven-picks`.
