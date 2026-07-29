# dashboard.py — Performance Audit

**Audited:** 2026-07-29  
**File:** `dashboard.py` (1937 lines)

---

## Summary

8 loaders are properly decorated with `@st.cache_data`. The core problems are:

1. `_load_home()` is a "god loader" that duplicates the work of every other loader with a shorter TTL.
2. `_load_holdings()` is effectively called three times per render (once inside `_load_home()`, once in Tab 1, once in Tab 2), and the copy fetched by `_load_home()` is never used.
3. `_load_eod()` has a 60-second TTL but downloads yfinance price history on every miss — this fires up to 60 times per hour.
4. Two blocking System-tab operations (subprocess + file read) run uncached on every render.

---

## Finding 1 — `_load_home()` duplicates all other loaders (CRITICAL)

**Lines:** 469–517

`_load_home()` internally calls the same underlying functions as five other cached loaders, each with its own TTL:

| Inside `_load_home()` (TTL=300s) | Separate cached loader |
|---|---|
| `get_drawdown_stats()` + `get_market_decision()` | `_load_market()` (TTL=600s) |
| `get_all_holdings_actions()` | `_load_holdings()` (TTL=300s) |
| `get_top_opportunities()` | `_load_opportunities()` (TTL=600s) |
| `get_breadth_data()` | `_load_breadth()` (TTL=600s) |
| `get_open_trades()` + `get_stats()` | `_load_portfolio()` / `_load_stats()` (TTL=60s) |

Because these are separate `@st.cache_data` functions, they have separate cache entries. When `_load_home()` expires at 300s, it re-runs all of those yfinance downloads independently of the other loaders, even if those loaders are still hot. Every 5 minutes, `_load_home()` triggers:
- `yf.Ticker('^NSEI').history(period='300d')` (decision_engine)
- `yf.download(...)` for sector indices (breadth)
- `yf.download(...)` + per-stock `yf.Ticker(ticker).history(period='80d')` for each holding (holdings_advisor)
- `run_exit_signals()` which fetches per-stock yfinance data (exit_signals)

**Fix:** Make `_load_home()` consume other loaders instead of duplicating their work:
```python
@st.cache_data(ttl=300, show_spinner=False)
def _load_home():
    market, dd, cap_alloc = _load_market()          # reuse TTL=600 cache
    holdings  = _load_holdings()                     # reuse TTL=300 cache
    opps      = _load_opportunities(n=5)             # reuse TTL=600 cache
    breadth   = _load_breadth()                      # reuse TTL=600 cache
    portfolio = _load_portfolio()                    # reuse TTL=60 cache
    # ... build plan/warnings/ai_summary from already-cached data
```

---

## Finding 2 — `_load_holdings()` called 3× per render; copy inside `_load_home()` is unused (HIGH)

**Lines:** 488 (inside `_load_home`), 838 (Tab 1 Home), 915 (Tab 2 Market)

`_load_home()` fetches holdings at line 488 and returns them at line 515 (`'holdings': holdings`). But Tab 1 ignores `home.get('holdings')` and calls `_load_holdings()` again (line 838). Tab 2 also calls `_load_holdings()` (line 915). Result: the underlying `get_all_holdings_actions()` runs in two separate cache namespaces and the data fetched by `_load_home()` is thrown away.

**Fix (immediate):** In Tab 1, replace:
```python
holdings = _load_holdings() or []
```
with:
```python
holdings = home.get("holdings") or []
```
This uses the data already returned by `_load_home()` with zero extra cost. Tab 2 still calls `_load_holdings()` separately, which is one call instead of two.

---

## Finding 3 — `_load_eod()` TTL=60s hammers yfinance for end-of-day prices (HIGH)

**Lines:** 451–454

`_load_eod()` has TTL=60. `eod_report.py` calls:
- `yf.Ticker(symbol).history(period='2d')` for each open position
- `yf.Ticker('^NSEI').history(period='2d')` for Nifty
- `yf.Ticker('INDIAVIX.NS').history(period='1d')` for VIX

With 5 open positions that is 7 yfinance requests per cache miss. At TTL=60, that is up to 420 yfinance calls per hour. EOD closing prices only change once per day (and are not available until ~15:35 IST). The 60-second TTL buys nothing.

**Fix:** Raise TTL to at least 900s (15 min) during market hours, or use a date-keyed cache that invalidates once per trading day:
```python
@st.cache_data(ttl=900, show_spinner=False)
def _load_eod():
    ...
```
The "Refresh EOD Data" button already calls `_load_eod.clear()`, so users retain manual control.

---

## Finding 4 — `subprocess.run(["crontab", "-l"])` uncached in System tab (MEDIUM)

**Lines:** 1898–1912

Every time the System tab renders (i.e., every Streamlit rerun while that tab is selected), a subprocess is spawned to read the crontab. This is not wrapped in `@st.cache_data` and forks a new process on every rerender.

**Fix:** Wrap in a short-lived cached helper:
```python
@st.cache_data(ttl=60, show_spinner=False)
def _load_crontab():
    import subprocess
    r = subprocess.run(["crontab", "-l"], capture_output=True, text=True, timeout=5)
    return [l for l in r.stdout.splitlines() if "swing-screener-auto" in l]
```

---

## Finding 5 — Log file `open()` + `readlines()` uncached in System tab (MEDIUM)

**Lines:** 1923–1925

```python
with open(log_path) as f:
    lines = f.readlines()
st.code("".join(lines[-20:]), language=None)
```

This file I/O runs on every rerender. For a large log file (thousands of lines) `readlines()` reads the entire file into memory every time.

**Fix:** Cache the tail and use `seek` to read only the last N bytes, or wrap in a short-lived cached function:
```python
@st.cache_data(ttl=30, show_spinner=False)
def _load_log_tail(path, n=20):
    with open(path) as f:
        return f.readlines()[-n:]
```

---

## Finding 6 — `get_open_trades()` SQLite query runs in 4 separate cache namespaces (MEDIUM)

**Lines:** 401 (`_load_market`), 429 (`_load_portfolio`), 460 (`_load_entry`), 487 (`_load_home`)

All four cached functions call `get_open_trades()` independently. Because they wrap it in different `@st.cache_data` functions with different TTLs (600s, 60s, 300s, 300s), the SQLite query fires again whenever any of these caches expire. On a fresh load, it runs 4 times in the same render cycle.

**Fix:** `_load_portfolio()` is the canonical holder of open trades (TTL=60). Other loaders should accept it as an argument or call `_load_portfolio()` to re-use its result rather than hitting SQLite directly. Since cached functions can call other cached functions, pass the result through:
```python
@st.cache_data(ttl=600, show_spinner=False)
def _load_market():
    trades = _load_portfolio()   # hits the TTL=60 cache
    ...
```

---

## Finding 7 — `get_breadth_data()` runs in two separate cache namespaces (MEDIUM)

**Lines:** 489 (inside `_load_home`), `_load_breadth()` definition at line 417

`_load_breadth()` (TTL=600) and `_load_home()` (TTL=300) both call `get_breadth_data()` independently. `breadth.py` calls `yf.download(...)` for sector indices. At the 300-second mark, `_load_home()` re-downloads sector data even though `_load_breadth()` is still valid for another 300 seconds.

**Fix:** Inside `_load_home()`, call `_load_breadth()` instead of importing and calling `get_breadth_data()` directly.

---

## Finding 8 — `get_drawdown_stats()` + `get_market_decision()` run in two cache namespaces (MEDIUM)

**Lines:** 484–486 (inside `_load_home`), `_load_market()` definition at lines 397–414

`_load_market()` (TTL=600) calls `get_drawdown_stats()` and `get_market_decision()`. `decision_engine.py` calls `yf.Ticker('^NSEI').history(period='300d')` and `yf.Ticker('^INDIAVIX').history(period='5d')` inside these functions. `_load_home()` (TTL=300) duplicates those same calls, meaning Nifty 300-day history is re-downloaded every 5 minutes via the home loader even though the market loader is still valid.

**Fix:** Inside `_load_home()`, call `_load_market()` to reuse its cache.

---

## Finding 9 — Opportunity filtering computed in render path on every interaction (LOW)

**Lines:** 1022–1027

```python
filtered = [
    o for o in opps
    if (o.get("score", 0) or 0) >= min_score
    and (sel_setup == "All" or o.get("setup_type") == sel_setup)
    and (not search or search.upper() in (o.get("symbol", "")).upper())
]
```

This runs on every widget interaction (slider move, selectbox change, text input keystroke). For 200+ opportunity objects it is repeated work on every rerender.

**Fix:** This is a minor cost for the current universe size. If the opportunity list grows, consider using `st.cache_data` with filter parameters as arguments, or switch to `st.dataframe` with built-in filtering.

---

## Finding 10 — Equity curve cumulation and sort computed inline (LOW)

**Lines:** 1540–1552 (Tab 6 — Journal)

The sort by exit date and cumulative P&L accumulation runs on every Journal tab render. This is precomputable inside `_load_stats()`.

**Fix:** Return `curve_rows` from `_load_stats()` so it is computed only when the 60s TTL expires.

---

## Finding 11 — IPO status filtering done after load (LOW)

**Lines:** 1768–1771

```python
mainboard = [i for i in ipo_data.get("mainboard", [])
             if i.get("status", "").strip().lower() != "closed"]
sme       = [i for i in ipo_data.get("sme", [])
             if i.get("status", "").strip().lower() != "closed"]
```

Minor: this filter is cheap but could be moved into `_load_ipo()` so the render path just reads already-filtered lists.

---

## TTL Assessment

| Loader | TTL | Underlying I/O | Assessment |
|---|---|---|---|
| `_load_market` | 600s | yfinance (Nifty 300d, VIX 5d) | Appropriate |
| `_load_breadth` | 600s | yfinance sector download | Appropriate |
| `_load_opportunities` | 600s | Universe scan (SQLite + file) | Appropriate |
| `_load_portfolio` | 60s | SQLite `get_open_trades` | Appropriate (trades change intraday) |
| `_load_stats` | 60s | SQLite `get_stats` + `get_all_trades` | Appropriate |
| `_load_eod` | 60s | yfinance per-position history | **Too aggressive** — raise to 900s |
| `_load_entry` | 300s | yfinance 5-min intraday per stock | Borderline; 300s is fine but note each miss hits yfinance |
| `_load_holdings` | 300s | yfinance 80d per holding | Appropriate; 600s would also be fine |
| `_load_home` | 300s | ALL of the above, combined | **Too aggressive** — raises to 600s after refactor |
| `_load_health` | 300s | SQLite + file stat | Appropriate |
| `_load_ipo` | 600s | Web scrape / static data | Appropriate |
| `_load_weekly` | 3600s | SQLite + yfinance Nifty | Appropriate |

---

## Priority Fix Order

1. **Refactor `_load_home()` to consume other loaders** (eliminates duplicate yfinance downloads) — Finding 1
2. **Use `home.get('holdings')` in Tab 1 instead of calling `_load_holdings()` again** — Finding 2
3. **Raise `_load_eod()` TTL from 60s to 900s** — Finding 3 (one-line change)
4. **Cache the crontab subprocess call** — Finding 4
5. **Cache the log file tail read** — Finding 5
