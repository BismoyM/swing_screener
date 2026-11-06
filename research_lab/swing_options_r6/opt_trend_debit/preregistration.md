# Pre-registration: index trend debit spreads (opt_trend_debit)   ai_assisted: true
Written 2026-11-06 BEFORE any P&L was computed.

## Instruments / data
NIFTY and BANKNIFTY options, options_r5 kit cleaned chains (EOD settles), kit simulate()/allocate().
Costs: kit (Rs20/order + STT/exchange/SEBI/stamp/GST dated schedule, slippage max(1% premium, Rs0.05) per leg per fill,
exercise STT on ITM long legs held to expiry). Index legs need kit liquidity screen (vol>=50 lots, OI>=50 lots, strict 'trade').

## Signal (day-d close, spot_adj from kit features)
BULL: close > DMA20 > DMA50 and close > close 10 sessions earlier -> bull call spread.
BEAR: close < DMA20 < DMA50 and close < close 10 sessions earlier -> bear put spread.
Else no trade. A candidate is generated every signal day; allocate() takes it only if flat in that underlying.

## Structure
Long leg = tradable strike nearest the forward (ATM). Short leg = the w-th tradable strike further OTM (same expiry).
Entry at day-d settle (kit convention). Exits checked EOD from the day after entry:
profit-take when P&L >= pt x max profit; stop when loss >= stop x debit; time exit at 1 session to expiry; else expiry.

## Grid (24 configs) = expiry x width x pt x stop
- expiry: W = nearest expiry (weekly allowed) with >= 5 sessions to go; M = nearest monthly with >= 10 sessions
- width w: 1, 2, 3 strikes
- pt: 0.5, 0.8 (fraction of max profit)
- stop: 0.4 x debit, none
Live-book mirror (options_strategy.py: ATM long, short 2 strikes out, nearest expiry >= 2 DTE preferring >= 5,
target +50% of debit, stop -40% of debit, exit 1 DTE) = W|w2|pt0.5|s0.4 (for an ATM 2-strike spread debit ~ half
the width, so +50% debit ~ 0.5 x max profit). The live book's ENTRY is OI-wall confluence, not trend; not replicable
from EOD bhavcopy history, so only its structure/exits are mirrored.

## Sizing (Rs2,00,000)
Risk budget Rs6,000 per trade (live 3%): lots = floor(6000 / max loss per lot) (0 -> skip); margin cap Rs1.8L;
one position per underlying (max 2 open). Returns = net Rs / Rs2L per year.

## Periods
IS = 2021-01-01..2023-12-31, OOS = 2024-01-01..2026-09-18 (data end).

## Selection (IS only)
score = 0.5 x IS %/yr + 0.5 x mean IS %/yr of its one-parameter neighbours; eligible needs >= 30 IS trades.
Pick max score. OOS run once for all configs (plateau needs it) but only the pick is judged.

## Controls
- Random entry: 300 draws; each draw replaces every OOS pick trade by an entry on a random OOS session for the same
  underlying with a random direction, same structure and exits, run through allocate(); p = share of draws with
  net >= actual.
- Plateau: share of one-parameter neighbours of the pick with OOS net > 0.

## Pass bar (all)
OOS >= +10%/yr, OOS PF >= 1.3, OOS win >= 55%, >= 30 OOS trades, random p < 0.05, IS net > 0, plateau >= 60%.
NEAR_MISS: OOS net > 0 and >= 3 of these. Else FAIL. Equity cost sensitivity n/a (options only); also report 2x slippage.
