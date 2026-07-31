# NSE Swing Screener — Architecture Reference

## Core Principle

`morning_brief.py` is an **orchestrator only**. It imports modules, calls them, collects results, and formats output. It contains zero business logic. Every future feature is built as a standalone module and wired in.

---

## Module Responsibilities

### Data Layer (no imports from other project modules)

| Module | Responsibility |
|---|---|
| `journal.py` | SQLite persistence only. CRUD for trade records. No analytics, no formatting. |
| `fetch.py` | All external data collection — price OHLCV, fundamentals, FII/DII via yfinance and NSE APIs. |
| `config.py` | Single source of truth for all tuneable constants: capital, risk %, watchlist universe. |
| `notify.py` | Delivery only — Email (Gmail SMTP) and Telegram. Also holds `HOLDINGS` list. |

### Analysis Layer (imports from data layer only)

| Module | Responsibility |
|---|---|
| `technical.py` | Pure indicator calculations. Takes a DataFrame, returns it with new columns. No I/O. |
| `patterns.py` | Candlestick and breakout pattern detection. Pure functions on DataFrames. |
| `regime.py` | Nifty 50 market regime classifier (BULL / SIDEWAYS / BEAR) from 4 objective signals. |
| `breadth.py` | Market breadth — India VIX, advance/decline, sector momentum. |
| `risk.py` | Position sizing, stop loss computation, trade target calculator. Pure math. |
| `portfolio.py` | Holdings analysis — sector allocation, concentration risk, momentum scoring. |
| `screener_in.py` | Scrapes screener.in for fundamentals (quarterly P&L, promoter holding, ROCE). |
| `drawdown.py` | Tracks equity curve from journal trades, computes peak-to-valley drawdown, raises alerts. |

### Decision Layer (imports from analysis layer and data layer)

| Module | Responsibility |
|---|---|
| `decision_engine.py` | Converts signals into actionable decisions. Capital allocation, portfolio health, dashboard panel. Owns `print_portfolio_panel()`. |
| `screener.py` | Full NSE swing screener — applies technical + fundamental criteria, scores candidates. |
| `opportunity_finder.py` | Scans 50-stock universe, scores on EMA/RSI/volume, returns top 3 swing setups. |
| `exit_signals.py` | Monitors open trades daily, generates EXIT NOW / WATCH / HOLD verdicts. |
| `pretrade_check.py` | Pre-trade go/no-go checklist — earnings risk, regime, position sizing, portfolio fit. |
| `holdings_advisor.py` | Per-holding action labels (ADD / HOLD / WATCH / REDUCE / EXIT) for long-term portfolio. |
| `backtest.py` | Signal backtesting — replays historical bars, measures signal quality. |
| `weekly_review.py` | Weekend review — benchmark comparison, STCG tax estimate, setup breakdown, learning summary. |
| `learning.py` | Daily concept rotation — 21-lesson library, cycles by day-of-year. |
| `ipo.py` | IPO tracking — GMP, Apply/Avoid verdict, listing performance. |

### Analysis Layer additions (V5.x)

| Module | Responsibility |
|---|---|
| `news_sentiment.py` | Google News RSS keyword sentiment per symbol — returns Positive / Neutral / Negative dict. |
| `sector_rotation.py` | Fetches 8 Nifty sector index tickers via yfinance; returns 1M and 3M return + ↑↑/↑/→/↓/↓↓ classification. |
| `patterns/` | Chart pattern detection package — `base.py` (PatternResult), `stage.py` (Weinstein stages), `vcp.py`, `ema_pullback.py`, `cup_handle.py`, `darvas.py`, `__init__.py` (registry). |

### Decision Layer additions (V5.x)

| Module | Responsibility |
|---|---|
| `eod_report.py` | EOD data: MTM P&L per position, stop/target proximity alerts, watchlist movers, next-day callouts. |
| `entry_report.py` | 9:50 AM entry zone check per opportunity: IN ZONE / CHASING / NOT YET / SKIP; overall GO/CAUTIOUS/NO_GO signal. |

### Presentation Layer (imports from any layer, never imported by analysis/decision modules)

| Module | Responsibility |
|---|---|
| `report.py` | Formatted output — top candidates table, trade setups, console-ready strings. |
| `morning_brief.py` | **Orchestrator only.** Calls modules, collects results, prints sections. Zero business logic. |
| `main.py` | Full pipeline runner — data fetch → scoring → report. Standalone screener entry point. |
| `journal_cli.py` | CLI for journal CRUD — add, close, open, history, stats, delete. |
| `automate.py` | **Orchestrator only.** 5 subcommands (screener, morning, entry, eod, weekly); wraps module output in HTML for email delivery. |
| `install_schedule.py` | Cron installer/remover — idempotent, tagged `# swing-screener-auto`. |

---

## Module Dependency Graph

```
External Sources
  yfinance, NSE APIs, screener.in, ipowatch.in
        │
        ▼
  ┌─────────────────────────────────────────────────────────────┐
  │  DATA LAYER  (no intra-project imports)                     │
  │  config.py   fetch.py   journal.py   notify.py             │
  └───────────────────────┬─────────────────────────────────────┘
                          │
                          ▼
  ┌─────────────────────────────────────────────────────────────┐
  │  ANALYSIS LAYER                                             │
  │  technical.py   patterns.py   regime.py   breadth.py       │
  │  risk.py   portfolio.py   screener_in.py   drawdown.py     │
  │  news_sentiment.py   sector_rotation.py   patterns/        │
  └───────────────────────┬─────────────────────────────────────┘
                          │
                          ▼
  ┌─────────────────────────────────────────────────────────────┐
  │  DECISION LAYER                                             │
  │  decision_engine.py   screener.py   opportunity_finder.py  │
  │  exit_signals.py   pretrade_check.py   holdings_advisor.py │
  │  backtest.py   weekly_review.py   learning.py   ipo.py     │
  │  eod_report.py   entry_report.py                           │
  └───────────────────────┬─────────────────────────────────────┘
                          │
                          ▼
  ┌─────────────────────────────────────────────────────────────┐
  │  PRESENTATION LAYER                                         │
  │  report.py   morning_brief.py   main.py   journal_cli.py   │
  │  automate.py   install_schedule.py                         │
  └─────────────────────────────────────────────────────────────┘
```

### Actual Import Wiring (as-built)

```
morning_brief.py
  └── journal.py          (get_open_trades, get_stats)
  └── exit_signals.py     (run_exit_signals, print_exit_report)
  └── drawdown.py         (get_drawdown_stats, print_drawdown_panel)
  └── decision_engine.py  (get_market_decision, get_capital_allocation,
                           get_portfolio_health, print_portfolio_panel)

decision_engine.py
  └── [self-contained — inlines regime logic, imports journal lazily
       inside print_portfolio_panel for dashboard data]

exit_signals.py
  └── journal.py          (get_open_trades)
  └── drawdown.py         (get_drawdown_stats)

pretrade_check.py
  └── journal.py          (get_open_trades)
  └── drawdown.py         (get_drawdown_stats)

opportunity_finder.py
  └── journal.py          (get_stats, get_open_trades)

holdings_advisor.py
  └── notify.py           (HOLDINGS)

weekly_review.py
  └── journal.py          (get_stats, get_open_trades)

backtest.py
  └── config.py
  └── fetch.py
  └── technical.py

main.py
  └── config.py   fetch.py   ipo.py   patterns.py   portfolio.py
  └── regime.py   report.py  risk.py  screener_in.py  technical.py

journal_cli.py
  └── journal.py  (all CRUD functions)

report.py
  └── patterns.py

notify.py (screener email builder — V5.2)
  └── patterns/           (detect_all_patterns — via _enrich_candidates)
  └── news_sentiment.py   (get_news_sentiment — via _enrich_news_sentiment)
  └── sector_rotation.py  (get_sector_strength — lazy import in main())
  └── journal.py          (get_open_trades — holdings overlap check)

eod_report.py
  └── journal.py          (get_open_trades, get_stats)
  └── config.py           (MY_WATCHLIST, CAPITAL)

entry_report.py
  └── opportunity_finder.py (get_top_opportunities)
  └── journal.py            (get_open_trades)
  └── decision_engine.py    (get_market_decision)
  └── drawdown.py           (get_drawdown_stats)

automate.py
  └── notify.py        (send_email, send_telegram — and calls notify.main() for screener)
  └── morning_brief.py (format_morning_html)
  └── weekly_review.py (format_weekly_html)
  └── entry_report.py  (get_entry_confirmation, format_entry_html)
  └── eod_report.py    (get_eod_data, format_eod_html)
```

---

## Data Flow

```
1. DATA COLLECTION
   fetch.py / screener_in.py / ipo.py
   └── Returns raw DataFrames and dicts

2. INDICATOR COMPUTATION  (Single Source of Truth — v5.7+)
   opportunity_finder._compute_indicators()
   └── EMA21/50/200, RSI(14), ADX(14), ATR(14), volume_ratio
   └── Writes ALL results to scan_snapshots via snapshot.write_batch()

   snapshot.py  ← authoritative indicator store
   └── Table: scan_snapshots (~swing_screener_journal.db)
   └── Freshness: fresh <2h, warning 2-6h, stale >6h

   technical.py  →  still used for stochastic + pattern helpers
   patterns.py   →  candlestick / breakout patterns
   regime.py     →  BULL/SIDEWAYS/BEAR (used by main.py standalone scan;
                     dashboard reads market_regime from snapshot)

3. SCORING & DECISIONS
   opportunity_finder  →  scores 1,180 stocks, writes to snapshot,
                          returns top N (Phase 2)
   dashboard           →  reads from snapshot (Phase 3)
   entry_report        →  reads from opportunity_finder (snapshot-backed)
   pretrade_check      →  reads indicators from snapshot (Phase 5),
                          fetches only live price (5d) — skips 80d download
   holdings_advisor    →  reads from snapshot when fresh (Phase 6),
                          falls back to batch download for unscanned holdings
   decision_engine     →  capital deployment, portfolio health
   exit_signals        →  EXIT / WATCH / HOLD per open position

4. PERSISTENCE
   journal.py    →  trades table in ~/swing_screener_journal.db
   snapshot.py   →  scan_snapshots table in ~/swing_screener_journal.db
   paper_engine  →  ~/swing_paper_trading.db (separate — paper positions only)

5. ANALYTICS
   drawdown.py      →  equity curve, peak drawdown
   weekly_review.py →  benchmark alpha, STCG tax, setup breakdown

6. REPORTING
   report.py        →  formatted tables and candidate cards
   morning_brief.py →  assembles all sections into the daily brief
   notify.py        →  delivers via Email + Telegram
   dashboard.py     →  Streamlit UI — pure consumer of snapshot + analytics
```

### Who Owns Snapshot Freshness

```
Scheduler (cron @ 9:20 AM)
        │
        ▼
opportunity_finder.get_top_opportunities()
        │
        ▼  write_batch()
scan_snapshots  ◄──────────────────── SINGLE WRITE PATH
        │
        ├── dashboard.py          (reads, never writes)
        ├── pretrade_check.py     (reads, never writes)
        ├── holdings_advisor.py   (reads, never writes)
        └── entry_report.py       (reads via opportunity_finder)
```

Dashboard NEVER triggers a scan. If snapshot is stale it shows a banner:
"⚠️ Snapshot is stale — run morning scan or wait for 9:20 AM cron."

---

## Dependency Rules

These rules are **permanent** and apply to every future change:

1. **No upward imports.** Data layer modules never import from analysis or decision modules. Analysis modules never import from decision or presentation modules.

2. **No circular imports.** If module A imports module B, module B must never import module A.

3. **No business logic in presentation.** `report.py`, `morning_brief.py`, and CLI tools format and display — they never compute.

4. **No database code outside `journal.py`.** SQLite access exists only in `journal.py`. Other modules call `journal.py` functions.

5. **No formatting outside presentation layer.** `print()` and string formatting for user output belong in `morning_brief.py`, CLI tools, or `report.py`. Analysis modules return dicts and DataFrames.

6. **`morning_brief.py` is an orchestrator only.** The only permitted pattern is:
   ```python
   result = some_module.compute_something()
   some_module.print_something(result)   # or format inline
   ```
   If you find yourself writing a calculation in `morning_brief.py`, it belongs in a module.

---

## Adding a New Feature

Answer these questions before writing any code:

**1. Does an existing module own this responsibility?**

- Performance metrics / expectancy / Sharpe → analytics module (future: `analytics.py`)
- Trade replay / MFE / MAE → `backtest.py` or future `replay.py`
- AI coaching / behaviour analysis → future `coaching.py`
- Portfolio allocation / exposure → `portfolio.py`
- Risk / position sizing → `risk.py`
- Market regime / breadth → `regime.py` / `breadth.py`
- Persistence → `journal.py`
- Formatting / console output → `report.py`
- Notifications → `notify.py`

If YES: extend that module. If NO: create a new focused module.

**2. Which layer does the new module belong to?**

Place it in the correct layer. It may only import from layers below it.

**3. Does it satisfy the quality checklist?**

```
✓ Single Responsibility Principle — one module, one job
✓ Low coupling — minimal imports, no circular dependencies
✓ High cohesion — all functions in the module serve the same purpose
✓ Backward compatibility — existing callers are never broken
✓ Independently testable — can be imported and called without running the full pipeline
✓ No duplicated logic — search for similar code before writing new code
```

If any item fails, redesign before implementing.

**4. How does it wire into morning_brief.py?**

```python
# In morning_brief.py — the only permitted pattern
from new_module import compute_something, print_something_panel

data = compute_something()
print_something_panel(data)
```

---

## Planned Modules (V4.0+)

These modules do not yet exist but are reserved for future features. When created they must follow the dependency rules above.

| Module | Layer | Responsibility |
|---|---|---|
| `analytics.py` | Decision | Deep performance metrics — Sharpe, Calmar, rolling win rate, equity curve |
| `replay.py` | Decision | Trade replay — MFE, MAE, trade-by-trade review |
| `coaching.py` | Decision | AI coaching — weekly lessons, behaviour pattern analysis |

---

*Last updated: V5.2 — 28 July 2026*
