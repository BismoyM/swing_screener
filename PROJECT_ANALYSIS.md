# PROJECT_ANALYSIS.md — NSE Swing Screener

_Principal-engineer architecture analysis. Generated from a full read of all 50 Python modules (~21,200 LOC). No source was modified._

Personal swing-trading platform for the Indian equity market (NSE). Capital Rs3L, max 5 positions, 1% risk/trade. Delivers a Streamlit dashboard, scheduled email/Telegram reports, an NSE screener, and a SQLite trade journal.

---

## 1. Four-Tier Architecture (strict downward imports)

```
+------------------------------------------------------------------------------+
|  PRESENTATION                                                                |
|  dashboard.py (2116)   automate.py (228)   morning_brief.py (376)            |
|  report.py (630)       notify.py (1712)    dashboard/app.py (398, legacy)    |
|  CLI: main.py (819)  journal_cli.py (263)  install_schedule.py (142)         |
+---------------+--------------------------------------------------------------+
                | imports v (never ^)
+---------------v--------------------------------------------------------------+
|  DECISION                                                                    |
|  decision_engine.py (639)   plan_engine.py (928)   entry_report.py (1486)    |
|  eod_report.py (518)        weekly_review.py (894)                           |
+---------------+--------------------------------------------------------------+
                | imports v
+---------------v--------------------------------------------------------------+
|  ANALYSIS                                                                    |
|  opportunity_finder.py (448)  exit_signals.py (372)  holdings_advisor.py(366)|
|  breadth.py (247)  screener.py (287)  screener_in.py (244)  risk.py (178)    |
|  portfolio.py (141)  pretrade_check.py (488)  batch_pretrade.py (289)        |
|  stock_check.py (258)  sector_rotation.py (94)  news_sentiment.py (98)       |
|  backtest.py (225)  health_report.py (275)                                  |
|  patterns/ (base, registry, vcp, ema_pullback, cup_handle, darvas, stage,   |
|            _legacy_patterns)                                                 |
+---------------+--------------------------------------------------------------+
                | imports v
+---------------v--------------------------------------------------------------+
|  DATA                                                                        |
|  journal.py (496, SQLite)   fetch.py (289, yfinance)   regime.py (185)       |
|  technical.py (329)  drawdown.py (195)  ipo.py (357)  learning.py (330)      |
|  universe.py (388)  config.py (732, source of truth)                        |
+------------------------------------------------------------------------------+

External data:  yfinance (OHLCV/VIX/fundamentals) . screener.in (scrape) .
NSE FII/DII API . Google News RSS . IPO scrape (investorgain).
Persistence:  journal.db (SQLite) . universe_cache.json . watchlist_ipo.json.
```

**Layering observed:** downward imports only. `dashboard.py` is presentation-only. `morning_brief.py` is intended as a coordinator (ADR-011) but leaks orchestration/business logic (see section 9). `notify.py` sits in presentation yet owns the canonical `HOLDINGS_META` (a data concern).

---

## 2. Module Dependency Graph

Project-local imports only (`->` = imports).

```
main.py            -> config, fetch, technical, risk, regime, report, patterns,
                      portfolio, screener_in, ipo
dashboard.py       -> config; (lazy in @st.cache_data loaders) decision_engine,
                      plan_engine, drawdown, journal, breadth, opportunity_finder,
                      exit_signals, holdings_advisor, learning, entry_report,
                      eod_report, weekly_review, health_report, ipo, notify
dashboard/app.py   -> (lazy) config, fetch, technical, regime, main, risk,
                      portfolio, journal, notify        [LEGACY 4-tab prototype]
automate.py        -> notify, morning_brief, weekly_review, entry_report,
                      eod_report, health_report, ipo
morning_brief.py   -> journal, exit_signals, drawdown, notify (HOLDINGS_META),
                      decision_engine, plan_engine, breadth, holdings_advisor,
                      opportunity_finder, learning, weekly_review
notify.py          -> config (SECTOR_MAP, WATCHLIST), ipo, screener_in, credentials
report.py          -> patterns (pattern_display)

decision_engine.py -> config, yfinance
plan_engine.py     -> config, html
entry_report.py    -> opportunity_finder, journal, decision_engine, drawdown, config, yfinance
eod_report.py      -> journal, config, yfinance
weekly_review.py   -> journal, config, yfinance, sqlite3

opportunity_finder.py -> config (WATCHLIST), yfinance
exit_signals.py       -> journal (get_open_trades); yfinance (lazy)
holdings_advisor.py   -> notify (HOLDINGS), yfinance          [UPWARD import!]
breadth.py            -> yfinance
screener.py           -> config, yfinance
pretrade_check.py     -> journal, drawdown, yfinance
batch_pretrade.py     -> pretrade_check, journal, drawdown
stock_check.py        -> opportunity_finder (score_single), yfinance
backtest.py           -> fetch, technical, config
portfolio.py          -> (pandas only)
health_report.py      -> (stdlib only; parses log file + journal_stats.json)

patterns/__init__.py  -> _legacy_patterns, base, registry, stage
patterns/registry.py  -> base, stage, vcp, ema_pullback, cup_handle, darvas

journal.py, fetch.py, regime.py, technical.py, drawdown.py, ipo.py,
learning.py, universe.py  -> config / stdlib / 3rd-party only (leaf data layer)
```

**Potential cycle:** `holdings_advisor` (Analysis) imports `HOLDINGS` from `notify` (Presentation) — an **upward import** violating the tier rule. `notify` imports Data/Analysis modules, so importing `notify` from an Analysis module risks a partial-import cycle. `HOLDINGS`/`HOLDINGS_META` should live in `config.py` or a dedicated `holdings.py`. No hard deadlock today because dashboard/morning_brief imports are lazy, but this edge is fragile.

---

## 3. Data Flow

1. **Universe build** (`universe.py`): reads `EQUITY_L.csv`, batch-downloads 80-day history via yfinance, filters by listing age (>=12 mo), liquidity (>=Rs5 Cr/day), min bars (>=50); caches 7 days in `universe_cache.json`.
2. **Screener** (`main.py run()`): FII/DII -> price download (universe + `^NSEI`) -> regime detection -> `technical.add_all` indicators -> optional fundamentals -> per-stock scoring (`score_technical`/`score_fundamentals`) -> regime-adjusted qualification -> `risk.calculate_trade` sizing -> pattern detection -> IPO/portfolio enrichment -> `report.generate_report`.
3. **Decision layer**: `get_market_decision` (regime + deploy %), `get_capital_allocation` (cash/slots — **requires `holdings_deployed`**), `get_portfolio_health`, `build_ai_summary`; `plan_engine.get_todays_plan`/`get_risk_warnings` synthesize the daily plan.
4. **Reports** (`entry_report`, `eod_report`, `weekly_review`, `morning_brief`) call decision + analysis, format terminal + HTML, and hand HTML to `notify.send_email`/`send_telegram`.
5. **Dashboard** (`dashboard.py`): 8 tabs, each backed by an `@st.cache_data` loader calling the same decision/analysis functions.
6. **Journal** (`journal.py`, SQLite) is the persistence backbone read by drawdown, exit_signals, eod, weekly, entry reports and the dashboard.

---

## 4. Important Functions/Classes by Module

**Data layer**
- `journal.py`: `add_trade`, `close_trade`, `get_open_trades`, `get_all_trades`, `get_stats`, `get_stats_by_setup`, `get_edge_analytics`, `delete_trade`. Owns `trades` table + migration.
- `fetch.py`: `get_ohlcv`, `get_fundamentals`, `get_all_fundamentals`, `get_fii_dii`, `tv_recommendation`, `tv_batch`.
- `regime.py`: `detect_regime(nifty_df)` -> BULL/SIDEWAYS/BEAR + score, deploy %, signals.
- `technical.py`: `add_ema/sma/rsi/macd/adx/atr/bollinger/volume/52w_range`, `relative_strength`, `crossover_detected`, `add_all`.
- `drawdown.py`: `get_drawdown_stats` -> drawdown %, consecutive losses, alert level, size multiplier.
- `ipo.py`: `get_ipo_data` (mainboard/sme/recent), `sync_ipo_watchlist`.
- `learning.py`: `get_todays_lesson` -> `{title, body, application}`; static `CONCEPTS`.
- `universe.py`: `build_universe`, `get_universe`, `cache_stats`.
- `config.py`: constants (section 5), `SECTOR_MAP`, `WATCHLIST`, report thresholds.

**Analysis layer**
- `opportunity_finder.py`: `get_top_opportunities`, `score_single`, `_score_stock`, `_compute_levels`, `_confidence_pct`, `_why_narrative`.
- `exit_signals.py`: `run_exit_signals` -> `{verdict, trade{...}, exit_signals[], watch_signals[], price, unrealised_*}`. **Symbol at `e['trade']['symbol']`.**
- `holdings_advisor.py`: `get_all_holdings_actions(skip_fundamentals)` -> per-holding ADD/HOLD/WATCH/REDUCE/EXIT.
- `breadth.py`: `get_breadth_data` -> VIX, sector returns, breadth score/label.
- `screener.py`: standalone `analyse`/`score`/`run` (parallel to `main.py`).
- `risk.py`: `atr_stop`, `support_stop`, `entry_zone`, `calculate_trade`, `portfolio_risk_check`.
- `patterns/`: `BasePattern`/`PatternResult`, `detect_all_patterns`, `VCPPattern`, `EMAPullbackPattern`, `CupHandlePattern` (stub), `DarvasPattern` (stub), `StageAnalyzer`, `_legacy_patterns.detect_patterns`.

**Decision layer**
- `decision_engine.py`: `get_market_decision`, `get_capital_allocation`, `get_portfolio_health`, `build_ai_summary`.
- `plan_engine.py`: `get_todays_plan`, `get_risk_warnings` (**list of tuples**), `build_position_data`, `format_*_html`.
- `entry_report.py`: `get_entry_confirmation`, `format_entry_report`, `format_entry_html`.
- `eod_report.py`: `get_eod_data`, `format_eod_report`, `format_eod_html`.
- `weekly_review.py`: `get_weekly_stats`, `format_weekly_html`, `_compute_stcg_tax`, `_fetch_nifty_benchmark`.

**Presentation/CLI**
- `dashboard.py`: 8 tabs + helpers (`_section`, `_spacer`, `_badge`, `_inr`, `_pct`, `_age`) + 14 cached loaders.
- `notify.py`: `send_telegram`, `send_email`, `build_email_html`, `build_telegram_message`, `HOLDINGS_META`, `main`.
- `automate.py`: mode dispatcher (morning/entry/eod/screener/weekly/health).
- `main.py`: screener orchestration + CLI flags.

---

## 5. Config Constants (config.py — source of truth)

| Constant | Value | Notes |
|----------|-------|-------|
| `CAPITAL` | `300_000` | Rs3L |
| `RISK_PER_TRADE_PCT` | `1.0` | 1% = Rs3,000 |
| `MAX_POSITIONS` | `5` | |
| `ATR_STOP_MULTIPLIER` | `1.5` | `opportunity_finder.py` defines its own `ATR_MULTIPLIER=1.5` |
| `RR_T1/T2/T3` | `1.5/2.5/4.0` | |
| `EXIT_PCT_T1/T2/T3` | `40/40/20` | |
| `MIN_SCORE` | `40` | `opportunity_finder.py` redefines `MIN_SCORE=60`; `ENTRY_REPORT_MIN_SCORE=70` |
| `BENCHMARK` | `^NSEI` | |
| `RS_PERIOD` | `63` | |
| `CRITERIA`, `FUNDAMENTALS`, `SECTOR_MAP` | dicts | gates + sector universe |

**Divergence risk:** modules hardcode `300_000`, `3_000`, `5`, `120_000`, `1.5` instead of importing config. See CODE_AUDIT.md.

---

## 6. SQLite Schema (journal.py `trades` table)

```sql
CREATE TABLE trades (
  id           INTEGER PRIMARY KEY AUTOINCREMENT,
  symbol       TEXT    NOT NULL,
  entry_date   TEXT    NOT NULL,
  entry_price  REAL    NOT NULL,
  stop_loss    REAL    NOT NULL,
  target_1     REAL,
  target_2     REAL,
  target_3     REAL,
  shares       INTEGER NOT NULL,
  sector       TEXT,
  setup_notes  TEXT,
  score        INTEGER,
  exit_date    TEXT,
  exit_price   REAL,
  exit_reason  TEXT,
  pnl          REAL,
  pnl_pct      REAL,
  lesson       TEXT,
  status       TEXT    NOT NULL DEFAULT 'OPEN',
  setup_type   TEXT,
  risk_taken   REAL,
  r_multiple   REAL
);
-- Migration adds: pattern_snapshot TEXT, stage INTEGER, pattern_name TEXT,
--                 market_regime TEXT, sector_rank INTEGER
```
Single-table design. `pattern_snapshot` is migrated in but **never written** by `add_trade`, yet **read** by `get_stats_by_setup` (KeyError risk — see BUG_REPORT.md).

---

## 7. Caching Strategy

**Dashboard** (`@st.cache_data`): `_load_portfolio` (60), `_load_stats` (60), `_load_eod` (900), `_load_market` (600), `_load_breadth` (600), `_load_opportunities` (600), `_load_ipo` (600), `_load_holdings` (300), `_load_health` (300), `_load_entry` (300), `_load_home` (300), `_load_weekly` (3600), `_load_crontab` (60), `_load_log_tail` (30).

**Universe** (`universe.py`): `universe_cache.json`, 7-day TTL.

**Gaps:** `fetch`, `breadth`, `opportunity_finder`, `holdings_advisor`, `sector_rotation`, `ipo` have **no module-level caching** — each call re-hits yfinance. Only the dashboard layer memoizes. See PERFORMANCE_REPORT.md.

---

## 8. Scheduling / Automation

`install_schedule.py` installs 6 tagged cron jobs that run `automate.py <mode>`:

| Cron | Time (IST) | Mode | Action |
|------|-----------|------|--------|
| `0 9 * * 1-5` | 09:00 Mon-Fri | `screener` | `notify.main()` full scan email+Telegram |
| `30 8 * * 1-5` | 08:30 Mon-Fri | `morning` | morning brief HTML email |
| `50 9 * * 1-5` | 09:50 Mon-Fri | `entry` | entry confirmation |
| `40 15 * * 1-5` | 15:40 Mon-Fri | `eod` | EOD review |
| `0 9 * * 6` | 09:00 Sat | `weekly` | weekly review |
| `30 9 * * 0` | 09:30 Sun | `health` | health report |

> `install_schedule.py` docstring is stale (says 4 jobs; installs 6). `automate.py` usage string omits `health`.

---

## 9. Notification System (notify.py)

- **Telegram**: `send_telegram(message)` -> HTTPS POST to Bot API; returns `sent/disabled/failed`. Controlled by `TELEGRAM_ENABLED` (`False`).
- **Email**: `send_email(subject, html_body)` -> SMTP `in-v3.mailjet.com:587`, `starttls()`, login with `SMTP_USER/SMTP_PASS` from `credentials.py`.
- **Content builders**: `build_email_html` (economic calendar, market env, scan summary, sector breakdown/rotation, opportunities, IPO watch, AI summary) and `build_telegram_message` (regime, FII/DII, top picks, holdings, IPO alerts).
- **`HOLDINGS_META`**: canonical 8-holding dict. Total allocated = **186,248**, passed as `holdings_deployed` to decision-engine functions via `sum(m.get('allocated',0) for m in HOLDINGS_META.values())`.
- No retry/backoff on SMTP or Telegram; single catch-all except.

---

## 10. Technical Debt

1. **Duplicated indicator math (RSI/EMA/ADX/ATR/volume)** across screener, pretrade_check, batch_pretrade, opportunity_finder, holdings_advisor, stock_check, exit_signals, portfolio despite `technical.py` existing.
2. **Two parallel screeners**: `main.py` scoring vs `screener.py` `analyse/score`.
3. **Two parallel pattern systems**: `patterns/registry.py` (OO) and `patterns/_legacy_patterns.py` (still exported).
4. **`HOLDINGS`/`HOLDINGS_META` in `notify.py`** but consumed by analysis/decision.
5. **Legacy `dashboard/app.py`** (4-tab prototype) coexists with real `dashboard.py` (8-tab).
6. **Hardcoded capital/risk** (`300_000`, `3_000`, `5`, `120_000`) across >=8 modules.
7. **Stub patterns** (`cup_handle`, `darvas`) always "not detected" but occupy the registry.
8. **`morning_brief.py` business-logic leak** (`format_morning_html` computes `holdings_deployed`, plan, position_data) vs its ADR-011 coordinator role.
9. **Brittle text parsing**: `notify.parse_output()` and `health_report._delivery_health()` depend on exact stdout/log formats.
10. **Stale docstrings** with `X | None` union types (Python 3.9 target).

---

## 11. Risks

- **Cash-figure correctness** hinges on every caller passing `holdings_deployed=186248`. Omission silently overstates deployable cash.
- **yfinance fragility**: broad `except Exception: pass` masks outages; empty/short frames flow into indicator math -> NaN/inf/divide-by-zero.
- **Timezone**: mixed `datetime.now()` (naive/local) and yfinance UTC timestamps in entry_report, notify, weekly_review STCG date compare -> day-boundary/IST-UTC drift.
- **Single-table journal** with unpopulated `pattern_snapshot` read path -> runtime KeyError in `get_stats_by_setup`.
- **No DB transactions/locking** across concurrent cron jobs + dashboard.
- **Scraping dependence** (screener.in, IPO sites) breaks silently on markup changes.
- **Secrets** in gitignored `credentials.py`; correctly not committed, but no rotation/vaulting.

---

## 12. Suggestions

1. Extract a single indicator core (reuse `technical.py`) and delete duplicated RSI/EMA/ADX code.
2. Move `HOLDINGS_META`/`HOLDINGS` + a `holdings_deployed()` helper into `config.py`/`holdings.py`; make `get_capital_allocation` default from it (not `0`).
3. Replace hardcoded `300_000`/`3_000`/`5`/`120_000`/`1.5` with config imports; unify `MIN_SCORE`/`ATR` naming.
4. Delete/archive `dashboard/app.py` and stub patterns; gate `_legacy_patterns` or remove.
5. Add a TTL cache layer around yfinance shared by screener/breadth/opportunity/holdings.
6. Introduce TypedDicts/dataclasses for report dicts to end key-mismatch bugs.
7. Normalize timestamps to `Asia/Kolkata` via a single `now_ist()` helper.
8. Add DB WAL mode; populate `pattern_snapshot` or drop its read path.
9. Add retry/backoff to SMTP/Telegram/yfinance; use structured logging instead of stdout parsing.
10. Grow tests to behavior coverage for decision + report layers.
