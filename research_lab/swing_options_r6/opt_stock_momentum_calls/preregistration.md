# Preregistration: call debit spreads on top 12m-momentum F&O stocks (r6)

ai_assisted: true. Written 2026-11-06, before any P&L was computed.

## Hypothesis
The 12-month momentum book (top names by 252-session return, held only while NIFTY > 200-DMA) has an
edge. A defined-risk call debit spread on those same names is a leveraged version of that edge. It
should make >= 10%/yr on Rs2L with a win rate of 55% or more.

## Data
- Signals: research_lab/momentum_enhance/adj_close.parquet (split-adjusted, includes delisted names; NIFTY column).
- Options: options_r5/kit chains (settle prices, kit screens, liquidity limits, slippage, charges, and the stock forced exit 4 sessions before expiry).

## Rules
- Decision/entry day D is the first trading session of each calendar month. The spread is entered at D's settle.
- Regime: NIFTY close(D-1) > its 200-session SMA at D-1. If not, there is no trade that month.
- Momentum: close(D-1)/close(D-253) - 1 on adj_close. Eligible stocks are all non-index symbols with a value.
  They are ranked in descending order.
- Expiry: the front monthly expiry strictly after D (Chain.front). If D is inside the 4-session forced window, the next monthly is used.
- Structure: buy 1 CE at the eligible strike nearest S*(1+m_long). Sell 1 CE at the eligible strike nearest
  S*(1+m_long+w), which must be strictly above the long strike. S is the PCP spot of the long leg's day chain (kit `s_pcp`).
- Selection: walk the momentum ranking and take the first N names whose spread passes every kit entry screen (quote, trade_loose,
  volume >= 25 lots, OI >= 50 lots, no corporate action) and whose max loss per lot is <= Rs15,000.
  A name that fails is skipped and the next rank is used. Ranks below 3N are not considered.
- Size: 1 lot per name. Margin is the debit (long spread). The total debit is limited to Rs2L (names beyond that are skipped, which is unlikely).
- Exit: the profit target is P&L >= pt x max profit, checked at EOD from the day after entry. Otherwise the position closes at the kit forced exit
  (the first session with <= 4 sessions to expiry, the stock physical-settlement rule). There is no stop.
- Costs: kit slippage max(3% of premium, Rs0.10) per leg per fill, plus kit order charges on both legs and both sides.
  Sensitivity: slip_mult = 2.

## Grid (24 configs)
m_long in {0.00 (ATM), +0.03} x w in {0.05, 0.10} x pt in {none, 0.5, 0.75} x N in {5, 10}.

## Windows
IS = trades entered 2021-01..2023-12. OOS = trades entered 2024-01..2026-09 (data end 2026-09-18). Each window is simulated with
end_date = window end, so no trade straddles the split. The first 253 sessions are not available, so IS effectively begins about 2022-01.

## Selection
I pick one config using IS only. The objective is IS net Rs/yr, and the config must have IS PF >= 1.1 and >= 20 trades. Among the top 3 by IS net, I
prefer the one whose grid neighbours (configs that differ in exactly one parameter) have the highest mean IS net, which is the plateau centre.

## Controls
- Random entry: same months, same regime gate, same structure and exits, N names drawn at random from all eligible
  names with a valid spread that month. 500 draws. p = share of draws with OOS net >= the strategy's OOS net.
- Plateau: share of the chosen config's grid neighbours with positive OOS net.
- Benchmark: hold the same N stocks (equal weight Rs2L/N) from D's close to the option exit date at 0.2%/side
  (also 0.3%). Report Rs/yr, win %, and PF.

## Metrics
All metrics are on Rs2L capital. %/yr = net / years in window / 2L. Win = trade net > 0. PF = gross wins / gross losses (net).
Monthly P&L is realised by entry month. Max drawdown is on the cumulative monthly realised curve.

## Pass bar (all must hold)
OOS >= +10%/yr, OOS PF >= 1.3, OOS win >= 55%, >= 30 OOS trades, random p < 0.05, IS net > 0,
plateau >= 60%. NEAR_MISS if OOS net > 0 and >= 3 of these hold. Otherwise FAIL.
