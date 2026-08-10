---
applyTo: "notify.py,portfolio.py,holdings_advisor.py,paper_engine.py"
---
# Portfolio & P&L Guardian

## Live journal positions (swing_journal.db → trades table):
MANCREDIT qty=100 entry=245.95 stop=217.00 target1=282.95
FSL qty=80 entry=284.92 stop=259.00 target1=309.00
APOLLO qty=50 entry=406.70 stop=380.00
JLHL qty=100 entry=317.45 stop=299.25 target1=342.25 target2=369.00

## Paper portfolio (paper_trading.db): 9 positions, ₹10L capital
Cash: ₹161,062 | Equity: ₹841,270 | Total: ₹1,002,332 | P&L: +₹2,332

## MF portfolio (notify.py → HOLDINGS_META): 8 holdings
ANANTRAJ, AZAD, PARAS, RADICO, RELIANCE, BSE, HFCL, COALINDIA
Total deployed: ₹199,023

## Rules:
- MF portfolio must survive all migrations — it lives in notify.py HOLDINGS_META dict
- CMP must come from market_data.py (Angel One → yfinance), never hardcoded
- MTM = (current_price - entry_price) × shares
- Capital allocation: holdings_deployed MUST be passed to get_capital_allocation()
- Never display stale P&L without showing data age
- Cash balance = CAPITAL - sum(entry_price × shares for open trades) - holdings_deployed
