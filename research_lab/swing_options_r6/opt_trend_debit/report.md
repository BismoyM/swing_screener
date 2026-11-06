# Index trend debit spreads (NIFTY + BANKNIFTY): report   ai_assisted: true

## Verdict: FAIL. Do not trade this. The live debit-spread book's structure and exits lose money too.

Rules are in preregistration.md, written before any P&L was computed. The code is engine.py, run_is.py and run_oos.py. Results are in is_results.csv, selection.json, oos_results_all.csv, oos_result.json and oos_pick_trades.csv.

**What was tested:** buy a call spread when the index trades above its 20-DMA, the 20-DMA is above the 50-DMA and the 10-day return is positive. Buy a put spread in the mirror-image case. The long leg is ATM and the short leg is 1-3 strikes further out. Expiry is either the nearest weekly with at least 5 sessions left or the monthly with at least 10. The position closes at 50% or 80% of max profit, at a 40% stop on the debit (or no stop), or 1 session before expiry. Risk is Rs6,000 per trade on Rs2L, with at most one position per index. Costs follow the options_r5 kit.

**In-sample (2021-23):** all 24 configs lost money. The least-bad was -6.4%/yr: W|w3|pt0.8|no stop, with 178 trades, 48% won and PF 0.86. The rule picks the config with the best plateau score, and this was it.

**Out-of-sample (2024-01..2026-09), run once:**

| | pick W|w3|pt0.8|no stop | live mirror W|w2|pt0.5|stop 0.4 |
|---|---|---|
| trades | 133 | 202 |
| win % | 42.9 | 39.1 |
| net on Rs2L | Rs -1,24,664 (-23.0%/yr, about Rs -46k/yr) | Rs -1,88,118 (-34.7%/yr) |
| profit factor | 0.58 | 0.44 |
| max drawdown | Rs -1,32,284 | Rs -1,88,776 |
| worst month | Rs -16,028 | Rs -15,577 |

* By year, the pick lost Rs -63k in 2024, Rs -36k in 2025 and Rs -26k in 2026 to date. Every OOS year lost money.
* At 2x slippage the OOS loss grows to Rs -1,91,206.
* **Random-entry control:** 300 draws used the same structure and exits with random dates and directions. They averaged Rs -50k, against the strategy's Rs -125k, so p = 0.99. The trend entries did worse than random entries. The structure itself loses money, and the trend signal adds to the loss.
* **Plateau:** 0 of 4 neighbouring configs were positive OOS. In fact none of the 24 configs was positive in either period.
* **Why it loses:** gross P&L is already negative before costs. Index trends on a 1-2 week horizon do not continue strongly enough to pay for the theta on an ATM debit spread. Costs and slippage make it worse, especially on 1-strike spreads.

**Pass bar:** it fails every criterion: OOS %/yr, PF, win %, random p, IS > 0 and plateau. Only the trade count (at least 30) is met.

**Caveat:** the live book enters on OI-wall confluence, not on trend. That signal can't be rebuilt from EOD bhavcopy history, so only its structure and exits were mirrored here. With trend entries, those structure and exits lost money in both periods. The live paper book should be judged on its own record, and this test gives no reason to scale it up.
