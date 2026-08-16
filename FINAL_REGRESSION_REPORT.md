# FINAL REGRESSION REPORT — NSE AI Terminal v1.0
**Date:** 2026-08-05  
**Auditor:** Principal QA Engineer (Adversarial Regression)  
**Scope:** Full platform — 10 phases, 60 Python files, 2 SQLite databases, Streamlit dashboard  
**Methods:** Static analysis, import testing, runtime execution, DB inspection, cron audit, UI audit, failure simulation

---

## EXECUTIVE SUMMARY

The platform has **3 P0 blockers**, **12 P1 issues**, and **18 P2 issues** confirmed through runtime evidence. Several bugs have been actively causing failures in production runs (evidenced in cron logs). The intraday alert system is completely non-functional. The dashboard Portfolio tab renders Journal content. Every paper_scan run silently drops dozens of symbols.

The cron daemon was not running at audit time — all scheduled jobs were dead.

---

## PHASE 1 — STATIC VALIDATION

### Findings

**[P0] SYNTAX ERROR: `intraday_alert.py:513`**  
`IndentationError: unexpected unindent`  
The `send_email()` function (line 466) contains a `try:` block at line 491 with no `except` or `finally` clause. The outer `try` wraps the entire SMTP retry loop but is unclosed. Python raises `IndentationError` when it encounters `def is_market_hours():` at column 0 (line 513) while still expecting an `except`/`finally`.  
**Runtime confirmation:** Cron log shows `IndentationError: unexpected unindent` at 15:10, 15:19, 15:29, 15:30 on 2026-08-05 — every 10-minute intraday alert job has been failing.  
**Impact:** The entire `intraday_alert.py` module cannot import. All intraday volume spike alerts are silently disabled.

**[P3] Duplicate function names across modules**  
`grep -h "^def "` finds these duplicated across multiple files: `_connect()`, `_fetch_vix()`, `_fmt_time()`, `_print_report()`, `_stars()`, `main()`. These are private helpers in separate modules (not naming conflicts at runtime), but indicate copy-paste code that should be extracted to shared utilities.

**[P2] Dead code: `if True else {}` in `paper_engine.py:438`**  
```python
return get_all_positions(1)[0] if True else {}
```
The `else {}` branch is unreachable. More critically, after opening a new position via `INSERT`, the code opens a fresh connection and returns `ORDER BY entry_date DESC LIMIT 1` — which can return the wrong position under concurrent load.

**[P3] TODO/FIXME markers present**  
```
opportunity_finder.py:185: # BUG-8 fix: computed above (None if < 200 days)
opportunity_finder.py:204: # BUG-9 fix: last completed OHLCV candle
snapshot.py:199: init_db() # BUG-6 fix
snapshot.py:202: # BUG-1 fix: connection always closed
```
Historical bug-fix comments remain embedded in production code. These are low-risk cosmetically but indicate the bug-fixing process was done inline rather than via tests.

**[P1] Missing SSL verification in 3 files**  
```
entry_report.py:54-56  — ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE
market_data.py:222-224 — same pattern (NSE data fetcher)
mf_tracker.py:98-100   — same pattern (MF NAV fetcher)
```
All live price data can be MITM-intercepted. The comment in `mf_tracker.py` attributes this to "LibreSSL incompatibility on macOS" — the correct fix is `pip install certifi` and setting `REQUESTS_CA_BUNDLE`, not disabling TLS entirely.

**[P3] `__import__()` used as lazy imports**  
`paper_qa_report.py:171-174`, `market_data.py:418` use `__import__("paper_engine")` instead of standard imports. Bypasses module cache behavior and hides dependencies from static analysis tools.

**[P2] `swing_journal.db` and `paper_trading.db` in project directory are 0-byte stubs**  
The actual databases are at `~/swing_paper_trading.db` (504K, active) and `~/swing_screener_journal.db` (53MB, 31,236 rows). The 0-byte files in the project directory are artifacts from an earlier design. Any backup system copying the project directory gets empty files and believes it has backed up the databases.

**[P3] Hardcoded paths (not from config)**  
`paper_engine.py:66`: `DB_PATH = os.path.expanduser("~/swing_paper_trading.db")` — hardcoded home-directory path. If the user changes their username or moves to a server, this silently creates a new empty DB.

---

## PHASE 2 — EXECUTION VALIDATION

### Module Import Test (all core modules)
All 25 core modules import successfully:  
`config`, `universe`, `fetch`, `technical`, `risk`, `decision_engine`, `paper_engine`, `snapshot`, `journal`, `screener`, `opportunity_finder`, `entry_report`, `pretrade_check`, `readiness`, `regime`, `breadth`, `sector_rotation`, `morning_brief`, `weekly_audit`, `corp_actions`, `paper_analytics`, `paper_risk`, `paper_qa_report`, `replay`, `drawdown` — all **OK**

**EXCEPTION:** `intraday_alert` fails with `SyntaxError`.

### Workflow Execution Findings

**[P1] `opportunity_finder.get_top_opportunities()` — yfinance TypeError on every run**  
```
8 Failed downloads:
['JSWENERGY.NS', 'BSOFT.NS', 'IRFC.NS', ...]: TypeError("'NoneType' object is not subscriptable")
```
Confirmed across 10+ days of cron log entries. Dozens of symbols fail per run. The error occurs when yfinance returns `None` for a batch download and downstream code does `data['Close'][sym]` without a None guard. The `except (ValueError, TypeError)` in `fetch.py:206` catches and logs it, but affected symbols are silently skipped. This means:
- Valid breakout candidates may be missed on days they happen to fail
- The paper_monitor may miss live price data for open positions during a failure run

**[P0] Cron daemon not running**  
`health_check.sh` confirmed at audit time: `STATUS: CRITICAL — Cron daemon: NOT running — all scheduled jobs are dead!`  
All 14 cron jobs (morning brief, screener, paper_scan, paper_monitor × 420/day, entry report, EOD, weekly, health) are disabled.  
**Note:** Evidence in cron log shows the daemon was running earlier in the trading day (activity logged at 09:00, 09:15, 09:25, 09:50, 15:40, 18:40 IST) but was not running at audit time. The cron daemon stopped after market close.

**[P2] Health check does not detect `intraday_alert.py` syntax error**  
The health check script reports: `Syntax check: all core modules clean` — but it does not check `intraday_alert.py`. The syntax error has been silently failing in production for an unknown period. This is a coverage gap in the health check.

**[P2] `daily_health.py` references non-existent table**  
`daily_health.py` uses `DB_PATH = os.path.expanduser("~/swing_screener_journal.db")` and internally references a `snapshots` table that does not exist. The real table is `scan_snapshots`. Any `_db_size()` query fails silently.

---

## PHASE 3 — DATA CONSISTENCY

### Pipeline: Snapshot → Entry → Paper Trade → Journal

**Snapshot data (31,236 rows in `~/swing_screener_journal.db`):**  
- 675 symbols in latest scan (2026-08-05T12:43:44)
- All 25 randomly sampled symbols pass required-field checks: `score`, `confidence`, `stop`, `target_1`, `target_2`, `entry_zone_low`, `entry_zone_high`, `rr_ratio` — all populated
- No stop-above-entry or target-below-entry errors found in sample
- **Integrity: PASS**

**Paper Trading positions (6 open, `~/swing_paper_trading.db`):**  
- All 6 positions have valid `entry_price`, `stop_loss`, `target_1`, `target_2`, `score`, `confidence`
- Stop loss is below entry for all 6 (correct)
- Total portfolio: ₹1,013,522 (started ₹1,000,000), +1.11% — consistent with daily snapshots

**Score mismatch between positions and current snapshots (expected, not a bug):**  
| Symbol | Position Score (at entry) | Current Snapshot Score |
|--------|--------------------------|------------------------|
| GANESHBE | 99 | 80 |
| TTKPRESTIG | 93 | 62 |
| PFOCUS | 88 | 80 |
| KPITTECH | 86 | 59 |
| HESTERBIO | 93 | 79 |
| SUBROS | 85 | 72 |

Scores are stored at entry-time (correct design). However, 3 of 6 positions have current scores below 70 (TTKPRESTIG: 62, KPITTECH: 59). The system does not surface this "score decay" to the user as an exit signal consideration. **This is a feature gap, not a data bug.**

**Journal (11 trades in `~/swing_screener_journal.db`):**  
The `trades` table has 11 rows (paper trades). These are separate from `paper_trading.db` and appear to be manually-entered journal entries. No cross-validation mechanism exists between the two databases.

**[P2] No cross-validation between `paper_trading.db` positions and `swing_screener_journal.db` trades**  
The two databases are completely independent. A position in `paper_trading.db` is not automatically reflected in the journal. Manual entry is required.

---

## PHASE 4 — DATABASE VALIDATION

### `~/swing_paper_trading.db` (504K, active)
- **Integrity:** PASS (`PRAGMA integrity_check` = ok)
- **WAL files:** None (clean state)
- **Tables:** portfolio (1 row), positions (6 open), signals (2,605 rows), orders (7 rows), exits (1 row), daily_snapshots (3 rows), pending_approvals (0 rows)
- **[P2] No indexes** on any table. Hot-path queries (`WHERE status='OPEN'`, `WHERE symbol=?`) do full-table scans on every monitor cycle.
- **[P2] No UNIQUE constraint** on `positions(symbol)` for OPEN status. A scheduler re-run or double-click could INSERT duplicate positions for the same symbol, double-debiting `portfolio.cash`.
- **[P2] No UNIQUE constraint** on `signals(symbol, signal_date)`. Re-running the screener intraday creates duplicate signal rows, inflating analytics counts.
- **[P3] No `PRAGMA busy_timeout`** set. Concurrent writes from Streamlit threads raise `OperationalError: database is locked`.

### `~/swing_screener_journal.db` (53MB, active)
- **Integrity:** PASS
- **Tables:** `scan_snapshots` (31,236 rows), `trades` (11 rows)
- **[P3] No UNIQUE constraint** on `trades(symbol, entry_date)`. Re-running `add_trade()` creates ghost duplicates.
- **freelist_count: 0** — no wasted space (database is not bloated from deletes)
- **[P3] 53MB for 31,236 rows** ≈ 1.7KB/row. The `scan_snapshots` schema has 60+ columns per row with TEXT fields (`patterns`, `setup_type`, `why_narrative`). Growth rate: ~1,700 rows/day at 666 symbols/scan. At this rate, the DB will reach **500MB in ~6 months** with no purge policy enforcement.

### 0-byte stubs in project directory
- `swing_screener/paper_trading.db` — 0 bytes, empty stub
- `swing_screener/swing_journal.db` — 0 bytes, empty stub
- **[P2]** Confusing: any backup tool or developer looking at the project directory sees "databases" that contain nothing.

---

## PHASE 5 — FAILURE TESTING

**Missing snapshot:** `paper_engine.py:run_paper_scan()` reads from the snapshot DB. If the screener hasn't run and snapshot DB has no recent rows, `get_top_opportunities()` returns an empty list. Result: scan exits cleanly with `[PAPER] No opportunities found` log line. **Graceful.**

**Missing JSON (universe_cache.json):** `universe.py` catches `FileNotFoundError` and returns an empty list with a warning. `morning_brief.py` and `paper_scheduler.py` check for empty universe and abort. **Graceful.**

**Weekend/holiday:** `paper_scheduler.py` checks `_is_market_day()` before running. Returns early. **Graceful for 2026.** **P0-RISK in 2027** (see Phase 8).

**yfinance timeout/None return:** Error is caught at the batch level and logged. Affected symbols are skipped. **Partially graceful — silent data loss continues across all runs.**

**Corrupted token file:** `broker_auth.py` wraps JSON load in `try/except` and falls back to empty dict, triggering re-login. **Graceful.**

**Angel One unavailable:** SmartConnect raises an exception on connection. Cron log confirms this with `[Errno 8] nodename nor servname provided` repeated errors. The broker wrapper catches this and returns `None` price. **Graceful but logged noisily.**

**[P2] Non-atomic file writes:**  
All 14 JSON state files use `open(path, "w")` with no atomic `os.replace()` pattern. A SIGKILL during write truncates the file. The broker token file is the most dangerous: corrupt `~/swing_broker_tokens.json` requires full broker re-login.

**[P3] No retry on universe_cache rebuild:**  
If the network fails mid-universe-rebuild, the cache is not written and the next run sees yesterday's universe. No partial-write detection.

---

## PHASE 6 — PERFORMANCE

**Dashboard (5,616 lines):** Not benchmarked live (Streamlit required), but structural analysis reveals:  
- Every tab render calls `@st.cache_data` loaders. Cache TTL is set correctly on most loaders.
- **[P2]** `tab_alerts._load_history()` reads 5 JSON files on every render with no cache decorator.
- **[P2]** Auto-refresh `st.rerun()` fires full-page re-execution every 5 minutes from `tab_intraday` AND `tab_alerts` independently. If they misalign, effective rerun rate is every 2.5 minutes.

**Paper monitor (360 invocations/day):**  
- **[P1]** `get_market_decision()` downloads 300d of NSEI + 5d VIX on every invocation. Market regime does not change minute-to-minute. Estimated 420+ yfinance API calls per day just for regime data.
- **[P2]** `_init_db()` runs schema migration on every module import (360× per day). `PRAGMA table_info(positions)` executes 4× per import. No module-level flag to skip after first run.

**Opportunity finder:**  
- Batch downloads from yfinance for 666 symbols. Multiple symbols fail per run (TypeError). The error handler catches the batch and retries individual symbols — this creates extra API calls on failures.

**Journal DB growth:**  
- 31,236 rows / (estimated) 25 days = ~1,250 rows/day. No automated purge. `purge_old(days=30)` function exists in `snapshot.py` but is not called from any cron job.

---

## PHASE 7 — SECURITY

*(Full details in PRODUCTION_RISK_REPORT.md)*

| ID | Severity | Finding |
|----|----------|---------|
| SEC-1 | P1 | Broker token file 644 (world-readable); should be 600 |
| SEC-2 | P1 | Credentials hardcoded in `credentials.py` (not env vars) |
| SEC-3 | P1 | Telegram BOT_TOKEN in URL path; leaks on connection error print |
| SEC-4 | P1 | Zerodha API key printed to stdout as part of login flow |
| SEC-5 | P2 | Non-atomic file writes on 14 state files including token file |
| SEC-6 | P2 | No timeout on `subprocess.run()` in `notify.py` |
| SEC-7 | P3 | Token expiry is local-date-only; revoked tokens appear valid |
| SEC-8 | P3 | SMTP exceptions may echo credentials in some server configs |

---

## PHASE 8 — CRON VALIDATION

**Active crontab (14 jobs):**
```
0  9  * * 1-5   automate.py morning
15 9  * * 1-5   automate.py screener
25 9  * * 1-5   automate.py paper_scan
50 9  * * 1-5   automate.py entry
*  9-15 * * 1-5 automate.py paper_monitor  ← 420 invocations/day
30 15 * * 1-5   automate.py paper_eod
40 15 * * 1-5   automate.py eod
30 21 * * 1-5   automate.py mf_nav
0  7  * * 6     automate.py universe
0  9  * * 6     automate.py weekly
30 9  * * 0     automate.py health
55 7  * * 1-5   check_prod.sh
0  16 * * 1-5   health_check.sh
*/10 9-15 * * 1-5  intraday_alert.py  ← SYNTAX ERROR, ALWAYS FAILS
```

**[P0] Cron daemon not running** at audit time. All 14 jobs silently disabled.

**[P0] `intraday_alert.py` syntax error** — the 14th job (`*/10 9-15`) has been failing every 10 minutes since at least 15:10 IST today. Confirmed by cron log.

**[P0] `install_schedule.py` is a trap** — it hardcodes `PYTHON = '/usr/bin/python3'` (system Python 3.9.6). The production crontab correctly uses `venv/bin/python3`. Re-running this script would replace all 14 jobs with broken system-Python invocations, silently breaking all yfinance/pandas imports. Schedule times also differ from production.

**[P0] NSE holiday list expires 2026-12-31:**  
`paper_scheduler.py:53-58` hardcodes:
```python
NSE_HOLIDAYS_2026 = {"2026-01-26", "2026-03-17", ...}
```
From 2027-01-01, all holidays are treated as trading days. The platform will attempt paper trades on Republic Day, Holi, Good Friday, etc.

**[P2] Dependency chain fragility:**  
`paper_scan` (9:25 AM) depends on snapshot written by `screener` (9:15 AM). The 10-minute window is tight — if the screener takes >10 minutes (possible with 666 symbols + yfinance errors), paper_scan reads yesterday's snapshot. No staleness check before executing paper_scan.

**[P2] paper_monitor comment vs deployment mismatch:**  
Docstring says "every 5 min", deployed as every 1 minute (`* 9-15`). Combined with the 300d Nifty download on each invocation, this creates 5× the intended API load.

**[P1] No alerting on cron job failure:**  
Individual jobs that fail write to `~/swing_screener_cron.log` but do not send notifications. `check_prod.sh` and `health_check.sh` run once per day — they do not monitor real-time job failures. A job could fail silently for a week before the weekly review catches it.

---

## PHASE 9 — UI VALIDATION

*(Full details in BUG_REGISTER.md)*

**[P0] Journal section (420 lines) rendered inside Portfolio tab**  
`dashboard.py:3385–3803`: A `# TAB 6 — JOURNAL` comment at column 0 creates the illusion that a new tab block has started, but all 420 subsequent lines remain inside `with tab_portfolio:`. The actual `with tab_journal:` doesn't start until line 3804. Users see the Portfolio tab with mixed content; the Journal tab is missing its EOD section.

**[P1] Plotly equity curve invisible**  
`dashboard.py:3873-3883` passes CSS custom property strings (`var(--accent)`, `var(--border)`) as Plotly color arguments. Plotly does not resolve CSS vars — the equity curve line, markers, baseline, and gridlines are invisible.

**[P1] 7 undefined CSS custom properties**  
`--gain-bg`, `--loss-bg`, `--warn-bg`, `--info-bg`, `--accent-muted`, `--border-medium`, `--radius-xl` are referenced in `dashboard.py`, `tab_alerts.py`, and `ui_components.py` but never defined in the `:root {}` block. Result: all badge backgrounds, glass panels, and status cards are transparent.

**[P1] Entry tab has no error boundary**  
`dashboard.py:2835-2836`: `_render_entry_tab()` called with no try/except. Uncaught exceptions crash the entire Entry tab.

**[P2] `a["logged_at"]` KeyError in global alert banner**  
`dashboard.py:1294`: Hard key access (not `.get()`) silently swallows the banner via outer `except Exception: pass`.

**[P2] Auto-refresh `st.rerun()` causes full-page reruns every 2.5-5 minutes**  
Two independent timers (`tab_intraday` and `tab_alerts`) both call `st.rerun()`, discarding user interactions mid-session.

---

## PHASE 10 — CODE QUALITY

**[P3] `dashboard.py` is 5,616 lines** — untestable as a unit. No tab-level isolation.

**[P3] Zero test coverage for core trading modules:**  
The following have no test files: `paper_engine.py`, `paper_risk.py`, `paper_scheduler.py`, `risk.py`, `decision_engine.py`, `broker.py`, `automate.py`.

**[P3] Magic numbers not centralized:**  
EMA spans (200, 50, 21), RSI thresholds (58, 42), VIX thresholds (22, 17, 13), regime score cutoffs (≥3 BULL, ≤-1 BEAR), drawdown percentages (10%, 6%, 3%) are bare literals in `decision_engine.py`, not in `config.py`.

**[P3] Conviction tier thresholds in `risk.py`, not `config.py`:**  
`CONVICTION_TIERS = {"HIGH": {"min_score": 85, ...}}` directly controls position sizing but lives outside the config module.

**[P3] `SECTOR_MAP_LITE` in `decision_engine.py` covers only 8 stocks** — makes sector diversification analysis meaningless for any position not in the hardcoded list.

---

*See BUG_REGISTER.md for the complete prioritized defect list.*  
*See PRODUCTION_RISK_REPORT.md for security and risk assessment.*  
*See PERFORMANCE_SUMMARY.md for performance findings.*
