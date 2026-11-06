# Post-earnings drift swing (PEAD proxy): report. Verdict: NEAR_MISS (not deployable)

**Important caveat:** there is no offline results calendar, so a "results day" here is a proxy. It is
a +R% daily jump on at least 2x the normal stock-futures volume, inside a quarterly results-season
window. The stock must also be above its 200-DMA and NIFTY above its 200-DMA. The full rules are in preregistration.md.

## Chosen config (picked on IS only)
Event jump >= 6%. Buy at the next day's close if the gap still holds. Stop at -6% on a closing basis, or exit
after 20 trading days. Up to 5 positions of Rs40k each on Rs2L.

| | IS 2021-23 | OOS 2024-01..2026-09 |
|---|---|---|
| Trades | 50 | 57 |
| Win rate | 50.0% | 57.9% |
| Profit factor | 1.44 | 1.47 |
| Net %/yr on Rs2L (0.2%/side) | +4.7% | +5.5% (about Rs11,100/yr) |
| Net %/yr at 0.3%/side | | +4.7% |
| Max drawdown | | 9.7% |
| Worst month | | -Rs8,900 (Jun 2024) |

## Controls
- **Random entry:** same number of entries per month, same filters (season, 200-DMA, NIFTY) and the same exits.
  Over 300 draws the mean was Rs5.1k against the strategy's Rs30.1k, giving **p = 0.14. This fails p<0.05.**
- **Plateau:** all 4 grid neighbours were positive OOS (100%). Overall, 15 of the 18 configs were positive OOS.

## Pass bar
| Check | Result |
|---|---|
| Return >= 10%/yr | FAIL at 5.5% |
| PF >= 1.3 | pass |
| Win >= 55% | pass |
| >= 30 trades | pass |
| Random p < 0.05 | FAIL at 0.14 |
| IS positive | pass |
| Plateau | pass |

## Plain reading
The drift effect looks real but small. It returns about Rs11k a year on Rs2L, with around 20 trades a year and about 58% winners.
That is well below the 12m momentum baseline, and it is not statistically separable from buying
random strong-trend stocks in results season. The best-looking OOS cell (8%/20d: +10.9%/yr, 64% win) was
negative in IS, so it is not selectable. Treat that as noise. A real announcement calendar (BSE board-meeting
dates) could sharpen the signal and is the only worthwhile follow-up. As it stands: do not deploy.

Files: pead.py (engine, grid), control.py (OOS + random control), is_grid.csv, oos_grid.csv, chosen_trades.csv, futvol.parquet.
