# Pre-registration: bear-regime short swing via stock futures
Written 2026-11-06 BEFORE any P&L computed. ai_assisted: true

## Data
- Split-adjusted daily close/open panel research_lab/momentum_enhance/adj_{close,open}.parquet (293 F&O names incl. delisted, 2021-01..2026-09-18) + NIFTY.
- No stock-futures bhavcopy offline (gamma_lab parquet is OPTSTK only) -> futures price proxied by spot adj prices; basis cost covered by a roll charge.
- Signals on close only (no intraday high/low in panel); stops evaluated at close, executed next open.

## Rules
- Regime: signal day t has NIFTY close < its 200-day SMA (SMA needs 200 obs, so first eligible day ~2021-10).
- Eligible stock: >=253 closes of history, valid price at t.
- Weakness: momentum M = 12m (close t-21 / close t-252 - 1) or 3m (close t / close t-63 - 1). Stock must be in the bottom Q fraction of M cross-section on t.
- Trigger: close_t < min(close t-20 .. t-1) (fresh 20-day closing low).
- Entry: SHORT at open t+1. Candidates ranked by M ascending, fill free slots; one position per stock.
- Exit (first hit): trailing stop: close > (lowest close since entry incl. entry price) x (1+S) -> cover next open; time: after H sessions held -> cover next open. Regime flip does not force exit.
- Sizing: max 6 concurrent positions, each Rs5L notional (Rs30L gross, ~Rs6-7L SPAN+exposure margin at ~20-22%) on Rs10L capital. Lot granularity approximated (fractional notional). Note: post Nov-2024 SEBI min contract ~Rs15L, so live = ~2 lots; returns per Rs10L scale the same at equal gross.
- Costs (primary): futures 0.10%/side all-in (brokerage, STT, exchange, stamp, 1-tick+ slippage) + one extra round trip (0.20%) per expiry rolled over (hold crossing last Thursday of month). Sensitivity: 0.20%/side and 0.30%/side.
- Return on capital = sum net P&L / Rs10L, annualised over calendar years of the window (whole window, including idle bull months).

## Grid (24): M in {12m, 3m} x Q in {0.10, 0.20} x S in {5%, 8%} x H in {5, 10, 20}

## Protocol
- IS 2021-01..2023-12 (entry date), OOS 2024-01..2026-09. Pick ONE config on IS: highest IS net %/yr among configs whose grid neighbours (one param changed) are mostly IS-positive (plateau-centre preference). OOS run once.
- Controls: random-entry permutation (>=200 draws): same entry dates & counts, stock drawn at random from eligible names (bear regime), identical exit rules/costs; p = share of draws with net P&L >= strategy. Plateau: share of the chosen config's neighbours with positive OOS.

## Pass bar (all)
OOS net >= +10%/yr on capital, PF >= 1.3, win >= 55%, >= 30 OOS trades, random p < 0.05, IS positive, plateau >= 60%. NEAR_MISS: positive OOS and >=3 of these. Else FAIL.
