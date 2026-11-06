# Report: shorting weak stocks via futures when NIFTY < 200-DMA -- FAIL
ai_assisted: true. Rules frozen in preregistration.md before any P&L. Code: bt.py, run_is.py, run_oos.py. Outputs: is_grid.csv, oos_grid.csv, oos_trades.csv, oos_summary.json.

## The idea
When NIFTY closes below its 200-day average (the months the momentum book is in cash), short the weakest F&O stocks (bottom 10/20% by 12-month or 3-month momentum) as soon as they make a fresh 20-day closing low. Enter at next open, exit on a 5% or 8% trailing stop or after 5/10/20 days. Up to 6 shorts of Rs5L notional each (about Rs6-7L margin) on Rs10L.

## Result in plain terms
- **In-sample (2021-23): all 24 configs lost money.** The least-bad (12m momentum, bottom 10%, 5% trailing stop, 10-day hold) lost about Rs8k/yr (-0.8%/yr) over 58 trades, with a 45% win rate. Protocol required picking it.
- **Out-of-sample (2024-Sep 2026), run once:** 133 trades, **win rate 35%**, profit factor 0.54, **about -Rs3.6L per year on Rs10L (-36%/yr)**. Worst month -Rs3.1L. Max drawdown about 96% of capital. With 0.2%/side costs: -42%/yr. With 0.3%/side: -49%/yr.
- **Random control:** shorting random eligible stocks on the same days with the same exits lost less (median about -19%/yr). The strategy did worse than 98% of the 200 random draws (p = 0.985). Picking breakdowns is worse than picking at random.
- **Plateau:** 0 of 24 configs were positive OOS, and 0 of the 7 neighbours of the chosen config.

## Why it fails
In Indian bear phases, weak names that break a 20-day low tend to snap back sharply: short covering, and the dip-buying that follows index bounces. A trailing stop gets hit on those bounces, so losses are full-size and wins are small. Futures leverage (3x gross) makes the drawdowns enormous.

## Caveats
- Futures prices are proxied by split-adjusted spot, because no offline FUTSTK data exists. Basis is ignored apart from a roll charge.
- Stops are checked at close only. Lot granularity is approximated. Since Nov-2024 a single lot is about Rs15L notional, so live trading would mean only about 2 positions.
- None of these caveats could turn a 0/48 grid into a winner.

## Verdict: FAIL. Do not build. The bear regime stays in cash or in the hedged options book.
