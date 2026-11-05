<!-- ai_assisted: true -->
# Stock-option event-premium (IV crush) trades: FAIL

## Verdict
**FAIL, and a clear negative.** Selling the event premium that shows up in the IV term structure loses money on liquid NSE F&O stocks once realistic costs are counted. The test used short iron flies or condors, entered when front-month IV / next-month IV >= 1.10/1.20/1.30.
- All 36 configs lost money in-sample (2021-23).
- Winning-trade rates were 0-40%, nowhere near 70%.
- The same configs lost out of sample (OOS) too: 30 of 36 were negative, and the 6 positive ones had only 1-7 trades in total.
- Before costs the structures already lose per unit. For every structure, the summed gross P&L at 1x slippage is negative, so this is not only a cost problem.

The pre-registered selection rule fell to tier (c), "max IS net", because no config met the 70% win bar in IS. That rule picked a degenerate config, **R120_fly100_X100_H10**, which made 0 IS trades: one lot of every 1-SD fly breached the Rs15,000 max-loss cap at 2021-23 lot sizes. In OOS it made 2 trades: 1 win, net -Rs2,544. Most families of the grid lose 5-30%/yr. Nothing here approaches the live condor's +2.3%/yr bar.

## Method (pre-registered in prereg.json before any P&L)
- **Signal:** R = iv_front / iv_next, from kit features (Black-76, trading-day clock).
  - Front monthly expiry 6-25 sessions away.
  - The underlying is in the point-in-time top-40 by option turnover.
  - No glitch, no corporate action (kit reject plus a +/-1 day guard).
- **Structures:**
  - Short iron fly: ATM shorts, wings at 0.75 or 1.0 x the implied move (fwd x IV x sqrt(n/252)).
  - Iron condor: shorts at +/-0.5 SD, wings a further 0.5 SD.
  - Net credit is required.
- **Exits:** the first session where R < 1.00/1.05 (event passed) or the position has been held 5/10 sessions, at the first day with clean marks. Also a stop at 2x credit at the close, and a kit forced exit 4 sessions before expiry (physical settlement).
- **Grid:** 3 x 3 x 2 x 2 = 36 configs.
- **Costs (kit):** stock slippage max(3%, Rs0.10) per leg per fill; dated charges + 0.15% sale STT from 2026-04; Rs20/order.
- **Liquidity:** vol >= 25 lots and OI >= 50 lots on entry.
- **Sizing:** max_loss sizing with a Rs10k risk budget, Rs15k cap per position, Rs1.8L margin cap, one position per underlying.
- **Windows:** IS and OOS simulated separately.

## IS results (selection; full table in is_results.csv)
| config group | trades | win% | net Rs |
|---|---|---|---|
| R110 fly075 (4 exits) | 63-72 | 21-30 | -116k..-171k |
| R110 condor | 47-50 | 20-30 | -68k..-88k |
| R120 fly075 | 17-20 | 16-26 | -49k..-63k |
| R120/R130 condor | 2-10 | 0-40 | -11k..-12k |
| fly100 (all) | 0-6 | 0 | 0..-18k |

## OOS
- **Pick, OOS pass run once:** 2 trades, 50% win, -Rs2,544 (-0.47%/yr), max DD -Rs6,593.
- **2x slippage:** 0 trades (no credit/size fit).

Post-pick diagnostic (oos_grid_postpick.csv):
- 6 of 36 configs were OOS-positive. All of them are 1-7-trade configs.
- The R110 configs lost Rs19k-267k.
- IS-vs-OOS rank correlation of net was +0.90, so the ordering is stable. That ordering is "fewer trades = smaller loss".
- Pick neighbours OOS-positive: 2 of 6.

## Tail diagnostic (tail_diagnostic.csv)
The question here is how often the underlying moved more than the implied 1-SD move to expiry, measured up to the forced-exit day.

| period | measured at forced exit | max during the window |
|---|---|---|
| IS | 10-12% | 14-17% |
| OOS | 17-21% | 26-29% |

Realised event moves are not unusually large. Even so, the ATM-short structures lose on the moderate post-event move combined with 8 fills of 3% slippage on Rs10-60 premiums and about Rs230-260 of charges per trade.

## Bar checks
1. **Win >= 70%:** fail. IS 0% (no trades), OOS 50%. Every active config was <= 40% in IS.
2. **>= 10%/yr:** fail. IS 0%, OOS -0.47%.
3. **>= 5/6 profitable years:** fail (0/6).
4. **Drawdown and worst month:** pass for the pick, trivially, because it barely trades.
5. **>= 20 trades/yr:** fail (IS 0, OOS 0.7).
6. **Robustness:** fail. OOS at 2x slippage nets 0 (no trades), and only 2 of 6 neighbours were OOS-positive.

## Caveats
- **EOD only:** entries and exits are at settle. Stops are checked at the close and never on the entry day. Decisions on day d use day-d settles and enter at the day-d settle.
- **No results calendar:** the "event" is inferred from the term structure alone, so some signals are not earnings.
- **2021-23 lot sizes** were 2-4x today's, so most IS signals could not fit the Rs15k max-loss cap (1043 skips in the most active config). IS therefore has few trades.
- **Degenerate pick:** the pre-registered tie-break selected a zero-IS-trade config. This is reported literally and was not re-picked.
- **Drawdown sign:** the kit reports max_dd as a negative number. The selection filter on max_dd was therefore always true, but no config reached that tier anyway.
- **Corporate actions:** ex-dates are assumed known at entry.
