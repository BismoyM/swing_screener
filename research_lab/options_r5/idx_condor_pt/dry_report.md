# Round 5 -- index MONTHLY iron-condor book with profit-taking (NIFTY, BANKNIFTY, FINNIFTY, MIDCPNIFTY)

folder: `research_lab/options_r5/idx_condor_pt/` -- ai_assisted: true -- Rs2,00,000 account, EOD data, paper research only

## Verdict: **NEAR_MISS**  (pre-registered pick `H-L-g4-s1-k0-t2`)

| criterion | numbers | result |
|---|---|---|
| 1 win rate >= 70% in IS and OOS | IS 85.7% / OOS 100.0% | pass |
| 2 net >= 10%/yr on Rs2L in IS and OOS | IS 4.45%/yr (Rs26,677) / OOS 2.76%/yr (Rs5,503) | FAIL |
| 3 profitable in >= 5 of 6 calendar years | 2021: 9,017, 2022: 12,157, 2023: 5,503, 2024: 0, 2025: 0, 2026: 0 | FAIL |
| 4 max DD <= Rs40k and worst month >= -Rs20k, each period | IS DD -12,243, worst month -4,100; OOS DD -3,917, worst month 0 | pass |
| 5 >= 20 trades/yr in each period | IS 21 (7.0/yr) / OOS 2 (2.0/yr) | FAIL |
| 6 OOS net > 0 at 2x slippage AND majority of neighbours OOS net > 0 | OOS 2x net Rs5,314; neighbours positive 5/6 | pass |

NEAR_MISS would need criterion 1 and net > 0 in both periods; anything else is FAIL. The bar, the grid, the selection rule and the code hashes were fixed in `prereg.json` before any P&L of the grid was computed.

## 1. What was tested

* Defined-risk iron condors on the MONTHLY contract of NIFTY, BANKNIFTY, FINNIFTY and MIDCPNIFTY (weekly-era weeklies ignored), at most one open condor per index, all four sharing one Rs1.8L margin budget; index priority NIFTY > BANKNIFTY > FINNIFTY > MIDCPNIFTY when margin is short.
* Entry at the day's settle on the first day inside the entry window (sessions before expiry) on which the gate passes, the four legs pass the screens, one lot's max loss is <= Rs15,000 and the margin fits. Gate: ATM implied vol on the TRADING-DAY clock (Black-76, sessions/252) minus 20-session realised vol.
* Shorts at spot +/- short SD (SD = spot x IV_td x sqrt(sessions/252)), the put short optionally 0.25 SD further out (skew), long wings a further 0.5 SD out. Profit-take (if any) and stop checked at the close from the day after entry, never on expiry day; otherwise cash-settled at the final settlement price.
* Grid (60 of 240 lattice points, fractional design in `configs.py`): exit {hold, PT 50%, PT 70%} x re-entry after a profit-take {no, yes} x window {9-21, 4-8 sessions} x gate {0, 2, 4 vol pts} x shorts {1.0, 1.25 SD} x put skew {0, +0.25 SD} x stop {2x, 3x credit}.
* Realism: settle fills with adverse slippage max(1% of premium, Rs0.05) per leg per fill (2x: 2%, Rs0.10); dated charges per order (Rs20 brokerage, exchange, SEBI, stamp, GST, option-sale STT 0.05% -> 0.0625% -> 0.10% -> 0.15% from 2026-04-01) and STT on exercised in-the-money long legs at expiry; every entry leg passes the round-3/vcc no-arbitrage + put-call-parity screens with volume >= 50 lots and OI >= 50 lots; exit and stop marks must pass the price screens (else the next clean day decides); the contract's own lot (round-3 lot repair); sizing lots = floor(Rs15,000 / max loss per lot), skip if one lot exceeds; margin per condor = worst-side width x units + 2% of notional per short leg, +2% per short leg on its expiry day for expiries from 2024-11-20, projected peak of all open condors <= Rs1,80,000.

## 2. Engine reproduction (before anything changed)

    identical
    on bmc_lib.MonthlyData: 34 trades, identical keys 34/34, max |num diff| 0.0000, net 25,757 vs 25,757 -> MATCH
    on IdxData(panel,bmc) : 34 trades, identical keys 34/34, max |num diff| 0.0000, net 25,757 vs 25,757 -> MATCH
    2694 builds compared, 0 differences
    max relative price difference 1.30e-12; max |IV error| after inversion 3.44e-15
    max |difference| Rs 0.0000 (dates before 2026-04-01)
    ENGINE CHECK: ALL PASS

Round 3's validated engine (bmc_lib/bmc_engine, imported read-only) reproduces BN-L-g5-s1 exactly (repro_baseline.out), and this folder's engine in round-3 mode reproduces the same 34 trades to the rupee.

## 3. In-sample (2021-01..2023-12): all 60 configs, selection

Selection: **H-L-g4-s1-k0-t2** -- NO config IS-eligible; fallback F1: best IS net among win>=70% & net>0. IS-eligible configs: 0 of 60. Eligibility flag counts: {'E1_win70': 53, 'E2_net10pct': 0, 'E3_net2x_pos': 11, 'E4_dd_month': 45, 'E5_trades20': 7, 'E6_max1_losing_year': 15}.

| config | trades | trades_per_year | win | net | pct_per_year | net_2x | max_dd | worst_month | net_2021 | net_2022 | net_2023 | eligible |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| H-L-g4-s1-k0-t2 | 21 | 7 | 85.7 | 26,677 | 4.45 | 24,561 | -12,243 | -4,100 | 9,017 | 12,157 | 5,503 | False |
| P70Y-L-g4-s1-k0-t2 | 21 | 7 | 90.5 | 25,960 | 4.33 | 24,367 | -12,584 | -4,440 | 11,222 | 9,235 | 5,503 | False |
| P50N-L-g4-s1-k0-t3 | 21 | 7 | 95.2 | 23,700 | 3.96 | 21,054 | -10,826 | -6,230 | 16,381 | 3,048 | 4,271 | False |
| P70N-L-g4-s1-k0.25-t3 | 21 | 7 | 90.5 | 11,153 | 1.86 | 329 | -12,371 | -11,318 | 2,292 | 4,136 | 4,725 | False |
| H-L-g4-s1.25-k0.25-t3 | 20 | 6.7 | 85 | 7,619 | 1.27 | 6,416 | -8,028 | -4,778 | -246 | 4,667 | 3,198 | False |
| H-E-g4-s1-k0.25-t2 | 18 | 6 | 77.8 | 4,436 | 0.74 | 2,357 | -18,199 | -14,349 | 4,024 | 1,848 | -1,436 | False |
| P70N-E-g4-s1-k0-t3 | 18 | 6 | 83.3 | 4,305 | 0.72 | 2,938 | -24,084 | -21,014 | 15,919 | -5,703 | -5,911 | False |
| P70Y-L-g4-s1.25-k0.25-t3 | 20 | 6.7 | 85 | 1,826 | 0.3 | 1,425 | -8,455 | -4,778 | -2,738 | 2,440 | 2,124 | False |
| P50Y-L-g4-s1.25-k0-t3 | 20 | 6.7 | 90 | 1,744 | 0.29 | 262 | -13,840 | -12,017 | -1,977 | 1,338 | 2,383 | False |
| P70N-E-g0-s1-k0.25-t3 | 48 | 16 | 83.3 | 993 | 0.17 | -4,341 | -39,146 | -18,632 | -4,069 | 15,404 | -10,342 | False |
| P50N-L-g4-s1.25-k0.25-t2 | 20 | 6.7 | 85 | -1,255 | -0.21 | -2,373 | -8,669 | -4,778 | -3,987 | 777 | 1,955 | False |
| P50N-E-g0-s1-k0-t3 | 50 | 16.7 | 84 | -2,375 | -0.4 | -1,470 | -29,915 | -18,267 | -6,791 | 12,338 | -7,922 | False |
| P50Y-E-g4-s1-k0-t2 | 19 | 6.3 | 78.9 | -2,426 | -0.4 | -4,323 | -19,576 | -15,306 | 3,995 | -4,520 | -1,901 | False |
| P70N-L-g4-s1.25-k0-t2 | 20 | 6.7 | 85 | -2,840 | -0.47 | -4,199 | -14,101 | -12,017 | -7,814 | 2,591 | 2,383 | False |
| P50Y-L-g4-s1-k0.25-t2 | 22 | 7.3 | 81.8 | -3,358 | -0.56 | -1,096 | -12,701 | -11,318 | -8,315 | 1,387 | 3,570 | False |
| P70Y-E-g4-s1-k0.25-t2 | 18 | 6 | 77.8 | -4,008 | -0.67 | -5,888 | -18,600 | -14,349 | 1,461 | -1,396 | -4,073 | False |
| P50N-E-g4-s1.25-k0-t2 | 11 | 3.7 | 72.7 | -5,391 | -0.9 | -6,250 | -7,806 | -4,357 | 2,318 | -6,324 | -1,385 | False |
| H-L-g0-s1-k0.25-t2 | 63 | 21 | 74.6 | -7,204 | -1.2 | -18,809 | -33,321 | -16,715 | -1,863 | -18,714 | 13,373 | False |
| P70Y-E-g0-s1-k0-t2 | 50 | 16.7 | 76 | -8,849 | -1.48 | -4,987 | -32,123 | -14,995 | -18,663 | 1,115 | 8,699 | False |
| P50Y-E-g0-s1-k0.25-t2 | 60 | 20 | 78.3 | -8,994 | -1.5 | -16,097 | -29,221 | -12,691 | -12,235 | 10,263 | -7,022 | False |

(top 20 of 60 by IS net; full table in is_results.csv). IS net > 0: 10/60; IS win >= 70%: 53/60; IS >= 20 trades/yr: 7/60.

## 4. The pick, IS vs OOS

| period | trades | per_year | win_pct | net | pct_per_year | pf | max_dd | worst_month | worst_trade | avg_win | avg_loss | pt | stops | expiry |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| IS 1x | 21 | 7 | 85.7 | 26,677 | 4.45 | 2.94 | -12,243 | -4,100 | -6,032 | 2,244 | -4,574 | 0 | 2 | 19 |
| IS 2x | 21 | 7 | 81 | 24,561 | 4.1 | 2.69 | -12,873 | -4,484 | -6,345 | 2,298 | -3,625 | 0 | 2 | 19 |
| OOS 1x | 2 | 2 | 100 | 5,503 | 2.76 |  | -3,917 | 0 | 2,500 | 2,752 | 0 | 0 | 0 | 2 |
| OOS 2x | 2 | 2 | 100 | 5,314 | 2.67 |  | -3,990 | 0 | 2,412 | 2,657 | 0 | 0 | 0 | 2 |

Calendar years (each year starting from Rs2L, exit-date basis; yearly.csv):

| year | trades | wins | win_pct | net | start_value | end_value | positive_months | negative_months | worst_month | note |
|---|---|---|---|---|---|---|---|---|---|---|
| 2021 | 10 | 8 | 80 | 9,017 | 200,000 | 209,017 | 4 | 2 | -4,100 | IS; entries from Jan (RV warm-up for BANKNIFTY/FINNIFTY) |
| 2022 | 9 | 8 | 88.9 | 12,157 | 200,000 | 212,157 | 5 | 1 | -2,029 | IS |
| 2023 | 4 | 4 | 100 | 11,006 | 200,000 | 211,006 | 1 | 0 | 11,006 | IS |
| 2024 | 0 | 0 | 0 | 0 | 200,000 | 200,000 | 0 | 0 | 0 | OOS |
| 2025 | 0 | 0 | 0 | 0 | 200,000 | 200,000 | 0 | 0 | 0 | OOS |
| 2026 | 0 | 0 | 0 | 0 | 200,000 | 200,000 | 0 | 0 | 0 | OOS; partial year to 2026-09-18 (data end) |

Last 35 months (monthly_last3y.csv; running value from Rs2L at 31-Oct-2023; fixed-rupee sizing, so the running value is Rs2L + cumulative net):

| month | trades_closed | wins | net | running_value | mtm_value_month_end |
|---|---|---|---|---|---|
| 2023-11 | 0 | 0 | 0 | 200,000 | 200,000 |
| 2023-12 | 0 | 0 | 0 | 200,000 | 200,000 |
| 2024-01 | 0 | 0 | 0 | 200,000 |  |
| 2024-02 | 0 | 0 | 0 | 200,000 |  |
| 2024-03 | 0 | 0 | 0 | 200,000 |  |
| 2024-04 | 0 | 0 | 0 | 200,000 |  |
| 2024-05 | 0 | 0 | 0 | 200,000 |  |
| 2024-06 | 0 | 0 | 0 | 200,000 |  |
| 2024-07 | 0 | 0 | 0 | 200,000 |  |
| 2024-08 | 0 | 0 | 0 | 200,000 |  |
| 2024-09 | 0 | 0 | 0 | 200,000 |  |
| 2024-10 | 0 | 0 | 0 | 200,000 |  |
| 2024-11 | 0 | 0 | 0 | 200,000 |  |
| 2024-12 | 0 | 0 | 0 | 200,000 |  |
| 2025-01 | 0 | 0 | 0 | 200,000 |  |
| 2025-02 | 0 | 0 | 0 | 200,000 |  |
| 2025-03 | 0 | 0 | 0 | 200,000 |  |
| 2025-04 | 0 | 0 | 0 | 200,000 |  |
| 2025-05 | 0 | 0 | 0 | 200,000 |  |
| 2025-06 | 0 | 0 | 0 | 200,000 |  |
| 2025-07 | 0 | 0 | 0 | 200,000 |  |
| 2025-08 | 0 | 0 | 0 | 200,000 |  |
| 2025-09 | 0 | 0 | 0 | 200,000 |  |
| 2025-10 | 0 | 0 | 0 | 200,000 |  |
| 2025-11 | 0 | 0 | 0 | 200,000 |  |
| 2025-12 | 0 | 0 | 0 | 200,000 |  |
| 2026-01 | 0 | 0 | 0 | 200,000 |  |
| 2026-02 | 0 | 0 | 0 | 200,000 |  |
| 2026-03 | 0 | 0 | 0 | 200,000 |  |
| 2026-04 | 0 | 0 | 0 | 200,000 |  |
| 2026-05 | 0 | 0 | 0 | 200,000 |  |
| 2026-06 | 0 | 0 | 0 | 200,000 |  |
| 2026-07 | 0 | 0 | 0 | 200,000 |  |
| 2026-08 | 0 | 0 | 0 | 200,000 |  |
| 2026-09 | 0 | 0 | 0 | 200,000 |  |

Trades by index (1x):

| split | symbol | trades | wins | net |
|---|---|---|---|---|
| IS | BANKNIFTY | 12 | 11 | 20,152 |
| IS | FINNIFTY | 1 | 1 | 3,003 |
| IS | NIFTY | 8 | 6 | 3,522 |
| OOS | BANKNIFTY | 1 | 1 | 2,500 |
| OOS | FINNIFTY | 1 | 1 | 3,003 |

## 5. Sensitivities of the pick (post-pick, not used for selection)

| variant | split | trades | win | net | pct_per_year | max_dd | worst_month | worst_trade | max_open |
|---|---|---|---|---|---|---|---|---|---|
| base | IS | 21 | 85.7 | 26,677 | 4.45 | -12,243 | -4,100 | -6,032 | 2 |
| base | OOS | 2 | 100 | 5,503 | 2.76 | -3,917 | 0 | 2,500 | 2 |
| t_plus_1_entry | IS | 21 | 90.5 | 25,316 | 4.23 | -15,296 | -4,871 | -7,956 | 2 |
| t_plus_1_entry | OOS | 2 | 100 | 5,048 | 2.53 | -4,256 | 0 | 2,523 | 2 |
| no_expiry_day_ELM | IS | 21 | 85.7 | 26,677 | 4.45 | -12,243 | -4,100 | -6,032 | 2 |
| no_expiry_day_ELM | OOS | 2 | 100 | 5,503 | 2.76 | -3,917 | 0 | 2,500 | 2 |
| NIFTY_BANKNIFTY_only | IS | 20 | 85 | 23,674 | 3.95 | -12,243 | -4,100 | -6,032 | 2 |
| NIFTY_BANKNIFTY_only | OOS | 1 | 100 | 2,500 | 1.25 | -1,971 | 0 | 2,500 | 1 |

## 6. Post-pick diagnostics: the whole grid out of sample

Spearman rank correlation, IS net vs OOS net over 60 configs: **0.66** (IS win vs OOS win: 0.77). IS net > 0: 10/60, OOS net > 0: 17/60.

| config | is_trades | is_win | is_net | oos_trades | oos_win | oos_net | oos_net_2x | oos_dd | oos_wm |
|---|---|---|---|---|---|---|---|---|---|
| H-L-g0-s1-k0.25-t2 | 63 | 74.6 | -7,204 | 25 | 84 | 13,373 | 11,302 | -32,062 | -16,715 |
| P70Y-E-g0-s1-k0-t2 | 50 | 76 | -8,849 | 23 | 78.3 | 8,560 | -4,776 | -17,526 | -11,847 |
| P70Y-L-g4-s1-k0-t2 | 21 | 90.5 | 25,960 | 2 | 100 | 5,503 | 5,314 | -3,917 | 0 |
| H-L-g4-s1-k0-t2 | 21 | 85.7 | 26,677 | 2 | 100 | 5,503 | 5,314 | -3,917 | 0 |
| P70N-L-g4-s1-k0.25-t3 | 21 | 90.5 | 11,153 | 2 | 100 | 4,725 | 4,562 | -4,389 | 0 |
| P50N-L-g4-s1-k0-t3 | 21 | 95.2 | 23,700 | 2 | 100 | 4,271 | 4,061 | -3,917 | 0 |
| P50Y-L-g4-s1-k0.25-t2 | 22 | 81.8 | -3,358 | 2 | 100 | 3,570 | 3,390 | -4,389 | 0 |
| P70Y-L-g0-s1-k0.25-t2 | 63 | 77.8 | -10,839 | 25 | 84 | 3,482 | 2,114 | -32,062 | -16,715 |
| P70Y-E-g2-s1-k0-t3 | 36 | 77.8 | -12,403 | 13 | 84.6 | 3,293 | 3,509 | -18,267 | -18,267 |
| H-L-g4-s1.25-k0.25-t3 | 20 | 85 | 7,619 | 2 | 100 | 3,198 | 3,073 | -2,822 | 0 |
| P70N-E-g2-s1-k0-t2 | 36 | 75 | -10,311 | 13 | 76.9 | 2,432 | -9,753 | -13,352 | -11,847 |
| P50Y-L-g4-s1.25-k0-t3 | 20 | 90 | 1,744 | 2 | 100 | 2,383 | 2,215 | -2,606 | 0 |
| P70N-L-g4-s1.25-k0-t2 | 20 | 85 | -2,840 | 2 | 100 | 2,383 | 2,215 | -2,606 | 0 |
| P70Y-L-g4-s1.25-k0.25-t3 | 20 | 85 | 1,826 | 2 | 100 | 2,124 | 2,612 | -2,822 | 0 |
| P50N-L-g4-s1.25-k0.25-t2 | 20 | 85 | -1,255 | 2 | 100 | 1,955 | 1,800 | -2,822 | 0 |
| H-E-g0-s1-k0-t2 | 50 | 66 | -33,737 | 23 | 69.6 | 1,707 | -12,509 | -33,455 | -14,001 |
| H-E-g2-s1-k0-t3 | 36 | 72.2 | -12,145 | 13 | 76.9 | 620 | 797 | -27,692 | -18,267 |
| P50N-L-g0-s1.25-k0-t2 | 59 | 76.3 | -29,470 | 25 | 84 | -425 | -2,693 | -19,680 | -10,938 |
| H-L-g0-s1.25-k0-t3 | 59 | 74.6 | -27,943 | 25 | 84 | -807 | -2,573 | -32,403 | -15,938 |
| P50N-E-g4-s1.25-k0-t2 | 11 | 72.7 | -5,391 | 4 | 75 | -1,385 | -1,827 | -4,628 | -4,040 |
| H-E-g4-s1-k0.25-t2 | 18 | 77.8 | 4,436 | 4 | 75 | -1,436 | -1,747 | -10,326 | -9,575 |
| P50Y-E-g4-s1-k0-t2 | 19 | 78.9 | -2,426 | 4 | 75 | -1,901 | -1,449 | -8,006 | -7,190 |
| H-L-g2-s1.25-k0-t2 | 43 | 67.4 | -29,696 | 16 | 75 | -2,191 | -3,656 | -21,141 | -10,938 |
| P70N-E-g4-s1.25-k0.25-t2 | 10 | 70 | -9,352 | 3 | 66.7 | -2,606 | -2,784 | -5,027 | -4,506 |
| P50Y-E-g4-s1.25-k0.25-t3 | 11 | 72.7 | -13,208 | 3 | 66.7 | -3,224 | -3,414 | -5,027 | -4,506 |
| H-E-g2-s1.25-k0.25-t2 | 28 | 64.3 | -17,523 | 13 | 69.2 | -3,786 | -4,821 | -13,176 | -8,630 |
| P70N-L-g0-s1-k0-t3 | 63 | 79.4 | -15,728 | 25 | 84 | -3,929 | -1,851 | -45,890 | -21,979 |
| P70Y-E-g4-s1-k0.25-t2 | 18 | 77.8 | -4,008 | 4 | 75 | -4,073 | -4,211 | -10,326 | -9,575 |
| P70N-L-g0-s1.25-k0.25-t2 | 59 | 74.6 | -35,059 | 25 | 84 | -4,259 | -4,882 | -23,633 | -12,756 |
| P50N-E-g4-s1-k0.25-t3 | 18 | 77.8 | -12,333 | 4 | 75 | -4,450 | -4,827 | -10,326 | -9,575 |
| H-E-g4-s1.25-k0-t3 | 11 | 72.7 | -11,887 | 4 | 75 | -4,658 | -4,904 | -10,892 | -10,304 |
| P50Y-L-g0-s1.25-k0.25-t3 | 66 | 81.8 | -32,947 | 27 | 88.9 | -5,046 | -6,850 | -19,020 | -18,093 |
| P70Y-L-g2-s1.25-k0-t2 | 44 | 72.7 | -34,782 | 17 | 76.5 | -5,682 | -6,945 | -21,141 | -10,938 |
| P70N-E-g4-s1-k0-t3 | 18 | 83.3 | 4,305 | 4 | 75 | -5,911 | -6,129 | -12,945 | -12,129 |
| P50Y-L-g2-s1.25-k0.25-t2 | 44 | 77.3 | -25,615 | 15 | 80 | -6,267 | -18,399 | -15,177 | -8,717 |
| P50N-L-g0-s1-k0.25-t3 | 63 | 84.1 | -17,877 | 25 | 88 | -6,308 | -8,139 | -38,293 | -20,550 |
| P70Y-E-g4-s1.25-k0-t3 | 11 | 72.7 | -15,822 | 4 | 75 | -6,365 | -6,658 | -10,892 | -10,304 |
| P50Y-E-g0-s1-k0.25-t2 | 60 | 78.3 | -8,994 | 31 | 77.4 | -7,435 | -9,707 | -29,221 | -12,390 |
| P70Y-E-g2-s1.25-k0.25-t2 | 29 | 65.5 | -24,279 | 13 | 69.2 | -7,620 | -8,588 | -13,646 | -8,630 |
| P70N-E-g0-s1.25-k0-t2 | 39 | 71.8 | -17,937 | 21 | 71.4 | -7,625 | -8,817 | -18,794 | -8,255 |
| P50Y-E-g2-s1.25-k0-t2 | 29 | 75.9 | -10,857 | 13 | 69.2 | -8,458 | -9,746 | -14,094 | -8,255 |
| P50N-E-g0-s1-k0-t3 | 50 | 84 | -2,375 | 23 | 82.6 | -8,487 | -9,859 | -29,915 | -18,267 |
| P70Y-L-g0-s1.25-k0-t3 | 59 | 78 | -36,950 | 25 | 84 | -8,778 | -10,636 | -32,403 | -16,322 |
| P50N-E-g2-s1-k0.25-t2 | 35 | 74.3 | -12,784 | 13 | 69.2 | -8,898 | -10,538 | -18,103 | -10,613 |
| P50N-L-g2-s1-k0-t2 | 43 | 79.1 | -11,791 | 15 | 73.3 | -9,528 | -11,885 | -29,548 | -14,128 |
| P70N-E-g2-s1.25-k0.25-t3 | 28 | 75 | -17,487 | 13 | 69.2 | -9,845 | -10,713 | -15,871 | -9,692 |
| P50Y-E-g2-s1-k0.25-t3 | 38 | 84.2 | -12,633 | 15 | 80 | -10,930 | -13,266 | -29,524 | -18,632 |
| P70N-E-g0-s1-k0.25-t3 | 48 | 83.3 | 993 | 23 | 78.3 | -11,023 | -14,004 | -39,146 | -18,632 |
| H-E-g0-s1.25-k0.25-t3 | 39 | 71.8 | -17,256 | 21 | 66.7 | -11,387 | -12,089 | -24,054 | -9,692 |
| P70N-L-g2-s1-k0.25-t2 | 42 | 69 | -46,600 | 14 | 71.4 | -12,828 | -14,390 | -30,955 | -17,494 |
| P50N-E-g0-s1.25-k0.25-t2 | 39 | 69.2 | -30,707 | 21 | 71.4 | -13,472 | -15,155 | -19,759 | -8,630 |
| P70Y-E-g0-s1.25-k0.25-t3 | 42 | 76.2 | -23,530 | 22 | 72.7 | -14,002 | -15,016 | -23,375 | -9,692 |
| P50N-L-g2-s1.25-k0.25-t3 | 42 | 76.2 | -37,837 | 15 | 80 | -15,643 | -28,064 | -24,553 | -18,093 |
| P50N-E-g2-s1.25-k0-t3 | 28 | 75 | -28,726 | 13 | 69.2 | -16,625 | -17,491 | -22,262 | -14,162 |
| P50Y-L-g0-s1-k0-t2 | 66 | 78.8 | -17,687 | 26 | 76.9 | -17,577 | -21,274 | -44,480 | -19,599 |
| H-L-g2-s1-k0.25-t3 | 42 | 69 | -42,367 | 14 | 71.4 | -18,603 | -19,858 | -40,910 | -20,550 |
| P70N-L-g2-s1.25-k0-t3 | 43 | 74.4 | -42,353 | 16 | 75 | -19,729 | -20,881 | -33,731 | -18,331 |
| P70Y-L-g2-s1-k0.25-t3 | 42 | 71.4 | -54,054 | 14 | 71.4 | -22,783 | -24,153 | -40,910 | -20,550 |
| P50Y-L-g2-s1-k0-t3 | 45 | 75.6 | -46,265 | 15 | 73.3 | -23,764 | -21,328 | -42,612 | -21,979 |
| P50Y-E-g0-s1.25-k0-t3 | 45 | 75.6 | -49,910 | 25 | 76 | -28,479 | -29,079 | -37,616 | -14,162 |

Per-axis main effects (mean over the configs at each level):

| axis | level | n | is_net | oos_net | is_win | oos_win | is_trades | oos_trades |
|---|---|---|---|---|---|---|---|---|
| X | H | 12 | -13,419 | -1,539 | 73.42 | 78.9 | 35.83 | 13.5 |
| X | P50N | 12 | -13,904 | -6,583 | 79.08 | 80.64 | 35.75 | 13.5 |
| X | P50Y | 12 | -18,513 | -8,927 | 79.24 | 80.28 | 38.75 | 14.83 |
| X | P70N | 12 | -15,101 | -5,685 | 77.61 | 79.33 | 35.58 | 13.42 |
| X | P70Y | 12 | -16,478 | -3,862 | 76.78 | 80.89 | 36.25 | 13.67 |
| W | E | 30 | -13,905 | -6,249 | 74.93 | 73.71 | 31 | 13.43 |
| W | L | 30 | -17,061 | -4,389 | 79.53 | 86.3 | 41.87 | 14.13 |
| G | 0 | 20 | -21,200 | -6,096 | 76.61 | 79.31 | 54.1 | 24.3 |
| G | 2 | 20 | -26,525 | -9,842 | 73.57 | 74.05 | 37.65 | 14.15 |
| G | 4 | 20 | 1,277 | -19.7 | 81.5 | 86.67 | 17.55 | 2.9 |
| S | 1.0 | 30 | -10,318 | -4,094 | 78.97 | 80.88 | 38.93 | 13.93 |
| S | 1.25 | 30 | -20,648 | -6,544 | 75.48 | 79.13 | 33.93 | 13.63 |
| K | 0.0 | 30 | -14,530 | -4,855 | 77.74 | 80.52 | 36.53 | 13.83 |
| K | 0.25 | 30 | -16,436 | -5,783 | 76.71 | 79.49 | 36.33 | 13.73 |
| T | 2.0 | 30 | -13,209 | -2,633 | 75.64 | 79.25 | 36.7 | 13.87 |
| T | 3.0 | 30 | -17,757 | -8,005 | 78.82 | 80.76 | 36.17 | 13.7 |

Lattice neighbours of the pick (one step on one axis), OOS 1x: 5/6 net-positive.

| neighbour | in_grid | oos_trades | oos_win | oos_net | oos_dd | oos_wm |
|---|---|---|---|---|---|---|
| P70N-L-g4-s1-k0-t2 | False | 2 | 100 | 5,503 | -3,917 | 0 |
| H-E-g4-s1-k0-t2 | False | 4 | 75 | 1,812 | -8,006 | -7,190 |
| H-L-g2-s1-k0-t2 | False | 14 | 71.4 | -3,536 | -29,548 | -14,128 |
| H-L-g4-s1.25-k0-t2 | False | 2 | 100 | 3,646 | -2,606 | 0 |
| H-L-g4-s1-k0.25-t2 | False | 2 | 100 | 4,725 | -4,389 | 0 |
| H-L-g4-s1-k0-t3 | False | 2 | 100 | 5,503 | -3,917 | 0 |

## 7. Entries the screens drop (pick; per index; counts of entry-window days)

| split | index | attempt_days | no_rv | no_atm_iv | gate_fail | gate_pass | dropped_vol_oi_floor | dropped_price_screens | dropped_structure | over_15k_one_lot | margin_full | bad_credit | no_lot |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| IS | NIFTY | 157 | 0 | 0 | 149 | 8 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| IS | BANKNIFTY | 154 | 5 | 0 | 132 | 17 | 0 | 0 | 0 | 5 | 0 | 0 | 0 |
| IS | FINNIFTY | 141 | 52 | 12 | 65 | 12 | 0 | 3 | 8 | 0 | 0 | 0 | 0 |
| IS | MIDCPNIFTY | 35 | 10 | 4 | 10 | 11 | 0 | 4 | 7 | 0 | 0 | 0 | 0 |
| OOS | NIFTY | 60 | 0 | 0 | 60 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| OOS | BANKNIFTY | 57 | 0 | 0 | 56 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| OOS | FINNIFTY | 59 | 0 | 1 | 53 | 5 | 0 | 1 | 3 | 0 | 0 | 0 | 0 |
| OOS | MIDCPNIFTY | 35 | 10 | 4 | 10 | 11 | 0 | 4 | 7 | 0 | 0 | 0 | 0 |

`dropped_vol_oi_floor` = buildable on clean prices but a leg trades < 50 lots or has OI < 50 lots; `dropped_price_screens` = the raw chain has liquid strikes but the no-arbitrage / put-call-parity / volume>0 screens reject them; `dropped_structure` = no suitable strikes at all (absent or far from target).

## 8. Caveats

* EOD data only: entries at the day's settle (last-30-minute VWAP); profit-takes and stops are checked at the close, never intraday and never on the entry day; intraday spikes through a stop that reverse, and gaps beyond the next close, are invisible.
* Decisions on day d use day-d closes/settles and enter at the day-d settle (round-3 convention); a live engine would decide on ~14:40-15:10 quotes.
* 2021-23 spot/RV of BANKNIFTY, FINNIFTY and MIDCPNIFTY come from put-call-parity reconstructed closes (NIFTY uses the official close); FINNIFTY/MIDCPNIFTY panels have gaps in 2021-23, so their RV and entries are sparse in-sample.
* FINNIFTY/MIDCPNIFTY monthly contracts are identified by an NSE weekday schedule because bmc_lib's rule mislabels weeklies for them in 2021-23; their chains are thin, most of their entries are dropped by the screens, and they matter mostly out of sample -> IS and OOS books are not the same mix.
* Margin follows the task's conservative model (width x units, credit not netted, 2% exposure per short leg, +2% per short leg on expiry day from 2024-11-20, reserved at entry at the entry spot); real broker margins for hedged condors are usually lower. In 2025-26 one NIFTY/BANKNIFTY lot needs ~Rs1.6-1.8L, so about one condor fits at a time.
* Option-sale STT 0.15% and exercise STT 0.15% from 2026-04-01 are applied conservatively (not independently verified).
* Slippage is a proxy: bhavcopy has no bid/ask.
* Positions open at the end of a run are closed at that day's marks (IS 2023-12-29, OOS 2026-09-18).
* A profit-take closes all four legs (wings worth Rs0.05 still cost an order) -- slightly conservative.
* The Rs15k cap bounds the structural max loss (width - credit) x units; realised losses can exceed it slightly through exit slippage and charges.
* Trade counts are small; a few trades move each result.

## 9. Files

prereg.json (written before any grid P&L), selection.json, oos_pass.started, oos_pick.json, postpick.json; trades.csv (pick, IS+OOS, 1x), trades_2x.csv, yearly.csv, monthly_last3y.csv, equity_pick.csv; is_results.csv, is_trades_all.csv, oos_grid_postpick.csv, oos_trades_all_postpick.csv.gz, neighbours_postpick.csv, sensitivities_postpick.csv, screens_drops.csv, axis_effects_postpick.csv; logs *.out; code icp_lib.py, icp_engine.py, configs.py, common.py, run_is.py, run_oos_pick.py, postpick.py, make_report.py; checks repro_baseline.py, engine_check.py, explore_structure.py, smoke_test.py, write_prereg.py.
