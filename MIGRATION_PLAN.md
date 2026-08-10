# V2 Migration Plan
Branch: feature/v2-react-fastapi

## Guiding Principle
V1 NEVER breaks. V2 is additive. Both run simultaneously.

## Phase 1 — Scaffold (IN PROGRESS)
- [x] Create feature/v2-react-fastapi branch
- [x] Create Copilot skill files (.github/instructions/)
- [x] Create Claude skill files (.claude/)
- [ ] FastAPI backend scaffold (backend/)
- [ ] React/Next.js frontend scaffold (frontend/)
- [ ] API spec (API_SPEC.md)

## Phase 2 — Data API
- [ ] GET /api/market-status
- [ ] GET /api/portfolio — live trades from swing_journal.db
- [ ] GET /api/paper-portfolio — paper positions
- [ ] GET /api/holdings — MF holdings from notify.py
- [ ] GET /api/capital-allocation
- [ ] GET /api/breadth

## Phase 3 — Page Migration Order
1. Home dashboard (market regime, positions, exits, capital)
2. Portfolio (live trades, paper, holdings, drawdown)
3. Screener (morning screener, opportunity list)
4. Market Intelligence (sector rotation, leader stocks)
5. Entry (entry confirmation, pretrade)
6. Alerts + Intraday
7. Paper Trading
8. System + Scheduler

## Phase 4 — Feature Parity
- [ ] All V1 filters work in V2
- [ ] All V1 exports work in V2
- [ ] Charts render correctly
- [ ] Mobile responsive (V1 has none)

## Phase 5 — Cutover
- [ ] Load test: V2 handles same concurrency as V1
- [ ] 212 V1 tests still pass
- [ ] V2 has ≥ equivalent test coverage
- [ ] Set V2 as default, keep V1 as /legacy

## Port Map
| Service | Port |
|---------|------|
| V1 Streamlit | 8501 |
| V2 FastAPI | 8000 |
| V2 Next.js | 3000 |
