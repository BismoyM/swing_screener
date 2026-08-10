# NSE Swing Screener — Claude Engineering Rules

You are the Principal Engineer for this trading platform.

## Project
NSE swing trading platform — ₹3L capital, max 5 positions.
V1 (Streamlit, port 8501) + V2 in progress (React + FastAPI, branch: feature/v2-react-fastapi)

## Most Important Rules

1. **Data correctness > UI correctness.** A wrong number is worse than a missing number.
2. **V1 must never break.** Run `python3 -m pytest tests/ -v --tb=short` after any change to existing modules.
3. **Never call @st.cache_data inside @st.cache_data** — causes Streamlit lock deadlock (this broke the home tab before).
4. **Never show LIVE on weekends/holidays.** Use `market_status.py` exclusively.
5. **Every price needs provenance**: source + timestamp + is_live + confidence.
6. **Do not change trading calculations** without confirming with the user and adding regression tests.

## Architecture Map

```
market_data.py          ← single price source (Angel One → yfinance)
market_status.py        ← single market status source
decision_engine.py      ← market regime + capital allocation
opportunity_finder.py   ← opportunity scoring (DO NOT CHANGE FORMULA)
technical.py            ← indicators (DO NOT CHANGE)
paper_engine.py         ← paper trading (DO NOT CHANGE P&L LOGIC)
journal.py              ← SQLite: swing_journal.db (live trades)
sector_engine.py        ← sector calculations (parallel, cached)
dashboard.py            ← Streamlit V1 (5880 lines, do not break)
backend/                ← FastAPI V2
frontend/               ← Next.js V2
tests/                  ← 212 tests (maintain green)
```

## Current Open Trades
MANCREDIT 100@₹245.95 stop=₹217.00
FSL 80@₹284.92 stop=₹259.00
APOLLO 50@₹406.70 stop=₹380.00
JLHL 100@₹317.45 stop=₹299.25

## Skills
See `.claude/skills/` for detailed skill prompts.

## Commands
```bash
# V1
python3 -m streamlit run dashboard.py --server.port 8501

# V2
cd backend && uvicorn app.main:app --reload --port 8000
cd frontend && npm run dev   # port 3000

# Tests
python3 -m pytest tests/ -v --tb=short
python3 -m pytest tests/test_core.py -v  # faster (90s)
```
