# Pre-registration: multi-day gap-and-go (written 2026-11-06 BEFORE any P&L computed)

## Data
- Daily split-adjusted OHLC of ~298 F&O stocks (incl. delisted): research_lab/intraday_3y/fo_daily_adj.pkl (2021-01-01..2026-09-18).
- Volume proxy: daily F&O turnover per symbol, research_lab/options_r5/kit/features/_turnover_panel.parquet
  (split-invariant rupee turnover; no cash-market volume file exists offline). Disclosed limitation.
- NIFTY close from the same pkl (not used as a filter; reporting only).

## Signal (day t = gap day, all known at t close)
- gap = O_t / C_{t-1} - 1 >= G
- volume ratio = turnover_t / median(turnover_{t-20..t-1}) >= V (needs >=15 prior obs)
- close location CLV = (C_t - L_t)/(H_t - L_t) >= 0.70 (top 30% of day range), and C_t > C_{t-1}*(1+0.5*G)? NO - not used; only CLV.
- Skip if H_t == L_t or any NaN.

## Trade
- Entry: OPEN of t+1 (never same-day close). Skip if O_{t+1} <= L_t (already through stop).
- Stop: L_t (gap-day low). Checked daily from t+1 onward: if a day opens <= stop exit at that open, else if low <= stop exit at stop.
  Entry day itself counts (stop can hit on t+1).
- Time exit: OPEN of day t+1+H (H trading days after entry) if not stopped.
- Last-bar data end: forced exit at last close available.

## Portfolio / sizing (Rs10L)
- 10 slots of Rs1L each. A signal is taken only if a slot is free on entry day; ties ranked by larger gap. One position per symbol.
- Costs: 0.2% per side (0.4% round trip) on notional, primary; 0.3%/side also reported.
- Return %/yr = total net P&L / Rs10L / years in period (capital at risk = full Rs10L book).

## Grid (18 configs)
G in {3%, 4%, 5%} x V in {2x, 3x} x H in {3, 7, 15} days.

## Periods
IS = 2021-01-01..2023-12-31 (signal date). OOS = 2024-01-01..2026-09-18.

## Selection
Pick ONE config by IS net %/yr at 0.2%/side, preferring a plateau centre: score = mean IS %/yr of config and its grid neighbours
(adjacent level in any one dimension); choose max score among configs with positive own IS. OOS run once for that config
(all 18 OOS numbers computed only for plateau statistic, after the pick is frozen and written to selection.json).

## Controls
- Random entry: 300 draws; each draw picks the same number of trades as the chosen config's OOS trade list, uniformly from all
  valid (symbol, day) pairs in OOS (any day with data), entering next open, stop = that day's low, same H, same costs.
  p = share of draws whose mean net % per trade >= strategy's mean net % per trade (trade-level, no slot constraint).
- Plateau: share of the chosen config's grid neighbours with positive OOS net.

## Pass bar (all)
OOS net >= +10%/yr, PF >= 1.3, win >= 55%, >= 30 OOS trades, random p < 0.05, IS positive, plateau >= 60%.
NEAR_MISS: positive OOS and >= 3 criteria met. Else FAIL.
