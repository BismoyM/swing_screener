# Stage-2 trend template swing (Minervini-style): report
Verdict: **NEAR_MISS**. It makes money but not enough, the win rate is low, and it is weaker than the monthly momentum book it mostly copies. Do not add it to the paper book.

## What was tested
The rules are in preregistration.md, which was written before any P&L was computed. A stock qualifies when price > 50 > 150 > 200-DMA, the 200-DMA is rising, price is within 25% of its 52-week high and at least 30% above its 52-week low, and its 12-month return ranks in the top 20%. The buy signal is a close above the 20-day closing high, filled at the next open. The exit is a close below the 50-DMA, an 8% stop, or 8 weeks (40 trading days), also filled at the next open. Capital is Rs10L split into 10 slots of Rs1L. Costs are 0.2% per side.
I picked config B20 / RS20% / stop 8% / hold 40d using IS data only. It is the spec centre and within 10% of the best IS config. The OOS test was run once.

## Results on Rs10L (0.2%/side)
| | IS 2021-23* | OOS 2024-01..2026-09 |
|---|---|---|
| Net P&L | Rs4.80L (16.0%/yr) | Rs2.11L (**7.8%/yr, ~Rs78k/yr**) |
| Trades | 178 | 228 |
| Win rate | 39.9% | **36.8%** |
| Profit factor | 1.80 | **1.26** |
| Max drawdown (on Rs10L) | -27.2% | -16.4% |
| Worst month | -Rs87k | -Rs1.34L |
*IS signals start in 2022 because of the 252-day warm-up, but the figure is still divided by 3 years.
OOS by year: 2024 +Rs1.05L, 2025 +Rs1.20L, 2026 (to September) -Rs13k.
At 0.3%/side: OOS 6.1%/yr, PF 1.20.

## Controls
- **Random entry** (300 draws: same dates, same number of trades, same exits, random names): the average was -0.6%/yr OOS. p = 0.033 OOS and 0.00 IS. The stock selection is real.
- **Plateau:** all 5 of the neighbouring configs were positive OOS (5.4 to 10.6%/yr). Win rate was 36 to 42% in every one. The result holds up across parameters, but it is modest.

## Pass bar
| Criterion | Result | Met? |
|---|---|---|
| OOS >= 10%/yr | 7.8%/yr | no |
| OOS PF >= 1.3 | 1.26 | no |
| OOS win >= 55% | 36.8% | no |
| >= 30 OOS trades | 228 | yes |
| Random p < 0.05 | 0.033 | yes |
| IS positive | yes | yes |
| Plateau >= 60% | 100% | yes |
4 of 7 met and OOS is positive, so the verdict is NEAR_MISS.

## Is it just momentum with more trades?
Mostly yes, and it is a worse version of it.
- The daily OOS P&L correlation with a 12-month momentum top-10 book using the NIFTY 200-DMA filter is **0.79**.
- 31% of its trades are in names that were already in the momentum top 10.
- That simple momentum book made about 18.8%/yr gross over the same OOS window. That is more than twice as much, with far fewer trades and lower costs.
- Breakout-plus-stop trading turns a trend premium into many small losses and a few large wins, which gives a 37% win rate. That is the opposite of the high-win-rate profile the owner wants.

## Limitations
- The panel has only adjusted open and close prices, so all highs and lows are based on closes.
- The universe is F&O stocks only (about 287, including delisted names).
- No volume or earnings filters were used.

Files: tt.py (engine), run.py (IS grid), oos.py (OOS + controls), results.json, pick.json.
