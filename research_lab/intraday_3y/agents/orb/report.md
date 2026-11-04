# Opening-range breakout (ORB) with volume and market filters: 4-year NSE study
*ai_assisted: true. Agent folder `research_lab/intraday_3y/agents/orb/`. All trades use `kit.sim` and the kit cost model
(engine intraday charges plus 0.03%/side slippage; "@0.06%" means 0.06%/side).*

## Bottom line (plain English)
**ORB does not work here, not even with the volume and NIFTY filters. Do not paper-trade it.**
- **No config passed the pre-registered DEV bar.** None of the 56 configs reached PF 1.10 on DEV. Only 3 stayed positive at
  0.06%/side, and the best per-day t-stat was 0.75, which is noise. The pre-registered fallback still ran
  the highest-DEV-net config (`OR15_both_rv2_opp2`) once on HOLDOUT, for information only.
- **HOLDOUT lost Rs110,093** over 560 trades (win 43.8%, PF 0.8, per-day t -1.98,
  31.2% of months positive). Gross edge before costs was **0.1 bps per trade**, i.e. zero.
  **SEEN lost Rs38,417** (PF 0.86). Over the whole 4 years the config **lost Rs84,381**, against
  +Rs30.5k for the live "selective strength" book.
- **Win rate:** it never comes close to 70%. Configs with a 0.5x-range target do win 53-61% of trades, but every one of them
  **loses money on DEV**. That is the high-win-rate, money-losing trade-off the owner said is worthless.
- **What Rs2L became:** 2023 Rs225,443, 2024 Rs213,021,
  2025 Rs93,801, 2026 to 3 Nov Rs172,245. 2023-2024 were in-sample
  (the config was picked on them); 2025-2026 were not.

## The rules that were tested (locked config `OR15_both_rv2_opp2`)
1. **Universe each day:** names with 10-day median 5-min turnover >= Rs50 lakh and prior close > Rs100. Skip a name if
   its open gaps more than 20% from the prior close (corporate-action guard).
2. **Opening range:** the first 15 minutes (the 09:15, 09:20 and 09:25 bars). All three bars must exist. RH = highest high,
   RL = lowest low, W = RH - RL. W must be at least 0.5% of the range midpoint.
3. **Breakout:** only the first 5-minute bar *close* above RH (long) or below RL (short) counts, from the 09:30 bar up to the
   11:55-12:00 bar. If that first break fails the filters, the name is finished on that side for the day.
4. **Filters at the breakout bar's close:**
   - Long: NIFTY 50 must be up since its prior close. Short: NIFTY 50 must be down.
   - RVOL >= 2. RVOL is the cumulative volume from 09:15 through the breakout bar, divided by the average of the same window
     over the previous 10 sessions. Only sessions with at least half the bars count, and at least 5 are needed.
   - The breakout bar must have actually traded (high > low). The day's move must be under 18% either way.
5. **Decision:** one per day, at the first bar where any name has a qualifying break. Buy (or short) the top 2 names at that
   bar ranked by RVOL. Rs1,98,000 is split equally across the picks. No more entries that day.
6. **Entry:** the open of the next 5-minute bar.
7. **Stop:** the opposite side of the range (RL for longs, RH for shorts). It is capped so it is never more than 4x the kit
   ATR% (the breakout bar's 14-bar 5-min ATR) away from the entry.
8. **Target:** 2 x W from the entry. **Exit:** the stop wins any bar that touches both stop and target. Otherwise square off
   at 15:15 (the close of the 15:10 bar). Shorts are intraday MIS.

## How it was chosen (pre-registered in `prereg.json` before any backtest)
- **Grid of 56 configs, all run on DEV only (2022-11-01..2024-10-31):**
  - range 15 or 30 min;
  - long only, or long + short;
  - RVOL >= 2 or >= 3;
  - 7 stop/target pairs: midpoint stop with a 1W, 2W or EOD target; opposite-side stop with a 0.5W, 1W, 2W or EOD target.
- **4 DEV-only diagnostics of the pick:** stop-entry, 5-minute-late entry, no volume filter, no market filter.
  **60 configs in total.**
- **Selection rule:** eligible means DEV n >= 150, net > 0, PF >= 1.10 and net @0.06% > 0. Among eligible configs that also
  sit on a plateau (at least 2/3 of one-step neighbours DEV-positive), take the highest DEV net.
  **Nothing was eligible: the best PF was 1.09.** So the fallback applied: the highest-DEV-net config was
  locked (`lock.json`, with the code's sha256) and evaluated once (`final.py` refuses a second run). Nothing was changed
  afterwards.

## Results per period (kit.summary yardsticks)
| metric | DEV | HOLDOUT | SEEN |
|---|---|---|---|
| sessions | 497 | 329 | 166 |
| trades | 815 | 560 | 284 |
| win % | 46.6 | 43.8 | 44.7 |
| net @0.03% | Rs64,129 | -Rs110,093 | -Rs38,417 |
| net @0.06% | Rs6,332 | -Rs148,408 | -Rs57,840 |
| Rs per year on Rs2L | Rs32,086 | -Rs83,774 | -Rs57,040 |
| PF | 1.09 | 0.8 | 0.86 |
| per-day t | 0.75 | -1.98 | -0.98 |
| % months positive | 50.0 | 31.2 | 22.2 |
| worst month | -Rs30,671 | -Rs28,941 | -Rs31,308 |
| gross bps/trade | 21.1 | 0.1 | 5.9 |
| longs: n / net | 520 / -Rs18,447 | 326 / -Rs87,942 | 156 / -Rs30,315 |
| shorts: n / net | 295 / Rs82,576 | 234 / -Rs22,151 | 128 / -Rs8,102 |
| net without best 5 trades | -Rs10,526 | -Rs154,862 | -Rs74,161 |
| exits (eod/stop/target) | 526/213/76 | 394/139/27 | 197/72/15 |

## What Rs2,00,000 becomes each calendar year (Rs1.98L deployed per decision, not compounded)
| year | from | to | trades | win % | net @0.03% | Rs2L becomes | net @0.06% | Rs2L becomes @0.06% |
|---|---|---|---|---|---|---|---|---|
| 2022 | 2022-11-01 | 2022-12-30 | 59 | 52.5 | Rs11,108 | Rs211,108 | Rs6,378 | Rs206,378 |
| 2023 | 2023-01-02 | 2023-12-29 | 398 | 47.0 | Rs25,443 | Rs225,443 | -Rs3,445 | Rs196,555 |
| 2024 | 2024-01-01 | 2024-12-31 | 424 | 45.8 | Rs13,021 | Rs213,021 | -Rs15,752 | Rs184,248 |
| 2025 | 2025-01-01 | 2025-12-31 | 422 | 42.9 | -Rs106,199 | Rs93,801 | -Rs135,207 | Rs64,793 |
| 2026 | 2026-01-01 | 2026-11-03 | 356 | 44.7 | -Rs27,755 | Rs172,245 | -Rs51,890 | Rs148,110 |

## Monthly table (final config, all periods)
| month | period | trades | wins | win% | net | net_2x | cum |
|---|---|---|---|---|---|---|---|
| 2022-11 | DEV | 29 | 13 | 44.8 | -Rs2,230 | -Rs4,475 | -Rs2,230 |
| 2022-12 | DEV | 30 | 18 | 60.0 | Rs13,338 | Rs10,853 | Rs11,108 |
| 2023-01 | DEV | 35 | 20 | 57.1 | -Rs1,686 | -Rs4,154 | Rs9,422 |
| 2023-02 | DEV | 27 | 12 | 44.4 | Rs13,086 | Rs10,715 | Rs22,508 |
| 2023-03 | DEV | 31 | 15 | 48.4 | -Rs11,647 | -Rs14,125 | Rs10,861 |
| 2023-04 | DEV | 24 | 15 | 62.5 | Rs21,794 | Rs19,782 | Rs32,655 |
| 2023-05 | DEV | 34 | 10 | 29.4 | -Rs9,177 | -Rs11,775 | Rs23,478 |
| 2023-06 | DEV | 34 | 14 | 41.2 | -Rs14,568 | -Rs17,046 | Rs8,910 |
| 2023-07 | DEV | 35 | 16 | 45.7 | Rs4,797 | Rs2,318 | Rs13,707 |
| 2023-08 | DEV | 37 | 13 | 35.1 | -Rs9,869 | -Rs12,465 | Rs3,838 |
| 2023-09 | DEV | 34 | 18 | 52.9 | Rs7,233 | Rs4,896 | Rs11,071 |
| 2023-10 | DEV | 34 | 19 | 55.9 | Rs19,169 | Rs16,828 | Rs30,240 |
| 2023-11 | DEV | 36 | 16 | 44.4 | Rs2,702 | Rs338 | Rs32,942 |
| 2023-12 | DEV | 37 | 19 | 51.4 | Rs3,609 | Rs1,244 | Rs36,551 |
| 2024-01 | DEV | 37 | 23 | 62.2 | Rs24,638 | Rs22,037 | Rs61,189 |
| 2024-02 | DEV | 39 | 15 | 38.5 | -Rs3,188 | -Rs5,663 | Rs58,001 |
| 2024-03 | DEV | 32 | 16 | 50.0 | Rs10,753 | Rs8,633 | Rs68,754 |
| 2024-04 | DEV | 32 | 14 | 43.8 | -Rs14,393 | -Rs16,626 | Rs54,361 |
| 2024-05 | DEV | 37 | 20 | 54.1 | Rs29,987 | Rs27,525 | Rs84,348 |
| 2024-06 | DEV | 31 | 11 | 35.5 | Rs24,686 | Rs22,465 | Rs109,034 |
| 2024-07 | DEV | 40 | 20 | 50.0 | -Rs2,804 | -Rs5,392 | Rs106,230 |
| 2024-08 | DEV | 37 | 16 | 43.2 | -Rs10,757 | -Rs13,219 | Rs95,473 |
| 2024-09 | DEV | 37 | 12 | 32.4 | -Rs30,671 | -Rs33,095 | Rs64,802 |
| 2024-10 | DEV | 36 | 15 | 41.7 | -Rs674 | -Rs3,266 | Rs64,128 |
| 2024-11 | HOLDOUT | 34 | 16 | 47.1 | -Rs16,156 | -Rs18,273 | Rs47,972 |
| 2024-12 | HOLDOUT | 32 | 16 | 50.0 | Rs1,600 | -Rs878 | Rs49,572 |
| 2025-01 | HOLDOUT | 40 | 21 | 52.5 | Rs15,825 | Rs13,116 | Rs65,397 |
| 2025-02 | HOLDOUT | 34 | 12 | 35.3 | -Rs16,317 | -Rs18,619 | Rs49,080 |
| 2025-03 | HOLDOUT | 32 | 8 | 25.0 | -Rs14,520 | -Rs16,639 | Rs34,560 |
| 2025-04 | HOLDOUT | 32 | 16 | 50.0 | -Rs1,354 | -Rs3,599 | Rs33,206 |
| 2025-05 | HOLDOUT | 37 | 20 | 54.1 | -Rs3,546 | -Rs6,023 | Rs29,660 |
| 2025-06 | HOLDOUT | 35 | 11 | 31.4 | -Rs23,654 | -Rs26,125 | Rs6,006 |
| 2025-07 | HOLDOUT | 36 | 16 | 44.4 | -Rs15,933 | -Rs18,630 | -Rs9,927 |
| 2025-08 | HOLDOUT | 33 | 17 | 51.5 | Rs2,948 | Rs732 | -Rs6,979 |
| 2025-09 | HOLDOUT | 38 | 19 | 50.0 | -Rs9,315 | -Rs11,907 | -Rs16,294 |
| 2025-10 | HOLDOUT | 34 | 9 | 26.5 | -Rs28,941 | -Rs31,298 | -Rs45,235 |
| 2025-11 | HOLDOUT | 33 | 14 | 42.4 | -Rs6,316 | -Rs8,552 | -Rs51,551 |
| 2025-12 | HOLDOUT | 38 | 18 | 47.4 | -Rs5,076 | -Rs7,661 | -Rs56,627 |
| 2026-01 | HOLDOUT | 36 | 18 | 50.0 | Rs9,286 | Rs6,930 | -Rs47,341 |
| 2026-02 | HOLDOUT | 36 | 14 | 38.9 | Rs1,376 | -Rs980 | -Rs45,965 |
| 2026-03 | SEEN | 29 | 14 | 48.3 | -Rs5,017 | -Rs7,258 | -Rs50,982 |
| 2026-04 | SEEN | 36 | 18 | 50.0 | Rs15,188 | Rs12,843 | -Rs35,794 |
| 2026-05 | SEEN | 33 | 17 | 51.5 | Rs14,549 | Rs12,330 | -Rs21,245 |
| 2026-06 | SEEN | 38 | 12 | 31.6 | -Rs31,308 | -Rs33,780 | -Rs52,553 |
| 2026-07 | SEEN | 39 | 17 | 43.6 | -Rs5,317 | -Rs7,967 | -Rs57,870 |
| 2026-08 | SEEN | 38 | 21 | 55.3 | -Rs728 | -Rs3,203 | -Rs58,598 |
| 2026-09 | SEEN | 34 | 12 | 35.3 | -Rs15,710 | -Rs18,177 | -Rs74,308 |
| 2026-10 | SEEN | 33 | 15 | 45.5 | -Rs9,273 | -Rs11,619 | -Rs83,581 |
| 2026-11 | SEEN | 4 | 1 | 25.0 | -Rs801 | -Rs1,009 | -Rs84,382 |

## What worked and what did not (DEV only; no HOLDOUT number was used to choose anything)
- **Long-only ORB is dead.** 2 of 28 long-only configs were positive on DEV,
  and only barely. Adding shorts made 13 of 28 positive. All of the pick's DEV profit came from shorts
  (Rs82,576 vs longs -Rs18,447). That did not repeat: on HOLDOUT the longs lost Rs87,942
  and the shorts lost Rs22,151.
- **The volume filter helped on DEV.** The same pick with no RVOL floor made
  -Rs37,930 instead of Rs64,129. But the filtered rule
  still had no edge out of sample.
- **The NIFTY-direction filter added almost nothing:** Rs56,540
  without it.
- **A stop-entry at the range edge was worse** (-Rs44,739):
  intrabar pokes through the range fail more often.
- **Entering 5 minutes late was *better*** (Rs88,586). The bar
  right after a breakout tends to give part of the move back. That is the opposite of the breakout premise, and it is not
  a tradable fix: it is a single DEV diagnostic and was never tested out of sample.
- **Higher win rate costs money.** In the table below a 0.5W target lifts the win rate to ~57%, but those configs lose
  the most. The 2W target wins less often (~42-46%) and was the least bad. Holding to 15:15 sat in between. A 70% win
  rate is not reachable profitably in this family.
- **About 85% of decisions (all periods) happen on the very first bar after the range** (09:30-09:35 for OR15). In practice
  the rule is "short or buy the two highest-RVOL names that close outside their 15-min range at 09:35". The opening
  noise of high-RVOL names (median range width ~2%) dominates any follow-through.

**Average over the 8 entry variants, by exit:**
| exit | win | net | pf |
|---|---|---|---|
| opp05 | 56.8 | -Rs79,854 | 0.85 |
| mid1 | 43.9 | -Rs49,396 | 0.92 |
| opp1 | 47.9 | -Rs32,850 | 0.94 |
| mid2 | 41.6 | -Rs2,084 | 0.99 |
| opp2 | 45.5 | Rs16,135 | 1.02 |
| midE | 41.4 | -Rs31,603 | 0.95 |
| oppE | 45.3 | -Rs15,345 | 0.97 |

**DEV win-rate / money frontier (best DEV-net config in each win-rate band):**
| band | name | n | win | net | per_year | pf | months_pos |
|---|---|---|---|---|---|---|---|
| <45 | OR30_both_rv3_mid2 | 578 | 42.7 | Rs32,732 | Rs16,377 | 1.05 | 62.5 |
| 45-50 | OR15_both_rv2_opp2 | 815 | 46.6 | Rs64,129 | Rs32,086 | 1.09 | 50.0 |
| 50-55 | OR30_long_rv3_opp05 | 406 | 52.7 | -Rs87,773 | -Rs44,098 | 0.82 | 54.2 |
| 55-60 | OR30_both_rv3_opp05 | 578 | 55.4 | -Rs43,548 | -Rs21,789 | 0.93 | 50.0 |
| >=60 | OR15_both_rv2_opp05 | 815 | 61.5 | -Rs40,173 | -Rs20,100 | 0.93 | 41.7 |

**DEV diagnostics of the pick (information only):**
| name | n | win | net | net_2x | pf | t_day | months_pos | gross_bps |
|---|---|---|---|---|---|---|---|---|
| OR15_both_rv2_opp2_stop | 866 | 45.6 | -Rs44,739 | -Rs102,824 | 0.94 | -0.6 | 45.8 | 8.6 |
| OR15_both_rv2_opp2_late1 | 815 | 47.2 | Rs88,586 | Rs30,804 | 1.12 | 1.01 | 50.0 | 24.0 |
| OR15_both_rv0_opp2 | 981 | 44.9 | -Rs37,930 | -Rs96,360 | 0.95 | -0.51 | 37.5 | 11.3 |
| OR15_both_rv2_opp2_nomkt | 932 | 46.0 | Rs56,540 | -Rs1,670 | 1.07 | 0.7 | 54.2 | 18.0 |

**All 56 DEV configs (sorted by DEV net):**
| name | n | win | net | net_2x | pf | t_day | months_pos | gross_bps | net_long | net_short |
|---|---|---|---|---|---|---|---|---|---|---|
| OR15_both_rv2_opp2 | 815 | 46.6 | Rs64,129 | Rs6,332 | 1.09 | 0.75 | 50.0 | 21.1 | -Rs18,447 | Rs82,576 |
| OR15_both_rv3_opp2 | 645 | 47.4 | Rs57,651 | Rs3,873 | 1.08 | 0.65 | 54.2 | 21.1 | -Rs2,887 | Rs60,538 |
| OR30_both_rv3_opp2 | 578 | 46.0 | Rs53,409 | Rs1,214 | 1.08 | 0.57 | 66.7 | 16.7 | -Rs15,597 | Rs69,006 |
| OR30_both_rv3_oppE | 578 | 46.0 | Rs37,087 | -Rs15,108 | 1.05 | 0.4 | 58.3 | 14.8 | -Rs24,821 | Rs61,908 |
| OR30_both_rv3_mid2 | 578 | 42.7 | Rs32,732 | -Rs19,470 | 1.05 | 0.35 | 62.5 | 14.7 | -Rs14,916 | Rs47,649 |
| OR30_both_rv3_opp1 | 578 | 48.8 | Rs31,334 | -Rs20,881 | 1.05 | 0.39 | 54.2 | 16.9 | Rs4,492 | Rs26,842 |
| OR30_both_rv2_opp2 | 753 | 45.7 | Rs23,839 | -Rs33,791 | 1.03 | 0.29 | 54.2 | 13.8 | -Rs7,504 | Rs31,344 |
| OR30_both_rv3_midE | 578 | 42.6 | Rs16,376 | -Rs35,826 | 1.02 | 0.18 | 54.2 | 12.8 | -Rs24,141 | Rs40,517 |
| OR15_both_rv2_oppE | 815 | 46.4 | Rs12,221 | -Rs45,560 | 1.02 | 0.16 | 45.8 | 14.9 | -Rs70,116 | Rs82,337 |
| OR15_both_rv3_oppE | 645 | 47.0 | Rs11,201 | -Rs42,565 | 1.02 | 0.13 | 45.8 | 15.5 | -Rs47,040 | Rs58,241 |
| OR30_both_rv2_mid2 | 753 | 42.8 | Rs10,403 | -Rs47,238 | 1.01 | 0.13 | 45.8 | 13.8 | Rs3,134 | Rs7,270 |
| OR30_both_rv3_mid1 | 578 | 45.3 | Rs9,744 | -Rs42,475 | 1.01 | 0.12 | 58.3 | 14.4 | Rs2,100 | Rs7,644 |
| OR15_long_rv3_mid2 | 462 | 41.6 | Rs4,798 | -Rs33,347 | 1.01 | 0.07 | 54.2 | 15.3 | Rs4,798 | Rs0 |
| OR15_long_rv3_opp2 | 462 | 45.7 | Rs2,605 | -Rs35,539 | 1.0 | 0.03 | 54.2 | 14.3 | Rs2,605 | Rs0 |
| OR30_both_rv2_oppE | 753 | 45.7 | Rs2,430 | -Rs55,196 | 1.0 | 0.03 | 50.0 | 10.9 | -Rs26,505 | Rs28,935 |
| OR15_both_rv2_mid2 | 815 | 41.3 | -Rs2,095 | -Rs59,911 | 1.0 | -0.03 | 50.0 | 13.8 | -Rs18,947 | Rs16,852 |
| OR30_long_rv3_mid1 | 406 | 43.6 | -Rs6,613 | -Rs42,544 | 0.99 | -0.1 | 54.2 | 14.1 | -Rs6,613 | Rs0 |
| OR30_long_rv3_opp1 | 406 | 47.3 | -Rs7,103 | -Rs43,034 | 0.99 | -0.1 | 54.2 | 15.2 | -Rs7,103 | Rs0 |
| OR15_both_rv3_mid2 | 645 | 43.3 | -Rs7,968 | -Rs61,761 | 0.99 | -0.09 | 62.5 | 13.9 | -Rs9,878 | Rs1,910 |
| OR30_both_rv2_midE | 753 | 42.8 | -Rs9,382 | -Rs67,018 | 0.99 | -0.12 | 45.8 | 11.0 | -Rs15,867 | Rs6,486 |
| OR15_long_rv2_mid2 | 598 | 39.5 | -Rs14,577 | -Rs57,456 | 0.97 | -0.22 | 41.7 | 12.8 | -Rs14,577 | Rs0 |
| OR30_long_rv2_mid2 | 547 | 40.6 | -Rs16,332 | -Rs57,353 | 0.97 | -0.25 | 54.2 | 11.1 | -Rs16,332 | Rs0 |
| OR15_both_rv2_opp1 | 815 | 49.8 | -Rs17,617 | -Rs75,407 | 0.98 | -0.25 | 45.8 | 11.7 | -Rs72,642 | Rs55,025 |
| OR15_long_rv2_opp2 | 598 | 44.3 | -Rs17,649 | -Rs60,527 | 0.97 | -0.25 | 50.0 | 13.8 | -Rs17,649 | Rs0 |
| OR15_both_rv3_opp1 | 645 | 49.6 | -Rs19,285 | -Rs73,048 | 0.97 | -0.26 | 45.8 | 11.3 | -Rs67,101 | Rs47,816 |
| OR30_long_rv3_mid2 | 406 | 40.6 | -Rs23,629 | -Rs59,555 | 0.95 | -0.32 | 45.8 | 7.8 | -Rs23,629 | Rs0 |
| OR15_long_rv3_midE | 462 | 41.1 | -Rs26,500 | -Rs64,636 | 0.95 | -0.4 | 41.7 | 11.2 | -Rs26,500 | Rs0 |
| OR30_long_rv3_opp2 | 406 | 44.1 | -Rs27,191 | -Rs63,117 | 0.95 | -0.36 | 50.0 | 8.0 | -Rs27,191 | Rs0 |
| OR30_long_rv2_opp2 | 547 | 43.9 | -Rs27,714 | -Rs68,731 | 0.95 | -0.41 | 50.0 | 9.7 | -Rs27,714 | Rs0 |
| OR30_long_rv3_midE | 406 | 40.6 | -Rs32,854 | -Rs68,777 | 0.94 | -0.45 | 45.8 | 6.1 | -Rs32,854 | Rs0 |
| OR30_long_rv2_midE | 547 | 40.6 | -Rs35,471 | -Rs76,486 | 0.93 | -0.55 | 58.3 | 7.5 | -Rs35,471 | Rs0 |
| OR15_long_rv3_oppE | 462 | 45.0 | -Rs36,410 | -Rs74,543 | 0.94 | -0.51 | 45.8 | 9.3 | -Rs36,410 | Rs0 |
| OR30_long_rv3_oppE | 406 | 44.1 | -Rs36,416 | -Rs72,338 | 0.93 | -0.48 | 45.8 | 6.4 | -Rs36,416 | Rs0 |
| OR30_both_rv2_opp1 | 753 | 47.4 | -Rs39,075 | -Rs96,709 | 0.95 | -0.54 | 37.5 | 8.8 | -Rs34,080 | -Rs4,995 |
| OR15_both_rv2_opp05 | 815 | 61.5 | -Rs40,173 | -Rs97,971 | 0.93 | -0.72 | 41.7 | 11.0 | -Rs68,013 | Rs27,841 |
| OR30_both_rv3_opp05 | 578 | 55.4 | -Rs43,548 | -Rs95,734 | 0.93 | -0.66 | 50.0 | 9.6 | -Rs80,072 | Rs36,524 |
| OR15_both_rv3_opp05 | 645 | 59.1 | -Rs46,561 | -Rs100,307 | 0.92 | -0.76 | 50.0 | 8.0 | -Rs107,687 | Rs61,126 |
| OR30_long_rv2_oppE | 547 | 43.9 | -Rs46,852 | -Rs87,864 | 0.92 | -0.7 | 45.8 | 6.1 | -Rs46,852 | Rs0 |
| OR15_both_rv3_midE | 645 | 42.9 | -Rs48,723 | -Rs102,507 | 0.93 | -0.58 | 50.0 | 8.7 | -Rs46,314 | -Rs2,409 |
| OR30_long_rv2_mid1 | 547 | 41.9 | -Rs52,315 | -Rs93,325 | 0.9 | -0.89 | 45.8 | 7.5 | -Rs52,315 | Rs0 |
| OR30_both_rv2_mid1 | 753 | 44.2 | -Rs54,970 | -Rs112,612 | 0.92 | -0.78 | 33.3 | 8.3 | -Rs27,936 | -Rs27,034 |
| OR15_both_rv2_midE | 815 | 41.1 | -Rs56,066 | -Rs113,870 | 0.92 | -0.74 | 37.5 | 7.8 | -Rs67,870 | Rs11,803 |
| OR30_long_rv2_opp1 | 547 | 45.5 | -Rs57,432 | -Rs98,440 | 0.89 | -0.94 | 33.3 | 7.0 | -Rs57,432 | Rs0 |
| OR15_long_rv3_mid1 | 462 | 43.9 | -Rs59,936 | -Rs98,061 | 0.88 | -1.02 | 45.8 | 6.6 | -Rs59,936 | Rs0 |
| OR15_long_rv2_midE | 598 | 39.1 | -Rs60,202 | -Rs103,067 | 0.9 | -0.97 | 33.3 | 6.7 | -Rs60,202 | Rs0 |
| OR15_long_rv2_oppE | 598 | 44.0 | -Rs66,020 | -Rs108,884 | 0.89 | -0.97 | 37.5 | 7.0 | -Rs66,020 | Rs0 |
| OR15_long_rv3_opp1 | 462 | 47.8 | -Rs67,694 | -Rs105,817 | 0.88 | -1.05 | 45.8 | 4.6 | -Rs67,694 | Rs0 |
| OR15_both_rv2_mid1 | 815 | 44.3 | -Rs71,965 | -Rs129,774 | 0.9 | -1.05 | 41.7 | 5.3 | -Rs66,468 | -Rs5,497 |
| OR15_long_rv2_mid1 | 598 | 42.1 | -Rs77,574 | -Rs120,434 | 0.86 | -1.4 | 33.3 | 4.2 | -Rs77,574 | Rs0 |
| OR15_both_rv3_mid1 | 645 | 45.6 | -Rs81,535 | -Rs135,315 | 0.89 | -1.09 | 45.8 | 4.6 | -Rs68,526 | -Rs13,009 |
| OR15_long_rv2_opp1 | 598 | 47.3 | -Rs85,924 | -Rs128,781 | 0.85 | -1.39 | 41.7 | 4.3 | -Rs85,924 | Rs0 |
| OR30_long_rv3_opp05 | 406 | 52.7 | -Rs87,773 | -Rs123,680 | 0.82 | -1.52 | 54.2 | 1.9 | -Rs87,773 | Rs0 |
| OR15_long_rv2_opp05 | 598 | 60.0 | -Rs94,672 | -Rs137,526 | 0.81 | -1.86 | 37.5 | 4.6 | -Rs94,672 | Rs0 |
| OR15_long_rv3_opp05 | 462 | 57.4 | -Rs100,525 | -Rs138,639 | 0.79 | -1.84 | 37.5 | -0.2 | -Rs100,525 | Rs0 |
| OR30_both_rv2_opp05 | 753 | 55.0 | -Rs105,562 | -Rs163,171 | 0.84 | -1.79 | 33.3 | 1.4 | -Rs109,455 | Rs3,893 |
| OR30_long_rv2_opp05 | 547 | 53.2 | -Rs120,016 | -Rs161,006 | 0.76 | -2.35 | 29.2 | -3.3 | -Rs120,016 | Rs0 |

## Risks and caveats
- **The DEV profit was a selection artefact.** The best of 56 correlated configs had DEV t = 0.75. Without its best 5
  trades DEV is already negative (-Rs10,526). Gross edge fell from 21.1 bps/trade (DEV) to
  0.1 (HOLDOUT) and 5.9 (SEEN), against ~14 bps of round-trip costs.
- **Survivorship:** the universe is *today's* NIFTY 500 list, as in every family of this study, so results are comparable
  but slightly flattering.
- **Fills:** fills are at 5-minute bar opens and stops are modelled from 5-minute bars, with the stop winning a bar that
  touches both. Real fills right after 09:30 on high-RVOL names can be worse than 0.03%/side, and the @0.06% line is worse
  still in every period.
- **Shorts** assume MIS short availability on every name. In practice some names (ASM/T2T) cannot be shorted intraday,
  which would remove part of the short book.
- **Prior evidence agrees:** ORB on 6 months of 2026 data (PF ~0.8) and NIFTY-index ORB both failed. This 4-year test with
  volume and market filters reaches the same verdict.

## Files
- `prereg.json`: rules, 56-config grid, diagnostics, selection rule and pass criteria (written before any backtest).
- `orb_core.py`: engine. `verify_core.py` cross-checks it against brute force (800 selections, 0 mismatches).
- `dev_grid.py` produces `grid_dev.csv` (56 + 4 configs), `selection.json` and `dev_trades_pick.csv`.
- `lock.json`: locked config plus code sha256. `final.py` is the one-shot run, writing `final_results.json`,
  `final_trades.csv` (DEV + HOLDOUT + SEEN, with a `period` column) and `final_monthly.csv`.
- `make_report.py` builds this report.
