# Changelog

All notable changes to the NSE Swing Screener are documented here.
Format follows [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).

---

## [5.2] — 28 July 2026

### Added

**Phase 2 — Edge Intelligence**
- `news_sentiment.py` — Google News RSS keyword sentiment per candidate (Positive / Neutral / Negative, negative weighted 2×)
- `sector_rotation.py` — 8 Nifty sector indices, 1M and 3M returns, ↑↑/↑/→/↓/↓↓ classification; table in email
- `_enrich_candidates()` in `notify.py` — replaces `_enrich_chart_patterns`; does chart patterns + earnings date + ex-dividend date in one yfinance fetch per stock; CRITICAL banner ≤2 trading days, WARN banner ≤7 days
- `_enrich_news_sentiment()` — calls `news_sentiment.get_news_sentiment()` for each top candidate
- `_compute_sector_ranks()` — ranks candidates within their sector by score (e.g. IT 2/8)
- `_build_sector_rotation_html()` — sector momentum table injected into email between Sector Breakdown and Opportunities
- `_event_banner()`, `_event_badge()` — full-width and inline event warning renderers
- `_sentiment_pill()` — green/red/grey sentiment badge per card
- `_sector_rank_badge()` — "IT 2/8" badge in card header
- `_portfolio_overlap_html()` — warns if candidate sector overlaps with HOLDINGS
- `get_edge_analytics()` in `journal.py` — groups closed trades by stage/pattern/regime/sector_rank; requires ≥3 trades per group; returns win_rate, avg_r, profit_factor breakdowns
- 4 new journal columns: `stage`, `pattern_name`, `market_regime`, `sector_rank` (auto-migrated)

**Email Card Tiering**
- Top 10 candidates → full card (`_single_card`) regardless of score
- Rank 11+ → compact card for 80–89, one-liner for <80
- `_compact_card()` — header + event banner + key levels + 2 why bullets + sentiment
- `_one_liner()` — horizontal flex row with all key numbers

**Scheduled Automation**
- `eod_report.py` — EOD MTM P&L, stop/target alerts, watchlist movers, next-day callouts; includes `format_eod_html()` for email delivery
- `entry_report.py` — 9:50 AM zone check per opportunity: IN ZONE / CHASING / NOT YET / SKIP; open position adverse-move alerts; overall GO/CAUTIOUS/NO_GO signal; includes `format_entry_html()`
- `automate.py` — orchestrator for 5 subcommands (screener, morning, entry, eod, weekly); `_capture_stdout()` for modules that print; `_to_html()` for dark-bg email wrapping; delivery log
- `install_schedule.py` — idempotent cron installer with `--status` and `--remove`; all jobs tagged `# swing-screener-auto`

**Cron Schedule (active)**
- 9:00 AM Mon–Fri — NSE Screener
- 8:30 AM Mon–Fri — Morning Brief
- 9:50 AM Mon–Fri — Entry Confirmation
- 3:40 PM Mon–Fri — EOD Review
- 9:00 AM Saturday — Weekly Review

### Fixed

- `PatternResult.NAME` → `PatternResult.name` — dataclass uses lowercase; was raising `AttributeError` whenever `_single_card` rendered a stock with a detected pattern

---

## [5.0] — 27 July 2026

### Added

**Pattern Recognition Framework (`patterns/` package)**
- `patterns/base.py` — `PatternResult` dataclass (public contract for all renderers and journal)
- `patterns/stage.py` — `StageAnalyzer`: Weinstein Stage 1–4 classification from EMA200 slope + price position
- `patterns/vcp.py` — VCP detector: 3–5 contracting price+volume swings, breakout pivot
- `patterns/ema_pullback.py` — EMA Pullback detector: 3-bar pullback to EMA21 in Stage 2, volume dry-up
- `patterns/cup_handle.py` — Cup & Handle stub (registered, returns detected=False)
- `patterns/darvas.py` — Darvas Box stub (registered, returns detected=False)
- `patterns/__init__.py` — `detect_all_patterns(df)` registry; returns primary + supporting patterns
- `_build_pattern_block()` in `notify.py` — pattern quality bar, signal bullets, supporting pattern badges
- Pattern snapshot stored in journal at entry

### Rules
- Pattern quality is completely independent from screener score — never added to score
- `PatternResult` is the only object renderers and journal consume

---

## [3.1] — July 2026

### Added

**R-Multiple Engine**
- `risk_taken` column stored at trade entry: `(entry_price − stop_loss) × shares`
- `r_multiple` column computed and stored at trade close: `pnl / risk_taken`
- `get_stats()` returns `avg_r`, `avg_win_r`, `avg_loss_r`, `expectancy_r`
- Journal CLI `close` command prints R-multiple after P&L line
- Journal CLI `history` command shows R and Setup columns

**Setup Type Classification**
- `setup_type` column added to trades table: `BREAKOUT | PULLBACK | MOMENTUM | REVERSAL | MEAN_REVERSION | OTHER`
- `--setup-type` flag added to `journal_cli.py add` command
- `get_stats()` returns `setup_breakdown` dict with per-type win rate and expectancy
- `journal_cli.py stats` shows Setup Performance table
- Weekly review shows setup breakdown with best/worst setup highlighted

**Benchmark Comparison**
- `weekly_review.py` fetches Nifty 50 (`^NSEI`) weekly, monthly, YTD, and FY returns
- Alpha = portfolio return − Nifty return, shown in weekly review and dashboard
- Dashboard panel (`decision_engine.py`) shows live Nifty level and FY alpha

**Indian Tax Estimation**
- `_compute_stcg_tax()` in `weekly_review.py`: FY gross profit/loss, net STCG, estimated tax at 20% (Finance Act 2024 rate, effective July 23 2024)
- Carry-forward message shown when net STCG is negative
- Estimate shown in weekly review and dashboard; labelled "estimate only"

**Journal Analytics**
- Max drawdown from running equity curve, expressed as % of ₹3L capital
- Win/loss streak tracking: max win streak, max loss streak, current streak
- Monthly P&L aggregation by exit month (YYYY-MM key)
- Best and worst month shown in stats and dashboard
- `journal_cli.py stats` shows monthly bar chart (last 6 months)

**Weekly Review Upgrade**
- Nifty Benchmark section: close price, week/FY alpha
- All-Time Performance: R expectancy, streaks, drawdown, best/worst month
- Setup Performance table by setup type
- Indian Tax Estimate section
- All original sections unchanged

**Dashboard Upgrade** (`decision_engine.py print_portfolio_panel`)
- Performance Summary: win rate, total P&L as % of ₹3L, profit factor, expectancy R
- Setup Breakdown: trades, win%, expectancy R per setup type
- Nifty Benchmark: live level, 1-month return, FY alpha vs portfolio
- Tax Estimate: FY gross profit/loss, net STCG, tax at 20%

### Fixed

**Earnings Calendar Silent-Pass Bug**
- `pretrade_check.py _check_earnings()` previously returned `None` for both "no earnings found" and "calendar data unavailable"
- Now returns `(days, has_data)` tuple
- Three-way output: earnings found → FAIL/WARN; data found, no earnings → PASS; no data → WARN "verify NSEIndia calendar manually"

### Changed

- Database migration is automatic and idempotent: `_migrate_db()` uses `PRAGMA table_info` to add new columns without touching existing data or requiring a DB delete
- `SECTION 7` header in dashboard renamed to `SECTION 7 — PORTFOLIO HEALTH & PERFORMANCE DASHBOARD`

---

## [3.0] — 2026 (prior)

### Added

- **Trading Journal** (`journal.py`) — SQLite persistence at `~/swing_screener_journal.db`
- **Journal CLI** (`journal_cli.py`) — `add`, `close`, `open`, `history`, `stats`, `delete` commands
- **Pre-Trade Check** (`pretrade_check.py`) — 6-point go/no-go checklist with live data
- **Exit Signals** (`exit_signals.py`) — daily EXIT NOW / WATCH / HOLD verdicts
- **Drawdown Tracker** (`drawdown.py`) — equity curve, peak drawdown, trading size throttle
- **Morning Brief** (`morning_brief.py`) — pre-market orchestrator
- **Weekly Review** (`weekly_review.py`) — weekend performance summary with journal lessons
- **Decision Engine** (`decision_engine.py`) — capital allocation and portfolio health panel

---

## [2.0] — 2025 (prior)

### Added

- **Scoring system** — 100-point composite score: technical (60), fundamental (25), market (15)
- **Fundamental layer** — `screener_in.py` scrapes screener.in for ROE, ROCE, promoter holding
- **Sector map** (`config.py`) — 300+ NSE stocks organised into 30+ sectors
- **Market regime** (`regime.py`) — BULL / SIDEWAYS / BEAR classifier from 4 Nifty signals
- **Market breadth** (`breadth.py`) — India VIX, advance/decline ratio
- **Opportunity finder** (`opportunity_finder.py`) — top 3 live swing setups
- **Backtesting** (`backtest.py`) — historical signal quality measurement
- **IPO tracker** (`ipo.py`) — GMP scraping and Apply/Avoid verdict
- **Holdings advisor** (`holdings_advisor.py`) — ADD / HOLD / WATCH / REDUCE / EXIT labels

---

## [1.0] — 2024 (prior)

### Added

- Basic NSE screener with EMA alignment, RSI range, and volume filters
- `fetch.py` — yfinance data collection
- `technical.py` — EMA, RSI, ATR, MACD, Bollinger Band calculations
- `patterns.py` — candlestick and breakout pattern detection
- `risk.py` — position sizing and stop loss calculator
- `report.py` — formatted console output
- `notify.py` — Email and Telegram delivery via cron
