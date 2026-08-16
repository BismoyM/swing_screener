# BUG REGISTER — NSE AI Terminal v1.0
**Date:** 2026-08-05 | **Adversarial Regression** | Total defects: 44

---

## P0 — MUST FIX IMMEDIATELY (Platform non-functional without these)

---

### BUG-001 · `intraday_alert.py` — Syntax Error, Module Cannot Load
**File:** `intraday_alert.py:491-513`  
**Evidence:** Cron log confirms `IndentationError: unexpected unindent` at 15:10, 15:19, 15:29, 15:30 on 2026-08-05 — every 10-minute alert job has been failing.  
**Root cause:** `send_email()` opens a `try:` block at line 491 (outer SMTP retry wrapper) with no matching `except` or `finally`. Python's parser raises `IndentationError` when it reaches `def is_market_hours():` at line 513 (module-level, column 0) while still waiting for the outer try's except.  
**Impact:** Entire module cannot compile. ALL intraday volume spike alerts are silently disabled. Cron job fires every 10 min during 9:00-15:59 and fails every time.  
**Fix:** After `return False` on line 508, add:
```python
    except Exception:
        print("[alert] Unexpected email error", file=sys.stderr)
        return False
```
(Or simply remove the redundant outer `try:` since the inner retry loop already handles all exceptions.)

---

### BUG-002 · Cron Daemon Not Running
**Evidence:** `health_check.sh` at audit time: `STATUS: CRITICAL — Cron daemon: NOT running — all scheduled jobs are dead!`  
**Impact:** All 14 scheduled jobs (morning brief, screener, paper_scan, paper_monitor ×420/day, entry, EOD, weekly, health) are disabled when daemon is down.  
**Fix:** `sudo launchctl load -w /System/Library/LaunchDaemons/com.vix.cron.plist` OR reboot. Verify with `crontab -l` then manually test `automate.py morning`.  
**Note:** There is no alerting mechanism when cron dies. A watchdog is needed (see BUG-025).

---

### BUG-003 · `install_schedule.py` Would Destroy Working Crontab if Re-Run
**File:** `install_schedule.py` (PYTHON path, job times)  
**Root cause:** Script hardcodes `PYTHON = '/usr/bin/python3'` (system Python 3.9.6). Production crontab correctly uses `venv/bin/python3`. Re-running the script replaces all 14 jobs with system-Python invocations, breaking all yfinance/pandas/etc imports.  
**Secondary issue:** Job times in `install_schedule.py::JOBS` differ from deployed crontab (e.g., morning at `30 8` vs deployed `0 9`).  
**Impact:** Running this script to "reinstall" or "update" the schedule is a destructive operation.  
**Fix:** Update `PYTHON = os.path.join(SCRIPT_DIR, 'venv', 'bin', 'python3')` and reconcile JOBS times with the deployed crontab. Add a comment: `# DO NOT RE-RUN without reviewing diff against crontab -l`.

---

### BUG-004 · NSE Holiday List Expires 2026-12-31
**File:** `paper_scheduler.py:53-58`  
**Root cause:** `NSE_HOLIDAYS_2026` is a hardcoded Python set. `_is_market_day()` returns `True` for any date not in this set and any day of the week Mon-Fri. From 2027-01-01 onwards, all holidays (Republic Day, Holi, etc.) are treated as trading days.  
**Impact:** Platform attempts paper trades on market holidays from January 2027.  
**Fix:** Fetch holidays dynamically via NSE API, OR add `NSE_HOLIDAYS_2027` before December 31. Add a startup assertion:  
```python
assert date.today().year <= 2026, "Update NSE_HOLIDAYS list for next year"
```

---

## P1 — FIX BEFORE CONTINUOUS PAPER TRADING

---

### BUG-005 · Dashboard Journal Section Rendered Inside Portfolio Tab
**File:** `dashboard.py:3385-3803`  
**Root cause:** A `# TAB 6 — JOURNAL` comment at column 0 (line 3385) creates the visual impression that a new tab block starts, but the indentation continues at 4 spaces, placing all 420 subsequent lines inside `with tab_portfolio:`. The actual `with tab_journal:` begins at line 3804.  
**Impact:** Portfolio tab renders its own content PLUS ~420 lines of journal-style content (a second EOD button, second hero KPI strip, second positions list). Journal tab is missing its EOD section and duplicated content.  
**Fix:** Verify the exact block boundary and either dedent lines 3387-3803 under `with tab_journal:` or restructure the two blocks.

---

### BUG-006 · `config.py` SECTOR_MAP Duplicate Keys Erase ~120 Stocks
**File:** `config.py`  
**Root cause:** Three sector keys are defined twice:
- `New-Age`: first definition (32 stocks: ETERNAL, PAYTM, NAUKRI, etc.) silently overwritten by second definition (4 stocks: AMAGI, VENTIVE, CAPILLARY, ONMOBILE)
- `Auto-Ancillary`: first definition (46 stocks: MOTHERSON, TIINDIA, BHARATFORG, BALKRISIND, MRF, TVSMOTOR, etc.) overwritten by 3 stocks
- `Chemicals`: first definition (~40 stocks: PIDILITIND, SRF, DEEPAKNTR, NAVINFLUOR, etc.) overwritten by 3 stocks  
**Impact:** 
- ~120 stocks return `'Other'` in all sector lookups, including `DEEPAKNTR` (an active holding)  
- `MAX_STOCKS_PER_SECTOR` enforcement is wrong for these sectors  
- Sector concentration analysis in portfolio health is broken  
- WATCHLIST from `universe_cache.json` is unaffected (different pipeline) but dashboard/risk checks are wrong  
**Fix:** Remove the duplicate dict keys. Merge both definitions under the correct sector name.

---

### BUG-007 · Plotly Equity Curve Invisible — CSS Vars Passed to Plotly
**File:** `dashboard.py:3873, 3877, 3881, 3883`  
**Root cause:** Lines pass `color="var(--accent)"`, `color="var(--bg-base)"`, `line_color="var(--border)"` to Plotly. Plotly does not resolve CSS custom properties. These strings are invalid color values.  
**Impact:** Equity curve line is invisible, markers have no color, baseline rule is invisible, gridlines disappear. The chart frame renders but shows nothing.  
**Fix:** Replace with hardcoded hex values that match the theme: e.g., `"#7C6EFA"` for accent, `"#05050A"` for bg-base, `"rgba(255,255,255,0.06)"` for border.

---

### BUG-008 · 7 Undefined CSS Custom Properties — All Badges/Panels Transparent
**Files:** `dashboard.py`, `ui_components.py`, `tab_alerts.py`  
**Root cause:** The CSS `:root {}` block defines `--gain-dim`, `--loss-dim`, `--warn-dim`, `--info-dim`, `--accent-dim` but the following are referenced and never defined:

| Missing variable | Used in | Impact |
|---|---|---|
| `--gain-bg` | `tab_alerts.py:115`, `ui_components.py:742,848`, `dashboard.py:2538` | NEW badge, PASS checklist, market open badge backgrounds transparent |
| `--loss-bg` | `tab_alerts.py:239`, `ui_components.py:744,850`, `dashboard.py:2540,5333` | FAIL checklist, market close badge backgrounds transparent |
| `--warn-bg` | `tab_alerts.py:239`, `ui_components.py:743,849,881` | WARN checklist, status_card backgrounds transparent |
| `--info-bg` | `ui_components.py:742` | coach_card info variant transparent |
| `--accent-muted` | `ui_components.py:199,395,537` | section_header count pill, empty_state CTA transparent |
| `--border-medium` | `ui_components.py:322` (glass_panel) | All glass panels — border invisible |
| `--radius-xl` | `ui_components.py:322` (glass_panel) | All glass panels — border-radius silently missing |

**Fix:** Add to the CSS `:root {}` block:
```css
--gain-bg: rgba(16, 185, 129, 0.08);
--loss-bg: rgba(239, 68, 68, 0.08);
--warn-bg: rgba(245, 158, 11, 0.08);
--info-bg: rgba(99, 102, 241, 0.08);
--accent-muted: rgba(124, 110, 250, 0.15);
--border-medium: rgba(255, 255, 255, 0.12);
--radius-xl: 16px;
```

---

### BUG-009 · Broker Token File World-Readable (644 permissions)
**File:** `broker_auth.py:57-59`, `~/swing_broker_tokens.json`  
**Evidence:** `ls -la ~/swing_broker_tokens.json` → `-rw-r--r--@` (644)  
**Root cause:** `_save()` writes with default `open()` permissions; no `os.chmod()` call.  
**Impact:** Any process or user account on this Mac can read all live broker access tokens (Zerodha, Angel One, Fyers, Upstox) from `~/swing_broker_tokens.json`.  
**Fix (one line):** Add after `json.dump()` in `broker_auth.py:58`:
```python
os.chmod(TOKEN_FILE, 0o600)
```

---

### BUG-010 · `open_position()` Returns Wrong Position Under Concurrent Load
**File:** `paper_engine.py:438`  
**Root cause:** After committing an INSERT, a new connection queries `ORDER BY entry_date DESC LIMIT 1`. Under concurrent execution, a different position created between the INSERT and the SELECT could be returned. Additionally, the dead code `if True else {}` indicates this was patched without cleanup.  
**Impact:** A race condition (possible if Streamlit approval fires concurrently with paper_scan) could return the wrong position record to the caller, causing incorrect risk calculations.  
**Fix:** Query by `cur.lastrowid` within the same connection before closing it, not by `entry_date` ordering on a new connection.

---

### BUG-011 · SSL Certificate Verification Disabled in 3 Price Data Paths
**Files:** `entry_report.py:54-56`, `market_data.py:222-224`, `mf_tracker.py:98-100`  
**Root cause:** `ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE` in all three. Comment in `mf_tracker.py` cites "LibreSSL incompatibility on macOS."  
**Impact:** All NSE live price data, MF NAV data, and entry report data are fetched without TLS verification. MITM attack can inject false prices into trading decisions.  
**Fix:** `pip install certifi && export REQUESTS_CA_BUNDLE=$(python -m certifi)`. Remove the SSL overrides.

---

### BUG-012 · `daily_health.py` Gives False PASS for `intraday_alert.py` Syntax Error
**File:** `daily_health.py` (automation_status check)  
**Root cause:** Checks only `os.path.exists(prod_alert)` — file exists, so it passes. No syntax or import check.  
**Impact:** The health report reports `✓ Core modules: all 8 found` and `✓ Syntax check: all core modules clean` even though `intraday_alert.py` has a fatal syntax error. This masked BUG-001.  
**Fix:**
```python
import py_compile
try:
    py_compile.compile(prod_alert, doraise=True)
    checks.append("intraday_alert.py ✓")
except py_compile.PyCompileError:
    checks.append("intraday_alert.py SYNTAX_ERROR")
    status = "FAIL"
```

---

### BUG-013 · `LTIM` Ticker Stale in `config.py` — Returns HTTP 404
**File:** `config.py` (IT sector map)  
**Root cause:** `LTIM` is the old ticker for LTIMindtree. Current NSE symbol is `LTIMINDTECH`.  
**Impact:** Screener shows "Data unavailable: LTIM" on every run; stock is excluded from IT sector analysis.  
**Fix:** Change `'LTIM'` → `'LTIMINDTECH'` in `config.py`.

---

### BUG-014 · 300d Nifty Download on Every 1-Minute Monitor Tick
**File:** `decision_engine.py:49`, `paper_scheduler.py:503-506`  
**Root cause:** `run_position_monitor()` calls `get_market_decision()` on every invocation; `get_market_decision()` always calls `_nifty_regime_inline()` (yfinance 300d download) and `_fetch_vix()` (5d download). Cron runs paper_monitor every minute from 9:00-15:59.  
**Impact:** ~420 yfinance API calls/day just for market regime data. Regime doesn't change minute-to-minute. Risk of yfinance rate limiting that could block all price fetches.  
**Fix:** Cache regime result with a 15-minute TTL in a `paper_settings` DB key, or cache at module-level with timestamp comparison.

---

### BUG-015 · `scan_snapshots` Allows Invalid `stop >= close` Rows
**File:** `snapshot.py:_write_one()`  
**Evidence:** HARDWYN (close ≈ 11.24, stop = 11.74) written across 8 consecutive scans today with `snapshot_status='ok'`.  
**Root cause:** `write_snapshot()` has no validation that `stop < close` before writing. Invalid rows get `recommendation='SKIP'` (correct for now) but the bad data persists in the DB.  
**Impact:** A future scoring change lifting a stop≥close symbol into the entry engine would route an invalid trade. Analytics on average stop distance are skewed.  
**Fix:** Add to `_write_one()`:
```python
if row.get('stop') and row.get('close') and row['stop'] >= row['close']:
    row['recommendation'] = 'SKIP'
    row['skip_reason'] = f"stop ({row['stop']}) >= close ({row['close']})"
```

---

### BUG-016 · No Log Rotation — Cron Log Grows Without Bound
**File:** `automate.py` (`_log()` function)  
**Root cause:** `open(log_path, 'a')` with no size limit. No `RotatingFileHandler`. Paper_monitor fires 420×/day.  
**Impact:** `~/swing_screener_cron.log` already 1.3MB after ~5 days. Projected growth: ~500MB/year.  
**Fix:** Replace with:
```python
import logging.handlers
handler = logging.handlers.RotatingFileHandler(log_path, maxBytes=5_000_000, backupCount=3)
```

---

## P2 — CAN WAIT UNTIL V1.1

---

### BUG-017 · Two Divergent NSE Holiday Calendars (15 Date Discrepancies)
**Files:** `nse_holidays.py` vs `market_data.py`  
**Impact:** Scheduled tasks using each calendar disagree on 15 dates. Some tasks may run on holidays or skip valid trading days.

### BUG-018 · No Indexes on `paper_trading.db` Tables
**File:** `paper_engine.py` (schema, no `CREATE INDEX` statements)  
**Impact:** `WHERE status='OPEN'` does full-table scan on every monitor cycle. Fine now (tens of rows), degrades at scale.

### BUG-019 · No UNIQUE Constraint — Duplicate Open Positions Possible
**File:** `paper_engine.py:412` (`open_position()` — no symbol guard before INSERT)  
**Impact:** Scheduler re-run or double-click creates two OPEN positions for same symbol, double-debiting `portfolio.cash`.

### BUG-020 · No UNIQUE Constraint on `signals(symbol, signal_date)`
**File:** `paper_engine.py:675` (INSERT without UNIQUE)  
**Impact:** Screener re-run intraday creates duplicate signal rows; analytics counts inflated.

### BUG-021 · Non-Atomic File Writes on 14 State Files
**Files:** `broker_auth.py:58`, `intraday_entry.py:94,110,442`, `intraday_alert.py:166,206,255,391`, `notify.py:145`, `universe.py:280`, `angel_instruments.py:188`, `corp_actions.py:94`  
**Impact:** SIGKILL during write truncates file. Most dangerous: `~/swing_broker_tokens.json` (requires full broker re-login if corrupted).

### BUG-022 · `paper_risk.compute_position_size()` Makes Inline yfinance Call on Buy Path — No Timeout
**File:** `paper_risk.py`  
**Impact:** Live yfinance call during paper_scan can stall for 60+ seconds per symbol with no timeout guard. Falls back to `entry_high` on failure, causing SUBROS-style entry_price mismatch (BUG-023).

### BUG-023 · SUBROS r_multiple Recorded as 0.60 Instead of 0.09
**File:** `paper_engine.py` (`partial_close_position()`)  
**Root cause:** Position `entry_price=835.95` (live price + slippage), but exit record uses `816.61` (snapshot `entry_zone_high` × slippage) as `entry_price`. r_multiple calculated on wrong basis.  
**Impact:** Analytics for SUBROS show distorted r_multiple; win-rate, expectancy calculations affected.

### BUG-024 · `trade_status` Lifecycle Never Advances (All Positions Stuck at 'NEW')
**File:** `paper_engine.py:update_trade_status()`  
**Root cause:** `update_trade_status()` exists but nothing calls it automatically. SUBROS has `t1_hit=1` with shares_open reduced but `trade_status='NEW'` (should be `PARTIAL_EXIT`).  
**Impact:** Analytics that filter by trade stage are wrong. Status field serves no purpose if not maintained.

### BUG-025 · No Alerting When Cron Jobs Fail or Daemon Dies
**Root cause:** No watchdog or failure notification mechanism.  
**Impact:** BUG-001 failed silently for unknown number of days before this audit.

### BUG-026 · Paper_scan Has Only 10-Min Window After Screener — Race Condition
**Crontab:** `15 9` screener → `25 9` paper_scan  
**Impact:** If screener takes >10 min (possible with 666 symbols + yfinance errors), paper_scan reads yesterday's snapshot. No staleness check before executing.

### BUG-027 · `_init_db()` Runs at Every Module Import (360×/day)
**File:** `paper_engine.py:268`  
**Impact:** `PRAGMA table_info(positions)` executes 4× per import, adding overhead to every monitor invocation.

### BUG-028 · Journal Trades Has 3 Duplicate Entries
**File:** `~/swing_screener_journal.db`, `trades` table  
**Root cause:** E2E, HEG, KSHINTL each appear twice (ids 1-3 and 4-6, same entry date, nearly identical P&L). Double-entry via two journal code paths.  
**Impact:** Win-rate and expectancy calculations inflated.

### BUG-029 · No UNIQUE Constraint on `journal.trades(symbol, entry_date)`
**File:** `journal.py:29`  
**Impact:** Re-running `add_trade()` creates ghost duplicates.

### BUG-030 · `a["logged_at"]` KeyError Silently Suppresses Alert Banner
**File:** `dashboard.py:1294`  
**Fix:** `a.get("logged_at", "")` with try/except around `fromisoformat()`.

### BUG-031 · Auto-Refresh Fires Full-Page `st.rerun()` Every 2.5-5 Minutes
**Files:** `tab_intraday.py:123`, `tab_alerts.py:312`  
**Impact:** Two independent timers (misaligned) can fire st.rerun() every 2.5 min, discarding user interactions.

### BUG-032 · `tab_alerts._load_history()` Reads 5 JSON Files on Every Render — No Cache
**File:** `tab_alerts.py:368`  
**Fix:** Add `@st.cache_data(ttl=60)`.

### BUG-033 · `eod_loaded` Session State Key Shared Between Two Code Paths
**File:** `dashboard.py:2877, 3400`  
**Impact:** Two EOD buttons in the same tab (Portfolio) write to the same session key; ambiguous state.

### BUG-034 · No `PRAGMA busy_timeout` — Concurrent Writes Raise `OperationalError`
**File:** `paper_engine.py:75` (`_connect()`)  
**Fix:** Add `conn.execute("PRAGMA busy_timeout=5000")`.

### BUG-035 · `schema migration (_init_db)` Runs on Home Dir Import — No Fallback if Read-Only
**File:** `paper_engine.py:268`  
**Impact:** If `~/swing_paper_trading.db` is on a network share or disk is full, every import of paper_engine raises `sqlite3.OperationalError`, crashing all dependent workflows.

### BUG-036 · `pretrade_check.py` Exits 0 on Missing Required Argument
**File:** `pretrade_check.py`  
**Impact:** Scripts calling `pretrade_check.py` without a symbol believe it succeeded.

### BUG-037 · `config.py` Uses Fallback Constants Silently on ImportError
**File:** `decision_engine.py` (fallback: `CAPITAL=300_000; MAX_POS=5; BASE_RISK=3_000`)  
**Impact:** If `config.py` breaks, the platform uses wrong capital/risk defaults with no notification.

### BUG-038 · `risk.atr_stop(atr=0)` Returns Stop=Entry; `atr<0` Returns Stop Above Entry
**File:** `risk.py`  
**Impact:** Degenerate ATR values produce invalid stops that could pass through to snapshot writes.

---

## P3 — TECHNICAL DEBT

---

### BUG-039 · `dashboard.py` Is 5,616 Lines — Untestable God File
### BUG-040 · Zero Test Coverage for Core Trading Modules
Affected: `paper_engine.py`, `paper_risk.py`, `paper_scheduler.py`, `risk.py`, `decision_engine.py`, `broker.py`, `automate.py`

### BUG-041 · Magic Numbers Not Centralized in `config.py`
EMA spans (200, 50, 21), RSI thresholds (58, 42), VIX levels (22, 17, 13), regime cutoffs, drawdown percentages — all bare literals in `decision_engine.py`.

### BUG-042 · `SECTOR_MAP_LITE` Covers Only 8 Stocks
**File:** `decision_engine.py:27-36`  
Makes sector diversification analysis meaningless for most holdings.

### BUG-043 · `install_schedule.py` Schedule Times Differ from Production Crontab
**Impact:** File is now a trap — running it is destructive.

### BUG-044 · `__import__()` Hides Dependencies from Static Analysis
**Files:** `paper_qa_report.py:171-174`, `market_data.py:418`

---

## SEVERITY SUMMARY

| Priority | Count | Blockers |
|----------|-------|---------|
| **P0** | 4 | intraday_alert syntax error, cron daemon dead, install_schedule trap, holiday list expires 2026 |
| **P1** | 12 | Journal in Portfolio tab, SECTOR_MAP dupes, invisible charts, undefined CSS vars, broker token 644, race condition in open_position, SSL disabled, health check false pass, stale ticker, 300d Nifty download, stop≥close in DB, no log rotation |
| **P2** | 22 | Two holiday calendars, no DB indexes, no UNIQUE constraints, non-atomic writes, yfinance timeout on buy path, r_multiple wrong, trade_status stuck, no cron alerting, paper_scan timing, init_db at import, journal duplicates, no UNIQUE on journal, alert banner KeyError, full-page rerun, no history cache, shared session key, no busy_timeout, read-only DB crash, pretrade exit code, silent config fallback, degenerate ATR |
| **P3** | 6 | God file, zero test coverage, magic numbers, tiny SECTOR_MAP_LITE, drifted install_schedule, __import__ |
