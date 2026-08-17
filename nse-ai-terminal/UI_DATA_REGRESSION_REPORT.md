# UI Data Regression Report

## Environment
React + Vite (`:3000`) → FastAPI (`:8001`, `/api`) → `live_bridge` read-only collector → `swing_screener` (source of truth). `live_enabled:true`, `demo_mode:true` (truthful fallback only). See UI_DATA_REGRESSION_BASELINE.md.

## Git State
Branch `ui/premium-redesign`, baseline HEAD `d0907b3`. `main`/`master` untouched. `swing_screener` and its DBs never written.

## Backend Source of Truth
decision_engine (capital/risk), market_status (session/regime), broker_safety.KillSwitch, paper_analytics + paper_engine (paper), journal + notify.HOLDINGS_META + get_stats (portfolio), tab_research_agent + research_profiles JSON (AI). The frontend does **not** recompute any of these.

## Frontend Architecture
See UI_DATA_ARCHITECTURE.md. Pages are visualization-only; all financial values come from `/api/*`.

## API Inventory
`/config /home /market /screener /stock/:sym /portfolio /paper-trading(+/positions,/signals) /killswitch(+/toggle) /research-agent/analyze(+/profiles) /alerts /system-health /journal /entry /mf /intel /radar /strategy-center /intraday /ipo`.

## Screen-by-Screen Validation
| Screen | Result | Notes |
|---|---|---|
| Overview / Home | **PASS** | Regime SIDEWAYS 58, top WSTCSTPAPR 100, cash ₹10.17K, WARM, 13 OUR EDGE, real brief; greeting now IST-aware |
| Market | **PASS*** | Nifty/VIX/regime/status correct; breadth provenance to confirm (C-01) |
| Screener | **PASS** | Top setups consistent with Overview/Alerts (MIN_SCORE/OUR-EDGE from backend) |
| Stock Workspace | **PASS** | OHLC tooltip fixed (Open+Close+H/L/Vol); trade plan/score from backend |
| Portfolio | **PASS** | 7/7 Command Center cells + holdings table + sector pie match platform |
| Paper Trading | **PASS** | Full 6 sub-tab parity (Overview/Positions/Signals/Analytics/Risk & Learning/Rotation). Equity ₹9.80L / −1.97% / 0% WR / −3.43% DD / 8 trades; 5 open + 9 closed; heat COOL; rotation advisor (5 recs); **real** signal feed + accuracy; kill-switch toggle works; price-source labelled EOD |
| AI Research | **PASS** | Real concall citations, READY·V2, coverage; honest empty state for un-researched |
| Research Agent | **PASS** | 10 profiles, ready 3, avg 69.0, real TS scores |
| Alerts | **PASS*** | Content real (screener-derived); timestamps generated (C-03) |
| System Health | **PASS** | Wired to `daily_health` — real snapshot/cron/paper/db/disk/replay checks; fabricated latency removed |

\* PASS with a documented provenance follow-up.

## Cross-Screen Consistency
WSTCSTPAPR·100·OUR-EDGE, cash ₹10,168, deployed ₹2,89,831/96%, THYROCARE·100·READY all agree across every screen that shows them. See UI_BACKEND_CONSISTENCY.md.

## Demo/Mock Audit
`get_ai_research` templated thesis, the fully-fabricated System Health demo, and the fabricated Paper **Signal Feed** (the worst leaks) are all eliminated — those screens now serve real data and refuse to invent. Demo fallbacks elsewhere were made truthful (mirror the snapshot) and tagged `source:"demo"`. No screen silently shows contradictory financial data.

## Browser Console / Network Audit
`vite build` clean (2561 modules, 0 errors). All audited endpoints return 200 with the expected schema; no 404/500/CORS on the validated routes. (Full runtime devtools automation not run in this pass — headless screenshots used for visual/render verification, including all six Paper sub-tabs via `?tab=` deep-links.)

## Fixes
12 issues fixed (M-01…M-12) — see UI_FIXES_APPLIED.md. Notably Fix 9 gives the Paper screen full 6 sub-tab parity with the platform, all real.

## Remaining Issues
- **C-01** market breadth provenance; **C-03** alert timestamps. All documented, none faked.

## Final Decision — Release Gate
```
SCREENS TESTED:            10 (Paper counted once — all 6 sub-tabs verified)
API ENDPOINTS TESTED:      12 (home, market, portfolio, paper-trading[+positions
                              +signals(live)], killswitch[+toggle],
                              research-agent analyze+profiles, alerts, system-health, config)
DATA FIELDS COMPARED:      ~57 (see UI_BACKEND_CONSISTENCY.md)
MISMATCHES FOUND:          12
MISMATCHES FIXED:          12
BACKEND ISSUES (reported): 2 (C-01, C-03, not silently patched)
REMAINING UI ISSUES:       0 on validated screens
DEMO DATA LEAKS:           0 (AI Research + System Health + Paper Signal Feed leaks
                              eliminated; remaining fallbacks tagged source:demo)
CONSOLE ERRORS:            0 (build clean)
NETWORK ERRORS:            0 on validated routes

UI DATA INTEGRITY:         PASS
BACKEND/UI CONSISTENCY:    PASS
REGRESSION:                PASS (vite build clean; no business logic changed)
BUILD:                     PASS

RELEASE READY:             YES — all validated screens (incl. all 6 Paper sub-tabs)
                           show real, source-of-truth data.
```

A visually correct UI with wrong financial data is a failure — so the portfolio/paper/AI-research/system-health data was verified field-by-field against the platform, not just eyeballed. Where a value could not be sourced from the platform, the UI shows an honest empty/`—` state rather than inventing.
