# NSE AI Terminal

A dark, Bloomberg / TradingView–style **decision-support terminal** for NSE swing
trading. React frontend + FastAPI backend serving deterministic **demo data**
(no external services required). Built to the `design_guidelines.json` clinical
trading-terminal spec — dense grids, JetBrains Mono numerics, cyan/violet accents.

> ⚠️ **Decision-support tool. Not financial advice.** All data is simulated
> (`DEMO DATA`). A human must sign off before any capital is committed.

## Stack

| Layer     | Tech                                                                    |
| --------- | ----------------------------------------------------------------------- |
| Frontend  | React 18 (JSX, no TS) · Vite · Tailwind CSS · React Router · React Query |
| Charts/UI | Recharts · lucide-react · sonner · cmdk · Radix Dialog                   |
| Backend   | FastAPI · Uvicorn (Python 3.9+)                                          |
| Fonts     | Geist (UI) · JetBrains Mono (all numeric data)                           |

## Pages

- **Overview** — Command Center: AI Morning Brief, today's action, KPI cards
- **Market** — regime score, breadth, sector rotation, FII/DII flows
- **Screener** — 36-stock universe, sortable, sector filters, OUR EDGE signals
- **Stock Workspace** — price + volume chart, score breakdown, trade plan, checklist
- **Portfolio** — holdings, sector allocation donut, risk map
- **Paper Trading** — equity curve, open positions, live signal feed
- **AI Research** — LangGraph pipeline animation, transformation verdicts + score
- **Alerts** — exit/entry/risk/system notifications with acknowledge
- **System** — service health + data freshness
- Global command palette (`⌘K` / `Ctrl+K`)

## Getting started

### 1. Backend (port 8001)

```bash
cd backend
python3 -m venv venv
./venv/bin/pip install -r requirements.txt
./venv/bin/uvicorn server:app --reload --port 8001
```

Verify: `curl http://localhost:8001/api/home`

### 2. Frontend (port 3000)

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:3000

Both run with sensible defaults; copy `.env.example` → `.env` in each folder to
override (e.g. point the frontend at a different backend URL).

## Going to production

`backend/demo_data.py` is the single source of simulated data. To connect real
logic, swap each `demo_data.*` call in `backend/server.py` for an adapter to your
business modules (opportunity finder, regime detector, portfolio DB, paper engine,
research agent) and flip `DEMO_MODE=false`.
