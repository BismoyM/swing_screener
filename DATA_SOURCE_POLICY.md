# Data Source Policy

## Live Prices
Source: market_data.py → Angel One (primary) → yfinance (fallback)
Never hardcode prices. Never use stale cache >5 min for live prices.

## Market Status  
Source: market_status.py exclusively. Never hardcode "LIVE".

## Open Trades
Source: ~/swing_screener_journal.db → trades table WHERE status="OPEN"

## Paper Positions
Source: ~/swing_paper_trading.db → positions table WHERE status="OPEN"

## MF Holdings
Source: notify.py → HOLDINGS_META dict. Key: 'allocated' (not 'invested').

## Opportunities / Screener
Source: scan_snapshots table in ~/swing_screener_journal.db
Never call get_top_opportunities(n=None) — triggers 2000-symbol full scan.
Always use get_top_opportunities_from_snapshot().

## Sector Data
Source: sector_engine.py (in-memory cache, TTL=20min) → yfinance sector ETFs

## Market Breadth
Source: breadth.py → yfinance (VIX, Nifty, sector ETFs)
