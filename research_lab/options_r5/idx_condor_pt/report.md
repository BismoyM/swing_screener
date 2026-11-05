# Round 5 -- index MONTHLY iron-condor book with profit-taking (NIFTY, BANKNIFTY, FINNIFTY, MIDCPNIFTY)

folder: `research_lab/options_r5/idx_condor_pt/` -- ai_assisted: true -- Rs2,00,000 account, EOD data, paper research only

## Verdict: **FAIL**  (pre-registered pick `H-L-g4-s1-k0-t2`)

<!-- ai_assisted: true -- plain-English summary written after the results; all numbers come from the frozen code -->
**Plain English.** This family does not do the job. Index monthly iron condors on NIFTY, BANKNIFTY, FINNIFTY and
MIDCPNIFTY, with or without profit-taking, do not give >=70% winners AND >=10% a year on Rs2L. They do not even
beat the live paper condor's ~2.3% a year reliably.

* **No config passed in-sample.** 0 of the 60 pre-registered configs met the in-sample bar. None made 10% a year
  (the best made 4.5% a year), and only 7 traded 20 times a year. 53 of 60 did win >=70% of trades: a high win
  rate comes almost free with this structure, the money does not. The rule therefore fell back to the best
  in-sample earner among the >=70%-win configs, `H-L-g4-s1-k0-t2`. That is essentially the live rule: hold to
  expiry, enter 4-8 sessions before the monthly expiry, gate IV_td - RV20 >= 4 vol points, shorts at 1.0 SD,
  wings +0.5 SD, stop at a loss of 2x credit.
* **Out of sample it lost money.** In 2021-23 the pick won 85.7% of 21 trades and made +Rs26.7k (4.5%/yr). In
  2024-01..2026-09 it won 61.9% of 21 trades and lost Rs15.1k (-2.8%/yr), with a max drawdown of -Rs35.2k.
  Calendar years: +9.0k, +12.2k, +5.5k, -13.8k, -4.9k, +3.6k. At 2x slippage the OOS loss is -Rs17.5k. With
  next-day entry it is -Rs35.3k. Only 1 of its 6 one-step neighbours made money OOS.
* **Profit-taking did what it always does.** Taking profits at 50% of the credit lifted the average win rate
  from about 73-76% to 79-84%. It did not lift the money: mean net was the same or worse in both periods.
  Re-entry after a profit-take added few trades: a median of 1 in-sample and 0 out of sample per config, at most 12. Skew-aware put strikes, 1.25 SD shorts and the
  3x stop had no effect that held in both periods.
* **Why it cannot work under these rules (structure, not luck).** One condor collects about Rs2,000 against
  a maximum loss of about Rs11,600, so one bad expiry wipes out five or six good ones. The Rs15,000 max-loss
  cap and the conservative margin (in 2025-26 one NIFTY/BANKNIFTY lot reserves about Rs1.4-1.8L including
  the expiry-day ELM) allow roughly one condor at a time and about 4-22 trades a year. Even if every condor the pick
  opened had expired worthless, it would have made only 8.4%/yr in-sample and 10.7%/yr OOS
  (diag_ceiling.out). The money bar is out of reach for this structure on Rs2L, whatever the win rate.
* **Selection does not carry over.** The rank correlation between in-sample and out-of-sample net over the 60
  configs is 0.27 (win rate: -0.21). 19 of 60 configs made money OOS, and the best made +Rs19.1k (3.5%/yr). That
  config had lost Rs17.3k in-sample.
* **FINNIFTY and MIDCPNIFTY add little.** Their monthly chains are thin: most gate-passing days are dropped by
  the clean-price screens or because no liquid wing strike exists. They barely trade in-sample. Out of sample
  they lost Rs6.4k net on 8 trades, including the pick's biggest single loss (MIDCPNIFTY, -Rs10.5k). The
  NIFTY+BANKNIFTY part lost Rs8.7k on 13 trades.
* **Recommendation.** Do not allocate capital to this family. Keep the existing paper condor as data
  collection only. A win rate above 70% is not evidence of an edge for short-premium structures.

**Screens, in numbers (explore_structure.out, every gate-0 window day, shorts 1.0 SD).** Out of sample, a
FINNIFTY condor could be built on 14 of 215 days in the 9-21-session window and on 31 of 106 days in the
4-8-session window. MIDCPNIFTY could be built on 46 of 231 and 53 of 106 days. NIFTY and BANKNIFTY could be
built on almost every day. For the pick, FINNIFTY and MIDCPNIFTY lost 62 of their 90 gate-passing OOS days to
the screens:

| index | vol/OI floor | price screens | no liquid wing / strike far from target |
|---|---|---|---|
| FINNIFTY | 1 | 11 | 18 |
| MIDCPNIFTY | 2 | 17 | 13 |

(screens_drops.csv). In-sample, 22 of their 23 gate-passing days were dropped.

**If it were paper-traded anyway (not recommended).** A live engine would need the front-monthly chains of all
four indices once a day at ~15:00-15:10: every listed strike within about +/-2.5 SD, CE and PE, with LTP,
volume and OI, so that the no-arbitrage and parity screens can run. That is about 400-700 quotes a day
(Angel getMarketData at ~1 request/s, about 10-15 batched calls). It would also need the trading-session
calendar, 20-session RV from official index closes, and one close check per day at ~15:25 for stops. Risk
limits: max loss <= Rs15,000 per condor, one condor per index, and a projected peak margin <= Rs1.8L that
includes the expiry-day ELM. Expect roughly one condor at a time and about 7 trades a year.

| criterion | numbers | result |
|---|---|---|
| 1 win rate >= 70% in IS and OOS | IS 85.7% / OOS 61.9% | FAIL |
| 2 net >= 10%/yr on Rs2L in IS and OOS | IS 4.45%/yr (Rs26,677) / OOS -2.78%/yr (Rs-15,086) | FAIL |
| 3 profitable in >= 5 of 6 calendar years | 2021: 9,017, 2022: 12,157, 2023: 5,503, 2024: -13,781, 2025: -4,926, 2026: 3,621 | FAIL |
| 4 max DD <= Rs40k and worst month >= -Rs20k, each period | IS DD -12,243, worst month -4,100; OOS DD -35,241, worst month -13,051 | pass |
| 5 >= 20 trades/yr in each period | IS 21 (7.0/yr) / OOS 21 (7.7/yr) | FAIL |
| 6 OOS net > 0 at 2x slippage AND majority of neighbours OOS net > 0 | OOS 2x net Rs-17,548; neighbours positive 1/6 | FAIL |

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
| OOS 1x | 21 | 7.7 | 61.9 | -15,086 | -2.78 | 0.7 | -35,241 | -13,051 | -10,493 | 2,709 | -6,287 | 0 | 2 | 19 |
| OOS 2x | 21 | 7.7 | 61.9 | -17,548 | -3.23 | 0.66 | -37,160 | -13,313 | -10,600 | 2,629 | -6,466 | 0 | 2 | 19 |

Calendar years (each year starting from Rs2L, exit-date basis; yearly.csv):

| year | trades | wins | win_pct | net | start_value | end_value | positive_months | negative_months | worst_month | note |
|---|---|---|---|---|---|---|---|---|---|---|
| 2021 | 10 | 8 | 80 | 9,017 | 200,000 | 209,017 | 4 | 2 | -4,100 | IS; entries from Jan (RV warm-up for BANKNIFTY/FINNIFTY) |
| 2022 | 9 | 8 | 88.9 | 12,157 | 200,000 | 212,157 | 5 | 1 | -2,029 | IS |
| 2023 | 2 | 2 | 100 | 5,503 | 200,000 | 205,503 | 1 | 0 | 5,503 | IS |
| 2024 | 16 | 10 | 62.5 | -13,781 | 200,000 | 186,219 | 3 | 4 | -13,051 | OOS |
| 2025 | 4 | 2 | 50 | -4,926 | 200,000 | 195,074 | 2 | 2 | -8,870 | OOS |
| 2026 | 1 | 1 | 100 | 3,621 | 200,000 | 203,621 | 1 | 0 | 3,621 | OOS; partial year to 2026-09-18 (data end) |

Last 35 months (monthly_last3y.csv; running value from Rs2L at 31-Oct-2023; fixed-rupee sizing, so the running value is Rs2L + cumulative net):

| month | trades_closed | wins | net | running_value | mtm_value_month_end |
|---|---|---|---|---|---|
| 2023-11 | 0 | 0 | 0 | 200,000 | 200,000 |
| 2023-12 | 0 | 0 | 0 | 200,000 | 200,000 |
| 2024-01 | 1 | 1 | 2,302 | 202,302 | 202,302 |
| 2024-02 | 0 | 0 | 0 | 202,302 | 202,302 |
| 2024-03 | 2 | 2 | 5,368 | 207,670 | 207,671 |
| 2024-04 | 2 | 1 | -2,593 | 205,077 | 205,077 |
| 2024-05 | 0 | 0 | 0 | 205,077 | 205,077 |
| 2024-06 | 0 | 0 | 0 | 205,077 | 205,077 |
| 2024-07 | 3 | 2 | -4,805 | 200,272 | 200,273 |
| 2024-08 | 0 | 0 | 0 | 200,272 | 200,273 |
| 2024-09 | 4 | 1 | -13,051 | 187,221 | 187,222 |
| 2024-10 | 1 | 1 | 1,909 | 189,130 | 189,131 |
| 2024-11 | 0 | 0 | 0 | 189,130 | 189,131 |
| 2024-12 | 3 | 2 | -2,911 | 186,219 | 186,220 |
| 2025-01 | 0 | 0 | 0 | 186,219 | 186,220 |
| 2025-02 | 1 | 1 | 3,682 | 189,901 | 189,902 |
| 2025-03 | 1 | 0 | -8,870 | 181,031 | 181,031 |
| 2025-04 | 0 | 0 | 0 | 181,031 | 181,031 |
| 2025-05 | 0 | 0 | 0 | 181,031 | 181,031 |
| 2025-06 | 1 | 0 | -2,675 | 178,356 | 178,356 |
| 2025-07 | 0 | 0 | 0 | 178,356 | 178,356 |
| 2025-08 | 0 | 0 | 0 | 178,356 | 178,356 |
| 2025-09 | 0 | 0 | 0 | 178,356 | 178,356 |
| 2025-10 | 0 | 0 | 0 | 178,356 | 178,356 |
| 2025-11 | 1 | 1 | 2,937 | 181,293 | 181,293 |
| 2025-12 | 0 | 0 | 0 | 181,293 | 181,293 |
| 2026-01 | 1 | 1 | 3,621 | 184,914 | 184,914 |
| 2026-02 | 0 | 0 | 0 | 184,914 | 184,914 |
| 2026-03 | 0 | 0 | 0 | 184,914 | 184,914 |
| 2026-04 | 0 | 0 | 0 | 184,914 | 184,914 |
| 2026-05 | 0 | 0 | 0 | 184,914 | 184,914 |
| 2026-06 | 0 | 0 | 0 | 184,914 | 184,914 |
| 2026-07 | 0 | 0 | 0 | 184,914 | 184,914 |
| 2026-08 | 0 | 0 | 0 | 184,914 | 184,914 |
| 2026-09 | 0 | 0 | 0 | 184,914 | 184,914 |

Trades by index (1x):

| split | symbol | trades | wins | net |
|---|---|---|---|---|
| IS | BANKNIFTY | 12 | 11 | 20,152 |
| IS | FINNIFTY | 1 | 1 | 3,003 |
| IS | NIFTY | 8 | 6 | 3,522 |
| OOS | BANKNIFTY | 9 | 5 | -6,745 |
| OOS | FINNIFTY | 3 | 2 | 5,055 |
| OOS | MIDCPNIFTY | 5 | 3 | -11,433 |
| OOS | NIFTY | 4 | 3 | -1,963 |

## 5. Sensitivities of the pick (post-pick, not used for selection)

| variant | split | trades | win | net | pct_per_year | max_dd | worst_month | worst_trade | max_open |
|---|---|---|---|---|---|---|---|---|---|
| base | IS | 21 | 85.7 | 26,677 | 4.45 | -12,243 | -4,100 | -6,032 | 2 |
| base | OOS | 21 | 61.9 | -15,086 | -2.78 | -35,241 | -13,051 | -10,493 | 3 |
| t_plus_1_entry | IS | 21 | 90.5 | 25,316 | 4.23 | -15,296 | -4,871 | -7,956 | 2 |
| t_plus_1_entry | OOS | 21 | 57.1 | -35,320 | -6.51 | -48,351 | -11,254 | -13,058 | 3 |
| no_expiry_day_ELM | IS | 21 | 85.7 | 26,677 | 4.45 | -12,243 | -4,100 | -6,032 | 2 |
| no_expiry_day_ELM | OOS | 22 | 59.1 | -28,092 | -5.18 | -44,352 | -13,051 | -12,115 | 3 |
| NIFTY_BANKNIFTY_only | IS | 20 | 85 | 23,674 | 3.95 | -12,243 | -4,100 | -6,032 | 2 |
| NIFTY_BANKNIFTY_only | OOS | 13 | 61.5 | -8,708 | -1.6 | -32,210 | -13,250 | -10,364 | 2 |

## 6. Post-pick diagnostics: the whole grid out of sample

Spearman rank correlation, IS net vs OOS net over 60 configs: **0.27** (IS win vs OOS win: -0.21). IS net > 0: 10/60, OOS net > 0: 19/60.

| config | is_trades | is_win | is_net | oos_trades | oos_win | oos_net | oos_net_2x | oos_dd | oos_wm |
|---|---|---|---|---|---|---|---|---|---|
| H-E-g0-s1.25-k0.25-t3 | 39 | 71.8 | -17,256 | 26 | 88.5 | 19,086 | 17,616 | -7,432 | -6,996 |
| P70Y-E-g0-s1.25-k0.25-t3 | 42 | 76.2 | -23,530 | 26 | 92.3 | 10,600 | 9,078 | -7,432 | -6,996 |
| H-E-g4-s1-k0.25-t2 | 18 | 77.8 | 4,436 | 11 | 81.8 | 10,543 | 9,628 | -9,332 | -4,301 |
| P50Y-E-g0-s1-k0.25-t2 | 60 | 78.3 | -8,994 | 32 | 87.5 | 9,655 | 7,127 | -8,453 | -7,131 |
| P50N-E-g0-s1.25-k0.25-t2 | 39 | 69.2 | -30,707 | 26 | 92.3 | 9,417 | 8,045 | -5,461 | -5,025 |
| H-E-g2-s1.25-k0.25-t2 | 28 | 64.3 | -17,523 | 20 | 85 | 8,281 | 7,113 | -6,342 | -6,342 |
| P50N-E-g4-s1.25-k0-t2 | 11 | 72.7 | -5,391 | 10 | 100 | 7,753 | 7,189 | -4,320 | 0 |
| P70Y-E-g2-s1.25-k0.25-t2 | 29 | 65.5 | -24,279 | 20 | 90 | 5,924 | 4,667 | -6,342 | -6,342 |
| P70Y-E-g4-s1-k0.25-t2 | 18 | 77.8 | -4,008 | 11 | 81.8 | 5,900 | 5,186 | -9,981 | -4,301 |
| P50Y-E-g4-s1.25-k0.25-t3 | 11 | 72.7 | -13,208 | 10 | 100 | 5,887 | 5,635 | -2,966 | 0 |
| P70N-E-g0-s1-k0.25-t3 | 48 | 83.3 | 993 | 27 | 85.2 | 5,820 | 8,582 | -16,627 | -11,540 |
| H-E-g4-s1.25-k0-t3 | 11 | 72.7 | -11,887 | 10 | 90 | 5,558 | 5,114 | -10,466 | -6,951 |
| P70N-E-g4-s1.25-k0.25-t2 | 10 | 70 | -9,352 | 10 | 90 | 5,135 | 4,662 | -4,888 | -2,269 |
| P70N-E-g2-s1.25-k0.25-t3 | 28 | 75 | -17,487 | 20 | 90 | 3,956 | 2,684 | -7,541 | -6,342 |
| P50N-E-g2-s1-k0.25-t2 | 35 | 74.3 | -12,784 | 21 | 85.7 | 3,713 | 1,314 | -13,616 | -7,388 |
| P50Y-E-g4-s1-k0-t2 | 19 | 78.9 | -2,426 | 11 | 81.8 | 3,545 | 2,262 | -11,409 | -3,971 |
| P70Y-E-g4-s1.25-k0-t3 | 11 | 72.7 | -15,822 | 10 | 90 | 2,866 | 2,367 | -10,644 | -6,951 |
| H-E-g0-s1-k0-t2 | 50 | 66 | -33,737 | 33 | 72.7 | 2,145 | -6,336 | -34,704 | -10,348 |
| P70N-E-g4-s1-k0-t3 | 18 | 83.3 | 4,305 | 11 | 81.8 | 1,712 | 666 | -14,428 | -8,307 |
| P50Y-L-g4-s1.25-k0-t3 | 20 | 90 | 1,744 | 18 | 88.9 | -2,347 | -3,714 | -17,191 | -7,442 |
| P50N-E-g4-s1-k0.25-t3 | 18 | 77.8 | -12,333 | 11 | 81.8 | -2,433 | 63 | -11,908 | -7,624 |
| H-L-g4-s1.25-k0.25-t3 | 20 | 85 | 7,619 | 17 | 82.4 | -2,849 | -3,785 | -18,789 | -7,318 |
| P50Y-E-g2-s1.25-k0-t2 | 29 | 75.9 | -10,857 | 22 | 86.4 | -3,543 | -3,451 | -14,872 | -8,217 |
| P50Y-E-g2-s1-k0.25-t3 | 38 | 84.2 | -12,633 | 23 | 87 | -4,185 | 1,755 | -22,264 | -11,781 |
| P70N-E-g0-s1.25-k0-t2 | 39 | 71.8 | -17,937 | 27 | 81.5 | -4,454 | -4,917 | -23,553 | -8,051 |
| P70Y-L-g4-s1.25-k0.25-t3 | 20 | 85 | 1,826 | 18 | 83.3 | -4,631 | -5,730 | -18,114 | -7,572 |
| P50Y-L-g2-s1.25-k0.25-t2 | 44 | 77.3 | -25,615 | 37 | 81.1 | -5,083 | -7,739 | -21,556 | -12,831 |
| P50N-L-g4-s1.25-k0.25-t2 | 20 | 85 | -1,255 | 17 | 76.5 | -8,820 | -10,018 | -12,068 | -7,913 |
| P70N-L-g4-s1.25-k0-t2 | 20 | 85 | -2,840 | 17 | 70.6 | -9,338 | -10,668 | -15,977 | -6,998 |
| P70Y-E-g0-s1-k0-t2 | 50 | 76 | -8,849 | 33 | 75.8 | -10,481 | -18,090 | -36,464 | -11,024 |
| P50Y-E-g0-s1.25-k0-t3 | 45 | 75.6 | -49,910 | 30 | 86.7 | -12,273 | -15,488 | -20,290 | -9,790 |
| P50Y-L-g4-s1-k0.25-t2 | 22 | 81.8 | -3,358 | 22 | 72.7 | -13,297 | -7,652 | -27,425 | -15,664 |
| P50N-E-g2-s1.25-k0-t3 | 28 | 75 | -28,726 | 20 | 85 | -13,619 | -14,943 | -24,949 | -10,318 |
| P50N-E-g0-s1-k0-t3 | 50 | 84 | -2,375 | 32 | 84.4 | -13,862 | -27,315 | -40,528 | -13,886 |
| P50N-L-g2-s1.25-k0.25-t3 | 42 | 76.2 | -37,837 | 35 | 85.7 | -14,347 | -13,170 | -30,984 | -18,159 |
| H-L-g4-s1-k0-t2 | 21 | 85.7 | 26,677 | 21 | 61.9 | -15,086 | -17,548 | -35,241 | -13,051 |
| P70N-L-g2-s1.25-k0-t3 | 43 | 74.4 | -42,353 | 35 | 80 | -18,411 | -20,947 | -40,742 | -17,176 |
| H-L-g2-s1.25-k0-t2 | 43 | 67.4 | -29,696 | 35 | 71.4 | -19,200 | -21,946 | -32,551 | -16,867 |
| H-L-g0-s1.25-k0-t3 | 59 | 74.6 | -27,943 | 46 | 73.9 | -20,091 | -22,507 | -47,047 | -13,474 |
| H-E-g2-s1-k0-t3 | 36 | 72.2 | -12,145 | 24 | 70.8 | -20,341 | -34,925 | -46,246 | -13,907 |
| P70Y-L-g4-s1-k0-t2 | 21 | 90.5 | 25,960 | 21 | 61.9 | -21,318 | -23,920 | -39,162 | -13,351 |
| P50N-L-g4-s1-k0-t3 | 21 | 95.2 | 23,700 | 21 | 71.4 | -21,862 | -25,302 | -36,536 | -13,729 |
| P70Y-L-g2-s1.25-k0-t2 | 44 | 72.7 | -34,782 | 35 | 74.3 | -22,717 | -25,680 | -35,875 | -17,176 |
| P70N-E-g2-s1-k0-t2 | 36 | 75 | -10,311 | 24 | 70.8 | -24,160 | -28,487 | -41,683 | -10,137 |
| P70Y-E-g2-s1-k0-t3 | 36 | 77.8 | -12,403 | 24 | 75 | -26,507 | -41,300 | -44,030 | -13,907 |
| P50Y-L-g0-s1.25-k0.25-t3 | 66 | 81.8 | -32,947 | 55 | 81.8 | -26,791 | -26,227 | -42,824 | -14,716 |
| P70Y-L-g0-s1.25-k0-t3 | 59 | 78 | -36,950 | 46 | 76.1 | -27,751 | -30,047 | -52,482 | -13,784 |
| P70N-L-g0-s1.25-k0.25-t2 | 59 | 74.6 | -35,059 | 47 | 70.2 | -30,199 | -34,218 | -44,726 | -11,211 |
| P70N-L-g4-s1-k0.25-t3 | 21 | 90.5 | 11,153 | 20 | 60 | -31,964 | -20,213 | -43,471 | -13,413 |
| P50Y-L-g2-s1-k0-t3 | 45 | 75.6 | -46,265 | 41 | 78 | -32,970 | -39,083 | -47,300 | -20,145 |
| P50N-L-g2-s1-k0-t2 | 43 | 79.1 | -11,791 | 40 | 72.5 | -33,697 | -28,958 | -48,697 | -20,145 |
| H-L-g0-s1-k0.25-t2 | 63 | 74.6 | -7,204 | 50 | 66 | -37,174 | -26,334 | -68,561 | -19,304 |
| P70N-L-g2-s1-k0.25-t2 | 42 | 69 | -46,600 | 37 | 70.3 | -38,469 | -26,226 | -59,047 | -21,623 |
| P50N-L-g0-s1.25-k0-t2 | 59 | 76.3 | -29,470 | 50 | 72 | -46,259 | -40,627 | -54,927 | -14,228 |
| H-L-g2-s1-k0.25-t3 | 42 | 69 | -42,367 | 37 | 67.6 | -48,996 | -31,955 | -63,581 | -20,183 |
| P70N-L-g0-s1-k0-t3 | 63 | 79.4 | -15,728 | 49 | 69.4 | -51,222 | -50,535 | -75,883 | -25,314 |
| P70Y-L-g0-s1-k0.25-t2 | 63 | 77.8 | -10,839 | 50 | 68 | -52,277 | -39,903 | -74,119 | -19,704 |
| P70Y-L-g2-s1-k0.25-t3 | 42 | 71.4 | -54,054 | 37 | 70.3 | -53,094 | -35,507 | -66,014 | -20,583 |
| P50Y-L-g0-s1-k0-t2 | 66 | 78.8 | -17,687 | 52 | 71.2 | -54,273 | -56,929 | -71,181 | -26,070 |
| P50N-L-g0-s1-k0.25-t3 | 63 | 84.1 | -17,877 | 49 | 71.4 | -57,463 | -61,395 | -70,498 | -18,249 |

Per-axis main effects (mean over the configs at each level):

| axis | level | n | is_net | oos_net | is_win | oos_win | is_trades | oos_trades |
|---|---|---|---|---|---|---|---|---|
| X | H | 12 | -13,419 | -9,844 | 73.42 | 76 | 35.83 | 27.5 |
| X | P50N | 12 | -13,904 | -15,957 | 79.08 | 81.56 | 35.75 | 27.67 |
| X | P50Y | 12 | -18,513 | -11,306 | 79.24 | 83.59 | 38.75 | 29.42 |
| X | P70N | 12 | -15,101 | -15,966 | 77.61 | 76.65 | 35.58 | 27 |
| X | P70Y | 12 | -16,478 | -16,124 | 76.78 | 78.23 | 36.25 | 27.58 |
| W | E | 30 | -13,905 | -279 | 74.93 | 85.05 | 31 | 20.5 |
| W | L | 30 | -17,061 | -27,400 | 79.53 | 73.36 | 41.87 | 35.17 |
| G | 0 | 20 | -21,200 | -19,392 | 76.61 | 78.34 | 54.1 | 39.3 |
| G | 2 | 20 | -26,525 | -17,873 | 73.57 | 78.84 | 37.65 | 29.35 |
| G | 4 | 20 | 1,277 | -4,252 | 81.5 | 80.43 | 17.55 | 14.85 |
| S | 1.0 | 30 | -10,318 | -20,737 | 78.97 | 74.55 | 38.93 | 29.17 |
| S | 1.25 | 30 | -20,648 | -6,942 | 75.48 | 83.86 | 33.93 | 26.5 |
| K | 0.0 | 30 | -14,530 | -16,740 | 77.74 | 77.54 | 36.53 | 28.27 |
| K | 0.25 | 30 | -16,436 | -10,938 | 76.71 | 80.87 | 36.33 | 27.4 |
| T | 2.0 | 30 | -13,209 | -12,594 | 75.64 | 77.46 | 36.7 | 28.07 |
| T | 3.0 | 30 | -17,757 | -15,084 | 78.82 | 80.96 | 36.17 | 27.6 |

Lattice neighbours of the pick (one step on one axis), OOS 1x: 1/6 net-positive.

| neighbour | in_grid | oos_trades | oos_win | oos_net | oos_dd | oos_wm |
|---|---|---|---|---|---|---|
| P70N-L-g4-s1-k0-t2 | False | 21 | 61.9 | -21,318 | -39,162 | -13,351 |
| H-E-g4-s1-k0-t2 | False | 11 | 81.8 | 12,835 | -10,178 | -3,971 |
| H-L-g2-s1-k0-t2 | False | 38 | 63.2 | -30,548 | -56,617 | -18,884 |
| H-L-g4-s1.25-k0-t2 | False | 17 | 70.6 | -6,312 | -14,874 | -6,688 |
| H-L-g4-s1-k0.25-t2 | False | 20 | 60 | -22,524 | -36,923 | -14,734 |
| H-L-g4-s1-k0-t3 | False | 21 | 61.9 | -25,366 | -45,520 | -13,051 |

## 7. Entries the screens drop (pick; per index; counts of entry-window days)

| split | index | attempt_days | no_rv | no_atm_iv | gate_fail | gate_pass | dropped_vol_oi_floor | dropped_price_screens | dropped_structure | over_15k_one_lot | margin_full | bad_credit | no_lot |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| IS | NIFTY | 157 | 0 | 0 | 149 | 8 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| IS | BANKNIFTY | 154 | 5 | 0 | 132 | 17 | 0 | 0 | 0 | 5 | 0 | 0 | 0 |
| IS | FINNIFTY | 141 | 52 | 12 | 65 | 12 | 0 | 3 | 8 | 0 | 0 | 0 | 0 |
| IS | MIDCPNIFTY | 35 | 10 | 4 | 10 | 11 | 0 | 4 | 7 | 0 | 0 | 0 | 0 |
| OOS | NIFTY | 153 | 0 | 0 | 142 | 11 | 0 | 0 | 0 | 7 | 0 | 0 | 0 |
| OOS | BANKNIFTY | 134 | 0 | 0 | 106 | 28 | 0 | 1 | 0 | 15 | 3 | 0 | 0 |
| OOS | FINNIFTY | 158 | 0 | 3 | 118 | 37 | 1 | 11 | 18 | 3 | 1 | 0 | 0 |
| OOS | MIDCPNIFTY | 158 | 0 | 2 | 103 | 53 | 2 | 17 | 13 | 13 | 3 | 0 | 0 |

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
