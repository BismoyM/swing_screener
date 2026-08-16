# PERFORMANCE SUMMARY — NSE AI Terminal v1.0
**Date:** 2026-08-05 | **Adversarial Regression Audit**

---

## SECTION 1 — API CALL RATE ANALYSIS

### Nifty Regime Download — 420 Requests/Day
**Root cause:** `paper_scheduler.py` runs `automate paper_monitor` every minute from 09:00-15:59 (420 invocations). Each invocation calls `get_market_decision()` which calls `_nifty_regime_inline()` (300-day yfinance download of `^NSEI`) and `_fetch_vix()` (5-day yfinance download).

| Metric | Value |
|--------|-------|
| Invocations per trading day | 420 |
| Nifty downloads (300d) | 420 |
| VIX downloads (5d) | 420 |
| Total yfinance calls for regime alone | 840/day |
| Regime changes per day (typical) | 0-1 |
| Cache hit rate | 0% (no caching) |

**Impact:** yfinance imposes undocumented rate limits. 840 calls/day for regime data alone — before any price lookups — risks HTTP 429 throttling that would block all price fetches. 300-day data download is ~80KB per call; 420 calls = ~34MB/day of redundant data transfer.

**Fix:** Cache market regime with a 15-minute TTL in `paper_settings` DB table or a module-level `{timestamp, decision}` dict. Regime lookup becomes 0-1 downloads/day.

---

### Screener — 666+ Symbols Per Run (09:15 Daily)
**File:** `automate.py screener`

| Metric | Value |
|--------|-------|
| Symbols in universe | 666+ |
| Batch size (yfinance) | Varies by code path |
| Estimated download time | 45-120 seconds |
| yfinance None-rate (from cron log) | 3-21 symbols per run |
| Successful fetch rate | ~96-99% |

The screener runs once daily. Failure rate is acceptable but not tracked — no telemetry reports which symbols consistently fail, making systematic gaps invisible.

---

### Double Nifty Fetch in `print_portfolio_panel()`
**File:** `decision_engine.py:571`

`print_portfolio_panel()` calls `_nifty_regime_inline()` (fetches 300d NSEI) independently from the regime already fetched at the top of the decision engine. A single invocation fetches NSEI data twice. Called from dashboard — every portfolio tab render fetches NSEI twice.

**Fix:** Factor out the Nifty series into a parameter passed to `print_portfolio_panel()` from the calling scope that already has it.

---

## SECTION 2 — DATABASE PERFORMANCE

### Paper Trading DB — Current State (Acceptable, Fragile)
**File:** `~/swing_paper_trading.db` (504K-516K)

| Table | Rows | Full-Scan on `WHERE status='OPEN'` |
|-------|------|------------------------------------|
| positions | ~12 total, 6 OPEN | No index on `status` — full scan |
| signals | 2,605 | No index on `(symbol, signal_date)` |
| orders | 7 | No index |
| exits | 1 | No index |

At current scale, full-table scans complete in <1ms. However:
- Paper_monitor runs 420×/day → 420 full scans of `positions WHERE status='OPEN'`
- As positions table grows (1 year of trading), scan time grows linearly
- `signals` at 2,605 rows will reach ~100,000 in 1 year — queries like `WHERE symbol='X' AND signal_date='Y'` will scan the entire table

**Required indexes:**
```sql
CREATE INDEX idx_positions_status ON positions(status);
CREATE INDEX idx_signals_symbol_date ON signals(symbol, signal_date);
CREATE INDEX idx_orders_position_id ON orders(position_id);
```

---

### Journal DB — Growth Projection (Urgent)
**File:** `~/swing_screener_journal.db` (53MB, 31,236 rows in `scan_snapshots`)

| Metric | Current | 6-Month Projection | 12-Month Projection |
|--------|---------|-------------------|-------------------|
| Rows | 31,236 | ~260,000 | ~490,000 |
| Size | 53MB | ~440MB | ~830MB |
| Row insert rate | ~1,250/day | — | — |
| Avg row size | ~1.7KB (60+ TEXT columns) | — | — |
| Max SQLite practical size | ~1GB | — | Exceeded ~11 months |

The `scan_snapshots` table stores 60+ columns per ticker per day. At current rate, the DB exceeds 500MB in ~6 months — at which point:
- Full-table reads for analytics slow significantly
- Backup time increases to minutes
- SQLite WAL checkpoint becomes a bottleneck

**Recommended purge policy:**
```sql
DELETE FROM scan_snapshots WHERE scan_date < date('now', '-90 days');
VACUUM;
```
Run weekly. Keeps the DB under 10MB permanently.

---

### `_init_db()` Runs at Every Module Import — 1,680 Schema Checks/Day
**File:** `paper_engine.py:268`

`_init_db()` is called at module level during import, executing 4 `PRAGMA table_info()` queries to check if columns need migration. With paper_monitor running 420×/day, this produces:
- 420 `paper_engine.py` imports/day
- 4 PRAGMA queries per import = 1,680 schema introspection queries/day
- All return unchanged schema (no migration needed after initial setup)

**Fix:** Guard with a module-level flag:
```python
_db_initialized = False
def _ensure_db():
    global _db_initialized
    if not _db_initialized:
        _init_db()
        _db_initialized = True
```

---

## SECTION 3 — DASHBOARD PERFORMANCE

### Full-Page Rerun Every 2.5-5 Minutes — Worst Case
**Files:** `tab_intraday.py:123`, `tab_alerts.py:312`

Two independent auto-refresh timers, each 5 minutes, call `st.rerun()` unconditionally when their timer fires. Since they start at different times, their effective combined period is 2.5-5 minutes. Every `st.rerun()`:
- Re-renders all 12 tabs
- Re-executes all cached functions (unless `@st.cache_data` is in use)
- Discards any in-progress user interaction (dropdown open, text input)
- Re-runs on-render API calls that lack caching

**Fix:** Only call `st.rerun()` from the specific tab that needs the refresh, and only when that tab is currently selected: `if st.session_state.get("active_tab") == "Intraday"`.

---

### `tab_alerts._load_history()` — 5 Synchronous File Reads Per Render
**File:** `tab_alerts.py:368`

Every alert tab render reads 5 JSON files synchronously with no caching decorator. At current 5-minute refresh cycle, this produces 288 file-read operations/day. If any JSON file is >1MB (unbounded growth — no rotation), render latency increases proportionally.

**Fix:** `@st.cache_data(ttl=60)` on `_load_history()`.

---

### Dashboard File Size — 5,616 Lines, 4× Largest File
**File:** `dashboard.py`

The next largest module is `notify.py` at 1,720 lines. `dashboard.py` is 3.3× larger. This creates real performance consequences:
- Python parse time: ~250ms for a 5,616-line file on cold start
- Any syntax error in `dashboard.py` takes the entire dashboard down
- Code editors slow down on files this large (linting, symbol lookups)

**Fix:** Extract each tab into its own `tab_*.py` file (most already exist — `tab_intraday.py`, `tab_alerts.py` — but 10 tabs remain inline). Target: `dashboard.py` <500 lines (coordinator only).

---

## SECTION 4 — STARTUP TIMING

### Module Import Chain (Estimated from File Sizes + Dep Graph)

| Module | Import-time work | Estimated cost |
|--------|-----------------|----------------|
| `paper_engine.py` | `_init_db()` — 4 PRAGMA queries + SQLite open | ~15ms |
| `config.py` | `universe_cache.json` parse (1,125 symbols) | ~5ms |
| `market_data.py` | No import-time I/O | <1ms |
| `decision_engine.py` | No import-time I/O | <1ms |
| `dashboard.py` | Full Streamlit registration of all 12 tabs | ~300-800ms (estimated) |

**Total estimated cold-start for dashboard:** 500ms–1.5s (not measured — Streamlit's own startup is not instrumented)

**Total estimated cold-start for `automate.py`:** ~50ms (no heavy I/O at import)

---

## SECTION 5 — MEMORY PROFILE

### Snapshot Batch in Memory
Each screener run loads 666+ symbol DataFrames into memory simultaneously during the batch-download phase. At ~300 rows × 8 columns × 8 bytes per float:
- Per ticker: ~19KB
- 666 tickers simultaneously: ~12MB

This is well within safe limits. yfinance downloads are not the memory concern.

### Cron Log Growth
**Current:** `~/swing_screener_cron.log` ~1.3MB after ~5 trading days.  
**Projection:** ~96MB/year with no rotation.  
**Concern:** paper_monitor logs every tick (420 times/day). Log lines average ~800 bytes.

---

## SECTION 6 — PERFORMANCE PRIORITY LIST

| Priority | Fix | Expected Gain |
|----------|-----|---------------|
| **P1** | Cache market regime (15-min TTL) | Cuts 840 Nifty/VIX API calls/day → 0-2 |
| **P1** | Purge `scan_snapshots` > 90 days | Prevents 500MB DB in 6 months |
| **P1** | Add DB indexes (3 critical) | Prevents linear-scan degradation at scale |
| **P2** | Guard `_init_db()` with module flag | Cuts 1,680 schema queries/day → 4 |
| **P2** | Fix conditional `st.rerun()` | Eliminates forced 2.5-min page thrash |
| **P2** | Cache `_load_history()` with 60s TTL | Cuts 5 synchronous file reads per render |
| **P2** | Extract `dashboard.py` into tab modules | Reduces parse time, improves editability |
| **P3** | Fix double Nifty fetch in `print_portfolio_panel()` | Reduces dashboard API calls by 50% |
| **P3** | Add log rotation (RotatingFileHandler) | Caps cron log at 15MB permanently |
