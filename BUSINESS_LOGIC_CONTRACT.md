# Business Logic Contract
DO NOT CHANGE any formula in this file without user approval + regression test.

## Capital & Position Sizing
- CAPITAL = ₹3,00,000
- MAX_POSITIONS = 5
- RISK_PER_TRADE_PCT = 2% of capital = ₹6,000 max risk per trade
- shares = floor(RISK_PER_TRADE / (entry_price - stop_loss))
- max_position_value = 40% of CAPITAL = ₹1,20,000

## Scoring — Opportunity Finder
Score 0-100 from components (weights in opportunity_finder.py):
- Technical score (trend, momentum, volume)
- Risk-reward score (target/stop ratio)
- Sector strength
- Market regime adjustment
MIN_SCORE = 65 to qualify for entry

## Scoring — Sector Engine
Formula in sector_engine.py (DO NOT CHANGE):
score = rs_ratio×0.35 + rs_momentum×0.20 + breadth×0.20 + vol×0.10 + breakout×0.10 + trend×0.05

## Exit Signals
exit_signals.py produces:
- EXIT NOW: price crossed stop_loss — immediate exit
- REVIEW: approaching stop or target
- HOLD: no action needed
Rule: STOP HIT triggers EXIT NOW unconditionally. No override.

## Pretrade Checklist (7 points)
pretrade_check.py: all 7 must pass to get BUY signal:
1. Market regime not BEAR
2. Sector not weak
3. Technical setup valid
4. Risk-reward ≥ 2:1
5. Capital available
6. Position limit not reached
7. No earnings within 5 trading days

## Paper Trading
paper_engine.py:
- Initial capital: ₹10,00,000
- Same sizing formula as live
- P&L = (exit_price - entry_price) × shares
- Unrealised P&L = (current_price - entry_price) × shares_open
- R-multiple = realised_pnl / initial_risk

## Market Regime
regime.py: BULL / SIDEWAYS / BEAR based on:
- Nifty 50-day EMA slope
- Breadth (% stocks above 50-day MA)
- VIX level

## Data Sources (hardcoded policy)
- Live prices: market_data.py → Angel One first, yfinance fallback
- Market status: market_status.py (never hardcode)
- Historical OHLCV: yfinance (via fetch.py)
- Holdings/Positions: SQLite swing_journal.db

## Holdings (notify.py HOLDINGS_META)
Key: `allocated` (entry_price × shares) — NOT `invested`
Total: ₹1,99,023 across 9 stocks (ANANTRAJ, AZAD, BSE, HFCL, PARAS, RADICO, RELIANCE, SBCL, TITAN)
holdings_deployed = sum(m['allocated'] for m in HOLDINGS_META.values())
Cash = CAPITAL - live_deployed - holdings_deployed = ₹300,000 - ₹99,469 - ₹199,023 ≈ ₹1,508 free

## Verified Numbers (as of 2026-08-10)
- Live trades deployed: ₹99,469 (4 positions)
- MF holdings deployed: ₹1,99,023 (9 holdings)
- Paper portfolio: ₹9,96,984 total (-₹3,016 P&L)
- Paper cash: ₹2,52,976 | Paper equity: ₹7,44,008
