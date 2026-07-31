# Changelog

All notable changes to the NSE Swing Screener are documented here.
Format follows [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).

---

## [5.8] — 31 July 2026

### Added — Snapshot Infrastructure (Phases 1–6)

Single Source of Truth architecture: all indicator calculations now happen once per scan in `opportunity_finder.py` and are persisted to `scan_snapshots`. Downstream modules read from the snapshot instead of each independently re-downloading 80 days of OHLCV and recalculating EMA/RSI/ADX.

**Phase 1 — Snapshot infrastructure (`snapshot.py`)** (commit: earlier session)
- New module: `init_db()`, `write_batch()`, `_write_one()` (canonical field mapping), `get_latest()`, `get_all_latest()`, `get_latest_scan()`, `snapshot_freshness()`, `is_snapshot_stale()`, `purge_old()`
- DB: `~/swing_screener_journal.db` — table `scan_snapshots` (60+ typed columns + `details_json` blob)
- WAL mode enabled for safe concurrent dashboard reads during scanner writes
- `UNIQUE(symbol, scan_time)` with `INSERT OR REPLACE` — idempotent re-runs

**Phase 2 — Scanner writes snapshot** (commit: earlier session)
- `opportunity_finder.get_top_opportunities()` calls `snapshot.write_batch(scored)` at end of every scan
- Non-fatal: write failure never affects return value
- Writes: EMA21/EMA50/EMA200, RSI, ADX, ATR, vol_ratio, OHLCV, entry levels, score, confidence, recommendation, risk, patterns, narrative, position sizing

**Phase 3 — Dashboard reads from snapshot**
- `dashboard._load_opportunities()` now calls `get_top_opportunities_from_snapshot()`
- Dashboard is a **pure consumer** — never triggers a live scan
- Freshness banner in Watchlist tab: shows "📸 fresh", "⚠️ warning", "stale" or "no snapshot" state
- Removed self-healing fallback (was silently triggering live scans from dashboard)
- Scheduler (9:20 AM cron) is the sole owner of snapshot freshness

**Phase 4 — Opportunity Finder reads from snapshot**
- `get_top_opportunities_from_snapshot()` added to `opportunity_finder.py`
- Reconstructs full opportunity dict from snapshot row (unpacks `details_json`)
- Returns `[]` on empty/error — pure read, never triggers scan

**Phase 5 — Pretrade reads from snapshot** (`pretrade_check.py`)
- `_fetch_live_price()` — minimal 5d fetch for current price only
- `_get_indicators()` — snapshot-first: reads EMA21/RSI/ADX/ATR/vol_ratio from snapshot when fresh; falls back to `_fetch_stock_data()` (full 80d) when stale/missing
- `run_pretrade_check()` now shows data source: `📸 snapshot YYYY-MM-DDTHH:MM  Score X  ·  REC` or `🌐 live`
- Regime: reads `market_regime` from snapshot (stored during scan) — skips `_fetch_nifty_regime()` Nifty download when possible
- `opportunity_finder.get_top_opportunities()` now stores `market_regime` (BULL/SIDEWAYS/BEAR) in every snapshot row

**Phase 6 — Holdings Advisor reads from snapshot** (`holdings_advisor.py`)
- `_get_indicators_with_snapshot()` — snapshot first, batch df fallback, individual download last resort
- `get_all_holdings_actions()` uses snapshot path for holdings with fresh scan data
- 80d batch download retained as fallback for holdings not in recent scan (e.g., COALINDIA scoring below MIN_SCORE)

### Fixed

- `snapshot.py` — `FRESH_HOURS` → `FRESH_THRESHOLD_HRS`, `WARNING_HOURS` → `STALE_THRESHOLD_HRS` (single documented freshness policy — all consumers must import, never hardcode hours)
- `snapshot.py` — `INDICATOR_VERSION` bumped v2 → v3 (ADX Wilder cross-filter aligned)
- `pretrade_check.py` — ADX formula aligned with `opportunity_finder._compute_indicators()`: rolling mean for TR14 (not sum), Wilder DM cross-filter applied. GANESHBE delta: 43.0 → 43.4 (now matches snapshot exactly)
- `opportunity_finder.py` — removed self-healing fallback from `get_top_opportunities_from_snapshot()`
- `holdings_advisor.py` — syntax fix (duplicate dict tail from edit)

### Added — IPO Age Filter

- `snapshot.py` — `listing_date` (TEXT) and `ipo_age_days` (INTEGER) columns; migration handles existing DB via `ALTER TABLE` wrapped in try/except
- `opportunity_finder._compute_indicators()` — populates `listing_date` (first candle date) and `ipo_age_days` from 80d window; no extra API call
- `dashboard.py` — IPO Age dropdown filter (All / >90d / 30–90d / <30d); `🆕 New` / `📅 30–90d` badge in expander title; amber warning banner inside card for stocks with `ipo_age_days < 30`

### Added — Watchlist Universe

- `config.py` — Paper / Sugar / Fertilizer / Mining / Gems sector gaps listed for next `universe.py --refresh`

---



### Changed

**`dashboard.py` — 8-tab rewrite (complete feature parity with email reports)**

- **Tab 1 — Home** (new): AI summary, today's plan (stance + action items), risk warnings, exit signals with urgent/non-urgent separation, today's lesson from `learning.py`; Capital Allocation and Portfolio Health panels in right rail; Holdings Actions summary from `holdings_advisor.py`
- **Tab 4 — Entry** (new): Full 9:50 AM entry confirmation from `entry_report.get_entry_confirmation()` — ENTRY READY / EXPIRED / WAIT / WATCH groups with per-opportunity expandable cards showing live price, entry zone, stop, T1, R:R, confidence, time-in-zone; overall GO/CAUTIOUS/NO_GO signal banner; open position alerts; sector leaders; universe stats row
- **Tab 3 — Market** (enhanced): Holdings review table (from `holdings_advisor.get_all_holdings_actions()`); deployment reasoning list; regime signals with per-signal score/color; sector returns bar chart (green/red); drawdown section with consecutive-loss warning
- **Tab 5 — Portfolio** (enhanced): Live MTM P&L table from `eod_report.get_eod_data()` — close, day %, MTM ₹/%, → Stop %, → T1 %; total MTM P&L header; watchlist movers (top gainers/losers); tomorrow's action plan cards; all-time performance metrics
- **Tab 6 — Journal** (enhanced): Weekly review panel from `weekly_review.get_weekly_stats()` — Nifty benchmark (week/month/FY returns), STCG tax estimate (FY gross profit, net STCG, tax at 20%), this-week stats, monthly P&L bar chart (last 6 months), best/worst trade, journal lessons; streaks panel (max win/loss streak, current streak); setup breakdown table
- **5 new cached loaders**: `_load_holdings` (ttl=300s), `_load_eod` (ttl=60s), `_load_entry` (ttl=300s), `_load_weekly` (ttl=3600s), `_load_home` (ttl=300s — orchestrates 10 data sources matching `morning_brief.run_full_brief()` call chain)
- KPI bar unchanged: Regime, Deploy Size, Open Trades, Drawdown Alert, Cash
- All existing CSS design system preserved verbatim (gstack tokens, grain texture, hidden chrome)
- Tabs: Screener, IPO, System unchanged

---

## [5.3] — 29 July 2026

### Added

**Test Suite (`tests/test_core.py` — 89 tests, 0 failures)**
- Section 1 — `risk.py`: `atr_stop`, `support_stop`, `entry_zone` (EMA21 clamping), `calculate_trade` (exit split, position value, capital %, invalid-stop guard), `portfolio_risk_check` (too-many-positions, high-deployment, total-risk warnings, healthy-portfolio no-warnings)
- Section 2 — `technical.py`: all 9 indicators (`add_ema`, `add_rsi`, `add_macd`, `add_adx`, `add_atr`, `add_bollinger`, `add_volume`, `relative_strength`, `crossover_detected`) on synthetic OHLCV — no network calls
- Section 3 — `drawdown.py`: alert-level thresholds (NORMAL / CAUTION / DANGER / STOP_TRADING), consecutive-loss counter, empty-DB defaults — SQLite fully mocked
- Section 4 — `patterns/base.py`: `PatternResult` dataclass construction, `to_snapshot()` key/value contract, `_not_detected()` helper
- Section 5 — `patterns/stage.py`: `StageAnalyzer.analyse()` with synthetic weekly DataFrames — Stage 2 (uptrend), Stage 4 (downtrend), Stage 0 (insufficient data), None input
- Section 6 — `eod_report.py`: `format_eod_report()` — symbol, Nifty close, market-close section, tomorrow section, near-stop alert, near-target alert, empty-positions, watchlist movers
- Section 7 — `entry_report.py`: verdict-logic boundary tests (IN ZONE / CHASING / NOT YET / SKIP / EXPIRED), `format_entry_report()` — signal, symbol, action groups
- Section 8 — `opportunity_finder.py`: position-sizing guard, `_compute_levels()` always-positive-risk invariant, integration test with ₹1,20,000 cap

### Fixed

**`entry_report.py` — `n_qual` type bug (lines 687, 1337)**
- `stats.get('qualified', '?')` defaulted to the string `'?'`, which evaluated truthy in the `if n_qual:` guard, causing `TypeError: unsupported operand type(s) for /: 'int' and 'str'` at `n_ready / n_qual * 100`
- Changed default to `0` so the guard correctly branches to `'—'` when stats are absent

**`opportunity_finder.py` — runaway position sizing (line 368)**
- `max(0.01, entry_low − stop)` floor allowed risk_per_unit of ₹0.01 → shares = 300,000 → position value of crores for a ₹1,000 stock
- Fix: remove `max(0.01, ...)` floor; use `ind['atr'] * ATR_MULTIPLIER` fallback (mirrors `_compute_levels`); add hard cap: `max_shares = int(120_000 / entry_low)` (40% of ₹3L capital per position)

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

---

## [5.5] — 29 July 2026

### Fixed (AI audit — commit 15f41fc)

**CRITICAL**
- `weekly_review.py` — SQL case mismatch in `_get_closed_trades()` and `_get_lessons_from_journal()`: `status='closed'` → `'CLOSED'`. All weekly stats (week_trades, week_pnl, best_trade, lessons) were silently returning 0 / empty. Confirmed against live DB (0 rows vs 6 with uppercase).

**HIGH**
- `eod_report.py` — VIX ticker `^NSEBANK` (Bank Nifty index) → `^INDIAVIX`. VIX was showing ~50,000 instead of ~14–20.
- `holdings_advisor.py` — added `score` key to all return dicts (`_ACTION_SCORE` map: ADD=85, HOLD=65, WATCH=40, REDUCE=25, EXIT WATCH=10). Dashboard Market tab Score column was always "—".
- `decision_engine.py` — removed stale `SECTOR_MAP_LITE` entries: E2E, HEG, KSHINTL (sold 2026-07-28). Map now reflects current 8-holding portfolio.
- `drawdown.py` — `CAPITAL` imported from `config.py`; was hardcoded `300_000`.
- `journal.py` — `_CAPITAL` imported from `config.CAPITAL` at module level; removed two inline redefinitions.
- `journal.py` — `get_stats_by_setup()` SELECT now includes `pattern_snapshot`; was causing `IndexError` on access.

**MEDIUM**
- `decision_engine.py` — `concentration_penalty` now applied to `div_score` (was computed but never used). Fixed `correlation_warning` message from "3 or more positions" to accurate "Over 40% of portfolio in X sector".
- `weekly_review.py` — replaced 5× hardcoded `300_000` with `config.CAPITAL`; added `MAX_POSITIONS` import.
- `weekly_review.py` — fixed stray `'` in `format_weekly_html()` Net After Tax HTML: `f"+'&#8377;..."` → `f"+&#8377;..."`.
- `dashboard.py` — `_load_eod()` TTL reduced from 900s → 60s.
- `dashboard.py` — Portfolio tab "⚠ Near Stop" flag renamed "⚠ Tight Stop" (static entry-distance, not dynamic proximity).
- `dashboard.py` — hardcoded `/ 5` → `/ MAX_POSITIONS`.

### Fixed (Codex review — commit on fix/codex-review-items)

- `dashboard.py` IPO tab — `_action_badge()` now normalises "APPLY ✓"/"AVOID ✗" by taking the first word before matching; was always returning neutral badge for decorated strings from `ipo.py`.
- `dashboard.py` IPO tab — Recent Listings renderer: `ip` and `lisp` (IPO price / listing price) guarded against `None` before f-string formatting; was `TypeError` crash when price unavailable.
- `dashboard.py` IPO tab — Company name HTML-escaped (`&`, `<`, `>`) before injection into `unsafe_allow_html` context. Same fix for `rec_reason` tooltip attribute.

### Added

- `AGENTS.md` — shared handoff protocol for Copilot CLI ↔ Codex collaboration
- `.github/PULL_REQUEST_TEMPLATE.md` — PR checklist used by both agents
- `.github/ISSUE_TEMPLATE/ai_task.yml` — issue template for assigning tasks to either agent
- Audit documents: `PROJECT_ANALYSIS.md`, `CODE_AUDIT.md`, `REPORT_PARITY.md`, `BUG_REPORT.md`, `TEST_SUMMARY.md`, `PERFORMANCE_REPORT.md`, `UI_REVIEW.md`, `REVIEW_ACTION_ITEMS.md`
