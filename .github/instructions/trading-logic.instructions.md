---
applyTo: "opportunity_finder.py,technical.py,pretrade_check.py,exit_signals.py,risk.py,paper_engine.py,replay.py,intraday_entry.py,intraday_alert.py"
---
# Trading Logic Guardian

Protect all trading behaviour. Never change strategy accidentally.

## Protected logic (do not change without explicit confirmation):
- Opportunity scoring formula (opportunity_finder.py)
- Technical indicator calculations (technical.py)
- Pretrade checks (pretrade_check.py)
- Exit signal logic — only STOP HIT → EXIT NOW (EMA21/RSI/MACD → WATCH only)
- Risk per trade = CAPITAL × RISK_PER_TRADE_PCT / 100 (config.py)
- Position sizing = risk_amount / (entry - stop)
- Paper P&L = (last_price - avg_cost) × shares_open
- Stop-loss and target levels

## Before modifying any trading calculation:
1. Find existing tests
2. Record current output for test cases
3. Determine if behaviour is actually wrong
4. Document old vs new rule
5. Add regression test
6. Compare old/new results on existing data

## EXIT SIGNAL RULES:
- STOP HIT (price ≤ stop × 1.01 buffer) → EXIT NOW only
- EMA21 cross, RSI overbought, MACD flip, time-stop → WATCH only
- Never suppress EXIT NOW if stop is genuinely hit
