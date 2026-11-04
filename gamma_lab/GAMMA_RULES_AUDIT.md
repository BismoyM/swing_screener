# GAMMA MOVE STRATEGY — RULES AUDIT (Phase 4)

Research tier. Isolated from production.

Purpose: separate what the source **actually specifies** from what this
implementation **had to decide** in order to run at all. Nothing in the
"operational" section may be described anywhere as something the source
stated.

---

## A. Explicit source rules — implemented as stated

| # | Rule as stated | Where implemented | Faithful? |
|---|---|---|---|
| 1 | Identify important support/resistance on the underlying | `signals.swing_levels`, `levels_asof` | Concept yes; the definition of "important" is ours (§B1) |
| 2 | Stock must be **near** the level, not mid-range | `backtest.signals_for_symbol`, `near_level_pct` gate | Concept yes; the distance is ours (§B2) |
| 3 | Check OI around that price level | `signals.oi_walls(around=level)` | Yes |
| 4 | High-OI strike **around** the level, not necessarily one strike | `wall_search_pct` window + `max_walls_scanned` | Yes — multiple strikes around the level are examined |
| 5 | At resistance use CALLs | `("CE", "resistance")` pairing | Yes |
| 6 | At support use PUTs | `("PE", "support")` pairing | Yes |
| 7 | Wait for confirmation, do not enter immediately | entry requires the full triad, then fills next session | Yes (and necessarily stricter — see §C1) |
| 8 | Confirmation = OI decline **+** abnormal volume **+** price move | `confirm_oi_decline` ∧ `confirm_volume_vs_baseline` ∧ `confirm_price`, all required | Structure yes; all three thresholds are ours (§B3–B5) |
| 9 | 15-minute option chart | **NOT IMPLEMENTABLE** | **No — see §C1. This is the central deviation.** |
| 10 | Stop = previous swing low of the option itself | `signals.option_swing_low` | Concept yes; swing definition is ours (§B6) |
| 11 | Move expected within 1 day, at most ~2 | `exit_variant` ∈ {stop_1d, stop_2d}, reported separately | Yes |
| 12 | More effective after ~15 days of the contract have passed | `min_dte`/`max_dte` window | Interpretation — see §B7 |
| 13 | Market-cycle alignment matters; Supertrend mentioned | `regime.py` (Supertrend + EMA stack) | Concept yes; settings and the alignment rule are ours (§B8) |
| 14 | Mechanism = rapid option move on OI unwinding | the setup as a whole | Descriptive, not a testable parameter |

### Explicitly absent from the source — and deliberately left absent

- **No profit target.** The ~2x/3x figures in the examples are *outcomes*, not
  rules. `config.target_pct` is `None` and is never set. No target variant is
  run, because inventing one and labelling it "the strategy" would be
  fabrication.
- **No position-sizing rule.** See §B9.
- **No compounding rule.** See §B9.
- **No universe definition.** See §B10.

---

## B. Undefined / ambiguous — decisions this implementation had to make

Each of these is a number the source never gave. Each lives in `config.py`,
is tagged in `PARAM_PROVENANCE`, and — where practical — is varied in the
sensitivity block so the reader can see whether the conclusion depends on it.

### B1. What makes a support/resistance level "important"

- **Source says:** "an important support or resistance level".
- **Decision:** fractal swing pivots with half-width `pivot_k = 3`, clustered
  within `level_cluster_pct = 0.75%`, requiring `level_min_touches = 2`
  (i.e. "important" = retested at least twice), searched over
  `level_lookback = 120` sessions.
- **Alternatives not chosen:** volume profile, round numbers, prior
  day/week/month extremes, VWAP bands, Fibonacci levels. Any of these could
  legitimately be called "important levels" and would produce a different
  trade set.
- **Sensitivity tested:** no (structural, not a scalar).

### B2. How near is "near"

- **Source says:** "the stock should be near that support/resistance".
- **Decision:** `near_level_pct = 1.5%` of spot.
- **Sensitivity tested:** yes — 1.0 / 1.5 / 2.0 / 3.0.

### B3. What makes OI "high" / a wall

- **Source says:** "the important/high-OI strike".
- **Decision:** strike OI ≥ `wall_ratio = 1.5` × the median OI of that option
  type across the chain, searched within `wall_search_pct = 2.5%` of the level,
  scanning up to `max_walls_scanned = 5` strikes, strongest first.
- **Non-obvious sub-decision:** the wall is ranked on the **previous
  session's** OI, not the current session's. Ranking on current OI is
  self-contradictory — a strike that has just shed 30% of its OI is by
  construction less likely to still be the largest — so the wall test and the
  unwind test cancel each other and almost nothing qualifies. This was
  observed empirically (141 wall candidates → 5 survivors on NIFTY) before the
  logic was corrected. Both orderings use only past data; this one is the
  coherent one.
- **Sensitivity tested:** yes — `wall_ratio` 1.25 / 1.5 / 2.0 / 3.0.

### B4. What rate of OI decline counts as "unwinding"

- **Source says:** "OI declining/unwinding". No rate.
- **Decision:** `oi_decline_pct = 15%` session-over-session on the wall strike.
- **Sensitivity tested:** yes — 10 / 15 / 20 / 25 / 30.

### B5. What volume is "abnormal"

- **Source says:** "increased/abnormal option volume/activity".
- **Decision:** `volume_mult = 2.0` × the contract's own trailing 20-session
  mean volume (shifted one bar, minimum 3 observations).
- **Sensitivity tested:** yes — 1.5 / 2.0 / 2.5 / 3.0.

### B5b. What price movement is "corresponding"

- **Source says:** "corresponding price movement". No magnitude.
- **Decision:** `price_move_pct = 0.30%` of the underlying, in the setup's
  direction (up for CALL/resistance, down for PUT/support).

### B6. How to compute the option's "previous swing low"

- **Source says:** "previous swing low of the particular option being traded"
  — on a 15-minute chart.
- **Decision:** on **daily** option bars (15-minute is unavailable), the most
  recent confirmed fractal low with `stop_swing_k = 2` over
  `stop_swing_lookback = 10` bars, bounded to [`stop_min_pct` 5%,
  `stop_max_pct` 60%] of the entry premium.
- **Additional decision — undefined case:** if the option is already trading
  **at or below** its previous swing low when the entry would fill, the
  source's stop level has already broken and the rule is undefined. Such
  trades are **skipped** (`skip_if_stop_above_entry = True`).
  This was not cosmetic: before this rule, those entries were silently clamped
  to an artificially tight ~10% stop, which manufactured same-day losses the
  described strategy would never have taken. ~40% of trades were affected.

### B7. Operationalising "after ~15 days of the contract have passed"

- **Source says:** more effective after roughly 15 days of the
  contract/month, i.e. the final 1–2 weeks before expiry.
- **Decision:** `min_dte = 1`, `max_dte = 15` days to expiry, restricted to
  the nearest expiry satisfying the window (`use_nearest_expiry = True`).
- **Ambiguity acknowledged:** "15 days of the contract have passed" could mean
  calendar days since the contract's *listing* rather than days remaining.
  For a standard monthly cycle the two readings largely coincide; for weekly
  contracts they do not. The days-remaining reading was chosen because it is
  the one that generalises across both.

### B8. The market-cycle filter

- **Source says:** market cycle matters; Supertrend is *mentioned* as one
  possible way.
- **Decision:** Supertrend(`period = 10`, `mult = 3.0`) on NIFTY, combined
  with a 21/50 EMA stack; BULL = both up, BEAR = both down, SIDEWAYS =
  disagreement. Alignment is **permissive**: a CALL is blocked only in an
  outright BEAR tape, a PUT only in an outright BULL tape; SIDEWAYS permits
  both.
- **Note:** the repository contained **no Supertrend implementation**, so one
  was written from scratch in `regime.py` and unit-tested for causality.
- **Reported both ways:** filter on and filter off.

### B9. Position sizing and compounding

- **Source says:** nothing at all.
- **This is decisive for the ₹1L → ₹38.42L claim.** That headline figure is a
  function of the sizing/compounding rule at least as much as of the signal,
  and no sizing rule is specified anywhere in the source. Any ending-capital
  figure — the claim's or ours — is therefore **not a property of the
  strategy** but of an unstated money-management overlay.
- **Decision:** four labelled models, reported separately and never blended:
  `unit` (1 lot, path-independent — used for all variant comparisons),
  `fixed_capital`, `fixed_risk` (2% of equity), `compounding` (25% of equity
  deployed).

### B10. Universe

- **Source says:** nothing. Examples reference stocks and indices generically.
- **Decision:** all 304 F&O symbols with option data in the period, subject to
  liquidity floors (`min_volume_lots = 50`, `min_oi_lots = 100`,
  `min_option_price = ₹2`) and a `max_volume_participation = 2%` fill cap.

---

## C. Operational necessities — forced by data, not by the source

### C1. Entry timing — the most consequential deviation

- **Source:** 15-minute chart; enter on confirmation.
- **Reality:** OI is published **once per day, after the close**. The
  confirmation described (OI declining) cannot be observed intraday from any
  historical archive.
- **Decision:** signal on session D's published data → **fill at session
  D+1's open** (`entry_delay = 1`).
- **Why this is not optional:** using session D's OI to enter during session D
  is look-ahead bias. It is the single most common way a backtest of this kind
  manufactures an inflated win rate.
- **Cost of the deviation:** by the next open, much of the rapid move the
  strategy targets has already happened. The daily adaptation therefore
  systematically enters *after* the gamma move rather than during it. This
  biases results **downward** relative to a correctly-executed intraday
  version, and that must be weighed when reading the conclusion.
- **Measured directly:** the `lookahead_probe` switch deliberately fills at
  session D's close instead, quantifying exactly how much return this one
  error would manufacture. Reported in the placebo block.

### C2. Intrabar path is unknowable

- Daily bars cannot say whether the stop was hit before or after a favourable
  excursion.
- **Decision:** report **both bounds** — `stop_trigger = "low"` (a stop order
  resting in the market; conservative) and `stop_trigger = "close"` (only a
  close below the stop exits; optimistic). The true result lies between them.
- This is not a minor distinction: measured on this dataset, the median liquid
  NIFTY option session has a **low 27% below its own open**.

### C3. No bid/ask exists in the bhavcopy

- **Decision:** adverse slippage on both legs, default 2% of premium, reported
  separately from statutory charges, and swept at 0 / 1 / 2 / 3 / 5%.

### C4. Underlying spot is absent before 2024

- **Decision:** put-call-parity reconstruction on settlement prices
  (nearest expiry, 5 ATM strikes; median error 0.153%). See `GAMMA_RESEARCH.md` §3.4.

### C5. OI is unsigned

- Falling call OI is equally consistent with shorts covering (the strategy's
  reading) and longs liquidating. The archive carries no buy/sell attribution.
- **No decision can fix this** — it is a limit on the strategy's premise, not
  on the test. Recorded here so it is not mistaken for an implementation gap.

---

## D. Interpretations deliberately NOT made

| Tempting shortcut | Why it was rejected |
|---|---|
| A 2x or 3x profit target | The source states no target; the examples are outcomes. Adding one would be inventing the strategy's most important exit rule. |
| Tuning thresholds until results approach the claim | Explicitly forbidden, and would destroy the study's only value. |
| Reconstructing intraday OI from daily data | Fabrication. Intraday OI is not recoverable. |
| Using today's option chain as a proxy for historical OI | Look-ahead and fabrication. |
| Dropping the loss-making years | Concealment. All years are reported. |
| A composite "gamma score" | The source describes three explicit conditions; a blended score would be a different, unfalsifiable strategy. |
| Calling SIDEWAYS-only results "the strategy" | That is a post-hoc subset selected after seeing results; reported as a breakdown, never as the headline. |

---

## E. Parameter provenance table

Machine-readable in `config.PARAM_PROVENANCE`; emitted into
`results/headline.json` with every run.

| Parameter | Tag | Basis |
|---|---|---|
| `pivot_k`, `level_lookback`, `level_cluster_pct`, `level_min_touches` | OPERATIONAL | "important level" is not a formula |
| `near_level_pct` | OPERATIONAL | "near" has no distance in the source |
| `wall_ratio`, `max_walls_scanned` | OPERATIONAL | "high OI" has no multiple |
| `wall_search_pct` | INFERRED | source: OI "around the level", not one strike |
| `oi_decline_pct` | OPERATIONAL | "declining" has no rate |
| `volume_mult`, `vol_lookback` | OPERATIONAL | "abnormal" has no multiple |
| `price_move_pct` | OPERATIONAL | "corresponding movement" has no magnitude |
| `min_dte` / `max_dte` | INFERRED | from "after ~15 days of the contract" |
| `stop_mode = swing_low` | **SOURCE** | explicitly stated |
| `stop_swing_k`, `stop_swing_lookback`, bounds | OPERATIONAL | swing-low computation unspecified |
| `skip_if_stop_above_entry` | INFERRED | source's stop level already broken ⇒ setup void |
| `max_hold_days` (1 / 2) | **SOURCE** | "within one day, at most around two" |
| `target_pct = None` | **SOURCE** | source states no target |
| `entry_delay = 1` | OPERATIONAL | forced: EOD OI cannot trade same session |
| `stop_trigger` | OPERATIONAL | forced: intrabar path unknowable from daily bars |
| `slippage_pct` | RESEARCH | no bid/ask in bhavcopy |
| `sizing`, `risk_pct`, `max_position_pct` | OPERATIONAL | source states no sizing rule |
| `regime_filter` | **SOURCE** (concept) | market cycle named as the missing piece |
| `supertrend_period`, `supertrend_mult`, alignment rule | OPERATIONAL | source names Supertrend, gives no settings |
| liquidity floors, `max_volume_participation` | OPERATIONAL | executability guards |

---

## F. Honest summary

Of the 14 stated rules, **4** translate into code without any added
assumption (rules 5, 6, 10-concept, 11). **9** state a *concept* whose
numerical definition this implementation had to supply. **1** — rule 9, the
15-minute chart — **cannot be implemented at all** with available historical
data.

Consequently, any result in this study is a result for *one specific
operationalisation* of the described ideas at *daily* resolution. A different
but equally defensible reading of "important level", "high OI" or "abnormal
volume" would produce a different trade set. The sensitivity block exists to
show how much that matters.
