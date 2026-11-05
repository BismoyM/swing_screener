# Trend-conditioned index credit spreads (NIFTY + BANKNIFTY monthly) -- options round 5

ai_assisted: true  |  folder: research_lab/options_r5/idx_trend_spreads/  |  account: Rs2,00,000  |  data: local EOD, 2021-01-01..2026-09-18

## Verdict (plain English)

**FAIL.** Selling a monthly NIFTY/BANKNIFTY credit spread on the side the trend points to does not make money, in-sample or out-of-sample. It wins often, but it loses money.

* **No config passed even the in-sample bar.** All 48 trend-conditioned configs lost money or broke even in 2021-23. The best made Rs733 in three years (0.12%/yr). The pre-registered fallback therefore picked the "closest" config, `S50|TS|k0.75|w4-8|ptN|g0`. In words: use the 50-day-average slope as the trend; sell a put spread in an uptrend and a call spread in a downtrend; short strike 0.75 SD out, wing 0.5 SD further; enter 4-8 sessions before the monthly expiry, only if IV_td - RV20 >= 0; hold to expiry; stop at a loss of 2x the credit.
* **Its one out-of-sample pass (2024-01..2026-09):** 47 trades, 74.5% won, net Rs-12,711 (-2.34%/yr on Rs2L). Max drawdown Rs-35,594, worst month Rs-25,147, 17.3 trades/yr. In-sample (2021-23): 65 trades, 70.8% won, Rs-25,653 (-4.28%/yr).
* **High win rate, losing money.** The >=70% win bar holds in both periods. But the average win is only ~Rs1.7-1.8k (one lot, ~Rs1.8k credit) and the average loss is ~Rs5.5-6.4k (2x-credit stops, often gapped through at the close). Break-even therefore needs ~76-78% wins, and the strategy wins 71-75%. This is the same trade-off as the round-3 condors.
* **Calendar years on Rs2L:** 2021: Rs-33,431 (20 trades, 60% won), 2022: Rs973 (22 trades, 73% won), 2023: Rs6,806 (23 trades, 78% won), 2024: Rs-336 (23 trades, 78% won), 2025: Rs-12,447 (17 trades, 71% won), 2026: Rs72 (7 trades, 71% won). Only 3 of 6 years were positive. Over the last 3 years (Rs2L at 31-Oct-2023, compounding monthly) it ends at Rs180,928 (20 positive / 8 negative months).
* **The trend filter has negative value.** Each trend config was compared with the same spreads without the filter (UP vs bull-put-always, TS vs both-sides). The filter improved net per trade in BOTH periods for only 4 of 48 configs, and total net for 9 of 48. On average it cost Rs243 per trade in-sample and Rs160 out-of-sample. Inside the unfiltered controls, the 'with-trend' trades lost in both periods. Puts sold while NIFTY/BANKNIFTY was above its 200-DMA lost about Rs580-670 per trade, while puts sold below it made money and calls sold above it made a little (Rs45/trade IS, Rs404/trade OOS). "Sell the side the trend points to" is backwards on these spreads. That last point is post-hoc and is not a validated rule.
* **It cannot scale on Rs2L.** The cap is Rs15,000 max loss per position, and a 0.5-SD-wide monthly spread is wide. Since the Nov-2024 lot increase, one lot of a 9-21-session spread fits the cap on only 10% (2025) / 5% (2026) of days, and positions are 1 lot. Even a year with every trade a full winner earns about Rs1.8k x ~20 trades = ~Rs35k gross.
* **Best of the rest (post-pick, not selectable):** the best trend config out-of-sample made Rs16,958 (3.12%/yr; `S50|TS|k0.75|w9-21|ptN|gN`). It lost Rs-47,804 in-sample. Only 2 of 48 configs were net-positive in both periods (`S50|UP|k1|w9-21|ptN|g0` and `BOTH|UP|k1|w9-21|ptN|g0`, which took identical trades in-sample: +Rs0.4k IS, +Rs5.7-7.0k OOS, ~1%/yr). Nothing here beats the live paper condor's ~+2.3%/yr in both periods, let alone 10%/yr.
* **Recommendation:** do not paper-trade or fund this family. Keep the existing condor book as the options data collector.

## Pass bar (pre-registered, applied literally to the pick)

| # | criterion | result | detail |
|---|---|---|---|
| 1 | win>=70%_IS_and_OOS | PASS | IS 70.8% / OOS 74.5% |
| 2 | net>=10%/yr_IS_and_OOS | FAIL | IS -4.28%/yr (Rs-25,653) / OOS -2.34%/yr (Rs-12,711) |
| 3 | profitable_years>=5of6 | FAIL | 3 of 6 positive: 2021 -33,431, 2022 973, 2023 6,806, 2024 -336, 2025 -12,447, 2026 72 |
| 4 | maxDD<=40k_worstMonth>=-20k | FAIL | maxDD IS -39,651 / OOS -35,594; worst month IS -16,851 / OOS -25,147 |
| 5 | trades>=20/yr_each_period | FAIL | IS 21.7/yr (65) / OOS 17.3/yr (47) |
| 6 | robust_2x_and_neighbours | FAIL | OOS net at 2x slippage Rs-16,639; neighbours OOS net>0: 1 of 7 |

Verdict rule: PASS needs all six; NEAR_MISS needs criterion 1 and net > 0 in both periods. Net is negative in both periods -> **FAIL**.

## What was tested

* **Instruments:** NIFTY and BANKNIFTY monthly contracts only (the front monthly of each calendar month, as in round 3), one shared Rs2L account. Defined-risk vertical credit spreads only.
* **Trend states (day-d close):** T200 = close above/below the 200-DMA; S50 = 50-DMA higher/lower than 20 sessions ago; BOTH = both agree (otherwise neutral). NIFTY uses the official close. BANKNIFTY uses the panel close (2021-23 is a put-call-parity reconstruction), back-filled for 2019-06..2020-12 with a 13-bank basket so that the 200-DMA exists on day one. Validation (bn_backfill_check.out): out-of-window daily-return correlation 0.995, trend-state agreement 98-99%. A sensitivity without the back-fill is reported.
* **Side rules:** TS = put spread in an uptrend, call spread in a downtrend, nothing when neutral. UP = put spread in an uptrend, otherwise nothing.
* **Spread:** short strike 0.75 or 1.0 SD OTM, long wing a further 0.5 SD (SD = PCP spot x ATM IV_td x sqrt(sessions/252)). Strikes must be within max(1.5 steps, 0.1 SD) of target. IV is Black-76 on a trading-day clock, the same unit as RV20.
* **Entry:** window 9-21 or 4-8 sessions to expiry, at the day-d settle. At most one open position per index; re-entry while flat is allowed, but not on an exit day. Optional gate: IV_td - RV20 >= 0.
* **Exits (EOD only):** stop when the loss reaches 2x the credit. Optional profit-take at 50% of credit. Both are checked at the close from the day after entry, on screened marks; otherwise cash-settled at FSP.
* **Costs:** slippage max(1% of premium, Rs0.05) per leg per fill; 2x = max(2%, Rs0.10). Charges come from gamma_lab.costs.option_charges per leg with the dated STT schedule and Rs20/order, plus 0.15% sale STT from 2026-04-01 (conservative) and exercise STT on long ITM legs at expiry (0.125%; 0.15% from 2026-04, conservative).
* **Risk:** lots = floor(Rs15,000 / max loss per lot); skip if one lot exceeds the cap. Margin per position = width x units + 2% of notional (+2% for expiries from 2024-11-20, reserved for expiry day). Total margin <= Rs1.8L.
* **Liquidity:** every leg passes the bmc_lib no-arbitrage + put-call-parity screens, with volume >= 50 lots and OI >= 50 lots on the entry day. Stop marks must pass the price screens; otherwise the next clean day is used.
* **Grid (prereg.json):** 3 trend states x 2 side rules x the half-fraction (I = -ABCD) of short SD x window x profit-take x gate = 48 trend configs, plus 16 controls (the same 8 spread settings without the trend filter: C-P = bull put always, C-B = both sides) = 64. The full 96-combination grid would exceed the 64 cap; the half-fraction keeps every value of every axis. The four out-of-fraction neighbours of the pick were run post-pick.
* **Procedure:** prereg.json written 2026-11-04T22:27:01 (sha256 of the 7 code files inside), after structural checks only (explore_structure.out, smoke_test.out). The IS run (run_is.out) covers 64 configs x 2 slippages on 2021-01..2023-12, and selection.json was written 2026-11-04T22:27:24. A dry run of the OOS scripts on IS dates (dry_*) came next. The ONE OOS pass ran at 2026-11-04T22:28:48 (oos_pass.out). The post-pick diagnostics (postpick.out) and post-hoc descriptive diagnostics (diag_posthoc.out, audit_trades.out) followed.

## The pick: in-sample vs out-of-sample

| period | trades | win % | net Rs | %/yr on Rs2L | max DD (daily MTM) | worst month | trades/yr | net at 2x slip |
|---|---|---|---|---|---|---|---|---|
| IS 2021-01..2023-12 | 65 | 70.8 | -25,653 | -4.28 | -39,651 | -16,851 | 21.7 | -29,685 |
| OOS 2024-01..2026-09-18 | 47 | 74.5 | -12,711 | -2.34 | -35,594 | -25,147 | 17.3 | -16,639 |

Exit mix: IS: 48 held to expiry (96% of them won), 17 stopped (avg Rs-5,625); OOS: 35 held to expiry (100% of them won), 12 stopped (avg Rs-6,352).
Typical position: 1 lot, credit ~Rs1,817, max loss ~Rs12,506, charges ~Rs54 per trade, margin ~Rs35,850.

### Calendar years (each year starting from Rs2L; yearly.csv)

| year | trades | wins | win_pct | net_rs | end_value | positive_months | negative_months | worst_trade | note |
|---|---|---|---|---|---|---|---|---|---|
| 2021 | 20 | 12 | 60 | -33,431 | 166,569 | 4 | 6 | -11,184 |  |
| 2022 | 22 | 16 | 72.7 | 973 | 200,973 | 8 | 3 | -7,361 |  |
| 2023 | 23 | 18 | 78.3 | 6,806 | 206,806 | 9 | 3 | -9,951 |  |
| 2024 | 23 | 18 | 78.3 | -336 | 199,664 | 8 | 3 | -8,165 |  |
| 2025 | 17 | 12 | 70.6 | -12,447 | 187,553 | 7 | 3 | -8,963 |  |
| 2026 | 7 | 5 | 71.4 | 72 | 200,072 | 4 | 1 | -5,587 | partial: to 2026-09-18 (data end) |

### Last 3 years, month by month (Rs2L at 31-Oct-2023, compounding; monthly_last3y.csv)

| month | trades_closed | wins | net_rs | running_value |
|---|---|---|---|---|
| 2023-11 | 1 | 0 | -5,364 | 194,636 |
| 2023-12 | 1 | 1 | 1,226 | 195,829 |
| 2024-01 | 3 | 1 | -11,424 | 184,644 |
| 2024-02 | 2 | 2 | 3,084 | 187,491 |
| 2024-03 | 2 | 2 | 3,556 | 190,825 |
| 2024-04 | 4 | 2 | -4,565 | 186,469 |
| 2024-05 | 2 | 2 | 2,759 | 189,041 |
| 2024-06 | 0 | 0 | 0 | 189,041 |
| 2024-07 | 2 | 2 | 3,747 | 192,583 |
| 2024-08 | 1 | 1 | 1,224 | 193,762 |
| 2024-09 | 2 | 2 | 2,549 | 196,231 |
| 2024-10 | 1 | 1 | 1,541 | 197,742 |
| 2024-11 | 2 | 1 | -6,862 | 190,958 |
| 2024-12 | 2 | 2 | 4,056 | 194,830 |
| 2025-01 | 2 | 2 | 4,029 | 198,755 |
| 2025-02 | 2 | 2 | 5,338 | 204,060 |
| 2025-03 | 3 | 0 | -25,147 | 178,402 |
| 2025-04 | 0 | 0 | 0 | 178,402 |
| 2025-05 | 0 | 0 | 0 | 178,402 |
| 2025-06 | 2 | 2 | 3,372 | 181,410 |
| 2025-07 | 1 | 0 | -4,565 | 177,270 |
| 2025-08 | 1 | 1 | 2,571 | 179,548 |
| 2025-09 | 2 | 2 | 3,963 | 183,106 |
| 2025-10 | 2 | 1 | -5,434 | 178,131 |
| 2025-11 | 1 | 1 | 1,797 | 179,732 |
| 2025-12 | 1 | 1 | 1,629 | 181,196 |
| 2026-01 | 2 | 0 | -10,612 | 171,581 |
| 2026-02 | 0 | 0 | 0 | 171,581 |
| 2026-03 | 0 | 0 | 0 | 171,581 |
| 2026-04 | 0 | 0 | 0 | 171,581 |
| 2026-05 | 1 | 1 | 2,796 | 173,979 |
| 2026-06 | 1 | 1 | 2,124 | 175,827 |
| 2026-07 | 1 | 1 | 2,042 | 177,622 |
| 2026-08 | 2 | 2 | 3,722 | 180,928 |
| 2026-09 | 0 | 0 | 0 | 180,928 |

## The whole grid (IS = selection data; OOS = post-pick diagnostic, never used for selection)

| config | IS_trades | IS_win | IS_net | IS_net2x | OOS_trades | OOS_win | OOS_net | OOS_net2x | OOS_%/yr | OOS_max_dd |
|---|---|---|---|---|---|---|---|---|---|---|
| T200\|TS\|k0.75\|w4-8\|ptN\|g0 | 64 | 70.31 | -31,780 | -42,271 | 46 | 65.22 | -40,152 | -41,656 | -7.39 | -59,678 |
| T200\|TS\|k0.75\|w4-8\|pt50\|gN | 99 | 72.73 | -83,467 | -103,402 | 73 | 71.23 | -67,640 | -75,671 | -12.45 | -82,464 |
| T200\|TS\|k0.75\|w9-21\|ptN\|gN | 50 | 64 | -56,398 | -61,340 | 36 | 72.22 | -10,873 | -33,361 | -2 | -28,290 |
| T200\|TS\|k0.75\|w9-21\|pt50\|g0 | 68 | 77.94 | -31,446 | -37,500 | 36 | 75 | -18,197 | -33,844 | -3.35 | -23,926 |
| T200\|TS\|k1\|w4-8\|ptN\|gN | 75 | 62.67 | -61,184 | -65,826 | 53 | 69.81 | -22,425 | -32,408 | -4.13 | -36,420 |
| T200\|TS\|k1\|w4-8\|pt50\|g0 | 79 | 67.09 | -60,972 | -68,688 | 61 | 75.41 | -35,565 | -34,254 | -6.55 | -43,761 |
| T200\|TS\|k1\|w9-21\|ptN\|g0 | 42 | 73.81 | -9,683 | -8,067 | 28 | 75 | -6,634 | 3,819 | -1.22 | -24,834 |
| T200\|TS\|k1\|w9-21\|pt50\|gN | 76 | 81.58 | -16,244 | -21,652 | 53 | 79.25 | -8,710 | -6,039 | -1.6 | -18,405 |
| T200\|UP\|k0.75\|w4-8\|ptN\|g0 | 57 | 70.18 | -29,518 | -34,027 | 35 | 65.71 | -25,438 | -24,896 | -4.68 | -33,974 |
| T200\|UP\|k0.75\|w4-8\|pt50\|gN | 87 | 71.26 | -87,118 | -102,099 | 58 | 68.97 | -59,945 | -65,346 | -11.04 | -66,755 |
| T200\|UP\|k0.75\|w9-21\|ptN\|gN | 42 | 69.05 | -28,930 | -32,698 | 34 | 67.65 | -23,185 | -45,722 | -4.27 | -37,842 |
| T200\|UP\|k0.75\|w9-21\|pt50\|g0 | 60 | 80 | -15,467 | -20,243 | 32 | 68.75 | -29,853 | -45,354 | -5.5 | -33,960 |
| T200\|UP\|k1\|w4-8\|ptN\|gN | 66 | 63.64 | -51,959 | -55,970 | 43 | 69.77 | -15,151 | -23,245 | -2.79 | -22,508 |
| T200\|UP\|k1\|w4-8\|pt50\|g0 | 69 | 69.57 | -45,153 | -52,089 | 47 | 72.34 | -34,344 | -35,951 | -6.32 | -36,910 |
| T200\|UP\|k1\|w9-21\|ptN\|g0 | 40 | 77.5 | 733 | -1,735 | 26 | 69.23 | -15,450 | -3,251 | -2.84 | -31,678 |
| T200\|UP\|k1\|w9-21\|pt50\|gN | 74 | 85.14 | -6,719 | -11,979 | 47 | 74.47 | -17,825 | -13,132 | -3.28 | -24,520 |
| S50\|TS\|k0.75\|w4-8\|ptN\|g0 | 65 | 70.77 | -25,653 | -29,685 | 47 | 74.47 | -12,711 | -16,639 | -2.34 | -35,594 |
| S50\|TS\|k0.75\|w4-8\|pt50\|gN | 103 | 74.76 | -76,428 | -85,346 | 74 | 78.38 | -30,196 | -35,270 | -5.56 | -46,413 |
| S50\|TS\|k0.75\|w9-21\|ptN\|gN | 52 | 63.46 | -47,804 | -49,917 | 35 | 80 | 16,958 | -4,700 | 3.12 | -11,947 |
| S50\|TS\|k0.75\|w9-21\|pt50\|g0 | 70 | 78.57 | -20,903 | -27,073 | 37 | 81.08 | -944 | -12,703 | -0.17 | -19,542 |
| S50\|TS\|k1\|w4-8\|ptN\|gN | 76 | 67.11 | -30,200 | -34,402 | 53 | 75.47 | -9,908 | -14,829 | -1.82 | -21,983 |
| S50\|TS\|k1\|w4-8\|pt50\|g0 | 83 | 68.67 | -60,926 | -69,048 | 62 | 82.26 | -15,204 | -15,244 | -2.8 | -22,545 |
| S50\|TS\|k1\|w9-21\|ptN\|g0 | 43 | 74.42 | -7,566 | -5,965 | 27 | 85.19 | 14,911 | 15,567 | 2.75 | -14,207 |
| S50\|TS\|k1\|w9-21\|pt50\|gN | 72 | 80.56 | -14,147 | -22,432 | 54 | 83.33 | 227 | -1,039 | 0.04 | -17,064 |
| S50\|UP\|k0.75\|w4-8\|ptN\|g0 | 45 | 66.67 | -35,407 | -31,473 | 33 | 72.73 | -10,690 | -14,244 | -1.97 | -22,456 |
| S50\|UP\|k0.75\|w4-8\|pt50\|gN | 66 | 69.7 | -72,931 | -78,488 | 51 | 74.51 | -36,279 | -40,689 | -6.68 | -46,880 |
| S50\|UP\|k0.75\|w9-21\|ptN\|gN | 33 | 72.73 | -10,011 | -12,433 | 29 | 75.86 | 2,327 | -18,972 | 0.43 | -13,874 |
| S50\|UP\|k0.75\|w9-21\|pt50\|g0 | 48 | 79.17 | -15,545 | -18,983 | 25 | 72 | -17,911 | -27,779 | -3.3 | -24,995 |
| S50\|UP\|k1\|w4-8\|ptN\|gN | 49 | 61.22 | -38,449 | -41,370 | 39 | 71.79 | -15,072 | -18,119 | -2.77 | -25,416 |
| S50\|UP\|k1\|w4-8\|pt50\|g0 | 57 | 68.42 | -40,147 | -46,414 | 42 | 78.57 | -18,074 | -21,264 | -3.33 | -22,856 |
| S50\|UP\|k1\|w9-21\|ptN\|g0 | 31 | 77.42 | 428 | -1,403 | 22 | 81.82 | 6,971 | 12,170 | 1.28 | -14,207 |
| S50\|UP\|k1\|w9-21\|pt50\|gN | 51 | 86.27 | -2,028 | -8,234 | 38 | 76.32 | -12,215 | -7,688 | -2.25 | -19,048 |
| BOTH\|TS\|k0.75\|w4-8\|ptN\|g0 | 55 | 69.09 | -32,305 | -34,519 | 40 | 67.5 | -35,274 | -40,609 | -6.49 | -47,457 |
| BOTH\|TS\|k0.75\|w4-8\|pt50\|gN | 80 | 72.5 | -66,457 | -77,128 | 59 | 72.88 | -52,040 | -57,872 | -9.58 | -63,451 |
| BOTH\|TS\|k0.75\|w9-21\|ptN\|gN | 41 | 68.29 | -27,356 | -30,705 | 30 | 76.67 | 5,455 | -15,898 | 1 | -11,947 |
| BOTH\|TS\|k0.75\|w9-21\|pt50\|g0 | 57 | 78.95 | -20,278 | -24,861 | 29 | 75.86 | -12,431 | -22,606 | -2.29 | -20,034 |
| BOTH\|TS\|k1\|w4-8\|ptN\|gN | 62 | 61.29 | -48,290 | -52,087 | 45 | 68.89 | -28,684 | -33,429 | -5.28 | -36,541 |
| BOTH\|TS\|k1\|w4-8\|pt50\|g0 | 70 | 65.71 | -58,074 | -65,366 | 49 | 77.55 | -25,325 | -25,232 | -4.66 | -30,070 |
| BOTH\|TS\|k1\|w9-21\|ptN\|g0 | 35 | 74.29 | -7,697 | -5,507 | 23 | 82.61 | 8,788 | 13,962 | 1.62 | -14,207 |
| BOTH\|TS\|k1\|w9-21\|pt50\|gN | 58 | 82.76 | -8,848 | -15,569 | 43 | 79.07 | -8,644 | -4,392 | -1.59 | -18,405 |
| BOTH\|UP\|k0.75\|w4-8\|ptN\|g0 | 45 | 66.67 | -35,407 | -31,473 | 30 | 70 | -16,434 | -19,805 | -3.03 | -22,602 |
| BOTH\|UP\|k0.75\|w4-8\|pt50\|gN | 66 | 69.7 | -72,931 | -78,488 | 47 | 72.34 | -40,932 | -44,798 | -7.54 | -47,742 |
| BOTH\|UP\|k0.75\|w9-21\|ptN\|gN | 32 | 71.88 | -12,531 | -14,883 | 28 | 75 | 192 | -21,041 | 0.04 | -11,947 |
| BOTH\|UP\|k0.75\|w9-21\|pt50\|g0 | 47 | 78.72 | -16,999 | -20,344 | 24 | 70.83 | -20,046 | -29,848 | -3.69 | -22,154 |
| BOTH\|UP\|k1\|w4-8\|ptN\|gN | 49 | 61.22 | -38,449 | -41,370 | 36 | 69.44 | -18,912 | -21,828 | -3.48 | -24,923 |
| BOTH\|UP\|k1\|w4-8\|pt50\|g0 | 57 | 68.42 | -40,147 | -46,414 | 38 | 76.32 | -20,653 | -23,631 | -3.8 | -23,219 |
| BOTH\|UP\|k1\|w9-21\|ptN\|g0 | 31 | 77.42 | 428 | -1,403 | 21 | 80.95 | 5,664 | 10,907 | 1.04 | -14,207 |
| BOTH\|UP\|k1\|w9-21\|pt50\|gN | 51 | 86.27 | -2,028 | -8,234 | 37 | 75.68 | -12,864 | -8,281 | -2.37 | -18,405 |
| C-P\|k0.75\|w4-8\|ptN\|g0 | 63 | 73.02 | -18,618 | -23,517 | 45 | 68.89 | -16,078 | -21,069 | -2.96 | -31,489 |
| C-P\|k0.75\|w4-8\|pt50\|gN | 102 | 74.51 | -74,481 | -90,801 | 72 | 70.83 | -56,364 | -67,285 | -10.38 | -64,300 |
| C-P\|k0.75\|w9-21\|ptN\|gN | 46 | 69.57 | -29,017 | -26,115 | 36 | 69.44 | -18,261 | -40,819 | -3.36 | -38,758 |
| C-P\|k0.75\|w9-21\|pt50\|g0 | 65 | 81.54 | -10,415 | -15,588 | 37 | 72.97 | -22,756 | -38,650 | -4.19 | -31,838 |
| C-P\|k1\|w4-8\|ptN\|gN | 74 | 67.57 | -40,898 | -45,292 | 53 | 75.47 | -1,818 | -10,344 | -0.33 | -15,989 |
| C-P\|k1\|w4-8\|pt50\|g0 | 82 | 74.39 | -35,886 | -43,461 | 60 | 78.33 | -22,989 | -24,781 | -4.23 | -29,252 |
| C-P\|k1\|w9-21\|ptN\|g0 | 43 | 79.07 | 5,216 | 2,597 | 29 | 72.41 | -12,007 | -1,740 | -2.21 | -30,770 |
| C-P\|k1\|w9-21\|pt50\|gN | 79 | 86.08 | -2,815 | -8,740 | 52 | 75 | -18,835 | -16,273 | -3.47 | -27,406 |
| C-B\|k0.75\|w4-8\|ptN\|g0 | 124 | 79.84 | 40,776 | 25,245 | 76 | 73.68 | 2,366 | -8,453 | 0.44 | -37,885 |
| C-B\|k0.75\|w4-8\|pt50\|gN | 202 | 81.19 | -29,410 | -55,033 | 125 | 73.6 | -63,926 | -83,790 | -11.77 | -80,385 |
| C-B\|k0.75\|w9-21\|ptN\|gN | 105 | 61.9 | -104,594 | -101,961 | 65 | 76.92 | 21,763 | -568 | 4.01 | -24,991 |
| C-B\|k0.75\|w9-21\|pt50\|g0 | 138 | 75.36 | -67,911 | -78,581 | 78 | 80.77 | -3,412 | -23,398 | -0.63 | -32,801 |
| C-B\|k1\|w4-8\|ptN\|gN | 146 | 76.03 | -7,071 | -16,518 | 88 | 73.86 | -9,043 | -15,574 | -1.66 | -29,514 |
| C-B\|k1\|w4-8\|pt50\|g0 | 169 | 79.88 | -38,785 | -52,028 | 107 | 81.31 | -8,570 | -12,295 | -1.58 | -26,980 |
| C-B\|k1\|w9-21\|ptN\|g0 | 90 | 74.44 | -9,771 | -11,434 | 54 | 81.48 | 14,471 | 19,470 | 2.66 | -24,101 |
| C-B\|k1\|w9-21\|pt50\|gN | 156 | 81.41 | -25,866 | -33,841 | 112 | 82.14 | -1,583 | -9,588 | -0.29 | -16,666 |

* IS net > 0: 3/48 trend configs; OOS net > 0: 9/48 (5/48 at 2x slippage). Controls: IS 2/16, OOS 3/16.
* Trend configs with win >= 70% in both periods: 22/48. The win rate comes from the structure; profit does not.
* Spearman rank correlation, IS selection score vs OOS net (48 trend configs): 0.58; IS net vs OOS net: 0.66 (all 64: 0.49). The ranking carried over, but a ranking of losers: the IS-best configs were the least-bad OOS.
* Mean net by axis level (trend configs, IS / OOS): the 9-21 window, 1.0 SD shorts, no profit-take, the gate and the S50 state were each 'less bad'. The 9-21 window is less bad partly because the Rs15k cap blocks most of its entries.

## Does the trend filter add value? (pre-registered control comparison)

* Pick vs its matched control `C-B|k0.75|w4-8|ptN|g0`: per trade IS -395 vs 329, OOS -270 vs 31; total IS Rs-25,653 vs Rs40,776, OOS Rs-12,711 vs Rs2,366. The filter made the pick worse in both periods.
* Across the 48 trend configs, the filter beat its control in BOTH periods for 4/48 configs per trade and 9/48 on total net. The mean difference was Rs-243/trade IS and Rs-160/trade OOS.
* Inside the 16 unfiltered controls (pooled), split by side and by the trend state at entry (diag_posthoc.out):

| state | period | side | trend | trades | net_rs | per_trade |
|---|---|---|---|---|---|---|
| T200 | IS | C | down | 71 | -57,062 | -804 |
| T200 | IS | C | up | 505 | 22,568 | 45 |
| T200 | IS | P | down | 142 | 141,593 | 997 |
| T200 | IS | P | up | 966 | -556,646 | -576 |
| T200 | OOS | C | down | 58 | 1,693 | 29 |
| T200 | OOS | C | up | 281 | 113,400 | 404 |
| T200 | OOS | P | down | 131 | 84,981 | 649 |
| T200 | OOS | P | up | 619 | -417,116 | -674 |
| S50 | IS | C | down | 193 | -55,541 | -288 |
| S50 | IS | C | up | 383 | 21,047 | 55 |
| S50 | IS | P | down | 356 | 21,120 | 59 |
| S50 | IS | P | up | 752 | -436,174 | -580 |
| S50 | OOS | C | down | 90 | 40,095 | 446 |
| S50 | OOS | C | up | 249 | 74,997 | 301 |
| S50 | OOS | P | down | 223 | -197,248 | -885 |
| S50 | OOS | P | up | 527 | -134,887 | -256 |

  Puts sold in an uptrend (the trend rule's main trade) lost in both periods on both trend measures. Puts sold below the 200-DMA and calls sold above it made money in both periods. This is a post-hoc description of 16 overlapping configs (heavily correlated trades). It is a hypothesis at most, not a strategy.

## Sensitivities of the pick (pre-registered; informational)

| variant | period | trades | win | net | pct_per_year | max_dd | worst_month | trades_per_year | worst_trade |
|---|---|---|---|---|---|---|---|---|---|
| base | IS | 65 | 70.8 | -25,653 | -4.28 | -39,651 | -16,851 | 21.7 | -11,184 |
| base | OOS | 47 | 74.5 | -12,711 | -2.34 | -35,594 | -25,147 | 17.3 | -8,963 |
| slippage_2x | IS | 66 | 68.2 | -29,685 | -4.95 | -42,474 | -17,508 | 22 | -11,549 |
| slippage_2x | OOS | 47 | 74.5 | -16,639 | -3.06 | -36,946 | -26,499 | 17.3 | -9,577 |
| t_plus_1 | IS | 62 | 64.5 | -46,212 | -7.71 | -53,654 | -15,462 | 20.7 | -14,174 |
| t_plus_1 | OOS | 44 | 70.4 | -36,855 | -6.78 | -44,715 | -20,749 | 16.2 | -11,101 |
| entry_day_margin | IS | 65 | 70.8 | -25,653 | -4.28 | -39,651 | -16,851 | 21.7 | -11,184 |
| entry_day_margin | OOS | 52 | 73.1 | -24,020 | -4.42 | -46,903 | -25,147 | 19.2 | -10,226 |
| bn_own_history | IS | 63 | 71.4 | -20,281 | -3.38 | -33,623 | -12,871 | 21 | -11,184 |
| bn_own_history | OOS | 47 | 74.5 | -12,711 | -2.34 | -35,594 | -25,147 | 17.3 | -8,963 |
| NIFTY_only | IS | 34 | 70.6 | -10,572 | -1.76 | -23,965 | -11,184 | 11.3 | -11,184 |
| NIFTY_only | OOS | 27 | 74.1 | -7,437 | -1.37 | -19,718 | -8,165 | 9.9 | -8,165 |
| BANKNIFTY_only | IS | 31 | 71 | -15,081 | -2.52 | -20,138 | -8,219 | 10.3 | -9,951 |
| BANKNIFTY_only | OOS | 25 | 72 | -16,583 | -3.05 | -34,395 | -17,758 | 9.2 | -10,226 |

* t+1 entry (next day's settle) makes both periods much worse (IS -46.2k, OOS -36.9k). Entry-day margin (no expiry-day reservation) lets more trades in OOS and loses more (-24.0k). Without the BANKNIFTY back-fill, IS is -20.3k, so the back-fill does not drive the result. Both indices lose separately.

## Neighbours of the pick (criterion 6, post-pick)

| neighbour | in_half_fraction | IS_trades | IS_win | IS_net | OOS_trades | OOS_win | OOS_net | OOS_pct_per_year |
|---|---|---|---|---|---|---|---|---|
| T200\|TS\|k0.75\|w4-8\|ptN\|g0 | True | 64 | 70.3 | -31,780 | 46 | 65.2 | -40,152 | -7.39 |
| BOTH\|TS\|k0.75\|w4-8\|ptN\|g0 | True | 55 | 69.1 | -32,305 | 40 | 67.5 | -35,274 | -6.49 |
| S50\|UP\|k0.75\|w4-8\|ptN\|g0 | True | 45 | 66.7 | -35,407 | 33 | 72.7 | -10,690 | -1.97 |
| S50\|TS\|k1\|w4-8\|ptN\|g0 | False | 63 | 65.1 | -32,326 | 46 | 76.1 | -8,758 | -1.61 |
| S50\|TS\|k0.75\|w9-21\|ptN\|g0 | False | 46 | 67.4 | -23,653 | 27 | 77.8 | 10,205 | 1.88 |
| S50\|TS\|k0.75\|w4-8\|pt50\|g0 | False | 82 | 73.2 | -65,512 | 62 | 77.4 | -33,444 | -6.16 |
| S50\|TS\|k0.75\|w4-8\|ptN\|gN | False | 78 | 68 | -56,748 | 54 | 74.1 | -12,255 | -2.26 |

## Structural constraint: the Rs15k max-loss cap vs 0.5-SD-wide monthly spreads

Share of window-days on which ONE lot of the spread fits the Rs15,000 cap (both indices, both sides, both SDs; %):

| year | 4-8 | 9-21 |
|---|---|---|
| 2021 | 76 | 30 |
| 2022 | 82 | 24 |
| 2023 | 100 | 83 |
| 2024 | 100 | 88 |
| 2025 | 55 | 10 |
| 2026 | 42 | 5 |

Median 1-lot max loss (Rs):

| year | 4-8 | 9-21 |
|---|---|---|
| 2021 | 12,608 | 18,308 |
| 2022 | 11,191 | 18,061 |
| 2023 | 6,760 | 10,661 |
| 2024 | 7,486 | 11,152 |
| 2025 | 13,726 | 22,662 |
| 2026 | 15,880 | 25,777 |

Lots went from NIFTY 25-50 / BANKNIFTY 15-25 (2021-24) to 65-75 / 30-35 (2025-26). Wider SD in rupees plus bigger lots means the early-cycle window is mostly untradable on Rs2L at a Rs15k risk cap. Profit per winning trade stays ~Rs1.5-2k, so 10%/yr (Rs20k/yr) would need ~90% wins at ~20 trades/yr.

## Caveats

* EOD data only. Entries are at the day-d settle (last-30-minute VWAP) using day-d closes for the trend/IV/RV decision (the round-3 convention; a live engine deciding at ~15:00 sees slightly different numbers). Stops and profit-takes are checked at the close, never on the entry day. Intraday stop-outs and reversals are invisible, and a gap through the stop is filled at the next close (e.g. BANKNIFTY Sep-2023 sat 2 points under the stop, then gapped to 2.3x it).
* 2021-23 BANKNIFTY closes are put-call-parity reconstructions, and its 2020 history is a bank-basket back-fill (validated; the no-back-fill sensitivity is close). NIFTY uses the official close.
* Settles of thin strikes can be stale even after the no-arb / parity screens. The 50-lot volume / OI floor removes most of this; the pick's minimum entry-leg volume was 1128 lots.
* Margin is a SPAN proxy (width x units + exposure), reserving the expiry-day exposure margin for 2024-11-20+ expiries. A broker's real figure may differ. The sensitivity without the reservation is worse, not better.
* The 2026-04 STT rise (0.15% on option sales and exercise) is applied conservatively and was not independently verified.
* The grid is a half-fraction. Out-of-fraction combinations were not run except the pick's 4 neighbours, and every one of those also lost money in-sample.
* Positions still open on the last IS day (2023-12-29) or on 2026-09-18 are closed at that day's marks with slippage; none of the pick's trades was open on either date (its 4-8-session window positions are short-lived).
* Small samples: 65 IS and 47 OOS trades for the pick. One or two gap-through stops move a year by Rs10-20k.

## If someone still wanted to paper-trade it (not recommended)

A live paper engine would need the NIFTY and BANKNIFTY front-monthly option chains: about 15-25 strikes around +/-1.5 SD per side, with LTP/bid/ask/volume/OI, taken once a day at ~15:00-15:10 inside the entry window. That is ~60-100 quotes per index per day when a decision is due, plus 2 quotes per open leg at ~15:20 for the stop check. It would also need the official index closes (200-DMA / 50-DMA slope / RV20), a trading-session calendar for sessions to expiry, and the PCP spot for SD. Risk limits: one open spread per index, Rs15k max loss per position (skip if one lot exceeds), total margin <= Rs1.8L with the expiry-day exposure margin reserved, no entry on the day of an exit, and cash settlement at the official close on expiry day.

## Files

Every file in this folder is AI-generated (ai_assisted: true). Code, prereg.json, this report and the three deliverable CSVs carry the tag; machine outputs of the frozen scripts (selection.json, oos_pick.json, bar.json, *.out, intermediate CSVs) are left exactly as the hashed code wrote them.

* prereg.json, selection.json, oos_pick.json, oos_pass.started, bar.json: pre-registration, IS selection, the single OOS pass, verdict
* trades.csv (every trade of the pick, IS+OOS), yearly.csv, monthly_last3y.csv
* is_results.csv, is_trades_all.csv.gz, is_equity_all.csv.gz (IS, all 64 configs, 1x/2x); postpick_oos_results.csv, postpick_oos_trades_all.csv.gz (post-pick OOS grid); neighbours.csv, sensitivities.csv, filter_value.csv, with_vs_counter.csv
* code: its_lib.py (data, IV, spreads, costs), its_engine.py (engine, stats), configs.py (grid, selection rule), common.py, run_is.py, oos_pass.py, postpick.py, write_prereg.py; checks: bn_backfill_check.py, explore_structure.py, smoke_test.py; post-hoc: diag_posthoc.py, audit_trades.py; this report: make_report.py (outputs *.out)
