# Momentum-leader put credit spreads on F&O stocks (NIFTY > 200-DMA) -- options round 5
ai_assisted: true

## Verdict first (plain English)
**Formal verdict under the literal pass bar: NEAR_MISS. In practice this is a FAIL: the strategy cannot be traded at Rs2L.**
- The pre-registered pick, K8_sd0.75_pt0.5_wsd (top 8 momentum names, short put 0.75 SD below, wing 0.5 SD further down, take profit at 50% of credit), won all 6 of its trades. That is 5 trades in IS (2021-23) and 1 in OOS (2024-26).
- It made only Rs4,197 in IS (0.7%/yr) and Rs1,353 in OOS (0.25%/yr). That is far below the 10%/yr bar and below the live paper condor (about 2.3%/yr).
- Why so few trades: with the task's 0.5-SD wing, one lot of a stock spread usually risks Rs20-30k. Stock lots are worth about Rs5-15L of notional. So 172 of 177 IS candidates and 148 of 149 OOS candidates were skipped because one lot breaks the Rs15k max-loss cap. The "100% win rate" comes from 6 trades (4 of them ITC). It is not evidence of an edge.
- The variant that can actually trade uses the narrowest wing (next liquid strike) and gets 15-25 trades/yr. Every one of the 8 such configs lost money in both periods: IS -5% to -12%/yr, OOS -8% to -26%/yr, win rate 44-67%. The reason is that credit/width is only 12-19%, so break-even needs about 85% wins. EOD stops at 2x credit plus 3% slippage per stock leg per fill also take their share.
- Does momentum add value over random names? Not in both periods. For the pick in IS, momentum made Rs4.2k, bottom-momentum names Rs9.2k, and the median of 20 random draws Rs5.1k. In OOS, momentum made Rs1.4k (1 trade), bottom names -Rs8.0k and random -Rs9.1k. Across the tradable step-wing configs in OOS, momentum beat the random median in 6 of 8, but all of them lost heavily.
- Recommendation: do not build a paper engine for this family. Keep the live condor and monthly momentum (equity) as they are.

## Pass bar (pick K8_sd0.75_pt0.5_wsd)
| # | criterion | result | numbers |
|---|---|---|---|
| 1 | win >= 70% IS and OOS | pass | IS 100% (5/5), OOS 100% (1/1) |
| 2 | >= 10%/yr IS and OOS | FAIL | IS 0.70%/yr, OOS 0.25%/yr |
| 3 | >= 5 of 6 years profitable | FAIL | 2021 0, 2022 +1,398, 2023 +2,799, 2024 0, 2025 +1,353, 2026 0 (3 of 6) |
| 4 | DD <= 40k, worst month >= -20k | pass | max DD IS -2,502 / OOS -1,986; worst month IS -1,734 / OOS 0 |
| 5 | >= 20 trades/yr | FAIL | IS 1.67/yr, OOS 0.37/yr |
| 6 | 2x slip OOS > 0 and neighbours majority OOS > 0 | FAIL | 2x slippage OOS: 0 trades, net 0; neighbours with OOS net > 0: 1 of 4 |

NEAR_MISS follows literally from the rule: criterion 1 holds and net is > 0 in both periods. Treat it as a degenerate small-sample result.

## Method
- Rebalance: the first session after each NIFTY monthly expiry on which the front monthly has <= 22 sessions left. That gives 68 rebalance dates.
- Regime: official NIFTY close > SMA200. It was on for 31 of 36 IS months and 22 of 32 OOS months.
- Universe: the top 60 stocks by trailing option turnover (point in time). They are ranked by 12-1 momentum on split-adjusted closes, chain-linked before 2021 with Yahoo adjusted closes.
- Structure: each stock's own monthly with 12-22 sessions to expiry. SD = fwd x ATM IV (trading-day clock) x sqrt(sessions/252).
  - Short put: k SD below the forward, k in {0.75, 1.0}.
  - Wing: either 0.5 SD below the short (task spec) or the next liquid strike ("step").
  - Every leg passes the kit trade_loose screen with volume >= 25 lots and OI >= 50 lots.
  - A position is skipped if a corporate action falls within +/-1 day of its life.
- Exits:
  - profit-take at 50% or 70% of credit;
  - stop at a loss of 2x credit (checked at the close);
  - forced exit at <= 4 sessions to expiry.
- Sizing and costs:
  - Kit allocator, max-loss Rs15k per position, margin cap Rs1.8L, one position per name, priority by momentum rank.
  - Slippage max(3%, Rs0.10) per leg per fill.
  - Dated charges plus 0.15% sale STT from 2026-04.
- Grid: K{5,8} x short SD{0.75,1.0} x pt{0.5,0.7} x wing{sd,step} = 16 configs.
  - Controls: bottom-K momentum, and 20 seeded random K draws.
  - Selection: the most IS criteria met, then the highest IS net.
  - prereg.json was written before any P&L.
  - Deviation, made before any P&L: the task's risk-budget idea was replaced by the "step" wing axis. structure_check2.out showed that only about 11% of 0.5-SD-wing candidates fit the Rs15k cap.

## IS grid (is_results.csv) and post-pick OOS grid (oos_grid_postpick.csv)
- Wing "sd" configs: 2-6 IS trades and 0-1 OOS trades. Every one is untradeable at this capital.
- Wing "step" configs: IS net -Rs30.8k to -Rs70.0k, OOS net -Rs43.7k to -Rs138.9k. Max DD reached -Rs145k at K8, 0.75 SD.
- Spearman rank correlation of IS net vs OOS net over the 16 configs is 0.86. It is high only because the losing step-wing configs lose in both periods.

## Sensitivities
- 2x slippage OOS for the pick: the single trade no longer fits the cap. The result is 0 trades and net 0.
- Bottom-momentum and random controls show that most of the sizing and win pattern comes from structure and lot value, not from momentum.

## Caveats
- EOD only:
  - Entries and exits are at the day's settle, and decisions use day-d closes (round-3 convention).
  - Stops and profit-takes are checked at the close and never on the entry day.
  - Real intraday stops would behave differently.
- January 2021 had no universe, because the turnover lookback starts at the beginning of the data.
- Momentum before 2021 relies on Yahoo adjusted closes.
- Corporate actions are treated as known at entry. The kit's CA detection misses a few events, so a +/-1 day buffer was added.
- For stocks, IV on the front monthly comes from a thinner chain. Strikes snap to liquid strikes within max(1.5 steps, 0.15 SD).
- The pick's 6 trades are far too few to estimate a win rate. The 100% figure has no statistical meaning.

## Files
- prereg.json, selection.json, verdict.json, oos_pick.json
- trades.csv, yearly.csv, monthly_last3y.csv, equity_pick.csv
- is_results.csv, oos_grid_postpick.csv, trades_oos_2x_postpick.csv
- structure_check*.out/csv, month_plan.csv
- Code: msp_lib.py, run_period.py, run_is.py, run_oos.py, write_prereg.py
