# Pre-registration: volatility-contraction (VCP) breakout swing — written 2026-11-06 BEFORE any P&L

## Data
- Prices: research_lab/momentum_enhance/adj_close.parquet / adj_open.parquet (293 F&O stocks, split-adjusted, incl. delisted, 2021-01..2026-09).
- High/low/volume: near-month (max-volume expiry) stock future from ~/gamma_lab_data/parquet/futures. Relative range is
  transferred to the adjusted close: adjH = adjC * futH/futC, adjL = adjC * futL/futC. Volume = total futures contracts
  traded across expiries (relative-volume ratio vs own 50d mean only, so units cancel).
- NIFTY: underlying_panel.parquet (is_index, symbol NIFTY).
- No sector map is available offline in usable form; "strong sector" is proxied by relative strength: stock 126-day
  return > NIFTY 126-day return. (Deviation from the brief, declared up front.)

## Rules (decision at day-d close, fill at day d+1 open)
1. Regime: NIFTY close > its 200-DMA.
2. Trend/RS: stock close > its 50-DMA and 126d return > NIFTY's 126d return.
3. Base contraction: W_B = (max H - min L)/close over the B days ending d-1. Its percentile rank within the stock's
   own previous 250 values of W_B must be <= P.
4. Breakout: close_d > max H over the B days ending d-1.
5. Volume: futures volume_d >= V x mean volume of previous 50 days.
6. Exit (checked on closes, filled next open): trail = one of
   - `dma10`: close < 10-DMA
   - `atr2` : close < highest close since entry - 2 x ATR14 (ATR at entry)
   - `atr3` : same with 3 x ATR14
   plus time stop: exit at the open of day 21 after entry (max 20 days held). Initial protective condition is the same trail.
7. Sizing: Rs2,00,000 capital, max 5 concurrent positions, Rs40,000 notional each (full-share rounding ignored;
   fractional shares). If more signals than free slots, take highest volume ratio. No re-entry into a held name.
8. Costs: 0.2% per side all-in (base); also report 0.3% per side.

## Grid (24 configs)
B in {20, 40} x P in {20, 35} x V in {1.5, 2.0} x exit in {dma10, atr2, atr3}.

## Periods
IS = 2021-01-01..2023-12-31 (signals need 250+B days warmup so effective IS starts ~2022). OOS = 2024-01-01..2026-09-18.
Selection: by IS only — highest IS net %/yr among configs whose IS PF >= 1.1, preferring the plateau centre
(tie-break: config whose one-step neighbours have the highest mean IS return). OOS run once.

## Metrics
%/yr = total net rupee P&L / Rs2L / years. PF = gross wins / gross losses (net trades). Win% per trade.
Worst month, max drawdown of the equity curve (mark-to-close).

## Controls
- Random entry: 200 draws; on every day the strategy opens k positions, open k random eligible stocks (regime on, data present,
  not held), identical exit rule and sizing. p = share of draws with OOS net P&L >= strategy.
- Plateau: one-step neighbours of chosen config in the grid (change exactly one parameter); share with positive OOS net.

## Pass bar (all)
OOS >= +10%/yr, PF >= 1.3, win >= 55%, >= 30 OOS trades, random p < 0.05, IS positive, plateau >= 60%.
NEAR_MISS: positive OOS and >= 3 criteria met. Else FAIL.
