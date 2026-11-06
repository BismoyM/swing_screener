# VCP / volatility-contraction breakout swing — RESULT: FAIL

Rules and the 24-config grid were fixed in preregistration.md before any P&L was computed. Code: prep.py (data), bt.py (engine),
run_is.py (IS grid -> is_grid.csv), run_oos.py (pick, one OOS run, controls -> oos_result.json, trades_pick.csv).

## What was tested
The setup: NIFTY above its 200-DMA. The stock is above its 50-DMA and has beaten NIFTY over 6 months (used as a proxy for "strong sector").
The stock's B-day range is at or below the P-th percentile of its own past year. Today's close breaks the B-day high, and volume is at least Vx its 50-day average.
Buy at the next open with Rs40k per position, up to 5 positions on Rs2L. Exit on a trailing stop (10-DMA, 2xATR or 3xATR on closes) or after 20 days at most.
Costs are 0.2% per side, and 0.3% is also reported.

## IS (2021-23)
16 of 24 configs were positive. None reached a 55% win rate (the range was 33-54%). The best gave about 8%/yr.
Picked by IS only (plateau centre among near-ties): B=20, P=35, V=2.0, exit=10-DMA. IS: +7.5%/yr (Rs15,000/yr), PF 1.43, 44% wins, 145 trades, max DD -11.6%.

## OOS (2024-01 .. 2026-09), run once
| | value |
|---|---|
| Net P&L | **-Rs15,900/yr on Rs2L (-7.9%/yr)**; at 0.3%/side -Rs19,900/yr (-10.0%) |
| Trades / win rate | 138 / **32.6%** |
| Profit factor | 0.68 |
| Worst month | -Rs12,100 (May 2024) |
| Max drawdown | -23.6% |
| Random-entry control (200 draws, same days/count/exits) | random mean -Rs8,200/yr; p = 0.89 (the strategy did WORSE than random) |
| Plateau (5 one-step neighbours) | 2/5 positive OOS (40%), both only about +2%/yr |

## Verdict
FAIL. Of the pass criteria, only "IS positive" and ">=30 trades" were met, and OOS was negative.
Trend-following breakouts have a structurally low win rate (30-45%), so they cannot meet a 60-70% win-rate goal. They also did not make money OOS.
This adds to the earlier short-term swing failures. Monthly 12m momentum with the 200-DMA filter remains the baseline.

Caveats: high/low come from the near-month future, rescaled onto the adjusted close. Volume is futures contracts.
There is no true sector filter. Stops are checked on closes and filled at the next open.
