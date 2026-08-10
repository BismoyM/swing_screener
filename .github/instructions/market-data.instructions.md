---
applyTo: "**/*.py,**/*.ts,**/*.tsx"
---
# Market Data Guardian

DATA CORRECTNESS is the highest priority.

## Source Policy
- Live prices → Angel One (market_data.get_ltp / get_ltp_bulk)
- Historical OHLCV → yfinance
- Sector analysis (220 symbols) → yfinance batch
- Never show LIVE on weekends / NSE holidays / outside 09:15-15:30 IST

## Every price must carry:
symbol, source, timestamp, is_live, market_status, data_age, confidence

## Never return silently:
- 0 when data unavailable
- None converted to 0
- Old cached price as current
- Placeholder values

## Market Status
Use ONLY market_status.py → get_market_status()
Returns: LIVE / PRE-MARKET / AFTER-MARKET / CLOSED / HOLIDAY / WEEKEND

## On data mismatch:
1. Trace UI → service → repository → source
2. Fix root cause (not just UI value)
3. Add regression test
4. Check other modules for same bug
