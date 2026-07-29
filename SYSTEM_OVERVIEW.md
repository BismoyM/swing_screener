# SYSTEM_OVERVIEW.md
## NSE Swing Screener — Complete System Reference

*Version 5.2 | Last updated: 29 July 2026*

---

## Table of Contents

1. [Overall Architecture](#1-overall-architecture)
2. [Module Responsibilities](#2-module-responsibilities)
3. [Cron Schedule](#3-cron-schedule)
4. [Configuration](#4-configuration)
5. [Report Flow](#5-report-flow)
6. [Data Sources](#6-data-sources)
7. [Cache Lifecycle](#7-cache-lifecycle)
8. [Failure Recovery](#8-failure-recovery)
9. [How to Add a New Report](#9-how-to-add-a-new-report)
10. [Project Version History](#10-project-version-history)

---

## 1. Overall Architecture

The system is organised in four tiers. Each tier has a single responsibility and only imports downward — no circular imports.

```
┌─────────────────────────────────────────────────────────────────┐
│  PRESENTATION LAYER (email, Telegram, terminal output)          │
│  automate.py · report.py · notify.py                            │
├─────────────────────────────────────────────────────────────────┤
│  DECISION LAYER (reports & signals)                             │
│  morning_brief.py · entry_report.py · eod_report.py            │
│  weekly_review.py · health_report.py                           │
├─────────────────────────────────────────────────────────────────┤
│  ANALYSIS LAYER (scoring, patterns, regime, risk)               │
│  screener.py · opportunity_finder.py · decision_engine.py       │
│  technical.py · patterns/* · regime.py · risk.py               │
│  drawdown.py · sector_rotation.py · news_sentiment.py          │
│  breadth.py · portfolio.py · pretrade_check.py                 │
├─────────────────────────────────────────────────────────────────┤
│  DATA LAYER (fetch, cache, persist)                             │
│  fetch.py · universe.py · journal.py · ipo.py                  │
│  config.py · credentials.py                                    │
└─────────────────────────────────────────────────────────────────┘
```

**Architecture constraint:** `morning_brief.py` is a coordinator only. New feature logic must go in dedicated modules (e.g. `entry_report.py`, `eod_report.py`). Only the orchestrator (`automate.py`) wires them together.

---

## 2. Module Responsibilities

### Data Layer

| Module | Purpose |
|--------|---------|
| `config.py` | All tuneable settings: capital, risk, thresholds, watchlist loader. **Edit this file to change system behaviour.** |
| `credentials.py` | Secrets: BOT_TOKEN, CHAT_ID, SMTP_USER, SMTP_PASS, EMAIL_FROM, EMAIL_TO. **Gitignored — never committed.** |
| `fetch.py` | Wraps yfinance downloads with error handling; primary data fetcher for prices and indicators |
| `universe.py` | Builds the dynamic stock universe from NSE CSV + liquidity/value filters; writes `universe_cache.json` |
| `journal.py` | SQLite trade journal — open/closed trades, P&L, R-multiples, edge analytics |
| `ipo.py` | Scrapes ipowatch.in for mainboard/SME IPO data (GMP, trend, Apply/Watch/Avoid recommendation); syncs new listings to `watchlist_ipo.json` |

### Analysis Layer

| Module | Purpose |
|--------|---------|
| `technical.py` | Computes EMA21/50/200, RSI, MACD, Bollinger Bands, ATR, ADX, volume ratio |
| `screener.py` | Applies technical criteria from `config.CRITERIA` to each stock; returns qualified candidates |
| `screener_in.py` | India-specific screener extensions |
| `opportunity_finder.py` | Ranks qualified candidates by score (tech 60 + fundamental 25 + market 15 = 100 pts); returns `get_top_opportunities()` |
| `decision_engine.py` | Market-level GO / CAUTIOUS / NO_GO signal; factors in VIX, breadth, sector momentum |
| `regime.py` | Classifies market regime: BULL / BEAR / SIDEWAYS using Nifty EMA and breadth |
| `patterns/` | Pattern recognition package: VCP, EMA Pullback, Cup & Handle, Darvas Box; `StageAnalyzer` for Weinstein Stages 1–4 |
| `risk.py` | Position sizing calculator; R-multiple engine; drawdown-aware sizing |
| `drawdown.py` | Tracks peak-to-trough drawdown; triggers reduced sizing at configurable thresholds |
| `portfolio.py` | Portfolio-level checks: sector concentration, correlation, cash available |
| `pretrade_check.py` | 10-point pre-trade checklist: regime, positions, sector overlap, earnings risk, technicals, sizing |
| `breadth.py` | Market breadth indicators: % above EMA50, advance-decline, new highs/lows |
| `sector_rotation.py` | 8 Nifty sector indices, 1M and 3M momentum, ↑↑/↑/→/↓/↓↓ classification |
| `news_sentiment.py` | Google News RSS keyword sentiment per candidate (Positive/Neutral/Negative; negative weighted 2×) |
| `exit_signals.py` | Trailing stop logic, target hit detection, time-stop rules |
| `plan_engine.py` | Trade plan builder: entry zone, stop, targets, position size, exit plan |
| `backtest.py` | Walk-forward backtest engine |
| `learning.py` | Post-trade learning: tags closed trades with lessons |
| `holdings_advisor.py` | Long-term holdings check against swing candidates |

### Decision Layer (Reports)

| Module | Purpose |
|--------|---------|
| `morning_brief.py` | 8:30 AM coordinator: regime check, top opportunities, open position alerts, pre-trade coaching |
| `entry_report.py` | 9:50 AM: live price zone check for each opportunity; GO/CAUTIOUS/NO_GO signal; T1 upside filter; tiered ENTRY READY display |
| `eod_report.py` | 3:40 PM: MTM P&L, stop/target alerts, watchlist movers, next-day callouts |
| `weekly_review.py` | Saturday 9:00 AM: closed-trade P&L, R-multiple summary, benchmark comparison, STCG tax estimate |
| `health_report.py` | Sunday 9:30 AM: universe stats, data success rates, API failures, cache age; system self-check |

### Presentation Layer

| Module | Purpose |
|--------|---------|
| `automate.py` | Orchestrator: calls each report module, wraps output in HTML (`_to_html()`), delivers via email + Telegram |
| `report.py` | NSE Screener email renderer: full HTML email with card tiering, sector table, sector rotation, IPO tracker |
| `notify.py` | `send_email()` and `send_telegram()` delivery functions |

### Utilities

| Module | Purpose |
|--------|---------|
| `main.py` | Entry point for full NSE screener (calls screener → report) |
| `install_schedule.py` | Idempotent cron installer; `--remove` and `--status` options |
| `journal_cli.py` | CLI wrapper for journal operations |
| `stock_check.py` | Ad-hoc single-stock check |
| `batch_pretrade.py` | Batch pre-trade check across watchlist |

---

## 3. Cron Schedule

Managed by `install_schedule.py`. All jobs tagged `# swing-screener-auto` for idempotent install/remove.

```
┌──────────┬───────────────────┬──────────────────────────────────────────────┐
│ Time     │ Command           │ What it does                                 │
├──────────┼───────────────────┼──────────────────────────────────────────────┤
│ 8:30 AM  │ automate.py       │ Morning Brief — regime, top opps, open pos   │
│ Mon–Fri  │ morning           │ alerts; email + Telegram                     │
├──────────┼───────────────────┼──────────────────────────────────────────────┤
│ 9:00 AM  │ main.py or        │ NSE Screener — full universe scan; email +   │
│ Mon–Fri  │ automate.py       │ Telegram with HTML card report               │
│          │ screener          │                                              │
├──────────┼───────────────────┼──────────────────────────────────────────────┤
│ 9:50 AM  │ automate.py       │ Entry Confirmation — live zone check, GO /   │
│ Mon–Fri  │ entry             │ CAUTIOUS / NO_GO signal; email + Telegram    │
├──────────┼───────────────────┼──────────────────────────────────────────────┤
│ 3:40 PM  │ automate.py       │ EOD Review — MTM P&L, stop alerts, next-day  │
│ Mon–Fri  │ eod               │ watchlist; email + Telegram                  │
├──────────┼───────────────────┼──────────────────────────────────────────────┤
│ 9:00 AM  │ automate.py       │ Weekly Review — closed-trade P&L, R-multiple │
│ Saturday │ weekly            │ summary, benchmark, tax estimate             │
├──────────┼───────────────────┼──────────────────────────────────────────────┤
│ 9:30 AM  │ automate.py       │ System Health — universe stats, data success, │
│ Sunday   │ health            │ API failures, cache age                      │
└──────────┴───────────────────┴──────────────────────────────────────────────┘
```

All jobs log to: `~/swing_screener_cron.log`

**Manage cron jobs:**
```bash
python3 install_schedule.py          # install / update all 6 jobs
python3 install_schedule.py --status # show current installed jobs
python3 install_schedule.py --remove # uninstall all jobs
```

---

## 4. Configuration

### `config.py` — the single source of truth for all settings

```python
# Capital & Risk
CAPITAL            = 300_000   # ₹3 lakhs total swing capital
RISK_PER_TRADE_PCT = 1.0       # 1% risk per trade = ₹3,000 max loss
MAX_POSITIONS      = 5         # Never hold more than 5 open positions
ATR_STOP_MULTIPLIER = 1.5      # Stop = Entry − (1.5 × ATR)

# R:R targets
RR_T1 = 1.5   # Target 1 — book 40%
RR_T2 = 2.5   # Target 2 — book 40%
RR_T3 = 4.0   # Target 3 — trail 20%

# Technical screening criteria
CRITERIA = { rsi_min: 45, rsi_max: 72, adx_min: 20, volume_multiplier: 1.5, ... }

# Universe: auto-loaded from universe_cache.json (or falls back to SECTOR_MAP)
MY_WATCHLIST = [...]            # personal watchlist for EOD movers
HOLDINGS     = [...]            # long-term holdings (sector overlap check)
SECTOR_MAP   = { sector: [symbols] }  # used for classification
```

### `credentials.py` — secrets (gitignored)

Copy from `credentials.py.example` and fill in your values:

```python
SMTP_USER        = 'you@gmail.com'
SMTP_PASS        = 'app-password'        # Gmail app password, not account password
EMAIL_FROM       = 'you@gmail.com'
EMAIL_TO         = 'you@gmail.com'
TELEGRAM_ENABLED = False                 # Set True once BOT_TOKEN verified
BOT_TOKEN        = 'your-bot-token'
CHAT_ID          = 'your-chat-id'
```

**Security:** `credentials.py` is in `.gitignore`. Never commit it. Use `credentials.py.example` as the committed template.

---

## 5. Report Flow

### Morning Brief (8:30 AM)

```
automate.py morning
  └─ morning_brief.run_full_brief()
       ├─ regime.get_regime()                  → BULL / BEAR / SIDEWAYS
       ├─ breadth.get_breadth()                → market width snapshot
       ├─ decision_engine.get_market_decision()→ GO / CAUTIOUS / NO_GO + sizing %
       ├─ opportunity_finder.get_top_opportunities() → ranked candidates
       ├─ journal.get_open_trades()            → open position alerts
       └─ pretrade_check (coaching hints)
  └─ automate._to_html() → send_email() + send_telegram()
```

### NSE Screener (9:00 AM)

```
main.py  (or automate.py screener)
  └─ universe.get_universe()                   → ~1,100–1,300 symbols
  └─ screener.run_screener()
       ├─ technical.compute() per symbol       → EMA, RSI, MACD, ATR, ADX
       ├─ patterns.detect() per candidate      → VCP, EMA Pullback, C&H, Darvas
       ├─ opportunity_finder.score()           → tech(60) + fund(25) + market(15)
       ├─ sector_rotation.get_sector_ranks()   → sector momentum table
       ├─ news_sentiment.get_news_sentiment()  → per-candidate sentiment
       └─ ipo.get_ipo_data()                   → IPO tracker (Open + Upcoming)
  └─ report.build_email_html()
       ├─ Top 10: full cards (_single_card)
       ├─ Rank 11–: compact cards (score 80–89) or one-liners (<80)
       └─ IPO tracker section (Closed IPOs filtered out)
  └─ notify.send_email() + send_telegram()
```

### Entry Confirmation (9:50 AM)

```
automate.py entry
  └─ entry_report.get_entry_confirmation()
       ├─ opportunity_finder.get_top_opportunities()  → yesterday's candidates
       ├─ yfinance 5-min intraday per symbol          → live price
       ├─ zone verdict: IN ZONE / CHASING / NOT YET / SKIP
       ├─ T1 upside filter: <0.5% upside → WATCH (not ENTRY READY)
       ├─ open position adverse-move alerts (≥3% against entry)
       └─ overall signal: GO / CAUTIOUS / NO_GO
  └─ entry_report.format_entry_report() → tiered display:
       ├─ ENTRY READY: Elite (90+) all shown, Strong (80–89) top 10, rest collapsed
       ├─ WATCH: zone near T1 or approaching
       └─ Universe Summary with Entry Conversion metric
  └─ automate._to_html() → send_email() + send_telegram()
```

### EOD Review (3:40 PM)

```
automate.py eod
  └─ eod_report.get_eod_data()
       ├─ journal.get_open_trades()    → open positions
       ├─ yfinance close prices        → MTM P&L per position
       ├─ stop/target proximity alerts (near_stop <5%, near_target <3%)
       └─ MY_WATCHLIST movers         → top 3 gainers/losers
  └─ eod_report.format_eod_report() → send_email() + send_telegram()
```

### Weekly Review (Saturday 9:00 AM)

```
automate.py weekly
  └─ weekly_review.print_weekly_review()
       ├─ journal.get_closed_trades()  → this week's closed trades
       ├─ R-multiple summary           → win rate, avg R, profit factor
       ├─ benchmark comparison         → vs Nifty 50
       └─ STCG tax estimate
  └─ automate._capture_stdout() → _to_html() → send_email() + send_telegram()
```

### System Health (Sunday 9:30 AM)

```
automate.py health
  └─ health_report.get_health_report()
       ├─ universe stats               → symbol count, last refresh date
       ├─ data success rates           → yfinance fetch success %
       ├─ cache age                    → universe_cache.json freshness
       └─ email/API status check
  └─ send_email() + send_telegram()
```

---

## 6. Data Sources

| Source | What it provides | How accessed |
|--------|-----------------|--------------|
| **yfinance** | OHLCV prices, fundamentals, earnings dates, ex-dividend dates | `yf.Ticker().history()`, `yf.download()` |
| **NSE listing CSV** | Full NSE equity universe (~1,800+ symbols) | Downloaded in `universe.py --refresh` |
| **ipowatch.in** | IPO data: GMP, subscription status, Open/Upcoming/Closed | HTML scrape in `ipo.py` |
| **Google News RSS** | News headlines for sentiment scoring | RSS fetch in `news_sentiment.py` |
| **NSEIndia** | Earnings calendar (fallback when yfinance unavailable) | Manual check prompted in report |
| **SQLite** (`journal.db`) | Trade history, open positions, R-multiples | `journal.py` |

**Known data quirks:**
- yfinance occasionally returns stale data on weekends; the system warns but does not fail
- Earnings dates are unreliable for small-cap NSE stocks — the pretrade check flags missing data as a warning, not a hard fail
- IPO GMP data from ipowatch.in is community-sourced and unofficial

---

## 7. Cache Lifecycle

| Cache file | Built by | Read by | TTL / Refresh |
|-----------|---------|--------|---------------|
| `universe_cache.json` | `universe.py --refresh` | `config.py` → all modules | Refresh weekly or when coverage drops |
| `watchlist_ipo.json` | `ipo.sync_ipo_watchlist()` | `config.MY_WATCHLIST` loader | Auto-updated each IPO run |
| `journal.db` | `journal.py` (SQLite) | Decision + analysis layers | Persistent — never auto-cleared |

### Refreshing the universe cache

```bash
python3 universe.py --refresh    # full rebuild (~10 min, downloads 1,300+ tickers)
python3 universe.py --stats      # show cache metadata (age, symbol count)
python3 universe.py              # quick load from cache (sub-second)
```

The cache stores: symbol list, sector map, liquidity filter results, and a version tag. If the cache is missing or stale (version mismatch), `config.py` falls back to the hardcoded `SECTOR_MAP`.

---

## 8. Failure Recovery

### Email delivery fails

1. Check `~/swing_screener_cron.log` for SMTP errors
2. Verify `credentials.py` has correct Gmail app password (not your account password)
3. Ensure "Less secure app access" or App Password is configured in your Google account
4. Test manually: `python3 -c "from notify import send_email; send_email('test', '<b>test</b>')"`

### yfinance returns empty or stale data

- The system logs a warning and continues with remaining stocks
- If a single symbol fails, it is marked `DATA_ERR` in the entry report and counted in the SKIP summary
- If Nifty data fails, regime defaults to SIDEWAYS (conservative)
- Run `python3 stock_check.py NIFTY50` to test the fetch path

### Universe cache is missing

- `config.py` automatically falls back to the hardcoded `SECTOR_MAP` (~80 curated stocks)
- Rebuild: `python3 universe.py --refresh`
- This takes ~10 minutes on first run (downloads 3 years of price history per symbol)

### Cron jobs stop firing

```bash
python3 install_schedule.py --status   # verify jobs are installed
crontab -l | grep swing-screener       # confirm in raw crontab
tail -50 ~/swing_screener_cron.log     # check last execution
```
- If the log shows no entries, the cron daemon may not be running: `sudo launchctl start com.vix.cron`
- Reinstall: `python3 install_schedule.py` (idempotent — safe to re-run)

### Module compile errors

```bash
python3 -m py_compile *.py patterns/*.py && echo "ALL OK"
```

If a module fails, the error output includes the file name and line number.

### Journal database corruption

```bash
sqlite3 journal.db ".tables"           # verify tables exist
sqlite3 journal.db "PRAGMA integrity_check;"
```

The journal is append-only; corruption is rare. If it occurs, restore from your last backup of `journal.db`.

---

## 9. How to Add a New Report

Follow the three-layer pattern:

**Step 1 — Create the decision module** (e.g. `midday_report.py`)

```python
def get_midday_data() -> dict:
    # Fetch, compute, return structured dict

def format_midday_report(data: dict) -> str:
    # Plain-text formatter

def print_midday_report() -> None:
    # Standalone: get_midday_data() → format → print
```

Rules:
- Import only from the analysis and data layers (never from `morning_brief.py` or other decision modules)
- Return a plain `dict` from the `get_*` function — do not mix formatting with data fetching
- The module must be runnable standalone: `python3 midday_report.py`

**Step 2 — Wire into `automate.py`**

```python
import midday_report

def run_midday() -> None:
    data = midday_report.get_midday_data()
    text = midday_report.format_midday_report(data)
    html = _to_html(text)
    send_email("Midday Check", html)
    send_telegram(f"Midday: {data['summary']}")
```

Add `'midday'` to the CLI dispatcher in `automate.py`'s `if __name__ == '__main__'` block.

**Step 3 — Schedule in `install_schedule.py`**

Add one entry to the `JOBS` list:
```python
{'time': '12 12 * * 1-5', 'cmd': 'midday', 'label': 'Midday Check'},
```

**Step 4 — Verify**

```bash
python3 midday_report.py                    # standalone test
python3 automate.py midday                  # orchestrated test
python3 -m py_compile midday_report.py      # compile check
python3 install_schedule.py --status        # confirm new job visible
```

---

## 10. Project Version History

| Version | Release date | Highlights |
|---------|-------------|-----------|
| **1.0** | 2025 | Basic NSE screener — EMA, RSI, volume filters; terminal output only |
| **2.0** | 2025 | 100-point scoring system (technical + fundamental + market tiers); sector map; morning brief |
| **3.0** | 2025 | Trading journal (SQLite); pre-trade checklist (10 checks); exit signals; drawdown tracker; weekly review |
| **3.1** | 2025 | R-multiple engine; setup classification; benchmark comparison; STCG tax estimate; journal analytics; dashboard upgrade |
| **5.0** | 27 Jul 2026 | Chart pattern recognition: VCP, EMA Pullback, Cup & Handle, Darvas Box; `PatternResult` dataclass; pattern block in screener email |
| **5.2** | 28 Jul 2026 | Phase 2 Edge Intelligence: news sentiment; sector rotation (8 indices, 1M/3M momentum); corporate event banners (earnings, ex-div); email card tiering (top 10 full / rank 11–: compact or one-liner); entry confirmation report (zone check, GO/CAUTIOUS/NO_GO, T1 upside filter, Entry Conversion metric); EOD review report; 6-job cron automation via `install_schedule.py`; IPO tracker (GMP, Apply/Watch/Avoid, Open/Upcoming only) |

---

## Quick Reference — Common Commands

```bash
# Run reports manually
python3 main.py                         # Full NSE screener
python3 automate.py morning             # Morning brief
python3 automate.py entry               # Entry confirmation
python3 automate.py eod                 # EOD review
python3 automate.py weekly              # Weekly review
python3 automate.py health              # System health

# Journal
python3 journal_cli.py add              # Log a new trade
python3 journal_cli.py open             # List open positions
python3 journal_cli.py close SYMBOL     # Close a position

# Pretrade check
python3 pretrade_check.py SYMBOL        # Single stock check
python3 batch_pretrade.py               # Check all watchlist stocks

# Universe
python3 universe.py --refresh           # Rebuild universe cache (~10 min)
python3 universe.py --stats             # Cache metadata

# Cron
python3 install_schedule.py             # Install all cron jobs
python3 install_schedule.py --status    # Show installed jobs
python3 install_schedule.py --remove    # Uninstall all jobs

# Validation
python3 -m py_compile *.py patterns/*.py && echo "ALL OK"
```

---

*This file is the authoritative system reference. Update it whenever a new module, report, or cron job is added.*
