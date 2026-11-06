# Pre-registration: Stage-2 trend-template position swing (Minervini-style)
Written 2026-11-06 BEFORE any P&L was computed.

## Data
- research_lab/momentum_enhance/adj_close.parquet, adj_open.parquet (split-adjusted daily, ~287 F&O stocks incl. delisted, NIFTY index). 2021-01-01..2026-09-18.
- No high/low in the panel -> "20-day high" and "52wk high/low" are CLOSE-based (documented limitation).
- Universe on day t: stocks with a close on t and >=252 prior valid closes (so first signals ~2022-01; IS effectively 2022-01..2023-12).

## Rules (signal at close t, all fills at next open t+1)
Trend template on day t (all must hold):
1. close > SMA50 > SMA150 > SMA200
2. SMA200(t) > SMA200(t-21)  (rising for 1 month)
3. close >= 0.75 * max(close, 252d)  (within 25% of 52wk high)
4. close >= 1.30 * min(close, 252d)
5. RS: 252-day return percentile rank within universe on t >= (1 - RS_TOP)
Entry trigger: close(t) > max(close over previous B days, excl. t).
Exit (checked at close, filled next open): close < SMA50, OR close <= entry_fill*(1-STOP), OR held H trading days.
No NIFTY regime filter (not in the spec).
Sizing: 10 slots of Rs1,00,000 fixed notional each on Rs10L capital (no compounding). If more signals than free slots, take highest RS. No re-entry into a name already held.
Costs: 0.20%/side (sensitivity 0.30%/side) applied to each fill.

## Grid (24 configs)
- B (breakout lookback): {20, 40}
- RS_TOP: {0.20, 0.30}
- STOP: {0.08, 0.10}
- H (max hold, trading days): {30, 40, 50}   (6/8/10 weeks)
Spec centre = B20/RS0.20/STOP0.08/H40.

## Selection
IS = 2021-01..2023-12 (trade entry date). Pick ONE config by IS only: highest IS net P&L among configs whose 1-step grid neighbours are on average IS-positive; ties / near ties (within 10%) -> the spec centre. Then run OOS (2024-01..2026-09) once.

## Controls
- Random entry: for the chosen config, keep each actual entry date and the number of entries; replace the names with random draws from the universe valid that day (not held); identical exit rules. 300 draws. p = share of draws with OOS net P&L >= actual.
- Plateau: share of 1-step grid neighbours with positive OOS net P&L.
- Momentum comparison: daily P&L correlation with a 12m-momentum top-10 monthly book + NIFTY 200-DMA filter, and share of trades in names that were in the momentum top-10 at the prior month-end.

## Pass bar (all)
OOS net >= +10%/yr on Rs10L; OOS PF >= 1.3; OOS win >= 55%; >= 30 OOS trades; random p < 0.05; IS net positive; plateau >= 60%.
NEAR_MISS if OOS positive and >= 3 of these met. Otherwise FAIL.
