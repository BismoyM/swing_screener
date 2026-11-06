# Pullback-in-uptrend swing: report (2026-11-06)

**Verdict: NEAR_MISS by the letter of the bar. In practice treat it as FAIL / not tradeable.**

## What was tested
Pre-registered in `preregistration.md` before any P&L was computed. Code is in `pullback.py`, with raw output in `is_results.txt` and `oos_results.txt`.
The setup: NIFTY above its 200-DMA, the stock above its 200-DMA, and the stock in the top 10% or 20% of the F&O universe by 6-month return. The stock then pulls back (RSI(2)<5, RSI(2)<10, or a first close below the 20-DMA). Buy at the next open. Sell at the next open after a close above the 5-DMA, after N days (5 or 10), or after an optional 8% close stop. The book is Rs2L with 5 slots of Rs40k, and costs are 0.2% per side. That gives 24 configs.

## In-sample (2021-10..2023-12)
- 21 of the 24 configs lost money. Every RSI(2) variant lost 8-20%/yr even with about 60% wins, because the losses are bigger than the wins.
- The best config was `sma20 / top10% / 5d / 8% stop`, at Rs+1.1k total (+0.25%/yr), PF 1.01, 62% win, 263 trades.
- The pre-registered selection rule needs every grid neighbour to be IS-positive, and no config met it. As a disclosed fallback I took the highest IS net. In-sample evidence for an edge was therefore essentially zero.

## Out-of-sample (2024-01..2026-09), chosen config, run once
| metric | value | bar |
|---|---|---|
| Net P&L | Rs +30.8k total, about **Rs 11,400/yr on Rs2L (+5.7%/yr)** | >=10%/yr: FAIL |
| Same at 0.3%/side cost | +0.8%/yr (about Rs1.5k/yr) | |
| Profit factor | 1.17 | >=1.3: FAIL |
| Win rate | 60.1% | >=55%: pass |
| Trades | 341 | >=30: pass |
| Random-entry control (200 draws, same dates and exits) | random mean Rs -19.2k, p = 0.010 | pass |
| IS positive | +0.25%/yr (barely) | pass |
| Plateau (4 neighbours positive OOS) | 2/4 = 50% | >=60%: FAIL |
| Worst month (realised) | Rs -16.6k (2024-03) | |
| Max drawdown (realised equity) | -12.6% | |
| Profitable months | 52% | |

By year (OOS): 2024 Rs +7.6k, 2025 Rs +12.1k, 2026 (to Sep) Rs +11.1k.

## Plain reading
- A 60% win rate here means almost nothing. Random picks with the same "exit on bounce above 5-DMA" rule also win often, and they still lose money.
- The only part that looked at all alive was the "first close below 20-DMA in a top-decile momentum leader" variant. All four of its top-10% variants were positive OOS (+5.7 to +8.5%/yr). The top-20% versions and every RSI(2) version were negative.
- It still has no IS edge, it misses the return and PF bars, and it is cost-fragile: at 0.3%/side the gain drops to about +0.8%/yr. It also adds nothing over the existing monthly 12m momentum baseline, which already holds these same leaders.
- Recommendation: do not paper-trade it. If you want to revisit, the only lead is "momentum leader, first 20-DMA break", and it would need a new pre-registration on fresh data. It should not be re-tuned on this sample.

## Caveats
Close-only data, so stops are checked on the close and filled at the next open. 6-month momentum was used because the panel starts in 2021-01. Drawdown is measured on realised equity, not mark-to-market. Survivorship is handled because the panel includes delisted names.
