# Gap-and-go swing (F&O stocks): FAIL

**What was tested:** a stock gaps up at least 3-5% at the open, trades at least 2-3x its usual turnover, and closes in the top 30% of the day's range. We buy at the NEXT day's open, set the stop at the gap-day low, and exit after 3, 7 or 15 trading days or when the stop is hit. The book is Rs10L split into 10 slots of Rs1L. Costs are 0.2% per side, with 0.3% also checked. The rules were written in preregistration.md before any P&L was computed. Code is in gap_go.py, raw numbers in results.json and the OOS trade list in oos_trades.csv.

**In-sample (2021-23):** 17 of the 18 configs lost money. The least-bad config was chosen by plateau score: gap >= 5%, turnover >= 3x, hold 15 days. It had 19 trades, made +0.18%/yr (about Rs1,800/yr on Rs10L), won 47% of trades and had a profit factor of 1.09. In other words it was already flat in-sample.

**Out-of-sample (2024 to Sep 2026), run once:**
- 43 trades, **-0.8%/yr, which is about -Rs8,200 per year on Rs10L**. At 0.3% per side it is -1.1%/yr.
- Win rate 37%, profit factor 0.86.
- Worst month -Rs23,700. Max drawdown -8.5%.
- Random-entry control with the same stop and hold: the strategy averaged -0.52% per trade against -0.45% for random entries, p = 0.54. There is no edge over random.
- Plateau: 0% of neighbouring configs were positive OOS. Across all 18 OOS configs, only the loosest ones (3% gap, 2x volume, long holds) are slightly positive, at +0.5% to +1.2%/yr. That is noise.

**Why it fails:** a stop under the gap-day low is wide and gets hit often. Strong gap closes do not keep going over 3-15 days after costs. Win rates stay under 50% in every config.

**Caveats:**
- Volume is F&O turnover from options_r5, used as a stand-in for cash volume.
- OHLC for 2021-23 is partly reconstructed from futures.
- The IS sample is small (19-74 trades).
None of these could turn a result that is negative everywhere into a pass.

**Verdict: FAIL. Do not add this to the Rs10L swing book.**
