# Rs2,00,000 portfolios from the strategies that survived -- round 3 portfolio analyst

ai_assisted: true | written 2026-11-04 | folder `research_lab/round3/portfolio/` | pre-registration `prereg.json` (written before any portfolio number was computed) | run log `run_log.txt`

## The plain answer

1. **No portfolio here gets about 70% winning trades AND clearly-better-than-deposit profit in today's market structure.** That is the trade-off, stated plainly. The only part with a 75-85% win rate is the BANKNIFTY condor. Since Nov-2024 BANKNIFTY has had monthly expiries only, so the condor trades 3-4 times a year. On Rs2L it made Rs10,133 in 2025 (5.1%) and Rs15,042 in Jan-Sep 2026 (7.5%), roughly deposit-level money. The momentum book makes the real money, but only 57% of its trades win, and it can have flat or losing years.
2. **Best fit under the rule written before the results: P5 -- Half and half + idle cash** (Rs1L momentum + Rs1L cash as condor margin; in months the momentum half is in cash, that cash is extra condor margin).
   - **Every year positive:** each calendar year 2021-26 started with Rs2L and ended above it, at Rs2.82L, Rs2.44L, Rs2.81L, Rs2.54L, Rs2.18L, Rs2.12L.
   - **Trades:** 66% of 286 trades won.
   - **Last 3 years:** Rs2L invested at the end of Oct-2023 became Rs3.40L by Sep-2026 (19.9% a year).
   - **Months:** 60% of the 35 months were positive.
   - **Risk:** the worst month was -2.9%. The worst fall from a peak was -5.7% on month-end values and -7.8% on daily values.
   - **Also passing:** P2. The tie-break (3-year end value) chose P5.
3. **Read P5's small print before trusting it:**
   - **The win rate is a blend.** Its condor half wins about 80% of trades and its momentum half about 57%. In 2025-26 the condor half traded only 3 times, so P5's win rate was 61%, not 70%.
   - **2026 rests on two trades.** The year is positive only because two condors in Mar and May 2026 made Rs12,502 while the momentum half lost Rs349.
   - **The momentum results are flattering.** They are in-sample for the momentum family and include three exceptional years (2021, 2023, 2024). Over 2010-20, verifiers found an edge over NIFTY that is plausible but statistically unproven. They also found that real drawdowns of the full momentum book could reach ~50% in a crash.
4. **If the win rate matters most: P2 (condor only).** It won 82% of 109 trades and was positive in all six years. It is also the calmest: the worst fall from a peak in the last 3 years was -4.4% on daily values.
   - **But the money is small now.** Most of its money came in 2021-22, from weekly expiries that BANKNIFTY no longer has (Rs37,266 and Rs60,555).
   - Because it now trades only 3-4 times a year, most months are flat: only 40% of the last 35 months were positive, even though 81% of its trades won.
   - Over the last 3 years Rs2L became only Rs2.56L (8.9% a year).
   - **A high win rate that earns deposit-level money is not real profit.**
5. **If profit matters most: P4 (momentum, plus condors using the cash in months the momentum book is out of the market).**
   - **Profit:** over the last 3 years Rs2L became Rs4.30L (30.0% a year), and every calendar year was positive.
   - **Trades:** only 60% of trades won.
   - **Risk:** the worst fall from a peak was -16.4% on daily values. In a crash it could be several times that.
6. **What none of them can promise:**
   - profit every month (the best managed 60-67% of months);
   - a 70% win rate together with real profit while BANKNIFTY has only monthly expiries;
   - that the 2023-24 momentum years repeat;
   - any protection beyond the 200-day cash filter in a sudden 2008- or 2020-style crash.

## 1. The five portfolios at a glance (base case)

Each calendar year starts with a fresh Rs2,00,000 (2026 = Jan-Sep; the options data ends on 18-Sep-2026). The momentum book was in cash from Mar to Oct 2026. The last-3-years block invests Rs2L at the close of 31-Oct-2023 and compounds it to Sep-2026.

| | P1 Momentum only | P2 Condor only | P3 Half and half | P4 Momentum + condors with idle cash | P5 Half and half + idle cash |
|---|---:|---:|---:|---:|---:|
| Rs2L at end of 2021 | 3,10,760 | 2,37,266 | 2,82,126 | 3,10,760 | 2,82,126 |
| Rs2L at end of 2022 | 2,00,365 | 2,60,555 | 2,29,605 | 2,12,822 | 2,43,609 |
| Rs2L at end of 2023 | 3,39,709 | 2,11,241 | 2,76,833 | 3,53,725 | 2,80,721 |
| Rs2L at end of 2024 | 2,77,464 | 2,31,214 | 2,53,987 | 2,77,464 | 2,53,987 |
| Rs2L at end of 2025 | 2,27,995 | 2,10,133 | 2,15,057 | 2,32,061 | 2,17,555 |
| Rs2L at end of 2026 (Jan-Sep) | 1,99,301 | 2,15,042 | 1,99,651 | 2,11,803 | 2,12,153 |
| Calendar years with a profit | 5 of 6 | 6 of 6 | 5 of 6 | 6 of 6 | 6 of 6 |
| Average yearly gain on Rs2L | +59,266 | +27,575 | +42,876 | +66,439 | +48,358 |
| Trades 2021-26 (closed round trips) | 181 | 109 | 284 | 200 | 286 |
| Trade win rate 2021-26 | 57.5% | 81.7% | 66.2% | 60.0% | 66.4% |
| Trade win rate 2025-26 (monthly-expiry era) | 58.5% | 85.7% | 59.5% | 61.4% | 61.4% |
| Positive months 2021-26 | 54% | 55% | 64% | 64% | 67% |
| **Last 3 years: Rs2L (31-Oct-2023) became** | **4,10,682** | **2,56,389** | **3,15,940** | **4,30,081** | **3,39,534** |
| Last 3 years: return a year | 28.0% | 8.9% | 17.0% | 30.0% | 19.9% |
| Last 3 years: trades / won | 81 / 48 | 26 / 21 | 103 / 65 | 84 / 51 | 106 / 68 |
| Last 3 years: trade win rate | 59.3% | 80.8% | 63.1% | 60.7% | 64.2% |
| Last 3 years: positive months (of 35) | 19 (54%) | 14 (40%) | 20 (57%) | 22 (63%) | 21 (60%) |
| Last 3 years: worst month | -5.8% (-23,005, 2025-07) | -3.3% (-7,925, 2024-12) | -3.1% (-9,423, 2025-07) | -5.8% (-23,391, 2025-07) | -2.9% (-9,423, 2025-07) |
| Last 3 years: max drawdown, month-end / daily | -11.2% / -16.4% | -3.7% / -4.4% | -6.0% / -7.8% | -11.2% / -16.4% | -5.7% / -7.8% |
| Pre-registered bar: R1 profit every calendar year | NO | yes | NO | yes | yes |
| Pre-registered bar: R2 real profit (avg >= Rs14k/yr and 3-yr CAGR >= 7%) | yes | yes | yes | yes | yes |
| Pre-registered bar: R3 trade win rate >= 65% | NO | yes | yes | NO | yes |

**What counts as a trade.** A trade is a closed round trip: a stock bought and later fully sold (including when the whole book goes to cash), or one iron condor. It is counted in the month it closes. A win means net P&L above zero after costs. For momentum, wins are judged from the actual purchase price. In the last-3-years block, stocks already held on 31-Oct-2023 count as bought that day.

The momentum research also counted 'stock-month picks': 520 picks in 2021-26, of which 60.2% were up in their month. Either way, momentum wins under 60% of the time. Its profit comes from winners averaging about +26% against losers averaging about -9%.

## 2. The building blocks, and the corrections applied

### 2a. Momentum sleeve (status PLAUSIBLE)

**Rule.** This is the live rule in `momentum_lab/momentum_paper.py`, run through the researcher's simulator (`momlib.py`, imported read-only).
- At each month-end close, rank the F&O stocks by 12-month return.
- Hold the top 10 at equal weight.
- Hold 100% cash when NIFTY closes at or below its 200-day average.

**Universe.** Base case: the **real month-by-month F&O list** (Yahoo prices, including names later dropped from F&O). This is the list the live engine trades.
- One fix: the membership data starts on 1-Jan-2021, so the first day's list is used for the 31-Dec-2020 rebalance. Without the fix, Jan-2021 is an artificial cash month: 2021 shows +55% with the fix and +63% without it.
- Check: the run reproduces the researcher's stored series exactly (max difference 0.0).

**Costs.** 0.25% per side, the verifier's realistic level, against the research's 0.20%.

**Alternatives, shown in section 7:**
- the verifier-corrected point-in-time top-150 universe. It reproduces the verifier's rows: 2021 +112.7%, 2022 -1.6%, 2023 +46.9%, 2024 +23.4%, 2025 +7.0%, 2026 +2.2%;
- the survivorship-free exchange panel (2022-02 onwards).

**Verifier caveats that carry over:**
- 2021-26 is in-sample for the momentum family.
- Over 2010-20 the edge over NIFTY TRI is plausible but not statistically established, and close to zero after tax.
- Drawdowns depend on the rebalance day and could reach ~50% in a crash.

### 2b. BANKNIFTY iron condor (the original rule)

**Rule.**
- Enter only when the nearest expiry is 2-8 days away and ATM implied vol minus 20-day realised vol is at least 5 vol points.
- Sell the 1-SD strangle and buy wings a further 0.5 SD out.
- Stop out when the loss reaches 2x the credit (checked at the close). Otherwise hold to expiry.

**Reproduction.** A replica of `vrp_backtest.simulate()` matched it trade by trade (`check_condor.out`): 109 trades, 82.6% win, +Rs1,75,824. For the portfolios, four realism changes were made (prereg):
- **Real lot sizes.** One lot of 25 was used for every date. The real lots were 25, then 15 (Jul-2023), then 30/35 (2025), then 30 (2026).
- **Official settlement price.** Expiries were settled on a put-call-parity reconstructed close for 2021-23. The fix from the earlier clean check settles them at the official final settlement price.
- **Traded legs only.** Each entry leg must have traded that day. This removes the documented 2024-05-29 wing priced at Rs0.10 with zero volume.
- **Exercise STT** on long legs that finish in the money.

Sizing: the risk target is 7.5% of the margin capital (Rs15k on Rs2L), capped by margin.

| Condor P&L by exit year (Rs) | 2021 | 2022 | 2023 | 2024 | 2025 | 2026 | all | trades | win |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| C0 original simulate (lot 25, panel settle, Rs15k, no margin) | +36,965 | +63,121 | +17,989 | +36,357 | +8,952 | +12,440 | +1,75,824 | 109 | 82.6% |
| + FSP settle, traded-leg screen, exercise STT (lot 25) | +33,715 | +60,152 | +11,967 | +32,896 | +8,952 | +12,440 | +1,60,122 | 109 | 81.7% |
| + real lot sizes (Rs15k target, no margin cap) | +33,715 | +60,152 | +10,625 | +25,863 | +10,133 | +15,042 | +1,55,530 | 109 | 81.7% |
| P2 portfolio (real lots, conservative margin cap on Rs2L) | +37,266 | +60,555 | +11,241 | +31,214 | +10,133 | +15,042 | +1,65,451 | 109 | 81.7% |
| P2 portfolio, light margin | +37,266 | +60,555 | +11,241 | +31,214 | +10,133 | +15,042 | +1,65,451 | 109 | 81.7% |
| C0 at 2% slippage | +17,155 | +55,395 | +16,235 | +28,703 | +8,575 | +12,027 | +1,38,090 | 109 | 81.7% |

The data fixes change 16 trades (net -15,702), all in 2021-24. The biggest changes: 2023-07-17 (-4,859, settlement price); 2022-07-18 (-4,328, settlement price); 2024-05-29 (-3,461, the zero-volume wing print). See `condor_fix_differences.csv`.

P2's sizing grows with its capital, so it can come out slightly ahead of the fixed Rs15k run.

### 2c. What the condor looks like now

| Period (P2, Rs2L) | condors | win | avg win | avg loss | worst | median peak margin | lots |
|---|---:|---:|---:|---:|---:|---:|---|
| Jan-2021..Jun-2023 (weekly expiries, lot 25) | 77 | 83% | 3,814 | -9,401 | -21,837 | 96,537 | 1-4 |
| Jul-2023..19-Nov-2024 (weekly expiries, lot 15) | 24 | 79% | 3,673 | -8,688 | -15,406 | 1,06,522 | 1-6 |
| 20-Nov-2024..Sep-2026 (monthly expiries only, expiry-day margin) | 8 | 75% | 4,205 | -3,990 | -7,925 | 1,57,305 | 1-3 |

In the monthly-only row, the Dec-2024 and Jan-2025 trades still used contracts on the old lot of 15. Every trade since May-2025 has been a single lot of 30-35 units.

**Context, not used as a component.** A separate round-3 study (`round3/banknifty_monthly_condor`, not verified) ran this live rule on monthly expiries only for the whole of 2021-26. It found the rule lost money in 2021 and 2023, made about +2.3% a year overall, and that entering one day late hurts badly. The earlier clean check found the same timing sensitivity. Expect the condor's future to look like its 2025-26 rows, not its 2021-22 rows.

## 3. Cash, margin and collateral -- how the Rs2L is split

- **No pledging.** The same rupee is never both a stock holding and option margin. Condor margin is cash held in the trading account. Stocks are bought with separate cash.
- **Idle cash earns 0%** in every base number. Section 7 (S5) shows what a liquid fund at ~6% would add.
- **Margin model, conservative base.** For each condor, the margin is the SPAN proxy plus exposure margin:
  - SPAN proxy = wider spread width x units, with the credit not netted;
  - exposure margin = 2% of notional on each of the two short legs;
  - from 20-Nov-2024, another 2% on each short leg on expiry day (SEBI's expiry-day ELM), because the rule holds to expiry.
- **Light model (sensitivity S2).** Width x units plus 2% of notional once, with no expiry-day add-on. Check your broker's margin calculator: if it shows the light number, use the S2 rows.

| Peak margin for ONE lot of the condor (conservative model) | range in P2's trades |
|---|---|
| lot 25 (2021 - mid-2023) | Rs42,448 - Rs62,616 (78 trades) |
| lot 15, before 20-Nov-2024 | Rs29,736 - Rs50,101 (23 trades) |
| lot 15, last old-lot monthly contracts (Dec-2024, Jan-2025), with the expiry-day add-on | Rs64,640 - Rs73,298 (2 trades) |
| lot 30/35 (May-2025 onwards), with the expiry-day add-on | Rs1,51,373 - Rs1,82,418 (6 trades) |
| one lot of 30/35 in signals skipped by P3/P5 (2025-26) | Rs1,44,509 - Rs1,82,418 |

**Consequence.** Since Nov-2024 a single BANKNIFTY condor needs most of a Rs2L account on expiry day.
- Rs1L of margin (P3) is not enough for even one lot under the conservative model. The P3 condor half sat idle after Jan-2025: 11 entry signals were skipped for margin in the base calendar runs (`condor_skipped_signals.csv`).
- P5 gets around this only in months when the momentum half is in cash.
- With the light margin model, P3 and P5 can trade one lot from their own Rs1L.

## 4. The five portfolios -- exact rules

| | Portfolio | Stocks | Option margin | Rule |
|---|---|---|---|---|
| P1 | Momentum only | Rs2L, 10 x ~Rs20k | none | live momentum rule; cash when NIFTY < 200-day average |
| P2 | Condor only | none | Rs2L cash | VRP condor, risk 7.5% of capital (Rs15k), capped by margin (1 lot since Nov-2024) |
| P3 | Half and half | Rs1L, 10 x ~Rs10k | Rs1L cash | as P1 and P2, each half on its own; condor risk Rs7.5k, capped by Rs1L margin |
| P4 | Momentum + condors with idle cash | Rs2L when NIFTY > 200-day average | the whole pot, only in months the momentum book is in cash | condor allowed only in a momentum-cash month, and only if it expires by that month's last trading day; risk 7.5% of the pot |
| P5 | Half and half + idle cash | Rs1L | Rs1L cash, plus the momentum half's cash in its cash months | as P3; in a momentum-cash month, condors that expire within the month may also use the momentum cash |

**Rebalancing.** Each calendar year starts at the target split. In the last-3-years run the split is restored every January (rebalancing cost ignored, under 0.1% a year).

**Practical point for P4/P5.** If a condor expires on the month-end rebalance day, the stock purchases may have to wait a day for the margin to be released. This is not modelled; it rarely matters.

## 5. Each calendar year on its own (Rs2,00,000 on 1 January)

### P1 -- Momentum only

| Year | Trades | Won | Win % | Momentum Rs | Condor Rs | Net Rs | Rs2L became | Positive months | Worst month | Max DD month-end / daily |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---|
| 2021 | 36 | 19 | 53% | +1,10,760 | 0 | +1,10,760 | 3,10,760 | 10 of 12 | -4.1% (2021-01) | -4.1% / -15.6% |
| 2022 | 37 | 18 | 49% | +365 | 0 | +365 | 2,00,365 | 3 of 12 | -5.4% (2022-04) | -11.3% / -15.9% |
| 2023 | 31 | 23 | 74% | +1,39,709 | 0 | +1,39,709 | 3,39,709 | 7 of 12 | -7.0% (2023-10) | -10.3% / -10.9% |
| 2024 | 36 | 20 | 56% | +77,464 | 0 | +77,464 | 2,77,464 | 10 of 12 | -4.0% (2024-10) | -5.6% / -16.4% |
| 2025 | 28 | 13 | 46% | +27,995 | 0 | +27,995 | 2,27,995 | 6 of 12 | -5.8% (2025-07) | -11.2% / -11.2% |
| 2026 (Jan-Sep) | 13 | 11 | 85% | -699 | 0 | -699 | 1,99,301 | 1 of 9 | -1.7% (2026-01) | -1.7% / -8.1% |

### P2 -- Condor only

| Year | Trades | Won | Win % | Momentum Rs | Condor Rs | Net Rs | Rs2L became | Positive months | Worst month | Max DD month-end / daily |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---|
| 2021 | 28 | 24 | 86% | 0 | +37,266 | +37,266 | 2,37,266 | 8 of 12 | -2.7% (2021-12) | -2.8% / -9.4% |
| 2022 | 41 | 33 | 80% | 0 | +60,555 | +60,555 | 2,60,555 | 9 of 12 | -6.6% (2022-07) | -8.0% / -11.6% |
| 2023 | 14 | 11 | 79% | 0 | +11,241 | +11,241 | 2,11,241 | 7 of 12 | -7.1% (2023-08) | -10.0% / -11.2% |
| 2024 | 19 | 15 | 79% | 0 | +31,214 | +31,214 | 2,31,214 | 8 of 12 | -3.3% (2024-12) | -3.7% / -4.4% |
| 2025 | 4 | 3 | 75% | 0 | +10,133 | +10,133 | 2,10,133 | 3 of 12 | -0.0% (2025-06) | -0.0% / -1.2% |
| 2026 (Jan-Sep) | 3 | 3 | 100% | 0 | +15,042 | +15,042 | 2,15,042 | 3 of 9 | 0.0% (2026-02) | 0.0% / -2.3% |

### P3 -- Half and half

| Year | Trades | Won | Win % | Momentum Rs | Condor Rs | Net Rs | Rs2L became | Positive months | Worst month | Max DD month-end / daily |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---|
| 2021 | 64 | 43 | 67% | +55,380 | +26,746 | +82,126 | 2,82,126 | 10 of 12 | -2.1% (2021-01) | -2.1% / -8.8% |
| 2022 | 78 | 51 | 65% | +183 | +29,422 | +29,605 | 2,29,605 | 9 of 12 | -7.0% (2022-07) | -7.0% / -10.6% |
| 2023 | 45 | 34 | 76% | +69,854 | +6,979 | +76,833 | 2,76,833 | 8 of 12 | -3.4% (2023-10) | -3.4% / -4.7% |
| 2024 | 55 | 35 | 64% | +38,732 | +15,255 | +53,987 | 2,53,987 | 9 of 12 | -1.7% (2024-10) | -2.3% / -7.7% |
| 2025 | 29 | 14 | 48% | +13,997 | +1,060 | +15,057 | 2,15,057 | 7 of 12 | -3.0% (2025-07) | -5.8% / -5.8% |
| 2026 (Jan-Sep) | 13 | 11 | 85% | -349 | 0 | -349 | 1,99,651 | 1 of 9 | -0.9% (2026-01) | -0.9% / -4.1% |

Condor entry signals skipped because one lot did not fit the margin: 11 (all from May-2025 on).

### P4 -- Momentum + condors with idle cash

| Year | Trades | Won | Win % | Momentum Rs | Condor Rs | Net Rs | Rs2L became | Positive months | Worst month | Max DD month-end / daily |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---|
| 2021 | 36 | 19 | 53% | +1,10,760 | 0 | +1,10,760 | 3,10,760 | 10 of 12 | -4.1% (2021-01) | -4.1% / -15.6% |
| 2022 | 51 | 29 | 57% | +1,077 | +11,745 | +12,822 | 2,12,822 | 6 of 12 | -7.2% (2022-07) | -7.2% / -15.9% |
| 2023 | 33 | 25 | 76% | +1,46,326 | +7,399 | +1,53,725 | 3,53,725 | 8 of 12 | -7.0% (2023-10) | -10.1% / -10.9% |
| 2024 | 36 | 20 | 56% | +77,464 | 0 | +77,464 | 2,77,464 | 10 of 12 | -4.0% (2024-10) | -5.6% / -16.4% |
| 2025 | 29 | 14 | 48% | +28,503 | +3,558 | +32,061 | 2,32,061 | 7 of 12 | -5.8% (2025-07) | -11.2% / -11.2% |
| 2026 (Jan-Sep) | 15 | 13 | 87% | -699 | +12,502 | +11,803 | 2,11,803 | 3 of 9 | -1.7% (2026-01) | -1.7% / -8.1% |

### P5 -- Half and half + idle cash

| Year | Trades | Won | Win % | Momentum Rs | Condor Rs | Net Rs | Rs2L became | Positive months | Worst month | Max DD month-end / daily |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---|
| 2021 | 64 | 43 | 67% | +55,380 | +26,746 | +82,126 | 2,82,126 | 10 of 12 | -2.1% (2021-01) | -2.1% / -8.8% |
| 2022 | 78 | 51 | 65% | +183 | +43,426 | +43,609 | 2,43,609 | 9 of 12 | -6.8% (2022-07) | -6.8% / -10.6% |
| 2023 | 45 | 34 | 76% | +69,854 | +10,867 | +80,721 | 2,80,721 | 8 of 12 | -3.4% (2023-10) | -3.4% / -4.7% |
| 2024 | 55 | 35 | 64% | +38,732 | +15,255 | +53,987 | 2,53,987 | 9 of 12 | -1.7% (2024-10) | -2.3% / -7.7% |
| 2025 | 29 | 14 | 48% | +13,997 | +3,558 | +17,555 | 2,17,555 | 7 of 12 | -3.0% (2025-07) | -5.8% / -5.8% |
| 2026 (Jan-Sep) | 15 | 13 | 87% | -349 | +12,502 | +12,153 | 2,12,153 | 3 of 9 | -0.9% (2026-01) | -0.9% / -4.1% |

Condor entry signals skipped because one lot did not fit the margin: 8 (all from May-2025 on).

## 6. Last 3 years month by month (Rs2,00,000 invested at the close of 31-Oct-2023)

**Columns:**
- **Trades closed (won):** stock round trips plus condors closed that month.
- **Stocks held (up):** momentum positions held during the month, and how many rose.
- **Running value:** the whole portfolio at month-end.

Condor P&L is booked in the month of exit; open condors are not marked at month-end.

### P1 -- Momentum only

**Summary:** Rs2L became 4,10,682 (28.0% a year).
- **Trades:** 81, of which 48 won (59.3%). Momentum 48/81, condor 0/0.
- **Months:** 19 of 35 positive (54%); 79% of the months in which something was held.
- **Risk:** worst month -5.8% (2025-07). Max drawdown -11.2% on month-end values, -16.4% on daily values.

| Month | Trades closed (won) | Stocks held (up) | Condors (won) | Momentum Rs | Condor Rs | Net Rs | Running value |
|---|---:|---:|---:|---:|---:|---:|---:|
| 2023-11 | 2 (2) | 10 (10) | 0 (0) | +37,273 | 0 | +37,273 | 2,37,273 |
| 2023-12 | 2 (2) | 10 (10) | 0 (0) | +23,315 | 0 | +23,315 | 2,60,588 |
| 2024-01 | 2 (1) | 10 (9) | 0 (0) | +20,292 | 0 | +20,292 | 2,80,879 |
| 2024-02 | 3 (2) | 10 (4) | 0 (0) | +1,978 | 0 | +1,978 | 2,82,857 |
| 2024-03 | 2 (0) | 10 (6) | 0 (0) | +3,817 | 0 | +3,817 | 2,86,674 |
| 2024-04 | 3 (2) | 10 (7) | 0 (0) | +24,617 | 0 | +24,617 | 3,11,291 |
| 2024-05 | 2 (1) | 10 (6) | 0 (0) | +10,784 | 0 | +10,784 | 3,22,075 |
| 2024-06 | 2 (1) | 10 (6) | 0 (0) | +14,912 | 0 | +14,912 | 3,36,987 |
| 2024-07 | 1 (0) | 10 (8) | 0 (0) | +19,226 | 0 | +19,226 | 3,56,212 |
| 2024-08 | 1 (1) | 10 (5) | 0 (0) | +15,670 | 0 | +15,670 | 3,71,882 |
| 2024-09 | 3 (2) | 10 (5) | 0 (0) | -6,119 | 0 | -6,119 | 3,65,763 |
| 2024-10 | 2 (1) | 10 (3) | 0 (0) | -14,696 | 0 | -14,696 | 3,51,067 |
| 2024-11 | 5 (2) | 10 (6) | 0 (0) | +6,742 | 0 | +6,742 | 3,57,809 |
| 2024-12 | 10 (7) | 10 (5) | 0 (0) | +3,710 | 0 | +3,710 | 3,61,519 |
| 2025-01 | 0 (0) | 0 (0) | 0 (0) | -903 | 0 | -903 | 3,60,616 |
| 2025-02 | 0 (0) | 0 (0) | 0 (0) | 0 | 0 | 0 | 3,60,616 |
| 2025-03 | 0 (0) | 0 (0) | 0 (0) | 0 | 0 | 0 | 3,60,616 |
| 2025-04 | 0 (0) | 0 (0) | 0 (0) | 0 | 0 | 0 | 3,60,616 |
| 2025-05 | 3 (1) | 10 (7) | 0 (0) | +12,391 | 0 | +12,391 | 3,73,007 |
| 2025-06 | 5 (3) | 10 (9) | 0 (0) | +26,741 | 0 | +26,741 | 3,99,748 |
| 2025-07 | 5 (2) | 10 (3) | 0 (0) | -23,005 | 0 | -23,005 | 3,76,743 |
| 2025-08 | 3 (0) | 10 (3) | 0 (0) | -21,617 | 0 | -21,617 | 3,55,126 |
| 2025-09 | 4 (1) | 10 (4) | 0 (0) | +4,965 | 0 | +4,965 | 3,60,092 |
| 2025-10 | 3 (2) | 10 (8) | 0 (0) | +25,962 | 0 | +25,962 | 3,86,054 |
| 2025-11 | 3 (3) | 10 (8) | 0 (0) | +23,333 | 0 | +23,333 | 4,09,387 |
| 2025-12 | 2 (1) | 10 (7) | 0 (0) | +2,735 | 0 | +2,735 | 4,12,122 |
| 2026-01 | 3 (3) | 10 (4) | 0 (0) | -7,041 | 0 | -7,041 | 4,05,081 |
| 2026-02 | 10 (8) | 10 (6) | 0 (0) | +6,630 | 0 | +6,630 | 4,11,711 |
| 2026-03 | 0 (0) | 0 (0) | 0 (0) | -1,029 | 0 | -1,029 | 4,10,682 |
| 2026-04 | 0 (0) | 0 (0) | 0 (0) | 0 | 0 | 0 | 4,10,682 |
| 2026-05 | 0 (0) | 0 (0) | 0 (0) | 0 | 0 | 0 | 4,10,682 |
| 2026-06 | 0 (0) | 0 (0) | 0 (0) | 0 | 0 | 0 | 4,10,682 |
| 2026-07 | 0 (0) | 0 (0) | 0 (0) | 0 | 0 | 0 | 4,10,682 |
| 2026-08 | 0 (0) | 0 (0) | 0 (0) | 0 | 0 | 0 | 4,10,682 |
| 2026-09 | 0 (0) | 0 (0) | 0 (0) | 0 | 0 | 0 | 4,10,682 |

### P2 -- Condor only

**Summary:** Rs2L became 2,56,389 (8.9% a year).
- **Trades:** 26, of which 21 won (80.8%). Momentum 0/0, condor 21/26.
- **Months:** 14 of 35 positive (40%); 74% of the months in which something was held.
- **Risk:** worst month -3.3% (2024-12). Max drawdown -3.7% on month-end values, -4.4% on daily values.

| Month | Trades closed (won) | Stocks held (up) | Condors (won) | Momentum Rs | Condor Rs | Net Rs | Running value |
|---|---:|---:|---:|---:|---:|---:|---:|
| 2023-11 | 0 (0) | 0 (0) | 0 (0) | 0 | 0 | 0 | 2,00,000 |
| 2023-12 | 0 (0) | 0 (0) | 0 (0) | 0 | 0 | 0 | 2,00,000 |
| 2024-01 | 1 (1) | 0 (0) | 1 (1) | 0 | +3,787 | +3,787 | 2,03,787 |
| 2024-02 | 3 (3) | 0 (0) | 3 (3) | 0 | +12,374 | +12,374 | 2,16,161 |
| 2024-03 | 3 (2) | 0 (0) | 3 (2) | 0 | -1,049 | -1,049 | 2,15,112 |
| 2024-04 | 2 (2) | 0 (0) | 2 (2) | 0 | +7,031 | +7,031 | 2,22,143 |
| 2024-05 | 1 (1) | 0 (0) | 1 (1) | 0 | +3,180 | +3,180 | 2,25,323 |
| 2024-06 | 1 (1) | 0 (0) | 1 (1) | 0 | +3,371 | +3,371 | 2,28,694 |
| 2024-07 | 2 (2) | 0 (0) | 2 (2) | 0 | +8,700 | +8,700 | 2,37,394 |
| 2024-08 | 2 (1) | 0 (0) | 2 (1) | 0 | -5,409 | -5,409 | 2,31,985 |
| 2024-09 | 1 (1) | 0 (0) | 1 (1) | 0 | +3,645 | +3,645 | 2,35,630 |
| 2024-10 | 1 (1) | 0 (0) | 1 (1) | 0 | +4,389 | +4,389 | 2,40,019 |
| 2024-11 | 1 (0) | 0 (0) | 1 (0) | 0 | -880 | -880 | 2,39,139 |
| 2024-12 | 1 (0) | 0 (0) | 1 (0) | 0 | -7,925 | -7,925 | 2,31,214 |
| 2025-01 | 1 (1) | 0 (0) | 1 (1) | 0 | +3,558 | +3,558 | 2,34,772 |
| 2025-02 | 0 (0) | 0 (0) | 0 (0) | 0 | 0 | 0 | 2,34,772 |
| 2025-03 | 0 (0) | 0 (0) | 0 (0) | 0 | 0 | 0 | 2,34,772 |
| 2025-04 | 0 (0) | 0 (0) | 0 (0) | 0 | 0 | 0 | 2,34,772 |
| 2025-05 | 1 (1) | 0 (0) | 1 (1) | 0 | +3,404 | +3,404 | 2,38,176 |
| 2025-06 | 1 (0) | 0 (0) | 1 (0) | 0 | -54 | -54 | 2,38,122 |
| 2025-07 | 0 (0) | 0 (0) | 0 (0) | 0 | 0 | 0 | 2,38,122 |
| 2025-08 | 0 (0) | 0 (0) | 0 (0) | 0 | 0 | 0 | 2,38,122 |
| 2025-09 | 0 (0) | 0 (0) | 0 (0) | 0 | 0 | 0 | 2,38,122 |
| 2025-10 | 0 (0) | 0 (0) | 0 (0) | 0 | 0 | 0 | 2,38,122 |
| 2025-11 | 1 (1) | 0 (0) | 1 (1) | 0 | +3,225 | +3,225 | 2,41,347 |
| 2025-12 | 0 (0) | 0 (0) | 0 (0) | 0 | 0 | 0 | 2,41,347 |
| 2026-01 | 1 (1) | 0 (0) | 1 (1) | 0 | +2,540 | +2,540 | 2,43,887 |
| 2026-02 | 0 (0) | 0 (0) | 0 (0) | 0 | 0 | 0 | 2,43,887 |
| 2026-03 | 1 (1) | 0 (0) | 1 (1) | 0 | +6,992 | +6,992 | 2,50,879 |
| 2026-04 | 0 (0) | 0 (0) | 0 (0) | 0 | 0 | 0 | 2,50,879 |
| 2026-05 | 1 (1) | 0 (0) | 1 (1) | 0 | +5,510 | +5,510 | 2,56,389 |
| 2026-06 | 0 (0) | 0 (0) | 0 (0) | 0 | 0 | 0 | 2,56,389 |
| 2026-07 | 0 (0) | 0 (0) | 0 (0) | 0 | 0 | 0 | 2,56,389 |
| 2026-08 | 0 (0) | 0 (0) | 0 (0) | 0 | 0 | 0 | 2,56,389 |
| 2026-09 | 0 (0) | 0 (0) | 0 (0) | 0 | 0 | 0 | 2,56,389 |

### P3 -- Half and half

**Summary:** Rs2L became 3,15,940 (17.0% a year).
- **Trades:** 103, of which 65 won (63.1%). Momentum 48/81, condor 17/22.
- **Months:** 20 of 35 positive (57%); 77% of the months in which something was held.
- **Risk:** worst month -3.1% (2025-07). Max drawdown -6.0% on month-end values, -7.8% on daily values.

| Month | Trades closed (won) | Stocks held (up) | Condors (won) | Momentum Rs | Condor Rs | Net Rs | Running value |
|---|---:|---:|---:|---:|---:|---:|---:|
| 2023-11 | 2 (2) | 10 (10) | 0 (0) | +18,636 | 0 | +18,636 | 2,18,636 |
| 2023-12 | 2 (2) | 10 (10) | 0 (0) | +11,658 | 0 | +11,658 | 2,30,294 |
| 2024-01 | 3 (2) | 10 (9) | 1 (1) | +8,966 | +2,462 | +11,428 | 2,41,722 |
| 2024-02 | 6 (5) | 10 (4) | 3 (3) | +874 | +7,248 | +8,122 | 2,49,844 |
| 2024-03 | 5 (2) | 10 (6) | 3 (2) | +1,686 | -211 | +1,475 | 2,51,320 |
| 2024-04 | 5 (4) | 10 (7) | 2 (2) | +10,878 | +4,819 | +15,697 | 2,67,016 |
| 2024-05 | 3 (2) | 10 (6) | 1 (1) | +4,765 | +2,057 | +6,822 | 2,73,838 |
| 2024-06 | 3 (2) | 10 (6) | 1 (1) | +6,589 | +3,371 | +9,960 | 2,83,799 |
| 2024-07 | 3 (2) | 10 (8) | 2 (2) | +8,495 | +4,161 | +12,656 | 2,96,455 |
| 2024-08 | 3 (2) | 10 (5) | 2 (1) | +6,924 | -2,893 | +4,031 | 3,00,486 |
| 2024-09 | 4 (3) | 10 (5) | 1 (1) | -2,704 | +2,111 | -593 | 2,99,893 |
| 2024-10 | 3 (2) | 10 (3) | 1 (1) | -6,494 | +2,863 | -3,631 | 2,96,262 |
| 2024-11 | 6 (2) | 10 (6) | 1 (0) | +2,979 | -649 | +2,330 | 2,98,592 |
| 2024-12 | 11 (7) | 10 (5) | 1 (0) | +1,639 | -4,057 | -2,418 | 2,96,175 |
| 2025-01 | 1 (1) | 0 (0) | 1 (1) | -370 | +2,309 | +1,939 | 2,98,114 |
| 2025-02 | 0 (0) | 0 (0) | 0 (0) | 0 | 0 | 0 | 2,98,114 |
| 2025-03 | 0 (0) | 0 (0) | 0 (0) | 0 | 0 | 0 | 2,98,114 |
| 2025-04 | 0 (0) | 0 (0) | 0 (0) | 0 | 0 | 0 | 2,98,114 |
| 2025-05 | 3 (1) | 10 (7) | 0 (0) | +5,076 | 0 | +5,076 | 3,03,190 |
| 2025-06 | 6 (3) | 10 (9) | 1 (0) | +10,954 | -7,278 | +3,676 | 3,06,865 |
| 2025-07 | 5 (2) | 10 (3) | 0 (0) | -9,423 | 0 | -9,423 | 2,97,442 |
| 2025-08 | 3 (0) | 10 (3) | 0 (0) | -8,855 | 0 | -8,855 | 2,88,587 |
| 2025-09 | 4 (1) | 10 (4) | 0 (0) | +2,034 | 0 | +2,034 | 2,90,621 |
| 2025-10 | 3 (2) | 10 (8) | 0 (0) | +10,635 | 0 | +10,635 | 3,01,256 |
| 2025-11 | 3 (3) | 10 (8) | 0 (0) | +9,558 | 0 | +9,558 | 3,10,814 |
| 2025-12 | 2 (1) | 10 (7) | 0 (0) | +1,120 | 0 | +1,120 | 3,11,934 |
| 2026-01 | 3 (3) | 10 (4) | 0 (0) | -2,665 | 0 | -2,665 | 3,09,269 |
| 2026-02 | 10 (8) | 10 (6) | 0 (0) | +2,509 | 0 | +2,509 | 3,11,778 |
| 2026-03 | 0 (0) | 0 (0) | 0 (0) | -389 | 0 | -389 | 3,11,389 |
| 2026-04 | 0 (0) | 0 (0) | 0 (0) | 0 | 0 | 0 | 3,11,389 |
| 2026-05 | 1 (1) | 0 (0) | 1 (1) | 0 | +4,551 | +4,551 | 3,15,940 |
| 2026-06 | 0 (0) | 0 (0) | 0 (0) | 0 | 0 | 0 | 3,15,940 |
| 2026-07 | 0 (0) | 0 (0) | 0 (0) | 0 | 0 | 0 | 3,15,940 |
| 2026-08 | 0 (0) | 0 (0) | 0 (0) | 0 | 0 | 0 | 3,15,940 |
| 2026-09 | 0 (0) | 0 (0) | 0 (0) | 0 | 0 | 0 | 3,15,940 |

### P4 -- Momentum + condors with idle cash

**Summary:** Rs2L became 4,30,081 (30.0% a year).
- **Trades:** 84, of which 51 won (60.7%). Momentum 48/81, condor 3/3.
- **Months:** 22 of 35 positive (63%); 81% of the months in which something was held.
- **Risk:** worst month -5.8% (2025-07). Max drawdown -11.2% on month-end values, -16.4% on daily values.

| Month | Trades closed (won) | Stocks held (up) | Condors (won) | Momentum Rs | Condor Rs | Net Rs | Running value |
|---|---:|---:|---:|---:|---:|---:|---:|
| 2023-11 | 2 (2) | 10 (10) | 0 (0) | +37,273 | 0 | +37,273 | 2,37,273 |
| 2023-12 | 2 (2) | 10 (10) | 0 (0) | +23,315 | 0 | +23,315 | 2,60,588 |
| 2024-01 | 2 (1) | 10 (9) | 0 (0) | +20,292 | 0 | +20,292 | 2,80,879 |
| 2024-02 | 3 (2) | 10 (4) | 0 (0) | +1,978 | 0 | +1,978 | 2,82,857 |
| 2024-03 | 2 (0) | 10 (6) | 0 (0) | +3,817 | 0 | +3,817 | 2,86,674 |
| 2024-04 | 3 (2) | 10 (7) | 0 (0) | +24,617 | 0 | +24,617 | 3,11,291 |
| 2024-05 | 2 (1) | 10 (6) | 0 (0) | +10,784 | 0 | +10,784 | 3,22,075 |
| 2024-06 | 2 (1) | 10 (6) | 0 (0) | +14,912 | 0 | +14,912 | 3,36,987 |
| 2024-07 | 1 (0) | 10 (8) | 0 (0) | +19,226 | 0 | +19,226 | 3,56,212 |
| 2024-08 | 1 (1) | 10 (5) | 0 (0) | +15,670 | 0 | +15,670 | 3,71,882 |
| 2024-09 | 3 (2) | 10 (5) | 0 (0) | -6,119 | 0 | -6,119 | 3,65,763 |
| 2024-10 | 2 (1) | 10 (3) | 0 (0) | -14,696 | 0 | -14,696 | 3,51,067 |
| 2024-11 | 5 (2) | 10 (6) | 0 (0) | +6,742 | 0 | +6,742 | 3,57,809 |
| 2024-12 | 10 (7) | 10 (5) | 0 (0) | +3,710 | 0 | +3,710 | 3,61,519 |
| 2025-01 | 1 (1) | 0 (0) | 1 (1) | -903 | +6,056 | +5,153 | 3,66,672 |
| 2025-02 | 0 (0) | 0 (0) | 0 (0) | 0 | 0 | 0 | 3,66,672 |
| 2025-03 | 0 (0) | 0 (0) | 0 (0) | 0 | 0 | 0 | 3,66,672 |
| 2025-04 | 0 (0) | 0 (0) | 0 (0) | 0 | 0 | 0 | 3,66,672 |
| 2025-05 | 3 (1) | 10 (7) | 0 (0) | +12,599 | 0 | +12,599 | 3,79,271 |
| 2025-06 | 5 (3) | 10 (9) | 0 (0) | +27,190 | 0 | +27,190 | 4,06,461 |
| 2025-07 | 5 (2) | 10 (3) | 0 (0) | -23,391 | 0 | -23,391 | 3,83,070 |
| 2025-08 | 3 (0) | 10 (3) | 0 (0) | -21,980 | 0 | -21,980 | 3,61,090 |
| 2025-09 | 4 (1) | 10 (4) | 0 (0) | +5,049 | 0 | +5,049 | 3,66,139 |
| 2025-10 | 3 (2) | 10 (8) | 0 (0) | +26,398 | 0 | +26,398 | 3,92,537 |
| 2025-11 | 3 (3) | 10 (8) | 0 (0) | +23,725 | 0 | +23,725 | 4,16,262 |
| 2025-12 | 2 (1) | 10 (7) | 0 (0) | +2,781 | 0 | +2,781 | 4,19,043 |
| 2026-01 | 3 (3) | 10 (4) | 0 (0) | -7,160 | 0 | -7,160 | 4,11,883 |
| 2026-02 | 10 (8) | 10 (6) | 0 (0) | +6,741 | 0 | +6,741 | 4,18,625 |
| 2026-03 | 1 (1) | 0 (0) | 1 (1) | -1,046 | +6,992 | +5,946 | 4,24,571 |
| 2026-04 | 0 (0) | 0 (0) | 0 (0) | 0 | 0 | 0 | 4,24,571 |
| 2026-05 | 1 (1) | 0 (0) | 1 (1) | 0 | +5,510 | +5,510 | 4,30,081 |
| 2026-06 | 0 (0) | 0 (0) | 0 (0) | 0 | 0 | 0 | 4,30,081 |
| 2026-07 | 0 (0) | 0 (0) | 0 (0) | 0 | 0 | 0 | 4,30,081 |
| 2026-08 | 0 (0) | 0 (0) | 0 (0) | 0 | 0 | 0 | 4,30,081 |
| 2026-09 | 0 (0) | 0 (0) | 0 (0) | 0 | 0 | 0 | 4,30,081 |

### P5 -- Half and half + idle cash

**Summary:** Rs2L became 3,39,534 (19.9% a year).
- **Trades:** 106, of which 68 won (64.2%). Momentum 48/81, condor 20/25.
- **Months:** 21 of 35 positive (60%); 78% of the months in which something was held.
- **Risk:** worst month -2.9% (2025-07). Max drawdown -5.7% on month-end values, -7.8% on daily values.

| Month | Trades closed (won) | Stocks held (up) | Condors (won) | Momentum Rs | Condor Rs | Net Rs | Running value |
|---|---:|---:|---:|---:|---:|---:|---:|
| 2023-11 | 2 (2) | 10 (10) | 0 (0) | +18,636 | 0 | +18,636 | 2,18,636 |
| 2023-12 | 2 (2) | 10 (10) | 0 (0) | +11,658 | 0 | +11,658 | 2,30,294 |
| 2024-01 | 3 (2) | 10 (9) | 1 (1) | +8,966 | +2,462 | +11,428 | 2,41,722 |
| 2024-02 | 6 (5) | 10 (4) | 3 (3) | +874 | +7,248 | +8,122 | 2,49,844 |
| 2024-03 | 5 (2) | 10 (6) | 3 (2) | +1,686 | -211 | +1,475 | 2,51,320 |
| 2024-04 | 5 (4) | 10 (7) | 2 (2) | +10,878 | +4,819 | +15,697 | 2,67,016 |
| 2024-05 | 3 (2) | 10 (6) | 1 (1) | +4,765 | +2,057 | +6,822 | 2,73,838 |
| 2024-06 | 3 (2) | 10 (6) | 1 (1) | +6,589 | +3,371 | +9,960 | 2,83,799 |
| 2024-07 | 3 (2) | 10 (8) | 2 (2) | +8,495 | +4,161 | +12,656 | 2,96,455 |
| 2024-08 | 3 (2) | 10 (5) | 2 (1) | +6,924 | -2,893 | +4,031 | 3,00,486 |
| 2024-09 | 4 (3) | 10 (5) | 1 (1) | -2,704 | +2,111 | -593 | 2,99,893 |
| 2024-10 | 3 (2) | 10 (3) | 1 (1) | -6,494 | +2,863 | -3,631 | 2,96,262 |
| 2024-11 | 6 (2) | 10 (6) | 1 (0) | +2,979 | -649 | +2,330 | 2,98,592 |
| 2024-12 | 11 (7) | 10 (5) | 1 (0) | +1,639 | -4,057 | -2,418 | 2,96,175 |
| 2025-01 | 1 (1) | 0 (0) | 1 (1) | -370 | +4,807 | +4,437 | 3,00,612 |
| 2025-02 | 0 (0) | 0 (0) | 0 (0) | 0 | 0 | 0 | 3,00,612 |
| 2025-03 | 0 (0) | 0 (0) | 0 (0) | 0 | 0 | 0 | 3,00,612 |
| 2025-04 | 0 (0) | 0 (0) | 0 (0) | 0 | 0 | 0 | 3,00,612 |
| 2025-05 | 4 (2) | 10 (7) | 1 (1) | +5,076 | +3,404 | +8,480 | 3,09,092 |
| 2025-06 | 6 (3) | 10 (9) | 1 (0) | +10,954 | -54 | +10,900 | 3,19,991 |
| 2025-07 | 5 (2) | 10 (3) | 0 (0) | -9,423 | 0 | -9,423 | 3,10,568 |
| 2025-08 | 3 (0) | 10 (3) | 0 (0) | -8,855 | 0 | -8,855 | 3,01,713 |
| 2025-09 | 4 (1) | 10 (4) | 0 (0) | +2,034 | 0 | +2,034 | 3,03,747 |
| 2025-10 | 3 (2) | 10 (8) | 0 (0) | +10,635 | 0 | +10,635 | 3,14,382 |
| 2025-11 | 3 (3) | 10 (8) | 0 (0) | +9,558 | 0 | +9,558 | 3,23,940 |
| 2025-12 | 2 (1) | 10 (7) | 0 (0) | +1,120 | 0 | +1,120 | 3,25,060 |
| 2026-01 | 4 (4) | 10 (4) | 1 (1) | -2,777 | +2,540 | -237 | 3,24,823 |
| 2026-02 | 10 (8) | 10 (6) | 0 (0) | +2,615 | 0 | +2,615 | 3,27,438 |
| 2026-03 | 1 (1) | 0 (0) | 1 (1) | -406 | +6,992 | +6,586 | 3,34,024 |
| 2026-04 | 0 (0) | 0 (0) | 0 (0) | 0 | 0 | 0 | 3,34,024 |
| 2026-05 | 1 (1) | 0 (0) | 1 (1) | 0 | +5,510 | +5,510 | 3,39,534 |
| 2026-06 | 0 (0) | 0 (0) | 0 (0) | 0 | 0 | 0 | 3,39,534 |
| 2026-07 | 0 (0) | 0 (0) | 0 (0) | 0 | 0 | 0 | 3,39,534 |
| 2026-08 | 0 (0) | 0 (0) | 0 (0) | 0 | 0 | 0 | 3,39,534 |
| 2026-09 | 0 (0) | 0 (0) | 0 (0) | 0 | 0 | 0 | 3,39,534 |

## 7. Sensitivities -- every configuration that was run

33 portfolio configurations were run, all pre-registered. Nothing was selected from this table. The momentum 'panel' series starts in Feb-2022, so its 2021-22 values are not comparable and are marked n/a.

| Config | P | 2021 | 2022 | 2023 | 2024 | 2025 | 2026 | 3-yr end | 3-yr CAGR | Win 2021-26 | Win 2025-26 | R1 | R2 | R3 |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---|---|
| BASE | P1 | 3,10,760 | 2,00,365 | 3,39,709 | 2,77,464 | 2,27,995 | 1,99,301 | 4,10,682 | 28.0% | 57.5% | 58.5% | NO | yes | NO |
| BASE | P2 | 2,37,266 | 2,60,555 | 2,11,241 | 2,31,214 | 2,10,133 | 2,15,042 | 2,56,389 | 8.9% | 81.7% | 85.7% | yes | yes | yes |
| BASE | P3 | 2,82,126 | 2,29,605 | 2,76,833 | 2,53,987 | 2,15,057 | 1,99,651 | 3,15,940 | 17.0% | 66.2% | 59.5% | NO | yes | yes |
| BASE | P4 | 3,10,760 | 2,12,822 | 3,53,725 | 2,77,464 | 2,32,061 | 2,11,803 | 4,30,081 | 30.0% | 60.0% | 61.4% | yes | yes | NO |
| BASE | P5 | 2,82,126 | 2,43,609 | 2,80,721 | 2,53,987 | 2,17,555 | 2,12,153 | 3,39,534 | 19.9% | 66.4% | 61.4% | yes | yes | yes |
| S2 light margin | P2 | 2,37,266 | 2,60,555 | 2,11,241 | 2,31,214 | 2,10,133 | 2,15,042 | 2,57,638 | 9.1% | 81.7% | 85.7% | yes | yes | yes |
| S2 light margin | P3 | 2,82,126 | 2,29,605 | 2,76,833 | 2,53,987 | 2,22,881 | 2,14,693 | 3,40,260 | 20.0% | 66.6% | 62.5% | yes | yes | yes |
| S2 light margin | P4 | 3,10,760 | 2,12,822 | 3,53,725 | 2,77,464 | 2,32,061 | 2,11,803 | 4,31,503 | 30.2% | 60.0% | 61.4% | yes | yes | NO |
| S2 light margin | P5 | 2,82,126 | 2,43,609 | 2,80,721 | 2,53,987 | 2,24,130 | 2,14,693 | 3,44,000 | 20.4% | 66.6% | 62.5% | yes | yes | yes |
| S1 momentum universe pit150 | P1 | 4,25,355 | 1,96,829 | 2,93,732 | 2,46,779 | 2,13,952 | 2,04,426 | 3,32,123 | 19.0% | 48.7% | 45.7% | NO | yes | NO |
| S1 momentum universe panel | P1 | n/a | n/a | 3,09,074 | 2,59,748 | 2,48,173 | 1,95,360 | 4,12,603 | 28.2% | n/a | n/a | n/a | yes | n/a |
| S3 momentum cost 0.20% | P1 | 3,12,062 | 2,01,117 | 3,40,836 | 2,78,274 | 2,28,834 | 1,99,506 | 4,14,041 | 28.3% | 57.5% | 58.5% | NO | yes | NO |
| S1 momentum universe pit150 | P3 | 3,39,423 | 2,27,837 | 2,53,845 | 2,38,645 | 2,08,036 | 2,02,213 | 2,82,511 | 12.6% | 60.1% | 46.8% | yes | yes | NO |
| S1 momentum universe panel | P3 | n/a | n/a | 2,61,516 | 2,45,129 | 2,25,147 | 1,97,680 | 3,17,306 | 17.1% | n/a | n/a | n/a | yes | n/a |
| S3 momentum cost 0.20% | P3 | 2,82,777 | 2,29,980 | 2,77,397 | 2,54,392 | 2,15,477 | 1,99,753 | 3,17,308 | 17.1% | 66.2% | 59.5% | NO | yes | yes |
| S1 momentum universe pit150 | P4 | 4,25,355 | 2,09,285 | 3,00,245 | 2,46,779 | 2,17,768 | 2,16,928 | 3,49,894 | 21.1% | 51.9% | 49.0% | yes | yes | NO |
| S1 momentum universe panel | P4 | n/a | n/a | 3,21,887 | 2,59,748 | 2,52,597 | 2,07,862 | 4,32,460 | 30.3% | n/a | n/a | n/a | yes | n/a |
| S3 momentum cost 0.20% | P4 | 3,12,062 | 2,13,609 | 3,54,882 | 2,78,274 | 2,32,913 | 2,12,008 | 4,33,469 | 30.4% | 60.0% | 61.4% | yes | yes | NO |
| S1 momentum universe pit150 | P5 | 3,39,423 | 2,41,841 | 2,57,733 | 2,38,645 | 2,10,534 | 2,14,715 | 2,96,438 | 14.4% | 60.4% | 49.0% | yes | yes | NO |
| S1 momentum universe panel | P5 | n/a | n/a | 2,65,404 | 2,45,129 | 2,27,645 | 2,10,182 | 3,30,266 | 18.8% | n/a | n/a | n/a | yes | n/a |
| S3 momentum cost 0.20% | P5 | 2,82,777 | 2,43,984 | 2,81,285 | 2,54,392 | 2,17,975 | 2,12,255 | 3,40,909 | 20.1% | 66.4% | 61.4% | yes | yes | yes |
| S4 integer shares (Rs20k slots) | P1 | 3,10,760 | 2,01,988 | 3,39,708 | 2,77,464 | 2,32,479 | 1,99,554 | 4,19,291 | 28.9% | 58.7% | 61.0% | NO | yes | NO |
| S4 integer shares (Rs10k slots) | P3 | 2,83,005 | 2,30,416 | 2,76,833 | 2,41,269 | 2,20,777 | 1,97,262 | 3,04,702 | 15.5% | 66.7% | 61.9% | NO | yes | yes |
| S4 integer shares (Rs10k slots) | P5 | 2,83,005 | 2,44,420 | 2,80,721 | 2,41,269 | 2,23,275 | 2,09,764 | 3,23,063 | 17.9% | 66.9% | 63.6% | yes | yes | yes |
| S5 idle cash earns 6% | P1 | 3,10,760 | 2,04,093 | 3,41,582 | 2,77,464 | 2,32,181 | 2,06,385 | 4,33,087 | 30.3% | 57.5% | 58.5% | yes | yes | NO |
| S5 idle cash earns 6% | P2 | 2,51,040 | 2,74,250 | 2,24,227 | 2,45,055 | 2,22,805 | 2,24,651 | 3,00,896 | 15.0% | 81.7% | 85.7% | yes | yes | yes |
| S5 idle cash earns 6% | P3 | 2,89,376 | 2,38,567 | 2,84,362 | 2,60,936 | 2,23,378 | 2,07,783 | 3,52,075 | 21.4% | 66.2% | 59.5% | yes | yes | yes |
| S5 idle cash earns 6% | P4 | 3,10,760 | 2,17,159 | 3,57,205 | 2,77,464 | 2,36,719 | 2,19,210 | 4,53,929 | 32.4% | 60.0% | 61.4% | yes | yes | NO |
| S5 idle cash earns 6% | P5 | 2,89,376 | 2,53,032 | 2,88,428 | 2,60,936 | 2,26,017 | 2,20,609 | 3,77,038 | 24.3% | 66.4% | 61.4% | yes | yes | yes |
| S6 condor slippage 2% | P2 | 2,17,614 | 2,53,655 | 2,07,772 | 2,28,229 | 2,09,699 | 2,14,545 | 2,52,473 | 8.3% | 80.7% | 85.7% | yes | yes | yes |
| S6 condor slippage 2% | P3 | 2,69,269 | 2,28,960 | 2,75,751 | 2,52,707 | 2,15,024 | 1,99,651 | 3,12,915 | 16.6% | 65.8% | 59.5% | NO | yes | yes |
| S6 condor slippage 2% | P4 | 3,10,760 | 2,10,734 | 3,53,249 | 2,77,464 | 2,31,945 | 2,11,394 | 4,29,480 | 30.0% | 60.0% | 61.4% | yes | yes | NO |
| S6 condor slippage 2% | P5 | 2,69,269 | 2,37,437 | 2,79,514 | 2,52,707 | 2,17,454 | 2,11,744 | 3,36,003 | 19.5% | 66.1% | 61.4% | yes | yes | yes |

**How to read the sensitivities:**
- **S1, verifier's PIT top-150 universe.** P5 still makes money every year, but its win rate falls below 65% (about 60%). The 3-year result drops to Rs2.96L. Momentum on this universe has deeper drawdowns: -21% month-end and -30% daily for P1 in the last 3 years.
- **S2, light margin.** Lets P3/P5 trade one condor lot from their own Rs1L. It adds Rs2,540 to Rs15,042 a year to P3/P5 in 2025-26 and changes nothing before.
- **S4, integer shares.** With Rs10k slots, names priced above Rs10k cannot be bought. P3/P5 lose Rs12,718 in 2024, and the 3-year result drops by Rs11,238 to Rs16,471. With Rs20k slots (P1) it makes no real difference.
- **S5, idle cash in a liquid fund at ~6%.** Adds Rs6,949 to Rs13,841 a full year to P2/P3/P5. For P2 that is Rs12,672 in 2025, against Rs10,133 from the condors.
  - Liquid funds count as cash-equivalent collateral, but brokers apply a ~10% haircut. Rs2L then covers about Rs1.8L of margin, which is borderline for one lot on expiry day.
  - Rates in 2021-22 were nearer 3.5-5%.
- **S6, condor slippage 2% per fill.** Costs P2 Rs2,985 to Rs19,652 a year in 2021-24 and Rs434 to Rs497 since. No conclusion changes.

## 8. Recommendation

**The rule fixed before the results:**
- R1: profit in every calendar year 2021-26;
- R2: average gain of at least Rs14k a year and a 3-year CAGR of at least 7%;
- R3: a trade win rate of at least 65%.

Rank: all three, then R1+R2, then R1+R3; ties broken by 3-year value. Passing all three: P2, P5. **Pick: P5.**

**P5 -- Half and half + idle cash: what to run**
- **Momentum half.** Put Rs1L into the live momentum rule: 10 F&O stocks of about Rs10k each, rebalanced at the month-end close, all cash when NIFTY is below its 200-day average.
- **Condor half.** Keep Rs1L as cash in the F&O account. Run the VRP-gated BANKNIFTY condor only when one lot's peak margin, including the expiry-day add-on, fits.
- **Momentum-cash months.** When the momentum half is in cash, its cash may also serve as condor margin, but only for a condor that expires by that month's last trading day.
- **Expect:** about 66% winning trades over a mixed regime, falling to about 61% while BANKNIFTY has only monthly expiries. Expect 67% or fewer positive months.
- **Long-run profit, a judgement:** probably high single digits to low teens per cent a year before tax, if momentum delivers its long-run 12-19% on half the money and the condor half earns 5-7%. Not the 2021-24 figures.

**What it cannot promise:**
- **Profit every month.** 40% of the last 35 months were flat or negative.
- **About 70% winning trades now.** It was 61% in 2025-26.
- **Profit every year.** 2026 was saved by two condor trades. The long momentum history has losing years such as 2011 (-9%) and 2018 (-19%), and on half the capital those would show.
- **Crash protection.** The verifiers' tests suggest a momentum book can fall 40-50% in a fast crash before the 200-day filter reacts. On P5 that is roughly a 20-25% fall in the whole account.

**Alternatives:**
- If 70%+ winning trades matters more than profit, run P2 and accept roughly deposit-level returns (about Rs10,133 in 2025). Keep its margin in a liquid fund.
- If profit matters more than win rate, run P4. It earned the most, with every year positive in 2021-26, but only 60% winning trades and the momentum book's full drawdown risk.
- Do not run P3 as designed. Its condor half cannot hold even one lot since Nov-2024 under the conservative margin model.

## 9. What these numbers do not include

- **Tax.**
  - Momentum gains are short-term: 20% STCG since Jul-2024, 15% before.
  - Option P&L is business income taxed at your slab rate.
  - After tax, the momentum edge over a NIFTY index fund is small.
- **Condor fills.** The condor uses end-of-day settle prices with 1% slippage. Stops are checked at the close only, so intraday spikes and gap fills beyond the next close are invisible.
  - The live paper engine enters at 14:40-15:10, close to the settle.
  - Entering one day late cost 55-65% of the condor's profit in the earlier clean check.
- **Small samples.** There are 8 condor trades in the monthly-expiry era, and the momentum results rest on about 180 trades over a strong 2021-26 market.
- **Dead names.** The momentum universe uses names that were in F&O at the time, including names later dropped from F&O. It is free of the static-list bias. Names that died before 2021 are irrelevant here.
- **Costs.** Momentum 0.25% per side; option charges per `gamma_lab/costs.py` (the unverified 2026-04 STT rise is not applied, a negligible effect).
- **Fresh-start costs** at each 1 January are ignored (under 0.3% a year).

## 10. Files (all in this folder)

**Rules and run history**
- `prereg.json` -- the pre-registration.
- `run_log.txt` -- every run, and the one definitional fix found in the audit of run 1.

**Code** (read-only imports from `vrp_lab`, `gamma_lab`, `momentum_long_history`)
- `condor_engine.py`, `check_condor.py`, `momentum_series.py`, `portfolio_engine.py`, `run_all.py`, `make_report.py`.

**Results**
- `portfolio_yearly_base.csv` -- calendar years, base case.
- `portfolio_yearly_all_configs.csv`, `portfolio_summary_all_configs.csv`, `recommendation_check.csv` -- every configuration.
- `portfolio_monthly_last3y.csv` -- 35 months x 5 portfolios.
- `portfolio_daily_last3y.csv` -- daily values used for the drawdowns.
- `condor_trades_reference_C0.csv`, `condor_trades_by_portfolio.csv`, `condor_skipped_signals.csv`, `condor_fix_differences.csv`, `condor_reconciliation_by_year.csv` -- condor detail.
- `momentum_monthly_base.csv`, `momentum_trades_base.csv`, `momentum_runs.pkl` -- momentum detail.
- `results.pkl` -- everything above.

**Logs:** `check_condor.out`, `momentum_series.out`, `run_all.out`, `run_all_run1.out`.
