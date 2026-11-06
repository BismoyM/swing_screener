# Index mean-reversion swing (NIFTY / BANKNIFTY) - result: NEAR_MISS on paper, but not worth trading

Chosen by in-sample (IS) results only: **NIFTY, buy at the close when RSI(2) < 5 and NIFTY is above its 200-day average. Sell at the first close above the 5-day average, or after 10 days at most.** We assume Rs10L notional per trade, which is about half a NIFTY lot or the same amount in an ETF, with no leverage. Costs are 0.03% per side, which is futures-like.

| | IS 2021-23 | OOS 2024-26/09 |
|---|---|---|
| Trades | 11 | 13 |
| Win rate | 73% | 69% |
| Profit factor | 1.87 | 1.87 |
| Net %/yr on Rs10L | +1.1% | +1.65% (about **Rs16,500/yr**) |
| Max drawdown | -2.5% | -4.0% |
| Worst month (OOS) | | -Rs32,600 |

Pass bar check:
- Met: profit factor, win rate, IS positive, plateau (all 4 neighbouring configs were positive OOS).
- Failed: return of 10%/yr (it made 1.65%/yr), at least 30 trades (it had 13), and the random-entry test (p = 0.21, 500 draws).

That makes 4 of 7 with a positive OOS result, so the rule says NEAR_MISS. In practice it is a fail: it makes almost no money, trades too rarely, and does not beat random entry.

Other findings:
- At ETF/delivery costs the edge disappears. At 0.2% per side OOS is +0.04%/yr, and at 0.3% per side it is -0.9%/yr.
- Of the 24 configs, 15 were negative in IS. BANKNIFTY lost money in almost every config, both IS and OOS. "3 down closes" lost money in IS for both indices.
- Entering one day later (t+1 close) did slightly better (OOS +3.1%/yr, 13 trades). So the 2021-23 index series, which is rebuilt from put-call parity, is not making the signal look better than it is through noise.
- Using leverage (3 lots, roughly Rs60L notional) would push OOS up to about 10%/yr. But drawdowns would grow by the same amount and the edge is still not statistically significant, so this is not recommended.

Data caveat: the offline data has no index futures or ETF bars. The proxy is the index close from short_vol_variants/_cache_v4 (put-call-parity derived for 2021-23, published values from 2024). Trades are assumed to fill at the close.
Files: preregistration.md, run.py, grid_results.csv, trades_chosen.csv.
