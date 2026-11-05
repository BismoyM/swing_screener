<!-- ai_assisted: true -->
# Stock-option VRP iron condors (monthly, liquid F&O stocks): FAIL

**Verdict: FAIL, and a clear one.** All 64 pre-registered configs lost money in-sample (2021-23) and all 64 lost money out-of-sample (2024-26).
- Win rates are 36-75% net of costs. Most configs are 40-60%, far below the 70% target.
- The pre-registered pick was N20_d10_sd1.25_w12_22_pt50: the top 20 stocks, IV-RV >= 10 vol points, shorts at 1.25 SD, wings at +0.5 SD, entries 12-22 sessions before expiry, profit-take at 50%, stop at 2x credit.
  - IS: 12 trades, 75% wins, -Rs801 (-0.13%/yr).
  - OOS: 4 trades, 50% wins, -Rs11,892 (-2.19%/yr). At 2x slippage: -Rs14,470.
- Neighbours OOS-positive: 0/5. IS-vs-OOS rank correlation of net over 64 configs (post-pick diagnostic): 0.73. The ranking holds up, but only as "which configs lose least".
- This does not beat the live BANKNIFTY paper condor (~+2.3%/yr). Do not paper-trade it.

## Why it fails
1. **Friction.** Stock slippage of 3% per leg per fill, on 4 legs, in and out, comes on top of about Rs200 of charges per 1-lot trade. Charges alone are a median 8.6% of the credit, and the slippage is larger still.
2. **Gross losses before costs.** The credit-to-risk ratio of a 1-1.25 SD stock condor with 0.5 SD wings is poor: about Rs2-3k credit against Rs9-14k max loss per lot. Stock gap moves (results, news) trigger the 2x stop often enough to wipe out many small wins. Gross P&L is negative even before charges (example: N40_r1.2_sd1.0_w12_22, gross -66k, charges 15k).
3. **Forced exit.** Because of physical settlement we must exit 4 sessions before expiry. That gives up the fastest part of theta decay while still paying full exit slippage.
4. **Too few trades.** The Rs15k max-loss cap allows only 1 lot of most liquid stocks. The 1.8L margin cap and one position per stock limit trades to roughly 4-34 per year. So "many stocks = many trades" did not happen at this risk size.

## Method
- Universe: ok.liquid_universe point-in-time, top 20 or 40 stocks by trailing-60-session option turnover.
- Signal: features iv_front (Black-76, trading-day clock) against rv20 (adjusted closes), using either IV/RV >= 1.2 / 1.4 or IV-RV >= 5 / 10 points.
- Strikes: F*exp(+/-k*IV*sqrt(n/252)), the nearest tradable strike (kit trade_loose screen, vol >= 25 lots, OI >= 50 lots). Wings at k+0.5 SD, strictly beyond the shorts.
- Corporate actions: positions are skipped if a CA falls within +/-1 session of the contract life, in addition to the kit's own CA screen.
- Exits: kit simulate with pt / stop 2x / forced exit 4 sessions before expiry. Allocation: kit allocate with sizing max_loss (Rs15k cap), margin cap Rs1.8L, one position per stock, max 2 per sector, priority by highest IV/RV.
- IS and OOS were simulated separately.
- prereg.json was written (with the svc.py sha256) before any P&L. The pick was made on IS only and the OOS pass for the pick was run once (oos_pass.started). The full OOS grid in oos_grid_postpick.csv is labelled post-pick diagnostic.
- Selection rule: highest IS net among configs that are eligible on every IS criterion. No config was eligible, and only 2 had IS win >= 70%, so the pick is the highest-net config among those two.

## PASS BAR
| # | criterion | result |
|---|---|---|
| 1 | win >= 70% IS and OOS | FAIL: IS 75.0%, OOS 50.0% |
| 2 | >= 10%/yr IS and OOS | FAIL: -0.13% / -2.19% |
| 3 | >= 5 of 6 years profitable | FAIL: 2021 +1885, 2022 -2977, 2023 +291, 2024 +759, 2025 -12651, 2026 0 (3 of 6 positive) |
| 4 | DD <= 40k, worst month >= -20k | pass: IS -5.8k / -4.5k, OOS -13.4k / -10.3k |
| 5 | >= 20 trades/yr | FAIL: 4.0 / 1.5 |
| 6 | robust | FAIL: 2x-slippage OOS -14.5k; neighbours 0/5 positive |

The full grid is in is_results.csv (IS) and oos_grid_postpick.csv (post-pick OOS). Per-trade data is in trades.csv, yearly.csv and monthly_last3y.csv.

## Caveats
- EOD only. Entries and exits are at day-d settle, using day-d data. Stops and profit-takes are checked at the close and never on the entry day.
- CA ex-dates are assumed known at entry.
- Slippage is a model, not observed fills.
- The pick traded rarely (16 trades total), so its stats are noisy. The conclusion rests on the whole grid being negative in both periods.
