# UI Data Architecture — Source-of-Truth Mapping

```
swing_screener (Streamlit + Python logic)   ← SOURCE OF TRUTH (read-only)
        │
        ▼
backend/live_bridge.py  (subprocess collector, offline-safe, cached 300s)
        │   transforms → getters (get_home/get_market/get_portfolio/get_paper/…)
        ▼
backend/server.py  (_live_or(live, demo) — live-first, truthful demo fallback)
        │   FastAPI /api/*
        ▼
frontend/src/lib/api.js  (axios endpoints)
        │   @tanstack/react-query hooks
        ▼
frontend/src/pages/*.jsx  (VISUALIZATION only — no business-logic recompute)
```

The frontend renders backend values. It does **not** re-implement `score_single()`, VIVEK/OUR/CONFLUENCE, SMA200, MIN_SCORE/OUR-EDGE, risk, portfolio, or paper rules.

## Screen → Endpoint → Backend Function → Source

| UI Screen | Endpoint | live_bridge getter → swing_screener source |
|---|---|---|
| Overview / Home | `GET /home` | `get_home` → decision_engine.get_capital_allocation + get_portfolio_health, market_status, opportunity_finder |
| Market | `GET /market` | `get_market` → market_status.get_market_status, regime, breadth snapshot |
| Screener | `GET /screener` | screener snapshot (opportunity_finder, MIN_SCORE=40, OUR-EDGE) |
| Stock Workspace | `GET /stock/:sym` | scoring/trade-plan snapshot (+ demo OHLC candles for chart shape) |
| Portfolio | `GET /portfolio` | `get_portfolio` → journal open trades + notify.HOLDINGS_META + get_stats (mirrors dashboard.py tab_portfolio "Command Center") |
| Paper Trading (6 sub-tabs) | `GET /paper-trading`, `/positions`, `/signals` | `get_paper` → paper_analytics (perf/monthly/sectors/setups/exits/signal_acc), paper_risk.get_portfolio_risk_summary, paper_engine (get_open_positions/get_recent_exits/daily_snapshots), rotation_advisor (rank_portfolio + get_rotation_recommendations); `/signals` → real `signals` table (read-only). All offline-safe; price_source labelled from market_status.is_live |
| Kill-switch | `GET /killswitch`, `POST /killswitch/toggle` | `get_killswitch` → broker_safety.KillSwitch.get_status (read) + terminal-local override (`killswitch_state.py`) |
| AI Research | `POST /research-agent/analyze` | `get_ai_research` → tab_research_agent.load_profiles (real concall evidence + citations) |
| Research Agent | `GET /research-agent/profiles` | `get_research_agent` → tab_research_agent.summarize_profiles |
| Alerts | `GET /alerts` | derived from screener top setups |
| System Health | `GET /system-health` | `get_system_health` → daily_health.get_health_report (snapshot/cron/paper/db/disk/replay/holiday/automation checks) |
| Top bar (all screens) | `GET /market` | market_status.session (label / is_live / data_age_str) |

## Key architectural guarantees
- `live_bridge` never calls platform functions that write/commit or hit the network (avoids `get_portfolio_state()`, `refresh_open_position_prices()`; uses direct read-only `SELECT` + snapshot reads + EOD `(close-entry)*shares`).
- Kill-switch toggling writes only a terminal-local `killswitch_state.json`; the platform KillSwitch is read but never mutated.
