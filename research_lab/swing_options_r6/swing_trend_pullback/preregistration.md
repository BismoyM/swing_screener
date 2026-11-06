# Pre-registration: pullback-in-uptrend swing (written 2026-11-06, before any P&L computed)

## Data
- research_lab/momentum_enhance/adj_close.parquet + adj_open.parquet (split/bonus-adjusted daily, ~290 F&O stocks incl. delisted, 2021-01..2026-09-18). NIFTY close from same panel.
- Close-only (no high/low) -> stops evaluated on closes, filled next open.
- Universe at day d: stock has a price at d and >=200 prior valid closes (no look-ahead on future listing).

## Rules (signal on close of d, all fills at OPEN of d+1)
- Market regime (fixed): NIFTY close > its 200-DMA at d.
- Trend leader: stock close > its 200-DMA AND 126-day return in top X of the day's universe (X = MOM param).
- Pullback trigger (TRIG param):
  - `rsi5`: Wilder-style RSI(2) (simple-avg of last 2 changes) < 5
  - `rsi10`: RSI(2) < 10
  - `sma20`: close crosses below 20-DMA today (close<SMA20, previous close>=SMA20)
- Exit (signal on close, fill next open), first of:
  - close > 5-DMA (take profit on bounce)
  - N trading days held (N = HOLD param)
  - STOP: close <= entry*(1-STOP) (STOP param; "none" = no stop)
- Sizing: Rs 2,00,000 capital, max 5 concurrent positions, Rs 40,000 each (floor shares). If more signals than free slots, take highest 126d momentum first. No pyramiding / one position per stock.
- Costs: 0.20% per side of notional (also reported at 0.30%).

## Parameter grid (24 configs)
- TRIG in {rsi5, rsi10, sma20} (3)
- MOM in {top10%, top20%} (2)
- HOLD in {5, 10} (2)
- STOP in {none, 8%} (2)

## Periods
- IS = 2021-01-01..2023-12-31 (effective from ~2021-10 due to 200-bar requirement); OOS = 2024-01-01..2026-09-18. Trades assigned by entry date.

## Selection (IS only)
Choose the config with highest IS net Rs P&L among configs whose grid neighbours (one parameter changed one step; TRIG neighbours = adjacent in listed order) are all IS-positive; tie-break toward plateau centre. Run OOS once for it.

## Controls
- Random-entry permutation (>=200 draws): same entry dates and slot counts, but stock chosen uniformly at random from the day's universe (price, >=200 bars, not already held), identical exit rules and costs. p = share of draws with OOS net P&L >= actual.
- Plateau: fraction of the chosen config's grid neighbours with positive OOS net P&L.

## Metrics / pass bar (all required for PASS)
OOS net >= +10%/yr on Rs2L; OOS PF >= 1.3; OOS win% >= 55; >=30 OOS trades; random p<0.05; IS net positive; plateau >= 60%. NEAR_MISS if OOS positive and >=3 of these met. Else FAIL.
Win = trade net P&L > 0 after costs.
