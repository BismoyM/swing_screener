# Overnight momentum: buy today's strong names at 15:15, sell next morning (agent `overnight`)

## Verdict: HOLDOUT FAILED. Do not trade this.

Buying the day's strongest liquid NSE names at the 15:15 bar and selling them the next morning made a lot of
money in DEV (Nov-2022..Oct-2024): +Rs183,371 over two years on Rs2L, PF 1.49, per-day t 2.78.
The neighbouring settings were profitable too (36 of 54 configs, 20 passed every DEV filter). That edge did not
survive. On HOLDOUT (Nov-2024..Feb-2026, run once, frozen config) the same rules made **-Rs702**
(PF 0.997, t -0.02, 45.0% wins), and **-Rs19,795** at 0.06%/side. On SEEN (Mar..Nov-2026,
information only) they made **-Rs50,348** (PF 0.65). The gross edge per trade fell from 70.4 bps to
35.0 bps to -6.8 bps. Delivery costs are ~34.7 bps per round trip (STT 0.1% on each side), so
HOLDOUT was exactly break-even before slippage stress and SEEN lost outright.

**Win rate:** 45.0% on HOLDOUT. No config in the whole DEV grid reached 60% (best 57.5%). The owner's ~70% is out of reach
for this family. Each night's gap is a coin flip of +-1-2%, and a 35 bps cost hurdle sits on top of it.

Compared with the live "selective strength" book (+Rs30.5k over 4 years): this family's 4-year total is
+Rs132,321. All of that, and more, came from the in-sample DEV years. Out of sample (HOLDOUT+SEEN) it is
**-Rs51,050** over 446 trades (PF 0.87, t -1.04).

## Rules of the frozen config (`X0930_up_clv0.0_rv1.5`)

* **When:** every session, decide at the close of the 15:10-15:15 bar (slot 71). Do not open a position if the
  next session is a short special session (Muhurat / DR-drill Saturday). These are announced in advance.
* **Market filter:** NIFTY must be up since its prior close at the 15:10 bar close.
* **Universe:** median 5-min turnover over the prior 10 sessions >= Rs50 lakh, prior close > Rs100. The live guards
  also apply: |today's opening gap| < 20%, day return < 18%, and the decision bar has H > L (not locked).
* **Signal:** return since the prior close minus NIFTY's (to the 15:10 close) >= 3%. Volume 09:15..15:15 must be >= 1.5x its
  average over the prior 10 sessions (same window; sessions with >= 36 bars; >= 5 sessions). There is no close-location
  filter. Rank by return vs NIFTY and buy the top 2 (1 if only one qualifies).
* **Size:** Rs1.98L split equally over the picks. Shares = floor(notional / price). A pick that cannot fill is not
  substituted.
* **Entry:** OPEN of the 15:15 bar. If that bar is missing or locked (H == L), use the 15:20 bar, then the 15:25 bar.
* **Exit:** next session, at the close of the bar ending 09:30 (09:25-09:30 bar). There is no stop.
* **Costs:** delivery (CNC) round trip, `kit.delivery_charges`, on fills slipped 0.03%/side (and 0.06%/side for net_2x).
  A flat round trip on Rs99k costs 34.6 bps (40.6 bps at 0.06%).

## Method (pre-registered in `prereg.json` before any backtest)

* Grid of **54 configs**: exit {09:15 open, 09:30 close, 10:30 close} x market {all days, NIFTY up} x close-location
  floor {none, 0.75, 0.9} x relative-volume floor {none, 1.5, 3}, with return vs NIFTY >= 3% and top 2 fixed.
* **Selection rule:** among configs with DEV n >= 150, DEV net > 0 at 0.03% and at 0.06%, PF >= 1.10, both DEV years
  positive, and >= 75% of one-step neighbours profitable, take the highest DEV net. 20 configs qualified, and the
  pick had 6/6 profitable neighbours. HOLDOUT was run once, for the pick only. Nothing was changed afterwards.
* No look-ahead: features use bars up to the 15:10 close. The entry is the next bar's open (the decision close to
  15:15 open move is -0.1 bps on average, so the fill is continuous). A period's trades must also exit inside it.

## Results per period (kit.summary; Rs, net of delivery charges and slippage)

| period | trades | win% | net @0.03% | net @0.06% | Rs/yr on 2L | PF | t/day | months+ % | worst month | gross bps/trade | cost bps/trade |
|---|---|---|---|---|---|---|---|---|---|---|---|
| DEV 2022-11-01..2024-10-31 | 527 | 49.9 | 183,371 | 151,506 | 92,000 | 1.49 | 2.78 | 70.8 | -10,316 | 70.4 | 34.7 |
| HOLDOUT 2024-11-01..2026-02-28 | 318 | 45 | -702 | -19,795 | -536 | 1 | -0.02 | 50 | -17,599 | 35 | 34.7 |
| SEEN 2026-03-01..2026-11-03 | 128 | 41.4 | -50,348 | -57,935 | -75,990 | 0.65 | -1.66 | 22.2 | -14,432 | -6.8 | 34.6 |

Out of sample combined (HOLDOUT+SEEN): 446 trades, 43.9% wins, net -Rs51,050 (-Rs77,731 at 0.06%),
PF 0.87, t -1.04, 40.0% positive months.

### Stress views (pre-registered; information only)

| period | net (15:15 entry) | net (15:20 entry) | gross bps (15:15) | gross bps (15:20) | net without best 5 trades |
|---|---|---|---|---|---|
| DEV | 183,371 | 111,449 | 70.4 | 56.5 | 131,888 |
| HOLDOUT | -702 | -22,739 | 35 | 27.9 | -35,852 |
| SEEN | -50,348 | -53,577 | -6.8 | -9.9 | -74,144 |

A 5-minute-late entry (15:20) costs 3-14 bps of gross per trade (14 on DEV, 7 on HOLDOUT, 3 on SEEN). The day's strongest names pop in the 15:15-15:20 bar
(+13.6 bps on DEV, t 4.6; the whole liquid universe shows +0.6 bps there) and then give most of it back by the close.
So live execution would have to be at 15:15 sharp.

## What Rs2,00,000 becomes (fixed Rs1.98L per decision, not compounded)

12 months November..October:

| index | trades | win% | net | net_2x | months+ | months | end_on_2L | return% |
|---|---|---|---|---|---|---|---|---|
| Nov2022-Oct2023 | 248 | 51.2 | 70,463 | 55,239 | 10 | 12 | 270,463 | 35.2 |
| Nov2023-Oct2024 | 279 | 48.7 | 112,908 | 96,267 | 7 | 12 | 312,908 | 56.5 |
| Nov2024-Oct2025 | 239 | 44.4 | 5,069 | -9,191 | 6 | 12 | 205,069 | 2.5 |
| Nov2025-Oct2026 | 206 | 43.2 | -56,798 | -69,159 | 3 | 12 | 143,202 | -28.4 |
| Nov2026-Oct2027 | 1 | 100 | 679 | 620 | 1 | 1 | 200,679 | 0.3 |

Calendar years (2022 = Nov-Dec only, 2026 = to 3-Nov):

| y | trades | win% | net | net_2x | months+ | months | end_on_2L | return% |
|---|---|---|---|---|---|---|---|---|
| 2022 | 44 | 61.4 | 18,329 | 15,602 | 2 | 2 | 218,329 | 9.2 |
| 2023 | 258 | 50 | 76,275 | 60,575 | 9 | 12 | 276,275 | 38.1 |
| 2024 | 259 | 48.3 | 104,896 | 89,462 | 8 | 12 | 304,896 | 52.4 |
| 2025 | 242 | 42.6 | -15,036 | -29,543 | 5 | 12 | 184,964 | -7.5 |
| 2026 | 170 | 44.1 | -52,143 | -62,321 | 3 | 11 | 147,857 | -26.1 |

## Monthly tables (net at 0.03%/side)

DEV (in-sample, used for the choice):

| month | trades | wins | win% | net | cum |
|---|---|---|---|---|---|
| 2022-11 | 24 | 15 | 62.5 | 13,881 | 13,881 |
| 2022-12 | 20 | 12 | 60 | 4,447 | 18,328 |
| 2023-01 | 13 | 9 | 69.2 | 1,112 | 19,440 |
| 2023-02 | 10 | 4 | 40 | 1,514 | 20,954 |
| 2023-03 | 18 | 9 | 50 | -4,425 | 16,529 |
| 2023-04 | 25 | 12 | 48 | 1,917 | 18,446 |
| 2023-05 | 25 | 15 | 60 | 17,561 | 36,007 |
| 2023-06 | 26 | 11 | 42.3 | 10,946 | 46,953 |
| 2023-07 | 29 | 12 | 41.4 | 6,482 | 53,435 |
| 2023-08 | 20 | 12 | 60 | 18,929 | 72,364 |
| 2023-09 | 24 | 11 | 45.8 | 4,386 | 76,750 |
| 2023-10 | 14 | 5 | 35.7 | -6,287 | 70,463 |
| 2023-11 | 24 | 13 | 54.2 | -3,368 | 67,095 |
| 2023-12 | 30 | 16 | 53.3 | 27,509 | 94,604 |
| 2024-01 | 22 | 14 | 63.6 | 36,089 | 130,693 |
| 2024-02 | 24 | 10 | 41.7 | -1,602 | 129,091 |
| 2024-03 | 21 | 12 | 57.1 | 16,927 | 146,018 |
| 2024-04 | 18 | 9 | 50 | 4,702 | 150,720 |
| 2024-05 | 18 | 11 | 61.1 | 17,310 | 168,030 |
| 2024-06 | 28 | 11 | 39.3 | -5,009 | 163,021 |
| 2024-07 | 27 | 15 | 55.6 | 25,446 | 188,467 |
| 2024-08 | 28 | 12 | 42.9 | 7,486 | 195,953 |
| 2024-09 | 29 | 8 | 27.6 | -10,316 | 185,637 |
| 2024-10 | 10 | 5 | 50 | -2,266 | 183,371 |

HOLDOUT (run once):

| month | trades | wins | win% | net | cum |
|---|---|---|---|---|---|
| 2024-11 | 16 | 10 | 62.5 | 14,608 | 14,608 |
| 2024-12 | 18 | 8 | 44.4 | 1,521 | 16,129 |
| 2025-01 | 28 | 15 | 53.6 | 3,741 | 19,870 |
| 2025-02 | 12 | 3 | 25 | -17,599 | 2,271 |
| 2025-03 | 22 | 12 | 54.5 | 12,751 | 15,022 |
| 2025-04 | 24 | 10 | 41.7 | -1,777 | 13,245 |
| 2025-05 | 20 | 11 | 55 | 6,623 | 19,868 |
| 2025-06 | 24 | 8 | 33.3 | -4,385 | 15,483 |
| 2025-07 | 15 | 5 | 33.3 | 3,350 | 18,833 |
| 2025-08 | 17 | 6 | 35.3 | -4,023 | 14,810 |
| 2025-09 | 21 | 9 | 42.9 | -1,483 | 13,327 |
| 2025-10 | 22 | 9 | 40.9 | -8,258 | 5,069 |
| 2025-11 | 22 | 8 | 36.4 | -6,728 | -1,659 |
| 2025-12 | 15 | 7 | 46.7 | 2,753 | 1,094 |
| 2026-01 | 16 | 7 | 43.8 | -8,187 | -7,093 |
| 2026-02 | 26 | 15 | 57.7 | 6,392 | -701 |

SEEN (information only):

| month | trades | wins | win% | net | cum |
|---|---|---|---|---|---|
| 2026-03 | 16 | 5 | 31.2 | -13,748 | -13,748 |
| 2026-04 | 24 | 10 | 41.7 | -10,989 | -24,737 |
| 2026-05 | 12 | 7 | 58.3 | 3,424 | -21,313 |
| 2026-06 | 21 | 9 | 42.9 | -1,388 | -22,701 |
| 2026-07 | 24 | 10 | 41.7 | -9,670 | -32,371 |
| 2026-08 | 8 | 3 | 37.5 | -219 | -32,590 |
| 2026-09 | 12 | 3 | 25 | -14,432 | -47,022 |
| 2026-10 | 10 | 5 | 50 | -4,005 | -51,027 |
| 2026-11 | 1 | 1 | 100 | 679 | -50,348 |

## DEV grid: what worked and what did not (DEV only, full table in `grid_dev.csv`)

Top 12 configs by DEV net:

| id | n | win | net | net_2x | pf | t_day | months_pos | H1 | H2 | plateau | eligible |
|---|---|---|---|---|---|---|---|---|---|---|---|
| X0930_up_clv0.0_rv1.5 | 527 | 49.9 | 183,371 | 151,506 | 1.49 | 2.78 | 70.8 | 70,463 | 112,908 | 6/6 | True |
| X0930_up_clv0.0_rv3.0 | 433 | 51 | 167,467 | 138,859 | 1.54 | 2.71 | 70.8 | 66,376 | 101,091 | 5/5 | True |
| X0930_up_clv0.0_rv0.0 | 537 | 49.5 | 148,866 | 116,702 | 1.36 | 2.2 | 70.8 | 38,378 | 110,488 | 5/5 | True |
| X1030_up_clv0.0_rv1.5 | 527 | 47.2 | 147,938 | 116,084 | 1.31 | 1.92 | 66.7 | 52,837 | 95,101 | 5/5 | True |
| X0930_all_clv0.0_rv1.5 | 910 | 48 | 140,209 | 84,695 | 1.2 | 1.64 | 54.2 | 78,017 | 62,192 | 6/6 | True |
| X1030_up_clv0.0_rv0.0 | 537 | 48.2 | 138,059 | 105,898 | 1.28 | 1.73 | 54.2 | 29,604 | 108,455 | 4/4 | True |
| X0915_up_clv0.0_rv1.5 | 527 | 55.2 | 121,431 | 89,585 | 1.67 | 3.23 | 70.8 | 49,920 | 71,511 | 5/5 | True |
| X0930_up_clv0.75_rv3.0 | 355 | 48.5 | 110,964 | 85,547 | 1.39 | 1.89 | 54.2 | 48,269 | 62,695 | 6/6 | True |
| X0915_all_clv0.0_rv3.0 | 739 | 52 | 110,556 | 61,679 | 1.38 | 2.41 | 70.8 | 44,722 | 65,834 | 4/4 | True |
| X1030_up_clv0.0_rv3.0 | 433 | 47.8 | 110,293 | 81,702 | 1.28 | 1.65 | 58.3 | 60,414 | 49,879 | 4/4 | True |
| X0930_all_clv0.0_rv0.0 | 943 | 47.6 | 107,379 | 50,263 | 1.14 | 1.25 | 54.2 | 46,699 | 60,680 | 4/5 | True |
| X0930_all_clv0.0_rv3.0 | 739 | 47.9 | 104,661 | 55,786 | 1.17 | 1.31 | 58.3 | 68,852 | 35,810 | 5/5 | True |

How each setting did across the grid (DEV):

| setting | configs | DEV-profitable | mean DEV net | best DEV win% |
|---|---|---|---|---|
| exit = X0915 | 18 | 13 | 42,678 | 57.5 |
| exit = X0930 | 18 | 13 | 51,310 | 51 |
| exit = X1030 | 18 | 10 | 5820 | 48.2 |
| mkt = all | 27 | 14 | -1859 | 52 |
| mkt = up | 27 | 22 | 68,398 | 57.5 |
| clv_min = 0.0 | 18 | 18 | 108,132 | 57.5 |
| clv_min = 0.75 | 18 | 14 | 33,938 | 52.2 |
| clv_min = 0.9 | 18 | 4 | -42,262 | 47.2 |
| rv_min = 0.0 | 18 | 10 | 12,273 | 53.8 |
| rv_min = 1.5 | 18 | 13 | 43,568 | 55.2 |
| rv_min = 3.0 | 18 | 13 | 43,967 | 57.5 |

* **Worked on DEV:**
  * The NIFTY-up filter. 22/27 configs were profitable with it, against 14/27 without.
  * Heavy volume (>= 1.5x) beat no volume filter.
  * Exiting at 09:15 or 09:30 rather than 10:30. The 09:15 open gave the best win rates (up to 57.5%) and per-day t.
  * Stronger names gapped more: gross 50 bps for +3-5% vs NIFTY, against 159 bps for > +12% (DEV).
  * Friday decisions (weekend hold) were the best weekday on DEV.
* **Did not work, even on DEV:**
  * "Close near the day's high". A close-location floor of 0.9 lost money in 14 of 18 variants. Names pinned at
    their high at 15:10 had *less* overnight follow-through.
  * Trading every day without the market filter was marginal at 0.06%/side.
* **Did not work out of sample:** everything. The frozen pick broke even on HOLDOUT and lost on SEEN.

## Why it failed (post-hoc, descriptive; computed after the single HOLDOUT run, cannot change the verdict)

Mean log return per leg of the final config's trades (bps):

| period | 15:15->15:20 | 15:20->close | close->next open | open->09:30 |
|---|---|---|---|---|
| DEV | +13.6 | -8.9 | +52.2 | +10.0 |
| HOLDOUT | +6.6 | -15.5 | +32.2 | +9.5 |
| SEEN | +2.1 | -6.0 | +17.1 | -22.8 |

Unconditional overnight drift of the whole liquid universe (15:15 open -> next 09:15 open, every name, every day):
24.3 bps in DEV, 10.5 bps in HOLDOUT, 14.3 bps in SEEN. NIFTY's own close -> next open: 10.3, 4.5 and -2.5 bps per night.
Most of the DEV edge was the 2022-24 bull market's overnight drift (PSU/defence/rail names dominate the DEV trades:
MAZDOCK, COCHINSHIP, IRCON, RVNL, HUDCO, PFC), amplified by picking the highest-beta names of the day. When the
market-wide overnight drift shrank, the gap the picks earned fell below the ~35 bps delivery cost. The same picks'
return up to the 09:15 open was about 23 bps on HOLDOUT, so an earlier exit would not have rescued it either.

## Risks and caveats (they all point the same way: the true edge is probably smaller than measured)

* **Survivorship:** the universe is *today's* NIFTY 500 list projected back to 2022. Names that later entered
  the index had strong past runs, which flatters DEV overnight drift most.
* **Execution:** the edge needs a fill at the 15:15 open (5 minutes late = -3 to -14 bps). Selling at 09:30 is
  easy, but BTST sells are not allowed in trade-for-trade/ASM names, and a BTST sell carries short-delivery
  (auction) risk if the seller defaults.
* **Dividends:** prices are not dividend-adjusted. A hold across an ex-date books the drop as a loss although the
  holder of record gets the dividend. This is conservative but small.
* **Regime:** profits are concentrated in a bull market for retail-favourite sectors. Dropping the best 10 DEV days
  cut DEV net from Rs183k to Rs61k.

## Files

* `prereg.json`: rules, grid, selection rule and pass criteria, written before any backtest.
* `overnight_lib.py`: features from per-slot slices, the two-day simulation, and grid/neighbour helpers.
* `verify_lib.py`: mechanics check against direct panel reads (0 mismatches) and delivery cost check.
* `run_dev.py` / `run_dev.out` / `grid_dev.csv` / `pick.json`: the DEV grid and the pick.
* `dev_robustness.py` / `.out`: DEV-only robustness of the pick.
* `run_final.py` / `run_final.out` / `final_results.json` / `final_trades.csv`: the frozen pick on DEV, HOLDOUT
  (once) and SEEN, with all 973 trades and a `period` column.
* `posthoc_explain.py` / `.out`: the descriptive decomposition above.
