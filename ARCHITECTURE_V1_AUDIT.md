# Architecture V1 Audit
Generated: 2026-08-10

## System Overview
NSE swing trading dashboard. ₹3L capital, max 5 positions.
Python 3.9 minimum. Streamlit V1 on port 8501.

## Module Inventory

### UI Layer (do not embed business logic here)
| File | Lines | Role |
|------|-------|------|
| dashboard.py | 5880 | Main Streamlit app — 13 tabs |
| tab_market_intel.py | 781 | Market Intelligence tab |
| tab_intraday.py | 430 | Intraday Entry tab |
| tab_alerts.py | 573 | Alerts tab |
| ui_components.py | 920 | Reusable HTML/CSS components |

### Business / Trading Logic (protected — do not modify formula)
| File | Lines | Role |
|------|-------|------|
| opportunity_finder.py | 956 | Scan universe, score opportunities |
| technical.py | 359 | EMA, RSI, MACD, ADX, volume indicators |
| pretrade_check.py | 611 | 7-point pretrade checklist |
| exit_signals.py | 382 | Exit signal generation (STOP HIT → EXIT NOW only) |
| screener.py | 288 | Morning screener wrapper |
| screener_in.py | 244 | Intraday screener |
| risk.py | 232 | Risk calculations |
| regime.py | 185 | Market regime (BULL/SIDEWAYS/BEAR) |
| breadth.py | 270 | Market breadth (VIX, sector returns) |
| strategy_report.py | 209 | Strategy performance report |
| reentry_signals.py | 211 | Re-entry detection |
| context_engine.py | N/A | (see intraday_entry) |

### Market Data Layer (one source of truth)
| File | Lines | Role |
|------|-------|------|
| market_data.py | 783 | Angel One primary → yfinance fallback |
| market_status.py | 144 | NSE trading hours + holidays (authoritative) |
| market_data_service.py | 210 | PriceData/MarketStatus objects |
| angel_instruments.py | 267 | Angel One instrument mapper |
| broker_auth.py | 107 | Angel One auth |
| fetch.py | 316 | HTTP fetch utilities |
| price_fetcher.py | 130 | Price fetcher |
| nse_holidays.py | 183 | NSE holiday list |

### Sector / Market Intelligence
| File | Lines | Role |
|------|-------|------|
| sector_rotation.py | 751 | Sector scoring + RRG calculation |
| sector_engine.py | 425 | Unified sector compute (SectorResult dataclass) |
| sector_leaders.py | 425 | Leader stock ranking |
| rotation_advisor.py | 522 | Rotation recommendations |

### Portfolio / Holdings
| File | Lines | Role |
|------|-------|------|
| notify.py | 1728 | Holdings (HOLDINGS_META), alerts, email |
| holdings_advisor.py | 549 | Holdings action recommendations |
| portfolio.py | 141 | Capital/portfolio utilities |
| drawdown.py | 196 | Drawdown tracking + alert levels |
| learning.py | 330 | Trade lessons + today's lesson |
| charges.py | 161 | Brokerage charge calculator |

### Paper Trading Engine
| File | Lines | Role |
|------|-------|------|
| paper_engine.py | 1132 | Full paper trading: positions, P&L, signals |
| paper_scheduler.py | 804 | Morning/EOD scheduler for paper |
| paper_analytics.py | 690 | Performance analytics |
| paper_risk.py | 805 | Risk management for paper |
| paper_qa_report.py | 279 | QA report |

### Persistence / Data
| File | Lines | Role |
|------|-------|------|
| journal.py | 578 | SQLite swing_journal.db (live trades) |
| snapshot.py | 597 | Screener snapshot persistence |
| replay.py | 586 | Backtest/replay engine |
| backtest.py | 225 | Historical backtest |

### Decision / Planning
| File | Lines | Role |
|------|-------|------|
| decision_engine.py | 651 | Market decision + capital allocation |
| plan_engine.py | 928 | Morning plan synthesis |
| entry_report.py | 1648 | Entry confirmation + zone analysis |

### Scheduling
| File | Lines | Role |
|------|-------|------|
| main.py | 819 | Main scheduler (APScheduler) |
| automate.py | 354 | Automation jobs |
| install_schedule.py | 234 | Schedule installer |
| daily_health.py | 302 | Daily health checks |
| eod_report.py | 536 | End-of-day report |
| morning_brief.py | 452 | Morning brief generator |
| weekly_review.py | 901 | Weekly review |
| weekly_audit.py | 334 | Weekly audit |

### Configuration
| File | Lines | Role |
|------|-------|------|
| config.py | 750 | CAPITAL, MAX_POSITIONS, MIN_SCORE, RISK_PER_TRADE_PCT |
| credentials.py | 50 | Angel One credentials |
| trading_mandate.py | 157 | Trading rules/mandate |
| intraday_weights.py | 35 | Intraday scoring weights |

### Misc/Support
| File | Lines | Role |
|------|-------|------|
| broker.py | 1364 | Broker abstraction (live/semi/paper) |
| broker_safety.py | 513 | Kill switch + daily risk limits |
| mf_tracker.py | 220 | Mutual fund portfolio tracker |
| ipo.py | 367 | IPO watchlist |
| corp_actions.py | 339 | Corporate actions |
| intraday_entry.py | 544 | Intraday entry signals |
| intraday_alert.py | 634 | Intraday alert engine |
| universe.py | 396 | Symbol universe (2387 symbols) |

## Database Schema

### swing_journal.db
```
trades: id, symbol, entry_date, entry_price, stop_loss, target_1, target_2,
        shares, status (OPEN/CLOSED), setup_type, score, risk_taken,
        exit_price, exit_reason, pnl, pnl_pct, r_multiple
```

### paper_trading.db
```
paper_positions: id, symbol, entry_date, entry_price, stop_loss, target_1,
                 shares, shares_open, sector, score, position_value,
                 last_price, unrealised_pnl, status (OPEN/CLOSED)
paper_portfolio: id, cash, equity_value, total_value, total_pnl, n_positions
paper_signals: id, symbol, score, action, signal_date, executed
```

## JSON Persistence
| File | Purpose |
|------|---------|
| sector_rotation_history.json | Historical sector rotation |
| intraday_active.json | Today's active intraday signals |
| intraday_log_YYYY-MM-DD.json | Daily intraday log |
| intraday_signals_YYYY-MM-DD.json | Daily signals |
| intraday_universe.json | Intraday symbol universe |
| universe_cache.json | Screener universe cache |
| watchlist_ipo.json | IPO watchlist |

## Known Issues (from incident history)
1. ~~Nested @st.cache_data deadlock~~ — FIXED (2026-08-10)
2. ~~_load_entry triggering 2000-symbol scan~~ — FIXED (2026-08-10)
3. ~~LIVE status showing on weekends~~ — FIXED (market_status.py)
4. ~~Sector downloads running on every rerender~~ — FIXED (cache TTL=1800s)
5. ~~False EXIT NOW alerts from stale cache~~ — FIXED (60s TTL, hard guard)

## Data Flow (Home Tab)
```
Browser request
  → Streamlit server
  → with st.spinner("Loading market data…")
  → _load_market() [cache 300s]
      → get_market_decision() [~3s, yfinance Nifty]
      → get_capital_allocation()
  → st.tabs() rendered
  → with tab_home: with st.spinner("Loading home dashboard…")
  → _load_home() [cache 300s]
      → ThreadPoolExecutor(4):
          → get_market_decision() [2s]
          → get_all_holdings_actions() [5s, Angel One]
          → get_breadth_data() [4s, yfinance]
          → get_todays_lesson() [0s]
      → run_exit_signals() [2s, Angel One → yfinance]
      → get_portfolio_health()
      → get_capital_allocation()
      → build_ai_summary()
      → get_todays_plan()
  → Home content rendered (~12s cold, ~0.1s cached)
```

## V2 Migration Plan
See MIGRATION_PLAN.md

## Tests
- tests/test_core.py: 89 tests
- tests/test_dashboard.py: 123 tests  
- Total: 212/212 passing (baseline 2026-08-10)
