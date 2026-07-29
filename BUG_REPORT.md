# BUG_REPORT.md — NSE Swing Screener (Dashboard Focus)

_Every defect found during a full static read. Line numbers are anchors near the issue. No code was modified. Grouped by severity._

Severity: **CRITICAL** (crashes core flow / wrong money math) · **HIGH** (likely crash on realistic data) · **MEDIUM** (latent/edge-case bug) · **LOW** (cosmetic/robustness).

---

## CRITICAL

### C1 — `get_stats_by_setup` reads a column that is never selected/written
- **File/Line:** `journal.py:329-337` (read) + `add_trade` `~102-112`, migration `64-68`
- **Category:** Runtime Crash (KeyError)
- **Description:** The SELECT in `get_stats_by_setup` does not include `pattern_snapshot`, and `add_trade` never writes it, but the row loop accesses `row['pattern_snapshot']`.
- **Repro:** Call `journal.get_stats_by_setup('VCP')` with any closed trade -> `KeyError: 'pattern_snapshot'`.
- **Fix:** Add `pattern_snapshot` to the SELECT and populate it in `add_trade`, or remove the read.

### C2 — `get_capital_allocation` silently overstates cash when `holdings_deployed` omitted
- **File/Line:** `decision_engine.py:217` (default `holdings_deployed=0`), consumers everywhere
- **Category:** Data Error (wrong money math)
- **Description:** With the default `0`, `deployed_approx`/`cash_available`/`max_capital_to_deploy` exclude the ~Rs1.86L of long-term holdings, returning ~Rs2.85L deployable instead of ~Rs99k.
- **Repro:** `get_capital_allocation(md, dd, trades)` without `holdings_deployed` -> cash overstated by 186,248.
- **Fix:** Make the parameter required, or default it from a `holdings_deployed()` helper reading `HOLDINGS_META`. (Dashboard `_load_market` and morning_brief pass it correctly; any new caller is at risk.)

---

## HIGH

### H1 — Positions/alerts loops index required dict keys directly
- **Files/Lines:** `eod_report.py:97-136`; `entry_report.py:483-497`; `exit_signals.check_exit_signal` + `print_exit_report`; `pretrade_check.py:255`; `plan_engine.py:98-102`; `morning_brief.py:37-66`; `report.py:235-420`
- **Category:** Runtime Crash (KeyError)
- **Description:** Direct `t['symbol']`, `t['entry_price']`, `t['stop_loss']`, `t['shares']`, `trade['entry_date']`, `same[0]['id']` etc. A malformed/partial journal row crashes the whole report.
- **Repro:** Insert a trade missing `stop_loss` (or NULL) -> KeyError/TypeError on report build.
- **Fix:** Use `.get()` with defaults and validate before math.

### H2 — Division by zero in risk sizing
- **File/Line:** `risk.py` `calculate_trade` (`position_val/capital*100`) and `portfolio_risk_check` (`total_deployed/capital`, `total_risk/capital`)
- **Category:** Runtime Crash
- **Description:** No guard when `capital == 0`.
- **Repro:** `calculate_trade(entry=100, stop=95, capital=0, risk_pct=1)` -> ZeroDivisionError.
- **Fix:** Guard `capital > 0`.

### H3 — `crossover_detected` crashes on empty DataFrame
- **File/Line:** `technical.py:308-315`
- **Category:** Runtime Crash (IndexError)
- **Description:** Empty df -> `window=0` -> `diff.iloc[-1]` IndexError.
- **Repro:** `crossover_detected(pd.DataFrame())`.
- **Fix:** Return False when `len(df) < lookback+1`.

### H4 — `opportunity_finder` hardcodes capital/risk/deployment caps
- **File/Line:** `opportunity_finder.py:32-33` (`MIN_SCORE=60`, `ATR_MULTIPLIER=1.5`), `:372` (`120_000`), risk `3000`
- **Category:** Data Error (stale on config change)
- **Description:** Position sizing uses literal `3000` risk and `120_000` (40% of 300k) cap; will silently mis-size if `CAPITAL`/`RISK_PER_TRADE_PCT` change.
- **Fix:** Import from config and derive caps.

### H5 — `weekly_review` percentage math hardcodes 300_000 (not a fallback)
- **File/Line:** `weekly_review.py:370, 395, 433, 584, 616`; `:303` uses literal `5`
- **Category:** Data Error
- **Description:** Weekly/FY/YTD percent-of-capital all divide by literal `300_000`; slot count uses literal `5`. Diverges from config.CAPITAL/MAX_POSITIONS.
- **Fix:** `from config import CAPITAL, MAX_POSITIONS`.

### H6 — `pretrade_check` module constants hardcode capital/risk/positions
- **File/Line:** `pretrade_check.py:37` (`CAPITAL=300_000`, `MAX_POS`, `BASE_RISK`)
- **Category:** Data Error
- **Description:** Independent copies of core config; drift risk. Also `drawdown['size_multiplier'/'alert_level'/'effective_risk']` indexed directly (KeyError risk).
- **Fix:** Import config; `.get()` on drawdown dict.

### H7 — `journal.py` hardcodes `_CAPITAL = 300_000.0`
- **File/Line:** `journal.py:199, 387`
- **Category:** Data Error
- **Description:** Stats % math uses a private capital literal instead of config.
- **Fix:** Import `config.CAPITAL`.

---

## MEDIUM

### M1 — Falsey-zero treats legitimate 0.0 as "missing"
- **Files/Lines:** `breadth.py:63` (`if vix and vix>20`); `exit_signals.py` (`if ema21`, `if t1`); `batch_pretrade.py` (`r['price'] if r['price'] else '—'`); `risk.entry_zone` (`ema21=0`); `pretrade_check` (`if entry_price and stop_price and shares`); `screener_in` (`promoter_pct or ...`); `fetch.get_fii_dii:231` (`if fii_net==0 and dii_net==0`)
- **Category:** Logic Error
- **Description:** `0.0` (a valid value or a real parse result) is discarded as absent.
- **Fix:** Use `is not None` checks.

### M2 — RSI/indicator division by zero / NaN / inf
- **Files/Lines:** `opportunity_finder._score_stock`; `holdings_advisor._compute_indicators`; `pretrade_check._fetch_stock_data`/`_fetch_nifty_regime`; `portfolio.py` rsi; `regime.py:95`; `technical.py:195,243`; `eod_report.py:109`; `journal.py:136`
- **Category:** Logic Error / Runtime
- **Description:** `100-100/(1+gain/loss)` -> inf when loss==0; `(x/denom)` div-by-zero when EMA/entry/High52W==0; ATR NaN on short frames.
- **Fix:** Guard denominators; handle inf/NaN.

### M3 — Timezone: naive local time vs yfinance UTC
- **Files/Lines:** `entry_report.py:88-111` (15:30 IST cutoff), `:163-208` (`datetime.now()`); `notify.py:165-168,1070-1079,1160`; `weekly_review.py:201-206` (STCG string date compare); `universe.py:260,302-304`
- **Category:** Data Error (day-boundary drift)
- **Description:** Mixed naive `datetime.now()` and yfinance UTC timestamps; STCG compares dates as strings; "in-zone" time labels may be wrong near session close.
- **Fix:** Single `Asia/Kolkata` normalization; parse dates before comparing.

### M4 — `eod_report` fetches wrong ticker as VIX
- **File/Line:** `eod_report.py:35-45`
- **Category:** Data Error
- **Description:** `_fetch_nifty_eod` first tries `^NSEBANK` labeled as VIX before `INDIAVIX.NS`.
- **Fix:** Remove the incorrect first attempt.

### M5 — `get_watchlist_movers` divides by rolling mean without zero check
- **File/Line:** `main.py:344-367`
- **Category:** Runtime
- **Fix:** Guard mean > 0.

### M6 — `notify.parse_output()` relies on exact stdout text
- **File/Line:** `notify.py:1171-1245`
- **Category:** Data Error (brittle)
- **Description:** Any format change in `main.py` output silently breaks email content.
- **Fix:** Have `main.run()` return structured data.

### M7 — `report.generate_report` zips candidates/trades, silent truncation
- **File/Line:** `report.py:617`
- **Category:** Logic Error
- **Fix:** Assert equal lengths.

### M8 — `backtest.run_backtest` averages profit factor with inf values
- **File/Line:** `backtest.py` run_backtest
- **Category:** Logic Error
- **Description:** `sum(pf)/len(results)` distorted when PF is inf (no losses) or when no finite PFs exist.
- **Fix:** Average only finite PFs.

### M9 — `ipo.sync_ipo_watchlist` non-atomic JSON write
- **File/Line:** `ipo.py:352-355`
- **Category:** Data Error (corruption on interrupt)
- **Fix:** Write temp file + `os.replace`.

### M10 — `fetch.get_fundamentals` masks missing PE as 0.0
- **File/Line:** `fetch.py:135`
- **Category:** Data Error
- **Fix:** Return `None` on missing.

### M11 — `health_report` may compare string success_rate numerically
- **File/Line:** `health_report._universe_health`
- **Category:** Runtime (TypeError)
- **Description:** `sr = bs.get('success_rate', 100.0)` may be a string -> `sr < 95.0` raises.
- **Fix:** Coerce to float.

### M12 — `ema_pullback` redundant/weak EMA-touch condition
- **File/Line:** `patterns/ema_pullback.py:55, 85-87`
- **Category:** Logic Error
- **Description:** Duplicate `if not (touched or below_ema)`; `below_ema` can be true while price is above EMA.
- **Fix:** Remove duplicate; tighten condition.

### M13 — `dashboard.py` hardcodes `/ 5` for slot count
- **File/Line:** `dashboard.py:1434`
- **Category:** Data Error
- **Fix:** Use `MAX_POSITIONS`.

### M14 — `dashboard/app.py` legacy loader passes empty fundamentals + O(n^2) index
- **File/Line:** `dashboard/app.py:86-88, 189-191`
- **Category:** Logic/Performance
- **Description:** `analyse_stock(..., {})` -> fundamentals always absent; `candidates.index(s)` inside loop is O(n^2). This legacy prototype should be removed.
- **Fix:** Archive `dashboard/app.py`.

---

## LOW

| ID | File:Line | Category | Description | Fix |
|----|-----------|----------|-------------|-----|
| L1 | `fetch.py:7`, `universe.py:34`, `portfolio.py:6`, `decision_engine.py:17`, `backtest.py`, `batch_pretrade.py` | Unused import | `pandas`/`numpy`/`sys`/`yfinance` imported, unused | Remove |
| L2 | `entry_report.py:32` | Dead import | `ENTRY_REPORT_TOP_PRIORITY` unused | Remove |
| L3 | `dashboard.py:589-599` | Dead code | `_verdict_badge()` never called | Remove/use |
| L4 | `dashboard.py:395-398` | Dead CSS | `.verdict-go/caution/nogo` unused | Remove |
| L5 | `patterns/cup_handle.py`, `patterns/darvas.py` | Dead/stub | always return not-detected | Implement or drop from registry |
| L6 | `breadth.py:128-131`, `sector_rotation.py`, `fetch.py` single branches | Dead code | single-ticker branch unreachable (8 sectors) | Remove |
| L7 | `eod_report.py:110`, `pretrade_check.py:298`, `vcp.py latest_low`, `report.py hdrs`, `batch_pretrade effective_risk` | Dead var | computed, never used | Remove |
| L8 | `learning.py:293-294` | Off-by-one | `day_of_year % len` starts rotation at index 1 | `(day-1)%len` |
| L9 | `journal.py:371-373` | Off-by-one | upper-median for even counts | `statistics.median` |
| L10 | `technical.py:16,35` | Mutable default | `periods=[...]` default arg | Use tuple/None |
| L11 | `install_schedule.py` docstring; `automate.py` usage | Doc drift | job count (4 vs 6) and missing `health` mode | Update text |
| L12 | Many docstrings (`decision_engine:148`, `weekly_review:240-243`, `breadth:44`, `entry_report:356`) | Style | `X or None` union in docstrings (Python 3.9 target) | Use `Optional[X]` |
| L13 | `screener.py` top | Side effect | global `warnings.filterwarnings('ignore')` | Scope it |

---

---

## DASHBOARD vs EMAIL PARITY — Confirmed Bugs (Dashboard-Specific)

These were confirmed by direct code read + live database verification. Each has a reproduction path.

---

### DB1 — [CRITICAL] Weekly Review section always shows 0 trades (SQL case mismatch)

- **Severity:** CRITICAL
- **Files:** `weekly_review.py:61, 65, 116`, `journal.py:close_trade()`
- **Category:** Data Error — silent zero result
- **Description:**
  `_get_closed_trades()` queries with `WHERE status = 'closed'` (lowercase). `journal.py:close_trade()` writes `status = 'CLOSED'` (uppercase). SQLite `=` is case-sensitive. Every closed-trade row in the database has uppercase 'CLOSED', so the weekly query returns 0 rows.
  
  Effect on dashboard Journal tab (weekly section) and email Weekly Review:
  - `week_trades = []` → "0 trades this week"
  - `week_pnl = 0` → "₹0"
  - `avg_holding_days = None`
  - `best_trade = None`, `worst_trade = None`, `biggest_mistake = None`
  - `lessons = []` → empty lessons list
  
  The all-time stats (`**base_stats`) still work because `get_stats()` uses `status = 'CLOSED'` (uppercase) in its own query.

- **Repro:**
  ```bash
  python3 -c "
  import sqlite3, os
  db = os.path.expanduser('~/swing_screener_journal.db')
  c = sqlite3.connect(db)
  print('lowercase:', c.execute(\"SELECT COUNT(*) FROM trades WHERE status='closed'\").fetchone())
  print('uppercase:', c.execute(\"SELECT COUNT(*) FROM trades WHERE status='CLOSED'\").fetchone())
  "
  # Output: lowercase: (0,)   uppercase: (6,)
  ```

- **Fix:** Change `weekly_review.py:61, 65, 116` from `'closed'` → `'CLOSED'`; or change `journal.close_trade()` + add a migration. Cheapest fix: change the three query literals.

---

### DB2 — [HIGH] VIX always None in Portfolio tab / EOD Report (wrong ticker)

- **Severity:** HIGH
- **Files:** `eod_report.py:35-53`, `dashboard.py:_load_eod()`
- **Category:** Data Error — always missing
- **Description:**
  `_fetch_nifty_eod()` in `eod_report.py` first tries ticker `^NSEBANK` (Nifty Bank index — not VIX) with a label of `"VIX"`. When that returns a price row, it assigns it as `vix`. When it fails it tries `INDIAVIX.NS` (invalid ticker). The correct ticker `^INDIAVIX` is used successfully in both `decision_engine.py` and `breadth.py` but never in `eod_report.py`.
  
  In practice: `^NSEBANK` succeeds (it's a valid index), so VIX is set to the Nifty Bank close price (~50,000) instead of the actual VIX value (~14–20). The Portfolio tab `Near Stop / VIX` indicator will show a nonsensical 50,000-range value.

- **Repro:**
  ```python
  from eod_report import get_eod_data
  d = get_eod_data()
  print(d['nifty']['vix'])  # prints ~50000 or None — never 14-20
  ```

- **Fix:** Replace `eod_report.py:35-53`:
  ```python
  ticker = yf.Ticker("^INDIAVIX")
  data = ticker.fast_info
  vix = data.get("last_price")
  ```

---

### DB3 — [HIGH] Market tab "Long-Term Holdings" Score column always "—"

- **Severity:** HIGH
- **Files:** `holdings_advisor.py:return dict (all paths)`, `dashboard.py:947`
- **Category:** Data Error — broken column
- **Description:**
  Dashboard Market tab renders a Holdings table with a "Score" column via `h.get("score", "—")` (line 947). The `get_all_holdings_actions()` function returns dicts with keys: `symbol, action, technical_status, fundamental_note, risk, support, resistance, confidence, reason, price, rsi, ret_1m`. There is no `score` key. The column therefore always renders `"—"` for every holding regardless of conditions.

- **Repro:**
  ```python
  from holdings_advisor import get_all_holdings_actions
  h = get_all_holdings_actions()[0]
  print('score' in h)  # False
  print(h.keys())
  ```

- **Fix:** Either (a) add a `score` field to the return dict in `holdings_advisor.py` (e.g., derive from RSI + ret_1m + action), or (b) remove the Score column from the dashboard table.

---

### DB4 — [HIGH] `near_stop` alert inconsistency between Portfolio tab and EOD Report

- **Severity:** HIGH
- **Files:** `dashboard.py:~1400` (Portfolio open positions), `eod_report.py:112`
- **Category:** Logic Error — different results for the same trade
- **Description:**
  The two displays compute `near_stop` with different denominators, producing different boolean results for the same position:
  
  - **eod_report.py:112 (dynamic):** `pct_to_stop = (close - stop) / stop * 100`  
    Near = True when `pct_to_stop < 3.0` (i.e., price is within 3% of stop measured from stop)
  
  - **dashboard.py Portfolio tab (static):** Uses `(entry - stop_l) / entry * 100`  
    This measures the stop distance relative to entry — a fixed number that never changes with price
  
  **Example:** entry=100, stop=95, current_close=96  
  - EOD: pct_to_stop = (96–95)/95 × 100 = 1.05% → near_stop = True ⚠  
  - Dashboard: (100–95)/100 × 100 = 5.0% → near_stop = False ✓ (no alert shown)
  
  A trader could miss a stop-proximity alert on the dashboard while the EOD email correctly fires.

- **Fix:** Dashboard Portfolio open positions should replicate eod_report.py's dynamic formula, fetching live price or at minimum using the stored close price.

---

### DB5 — [HIGH] Holdings architecture violation — analysis imports delivery layer

- **Severity:** HIGH
- **Files:** `holdings_advisor.py:21` (`from notify import HOLDINGS`), `notify.py:1-30`
- **Category:** Architecture violation + reliability risk
- **Description:**
  `holdings_advisor.py` (Analysis tier) imports `HOLDINGS` from `notify.py` (Presentation/Delivery tier). `notify.py` imports `credentials.py` at module load. In any deployment environment where `credentials.py` is absent (CI, Docker, fresh clone), importing `holdings_advisor` raises `ModuleNotFoundError` or `ImportError`, crashing any dashboard tab that calls `_load_holdings()`.
  
  The `HOLDINGS_META` ground truth for long-term holdings is already in `notify.py`, but the dependency direction is inverted.

- **Fix:** Move `HOLDINGS` and `HOLDINGS_META` to a shared config module (e.g., `config.py` or a new `holdings_config.py`) that has no external import dependencies. Both `notify.py` and `holdings_advisor.py` import from there.

---

### DB6 — [MEDIUM] Dashboard Screener tab uses different engine than email screener (report parity gap)

- **Severity:** MEDIUM (parity gap, not a crash)
- **Files:** `dashboard.py:_load_opportunities()`, `opportunity_finder.py`, `screener.py`, `automate.py:screener`
- **Category:** Report Parity — wrong data source
- **Description:**
  The **email NSE Screener** (`automate.py screener` → `screener.py`) runs a full NSE scan with:
  - 10+ technical indicators
  - Fundamental filters (PE, promoter holding, delivery %)
  - Pattern matching (VCP, EMA pullback, etc.)
  - Breadth weighting
  
  The **dashboard Screener tab** calls `get_top_opportunities()` from `opportunity_finder.py`, which runs a lightweight 5-factor screen on the 1,130-stock WATCHLIST only (no fundamentals, no pattern matching, simplified scoring).
  
  A stock that appears in the screener email may be absent from the dashboard Screener tab, and vice versa. Users cannot reproduce email screener results from the dashboard.

- **Fix:** Add a "Full Screen" mode to the Screener tab that renders cached results from `screener.py`'s last run (read from the output file/DB). Keep the lightweight screen as a "Quick Screen" for intraday use.

---

### DB7 — [MEDIUM] `concentration_penalty` computed but never used in `div_score`

- **Severity:** MEDIUM (wrong portfolio health score)
- **File:** `decision_engine.py:get_portfolio_health()`, lines ~450-480
- **Category:** Logic Error — dead variable affecting output
- **Description:**
  ```python
  concentration_penalty = max(0, top_pct - 40) * 0.5  # computed
  div_score = 100 - sum(penalties)  # concentration_penalty NOT in sum
  ```
  The diversity score ignores concentration. A portfolio with 80% in one stock gets the same `div_score` as a balanced portfolio.
  
  `correlation_warning` message says "3 or more positions in the same sector" but the condition is simply `top_pct > 40%` regardless of sector count.

- **Fix:** Add `concentration_penalty` to the `penalties` list. Fix the warning message to reflect the actual condition.

---

### DB8 — [MEDIUM] `_load_eod()` TTL=900s too long for live intraday MTM alerts

- **Severity:** MEDIUM (stale alerts during market hours)
- **File:** `dashboard.py:~458`, `_load_eod()`
- **Category:** Performance / Reliability
- **Description:**
  `_load_eod` uses `ttl=900` (15 minutes). During market hours (09:15–15:30 IST), positions can cross stop or target levels within minutes. A 15-minute stale cache means:
  - `near_stop` alerts can be 15 minutes late
  - `near_target` alerts can miss the window entirely
  - MTM P&L figures are 15 minutes stale
  
  All other "near-live" loaders (`_load_portfolio`, `_load_entry`) use `ttl=60`.

- **Fix:** Reduce `_load_eod` TTL to `60–120` seconds during market hours, or expose a manual "Refresh" button that clears the cache.

---

### DB9 — [MEDIUM] Capital allocation double-computed with different TTLs → Home vs KPI bar diverge

- **Severity:** MEDIUM (confusing UI inconsistency)
- **Files:** `dashboard.py:_load_market()` (ttl=600), `_load_home()` (ttl=300)
- **Category:** UI Inconsistency / Performance
- **Description:**
  `get_capital_allocation()` is called independently in both `_load_market()` (which powers the KPI bar at the top of every page) and `_load_home()` (which powers the Home tab plan section). The two caches expire at different times. For a 5-minute window after `_load_home` refreshes but before `_load_market` does, the KPI bar and Home tab can display different "Cash Available" / "Max Deploy" numbers.
  
  Also: two independent calls to `get_capital_allocation()` → `get_open_trades()` → SQLite → yfinance per cold start. Wasted CPU and slower load.

- **Fix:** Compute once in `_load_market()` (source of truth) and pass the result into `_load_home()`, or unify into a single `_load_context()` loader.

---

### DB10 — [MEDIUM] `SECTOR_MAP_LITE` in `decision_engine.py` is stale

- **Severity:** MEDIUM (wrong portfolio health sector allocation)
- **File:** `decision_engine.py:27-35`
- **Category:** Data Error — stale data
- **Description:**
  `SECTOR_MAP_LITE` is a hardcoded dict used to assign sectors to long-term holdings for portfolio health calculation. It contains `E2E, HEG, KSHINTL` which were sold 2026-07-28. It is missing `BSE, HFCL, COALINDIA, RADICO` from the current 8-holding portfolio. The sector concentration and `correlation_warning` outputs in `get_portfolio_health()` are therefore wrong.

- **Fix:** Either auto-derive from `HOLDINGS_META` × `config.SECTOR_MAP`, or update `SECTOR_MAP_LITE` to the current portfolio holdings.

---

### DB11 — [MEDIUM] `format_weekly_html()` stray quote in Net After Tax string

- **Severity:** MEDIUM (malformed HTML in email)
- **File:** `weekly_review.py:731`
- **Category:** HTML Bug
- **Description:**
  ```python
  f"+'&#8377;{...}"   # stray ' before &#8377;
  ```
  Renders as `+'₹12,345` in the weekly email HTML. The `+` and `'` appear as literal characters before the rupee symbol.

- **Fix:** Remove the stray single-quote: `f"+&#8377;{...}"` (or use `_inr()` helper).

---

## Explicitly checked and NOT present (good news)

These known anti-patterns were searched for and are **absent / already handled**:

- **Streamlit `width="stretch"`** — none; all Plotly charts use `use_container_width=True`.
- **`match`/`case`** — none anywhere (3.9-safe).
- **Executable `X | None` unions** — none in runtime code (only in docstrings).
- **`plan.get("focus"/"action_items"/"mode")`** — dashboard uses correct `overall_action`/`avoid_rules`/`regime` (`dashboard.py:716-719`).
- **`lesson.get("lesson"/"text"/"source")` as primary** — dashboard reads `body`/`title` first (`dashboard.py:803-804`); the extra fallbacks are dead but harmless.
- **`exit e['symbol']` misuse** — `_exit_sym` correctly falls back to `e['trade']['symbol']` (`dashboard.py:770-772`).
- **`get_risk_warnings` tuple mishandling** — dashboard uses `isinstance` str/tuple branches (`dashboard.py:751-766`); `.get()` only on the non-tuple fallback branch.
- **Streamlit widget key conflicts** — unique keys at 1290/1306/1322/1338; none duplicated.
- **DataFrame Arrow crash (str "—" mixed with numbers)** — dashboard string-formats columns before building DataFrames; `test_dashboard.py` explicitly asserts string-column consistency. No confirmed mixed-type column found.
