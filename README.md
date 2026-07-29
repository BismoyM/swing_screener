# NSE Swing Screener

A personal swing trading platform for the Indian equity market (NSE). Built for a ₹3L capital base, max 5 concurrent positions, 1% risk per trade.

Screens 300+ NSE stocks, scores candidates on technical and fundamental criteria, manages an active trade journal with R-multiple tracking, and generates a pre-market morning brief every trading day.

---

## What It Does

| Module | Purpose |
|---|---|
| Morning brief | Pre-market summary — drawdown status, exit signals, open positions, sizing rules |
| Screener | Scores stocks 0–100 across technical (60 pts), fundamental (25 pts), and market (15 pts) criteria |
| Journal | SQLite trade log with P&L, R-multiples, setup classification, expectancy tracking, edge analytics |
| Pre-trade check | Go/No-Go checklist before entering any new position |
| Exit signals | Daily EXIT NOW / WATCH / HOLD verdicts for open trades |
| Weekly review | Benchmark comparison, STCG tax estimate, setup breakdown, learning summary |
| Opportunity finder | Top 3 live swing setups from a 50-stock curated universe |
| Chart patterns | VCP, EMA Pullback, Cup & Handle, Darvas Box — quality score independent from screener score |
| Corporate events | Earnings/dividend date check per candidate — WAIT if ≤2 days, CAUTION if ≤7 days |
| News sentiment | Google News RSS keyword analysis — Positive / Neutral / Negative per candidate |
| Sector rotation | Nifty 8 sector indices — 1M/3M returns, ↑↑/↑/→/↓/↓↓ classification |
| Sector ranking | Candidate rank within its sector (e.g. IT 2/8) |
| Scheduled delivery | 5 automated reports via cron — email every trading day |

---

## Quick Start

```bash
# Full screener email (197 stocks, all Phase 2 enrichments)
python3 notify.py

# Daily morning brief (run before 9:15 AM)
python3 morning_brief.py

# Screen the full universe
python3 main.py

# Screen a sector
python3 main.py --sector defence
python3 main.py --sector pharma --fast

# Pre-trade check before entering a position
python3 pretrade_check.py AZAD

# Log a new trade
python3 journal_cli.py add AZAD 1838 --stop 1782 --shares 15 --setup-type BREAKOUT

# Close a trade
python3 journal_cli.py close 3 1920 --reason T1 --lesson "Should have held to T2"

# Journal stats with R-multiple analytics
python3 journal_cli.py stats

# Weekend review (Saturday / Sunday)
python3 weekly_review.py

# Top 3 live opportunities
python3 opportunity_finder.py

# Manually trigger any scheduled report
python3 automate.py screener
python3 automate.py morning
python3 automate.py entry
python3 automate.py eod
python3 automate.py weekly

# Install / manage cron jobs
python3 install_schedule.py           # install all 5 jobs
python3 install_schedule.py --status  # show installed jobs
python3 install_schedule.py --remove  # uninstall
```

---

## Capital Rules

| Rule | Value |
|---|---|
| Total capital | ₹3,00,000 |
| Risk per trade | 1% = ₹3,000 max loss |
| Max positions | 5 concurrent |
| Targets | T1 = 1.5R (40%), T2 = 2.5R (40%), T3 = 4R (trail 20%) |
| Stop placement | ATR × 1.5 from entry |

---

## Scoring System

Stocks are scored on a 100-point scale:

- **Technical (60 pts)** — EMA alignment, RSI zone, ADX trend strength, MACD momentum, Bollinger Band position, volume surge
- **Fundamental (25 pts)** — ROE, ROCE, debt/equity, EPS growth, promoter holding
- **Market (15 pts)** — Nifty 50 regime, sector momentum

Minimum score to qualify: 50. Set in `config.py`.

---

## Running Tests

```bash
# Install pytest once
pip3 install pytest

# Run the full test suite (89 tests, ~60s)
python3 -m pytest tests/ -v

# Run just one section
python3 -m pytest tests/test_core.py::TestAddRsi -v
```

Tests cover pure-function modules only — no network calls, SQLite mocked where needed.

| Section | Module(s) | Tests |
|---|---|---|
| Risk | `risk.py` | 18 |
| Indicators | `technical.py` | 22 |
| Drawdown | `drawdown.py` | 7 |
| Patterns base | `patterns/base.py` | 6 |
| Stage analyzer | `patterns/stage.py` | 5 |
| EOD formatter | `eod_report.py` | 9 |
| Entry logic | `entry_report.py` | 10 |
| Position sizing | `opportunity_finder.py` | 3 |

---

## Documentation

| Document | Contents |
|---|---|
| [ARCHITECTURE.md](ARCHITECTURE.md) | Module dependency graph, data flow, design rules |
| [DECISIONS.md](DECISIONS.md) | Why the code is the way it is — 14 architecture decision records |
| [CHANGELOG.md](CHANGELOG.md) | Version history |
| [ROADMAP.md](ROADMAP.md) | Planned features by version |
| [docs/INSTALL.md](docs/INSTALL.md) | Setup and dependencies |
| [docs/USER_GUIDE.md](docs/USER_GUIDE.md) | Full usage guide for every command |
| [docs/TRADING_RULES.md](docs/TRADING_RULES.md) | Trading discipline and risk rules |
| [docs/STRATEGIES.md](docs/STRATEGIES.md) | Setup types and entry/exit strategy |
| [docs/DATABASE.md](docs/DATABASE.md) | Journal schema and data dictionary |
| [docs/API.md](docs/API.md) | Module function reference |

---

## Project Structure

```
swing_screener/
├── morning_brief.py       Orchestrator — daily pre-market brief
├── main.py                Full screener pipeline runner
├── config.py              All tuneable constants (capital, thresholds, watchlist)
├── journal.py             SQLite persistence — CRUD only
├── journal_cli.py         CLI for journal management
├── decision_engine.py     Capital allocation and portfolio health
├── screener.py            Full NSE stock screener
├── opportunity_finder.py  Top 3 live swing setups
├── pretrade_check.py      Go/No-Go before entering a trade
├── exit_signals.py        Daily exit verdicts for open trades
├── weekly_review.py       Weekend performance review
├── drawdown.py            Equity curve and drawdown tracking
├── risk.py                Position sizing and stop loss calculator
├── regime.py              Nifty 50 market regime classifier
├── breadth.py             Market breadth — VIX, A/D, sector
├── technical.py           Indicator calculations (EMA, RSI, ATR, MACD, BB)
├── patterns.py            Candlestick and breakout pattern detection
├── fetch.py               Data collection (yfinance, NSE APIs)
├── portfolio.py           Holdings analysis and sector allocation
├── report.py              Formatted output generation
├── notify.py              Email and Telegram delivery + screener email builder
├── news_sentiment.py      Google News RSS sentiment per candidate
├── sector_rotation.py     Nifty sector index 1M/3M momentum
├── eod_report.py          End-of-day MTM P&L and watchlist movers
├── entry_report.py        9:50 AM entry zone confirmation (IN ZONE / CHASING / SKIP)
├── automate.py            Scheduled report orchestrator (5 subcommands)
├── install_schedule.py    Cron job installer / remover
├── learning.py            Daily trading concept rotation (21 lessons)
├── backtest.py            Signal backtesting
├── holdings_advisor.py    Long-term portfolio action labels
├── screener_in.py         Screener.in fundamental data scraper
├── ipo.py                 IPO GMP tracking and Apply/Avoid verdict
├── patterns/              Chart pattern detectors (VCP, EMA Pullback, Cup & Handle, Darvas Box)
├── ARCHITECTURE.md        Modular design rules and dependency graph
└── docs/                  Extended documentation
```

---

## Automated Schedule

5 reports delivered by email every trading day (cron — activate with `python3 install_schedule.py`):

| Time | Report |
|---|---|
| 8:30 AM Mon–Fri | Morning Brief |
| 9:00 AM Mon–Fri | NSE Screener (197 stocks, full email) |
| 9:50 AM Mon–Fri | Entry Confirmation (zone check per opportunity) |
| 3:40 PM Mon–Fri | EOD Review (MTM P&L, stop/target alerts) |
| 9:00 AM Saturday | Weekly Review |

---

---

## Dashboard

```bash
python3 -m streamlit run dashboard.py --browser.gatherUsageStats false
```

8 tabs with complete feature parity to all email reports:

| Tab | Content |
|---|---|
| **Home** | AI summary, today's plan, risk warnings, exit signals, lesson, capital allocation, portfolio health |
| **Market** | Regime, VIX, breadth, sector returns, holdings review, drawdown |
| **Screener** | All opportunities with score filter, setup filter, symbol search, expandable per-stock cards |
| **Entry** | 9:50 AM zone check — ENTRY READY / WAIT / WATCH groups, overall GO/NO_GO signal |
| **Portfolio** | Open positions, live MTM P&L, watchlist movers, tomorrow's action plan |
| **Journal** | Equity curve, trade log, setup breakdown, streaks, weekly review, STCG tax estimate |
| **IPO** | Open IPOs, GMP, Apply/Avoid verdict, recent listings |
| **System** | Health status, API failures, cron schedule, cache info |

---

*Version 5.4 — July 2026*
