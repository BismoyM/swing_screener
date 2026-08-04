# PRODUCTION READINESS DOCUMENT

**Project:** NSE Swing Screener — Premium Dashboard v2  
**Strategy Version:** v5.4 | **Indicator Version:** v3 | **Score Version:** v5  
**Branch (UI dev):** `ui/premium-redesign` | **Branch (prod):** `main`  
**Last Updated:** 2026-08-04  

---

## Table of Contents

1. [Architecture Overview](#1-architecture-overview)
2. [Module Inventory](#2-module-inventory)
3. [Dependency Graph](#3-dependency-graph)
4. [Data Flow](#4-data-flow)
5. [Cron Schedule](#5-cron-schedule)
6. [Database Schema](#6-database-schema)
7. [Recovery Procedures](#7-recovery-procedures)
8. [Failure Scenarios](#8-failure-scenarios)
9. [Monitoring Checklist](#9-monitoring-checklist)
10. [Known Limitations](#10-known-limitations)
11. [Future Roadmap](#11-future-roadmap)

---

## 1. Architecture Overview

```
┌────────────────────────────────────────────────────────────────────┐
│                         4-TIER ARCHITECTURE                        │
├──────────────┬─────────────────────────────────────────────────────┤
│  TIER 1      │  DATA LAYER                                         │
│  (fetch)     │  fetch.py · universe.py · price_fetcher.py          │
│              │  market_data.py · ipo.py · news_sentiment.py        │
├──────────────┼─────────────────────────────────────────────────────┤
│  TIER 2      │  ANALYSIS LAYER                                     │
│  (compute)   │  screener.py · technical.py · regime.py             │
│              │  opportunity_finder.py · risk.py · snapshot.py      │
│              │  holdings_advisor.py · sector_rotation.py           │
│              │  decision_engine.py · replay.py · strategy_report.py│
├──────────────┼─────────────────────────────────────────────────────┤
│  TIER 3      │  ACTION LAYER                                       │
│  (execute)   │  journal.py · paper_engine.py · paper_scheduler.py  │
│              │  broker.py · broker_auth.py · charges.py            │
│              │  audit_log.py · notify.py                           │
├──────────────┼─────────────────────────────────────────────────────┤
│  TIER 4      │  PRESENTATION LAYER                                 │
│  (display)   │  dashboard.py · ui_components.py                    │
└──────────────┴─────────────────────────────────────────────────────┘
```

**Two worktrees — never cross-contaminate:**

| Worktree | Branch | Purpose |
|---|---|---|
| `swing_screener/` | `main` | **PRODUCTION** — cron jobs run here |
| `swing_screener_ui/` | `ui/premium-redesign` | UI development |

---

## 2. Module Inventory

### Core Data (Tier 1)

| Module | Purpose | Owner | External API |
|---|---|---|---|
| `fetch.py` | OHLCV download via yfinance | Data | Yahoo Finance |
| `universe.py` | NSE+BSE stock universe (~3,800 symbols) | Data | BSE API + EQUITY_L.csv |
| `price_fetcher.py` | Single-symbol price fetch with retry | Data | Yahoo Finance |
| `market_data.py` | Nifty50/sector index data | Data | Yahoo Finance |
| `ipo.py` | Recent IPO listing data | Data | NSE web |
| `news_sentiment.py` | News headlines sentiment | Data | NewsAPI |
| `nse_holidays.py` | NSE 2026 holiday calendar | Data | Static (NSE circular) |
| `corp_actions.py` | Dividend/split/bonus alerts | Data | NSE/BSE (4h cache) |

### Analysis (Tier 2)

| Module | Purpose | Key Functions |
|---|---|---|
| `screener.py` | Per-symbol indicator computation | `analyze_symbol()` |
| `technical.py` | RSI, ADX, EMA, ATR, Stochastic | Pure pandas, `.iloc[-1]` |
| `regime.py` | Market regime detection (BULLISH/BEARISH) | `get_regime()` |
| `snapshot.py` | Read/write `scan_snapshots` SQLite | `write_batch()`, `get_all_latest()` |
| `opportunity_finder.py` | Filter + rank top opportunities | `get_top_opportunities_from_snapshot()` |
| `risk.py` | Position sizing, conviction tiers | `get_position_size()`, `adjusted_risk_pct()` |
| `holdings_advisor.py` | Score deterioration alerts | `check_all_deterioration()` |
| `decision_engine.py` | Final go/no-go decision | `get_decision()` |
| `sector_rotation.py` | Sector momentum ranking | `get_sector_scores()` |
| `replay.py` | Historical signal backtest | `run_replay()` — **look-ahead bias: NONE** |
| `strategy_report.py` | Auto performance report | `generate_strategy_report()` |
| `breadth.py` | Market breadth (advance/decline) | `get_breadth()` |
| `drawdown.py` | Portfolio drawdown tracking | `get_current_drawdown()` |

### Action (Tier 3)

| Module | Purpose | Key Functions |
|---|---|---|
| `journal.py` | Trade journal SQLite CRUD | `add_trade()`, `update_trade_status()` |
| `paper_engine.py` | Paper trade execution | `execute_signal()`, `check_exits()` |
| `paper_scheduler.py` | Orchestrates paper scan + monitor | `run_morning_scan()`, `run_monitor()` |
| `paper_analytics.py` | Paper P&L analytics | `get_paper_performance()` |
| `paper_risk.py` | Paper portfolio risk metrics | `get_paper_risk()` |
| `broker.py` | Angel One / Zerodha order API | `place_order()`, `get_ltp()` |
| `broker_auth.py` | Broker session management | `get_session()` |
| `broker_safety.py` | Kill switch + exposure limits | `is_trading_allowed()` |
| `charges.py` | NSE brokerage/STT/charges calc | `calculate_charges()` |
| `audit_log.py` | Append-only SQLite audit trail | `log()`, `get_recent()` |
| `notify.py` | Email + macOS notifications | `send_alert()` |
| `automate.py` | Cron task dispatcher | `main()` — routes morning/eod/etc. |

### Ops & Reports

| Module | Purpose |
|---|---|
| `readiness.py` | Morning readiness (9 checks) → PASS/WARN/FAIL |
| `daily_health.py` | Daily system health report (9 checks) |
| `weekly_audit.py` | Weekly trade performance audit |
| `intraday_alert.py` | Volume spike scanner ~3,800 stocks (prod only) |
| `morning_brief.py` | Pre-market brief email |
| `eod_report.py` | End-of-day summary |
| `weekly_review.py` | Weekly email digest |
| `health_check.sh` | Shell-level health check (prod) |
| `install_schedule.py` | Install/update all cron jobs |

### UI (Tier 4)

| Module | Purpose |
|---|---|
| `dashboard.py` | Main Streamlit app (~4,479 lines) |
| `ui_components.py` | 30 reusable UI functions (no business logic) |

---

## 3. Dependency Graph

```
dashboard.py
    └── ui_components.py         (pure UI — no DB, no API)
    └── opportunity_finder.py
            └── snapshot.py ──── scan_snapshots DB
            └── regime.py
            └── risk.py
    └── journal.py ───────────── trades DB (swing_screener_journal.db)
    └── paper_engine.py ──────── swing_paper_trading.db
    └── holdings_advisor.py
            └── snapshot.py
    └── corp_actions.py ──────── NSE/BSE (cached)
    └── nse_holidays.py          (static)

automate.py  (cron entry point)
    └── screener.py
            └── fetch.py ──────── Yahoo Finance
            └── universe.py ───── BSE API
            └── snapshot.py
    └── morning_brief.py
    └── eod_report.py
    └── paper_scheduler.py
            └── paper_engine.py
            └── broker.py ──────── Angel One / Zerodha
    └── notify.py ──────────────── Mailjet SMTP

intraday_alert.py  (prod-only, separate cron)
    └── universe.py
    └── notify.py
```

---

## 4. Data Flow

### Morning (09:00–09:55)

```
08:30  automate.py morning
         → morning_brief.py → Nifty futures, FII/DII, global markets
         → readiness.py     → 9 checks (kills run if FAIL)
         → notify.py        → email brief

09:00  automate.py screener
         → universe.py      → load ~3,800 symbols
         → fetch.py         → yfinance batch download (1y daily OHLCV)
         → screener.py      → compute indicators + score per symbol
         → snapshot.py      → write_batch() → scan_snapshots

09:50  automate.py entry
         → opportunity_finder.py → get_top_opportunities_from_snapshot()
                                    sector dedup (max 2/sector)
                                    dedup filter
         → risk.py           → position size per conviction tier
         → decision_engine.py → final go/no-go
         → notify.py         → email with top 5 opportunities
```

### Intraday (09:20–15:20, every 10 min)

```
*/10  intraday_alert.py
         → current_scan_window()
              09:20–10:30: full universe
              10:30–14:30: intraday_active.json (momentum stocks only)
              14:30–15:20: full universe
         → check vol_ratio ≥ 3× AND price_move ≥ 5%
         → 3-tier alert: CRITICAL / HIGH / MEDIUM
         → notify.py (email only for HIGH + CRITICAL)
```

### EOD (15:40–16:00)

```
15:30  automate.py paper_eod
         → paper_engine.py  → mark expired positions
         → paper_analytics.py → daily P&L

15:40  automate.py eod
         → eod_report.py    → positions review, tomorrow watchlist
         → notify.py        → email summary
```

### Weekly (Saturday 09:00)

```
Sat 09:00  automate.py weekly
         → weekly_review.py  → 7-day P&L, missed opps, sector review
         → notify.py         → email
```

---

## 5. Cron Schedule

| Time | Schedule | Task | Script |
|---|---|---|---|
| 08:30 | Mon–Fri | Morning brief + readiness | `automate.py morning` |
| 09:00 | Mon–Fri | Full screener scan | `automate.py screener` |
| 09:20 | Mon–Fri | Paper morning scan | `automate.py paper_scan` |
| 09:50 | Mon–Fri | Entry signals | `automate.py entry` |
| Every 10 min | Mon–Fri 09–15 | Intraday volume alerts | `intraday_alert.py` |
| Every min | Mon–Fri 09–15 | Paper monitor | `automate.py paper_monitor` |
| 15:30 | Mon–Fri | Paper EOD | `automate.py paper_eod` |
| 15:40 | Mon–Fri | EOD report | `automate.py eod` |
| 16:00 | Mon–Fri | Health check | `health_check.sh` |
| 21:30 | Mon–Fri | MF NAV update | `automate.py mf_nav` |
| 07:00 | Saturday | Universe rebuild | `automate.py universe` |
| 09:00 | Saturday | Weekly review | `automate.py weekly` |
| 07:55 | Mon–Fri | Production guard | `check_prod.sh` |

**Log file:** `~/swing_screener_cron.log`  
**Install/update cron:** `python3 install_schedule.py`

---

## 6. Database Schema

### `~/swing_screener_journal.db`

#### `trades` (11 rows as of 2026-08-04)

```sql
CREATE TABLE trades (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    symbol          TEXT NOT NULL,
    entry_date      TEXT,
    entry_price     REAL,
    stop_loss       REAL,
    target_1        REAL,
    target_2        REAL,
    target_3        REAL,
    shares          INTEGER,
    sector          TEXT,
    setup_notes     TEXT,
    score           REAL,
    exit_date       TEXT,
    exit_price      REAL,
    exit_reason     TEXT,
    pnl             REAL,
    pnl_pct         REAL,
    lesson          TEXT,
    status          TEXT,   -- OPEN | WATCHING | PARTIAL | CLOSED | CANCELLED
    setup_type      TEXT,
    risk_taken      REAL,
    r_multiple      REAL,
    pattern_snapshot TEXT,
    stage           TEXT,
    pattern_name    TEXT,
    market_regime   TEXT,
    sector_rank     INTEGER
);
```

#### `scan_snapshots` (21,769 rows as of 2026-08-04)

Key columns: `id, symbol, scan_time, data_timestamp, open, high, low, close, volume, ema21, ema50, ema200, rsi, adx, atr, volume_ratio, stoch_k, stoch_d, ret_1m, rs_pos, entry_zone_low, entry_zone_high, stop, target_1, target_2, target_3, risk_per_unit, rr_ratio, score, recommendation, market_regime, sector, strategy_version, indicator_version, score_version`

**Unique constraint:** `(symbol, scan_time)`  
**Indexes:** `scan_time DESC`, `score DESC`, `symbol`, `(symbol, scan_time DESC)`

**Version constants:**
- `INDICATOR_VERSION = "v3"`
- `SCORE_VERSION = "v5"`
- `STRATEGY_VERSION = "v5.4"`

### `~/swing_paper_trading.db`

Tables: `portfolio, positions, orders, signals`

### `audit_log.db` (in project dir)

```sql
CREATE TABLE audit_log (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    ts         TEXT NOT NULL,
    event_type TEXT NOT NULL,
    symbol     TEXT,
    details    TEXT,   -- JSON
    user       TEXT DEFAULT 'system'
);
```

---

## 7. Recovery Procedures

### Stale snapshot (missed morning scan)

```bash
cd ~/Documents/Personal/swing_screener
python3 automate.py screener          # re-run manually
python3 automate.py entry             # re-run entry signals
```

### Cron jobs lost (macOS reboot / user change)

```bash
cd ~/Documents/Personal/swing_screener
python3 install_schedule.py           # reinstalls all cron jobs
crontab -l | grep swing              # verify
```

### Universe cache stale / corrupt

```bash
rm ~/Documents/Personal/swing_screener/intraday_universe.json
python3 intraday_alert.py --build-universe
```

### Journal DB corrupt

```bash
sqlite3 ~/swing_screener_journal.db ".dump" > journal_backup_$(date +%Y%m%d).sql
# Restore:
sqlite3 ~/swing_screener_journal_new.db < journal_backup_YYYYMMDD.sql
```

### Paper trading DB reset

```bash
# CAUTION: destroys all paper history
rm ~/swing_paper_trading.db
python3 -c "import paper_engine; paper_engine._init_db()"
```

### Dashboard won't start

```bash
cd ~/Documents/Personal/swing_screener_ui
python3 -m py_compile dashboard.py   # check syntax
python3 -c "import ui_components"    # check imports
python3 daily_health.py              # full health check
```

### Email alerts not sending

```bash
# Verify Mailjet credentials
echo $MAILJET_API_KEY
echo $MAILJET_SECRET_KEY
# Test:
python3 -c "import notify; notify.send_test()"
```

---

## 8. Failure Scenarios

| Scenario | Impact | Detection | Recovery |
|---|---|---|---|
| Yahoo Finance rate-limit | Screener scan fails | `scan_snapshots` not updated today | Retry after 30 min; data has 25h freshness window |
| NSE website down | `corp_actions.py` returns [] | WARN in daily_health | Silently returns empty list — no crash |
| macOS sleep during cron | Missed cron jobs | Stale scan in `snapshot_freshness` check | Run manually, or enable `caffeinate -i` before 09:00 |
| Paper DB locked | Paper engine hang | `paper_engine` FAIL in health | `fuser ~/swing_paper_trading.db` → kill PID |
| Angel One API change | Broker module errors | `broker_status` WARN | Switch to Zerodha; update `broker.py` |
| Score formula change | All old snapshots stale | `get_all_latest()` returns 0 rows | Bump `SCORE_VERSION` constant; next scan auto-repopulates |
| Dashboard KeyError | Tab crashes | Streamlit error banner | Check `ui_components.py` — `kpi_strip` accepts both dict and tuple |
| Disk full | Cron jobs fail silently | `disk_space` FAIL in health | Archive old `scan_snapshots` rows older than 90 days |
| Broker kill switch ON | No live orders | `broker_safety.is_trading_allowed()` = False | Check `trading_mandate.py` kill switch setting |

---

## 9. Monitoring Checklist

### Daily (before 09:00)

- [ ] `python3 daily_health.py` — all checks PASS/WARN (no FAIL)
- [ ] `python3 readiness.py` — overall PASS before placing any order
- [ ] Snapshot freshness: top score > 60, symbol count > 500
- [ ] Cron jobs: 13 active lines in `crontab -l | grep swing`
- [ ] Disk: > 2 GB free

### Weekly (Saturday)

- [ ] `python3 weekly_audit.py` — review win rate, profit factor
- [ ] `python3 strategy_report.py --days 30` — EV > 0, PF > 1.5
- [ ] Review rotation candidates — exit if score dropped > 15pts
- [ ] Review missed opportunities — update watchlist
- [ ] Sector concentration: no sector > 40% of trades
- [ ] `git log --oneline -10` — confirm all commits on right branch

### Monthly

- [ ] Archive `scan_snapshots` rows older than 90 days
- [ ] Review `audit_log.db` for anomalies
- [ ] Update `NSE_HOLIDAYS_2026` if new holidays declared
- [ ] Review `config.py` thresholds vs live performance

---

## 10. Known Limitations

### Data

1. **Yahoo Finance only** — no real-time data (15-min delayed). Not suitable for intraday execution. Use only for swing trading (daily bars).
2. **No BSE real-time** — BSE stocks use same Yahoo Finance daily feed.
3. **IPO age filter** — main screener uses 12-month listing age; intraday alert relaxes to 6 months. New IPOs < 6 months are invisible.
4. **Corporate actions cache** — 4-hour TTL. Very recent announcements (< 4h) may be missed.
5. **Volume ratio** — computed vs 20-day average. Low-liquidity stocks can show inflated ratios.

### Screener

6. **`scan_snapshots` dedup** — takes latest row per `(symbol, scan_time)`. If scan runs twice on the same day, second run overwrites. Safe by design but check `UNIQUE` constraint errors in logs.
7. **`market_regime = None`** in many rows — regime detection occasionally fails. Replay engine treats `None` as a pass (no exclusion). Live screener may be stricter.
8. **Sector field** — populated from Yahoo Finance `info.sector`; ~10% of symbols return `None` → stored as empty string → shows as "Unknown" in reports.

### Replay

9. **Only 3 trading days of future data** for signals dated 2026-07-31 or later — hence 32% `NO_DATA`. Win rate of 52.7% is based on the 68% of signals that have settled. Results will be more stable after 20+ additional trading days.
10. **Stop simulation uses `low` of day** — assumes worst-case fill at stop price. Real fill may be slightly worse (gap down). Losses may be slightly understated.
11. **No slippage model** — entries assumed at `close` of signal day. Real entry will be next day's open or later. This is a known optimistic bias; factor in ~0.3–0.5% for slippage.

### Paper Trading

12. **Paper trades use `close` price** for entry — not next-open. Actual paper/live performance will differ slightly.
13. **No partial fills** — paper engine assumes 100% fill at target/stop price.

### Infrastructure

14. **macOS sleep** kills cron jobs. Use `caffeinate` or schedule MacBook to auto-wake before 08:25.
15. **No offsite backup** — journal DB and paper DB are local only. Manual `sqlite3 .dump` recommended weekly.
16. **Single machine** — no failover. If MacBook is unavailable on a trading day, all automation stops silently.

---

## 11. Future Roadmap

### Immediate (before live execution)

- [ ] **3–4 weeks continuous paper trading** — minimum before considering live
- [ ] **Regression test suite expansion** — add tests for `replay.py`, `strategy_report.py`, `daily_health.py`
- [ ] **Slippage model** — add 0.3% entry cost to all replay simulations
- [ ] **Portfolio tab completion** — finish capital map + live P&L widgets
- [ ] **Angel One dashboard** (`pc-angel-dashboard`) — needs API credential check

### Short-term (1–2 months)

- [ ] **Live execution integration** — `broker.py` → Angel One SmartAPI, paper → live switch
- [ ] **Partial exit logic** — exit 50% at T1, trail rest to T2
- [ ] **Weekly auto-email** — `weekly_audit.py` output via Mailjet every Saturday
- [ ] **Score version v6** — investigate adding relative strength vs sector index
- [ ] **Intraday 5-min data** — for more precise entry timing (separate feed)

### Medium-term (3–6 months)

- [ ] **Option hedging module** — buy protective puts on concentrated positions
- [ ] **Nifty futures hedge** — short Nifty futures when portfolio beta > 1.2 in bearish regime
- [ ] **Multi-timeframe confirmation** — weekly chart alignment check before entry
- [ ] **Machine learning score** — XGBoost on indicator features, replace linear score
- [ ] **Mobile notifications** — Pushover / Telegram alongside email

### Long-term

- [ ] **Cloud deployment** — move cron to a VPS (never depends on MacBook being awake)
- [ ] **Multi-account** — support family accounts with separate capital allocation
- [ ] **FII/DII flow integration** — weight signals higher when FII is net buyer in sector
- [ ] **Earnings calendar integration** — auto-skip entries within 5 days of earnings

---

## Appendix: Quick Reference Commands

```bash
# ── Daily startup ──────────────────────────────────────────────
cd ~/Documents/Personal/swing_screener_ui
python3 daily_health.py                        # health check
python3 readiness.py                           # readiness check

# ── Run reports ────────────────────────────────────────────────
python3 strategy_report.py --days 30          # strategy report
python3 weekly_audit.py                        # weekly audit
python3 replay.py --days 30 --min-score 70    # replay
python3 replay.py --symbol RELIANCE --days 90 # single stock

# ── Check corporate actions for holdings ──────────────────────
python3 corp_actions.py RELIANCE INFY TCS

# ── Dashboard ──────────────────────────────────────────────────
python3 -m streamlit run dashboard.py --browser.gatherUsageStats false

# ── Production checks ─────────────────────────────────────────
cd ~/Documents/Personal/swing_screener
python3 automate.py screener                   # manual scan
python3 install_schedule.py                    # reinstall cron
crontab -l | grep swing | wc -l               # count: should be 13
tail -50 ~/swing_screener_cron.log             # recent cron output

# ── DB maintenance ─────────────────────────────────────────────
sqlite3 ~/swing_screener_journal.db "SELECT COUNT(*) FROM scan_snapshots"
sqlite3 ~/swing_screener_journal.db ".dump" > backup_$(date +%Y%m%d).sql
```

---

*Generated by Copilot CLI — swing_screener project*  
*Branch: `ui/premium-redesign` | Commit: see `git log --oneline -1`*
