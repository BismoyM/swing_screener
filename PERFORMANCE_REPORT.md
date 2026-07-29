# PERFORMANCE_REPORT.md — NSE Swing Screener

_Performance review from a full static read. Focus: yfinance call volume, import cost, caching, and dashboard render latency. No profiling was run; estimates are order-of-magnitude._

---

## 1. Executive summary

The dominant cost is **network I/O to yfinance** (and scraping screener.in / IPO sites), not CPU. The system re-fetches the same tickers across modules with **no shared cache below the dashboard layer**. The dashboard mitigates this per-tab via `@st.cache_data`, but CLI/report/cron paths pay full cost every run.

| Hotspot | Rough cost | Where |
|---------|-----------|-------|
| Full screener (`main.py`) | ~60s | universe download + fundamentals |
| Fast screener (`main.py --fast`) | ~10s | tech only |
| Dashboard cold Home load | ~5-15s | `_load_home` fans out to market+breadth+opportunities+holdings+exit+lesson |
| Universe rebuild | tens of seconds | batch download + per-failure retries |
| yfinance `.info` (fundamentals) | ~1-3s **per ticker** | `holdings_advisor(skip_fundamentals=False)`, `fetch.get_fundamentals` |

---

## 2. Heavy module-level imports (startup cost)

Imports done at module top (not lazily) that inflate import time of any importer:

| File | Heavy top-level imports |
|------|------------------------|
| `fetch.py` | `yfinance`, `pandas`, `requests` |
| `regime.py`, `technical.py` | `pandas`, `numpy` |
| `screener.py` | `yfinance`, `pandas`, `numpy` |
| `opportunity_finder.py`, `holdings_advisor.py` | `yfinance`, `pandas` |
| `breadth.py`, `decision_engine.py`, `eod_report.py`, `entry_report.py`, `weekly_review.py` | `yfinance` |
| `universe.py`, `main.py`, `backtest.py` | `yfinance`, `pandas` (+`numpy`) |
| `patterns/registry.py`, `patterns/stage.py`, `_legacy_patterns.py` | `pandas` at import |

**Good practices already present:** `dashboard.py` and `dashboard/app.py` import project modules **lazily inside `@st.cache_data` loaders**; `exit_signals`, `sector_rotation`, `ipo._yahoo_api_price` import `yfinance` inside functions; `vcp.py`/`ema_pullback.py` import `numpy` inside methods.

**Recommendation:** importing `yfinance` costs ~0.5-1s. Since it's already pulled transitively everywhere, the win is smaller than eliminating duplicate *calls*. Prioritize call de-duplication (section 4) over import laziness.

---

## 3. Missing / mis-tuned caching

**No caching at all (each call hits the network):**
- `fetch.get_ohlcv` / `get_fundamentals` / `get_fii_dii` (`fetch.py:41-47,149-158,187-201`)
- `breadth.get_breadth_data` (`breadth.py:92-123` VIX + sector download every call)
- `opportunity_finder.get_top_opportunities` (`^NSEI` + `yf.download` + per-symbol `.history()` fallback)
- `holdings_advisor.get_all_holdings_actions` (per-holding download + optional `.info`)
- `sector_rotation.get_sector_strength` (8-sector download every call)
- `ipo.get_ipo_data` (scrape + per-IPO live-price probing)

**Dashboard TTLs (mostly reasonable):** portfolio/stats 60s, eod 900s, market/breadth/opportunities/ipo 600s, holdings/health/entry/home 300s, weekly 3600s, crontab 60s, log_tail 30s.

**TTL observations:**
- `_load_weekly` 3600s is fine (weekly data changes slowly).
- `_load_eod` 900s vs `_load_portfolio` 60s: MTM in EOD can lag the live portfolio by up to 15 min — acceptable intraday, but inconsistent between two tabs showing "the same" positions.
- `_load_home` 300s fans out to ~8 sub-calls; a cache miss is the worst-case latency spike. Consider caching the sub-loaders independently (some already are) so a Home miss reuses warm market/breadth caches.

**Universe cache:** `universe_cache.json` 7-day TTL is good; naive-datetime comparison (`universe.py:302-304`) is a correctness nit, not a perf issue.

---

## 4. Duplicate / repeated expensive calls

### 4.1 Same tickers fetched by multiple modules per run
`^NSEI` (Nifty) is downloaded independently by `main.py`, `regime`, `breadth`, `opportunity_finder`, `entry_report`, `eod_report`, `weekly_review`, `stock_check`, `holdings_advisor`. In a single morning-brief run these fire **many separate Nifty fetches**.
- **Fix:** a process-level memo (`functools.lru_cache` or a tiny TTL dict) keyed by `(ticker, period)` shared by all fetchers.

### 4.2 Per-symbol fallback loops
`opportunity_finder.get_top_opportunities` does a batch `yf.download` **then** a per-symbol `Ticker().history()` fallback; `holdings_advisor` and `ipo` do similar per-item probing (up to 3 attempts each). On network flakiness this multiplies latency.
- **Fix:** single batch download; only fall back for the specific missing symbols; cap retries with backoff.

### 4.3 Fundamentals via `.info`
`yf.Ticker(...).info` is the slowest yfinance call (~1-3s each). `holdings_advisor(skip_fundamentals=False)` and `fetch.get_all_fundamentals` iterate this.
- **Good:** dashboard uses `skip_fundamentals=True` (`_load_holdings`). Keep it; only fetch `.info` on explicit user action.

### 4.4 Recomputed indicators
`technical.py` and the 8 duplicated indicator implementations recompute EMAs/RSI/ATR from scratch on every call with no memoization. CPU-cheap individually but adds up across the universe in the full screener.
- **Fix:** compute once per symbol per run and pass the enriched frame down.

---

## 5. Algorithmic / SQL issues

- **O(n^2):** `dashboard/app.py:189-191` calls `candidates.index(s)` inside a loop over candidates. Replace with `enumerate`. (Legacy file — best removed.)
- **Full-table reads each call:** `drawdown.get_drawdown_stats` (`drawdown.py:43-47`) and `journal.get_stats`/`get_stats_by_setup`/`get_edge_analytics` re-read and re-aggregate the entire `trades` table on every invocation. Fine at current volume (dozens of trades) but should be memoized or pushed into SQL aggregates as history grows.
- **SQL is safe & simple:** parametrized queries, single table, no N+1 across the DB. No indexes beyond the PK — add an index on `status` and `exit_date` if the table grows to thousands of rows.

---

## 6. Memory

- Full-universe OHLCV frames (universe of a few hundred symbols x ~450 rows) are held in a dict during `main.run()` — modest (tens of MB), released at run end.
- Dashboard `@st.cache_data` retains loader outputs per TTL; all are small dicts/lists/small DataFrames — negligible.
- No large object leaks observed.

---

## 7. Startup time estimation

| Entry point | Estimated cold start |
|-------------|---------------------|
| `import dashboard` (compile + lazy loaders) | ~1-2s (imports), data on first tab render |
| `python3 main.py --fast` | ~10s (tech-only scan) |
| `python3 main.py` | ~60s (full + fundamentals) |
| `automate.py morning` | ~10-20s (fans out to decision+breadth+holdings+opportunities) |
| `universe.py build` | tens of seconds (batch + retries) |

---

## 8. Prioritized recommendations

1. **[High] Shared TTL cache for yfinance** keyed by `(ticker, period)` used by `fetch`, `breadth`, `opportunity_finder`, `holdings_advisor`, `sector_rotation`, `regime`, and every report — eliminates the repeated `^NSEI`/sector fetches within a single run. (`fetch.py`, `breadth.py:92-123`, `opportunity_finder.py`)
2. **[High] Single batch download + targeted fallback** in `opportunity_finder.get_top_opportunities` and `holdings_advisor` instead of per-symbol `.history()` loops.
3. **[Med] Compute indicators once per symbol per run**; stop duplicating RSI/EMA/ATR across 8 modules (also a maintainability win — see CODE_AUDIT.md).
4. **[Med] Cap retries with backoff** in `ipo.py:174-238` per-IPO probing and universe retries.
5. **[Med] Cache `drawdown`/`journal.get_stats`** (small TTL) so morning-brief + dashboard don't re-aggregate the table repeatedly.
6. **[Low] Remove `dashboard/app.py`** O(n^2) legacy loader.
7. **[Low] Add SQLite indexes** on `trades(status)` and `trades(exit_date)` ahead of journal growth.
8. **[Low] Reconcile `_load_eod` (900s) vs `_load_portfolio` (60s)** so both tabs show consistent MTM.
