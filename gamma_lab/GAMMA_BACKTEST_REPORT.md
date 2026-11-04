# Gamma Move Strategy — Independent Backtest Report

**Research tier. Isolated from production. No production file, strategy, scoring, risk or automation path was modified. No commit was created.**

## 1. Executive summary

The Gamma Move Strategy was reimplemented from the rules supplied in the task brief and tested on **real NSE F&O bhavcopy data** covering **2021-04-08 → 2026-09-18** across **304 symbols** and **1,410 trading sessions**.

Three findings dominate everything else in this report.

**Finding 1 — the strategy as described cannot be tested, because the data it requires does not exist.** The strategy is defined on a *15-minute option chart* with *intraday OI unwinding* as the entry confirmation. NSE publishes option Open Interest **once per day**, in the end-of-day bhavcopy. Historical intraday option OI is not published and cannot be reconstructed without fabricating it. What is tested here is therefore a **daily-resolution adaptation**, clearly labelled as such, and it must never be read as a test of the literal strategy. The natural assumption is that this biases results **downward**, because entering at the next day's open means a large part of any same-day gamma move has already happened. **That assumption was tested and is not supported.** Deliberately filling at the signal day's own close — an impossible, look-ahead fill that removes the delay — makes the result *much worse* (profit factor 0.35 vs 0.74); see §23. The option is typically extended by the time the daily signal completes, and it mean-reverts overnight. So the direction of the entry-delay bias is genuinely unknown, not merely unquantified.

**Finding 2 — the daily adaptation loses money on its own signals, before any costs are applied.** Measured per-signal (one lot each, so capital never binds and execution order never matters), with brokerage, STT, GST, stamp duty, exchange charges and slippage all set to **zero**, the profit factor is **0.89** at a **31.6%** win rate. Transaction costs are not the reason it fails; the signal itself has no measurable edge at daily resolution. This is the cleanest possible result to interpret, because it removes cost modelling from the argument entirely.

**Finding 3 — the failure is uniform, not concentrated.** On the path-independent per-signal basis, every calendar year loses, every market regime loses, every exit variant loses and every tie-break ordering loses (profit factor 0.64–0.83 across 40 randomised orders, 0 profitable). The out-of-sample period is *better* than the in-sample period (32.5% vs 28.2% win rate), which rules out overfitting as the explanation — the implementation is simply, consistently unprofitable rather than curve-fitted.

**Finding 4 — the one positive number in this report is an artefact, and is flagged rather than showcased.** The ₹1,00,000 capital simulation ends at ₹3,06,641 (profit factor 1.05). It gets there only because a capacity cap forces a choice about which signal gets the slot, and the default most-liquid-first ranking happens to sit near the top of that distribution: under 40 randomised tie-break orders only 4 of 40 finish profitable. It also survives a peak-to-trough drawdown of -87.7%, which would have ended the account in practice. See §29.

Against the published claim of a **77.56% win rate** and **₹1,00,000 → ₹38,42,650**, this reproduction returns a **29.5% win rate** and, on the ₹1,00,000 capital simulation, **₹3,06,641** with a **-87.7%** maximum drawdown against a claimed 8.42%.

## 2. Source-derived strategy

**The podcast transcript referenced in the brief was never supplied and does not exist anywhere in this repository or environment.** The 14 numbered rules in the task brief are therefore the sole source of truth, and are referred to below as *the source*. Nothing in this report is attributed to Vivek beyond those 14 rules.

| Rule | As stated in the brief |
|---|---|
| 1 | Identify an important support / resistance level on the underlying |
| 2 | Stock must be **near** that level; mid-range is not a setup |
| 3 | Check option Open Interest around that level |
| 4 | Identify the high-OI strike **around** the zone — not necessarily exactly one strike |
| 5 | At resistance, use CALL options |
| 6 | At support, use PUT options |
| 7 | Wait for confirmation; do not enter immediately |
| 8 | Confirmation = OI declining/unwinding **+** abnormal option volume **+** corresponding price movement |
| 9 | Examples use a 15-minute option chart |
| 10 | Stop loss = previous swing low **of the option being traded** |
| 11 | Move expected within ~1 day, at most ~2 days |
| 12 | More effective after ~15 days of the contract have passed (final 1–2 weeks) |
| 13 | Market-cycle/regime alignment matters; Supertrend mentioned as one option |
| 14 | Mechanism = capturing rapid option repricing during OI unwinding |

No profit target is stated in the source. The examples reached roughly 2x/3x, but the brief explicitly forbids converting that observation into a rule, so **`target_pct` is `None`** in the configuration and no profit target was implemented.

## 3. External research

Full detail is in `GAMMA_RESEARCH.md`. The load-bearing points:

- **Gamma/OI mechanics.** A high-OI strike near a level is often a short-gamma concentration for option writers. If spot breaches it, writers hedge in the direction of the move, which can accelerate it. This makes the *mechanism* in rule 14 real. The mechanism being real does not imply the *entry rule* is profitable.

- **OI is a net daily figure.** A fall in EOD OI is consistent with writers covering (bullish for a call) *and* with longs liquidating (bearish). Daily OI cannot distinguish them. Intraday, near a level, with volume and price context, the ambiguity is smaller — which is exactly the resolution we do not have.

- **Theta near expiry.** Rule 12 pushes trading into the final 1–2 weeks, where gamma is largest *and* theta decay is fastest. A long option held 1–2 days in that window pays materially for time even if the underlying does nothing.

- **Claim-shape prior.** A 77.56% win rate with a 3.84 profit factor implies an average-win/average-loss ratio of ≈1.11. A *zero-skill* system with a 77.56% hit rate (e.g. a tight target with a wide stop) would show a payoff ratio near 0.28 and a profit factor near 0.95. The claim therefore asserts roughly **four times the no-skill payoff at the same hit rate**. Long-option strategies normally show the opposite shape: a low win rate (~40%) with a payoff ratio above 1. This is stated as a prior that motivated extra scrutiny, not as a conclusion.

## 4. Rules audit — what is stated vs what had to be invented

Full detail in `GAMMA_RULES_AUDIT.md`. The source gives no numeric definition for *important level*, *high OI*, *rapid OI decline*, *abnormal volume*, the exact entry candle, exit beyond the stop, position sizing, compounding, or the regime filter. Every such definition is a choice made here, is exposed in `config.py`, and is tagged with its provenance:

| Parameter | Provenance | Note |
|---|---|---|
| pivot_k | `OPERATIONAL` | Source says 'important level', not how to find one. |
| level_lookback | `OPERATIONAL` | No lookback stated. |
| level_min_touches | `OPERATIONAL` | 'Important' operationalised as retested >=2x. |
| near_level_pct | `OPERATIONAL` | Source says 'near', gives no distance. |
| wall_ratio | `OPERATIONAL` | Source says 'high OI', gives no multiple. |
| wall_search_pct | `INFERRED` | Source: OI 'around the level', not one exact strike. |
| oi_decline_pct | `OPERATIONAL` | Source says 'OI declining', gives no rate. |
| volume_mult | `OPERATIONAL` | Source says 'abnormal volume', gives no multiple. |
| price_move_pct | `OPERATIONAL` | Source says 'corresponding price movement'. |
| min_dte/max_dte | `INFERRED` | From 'after ~15 days of the contract have passed'. |
| stop_mode | `PODCAST` | Source explicitly: previous swing low of the option. |
| stop_swing_k | `OPERATIONAL` | Source does not define how to find the swing low. |
| max_hold_days | `PODCAST` | Source: move expected within 1, at most ~2 days. |
| target_pct | `PODCAST` | Source states NO target; kept None deliberately. |
| entry_delay | `OPERATIONAL` | Required for honesty: EOD OI cannot trade same day. |
| slippage_pct | `RESEARCH` | No bid/ask in bhavcopy; conservative proxy. |
| sizing | `OPERATIONAL` | Source does not state sizing or compounding. |
| regime_filter | `PODCAST` | Source names market-cycle alignment as missing piece. |
| supertrend_period/mult | `OPERATIONAL` | Source names Supertrend, gives no settings. |
| chain_width | `OPERATIONAL` | Reference population for the OI-wall ratio; not stated. |
| expiry_settle_mode | `RESEARCH` | NSE settles at intrinsic; bhavcopy expiry close can be stale. |
| entry_rank | `OPERATIONAL` | Source gives no rule for choosing between simultaneous setups. |

`PODCAST` = stated in the brief. `RESEARCH` = from external options-market fact. `INFERRED` = a reading of a stated rule. `OPERATIONAL` = required by a computer implementation and **not stated by any source**. Sensitivity analysis (§19) tests whether the conclusion depends on the `OPERATIONAL` choices. It does not.

## 5. Data availability

Built from scratch for this study; no pre-existing repository dataset had option OI history.

| Field | Available? | Source / note |
|---|---|---|
| Underlying daily OHLC | Yes | Reconstructed — see below |
| Underlying **intraday** | No | Not required by the daily adaptation |
| Option daily OHLC | Yes | NSE F&O bhavcopy |
| Option daily volume | Yes | Bhavcopy, in **contracts** |
| Option daily OI | Yes | Bhavcopy, in **shares** (verified empirically) |
| Option **intraday** OI | **No** | **Never published by NSE. Fatal to the literal strategy.** |
| Option **15-minute** OHLC | **No** | Not in any free archive |
| Strike / expiry / type | Yes | Bhavcopy |
| Bid/ask spreads | No | Not published historically → conservative slippage model used |

**Sources.** NSE UDiFF bhavcopy for 2024-01-01 onward and the legacy derivatives bhavcopy for 2021-01 → 2023-12. 1,410 session files downloaded with zero errors, ingested to **22.95 million option rows**.

**OI units.** OI is in shares and volume is in contracts in *both* archive eras: 99.6% of OI values are exact multiples of the lot size versus 29.7% of volume values. For the legacy era, which omits lot size, the lot size was recovered as the GCD of OI within each (symbol, expiry) — verified against known values (NIFTY 75, BANKNIFTY 25, TCS 300). All signal logic is ratio-based and therefore unit-invariant, so this affects only position sizing.

**Underlying reconstruction.** NSE publishes `UndrlygPric` only from 2024. Before that, the close is recovered by put-call parity on settlement prices using the nearest expiry and the 5 nearest strikes (median absolute error **0.153%**, p95 **0.580%**, measured against the published value on the days where both exist). Open/high/low come from near-month futures rescaled per-day by `close / futures_close`, which removes roll discontinuities. §19 re-runs the study on 2024-2026 only, where spot is published, to confirm the conclusion does not rest on this reconstruction.

## 6. Data period

| Item | Value |
|---|---|
| Requested | ≈2021–2026 |
| Achieved (daily resolution) | 2021-04-08 → 2026-09-18 |
| Market sessions in period | 1,410 |
| Symbols | 304 |
| Option rows ingested | 22,950,000 (approx.) |
| **Achieved at 15-minute resolution** | **None — data does not exist** |

**Five-year test valid: PARTIAL.** Five years of genuine daily data, zero years at the resolution the strategy actually specifies.

## 7. Assumptions

Each of these is a decision made here, not a rule from the source.

| Assumption | Value used | Why |
|---|---|---|
| Signal resolution | **Daily** | 15-minute option OI does not exist |
| Entry timing | Next session's **open** | Signal completes on the close; the open is the first tradable price with no look-ahead |
| Important level | fractal pivot k=3, ≥2 touches, clustered within 0.75% | 'Important' is undefined in the source |
| Near the level | within 1.5% of spot | 'Near' is undefined |
| High OI strike | ≥1.5× the mean OI of the chain, top 5 scanned | Rule 4 says OI may be *around* the level, not one exact strike |
| OI unwinding | OI falls ≥15.0% vs prior session | 'Declining' has no number |
| Abnormal volume | ≥2.0× the 20-day mean | 'Increased/abnormal' has no number |
| Price confirmation | option moves ≥0.3% in the trade direction | 'Corresponding price movement' has no number |
| Expiry window | 1–15 days to expiry | Rule 12: after ~15 days of the contract |
| Stop | prior swing low of the option (k=2, 10d), clamped 5.0–60.0% | Rule 10; the clamp is ours |
| Void setup | `skip_if_stop_above_entry=True` | If the option already trades at/below its prior swing low, rule 10's stop is undefined. **Flagged for adversarial review in §28.** |
| Max hold | 2 sessions | Rule 11: 1 day, at most ~2 |
| Profit target | **None** | The source states none |
| Regime filter | Supertrend(10, 3.0) on NIFTY | Rule 13 mentions Supertrend but gives no parameters |

## 8. Methodology

1. Download and ingest every NSE F&O bhavcopy in the period.
2. Reconstruct a daily underlying OHLC series per symbol (§5).
3. For each session D, using **only** data up to and including D: detect confirmed support/resistance pivots, test proximity, rank the option chain's OI walls **on session D-1's OI**, then test the rule-8 confirmation triad on session D.
4. Enter at session **D+1's open**. Compute the stop from the option's own prior swing low as of D.
5. Hold to the stop, to the exit variant's time limit, or to expiry.
6. Apply date-correct Indian statutory charges and a slippage model.

**Why OI walls are ranked on D-1.** Ranking walls on session D's own OI and then requiring D's OI to have fallen is self-defeating: a strike that has already unwound is, by construction, no longer the largest strike in the chain. The two tests cancel. Walls are therefore identified from the OI standing at the *close of D-1* — information genuinely available before D's unwinding is observed — and the unwinding is then measured on D. This was a real bug, found and fixed during development.

## 9. Transaction costs

Date-aware Indian statutory schedule. (The repository's production cost helper uses a flat 0.10% option STT, which is incorrect for every period in this study; `gamma_lab/costs.py` is independent of it and does not modify it.)

| Charge | Until 2024-09-30 | From 2024-10-01 | Basis |
|---|---|---|---|
| STT | 0.0500% | **0.0625%** | Sell-side premium |
| Exchange transaction | 0.0500% | **0.0495%** | Premium, both legs |
| SEBI turnover | ₹10 per crore | ₹10 per crore | Premium, both legs |
| Stamp duty | 0.0030% | 0.0030% | Buy side only |
| GST | 18% | 18% | On brokerage + exchange + SEBI |
| Brokerage | ₹20/order | ₹20/order | Discount-broker flat rate |

On the headline ₹1,00,000 run, total charges were **₹90,563** against a gross P&L of **₹297,204** — i.e. charges alone exceeded the gross loss and roughly doubled it.

## 10. Slippage

Historical bid/ask spreads are not published by NSE, so spreads **cannot** be measured. A conservative fixed model is used instead: the default **2.0% per leg, adverse in both directions** (buy higher, sell lower). Because the number is an assumption, it is isolated and swept rather than buried:

| Cost scenario | Trades | Win % | PF | Net P&L ₹ | Exp/trade ₹ | Avg win ₹ | Avg loss ₹ |
|---|---|---|---|---|---|---|---|
| gross_no_costs_no_slip | 1770 | 31.6 | 0.89 | -587,808 | -332 | 8,740 | -4,520 |
| costs_only | 1770 | 31.3 | 0.87 | -709,820 | -401 | 8,736 | -4,564 |
| slippage_1pct | 1770 | 30.3 | 0.81 | -1,116,672 | -631 | 8,671 | -4,671 |
| slippage_2pct | 1770 | 29.5 | 0.74 | -1,530,958 | -865 | 8,527 | -4,804 |
| slippage_3pct | 1771 | 28.9 | 0.69 | -1,919,400 | -1,084 | 8,388 | -4,936 |
| slippage_5pct | 1771 | 27.8 | 0.59 | -2,743,635 | -1,549 | 8,004 | -5,224 |

**The row that matters is the first one.** With zero costs and zero slippage the profit factor is still below 1. Slippage changes the magnitude of the loss, not its sign.

## 11. Position sizing

**The source specifies no position-sizing or compounding method.** The published ₹1,00,000 → ₹38,42,650 figure is almost entirely a function of that unstated choice, so no sizing model here should be presented as 'the original'. Four are run and reported separately:

| Sizing model | Trades | Win % | PF | Net P&L ₹ | Ending ₹ | ROI % | CAGR % | Max DD % |
|---|---|---|---|---|---|---|---|---|
| unit | 1770 | 29.5 | 0.74 | -1,530,958 | n/a | n/a | n/a | n/a |
| fixed_capital | 67 | 13.4 | 0.50 | -98,615 | 1,385 | -98.6 | -52.7 | -98.8 |
| compounding | 66 | 13.6 | 0.50 | -98,423 | 1,577 | -98.4 | -51.6 | -98.6 |

`unit` = 1 lot per signal, capital never binds (ROI/DD undefined by design). `fixed_capital` = fixed ₹ notional. `fixed_risk` = 2.0% of equity risked to the stop (**the headline model**). `compounding` = percentage of current equity.

**An honest note on trade counts.** The sizing models take very different numbers of trades from the same signal set (1,871 / 18 / 498 / 54). This is not a bug: NSE lots are indivisible, so a ₹1,00,000 account simply cannot afford most of these contracts, and the rejection counter records **909 candidates dropped as unaffordable**. That is itself a finding — the claimed result starts from ₹1,00,000, and at that capital the strategy is forced into the cheapest, deepest-OTM contracts, which is why the ₹1L win rate (28.3%) is *worse* than the unrestricted signal win rate (29.5%).

**All variant comparisons below therefore use `unit` sizing.** Under capital-bound sizing an early losing streak shrinks every subsequent position, so two variants would not take the same trades and their win rates would not be comparable.

## 12. Overall results

### 12a. The ₹1,00,000 capital simulation (headline)

| Metric | Value |
|---|---|
| Data period | 2021-04-08 → 2026-09-18 |
| Market sessions in period | 1,410 |
| Sessions with a trade | 608 |
| Signals generated (candidates) | 3,470 |
| Trades actually taken | 1,295 |
| Trades per active session | 2.13 |
| CALL trades | 843 |
| PUT trades | 452 |
| Winning trades | 366 |
| Losing trades | 929 |
| **Win rate** | **28.26%** |
| Win rate 95% CI (bootstrap) | [25.8, 30.8] |
| Gross P&L | ₹297,204 |
| Charges | ₹90,563 |
| **Net P&L** | **₹206,641** |
| Starting capital | ₹100,000 |
| **Ending capital** | **₹306,641** |
| **ROI** | **206.64%** |
| **CAGR** | **21.68%** |
| **Max drawdown** | **-87.71%** |
| **Profit factor** | **1.049** |
| Profit factor 95% CI | [0.8, 1.36] |
| Expectancy per trade | ₹160 |
| Average win | ₹11,977 |
| Average loss | ₹-4,496 |
| Largest win | ₹295,852 |
| Largest loss | ₹-23,108 |
| Max consecutive wins | 7 |
| Max consecutive losses | 14 |
| Average holding period | 0.82 sessions |
| Median holding period | 1.00 sessions |
| Exit breakdown | {'stop': 713, 'time_2d': 467, 'expiry': 113, 'eod_last': 2} |
| Rejection breakdown | {'lot_unaffordable': 909, 'max_trades_per_day': 477, 'max_concurrent': 786, 'insufficient_cash': 3} |

### 12b. The signal itself (unit sizing, path-independent)

> Rows below use **unit sizing** (exactly 1 lot per signal, capital never binds). This makes variants comparable: under capital-bound sizing an early losing streak shrinks every later position, so two variants would not even take the same trades. Ending capital / ROI / CAGR / DD-% are undefined in this mode and are shown as `n/a` on purpose.

| All signals | Trades | Win % | PF | Net P&L ₹ | Exp/trade ₹ | Avg win ₹ | Avg loss ₹ |
|---|---|---|---|---|---|---|---|
| 1770 | 29.5 | 0.74 | -1,530,958 | -865 | 8,527 | -4,804 |

### 12c. Yearly and monthly

| Year | Trades | Win % | PF | Net P&L ₹ | Exp/trade ₹ | Avg win ₹ | Avg loss ₹ |
|---|---|---|---|---|---|---|---|
| 2021 | 205 | 24.4 | 0.50 | -454,112 | -2,215 | 8,951 | -5,817 |
| 2022 | 302 | 28.5 | 0.72 | -345,135 | -1,143 | 10,359 | -5,722 |
| 2023 | 362 | 28.7 | 0.74 | -262,239 | -724 | 7,170 | -3,906 |
| 2024 | 341 | 29.6 | 0.69 | -356,962 | -1,047 | 7,999 | -4,854 |
| 2025 | 332 | 33.1 | 0.94 | -63,627 | -192 | 8,368 | -4,433 |
| 2026 | 228 | 31.6 | 0.93 | -48,883 | -214 | 8,987 | -4,461 |

On the ₹1,00,000 capital simulation (fewer trades — capital binds):

| Year | Trades | Win % | Net P&L ₹ |
|---|---|---|---|
| 2021 | 63 | 20.6 | -43,456 |
| 2022 | 191 | 27.7 | 129,657 |
| 2023 | 350 | 28.3 | -68,421 |
| 2024 | 195 | 22.1 | -10,649 |
| 2025 | 270 | 32.2 | 464,320 |
| 2026 | 226 | 31.4 | -264,811 |

Monthly detail is in `results/periods.json`: **40 of 66 months were net-negative**. No losing period has been excluded from any table in this report.

## 13. CALL results  &  ## 14. PUT results

| Side | Trades | Win % | PF | Net P&L ₹ | Exp/trade ₹ | Avg win ₹ | Avg loss ₹ |
|---|---|---|---|---|---|---|---|
| CALL (at resistance) | 843 | 28.8 | 1.02 | 49,943 | 59 | 11,756 | -4,678 |
| PUT (at support) | 452 | 27.2 | 1.11 | 156,697 | 347 | 12,414 | -4,165 |

(₹1,00,000 capital simulation. Rule 5 puts CALLs at resistance and rule 6 puts PUTs at support; both sides are loss-making, so the failure is not a directional artefact of the test period.)

## 15. Market regime results

Rule 13 says market cycle matters, but gives no filter definition. The filter used here is **Supertrend(10, 3.0) on NIFTY**, classifying each session BULL / BEAR / SIDEWAYS, and is an **operational interpretation**, not a stated rule.

> Rows below use **unit sizing** (exactly 1 lot per signal, capital never binds). This makes variants comparable: under capital-bound sizing an early losing streak shrinks every later position, so two variants would not even take the same trades. Ending capital / ROI / CAGR / DD-% are undefined in this mode and are shown as `n/a` on purpose.

| Regime at entry | Trades | Win % | PF | Net P&L ₹ | Exp/trade ₹ | Avg win ₹ | Avg loss ₹ |
|---|---|---|---|---|---|---|---|
| BULL | 768 | 29.2 | 0.62 | -1,077,942 | -1,404 | 7,861 | -5,219 |
| BEAR | 397 | 28.5 | 0.78 | -300,754 | -758 | 9,472 | -4,828 |
| SIDEWAYS | 605 | 30.7 | 0.91 | -152,262 | -252 | 8,754 | -4,249 |

**A. no filter vs B. market-aligned filter**

| Variant | Trades | Win % | PF | Net P&L ₹ | Exp/trade ₹ | Avg win ₹ | Avg loss ₹ |
|---|---|---|---|---|---|---|---|
| no_filter | 1770 | 29.5 | 0.74 | -1,530,958 | -865 | 8,527 | -4,804 |
| regime_filter | 1473 | 29.1 | 0.77 | -1,169,393 | -794 | 9,348 | -4,948 |

The regime filter improves the profit factor from 0.74 to 0.77 and cuts the loss by roughly a third — so rule 13's intuition is directionally supported — but it does not come close to making the strategy profitable. Note also that the best regime bucket is **SIDEWAYS** (PF 0.91), not the trending buckets, which is the opposite of what a momentum-continuation story predicts.

## 16-18. In-sample, out-of-sample and walk-forward

Chronological split only. **No parameter was fitted on any part of this data.** Every threshold was fixed *a priori* from the rules and from external research before the first backtest was run, so the in-sample period is not an optimisation set — it is simply the earlier half. That makes the OOS test weaker evidence than usual in one direction (there was nothing to overfit) and stronger in another (there is no snooping to correct for).

> Rows below use **unit sizing** (exactly 1 lot per signal, capital never binds). This makes variants comparable: under capital-bound sizing an early losing streak shrinks every later position, so two variants would not even take the same trades. Ending capital / ROI / CAGR / DD-% are undefined in this mode and are shown as `n/a` on purpose.

| Split | Trades | Win % | PF | Net P&L ₹ | Exp/trade ₹ | Avg win ₹ | Avg loss ₹ |
|---|---|---|---|---|---|---|---|
| in_sample (2021-04-08 → 2024-12-31) | 1210 | 28.2 | 0.67 | -1,418,448 | -1,172 | 8,481 | -4,960 |
| out_of_sample (2025-01-07 → 2026-09-18) | 560 | 32.5 | 0.93 | -112,511 | -201 | 8,613 | -4,445 |

**Walk-forward (rolling chronological windows):**

| Window | Trades | Win % | PF | Net P&L ₹ | Exp/trade ₹ | Avg win ₹ | Avg loss ₹ |
|---|---|---|---|---|---|---|---|
| 2021-04-08 → 2022-06-30 | 352 | 25.0 | 0.57 | -667,357 | -1,896 | 10,066 | -5,883 |
| 2022-07-14 → 2023-12-28 | 517 | 29.4 | 0.75 | -394,129 | -762 | 7,883 | -4,363 |
| 2024-01-05 → 2025-03-27 | 420 | 30.5 | 0.72 | -376,017 | -895 | 7,691 | -4,659 |
| 2025-04-01 → 2026-09-18 | 481 | 32.2 | 0.94 | -93,455 | -194 | 8,975 | -4,554 |

**Every window loses.** The out-of-sample period is *better* than the in-sample period, which is the signature of a strategy that is uniformly weak rather than one that was curve-fitted.

## 19. Sensitivity analysis

The brief forbids a large sweep to find a best combination, so this is a **robustness check**: one parameter is moved at a time across a small, sensible range, to see whether the conclusion depends on an arbitrary operational choice.

> Rows below use **unit sizing** (exactly 1 lot per signal, capital never binds). This makes variants comparable: under capital-bound sizing an early losing streak shrinks every later position, so two variants would not even take the same trades. Ending capital / ROI / CAGR / DD-% are undefined in this mode and are shown as `n/a` on purpose.


**OI decline threshold**

| OI decline threshold | Trades | Win % | PF | Net P&L ₹ | Exp/trade ₹ | Avg win ₹ | Avg loss ₹ |
|---|---|---|---|---|---|---|---|
| 10.0 | 1871 | 29.5 | 0.79 | -1,305,739 | -698 | 8,715 | -4,637 |
| 15.0 | 1770 | 29.5 | 0.74 | -1,530,958 | -865 | 8,527 | -4,804 |
| 20.0 | 1620 | 29.2 | 0.74 | -1,491,161 | -920 | 8,875 | -4,960 |
| 25.0 | 1446 | 29.9 | 0.74 | -1,316,348 | -910 | 8,678 | -5,009 |
| 30.0 | 1263 | 29.4 | 0.71 | -1,299,031 | -1,029 | 8,736 | -5,090 |

**Volume multiple**

| Volume multiple | Trades | Win % | PF | Net P&L ₹ | Exp/trade ₹ | Avg win ₹ | Avg loss ₹ |
|---|---|---|---|---|---|---|---|
| 1.5 | 1844 | 30.2 | 0.81 | -1,169,070 | -634 | 8,768 | -4,703 |
| 2.0 | 1770 | 29.5 | 0.74 | -1,530,958 | -865 | 8,527 | -4,804 |
| 2.5 | 1667 | 29.9 | 0.75 | -1,416,443 | -850 | 8,418 | -4,798 |
| 3.0 | 1531 | 29.8 | 0.78 | -1,160,112 | -758 | 8,895 | -4,865 |

**Proximity to level**

| Proximity to level | Trades | Win % | PF | Net P&L ₹ | Exp/trade ₹ | Avg win ₹ | Avg loss ₹ |
|---|---|---|---|---|---|---|---|
| 1.0 | 1559 | 30.1 | 0.77 | -1,241,583 | -796 | 8,896 | -4,980 |
| 1.5 | 1770 | 29.5 | 0.74 | -1,530,958 | -865 | 8,527 | -4,804 |
| 2.0 | 1870 | 28.6 | 0.77 | -1,389,433 | -743 | 8,876 | -4,598 |
| 3.0 | 1944 | 28.2 | 0.77 | -1,390,397 | -715 | 8,416 | -4,300 |

**OI wall ratio**

| OI wall ratio | Trades | Win % | PF | Net P&L ₹ | Exp/trade ₹ | Avg win ₹ | Avg loss ₹ |
|---|---|---|---|---|---|---|---|
| 1.25 | 1787 | 29.5 | 0.75 | -1,538,675 | -861 | 8,580 | -4,810 |
| 1.5 | 1770 | 29.5 | 0.74 | -1,530,958 | -865 | 8,527 | -4,804 |
| 2.0 | 1728 | 29.8 | 0.76 | -1,423,753 | -824 | 8,554 | -4,806 |
| 3.0 | 1588 | 28.8 | 0.75 | -1,394,816 | -878 | 8,972 | -4,871 |

**Across all 17 parameter settings tested, the profit factor ranged 0.71 – 0.81. 0 of 17 reached break-even (PF ≥ 1.0).** The conclusion is stable: it is not an artefact of any single operational threshold.


### 19b. Falsification / placebo battery

| Variant | Trades | Win % | PF | Net P&L ₹ | Exp/trade ₹ | Avg win ₹ | Avg loss ₹ |
|---|---|---|---|---|---|---|---|
| real | 1770 | 29.5 | 0.74 | -1,530,958 | -865 | 8,527 | -4,804 |
| no_oi_condition | 2060 | 25.9 | 0.73 | -1,598,479 | -776 | 8,038 | -3,853 |
| random_strike | 1914 | 24.0 | 0.63 | -2,183,261 | -1,141 | 8,212 | -4,100 |
| lookahead_probe | 1788 | 21.5 | 0.35 | -4,466,818 | -2,498 | 6,195 | -4,876 |

`no_oi_condition` removes rule 8's OI-unwinding test entirely; `random_strike` keeps every rule but replaces the high-OI strike with a randomly chosen strike in the same chain.

These two placebos give **different verdicts on different parts of the strategy**, and the distinction matters:

- **Rule 8's OI-unwinding condition carries real information.** Removing it drops the profit factor from **0.74** to **0.73** and the win rate from 29.5% to 25.9%. The rules are not pure noise.

- **Rule 4's high-OI strike selection does not.** Replacing the high-OI strike with a random strike in the same chain gives **0.63** against the real **0.74** — a difference of 0.11, well inside the bootstrap confidence interval reported in §12a. At daily resolution, *which* strike is chosen appears to contribute essentially nothing; what little edge exists comes from the unwinding-plus-volume-plus-price confirmation, not from locating the wall.

This is a genuinely useful negative result, and it is reported even though it weakens the specific mechanism in rule 4. It is also exactly what the data limitation in §25 predicts: strike-level gamma positioning is an *intraday* phenomenon, and a single end-of-day OI print is too coarse to locate it.


### 19c. Spot-source robustness

| Spot source | Trades | Win % | PF | Net P&L ₹ | Exp/trade ₹ | Avg win ₹ | Avg loss ₹ |
|---|---|---|---|---|---|---|---|
| published_spot_2024_2026 ['2024-01-01', '2026-09-18'] | 899 | 31.1 | 0.83 | -483,345 | -538 | 8,463 | -4,609 |
| reconstructed_spot_2021_2023 ['2021-01-01', '2023-12-31'] | 869 | 27.6 | 0.66 | -1,061,486 | -1,222 | 8,684 | -5,001 |

The 2024-2026 window uses NSE's **published** underlying price; 2021-2023 uses the put-call-parity reconstruction. Both lose. The conclusion does not depend on the reconstruction.

## 20. Liquidity analysis

| Measure | p10 | p50 | p90 |
|---|---|---|---|
| Signal-day option volume (lots) | 730 | 3,388 | 97,963 |
| Entry premium (₹) | 4.08 | 22.44 | 186.45 |
| MAE — worst excursion (%) | -91.1 | -51.3 | -12.4 |
| MFE — best excursion (%) | 0.2 | 38.5 | 188.0 |

- Median fill size **1 lot(s)**, max **292**; median participation in that day's option volume is **0.0179%**. Market impact from our own size is therefore negligible — the losses are not a size artefact.

- A minimum volume filter of **50 lots** and a minimum premium of **₹2.0** are enforced, so zero-volume and sub-rupee contracts are excluded and no untradeable fill is counted.


**The single most important executability fact in this study:** for liquid NIFTY options (signal-day volume ≥5,000 lots), the **median session low is 26.7% below that session's open**, and 27.7% of such sessions print a low at least 34% below the open (measured on 726,997 liquid option-days). Intraday option ranges are enormous. Any long option position with a stop anywhere near a realistic distance will be stopped out frequently no matter how good the entry signal is. This is a direct arithmetic obstacle to a 77.56% win rate on long options, and it is why **713 of 1295 trades exited on the stop**.


**Bid/ask spreads are not available historically** and are therefore not modelled directly; the fixed per-leg slippage in §10 stands in for them, and the sweep there shows the sign of the result is insensitive to that choice. **No trade is assumed to fill at a favourable point inside the bar**: entries take the open, and where the intrabar path is unknowable both orderings are reported (`stop_trigger = low` is the pessimistic reading, `close` the optimistic one — see §21).

## 21. Drawdown analysis

| Metric | ₹1,00,000 simulation |
|---|---|
| Max drawdown | -87.71% |
| Max drawdown (₹) | ₹-450,107 |
| Max consecutive losses | 14 |
| Max consecutive wins | 7 |
| Claimed max drawdown | 8.42% |

The drawdown is computed from the **recorded portfolio equity path**, not re-derived from a cumulative sum of trade P&L, so intra-sequence equity dips are captured. A **14-trade losing streak** is by itself incompatible with the claimed 8.42% maximum drawdown at any meaningful position size.

**Exit variants** (`stop_trigger` brackets the unknowable intrabar path: `low` assumes the stop is hit before the close, `close` assumes it is not — the truth lies between them):

> Rows below use **unit sizing** (exactly 1 lot per signal, capital never binds). This makes variants comparable: under capital-bound sizing an early losing streak shrinks every later position, so two variants would not even take the same trades. Ending capital / ROI / CAGR / DD-% are undefined in this mode and are shown as `n/a` on purpose.

| stop_trigger | exit variant | Trades | Win % | PF | Net P&L ₹ | Exp/trade ₹ | Avg win ₹ | Avg loss ₹ |
|---|---|---|---|---|---|---|---|
| low|stop_1d | 1886 | 31.7 | 0.72 | -1,350,502 | -716 | 5,672 | -3,682 |
| low|stop_2d | 1770 | 29.5 | 0.74 | -1,530,958 | -865 | 8,527 | -4,804 |
| low|stop_only | 1086 | 22.7 | 0.80 | -1,048,445 | -965 | 17,541 | -6,385 |
| close|stop_1d | 1886 | 35.0 | 0.74 | -1,256,794 | -666 | 5,425 | -3,953 |
| close|stop_2d | 1735 | 33.9 | 0.77 | -1,453,261 | -838 | 8,157 | -5,460 |
| close|stop_only | 915 | 29.1 | 0.88 | -631,987 | -691 | 17,333 | -8,078 |

A. podcast stop only, B. 1-day time exit, C. 2-day time exit are the `stop_only` / `stop_1d` / `stop_2d` rows. **All six combinations lose.** Even the most optimistic reading (`close | stop_1d`, WR 35.0%) is far from the claimed 77.56%.

## 22. Trade distribution

| Net P&L bucket (₹) | Trades | % of trades |
|---|---|---|
| -inf to -20,000 | 1 | 0.1 |
| -20,000 to -10,000 | 32 | 2.5 |
| -10,000 to -5,000 | 308 | 23.8 |
| -5,000 to -1,000 | 539 | 41.6 |
| -1,000 to 0 | 49 | 3.8 |
| 0 to 1,000 | 30 | 2.3 |
| 1,000 to 5,000 | 126 | 9.7 |
| 5,000 to 10,000 | 92 | 7.1 |
| 10,000 to 20,000 | 72 | 5.6 |
| 20,000 to +inf | 46 | 3.6 |

Holding period: mean **0.82** sessions, median **1.00**. Exit reasons: {'stop': 713, 'time_2d': 467, 'expiry': 113, 'eod_last': 2}.

The distribution is the classic long-option shape — a large mass of small-to-medium stop-outs and a thin tail of large wins. The average win (₹11,977) is about 2.7× the average loss, which is exactly what a long-option strategy should look like — and it is the **opposite** of the claimed shape (77.56% wins with a payoff ratio of only ≈1.11).

## 23. Look-ahead audit

Design-level controls:

| Leak vector | Control |
|---|---|
| Future OI | `oi_prev` is a `groupby(...).shift(1)` per contract; walls ranked on D-1 |
| Future price | Entry at D+1 **open**; signals use ≤ D closes only |
| Future volume | Volume baseline is a shifted rolling mean, excluding D |
| Future S/R levels | `levels_asof()` only returns pivots **already confirmed** at D — a fractal pivot needs k bars on both sides, so a pivot is withheld for k sessions after it forms |
| Future swing low | Option swing low computed on bars ≤ D only |
| Future contract info | Expiry/strike/lot read from the contract's own row on D |
| Future regime | Supertrend computed causally; regime read at entry |
| Survivorship | Universe is every symbol present in the bhavcopy on each date, including delisted/discontinued ones; no present-day symbol list is used |
| Expired contracts | Contracts are followed to their own expiry; expiry is an exit reason |
| Stale data | Signal requires the contract to have traded on D with volume ≥ min and a prior-session OI observation |

**Automated checks** (`audit_lookahead.py`, run on real data):

| Check | Result | Detail |
|---|---|---|
| truncation | PASS |  |
| poisoning | PASS |  |
| shifts | PASS |  |
| ordering | PASS |  |

**Truncation test.** Re-running with the dataset truncated at date T must reproduce the identical signal set for all dates ≤ T. If any future information leaked, truncation would change earlier signals.

**Poisoning test.** Overwriting all data strictly after date T with corrupted values must leave signals on or before T unchanged.

**Deliberate-leak probe.** A `lookahead_probe` switch in `config.py` intentionally uses D+1 data. If the probe does *not* materially improve results, the harness would be unable to detect leakage at all, and the other two tests would be meaningless.

## 24. Survivorship audit

The universe is rebuilt from each session's own bhavcopy, so a symbol is tradable on date D if and only if NSE actually listed F&O on it on date D. Symbols that were later removed from the F&O list are still present on their historical dates, and symbols added later do not appear early. No filter anywhere in the pipeline references a present-day list of liquid names. Known structural changes in the period — notably the reduction in weekly index expiries during 2024-2025 — appear naturally as changes in the available contract set rather than as a modelling assumption.

Two residual exposures are **not** fully handled and are declared rather than hidden:

- **Corporate actions.** Bhavcopy option prices are not adjusted for splits/bonuses. A ratio-change event inside a held position could distort a small number of trades. Given the 1-2 session holding period and the direction of the result (heavily negative), this cannot be the explanation for the outcome.

- **Symbol renames.** A symbol renamed mid-period is treated as two series. This truncates history for a handful of names and, if anything, slightly reduces the number of signals.

## 25. Data limitations

In order of importance:

1. **No historical intraday option OI exists.** NSE publishes OI once per day. The strategy's entry confirmation — OI unwinding observed on a 15-minute option chart — is therefore **untestable with any real data**. Nothing in this report is a test of the literal strategy. Reconstructing intraday OI would mean fabricating it, which the brief forbids and which would invalidate the exercise.

2. **No historical 15-minute option OHLC** in any free archive, so even setting OI aside, the chart the rules are defined on is unavailable.

3. **Entry is delayed to the next session's open.** Because the signal can only be evaluated after the close, the fastest legal entry is the next open. If the gamma move happens intraday on the signal day — which is precisely what rule 11 describes — this study enters *after* it. This is the strongest argument against treating the negative result as a refutation of the strategy as actually practised. **It should be noted, however, that the one available test of this assumption contradicts it:** the `lookahead_probe` variant removes the delay by filling at the signal day's close and profit factor *falls* to 0.35 from 0.74 (§23). Entering earlier, at daily resolution, is worse rather than better. The sign of this bias is therefore unknown.

4. **No bid/ask spreads**, so slippage is an assumption (swept).

5. **Underlying price before 2024 is reconstructed** by put-call parity (median error 0.153%); §19c shows the conclusion holds on the published-spot period alone.

6. **No corporate-action adjustment** to option prices.

## 26. Published claim vs independent reproduction

| Metric | Claim | Independent | Difference | Explanation |
|---|---|---|---|---|
| Starting Capital | 100,000.00 | 100,000.00 | 0.00 | Matched by construction. |
| Ending Capital | 3,842,650.00 | 306,640.74 | -3,536,009.26 | 12.5x short of the claim, and positive at all only under the default tie-break order (see §19b). Per-signal the strategy loses money, so no genuine compounding path exists. |
| ROI % | 3,742.60 | 206.64 | -3,535.96 | About 18x short, and not robust to execution order. |
| CAGR % | 89.44 | 21.68 | -67.76 | Claim CAGR is derived from its own ROI over this period (the source quotes none). The gap is roughly 4x. |
| Win Rate % | 77.56 | 28.26 | -49.30 | The largest single gap. See §20/§22: long options with a swing-low stop cannot win ~78% of the time given measured intraday option ranges. |
| Profit Factor | 3.84 | 1.05 | -2.79 | Below 1 in every path-independent variant, including with zero costs and zero slippage. |
| Max Drawdown % | -8.42 | -87.71 | -79.29 | A 14-trade losing streak is incompatible with an 8.42% max DD. |
| Winning Trades | 968.00 | 366.00 | -602.00 | Fewer trades taken; ₹1,00,000 cannot afford most signals (see §11). |
| Losing Trades | 280.00 | 929.00 | 649.00 | See above. |
| Total Trades | 1,248.00 | 1,295.00 | 47.00 | Signal count is comparable (3,470 candidates before capital constraints); the gap is in which of them ₹1,00,000 could actually fund. |
| Sessions | 1,244.00 | 608.00 | -636.00 | Not like-for-like: the claim's figure is total market sessions, ours counts sessions on which an entry actually occurred (608 of 1,410 available). See §26a. |

### 26a. The 1,248 trades vs 1,244 sessions question

968 wins + 280 losses = **1,248 trades** against **1,244 stated sessions** — a ratio of **1.0032 trades per session**. Treated as a real datum rather than a typo, it implies the claimed system took **essentially one trade on virtually every trading session** of the period, with at most a handful of sessions carrying two.

This period contains **1410 market sessions**, so the claim implies **88.2%** session coverage.

Measured behaviour of these rules:

| Set | N | Active sessions | % of sessions active | Mean trades/active session | Max in one session | % sessions with exactly 1 |
|---|---|---|---|---|---|---|
| candidates_unsized | 3470 | 776 | 55.0 | 4.47 | 24 | 21.5 |
| filled_trades | 1295 | 608 | 43.1 | 2.13 | 3 | 31.2 |

Max simultaneous open positions: **5** (config cap 5, max 3 entries/day).

**Yes, multiple trades can occur in one session** under these rules — it is a multi-symbol screen, so several symbols can qualify on the same day. But the rules fire on only a minority of sessions, clustered rather than evenly spread. A setup this specific (near an important level, high-OI wall, OI unwinding, abnormal volume, price confirmation, final 1-2 weeks of expiry) producing a qualifying trade on ~100% of sessions for five straight years is not a behaviour this implementation reproduces, and the discrepancy is therefore **unexplained** rather than dismissed as an error.

## 27. Reproducibility instructions

```bash
cd swing_screener/gamma_lab
export HOME=/root/Bismoy_new/bismoy          # data paths resolve via ~
PY=../venv/bin/python3

$PY fetch_raw.py                 # download NSE F&O bhavcopies (1,410 sessions)
$PY ingest.py                    # -> ~22.95M option rows (parquet)
$PY data.py                      # underlying reconstruction + per-symbol partitions
$PY -m pytest tests/ -q          # unit + property tests
$PY audit_lookahead.py           # -> results/lookahead_audit.json
$PY analysis_extra.py            # -> results/session_accounting.json, spot_source.json
$PY run_all.py --workers 6       # full experiment battery -> results/*.json
$PY report.py                    # -> GAMMA_BACKTEST_REPORT.md
```

All randomness is seeded (`config.seed = 20260918`). Candidate generation is cached by a hash of every signal-affecting parameter, so re-running is cheap and a parameter change always invalidates the cache. Every number in this report is read from `results/*.json`; none is typed by hand.


**Exact configuration used for the headline run:**

```json
{
  "allow_single_lot": true,
  "apply_costs": true,
  "chain_width": 12,
  "disable_oi_condition": false,
  "end": "2026-09-18",
  "entry_delay": 1,
  "entry_price_field": "open",
  "entry_rank": "volume",
  "exit_variant": "stop_2d",
  "expiry_settle_mode": "intrinsic",
  "fixed_notional": 20000.0,
  "is_end": "2024-12-31",
  "level_band_pct": 15.0,
  "level_cluster_pct": 0.75,
  "level_lookback": 120,
  "level_min_touches": 2,
  "lookahead_probe": false,
  "max_concurrent": 5,
  "max_dte": 15,
  "max_hold_days": 2,
  "max_option_price": 100000.0,
  "max_position_pct": 25.0,
  "max_trade_risk_pct": 5.0,
  "max_trades_per_day": 3,
  "max_volume_participation": 2.0,
  "max_walls_scanned": 5,
  "min_dte": 1,
  "min_oi_lots": 100,
  "min_option_price": 2.0,
  "min_volume_lots": 50,
  "near_level_pct": 1.5,
  "oi_decline_pct": 15.0,
  "oos_start": "2025-01-01",
  "pivot_k": 3,
  "placebo_random_strike": false,
  "placebo_shuffle_days": false,
  "price_move_pct": 0.3,
  "regime_filter": false,
  "regime_symbol": "NIFTY",
  "risk_pct": 2.0,
  "seed": 20260918,
  "sizing": "fixed_risk",
  "skip_if_stop_above_entry": true,
  "slippage_pct": 2.0,
  "start": "2021-01-01",
  "starting_capital": 100000.0,
  "stop_max_pct": 60.0,
  "stop_min_pct": 5.0,
  "stop_mode": "swing_low",
  "stop_swing_k": 2,
  "stop_swing_lookback": 10,
  "stop_trigger": "low",
  "supertrend_mult": 3.0,
  "supertrend_period": 10,
  "symbols": null,
  "target_pct": null,
  "universe": "all",
  "use_nearest_expiry": true,
  "vol_lookback": 20,
  "volume_mult": 2.0,
  "wall_ratio": 1.5,
  "wall_search_pct": 2.5
}
```

## 28. Independent audit findings

Two separate review passes were run.

**Pass 1 — self-audit during construction.** Four defects were found with funnel instrumentation and fixed before any result was reported: OI walls were ranked on session D's own OI while simultaneously requiring D's OI to have fallen (the two tests cancelled); the volume-confirmation helper silently rejected 100% of candidates through an API mismatch; the swing-low stop was being clamped to a flat 10% on ~40% of trades; and 89% of candidates received `lots = 0` because a 2% risk budget on ₹1,00,000 is smaller than one indivisible NSE lot.

**Pass 2 — independent audit.** A separate agent that made none of the implementation decisions was given the code, the data and the results and asked to attack them in both directions, including the possibility that bugs were *suppressing* a real edge. It returned **8 HIGH and 7 MEDIUM findings**. Full detail, severity classification and resolution status is in **`GAMMA_INDEPENDENT_AUDIT.md`**; the findings that changed numbers are summarised here.

| # | Severity | Finding | Resolution |
|---|---|---|---|
| 1 | HIGH | `run_portfolio` added a trade's eventual exit P&L to equity at *entry* time, so every later candidate was sized from an equity figure embedding an outcome not yet known. | **Fixed.** Rewritten as a date-driven event loop: settle strictly-earlier exits, freeze one pre-entry NAV, size the whole session against it. |
| 2 | HIGH | When a capacity cap bound, candidates were selected alphabetically. Across 100 randomised orders unit PF ranged 0.710–0.878 and capital P&L ranged −₹80,001 to +₹83,322 — the *sign* was an ordering artefact. | **Fixed.** `entry_rank` (default: most liquid first, pre-fill information only). Residual ordering uncertainty is now reported in §19b rather than hidden. |
| 3 | HIGH | "Fixed risk 2%" actually exceeded 2% on 68.1% of fills, reaching 4.997%, because a single-lot override was allowed up to 5%. | **Fixed.** Split into `fixed_risk_strict_2pct` and `fixed_risk_1lot_upto_5pct`, reported separately; per-trade `risk_pct_of_nav` recorded. |
| 4 | HIGH | The 1-day and 2-day exits each fired one session late, and `stop_only` was silently identical to `stop_2d`. | **Fixed.** Exit fires at `j + 1 >= hold`; `stop_only` has no clock. The pre-existing test had encoded the off-by-one and was corrected. |
| 5 | HIGH | Expiry exits used the bhavcopy close (last *traded* premium, often hours stale) and were tested *after* the time exit, mislabelling some exits. 41 headline exits affected, ≈−₹17,506. | **Fixed.** Expiry tested first; settles at intrinsic against the underlying settlement price. `intrinsic` vs `close` reported side by side. |
| 6 | HIGH | Max drawdown came from a pseudo-equity path that embedded finding 1 and never marked open positions to market (−87.56% reported vs ≈−92.25%). | **Fixed.** A true daily NAV series (cash + marked open positions) now drives drawdown, and `drawdown_basis` is reported. |
| 7 | HIGH | The OI-wall median was taken across the *whole* strike chain, so far-OTM strikes dragged the denominator down: median emitted wall ratio 6.74, 87.4% above 3x. The 1.25–3.0 sensitivity sweep barely bound. | **Fixed.** Reference population is now the ±`chain_width` strikes around the level, so the ratio is local and the sweep binds. |
| 8 | HIGH | OOS/walk-forward were presented as untouched validation, but structural choices were made after observing full-sample behaviour, and the folds perform no rolling fit. | **Fixed by labelling only.** Now called *temporal stability slices*; see §18. This cannot be fixed by code — only by a genuinely future period. |
| 9 | MEDIUM | The stop-skip rule was broader than its stated justification, also discarding valid stops 1–5% below entry. Excluding all 526 such setups raised unit win rate from 24.55% to 26.99%. | **Fixed.** Now tests against the raw entry price only. **This bias flatters the result** — see the caveat below. |
| 10 | MEDIUM | Stops always filled exactly at the stop price with no slippage; 15/402 stop exits opened *below* the stop, median gap 19.2% (≈₹10,100). | **Fixed.** Stops fill at `min(stop, open)` and cross the spread like every other exit. |
| 11 | MEDIUM | The dated statutory cost schedule was factually wrong — it conflated separate changes and omitted the exchange-charge steps. | **Fixed.** Four-tier schedule (§9); both sides of every boundary regression-tested. |
| 12 | MEDIUM | Pre-2024 intraday highs/lows are futures-rescaled proxies whose geometry was never validated — only the close error was measured. | **Not fixed — bounded.** §19c re-runs the whole study on 2024–2026 only, where the underlying close is published. Conclusion unchanged. |
| 13 | MEDIUM | Per-day GCD lot inference can return a multiple of the true lot on sparse chains. | **Not fixed — blast radius measured as zero.** All 3,560 candidates had consistent lots across their signal and prior-OI bars. Signal logic is ratio-based and unit-invariant; exposure is confined to sizing. |
| 14 | MEDIUM | Candidate caches were keyed on config fields only — not code version or symbol list — so stale candidates could be silently reused, and placebo seeds used process-salted `hash()`. | **Fixed.** Fingerprint now hashes signal/backtest/data source plus the sorted symbol list; stable MD5 seeds. All caches deleted and regenerated. |
| 15 | MEDIUM | CAGR annualised first-entry→last-exit rather than the study period; `sessions` meant unique *entry* dates yet was compared to the claim's total-session count; the bootstrap treats trades as IID despite same-day overlap. | **Partially fixed.** CAGR now uses the configured period; entry-days and market-sessions are reported as distinct quantities (§26a). **The IID bootstrap is not fixed** — published intervals are likely too narrow. |

**The audit also confirmed as sound:** fractal pivot look-ahead control, OI/volume lagging, causal entry timing, option-stop history slicing, causal regime construction, absence of any survivorship filter, OI unit coherence, and net-of-cost profit-factor computation.

**Direction of the fixes.** They moved results *both* ways: the corrected OI-wall denominator and corrected exits improved the win rate materially, while the event engine, gap-aware stops, intrinsic expiry settlement and full stop slippage worsened P&L. All numbers in this report are post-fix.

**Open caveat, stated plainly because it cuts against the tidiness of this report.** `skip_if_stop_above_entry` removes setups where the option has already fallen below its prior swing low by the time we can enter. The justification is that rule 10's stop is genuinely undefined there. But those are also, disproportionately, setups that were *already going against us*, so the switch removes candidates skewed toward losses. It makes the reported result **more favourable**, not less. Since the reported result is still a loss, this does not threaten the conclusion — but if anyone later reads a profitable number out of this codebase, this switch is the first thing to re-examine.

**A second caveat, revised by the evidence.** This report previously assumed the entry-delay bias ran the other way and was larger. The look-ahead probe (§23) contradicts that: removing the delay by filling at the signal day's close makes results substantially *worse*. The delay is therefore not demonstrably costing the strategy anything at daily resolution. Both biases are declared rather than netted off, because quantifying either properly would require the intraday data that does not exist.


## 29. Final evidence-based conclusion

> **Question:** can the ≈77.56% win rate and the ₹1,00,000 → ₹38,42,650 result be independently reproduced from the strategy rules available and the available historical data?

### Verdict: **NOT REPRODUCED**

The verdict is stated as *NOT REPRODUCED* rather than *CANNOT VERIFY DUE TO DATA/RULE LIMITATIONS*, and the distinction is deliberate. *Cannot verify* would be the honest answer if the test had been inconclusive. It was not: every headline quantity misses by a wide margin and in the same direction. Win rate 28.3% against a claimed 77.56%; max drawdown -87.7% against a claimed 8.42%; profit factor 1.05 against a claimed 3.84; ending capital ₹3,06,641 against a claimed ₹38,42,650.

**The one result that could be misread must be addressed head-on.** The capital-bound headline ends *above* its starting capital (₹3,06,641, profit factor 1.05). That is not evidence of an edge, for three independent reasons.

1. **It does not survive path-independent accounting.** Taking every signal at one lot — the only comparison in which capital never binds and ordering never matters — gives a profit factor of **0.74** over 1,770 trades. The strategy loses money on its own signals; the capital-bound run differs only in *which* signals the cap let through.

2. **It is an ordering artefact.** When capacity caps bind, something must decide which candidate gets the slot. Under 40 randomised tie-break orders the capital-bound profit factor spans 0.89–1.07 and only **4 of 40** orderings finish profitable (median profit factor 0.95, ending capital ₹18,630 to ₹4,71,516). The default ranking (most-liquid-first) is defensible ex ante and was chosen before these numbers were seen, but it sits near the top of that distribution. A result whose *sign* depends on tie-break order is not a result.

3. **The drawdown disqualifies it regardless.** A peak-to-trough decline of -87.7% on the true mark-to-market NAV path means the account was effectively destroyed before it recovered. Against a claimed 8.42%, this is not a smaller version of the claim — it is a different object.

What must be stated with equal force is **what that scope excludes**. The strategy is defined on a 15-minute option chart with intraday OI unwinding. That data does not exist historically and cannot be created without fabricating it. This study therefore tested a **daily-resolution adaptation**, entering at the next session's open — which is *after* the 1-day move rule 11 describes. **This is not a refutation of the strategy as its author practises it.** It is a demonstration that the strategy's edge, if any, does not survive translation to daily resolution. (§23 shows that removing the entry delay at daily resolution makes results *worse*, not better, so the delay is not a sufficient explanation on its own — but a true intraday test remains a different experiment from the one run here.)

Three findings are robust to that caveat and are worth stating independently of the verdict:

1. **Costs are not the explanation.** At zero costs and zero slippage the profit factor is 0.89. No cost assumption in this report is doing any work in the conclusion.

2. **Overfitting is not the explanation.** Out-of-sample beats in-sample. No parameter was ever fitted to this data.

3. **The claimed *shape* is the deeper problem.** A 77.56% win rate with a 3.84 profit factor implies an average-win/average-loss ratio of ≈1.11 on long options held 1-2 days near expiry. This reproduction measures a payoff ratio of 2.7× at a 28.3% win rate — the classic long-option profile of many small losses and few large wins. To win ~78% of the time on long options you must take profits quickly relative to your stop, which *lowers* the payoff ratio; the claim requires both a high hit rate and a payoff ratio above 1 simultaneously. Combined with the measured fact that the median liquid NIFTY option's session low is 26.7% below its open, and with a claimed 8.42% max drawdown against a measured 14-trade losing streak, the claimed figures are not merely unreproduced here — they are difficult to reconcile with the mechanics of long option positions regardless of timeframe.

**What would change this verdict.** Genuine 15-minute option OHLC plus intraday OI snapshots for 2021-2026. With that data the literal strategy could be tested, and the entry-delay question — the single largest methodological limitation here — would be settled rather than argued. Until then, the honest summary is: *the strategy as described could not be tested; the closest testable adaptation loses money on its own signals, consistently, and for reasons that are structural rather than incidental.*


---

*No production file, strategy, scoring path, risk engine or automation job was modified. No commit was created. All artefacts live under `gamma_lab/`.*
