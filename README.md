# Swing Screener

A personal swing trading platform for the Indian equity market (NSE). Built for a ₹3L capital base, max 5 concurrent positions, 1% risk per trade.

Screens 300+ NSE stocks, scores candidates on technical and fundamental criteria, manages an active trade journal with R-multiple tracking, runs simulated swing and intraday paper portfolios, and generates a pre-market morning brief every trading day.

The platform's front-end is the **React + FastAPI web dashboard** (`nse-ai-terminal/`), which reads the same Python engines as the CLI reports and cron jobs — no business logic is duplicated. A Streamlit dashboard was previously the source of truth; it has been decommissioned now that the terminal covers every tab (see [Dashboards](#dashboards)).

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
| Paper trading | Simulated swing portfolio — screener- and alert-driven fills, live MTM, day P&L, analytics |
| Intraday | Separate intraday paper engine with its own capital allocation and alert-driven entries |
| Alerts | Volume / price breakout alerts — surfaced live and fed into paper trading |
| Market intel | Macro, FII/DII, index and events intelligence panel |
| Multibagger radar | Long-term compounder discovery and internal conviction scoring |
| Research agent | AI-assisted deep research and disclosure evidence per candidate |
| Market structure (SMC) | BOS / CHoCH / order blocks / FVG / liquidity read — analysis only, not a signal |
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

# Paper trading (simulated swing portfolio)
python3 paper_scheduler.py scan     # scan for signals and fill paper trades
python3 paper_scheduler.py status   # open paper positions + day P&L
python3 paper_scheduler.py eod      # end-of-day paper reconciliation

# Intraday paper engine
python3 intraday_paper_runner.py scan       # intraday signal scan
python3 intraday_paper_runner.py monitor    # monitor open intraday positions
python3 intraday_paper_runner.py squareoff  # square off at session end
python3 intraday_paper_runner.py status     # intraday paper status

# Market-structure (SMC) read — open positions, or pass symbols
python3 smc.py
python3 smc.py RELIANCE TCS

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

# Run the full test suite (641 tests across 26 files, ~2 min)
python3 -m pytest tests/ -v

# Run just one section
python3 -m pytest tests/test_core.py::TestAddRsi -v
```

Tests cover pure-function modules and dashboard rendering — no live network calls, SQLite mocked where needed.

| Area | Test file(s) | Tests |
|---|---|---|
| Dashboard rendering | `test_dashboard.py` | 123 |
| Core — risk, indicators, drawdown, patterns, EOD, entry | `test_core.py` | 89 |
| Research agent | `test_research_agent.py` | 48 |
| Multibagger radar (engine + UI) | `test_multibagger_radar*.py` | 66 |
| LangChain / NIM layer | `test_langchain_nim.py` | 28 |
| Multibagger research agent | `test_multibagger_research_agent.py` | 26 |
| Outcome engine | `test_outcome_engine.py` | 24 |
| Daily / disclosure engines | `test_daily_engine.py`, `test_disclosure_evidence.py` | 44 |
| … + 15 more files | | balance |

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
├── paper_engine.py        Simulated swing paper-trading portfolio (fills, MTM, P&L)
├── paper_scheduler.py     Paper trading scan / status / EOD runner
├── intraday_paper_engine.py   Intraday paper portfolio (isolated capital allocation)
├── intraday_paper_runner.py   Intraday scan / monitor / squareoff runner
├── intraday_alert.py      Intraday volume / price breakout alerts
├── smc.py                 Smart-Money-Concepts structural read (BOS/CHoCH/OB/FVG/liquidity)
├── sector_engine.py       Unified sector momentum engine
├── sector_leaders.py      Leading stocks within each sector
├── pead_screener.py       Post-earnings-announcement-drift screener
├── reentry_signals.py     Re-entry setups for prior winners
├── multibagger_pipeline.py       Long-term compounder discovery pipeline
├── multibagger_research_agent.py AI research agent for radar candidates
├── mf_tracker.py          Mutual fund holdings tracker
├── patterns/              Chart pattern detectors (VCP, EMA Pullback, Cup & Handle, Darvas Box)
├── tests/                 Pytest suite (641 tests)
├── nse-ai-terminal/       React + FastAPI web dashboard (mirrors the Streamlit app)
│   ├── backend/           FastAPI app (server.py) + live_bridge.py to the Python engines
│   └── frontend/          Vite + React UI — one page per Streamlit tab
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

## Dashboards

The **React + FastAPI terminal** is the front-end. It reads the same Python
engines as the CLI reports, so live numbers match.

> **Streamlit is decommissioned.** `dashboard.py` and its `tab_*.py` modules are
> retained for reference, but the dashboard is no longer registered in
> `self_healing.py` and no longer runs on :8501. All 17 tabs have terminal
> equivalents (52-week → Levels52W, alerts → Alerts, intraday → Intraday,
> market intel → Intel, multibagger radar → Radar, research agent →
> ResearchAgent). Note that `tab_multibagger_radar.py` and `tab_research_agent.py`
> are still **imported in production** by `automate.py`, `radar_cache.py` and the
> terminal backend — do not delete them.

<details>
<summary>Legacy Streamlit tab reference (no longer served)</summary>

```bash
python3 -m streamlit run dashboard.py --browser.gatherUsageStats false
```

17 tabs covering every email report plus live paper trading, alerts, and research:

| Tab | Content |
|---|---|
| **Home** | AI summary, today's plan, risk warnings, exit signals, lesson, capital allocation, portfolio health |
| **Market** | Regime, VIX, breadth, sector returns, holdings review, drawdown |
| **Screener** | All opportunities with score filter, setup filter, symbol search, expandable per-stock cards |
| **Entry** | 9:50 AM zone check — ENTRY READY / WAIT / WATCH groups, overall GO/NO_GO signal |
| **Portfolio** | Open positions, live MTM P&L, watchlist movers, tomorrow's action plan |
| **MF** | Mutual fund holdings and tracking |
| **Journal** | Equity curve, trade log, setup breakdown, streaks, weekly review, STCG tax estimate |
| **IPO** | Open IPOs, GMP, Apply/Avoid verdict, recent listings |
| **Paper** | Simulated swing portfolio — positions, live MTM, day P&L, fill analytics |
| **Intel** | Macro, FII/DII, index and events intelligence |
| **Intraday** | Intraday paper engine — positions, alert-driven entries, square-off |
| **Alerts** | Live volume / price breakout alerts |
| **System** | Health status, API failures, cron schedule, cache info |
| **Research** | Research tools and disclosure evidence |
| **Strategy Center** | Strategy comparison and decision support |
| **Radar** | Multibagger radar — long-term compounder discovery |
| **Research Agent** | AI-assisted deep research per candidate |

</details>

### Web dashboard — React + FastAPI (`nse-ai-terminal/`)

The browser dashboard, and now the only served front-end. The FastAPI backend bridges to the same Python engines via `live_bridge.py` so live numbers match the engines directly, and it ships a deterministic `DEMO_MODE` for offline development.

```bash
# Backend (FastAPI) — from nse-ai-terminal/backend
pip install -r requirements.txt        # first time only
python3 -m uvicorn server:app --host ::1 --port 8001

# Frontend (Vite + React) — from nse-ai-terminal/frontend
npm install                            # first time only
npm run dev                            # serves http://localhost:3000
```

The frontend reads `VITE_BACKEND_URL` (default `http://localhost:8001`). See [nse-ai-terminal/README.md](nse-ai-terminal/README.md) for details.

---

*Version 6.0 — August 2026*

---

## Data & Backups

**Cloning this repo does not give you a working system.** `.gitignore` excludes
`*.db`, so every database — trade journal, paper portfolios, learning state and
the overlay experiment — is absent from a fresh clone. Several of those hold
point-in-time records that cannot be regenerated, because you cannot go back and
re-observe a past price.

That state lives in a separate private repo:
**[`swing_screener_data`](https://github.com/BismoyM/swing_screener_data)**

| What | Where it restores to |
|---|---|
| 11 trading databases | `$HOME/` (the code expects them there, *not* in the repo) |
| `outcome_store.db` | `data/outcomes/` — the A/B/C/D overlay experiment |
| Conviction V2 signoff profiles | `data/research_profiles/` |
| Point-in-time conviction caches | `data/imports/` |
| `trades.sql` | the 18-row journal, extracted from a 1 GB DB |

Verify any restore with:

```bash
sqlite3 data/outcomes/outcome_store.db \
  "select cohort,count(*) from snapshots where cohort like '%overlay%' group by 1;"
```

### Credentials

`credentials.py` (Telegram `BOT_TOKEN`, `SMTP_USER`/`SMTP_PASS`) is gitignored
and is **not** in either repo — deliberately, since committing live secrets to
git history is permanent even in a private repo. Move it out of band and rotate
after any machine migration. The same applies to
`data/imports/screener_cookie.txt`, which is a live session cookie.

### Not in git

`ohlcv_cache/` (~342 MB) and `scan_snapshots` (~935 MB of the journal DB) are
excluded for size. Both rebuild as the platform runs; you only lose historical
scan snapshots, not functionality.
