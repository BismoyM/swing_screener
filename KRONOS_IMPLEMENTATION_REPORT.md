# Kronos Forecast — Research Backtest Report

> **RESEARCH ONLY.** Kronos is evaluated as a separate, forward-path confirmation experiment. **No live strategy weights, `decision_engine`, `config.CRITERIA`, or the Multibagger Radar were modified.** This report decides only whether Kronos *earns* a place in scoring later.

Generated: 2026-08-15 13:21:09

## Verdict: PROMISING 🟡

- **Existing + Kronos (Arm C) beat Existing (Arm A)** on **2 / 5** horizons (validation split).
- **Kronos cross-sectional RankIC positive** on **3 / 5** horizons.

Success criterion (declared before running): *Existing + Kronos must materially improve forward-selection metrics vs Existing on the unseen validation period.* Thresholds were fixed a-priori (tech ≥ 35, prob_up ≥ 0.50) and never tuned on validation.

### Verdict detail (validation)

| Horizon | A mean % | C mean % | A hit % | C hit % | Kronos RankIC | C beats A |
|--:|--:|--:|--:|--:|--:|:--:|
| 1D | -0.17 | -0.18 | 43.9 | 43.6 | -0.023 | no |
| 3D | -0.00 | 0.05 | 48.8 | 48.3 | -0.001 | no |
| 5D | 0.22 | 0.32 | 51.1 | 53.1 | 0.021 | no |
| 10D | 0.10 | 0.31 | 49.0 | 49.2 | 0.018 | yes |
| 20D | 0.26 | 0.92 | 50.9 | 52.5 | 0.052 | yes |

## Method

- **Point-in-time:** at each formation date *t*, only bars ≤ *t* feed Kronos and the technical arm; future bars label outcomes. No look-ahead.
- **Kronos signal:** 10 independent sample paths (via `predict_batch`, `sample_count=1`) of length 20; `prob_up`/votes/expected move read per horizon.
- **Arm A** = verbatim replica of `main.score_technical` on the real `technical.add_all` + `config.CRITERIA`.
- **Arms:** A = technical (select tech ≥ 35); B = Kronos (select prob_up ≥ 0.50); C = A ∧ B.
- **Validation:** last 35% of formation dates held out; verdict computed there only.

### Configuration

| Key | Value | | Key | Value |
|:--|:--|--|:--|:--|
| Universe | Nifty 100 | | Symbols used | 90 |
| Period | 2019-01-01 → 2026-08-15 | | Formation dates | 146 |
| Lookback | 400 bars | | Date step | 10 td |
| Horizons | 1D, 3D, 5D, 10D, 20D | | Samples/stock | 10 |
| Sampling T | 0.80 | | top_p | 0.90 |
| Validation dates | 51 | | Device | mps |
| Total observations | 63020 | | Compute time | 9251 s |

## Results — Validation split (unseen)

Metrics are for the *selected basket* per arm. RankIC/IC-IR are cross-sectional (per-date Spearman of signal vs forward return, averaged). FPR = share of bullish-flagged names that fell. MFE/MAE = realised favourable/adverse excursion.

| Horizon | Arm | N sel | Mean % | Median % | Hit % | Dir.Acc % | RankIC | IC-IR | FPR % | MFE % | MAE % |
|--:|:--|--:|--:|--:|--:|--:|--:|--:|--:|--:|--:|
| 1D | Baseline (all) | 4550 | -0.11 | -0.06 | 46.5 | — | — | — | — | — | — |
| 1D | A · Technical | 2045 | -0.17 | -0.14 | 43.9 | 48.0 | -0.028 | -0.18 | 56.1 | 1.17 | -1.28 |
| 1D | B · Kronos | 2633 | -0.10 | -0.03 | 47.0 | 51.5 | -0.023 | -0.21 | 53.0 | 1.21 | -1.30 |
| 1D | C · Tech+Kronos | 1014 | -0.18 | -0.16 | 43.6 | 50.6 | -0.019 | -0.14 | 56.4 | 1.13 | -1.27 |
| 3D | Baseline (all) | 4550 | 0.05 | -0.03 | 49.4 | — | — | — | — | — | — |
| 3D | A · Technical | 2045 | -0.00 | -0.07 | 48.8 | 49.6 | -0.005 | -0.04 | 51.2 | 2.15 | -2.15 |
| 3D | B · Kronos | 2439 | 0.14 | 0.06 | 50.9 | 51.4 | -0.001 | -0.01 | 49.1 | 2.26 | -2.21 |
| 3D | C · Tech+Kronos | 814 | 0.05 | -0.09 | 48.3 | 50.0 | -0.004 | -0.03 | 51.7 | 2.10 | -2.17 |
| 5D | Baseline (all) | 4550 | 0.27 | 0.16 | 52.1 | — | — | — | — | — | — |
| 5D | A · Technical | 2045 | 0.22 | 0.12 | 51.1 | 48.9 | -0.018 | -0.12 | 48.9 | 2.91 | -2.75 |
| 5D | B · Kronos | 2319 | 0.40 | 0.32 | 54.6 | 51.9 | 0.021 | 0.19 | 45.4 | 3.13 | -2.81 |
| 5D | C · Tech+Kronos | 734 | 0.32 | 0.28 | 53.1 | 48.9 | 0.008 | 0.06 | 46.9 | 2.94 | -2.89 |
| 10D | Baseline (all) | 4550 | 0.30 | 0.10 | 50.8 | — | — | — | — | — | — |
| 10D | A · Technical | 2045 | 0.10 | -0.10 | 49.0 | 48.3 | -0.028 | -0.20 | 51.0 | 4.12 | -4.09 |
| 10D | B · Kronos | 2050 | 0.45 | 0.08 | 50.5 | 49.8 | 0.018 | 0.15 | 49.5 | 4.41 | -4.06 |
| 10D | C · Tech+Kronos | 626 | 0.31 | -0.12 | 49.2 | 49.0 | -0.019 | -0.17 | 50.8 | 4.25 | -4.06 |
| 20D | Baseline (all) | 4550 | 0.53 | 0.17 | 51.1 | — | — | — | — | — | — |
| 20D | A · Technical | 2045 | 0.26 | 0.15 | 50.9 | 49.7 | -0.032 | -0.19 | 49.1 | 5.90 | -5.87 |
| 20D | B · Kronos | 1661 | 1.18 | 0.42 | 52.8 | 50.5 | 0.052 | 0.33 | 47.2 | 6.65 | -5.51 |
| 20D | C · Tech+Kronos | 497 | 0.92 | 0.41 | 52.5 | 49.4 | -0.007 | -0.06 | 47.5 | 6.36 | -5.67 |

## Probability calibration (validation)

Does *X/10 bullish* correspond to a higher realised hit rate?

**Horizon 1D**

| Bullish votes | N | Emp. P(up) | Mean fwd % | Median fwd % |
|:--|--:|--:|--:|--:|
| <=5/10 | 2452 | 0.454 | -0.13 | -0.10 |
| 5/10 | 535 | 0.436 | -0.13 | -0.13 |
| 6/10 | 493 | 0.456 | -0.21 | -0.08 |
| 7/10 | 514 | 0.477 | 0.07 | -0.01 |
| 8/10 | 429 | 0.473 | -0.17 | -0.01 |
| 9/10 | 367 | 0.504 | -0.06 | 0.01 |
| 10/10 | 295 | 0.495 | -0.06 | 0.00 |

**Horizon 5D**

| Bullish votes | N | Emp. P(up) | Mean fwd % | Median fwd % |
|:--|--:|--:|--:|--:|
| <=5/10 | 2685 | 0.502 | 0.18 | 0.03 |
| 5/10 | 454 | 0.537 | 0.37 | 0.31 |
| 6/10 | 418 | 0.545 | 0.37 | 0.28 |
| 7/10 | 386 | 0.544 | 0.30 | 0.31 |
| 8/10 | 369 | 0.558 | 0.40 | 0.47 |
| 9/10 | 321 | 0.536 | 0.40 | 0.22 |
| 10/10 | 371 | 0.558 | 0.58 | 0.38 |

## Performance by market regime (validation, 5D)

| Regime | N | A mean % | A hit % | B mean % | B hit % | C mean % | C hit % |
|:--|--:|--:|--:|--:|--:|--:|--:|
| BEAR | 804 | 1.30 | 56.0 | 1.07 | 59.5 | 1.53 | 61.6 |
| BULL | 2048 | 0.24 | 52.3 | 0.59 | 58.5 | 0.12 | 53.0 |
| SIDEWAYS | 1698 | -0.10 | 47.9 | -0.05 | 49.4 | 0.25 | 51.4 |

## Results — In-sample split (reference only)

| Horizon | Arm | N sel | Mean % | Median % | Hit % | Dir.Acc % | RankIC | IC-IR | FPR % | MFE % | MAE % |
|--:|:--|--:|--:|--:|--:|--:|--:|--:|--:|--:|--:|
| 1D | Baseline (all) | 8054 | 0.11 | 0.06 | 51.9 | — | — | — | — | — | — |
| 1D | A · Technical | 4582 | 0.18 | 0.09 | 52.5 | 51.0 | -0.009 | -0.06 | 47.5 | 1.57 | -1.14 |
| 1D | B · Kronos | 4560 | 0.19 | 0.13 | 53.7 | 51.9 | 0.013 | 0.10 | 46.3 | 1.56 | -1.12 |
| 1D | C · Tech+Kronos | 2335 | 0.19 | 0.10 | 53.0 | 49.9 | 0.007 | 0.05 | 47.0 | 1.59 | -1.14 |
| 3D | Baseline (all) | 8054 | 0.49 | 0.29 | 54.6 | — | — | — | — | — | — |
| 3D | A · Technical | 4582 | 0.68 | 0.44 | 56.8 | 53.2 | 0.017 | 0.12 | 43.2 | 3.03 | -2.06 |
| 3D | B · Kronos | 3754 | 0.65 | 0.39 | 56.5 | 49.9 | -0.014 | -0.10 | 43.5 | 2.88 | -2.04 |
| 3D | C · Tech+Kronos | 1657 | 0.77 | 0.56 | 57.9 | 48.7 | -0.002 | -0.01 | 42.1 | 3.07 | -2.04 |
| 5D | Baseline (all) | 8054 | 0.75 | 0.49 | 56.0 | — | — | — | — | — | — |
| 5D | A · Technical | 4582 | 0.92 | 0.59 | 56.9 | 51.9 | 0.010 | 0.07 | 43.1 | 4.03 | -2.82 |
| 5D | B · Kronos | 3279 | 1.00 | 0.75 | 59.2 | 51.1 | -0.008 | -0.06 | 40.8 | 3.83 | -2.68 |
| 5D | C · Tech+Kronos | 1349 | 1.22 | 0.77 | 60.0 | 47.4 | 0.007 | 0.06 | 40.0 | 4.13 | -2.63 |
| 10D | Baseline (all) | 8054 | 1.35 | 0.99 | 57.6 | — | — | — | — | — | — |
| 10D | A · Technical | 4582 | 1.51 | 1.07 | 58.0 | 51.5 | 0.001 | 0.01 | 42.0 | 5.79 | -3.87 |
| 10D | B · Kronos | 2725 | 1.89 | 1.56 | 62.7 | 49.9 | -0.001 | -0.01 | 37.3 | 5.60 | -3.52 |
| 10D | C · Tech+Kronos | 1033 | 2.17 | 1.75 | 64.3 | 46.1 | 0.002 | 0.02 | 35.7 | 5.99 | -3.36 |
| 20D | Baseline (all) | 8054 | 2.76 | 2.10 | 60.6 | — | — | — | — | — | — |
| 20D | A · Technical | 4582 | 2.98 | 2.17 | 61.3 | 52.2 | -0.005 | -0.03 | 38.7 | 8.80 | -5.30 |
| 20D | B · Kronos | 2170 | 3.72 | 3.12 | 65.9 | 47.4 | -0.026 | -0.14 | 34.1 | 8.82 | -4.67 |
| 20D | C · Tech+Kronos | 855 | 4.08 | 3.31 | 68.0 | 43.2 | -0.013 | -0.09 | 32.0 | 9.48 | -4.57 |

## Batch performance

| Symbols | Wall s | Sec/symbol | Peak RAM MB | Device |
|--:|--:|--:|--:|:--|
| 50 | 42.5 | 0.85 | 400 | mps |
| 100 | 67.6 | 0.68 | 400 | mps |
| 200 | 135.5 | 0.68 | 400 | mps |

> Do **not** run Kronos inline in fast interactive screening until this runtime is acceptable for the target universe.

## Caveats

- **Model:** Kronos-mini (4.1M params, Tokenizer-2k) — the smallest release; results are a floor, not a ceiling. Larger Kronos variants may differ.
- **Survivorship:** universe is today's Nifty constituents; delisted names absent.
- **Adjusted data:** yfinance `auto_adjust=True` (split/div adjusted). Live path would use `fetch.get_ohlcv` (Angel→yfinance).
- **Holidays:** future timestamps use business days, not the exact NSE holiday calendar (Kronos only uses weekday/day/month features).
- **Single universe / period:** widen symbols, dates, and add a second validation window before trusting any positive result.

## Next step

Signal is directionally positive but not decisive. Keep Kronos **research-only**; expand the universe/period and test larger Kronos variants before considering any scoring weight.

_Artifacts: `KRONOS_BACKTEST_RESULTS.csv` (raw per-observation), this report._
