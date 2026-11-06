# Pre-registration: post-earnings drift swing (PEAD proxy) — written 2026-11-06 before any P&L

## Data limitation (declared up front)
No offline results-announcement calendar exists in the repo (grep for pead/earnings found only
online BSE-disclosure fetchers; Angel/internet use is forbidden). Results days are therefore
PROXIED as: a large positive daily shock on abnormal volume that falls inside an Indian
quarterly results season window: Jan 15-Feb 20, Apr 15-May 25, Jul 15-Aug 20, Oct 15-Nov 20.
Volume = sum of stock-futures volume_lots across expiries (gamma_lab_data futures bhavcopy),
since the equity panel has no volume.

## Universe / data
F&O stocks in research_lab/intraday_3y/fo_daily_adj.pkl (split-adjusted OHLC, 298 symbols incl.
delisted, 2021-01..2026-09). NIFTY close from the same file.

## Rules
- Event day t: close_t/close_{t-1}-1 >= R; futvol_t >= 2.0 x median(futvol t-20..t-1);
  date in results-season window; close_t > 200-day SMA of stock (needs 200 bars);
  NIFTY close_t > NIFTY 200-DMA.
- Entry: close of t+1 (1 trading day after event), only if close_{t+1} >= close_{t-1}
  (gap not fully reversed).
- Exit: first close <= entry*(1-S) (exit at that close) or close of day entry+H.
- Sizing: Rs2,00,000 capital, max 5 concurrent positions, Rs40,000 each (floor shares).
  If >5 signals same day, take largest event-day return first. One open position per stock.
- Costs: 0.2%/side of notional (main), 0.3%/side (sensitivity).

## Grid (18 configs)
R in {4%, 6%, 8%} x H in {5, 10, 20} trading days x S in {6%, 10%}.

## Split
IS = 2021-01-01..2023-12-31 (entry date). OOS = 2024-01-01..2026-09-18. One OOS run.
Selection: best IS net Rs/yr among configs whose grid-neighbours are mostly IS-positive
(plateau centre preference); ties -> middle values.

## Controls
- Random entry: 300 draws; each draw picks the same number of entries per month as the
  strategy took, from (stock, day) pairs passing all non-event filters (season, >200DMA,
  NIFTY>200DMA), identical exits/sizing/costs. p = share of draws with net P&L >= strategy.
- Plateau: share of grid neighbours (one step on one axis) with positive OOS net.

## Pass bar (all)
OOS net >= +10%/yr on Rs2L, PF >= 1.3, win >= 55%, >= 30 OOS trades, random p < 0.05,
IS net positive, plateau >= 60%. NEAR_MISS: OOS positive and >= 3 criteria met. Else FAIL.
