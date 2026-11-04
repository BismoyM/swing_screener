# Gamma Lab — Independent Audit

**Phase 19 deliverable.** RESEARCH TIER. No production code was reviewed,
changed or touched by anything in this document.

## How this audit was performed

After the implementation and the first full backtest were complete, a
**separate audit agent** was given the code, the data and the results, and was
asked to attack them. It did not make any of the original implementation
decisions. It was explicitly instructed to look for reasons the result might be
wrong **in both directions** — including the possibility that bugs were
suppressing a real edge — and to treat `skip_if_stop_above_entry` as a
suspected cherry-pick.

It ran its own read-only replays of the engine rather than reasoning from the
source alone, which is why several findings below carry measured rupee impacts.

## Audit conclusion (verbatim summary)

> No CRITICAL finding was identified that plausibly turns this daily adaptation
> into the published 77.56% win-rate / 3.84 PF / +3,742.6% result. However,
> several HIGH-severity correctness defects make the reported ending capital,
> trade count and drawdown unreliable. The most important is direct future-P&L
> leakage in portfolio sizing.

That distinction matters and is preserved throughout: the **direction** of the
conclusion survived the audit, but several **reported numbers did not**, and
those numbers were regenerated after the fixes below.

---

## Findings and resolutions

Severity is the auditor's. "Fixed" means the code changed, the tests changed,
and the full battery was re-run from scratch with caches invalidated.

### HIGH — 1. Future exit P&L was used to size trades entered before that exit

`run_portfolio()` did `equity += net` at the moment a trade was *entered*,
using that trade's eventual exit P&L. Every later candidate — including ones
entering the same session, before the first had closed — was sized from an
equity figure embedding an outcome not yet known. The auditor's independent
event-timed replay moved the headline from 498 trades / ₹44,012 to ~592 trades
/ ₹20,606.

**Status: FIXED.** `run_portfolio()` is now an event loop. Per session it
(1) settles only positions whose exit date is strictly earlier, (2) computes
one frozen pre-entry NAV, (3) sizes and fills every entry for that session
against that NAV while debiting premium from cash, (4) records end-of-session
NAV. Locked by `test_sizing_never_uses_future_exit_pnl`.

### HIGH — 2. Capacity limits selected trades by alphabetical symbol order

Candidates were sorted `entry_date, symbol, strike`, so when a daily or
concurrency cap bound, alphabetically earlier symbols won. Across 100
randomised tie-break orders the auditor measured unit PF from **0.710 to
0.878**, and for fixed-risk sizing net P&L from **−₹80,001 to +₹83,322** with
4/100 orderings profitable. The *sign* of the capital result was an artefact of
alphabetical ordering.

**Status: FIXED, and the residual uncertainty is now reported rather than
hidden.** Added `entry_rank` (default `volume` — most liquid first, using only
pre-fill information). A new `[ordering]` battery block reports all named
rankings plus randomised bounds. Locked by
`test_entry_rank_changes_which_candidate_survives_a_cap`.

### HIGH — 3. "Fixed risk 2%" usually took substantially more than 2% risk

`allow_single_lot` permitted one lot whenever its risk was under
`max_trade_risk_pct` (5%). The auditor measured **339/498 headline fills
(68.1%) exceeding 2% risk**, reaching 4.997%. The model was not what its name
said.

**Status: FIXED.** The sizing block now reports
`fixed_risk_strict_2pct` (`allow_single_lot=False`) and
`fixed_risk_1lot_upto_5pct` as separate, honestly named models, and each trade
records `risk_pct_of_nav` and `over_risk_budget`. Locked by
`test_strict_fixed_risk_never_exceeds_risk_budget`.

### HIGH — 4. The one- and two-day exits were each one session too late

The entry bar is `j=0` but the time exit fired at `j >= hold`, so `stop_1d`
exited on the *second* session and `stop_2d` on the *third*. `stop_only` was
also identical to `stop_2d` because it assigned `hold = max_hold_days = 2`.

**Status: FIXED.** Exit now fires at `j + 1 >= hold`; `stop_only` is genuinely
stop/expiry-only (`hold = None`). The existing test had **encoded the bug**
(`dates[3 + hold]`) and was corrected with a comment explaining why, plus a new
`test_stop_only_variant_ignores_time_limit`.

### HIGH — 5. Expiry exits used a stale close instead of settlement value

Expiry exits used the bhavcopy `close`, which on expiry day is the last
*traded* premium and can be hours stale. The time-exit test also ran *before*
the expiry test, so some expiry-day trades were mislabelled `time_2d`. The
auditor found **41 non-stop headline exits on expiry day** and revaluing them
at intrinsic changed gross P&L by about **−₹17,506** (example: JUBLFOOD closing
at ₹10.63 against intrinsic ≈₹2.19).

**Status: FIXED.** Expiry is now tested **before** the time exit, and
`expiry_settle_mode="intrinsic"` settles at `max(0, S−K)` / `max(0, K−S)`
against the underlying settlement price. A new `[expiry]` battery block reports
`intrinsic` vs `close` side by side. Locked by two new tests.

**Not fixed — declared instead:** Indian **stock** options are *physically*
settled. A position carried into expiry incurs delivery obligations, margin and
exercise STT that this model does not simulate. See the report's limitations.

### HIGH — 6. Max drawdown was computed on a pseudo-equity path

`summarise()` used an entry-ordered `equity_after` column that embedded finding
1's prematurely realised P&L, while `equity_curve()` used exit-date cumulative
P&L — two different paths. Neither marked open positions to market. The auditor
measured −87.56% reported vs ≈−92.25% from the exit-ordered series.

**Status: FIXED.** `simulate_trades()` now records a per-session `mtm` mark for
every bar held; `run_portfolio()` emits a daily NAV series (cash + marked open
positions); `summarise(nav=...)` computes drawdown from it and reports
`drawdown_basis` so the basis can never be silently ambiguous again. Locked by
`test_nav_series_marks_open_positions_daily` and
`test_equity_after_follows_exit_chronology`.

### HIGH — 7. The OI-wall denominator was polluted by the whole strike chain

The median OI was taken across *every* positive-OI strike before the
"around the level" filter, and `chain_width` was never used. Far-OTM strikes
dragged the denominator down, so ordinary near-the-money strikes looked like
6x walls: the auditor measured a **median emitted wall ratio of 6.74**, with
**87.4% at least 3x** the chain median — meaning the advertised 1.25–3.0
sensitivity sweep barely bound at all.

**Status: FIXED.** The reference population is now the ±`chain_width` strikes
nearest the level (or ATM), so the ratio is local and the sweep binds.

### HIGH — 8. OOS and walk-forward were not untouched validation

The split is mechanically causal, but structural decisions (the wall-ranking
change, the stop-skip rule) were made *after* observing full-sample behaviour.
The four "walk-forward" folds perform no rolling fit — they are disjoint time
slices of one globally developed rule set.

**Status: FIXED (labelling).** The report now states plainly that no parameter
was ever numerically fitted, that structural choices nonetheless saw the whole
sample, and that the folds are **temporal stability slices**, not a rolling
walk-forward optimisation. This is the one finding that cannot be fixed by
code — only by a genuinely future period.

### MEDIUM — 9. The stop-skip rule was broader than its justification

The comment said "skip when the swing low is at/above entry" but the code
skipped when `swing >= entry_fill * 0.95`, also discarding valid stops sitting
1–5% below entry. Of 526 setups admitted when the flag was disabled, 379 had a
genuinely broken swing, 129 had no swing, and **18 were excluded only by the 5%
floor**. Excluding all 526 raised unit WR from 24.55% to 26.99%.

**Status: FIXED.** The test is now `swing >= raw_entry` against the raw
next-day open. Skip reasons are counted separately (`no_swing`,
`swing_above_entry`). **This bias ran in the direction that flattered the
result and is called out in the report's conclusion.**

### MEDIUM — 10. Stop fills were optimistic when price gapped through

A low-trigger stop always filled exactly at `stop`, with no slippage and no gap
handling. The auditor found **15/402 stop exits opened below the stop**, median
gap ≈19.2%, worth about **₹10,100**.

**Status: FIXED.** Stops now fill at `min(stop, open)` and, like every other
exit, cross the spread via the configured slippage.

### MEDIUM — 11. The dated statutory cost schedule was factually wrong

The two-tier table conflated separate changes and omitted the exchange
transaction-charge steps.

**Status: FIXED.** Four-tier schedule: option STT 0.0500% → **0.0625%
(2023-04-01)** → **0.1000% (2024-10-01)**; NSE exchange charge 0.0530% →
0.0500% (2023-04-01) → 0.0495% (2024-04-01) → **0.03503% (2024-10-01)**. Both
sides of every boundary are regression-tested.

**Deliberately NOT applied:** the auditor also reported an option-STT rise to
0.15% effective 2026-04-01. That boundary could not be independently verified
here, so it is omitted and the omission is declared. This makes 2026 costs a
mild *under*-estimate — the conservative direction for a claim being tested.

### MEDIUM — 12. Futures-rescaled highs/lows are unvalidated proxies

Pre-2024 intraday extremes come from near-month futures rescaled by the daily
`spot_close / futures_close` ratio. Only *close* error was validated (median
0.153%); the high/low geometry that drives every pivot, touch count and ATR was
not. Errors of 0.5–1% are material against a 0.75% clustering threshold.

**Status: NOT FIXED — mitigated and declared.** NSE publishes no historical
underlying OHLC in this archive, only `UndrlygPric` (a close) from 2024. The
report's §19c re-runs the entire study on **2024–2026 only**, where the close is
published, and the conclusion is unchanged. That bounds the risk without
pretending the high/low geometry was verified.

### MEDIUM — 13. Daily GCD is not a reliable lot-size estimator

`process_day()` infers the lot per symbol/expiry *per day*, so the result is
`true_lot × gcd(observed contract counts)` and sparse chains can return a
multiple. The data contains spurious values (NIFTY 150 where the lot was 75).

**Status: NOT FIXED — declared, with the blast radius measured.** The auditor
verified that **all 3,560 emitted candidates had the same inferred lot on both
their signal and prior-OI bars, and their OI percentage changes matched the raw
shift**, so no headline corruption was demonstrated. All signal logic is
ratio-based and therefore unit-invariant; the exposure is confined to position
sizing and absolute OI floors. Fixing it properly needs the dated NSE contract
master, not better inference, and re-ingesting 22.95M rows was not justified by
a demonstrated impact of zero.

### MEDIUM — 14. Candidate caches were not tied to code, data or symbol list

The cache key hashed selected config fields only, so a result could silently
reuse candidates produced by older signal code. Custom universes were keyed as
`sym<N>`, so two different symbol lists of equal length collided. The placebo
seed also mixed in Python's process-salted `hash()`, making placebos
non-reproducible.

**Status: FIXED.** The fingerprint now hashes the source of `signals.py`,
`backtest.py` and `data.py`, plus the sorted symbol list and universe. The
per-symbol RNG uses a stable MD5-derived seed. All caches were deleted and
regenerated for the final run.

### MEDIUM — 15. CAGR, sessions and bootstrap intervals were not comparable

CAGR ran from first entry to last exit (over-annualising by dropping idle
time); `sessions` meant unique *entry* dates yet was compared against the
claim's total-session count (269 vs the true 1,410 in period); the bootstrap
resampled trades as IID despite same-day and overlapping dependence.

**Status: PARTIALLY FIXED.** CAGR now annualises over the configured study
period and reports `cagr_basis`. `active_entry_days`, `trades_per_active_day`
and the true market-session count are now reported as distinct quantities, and
the report's §26a addresses the session comparison directly. **The IID
bootstrap is NOT fixed** — the published confidence intervals are therefore
likely too narrow, which is declared in the report. It affects interval width,
not the point estimate.

---

## Checks the audit confirmed as correct

These were independently verified and found sound, and are recorded because a
one-sided list of defects would misrepresent the review:

- **Fractal pivot look-ahead is correctly controlled.** Both `levels_asof()`
  and `_levels_from_pivots()` require `pivot_index + k <= decision_index`.
- **OI and volume lags are correctly grouped and sorted.** 3,559/3,560
  candidates drew prior OI from the immediately preceding session.
- **Entry timing is causal** — next global session's option open, with
  missing-next-session contracts rejected.
- **The option stop history is sliced correctly** (`trade_date < entry_date`).
- **Regime construction is causal** — Supertrend through D, applied at D+1.
- **No survivorship filter is applied.** `min_days` is ignored; delisted
  symbols remain on their historical dates.
- **OI units are handled coherently**; candidate OI changes matched raw shifts.
- **Profit factor is correctly computed from net-of-cost P&L**, and the
  `capital_bound=False` suppression of ROI/CAGR/DD in unit mode is sound.
- **No sensitivity winner is auto-selected** — the sweeps are descriptive.

## Net effect of the audit on the conclusion

Findings 1, 4, 5, 7, 9 and 10 all changed measured results, in **both**
directions: the corrected OI-wall denominator and corrected exits *improved*
the win rate materially, while the event engine, gap-aware stops, intrinsic
expiry settlement and full slippage *worsened* P&L. The final numbers in
`GAMMA_BACKTEST_REPORT.md` are the post-fix ones.

The verdict did not change. No variant reached a profit factor of 1.0 before or
after the fixes, and the gap to a claimed 77.56% win rate with a 3.84 profit
factor was never close enough for any of these defects to explain it.

Two biases are known to remain and are declared rather than netted off:

1. `skip_if_stop_above_entry` removes setups already moving against us, which
   flatters the result.
2. Entry is delayed to the next session's open. This was assumed to penalise
   the result, and was described that way in earlier drafts. **The evidence
   does not support it.** The `lookahead_probe` variant removes the delay by
   filling at the signal day's own close — an impossible fill — and the profit
   factor *falls* from 0.74 to 0.35. The option is typically already extended
   when a daily signal completes, and it mean-reverts overnight. The direction
   of this bias is therefore genuinely unknown at daily resolution, not merely
   unquantified.

Quantifying either properly requires the intraday data that does not exist.
The first is known to flatter the result; the second is now of unknown sign.
Neither is netted off.
