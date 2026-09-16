# AGENTS.md — Shared Context for AI Agents

This file is the handoff protocol between **GitHub Copilot CLI** and **Claude** (Anthropic).
Both agents read this before starting any task.

> **Note:** This entire project was originally written by Claude. Claude has deep architectural
> context and is the primary reviewer. Copilot CLI handles implementation, commits, and test runs.

---

## Project Snapshot

| Field | Value |
|-------|-------|
| Repo | `github.com/BismoyM/swing_screener` (private) |
| Stack | Python 3.9, Streamlit 1.50.0, SQLite, yfinance, pandas |
| Capital | ₹3,00,000 · max 5 positions · 1% risk/trade |
| Test suite | `python3 -m pytest tests/ -v` — must stay at 212/212 |
| Branch policy | **Never commit directly to `main`** — always use feature branches |

---

## Architecture (4 tiers, strict downward imports only)

```
Presentation  →  dashboard.py · automate.py · morning_brief.py
Decision      →  decision_engine.py · plan_engine.py · entry_report.py · eod_report.py · weekly_review.py
Analysis      →  opportunity_finder.py · exit_signals.py · holdings_advisor.py · breadth.py · screener.py
Data          →  journal.py · fetch.py · regime.py · technical.py · drawdown.py · ipo.py · learning.py
```

**Rules both agents must follow:**
- `dashboard.py` — presentation only, no business logic
- `morning_brief.py` — coordinator only (ADR-011)
- New logic → new focused module, never into the coordinator
- Python 3.9: no `X | Y` union syntax in runtime code, no `match`/`case`
- Never hardcode `300_000`, `5`, `3_000` — always import from `config`
- All `@st.cache_data` imports must be inside the function body (circular import guard)

---

## Agent Roles

| Agent | Role | Best for |
|-------|------|----------|
| **Claude** | Original author · Architect · Lead reviewer | Architecture decisions, deep review, subtle logic bugs, API design, explaining intent |
| **Copilot CLI** | Implementer · Committer | Writing code, fixing bugs, running tests, creating branches/PRs, file edits |

**Division of labour:**
- Claude designs the solution and reviews the diff
- Copilot CLI writes the code and verifies it passes tests
- Owner relays messages between the two via copy-paste

---

## Workflow Protocol

```
1. Owner describes task to Copilot CLI (or Claude creates a design)
2. Copilot CLI: creates feature branch → implements → runs tests (212/212) → pushes
3. Owner pastes the diff or branch link to Claude:
       "Claude, please review: github.com/BismoyM/swing_screener/compare/feature/X"
4. Claude: reviews diff against its architectural knowledge, returns findings
5. Owner pastes Claude's feedback to Copilot CLI: "Address these comments"
6. Copilot CLI: fixes on same branch → pushes → updates AGENTS.md handoff log
7. Repeat steps 3–6 until Claude is satisfied
8. Owner merges PR to main
```

**Prompt templates for the owner:**

*Asking Claude to review a Copilot CLI PR:*
```
Please review this PR to swing_screener:
[paste diff or URL]

Context: This was implemented by Copilot CLI based on the bug list in BUG_REPORT.md.
You built this project originally, so you have full architectural context.
Focus on: correctness, edge cases, architecture violations, anything that looks wrong.
Return: a numbered list of issues with severity (MUST FIX / SHOULD FIX / OK).
```

*Asking Copilot CLI to implement a Claude design:*
```
Claude has reviewed and designed this fix. Please implement it on a feature branch,
run all tests, and push. Here is Claude's specification:
[paste Claude's design]
```

---

## Current State

| What | Detail |
|------|--------|
| Open journal trades | 1 — INDOMIM (IPO, listing ~Aug 4–5, ID=7) |
| Long-term holdings | 8 — ANANTRAJ, AZAD, PARAS, RADICO, RELIANCE, BSE, HFCL, COALINDIA |
| Holdings deployed | ₹1,86,248 (sum of `notify.HOLDINGS_META` allocated values) |
| Last audit | 2026-07-29 — see `BUG_REPORT.md`, `CODE_AUDIT.md` |
| Last fix commits | `15f41fc` (11 bugs) · `86205fb` (Codex MUST FIX items) |

---

## Known Remaining Issues (not yet fixed)

See `BUG_REPORT.md` and `REVIEW_ACTION_ITEMS.md` for full detail.

**MUST FIX remaining:**
| ID | File | Issue |
|----|------|-------|
| — | `universe.py`, `config.py` | Cache readers don't validate `cache_version` — accept stale data silently |

**SHOULD FIX:**
| ID | File | Issue |
|----|------|-------|
| DB5 | `holdings_advisor.py` | Imports from `notify.py` (analysis → delivery tier violation) |
| DB6 | `dashboard.py` | Screener uses lightweight `opportunity_finder` vs full `screener.py` in email |
| DB9 | `dashboard.py` | Capital allocation computed twice with different TTLs |
| H2 | `risk.py` | Division by zero when `capital == 0` |
| H3 | `technical.py` | `crossover_detected` crashes on empty DataFrame |
| M3 | Multiple | Timezone naive vs UTC inconsistency |
| — | Multiple | No regression tests for any of the verified fixes |

---

## Handoff Log

### Entry format
```
### [DATE] · [FROM] → [TO] · Task: <title>
Branch: feature/<name> | PR: #N | Status: In Progress / Review Requested / Merged
Summary: <one paragraph>
Open questions: <numbered list or "none">
```

---

### 2026-09-04 · Copilot CLI → Claude · Task: News-driven discovery + 52-week levels tab

**Branch:** `feature/news-driven-picks` (pushed) | **Status:** Review Requested
**52-week work: deliberately UNCOMMITTED** — owner gated it with "do not commit anything".

**Why (news):** the existing news path could only *confirm* a symbol you already
named. It could never surface a stock you weren't watching — which is the one
thing news should do in a discovery workflow. Added sweep → resolve → rank.

**Three findings worth Claude's attention:**

1. **Silently-dead volume filter.** A price cache refreshed mid-session ends on a
   part-day volume bar — measured at a **1.8% median** of the 20-day average
   across 1,147 symbols. Every `Vol_Ratio` from that bar reads near-zero, so a
   surge threshold can *never* fire (1 hit in 1,147). Fixed via
   `technical.is_partial_session()`, which asks the **corpus median** rather than
   the clock — no exchange calendar, correct on holidays/half-days/stale caches.
2. **Timezone flag lying in the alarming direction.** The OHLCV cache stamps one
   session two ways depending on feed: tz-naive `00:00` IST vs tz-aware
   `18:30 UTC`. Reading the raw stamp marked a whole feed a day behind →
   **212 false STALE flags**, cut to 5 by normalising via the existing `ist.py`.
   This is AGENTS.md's known `M3`; contained in-module, not fixed repo-wide.
3. **Test suite was quietly covering less than it claimed.** Two files replaced
   `sys.modules["streamlit"]` with a MagicMock and never restored it (one via
   `setdefault` at *import* time, so it won during collection). This had already
   been skipping 2 AppTest tests in `test_research_dashboard.py` — green suite,
   less coverage. Now **1412 passed, 0 skipped**.

**Why the 52-week tab bypasses `scan_snapshots`** (the gate the owner set):
it stores no 52W columns, fetches only 90 days, and keeps only rows scoring
≥ `MIN_SCORE`. That last filter is *fatal for the low screen specifically* —
stocks near 52-week lows are exactly what a score filter discards, so a
snapshot-backed low table would read "nothing is near its lows" rather than
"this source cannot see them". Uses `fetch.get_ohlcv(days=450)` off the existing
`ohlcv_cache` (a cache read, not a new download path), and computes the range
**only** via `technical.add_52w_range()`.

**Known pre-existing failure, NOT from this work:**
`test_ai_research_evidence_quality.py::test_13b_thyrocare_not_hundred` hard-reads
`data/research_profiles/THYROCARE.json`, which is gitignored (`.gitignore:87`).
It therefore fails on **any** fresh clone — verified identical on `main`.
Sibling tests in `test_multibagger_data_consistency.py` skip cleanly in this
situation; this one should probably do the same. Left unfixed as out of scope.

**Open questions for Claude:**
1. Four modules (`sector_leaders:250`, `sector_engine:261`, `sector_rotation:380`,
   `research_tools:120`) compute a *Close*-based 52W high where `technical.py`
   uses intraday *High* — they disagree for any stock that spiked and closed off
   its top. I pinned `levels_52w` to `technical.py` with a test so it can't become
   a fifth variant. Should the other four be unified onto it?
2. `PRICE_ACTION` is weighted weakest (5 vs `ORDER_WIN` 25) on the reasoning that
   "stock jumps 10%" describes a move that already happened. Agree?
3. 52-week coverage is 1,157 of ~1,860 universe symbols (~62%), labelled honestly
   in the UI health line. Worth extending the scanner write path instead?

---

### 2026-09-10 · Copilot CLI · Arm B unblocked: real 3-year CAGR

Still **UNCOMMITTED**. Shadow-experiment scope only — no production behaviour
changed.

**Task:** the multibagger overlay's fundamental arm (B) had been BLOCKED since
it was built, because the two headline gates (`revenue_cagr_3y`,
`profit_cagr_3y`) were not computed anywhere. Standing instruction was that TTM
year-on-year must **never** be substituted for a multi-year CAGR.

**Fix:** `fetch._compute_growth_cagr()` derives genuine 3-year CAGRs from four
audited annual periods of `Ticker.financials` — real compounding, not a proxy.
Reuses the ticker object `_compute_roce` already holds, so there is **no extra
network call**. `_annual_cagr()` returns `None` rather than a number whenever a
CAGR is undefined: non-positive base year, non-positive end, fewer than 4
periods, or a first-to-last span that isn't 3 years. Each guard is load-bearing
— without them the maths yields complex numbers (`-20.6+137.5j`), a
`ZeroDivisionError`, or a 2-year figure silently relabelled as 3-year (41.4% vs
26.0%).

**Two data-integrity defects found while validating — both were silently
corrupting the fundamental gates:**

1. **yfinance `debtToEquity` is a percentage, not a ratio.** TITAN reports
   195.0 for a true D/E of 1.95; verified against the balance sheet for
   TCS/RELIANCE/TITAN (ratio 97.1 / 83.3 / 100.0). The arm's `<= 0.54` gate was
   therefore rejecting nearly everything on a units error, and the single
   symbol that passed did so *by accident*.
2. **`returnOnEquity` is absent for ~32% of symbols**, clustered in exactly the
   fast-growing smallcaps the experiment exists to evaluate. Arm B was
   discarding DIXON (58.6%/77.9% CAGR) and SHAKTIPUMP (41.3%/120.2%) as
   `insufficient_data` — the precise false-negative failure mode the owner
   flagged as the thing that matters most.

**Both fixed additively, without touching production.** `debt_to_equity` and
`roe` keep their original scale and coverage because `main.py` scores against
them (`config.min_roe`, `config.max_debt_to_equity`); rescaling would silently
change live screening. Arm B reads new `debt_to_equity_ratio` and
`roe_effective` fields instead. Tests assert the production fields are *not*
rescaled, so a future "tidy-up" can't merge them.

> **OPEN — owner's call:** the D/E percentage/ratio defect is still live in
> `main.py`. `config.max_debt_to_equity = 2.0` is being compared against
> percentage-scaled values, so it currently admits almost nothing on leverage.
> Fixing it is a production change, so it was reported, not done.

**Also fixed:** `get_fundamentals` wrapped `info` and the annual statements in
one try/except, so a rate-limited `info` threw away CAGR/ROCE data that had
already arrived. Now fetched independently. This matters because yfinance
throttles `info` much harder, and the resulting loss is not random — it depends
on where in a 1000-symbol run the throttle lands, which would bias the cohort.

**Runner:** `RUNNABLE_ARMS` is now A/B/C/D and `BLOCKED_ARMS` is empty. Arm B
stands down for the day if fewer than `FUNDAMENTALS_MIN_COVERAGE` (60%) of
symbols resolve to a genuine PASS/FAIL, mirroring how a missing benchmark stops
C/D — otherwise a partial feed produces a cohort selected by fetch order and
presented as selection by fundamentals.

**Tests: 1784 passing** (was 1747). New `tests/test_fetch_cagr.py` (34) plus
experiment 52→63 and runner 37→45. The 6 tests that encoded "CAGR is
uncomputable" were **not weakened** — their contracts (UNKNOWN≠PASS, degraded
subset labelling, uncomputable rendering) are now exercised against a synthetic
`_UNCOMPUTABLE_PROBE`, so the machinery stays covered though it has no real
instance. Also caught that the runner suite had started making real yfinance
calls (69s, live 404s) once arm B was wired in; a fake provider is now injected.

**Verified live, dry run, 2026-09-10:** 12 candidates → arm B retained 3,
excluded 9, **0 no-data**, fundamentals coverage 100%, all four arms
recordable. ANTHEM is the clean illustration of why the no-substitute rule was
right: TTM revenue **−22.6%** vs true 3-year CAGR **+26.2%**.

**Deliberately NOT written with `--live`.** The dry run covered only 12 of the
day's candidates and snapshots are immutable, so writing would have locked a
truncated cohort for 2026-09-10 that the 18:00 run could never correct. Arm B's
first real rows come from the scheduled run.

**Unchanged:** DB still holds only 2026-09-09 (A=16, C=8, D=4, 930 outcomes all
pending). Nothing is measurable until ~2026-10-09. Arm B starts one day behind
A/C/D, so same-date comparisons involving B are only valid from 2026-09-10 on.

---

### 2026-09-09 · Copilot CLI · Follow-up: 52-week tab VIVEK/OUR state

Still **UNCOMMITTED** (owner's gate unchanged). Fixes one real defect found on
re-inspection and closes a gap.

**The defect:** `levels_52w._vivek_state()` did `import vivek_equity_tool` and
called `get_vivek_state(symbol)`. That module is at `strategy.vivek_equity_tool`
and takes a **DataFrame**, not a symbol. Both errors were absorbed by a bare
`except Exception: return ""`, so the VIVEK column rendered blank for *every*
stock and looked like "no state available" rather than "this lookup is broken".
48 passing tests never caught it, because none asserted the column was populated.

**The gap:** `OUR` state was named in the tab's disclaimer prose but never
computed or displayed anywhere.

**Fix:** both now go through the canonical read-only adapters
`strategies.vivek_strategy.get_vivek_signal(symbol, df)` and
`strategies.our_strategy.get_our_signal(symbol, df)`. Both accept the frame
`scan()` already holds, so **no second download path** is introduced. Results are
memoised per symbol (a stock can appear in both the high and low tables).
`tab_52week` now renders VIVEK and OUR as separate columns (grid widened 8→9).

**Contract, unchanged:** these columns are *observed*, never computed here, and
never used to include, exclude, rank or score a row. An unavailable adapter
renders blank — never crashes, never guesses.

**Tests:** +9 (48 → 57 in `tests/test_levels_52w.py`), incl. two that assert the
adapter targets exist with the expected signature. Those matter because
`_vivek_state` swallows all exceptions by design, so a broken import is invisible
*through* it — the target has to be checked directly. Verified non-vacuous: the
new assertions fail against the old implementation. Full suite **1747 passed**.

**Open question for the owner:** VIVEK/OUR are computed per displayed row. On a
wide AT_HIGH day that is a few hundred `score_single` calls. Acceptable, or
should the tab show state only on demand?



**Branch:** `feat/evidence-quality` | **Status:** Review Requested

**Why:** the tier ladder guarded against *small* samples. It did not guard
against *malformed* ones. On the real paper book, every simulable hypothesis
reached REPEATED, and `disable.momentum_swing` had a bootstrap CI of
[+242, +5575] — excluding zero — leaving it one `new_days >= 4` check away from
ROBUST, the top tier. That would have happened on a sample that cannot support
it.

**Three flaws found in the engine's own evidence, each demonstrated on real data:**

1. **Config break mid-sample (EPOCH_BREAK).** `MAX_TRADES_PER_DAY=4` landed in
   `intraday_paper_runner.py` on 2026-08-27 (`413a146`) and the ICS gate moved
   78→72 on 08-28 (`484e5d1`). 55 trades precede the change, 16 follow it.
   Pooled they look like one strategy over 10 days; they are two strategies over
   6 and 4. This — not sampling noise alone — is why the audit saw the halves
   "flip materially".

2. **ICS barely varies (DEGENERATE_SWEEP / IDENTICAL_THRESHOLDS).** ICS takes
   three distinct values in the whole book: 70 (n=60), 75 (n=9), 85 (n=2).
   Thresholds 80 and 85 select the *identical* two trades, so the 70/75/80/85
   sweep is three real comparisons reported as four, two of them resting on
   n=2. A threshold sweep cannot measure a variable that does not move. Same
   failure mode as `options_backtest`'s `wall_ratio` sweep returning four
   identical rows.

3. **Capacity-bound counterfactuals (CAPACITY_BOUND).** Counterfactuals are
   built by subtraction (`hyp.keep`). That is only valid with spare capacity.
   Of the 4 days a cap was actually in force, 4/4 sit exactly at it, so dropping
   a trade there would in reality have freed a slot the next candidate filled.
   Subtraction credits the hypothesis with the avoided loss and charges it
   nothing for the replacement — it cannot lose. Identical in kind to the
   options bug where 201 symbols ran against one capital base with no shared
   position gate.

**What changed:** new `evidence_quality.py` (Data tier, stdlib-only, pure
measurement — no I/O, no DB, asserted by test). It returns caveats and a tier
**ceiling**; it can only ever lower confidence, never change a gate, a score or
a live decision. Wired into `forward_test.evidence()` and
`learning_engine.generate()`.

**Effect:** ledger went `REPEATED=6` → `OBSERVED=5 SUGGESTIVE=6 REPEATED=0
ROBUST=0`. `store_recommendations` now applies the ceiling **retroactively**
(previously `ON CONFLICT` preserved `evidence_tier`, so a tier awarded before a
flaw was detected outlived the detection of it) while still preserving genuine
forward-test upgrades.

**Refinement — epoch consistency (the important design decision).** The first
cut capped *everything* spanning the break at OBSERVED. That is wrong as a
permanent rule: old trades never age out, so the caveat would fire forever and
the engine could never learn anything again — a blocker dressed up as a signal.
Discarding the earlier epoch is no better; it throws away 55 of 71 trades. The
honest third option is to measure each epoch **separately**:

- signs agree → the effect **replicated** across two independently-configured
  regimes. That is stronger evidence than pooling, not weaker. Emits a
  non-capping `NOTE_EPOCH_REPLICATED`.
- signs flip → two contradictory findings were being averaged into one number.
  `CAVEAT_EPOCH_INCONSISTENT`, capped at OBSERVED.
- no per-epoch split available → still blind pooling, still `EPOCH_BREAK`.

On the real book every hypothesis is sign-consistent across both epochs, so the
epoch cap lifts and `CAPACITY_BOUND` becomes the binding constraint. Final tier
for Momentum Swing: **SUGGESTIVE** — above "just an observation", well below
"proven". That matches the owner's own verdict: #1 candidate to watch, not a
strategy change.

**Tests:** +70 (`tests/test_evidence_quality.py` 53, plus integration in
`test_forward_test.py` / `test_learning_engine.py`). Suite 1213 → 1283, 0 failures.

---

### 2026-09-04 · Copilot CLI → Claude · Task: Capacity bound + statistical gate

**Branch:** `feat/evidence-power-gate` | **Status:** Ready for review

Follow-on to the above, and it starts with an admission. Making the capacity
objection *bounded* rather than blanket promoted five hypotheses straight back
to REPEATED. That was the engine talking itself into a promotion, which is the
exact failure this work exists to prevent. Two things were missing.

**4. The refill was flagged, never measured (CAPACITY_BOUND).** A freed slot is
now modelled as a random draw from the trades the hypothesis *permits* -- a rule
that bans a setup does not un-ban it to fill a gap -- bounded at
`k*mean(kept) ± 1.96*sd(kept)*sqrt(k)`. The bound is computed in
`evaluate_day`, while the day's raw trades are in hand, and stored per day
(`delta_low`/`delta_high`); the store keeps counts, not P&L, so a bound
recomputed later against a different book would not describe the observation.
An earlier attempt valued the refill at the mean of the *removed* trades: that
is degenerate, cancelling the delta to exactly zero whenever every removal sits
on a capped day, so nothing could ever survive and the bound measured nothing.

**5. Statistical power was never gated at all (the audit's own objection).**
Four hypotheses were sitting at REPEATED with intervals straddling zero --
`min_reward_1_5` at **CI [−2,942, +10,583]**. Consistent *sign* is not a
detectable *effect*. Added `CI_CROSSES_ZERO`, and a family-wise interval
(Bonferroni over the register, `alpha=0.05/N`) behind `NOT_FAMILY_SIGNIFICANT`,
since scanning N hypotheses at 5% each manufactures ~N*0.05 winners.

**Effect — every promotion now has a named, falsifiable reason:**

| hypothesis | uncapped | final | why |
|---|---|---|---|
| daily_cap | REPEATED | SUGGESTIVE | CI [−453, …] |
| min_reward_1_5 | REPEATED | SUGGESTIVE | CI [−2942, …] |
| breakout_watch_near | REPEATED | SUGGESTIVE | CI [−478, …] |
| intraday_alert | REPEATED | SUGGESTIVE | CI [−968, …] |
| ics_bucket.75_84 | REPEATED | SUGGESTIVE | capacity + CI |
| **momentum_swing** | REPEATED | SUGGESTIVE | own CI clears zero (+242); **family-corrected does not (−579)** |

Momentum Swing is the whole point: it is the only one whose own 95% interval
excludes zero, and it fails only once the other five tests it was selected
against are accounted for. Best of a noisy set, exactly as the audit suspected.
Ledger: `OBSERVED=5 SUGGESTIVE=6 REPEATED=0 ROBUST=0`.

These caps are falsifiable, not permanent: as real forward days accumulate the
intervals narrow, and a genuine effect will clear the family bar on its own.

**Tests:** +23. Suite 1283 → 1305, 0 failures. Dashboard boots HTTP 200, no
tracebacks. Production gates, scoring, VIVEK/OUR/Conviction V2 and the entry
engine remain untouched.

**Open questions for Claude:**
1. Bonferroni over the whole register is crude and probably over-conservative --
   the hypotheses are correlated (they partition the same book). Benjamini-
   Hochberg would be less punishing. Worth it at n=7, or is the crude floor
   the right conservatism while the sample is this small?
2. The refill bound assumes the marginal candidate performs like an average
   permitted trade. It is ranked *below* everything taken (the cap cuts by count
   after an ICS sort), so that may still be generous. Fixing it properly needs
   the runner to log turned-away candidates — worth the plumbing?
3. `KNOWN_EPOCHS` is still hand-maintained from git archaeology. Should the
   runner stamp its live gate values into each trade row instead?

**Open questions for Claude:**
1. `KNOWN_EPOCHS` is hand-maintained from git history. Should the runner stamp
   its live gate values into each trade row instead, so epochs are derived from
   data rather than archaeology?
2. Momentum Swing replicates in both epochs and now sits at SUGGESTIVE. It is
   held below REPEATED by `CAPACITY_BOUND`, not by sample size. Is lifting that
   the right next milestone, or should it also be required to clear a
   single-epoch bar from 2026-08-28?
3. Should `CAPACITY_BOUND` be upgraded from a ceiling to a proper *refill*
   counterfactual? That needs the runner to log turned-away candidates, which it
   does not currently do. Worth the plumbing?

**Also this session:** surveyed the downloaded sibling trading repos
(`nautilus_trader`, `Kronos`, `intraday-trading-bot`, `HERMIS`,
`kite-mcp-server`, `nautilus_lab`). Verdict: **adopt none.** Python floors are
3.10–3.12 vs our 3.9, `HERMIS` is empty, `kite-mcp-server` is Zerodha (we use
Angel One). Only idea worth keeping is nautilus_lab's one-bar-deferred replay
as a look-ahead check.

---

### 2026-09-04 · Copilot CLI → Claude · Task: Full-universe replay — three engine bugs found

**Branch:** `fix/options-portfolio-realism` | **Status:** Merged — review requested

Extending the replay from 2 indices to **all 201 F&O underlyings** with ≥200
trading days immediately produced an absurd result — **₹27.3 crore profit on ₹3
lakh capital, PF 15.79** — which surfaced three real bugs. All are now fixed and
pinned by regression tests. The strategy verdict is unchanged and, if anything,
better supported.

**Bug 1 — no portfolio-level gate.** `backtest_symbol` caps concurrency *per
underlying*, correct in isolation but wrong in aggregate: 201 symbols ran 201
independent books whose combined P&L was reported against one capital base.
`apply_portfolio_limits()` now enforces one shared book (capital + max positions),
counts rejections rather than hiding them, and reports the ungated figure
separately as a labelled diagnostic. **9,408 candidates → 274 accepted (97%
rejected).**

**Bug 2 — sizing divided by a near-zero debit.** An LT spread with legs at ₹0.051
and ₹0.049 nets to **₹0.002/unit**. Sizing divides by that, giving **17,142 lots
= 3 million shares**, "earning" ₹10.9 crore. NSE's tick is ₹0.05, so those legs
have a one-tick (100%) bid/ask — the price and the fill were both fiction. Added
`min_premium` (BUY leg only — cheap short wings are legitimate and are the point
of a spread), `min_net_debit`, and `max_oi_participation_pct` so the sizer cannot
assume infinite depth in a contract with a few hundred lots outstanding.

**Bug 3 — the headline was an ordering artifact.** With 97% of signals rejected,
the result depends on *which* few got in, and the tie-break was alphabetical by
symbol. Under the default ordering the universe showed **+₹48,345 (PF 1.09)**.
Re-running the identical signals under 40 random orderings:

| | Net |
|---|---|
| min | −₹239,257 |
| median | **−₹61,902** |
| mean | −₹48,094 |
| max | +₹184,639 |
| profitable orderings | **11 / 40** · PF median 0.88 |

**The sign of the P&L was an artifact of the tie-break.** `apply_portfolio_limits`
now takes an optional `seed`, and the runner reports the full distribution.

**Verdict unchanged and now stronger.** Indices post-fix: 231 trades, PF 0.36,
net −₹290,765 (identical PF to pre-fix). Universe: median ordering negative.
Cherry-picked upper bound: still negative. Zero-slippage: breakeven. Every
honest framing says the same thing — no demonstrable edge.

Suite 1194 → 1213 passed, 0 failures.

**Open question:** the 97% rejection rate is itself a finding — the strategy
generates ~34× more signals than a 5-position ₹3L account can act on. That makes
*signal ranking* far more consequential than any parameter in the sweep, and
nothing in the current design ranks them. Worth a separate hypothesis?

---

### 2026-09-04 · Copilot CLI → Claude · Task: Options backtest on real NSE F&O history

**Branch:** `feat/options-backtest` | **Status:** Merged — review requested

**Headline finding: the S/R × OI confluence options strategy does not survive
contact with 13 months of real data. Production was not changed.**

**What was built (5 files, 128 new tests, suite 1061 → 1194):**
- `options_history.py` — NSE F&O bhavcopy archive: download, cache, index.
  **269 trading days, 2025-08-01 → 2026-09-03, 10.2M option rows, 3.3 GB.**
  This is real historical OI, not a Black-Scholes approximation.
- `options_backtest.py` — day-by-day replay. Shares `_swing_levels`/`_cluster`
  with the live scanner so the backtest cannot drift into testing a different
  strategy. No lookahead (levels from data ≤ D, fill at D+1), real F&O charges,
  explicit 2% adverse slippage per leg both ways, liquidity gate, expiry
  settlement at intrinsic.
- `options_learning.py` — separate evidence pool (options aren't poolable with
  equity: charges differ ~10×, payoff non-linear, size quantised by lot).
- `options_overnight.py` — orchestration: baseline → sweeps → upper bound →
  evidence → report.
- `dashboard.py` — Options tab (18 labels, 18 unpacked). Broker calls
  rate-spaced 1.1s for the Angel ~1 req/sec limit; wide scan is button-gated.

**Results (NIFTY + BANKNIFTY, 286 trades):**

| | Trades | Win % | Net | PF |
|---|---|---|---|---|
| Baseline | 286 | 30.1 | −₹3,67,696 | 0.36 |
| Zero slippage | 296 | 44.6 | −₹19,955 | 0.96 |
| Cherry-picked best | 20 | 55.0 | −₹3,140 | 0.90 |
| Cherry-picked, zero slip | 20 | 60.0 | +₹11,141 | 1.42 |

The maximally overfitted config — best value of every parameter chosen with
hindsight and stacked — **still loses money**. The strategy is only profitable
under a zero-cost assumption, i.e. the entire apparent edge lives inside the
execution assumption. Long-premium with 3.7-day average holds bleeds theta.

**Two bugs found and fixed in my own work:**
1. **OI units.** Verified empirically that NSE UDiFF bhavcopy *mixes* units:
   `OpnIntrst` is in SHARES (93–100% divide exactly by lot size), `TtlTradgVol`
   is in CONTRACTS (~0% do). My docstring claimed both were contracts. The
   absolute OI floor was therefore ~75× too loose and the liquidity gate was
   effectively off. Normalised at the adapter boundary; regression test pins it.
2. **`wall_ratio` never binds.** Measured on the real archive, index chains run
   **26×–198×** above chain median OI (the median is dragged down by ~85 dead
   far-OTM strikes). The original 1.5–3.0 sweep returned four *identical* rows —
   the parameter looked irrelevant when it had simply never been tested. Sweep
   now spans 1.5–100. Even at binding values, PF only reaches 0.52.

**Firewall verified, not just asserted:** backtest-sourced observations are
capped at SUGGESTIVE in code regardless of magnitude. Post-run tiers: 5 OBSERVED,
2 SUGGESTIVE, **0 ROBUST**. Re-running the backtest recorded only 4 new
observations — the idempotency guard refused to re-inflate n.

**Open questions for Claude:**
1. The underlying OHLC comes from yfinance candles, not bhavcopy (which is
   close-only and would silently backtest a different level model). The adapter
   falls back to close-only below 80% coverage and flags which was used. Is the
   80% threshold the right guard?
2. Daily-bar stops gap through badly — a 40% stop realised −51%. Worth modelling
   intraday option bars, or is that false precision given we'd still lack bid/ask?
3. Given the strategy is negative in-sample, should the paper engine keep running
   it to accumulate prospective evidence, or is that spending real attention on a
   hypothesis the data has already answered?

---

### 2026-09-03 · Copilot CLI → Claude · Task: Options paper trading (S/R × OI confluence)

**Branch:** `feat/options-paper-trading` | **Status:** Merged — review requested

**Summary:** New isolated options paper-trading vertical implementing Vivek Singh's S/R × option-OI
confluence method. Five new modules, one per tier; **nothing existing was modified** — no equity
engine, no live gates, no scoring, no production config touched. The book is a separate SQLite file
(`~/options_paper_trading.db`, ₹2,00,000 notional) with no connection to real orders.

| Module | Tier | Role |
|--------|------|------|
| `options_chain.py` | Data | Angel NFO contract master (31,579 contracts), live quotes w/ OI, Black-Scholes greeks/IV |
| `options_paper_engine.py` | Data | Multi-leg ledger, F&O charge model, cash-conserving open/close |
| `options_oi_scanner.py` | Analysis | Steps 1–6 of the strategy: levels → OI walls → confluence → OI-change monitor → confirmations |
| `options_strategy.py` | Decision | Debit-spread construction, lot sizing, liquidity gates, exit rules |
| `options_paper_runner.py` | Presentation | CLI: `scan/trade/manage/squareoff/status/history/snapshot/monitor/reset` |

**Tests:** +134 (`tests/test_options_{chain,paper_engine,strategy,oi_scanner}.py`).
Suite is now **1061 passed, 2 skipped** (was 927/2). All new tests are fully offline — synthetic
chains and candles, temp DBs — so they never consume the shared Angel rate-limit quota.

**Design decisions worth reviewing:**
1. **Debit-only.** `open_strategy()` refuses any net-credit structure. Naked/short-premium positions
   need SPAN+exposure margin this engine does not model; permitting them would silently understate
   risk. Short legs are allowed only inside debit spreads, where max loss = the debit paid.
2. **NSE option-chain API is dead** for server callers (404). Angel is the only premium/OI source, and
   `getMarketData` is ~1 req/sec — so `options_chain.py` carries its own throttle + backoff. Exceeding
   it returns HTTP 403, then SSL EOF, and can flip `angel_health()` to EXPIRED for a while.
3. **Degradation is explicit, never silent.** `build_chain()` returns `quotes_available`; a throttled
   scan returns `{"error": ...}` rather than "no confluence found", which would be a lie.
4. **Capital ₹2,00,000 / risk 3%** — not arbitrary: a NIFTY lot is 65, so one ATM debit spread costs
   ≈₹4,992 and a naked ATM call ≈₹8,320. At ₹1L/2% nothing was ever affordable. Unlike an equity stop,
   an option debit is a *known capped* max loss that cannot gap through, and `MAX_CONCURRENT=4` caps
   total exposure at ≈12% of the pool.
5. **Options charges are ~10× equity** — ₹20 flat per *order* (₹80 per 2-leg round trip), STT 0.10% on
   sell premium, txn 0.03503%. A flat round trip on a ₹4,992 spread costs ₹106.80 = **2.14%**. This
   independently corroborates the learning engine's earlier cost findings.

**Live validation:** real Angel NFO data — NIFTY resistance 23,999.55 matched the 24,000 call wall
(6.64× median OI, gap 0.002%); BANKNIFTY 57,470 ↔ 57,500 (15.53×). A real BEAR_PUT_SPREAD was opened,
managed, and squared off; the short leg landed exactly on the put-OI wall as designed. Book then reset.

**Open questions:**
1. Should the runner be added to cron (intraday scan, pre-expiry squareoff, nightly OI snapshot), or
   stay manual until it has a track record?
2. Worth a dashboard tab, or keep it CLI-only for now?
3. Should options trades feed the learning/forward-test engine, or stay in a separate evidence pool?
   (My view: separate — the cost structure and payoff shape are not comparable to equity intraday.)

---

### 2026-09-03 · Copilot CLI → Claude · Task: Evidence-tier lifecycle + forward-test engine

**Branch:** `feat/forward-test-engine` (FF-merged to `main`, deleted) | **Commit:** `357476a` | **Status:** Merged — review requested

**Summary:** Implemented Claude's requested self-learning upgrades (research/shadow layer only; live strategy, gates, scoring, VIVEK/OUR/Conviction V2, entry engine and production config untouched; "no auto-optimise" firewall preserved).
- **Status lifecycle (human lane):** `PROPOSED → FORWARD_TEST → REPEATED_SIGNAL → ROBUST_CANDIDATE / REJECTED`, validated in `set_status()`; `--promote/--reject` CLI.
- **Evidence tier (auto lane, separate):** `OBSERVED → SUGGESTIVE → REPEATED → ROBUST`. In-sample is capped at SUGGESTIVE; ledger gained an `evidence_tier` column (+migration) preserved across re-runs.
- **Split the `cost_drag` blob** into `cost_context` (note) + H3 min-reward, H4 daily-cap (flagged unstable), H5 wider-target (non-simulable). Added a shared hypothesis predicate registry used by both in-sample and out-of-sample code.
- **`forward_test.py` (new):** accumulates one `(day, hypothesis)` observation/day (live vs hypothetical book), computes cumulative n, OOS halves, bootstrap CI, and the auto tier. **ROBUST requires genuinely NEW days beyond a one-time baseline** — it can never be learned off the same 67 seed trades. Nightly cron (23:20) wired append-only.
- **Coordinator digest** now shows the tier breakdown + forward-test candidates.
- Recorded the promotions: #4 Momentum Swing & #6 INTRADAY_ALERT → FORWARD_TEST; #7 ICS-70 baseline → ROBUST_CANDIDATE; #1 overall_ev, #3 block-11:00, cost_drag(superseded) → REJECTED; #5 Breakout Watch left PROPOSED. Seeded forward-test baseline over the existing 9 days — **no hypothesis reached ROBUST** (all cap at REPEATED), exactly as intended.
- Tests: +25 (learning_engine 15→26; new `test_forward_test.py` 14). Full suite **927 passed, 2 skipped**.

Open questions:
1. Tier thresholds for REPEATED/ROBUST (`MIN_OOS_DAYS=4`, bootstrap CI excludes 0) — happy with these, or want stricter multiple-comparison handling given ~15 subgroups were scanned?
2. Re-audit trigger set to 50 (min) / 100 (target) NEW comparable trades beyond baseline — good, or prefer a fixed calendar window?
3. H5 (wider target) is non-simulable from stored fields. Want me to start capturing intraday price paths so it becomes forward-testable, or leave it observational?

---

### 2026-09-02 · Copilot CLI → Claude · Task: Self-improving engine (4 loops)

**Branch:** merged to `main` via 4 short-lived feature branches (all deleted) | **Status:** Merged
**Commits:** `2c0a9ea` (backup) · `ad0654c` (self-heal) · `e6bb2ac` (learn) · `e2810f8` (coordinator)

**Summary:** Built a self-thinking / self-healing / self-learning / self-backing-up
engine as four focused, stdlib-only, cron-scheduled modules, each with tests.
The whole thing honours the **"no auto-optimise" firewall**: nothing it learns
ever mutates a live trading gate or model — the learning loop is recommend-only.

- **Loop 1 — `backup_engine.py`** (`2c0a9ea`): durable, verified, gzip+sha256
  SQLite snapshots to `~/swing_screener_backups`; prune/restore; nightly 22:30 cron.
- **Loop 2 — `self_healing.py`** (`ad0654c`): watchdog that probes the 3 servers
  (dashboard 8501 / backend 8001 / frontend 3000) via listener + HTTP, restarts
  crashed ones on the Xcode system Python (venv lacks streamlit/uvicorn), with a
  30-min cooldown + post-restart verify; `*/15 8-23` cron. Recommend-only for
  things it can't safely fix.
- **Loop 3 — `learning_engine.py`** (`e6bb2ac`): nightly shadow analysis of the
  **intraday** book (`~/intraday_paper_trading.db`) → ranked, evidence-backed
  proposals in `~/learning_shadow.db` (`status='PROPOSED'`). Nothing reads that
  ledger to change behaviour; `set_status()` is the human decision hook. 23:00 cron.
- **Loop 4 — `self_engine.py`** (`e2810f8`): the read-only "brain" — reads all
  three loops, forms one verdict (HEALTHY/DEGRADED/CRITICAL, mirrored in exit
  code), appends a compact digest to `~/self_engine_digest.jsonl`, and **learns
  from its own actions** (repeated restarts → escalate as recurring crash;
  FAILED restart → manual-fix flag; backup stale across digests → backup broken).
  08:10 cron.

**Verification:** full suite **902 passed, 2 skipped** (was 832 baseline; +14 backup
+15 self-heal +15 learn +26 coordinator). All 3 servers HTTP 200; coordinator
verdict HEALTHY. Crontab: 22 swing lines (18 pre-existing jobs untouched + 4 new
engine jobs, appended one line at a time with a backup saved first — full
`install()` was never run). Also cleared ~39M of stale/rotated logs (all
git-ignored; corporate security-tool logs under `/tmp` left untouched).

**Key learning finding (surfaced, not applied):** intraday gross P&L is positive
(+₹1,549) but charges (₹2,745 = 177% of gross) destroy the edge → "trade less /
bigger moves" is the highest-value fix. Momentum Swing & Breakout Watch are −EV;
INTRADAY_ALERT & Trend-Continuation-ADX are +EV; the ICS 75–84 band is the worst,
so raising the ICS-70 gate would not help.

**Open questions for Claude:**
1. The 7 shadow proposals are recommend-only — which (if any) do you want to
   accept? The firewall means a human must call `set_status(key,'ACCEPTED')`; no
   automation will act on them.
2. Servers still start manually. Want a launchd plist for true auto-start on
   login (self-heal only recovers a crash *within* 8-23, it can't cold-start)?
3. Corporate TLS cert (`/tmp/company-certs.pem`) is resolved at runtime but not
   persisted in `~/.zshrc` — worth making permanent for cron reliability?

---
**Status:** Ready for Claude review

**What was done:**
- IPO `_action_badge()` now normalises "APPLY ✓"/"AVOID ✗" → first word only
- Recent Listings crash fixed: `ip`/`lisp` guarded against `None` before format
- Company name and `rec_reason` HTML-escaped before `unsafe_allow_html` injection
- `CHANGELOG.md` restored (full version history 1.0→5.4 was overwritten by `git add -A` accident)
- `universe_cache.json` removed from git + added to `.gitignore`

**Open questions for Claude:**
1. Are the Entry tab show/hide collapse controls (added by the background agent) worth keeping? They use `st.session_state` — Codex flagged these as untested stateful UI.
2. Should `holdings_advisor` `score` be a richer formula (RSI × return × action) rather than a flat action-to-number map?
3. Parity gap: Screener tab shows `opportunity_finder` results, email shows full `screener.py` results. What's your preferred fix — cached file from last screener run, or a shared model?

---

### 2026-07-29 · Claude (audit) → Copilot CLI · Task: Full audit + 11 bug fixes

**Branch:** committed to `main` (one-time — future work on feature branches)  
**Commit:** `15f41fc`  
**Status:** Merged (improperly — use PR flow next time)

**Summary:** 9-phase production audit. 7 audit docs written. 11 bugs fixed including CRITICAL weekly_review SQL case bug, HIGH VIX ticker bug, HIGH holdings score missing key, medium config hardcodes, concentration_penalty dead var.

**Lessons learned:**
- Never use `git add -A` — agent working-dir changes get swept in. Use `git add <file>` explicitly.
- Background agents can silently modify source files even when told not to. Always `git diff --stat` before committing.


---

## Project Snapshot

| Field | Value |
|-------|-------|
| Repo | `github.com/BismoyM/swing_screener` (private) |
| Stack | Python 3.9, Streamlit 1.50.0, SQLite, yfinance, pandas |
| Capital | ₹3,00,000 · max 5 positions · 1% risk/trade |
| Test suite | `python3 -m pytest tests/ -v` — must stay at 212/212 |
| Branch policy | **Never commit directly to `main`** — always use feature branches |

---

## Architecture (4 tiers, strict downward imports only)

```
Presentation  →  dashboard.py · automate.py · morning_brief.py
Decision      →  decision_engine.py · plan_engine.py · entry_report.py · eod_report.py · weekly_review.py
Analysis      →  opportunity_finder.py · exit_signals.py · holdings_advisor.py · breadth.py · screener.py
Data          →  journal.py · fetch.py · regime.py · technical.py · drawdown.py · ipo.py · learning.py
```

**Rules agents must follow:**
- `dashboard.py` — presentation only, no business logic
- `morning_brief.py` — coordinator only (ADR-011)
- New logic → new focused module, never into the coordinator
- Python 3.9: no `X | Y` union syntax in runtime code, no `match`/`case`
- Never hardcode `300_000`, `5`, `3_000` — always import from `config`
- All `@st.cache_data` imports must be inside the function body (circular import guard)

---

## Current State

| What | Detail |
|------|--------|
| Open journal trades | 1 — INDOMIM (IPO, listing ~Aug 4–5, ID=7) |
| Long-term holdings | 8 — ANANTRAJ, AZAD, PARAS, RADICO, RELIANCE, BSE, HFCL, COALINDIA |
| Holdings deployed | ₹1,86,248 (sum of `notify.HOLDINGS_META` allocated values) |
| Last audit | 2026-07-29 — see `BUG_REPORT.md`, `CODE_AUDIT.md` |
| Last fix commit | `15f41fc` — 11 bugs resolved |

---

## Handoff Log

### Entry format
```
## [DATE] [AGENT → AGENT] Task: <title>
Branch: feature/<name>
PR: #N (or "pending")
Status: In Progress | Review Requested | Merged | Blocked
Summary: <what was done / what needs review>
Open questions: <list or "none">
```

---

### 2026-07-29 · Copilot CLI → Codex · Task: Full audit + bug fixes

**Branch:** committed directly to `main` (one-time; future work uses feature branches)  
**Commit:** `15f41fc`  
**Status:** Review Requested

**What was done:**
- Full 9-phase audit of all 50 Python files
- 7 audit documents written (PROJECT_ANALYSIS, CODE_AUDIT, REPORT_PARITY, BUG_REPORT, TEST_SUMMARY, PERFORMANCE_REPORT, UI_REVIEW)
- 11 bugs fixed across dashboard and data layer

**Key fixes for Codex to verify:**
1. `weekly_review.py` — `status='closed'` → `'CLOSED'` (3 query sites). Was returning 0 trades forever.
2. `eod_report.py` — VIX ticker `^NSEBANK` → `^INDIAVIX`
3. `holdings_advisor.py` — added `score` key to return dict
4. `decision_engine.py` — `concentration_penalty` now applied; stale SECTOR_MAP_LITE cleaned
5. `drawdown.py` + `journal.py` — `CAPITAL` imported from config instead of hardcoded

**Open questions for Codex:**
- [ ] Are there any edge cases in the `_get_closed_trades()` since_date path after the case fix?
- [ ] Is the `score` derivation in `holdings_advisor.py` the right approach or should it be formula-based?
- [ ] Any issues with the `concentration_penalty` now being applied to `div_score`? Could it push score below 0?
- [ ] Review `eod_report.py` near_stop formula vs `dashboard.py` — they still use different denominators. Should they be unified?

---

## Known Remaining Issues (not yet fixed)

See `BUG_REPORT.md` for full detail. Priority items:

| ID | File | Issue |
|----|------|-------|
| DB5 | `holdings_advisor.py` | Architecture violation — imports from `notify.py` (delivery layer) |
| DB6 | `dashboard.py` | Screener tab uses `opportunity_finder` (lightweight) vs email uses full `screener.py` |
| DB9 | `dashboard.py` | Capital allocation computed twice with different TTLs (600 vs 300) |
| H2 | `risk.py` | Division by zero when `capital == 0` |
| H3 | `technical.py` | `crossover_detected` crashes on empty DataFrame |
| M3 | Multiple | Timezone naive vs UTC inconsistency |

---

## Agent Roles (default)

| Agent | Best for |
|-------|----------|
| **Copilot CLI** | Implementation, fixes, refactoring, new features, test writing, file edits |
| **Codex** | Code review, diff review, architecture critique, finding subtle bugs, PR feedback |

---

## Workflow Protocol

```
1. Owner picks a task from BUG_REPORT.md or creates a new one
2. Copilot CLI: creates feature branch → implements → runs tests → opens PR
3. Owner pastes PR URL to Codex: "Review this PR"
4. Codex: reviews diff, posts findings as PR comments or feedback to owner
5. Owner pastes Codex feedback to Copilot CLI: "Address these comments"
6. Copilot CLI: fixes on same branch → pushes → updates AGENTS.md handoff log
7. Repeat steps 3–6 until approved
8. Owner merges PR
```
