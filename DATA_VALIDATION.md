# Data Integrity Audit — NSE Swing Screener Dashboard
**Generated:** 2026-07-29  
**Auditor:** Claude Code (automated trace, no runtime execution)

---

## Audit Scope

Traced every metric in `dashboard.py` back to the function that provides it.  
Compared the dict keys each function actually returns against the keys the dashboard accesses.

---

## 1. `get_capital_allocation()` — PASS

**Module:** `decision_engine.py`  
**Actual return keys:** `max_capital_to_deploy`, `max_new_trades`, `max_risk_per_trade`, `cash_available`, `cash_pct`, `deployed_approx`, `open_risk`, `open_risk_pct`, `slots_available`, `notes`

**Dashboard accesses:** `max_risk_per_trade`, `slots_available`, `max_capital_to_deploy`, `cash_available`, `open_risk_pct`, `notes`

**Result:** All accessed keys exist. No mismatches.

---

## 2. `get_market_decision()` — PASS

**Module:** `decision_engine.py`  
**Actual return keys:** `regime`, `regime_score`, `regime_signals`, `nifty_price`, `vix`, `vix_label`, `capital_deploy_pct`, `action`, `deploy_reasons`

**Dashboard accesses:** `regime`, `capital_deploy_pct`, `nifty_price`, `vix`, `regime_score`, `deploy_reasons`, `regime_signals`

**Result:** All accessed keys exist. Dashboard also checks `market.get("signals")` as a fallback for `regime_signals`, which is unnecessary but harmless.

---

## 3. `get_portfolio_health()` — PASS

**Module:** `decision_engine.py`  
**Actual return keys:** `diversification_score`, `sector_allocation`, `sector_concentration`, `cash_pct`, `open_risk_pct`, `portfolio_heat`, `correlation_warning`, `open_position_count`, `total_holdings`

**Dashboard accesses:** `portfolio_heat`, `diversification_score`, `cash_pct`, `open_risk_pct`, `sector_concentration`, `correlation_warning`

**Result:** All accessed keys exist. No mismatches.

---

## 4. `get_todays_plan()` — PASS (with note)

**Module:** `plan_engine.py`  
**Actual return keys:** `regime`, `regime_icon`, `regime_color`, `conf_pct`, `deploy_amt`, `deploy_pct`, `max_trades`, `top_sym`, `top_stars`, `top_score`, `review_needed`, `avoid_rules`, `cash`, `open_count`, `overall_action`, `action_color`, `action_bg`, `nifty_price`, `vix`, `vix_label`

**Dashboard accesses:** `overall_action`, `avoid_rules`, `regime`, `top_sym`, `deploy_amt`

**Result:** All five keys the dashboard accesses exist in the returned dict. No key mismatch.

**Note:** `overall_action` values contain HTML entities (e.g. `'&#10004; Deploy Capital'`). These render correctly because the dashboard uses `unsafe_allow_html=True`.

---

## 5. `run_exit_signals()` — TWO DEFECTS

**Module:** `exit_signals.py`

### Structure
`run_exit_signals()` returns a list. Each element contains all keys from `check_exit_signal()` (flat) **plus** `trade` (the original trade dict):

```
{
  'verdict', 'exit_signals', 'watch_signals', 'price', 'unrealised_pnl',
  'unrealised_pct', 'days_held', 'stop_dist_pct', 't1_dist_pct',
  'rsi', 'ema21', 'trailing_stop',
  'trade': { 'symbol', 'entry_price', 'stop_loss', ... }
}
```

`symbol` is **not** a top-level key.

### Defect 5a — `_exit_sym()` dead first lookup (LOW severity)

```python
def _exit_sym(e):
    return (e.get("symbol") or           # always None — key does not exist at top level
            (e.get("trade") or {}).get("symbol") or "—")
```

`e.get("symbol")` is always `None` because `symbol` lives inside `e['trade']`. The fallback `(e.get("trade") or {}).get("symbol")` works correctly, so no data is lost, but the intent is misleading and the first lookup is always wasted.

**Impact:** No visible bug, correct symbol is displayed.

### Defect 5b — `_exit_rsn()` never reads `watch_signals` (HIGH severity)

```python
def _exit_rsn(e):
    rsn = e.get("reason") or e.get("reasons") or e.get("exit_signals") or []
    return " | ".join(rsn) if isinstance(rsn, list) else str(rsn)
```

When verdict is `WATCH` or `HOLD`, `exit_signals` is an empty list `[]`. The real reason strings are in `watch_signals`, which is never accessed here.

| Verdict   | `exit_signals`    | `watch_signals`    | Displayed reason |
|-----------|-------------------|--------------------|-----------------|
| EXIT NOW  | non-empty list    | empty              | ✓ Correct       |
| WATCH     | empty list `[]`   | non-empty list     | "" (blank)      |
| HOLD      | empty list `[]`   | non-empty list     | "" (blank)      |

**Impact:** All WATCH and HOLD exit signal cards show an empty reason string. Users cannot see why a position is being flagged for monitoring.

**Fix:** Change to:
```python
rsn = e.get("exit_signals") or e.get("watch_signals") or []
```

---

## 6. `get_breadth_data()` — PASS

**Module:** `breadth.py`  
**Actual return keys:** `vix`, `vix_label`, `vix_description`, `sector_returns`, `strongest_sector`, `weakest_sector`, `positive_sectors`, `total_sectors`, `breadth_score`, `breadth_label`, `notes`

**Dashboard accesses:** `breadth_score`, `breadth_label`, `positive_sectors`, `total_sectors`, `sector_returns`

**Note:** Dashboard accesses `breadth.get("breadth_label") or breadth.get("grade", "—")`. The `grade` fallback is dead code — the correct key `breadth_label` always exists.

**Result:** No mismatches.

---

## 7. `get_eod_data()` — NEAR PASS (one dead fallback)

**Module:** `eod_report.py`  
**Actual return keys:** `date`, `nifty`, `vix`, `positions`, `total_mtm`, `top_gainers`, `top_losers`, `all_time`

Each position dict keys: `id`, `symbol`, `entry`, `stop`, `target_1`, `shares`, `close`, `day_chg`, `mtm_pnl`, `mtm_pct`, `pct_to_stop`, `pct_to_t1`, `near_stop`, `near_target`, `setup_type`

**Dashboard accesses:**
```python
pct_t1 = pos.get("pct_to_t1") or pos.get("pct_to_target1")
```
`pct_to_t1` is the correct key and exists. `pct_to_target1` is a dead fallback that does not exist in the returned dict. No data loss since the primary key is correct.

**`all_time` from `get_stats()`:**
```python
wr = all_time.get("win_rate_pct") or all_time.get("win_rate", 0)
```
Both keys exist in `get_stats()` return (they hold the same value). No mismatch.

**Result:** All top-level and position-level keys are correct. One dead fallback key `pct_to_target1` is benign.

---

## 8. `get_weekly_stats()` — THREE DEFECTS (most critical section)

**Module:** `weekly_review.py`

### What `get_weekly_stats()` actually returns

```python
{
  # Spread from get_stats(): total_trades, winners, losers, win_rate,
  # win_rate_pct, total_pnl, avg_win, avg_loss, profit_factor, best_trade,
  # worst_trade, avg_r, avg_win_r, avg_loss_r, expectancy_r,
  # setup_breakdown, max_win_streak, max_loss_streak, current_streak,
  # max_drawdown_pct, monthly_pnl, best_month, worst_month
  
  'week_trades':        list[dict],   # list of closed trade row dicts
  'week_pnl':           float,
  'week_wins':          int,
  'week_losses':        int,
  'avg_holding_days':   float | None,
  'best_trade':         dict | None,
  'worst_trade':        dict | None,
  'biggest_mistake':    dict | None,
  'lessons':            list,
  'consecutive_losses': int,
}
```

### Defect 8a — `nifty_benchmark` key does not exist (CRITICAL)

**Dashboard expects:** `wk.get("nifty_benchmark") or {}`  
**Actual:** `_fetch_nifty_benchmark()` is only called inside `print_weekly_review()`, the CLI printer function. It is **never called** inside `get_weekly_stats()` and the result is never added to the returned dict.

**Impact:** `wk.get("nifty_benchmark")` always returns `None`. The entire "Nifty Benchmark" section (4 metrics: Nifty Close, Week Return, Month Return, FY Return) **never renders** in the Journal tab.

**Fix:** Add to `get_weekly_stats()`:
```python
'nifty_benchmark': _fetch_nifty_benchmark(),
```

### Defect 8b — `stcg` key does not exist (CRITICAL)

**Dashboard expects:** `wk.get("stcg") or {}`  
**Actual:** `_compute_stcg_tax()` is only called inside `print_weekly_review()`. It is **never called** inside `get_weekly_stats()`.

**Impact:** `wk.get("stcg")` always returns `None`. The entire "Indian Tax Estimate (STCG @ 20%)" section (3 metrics: FY Gross Profit, Net STCG, Tax Estimate) **never renders** in the Journal tab.

**Fix:** Add to `get_weekly_stats()`:
```python
'stcg': _compute_stcg_tax(),
```

### Defect 8c — `week_trades` is a list, displayed as scalar metric (HIGH)

**Dashboard code:**
```python
week_trades = wk.get("week_trades", 0)
...
if week_trades:
    with wc1: st.metric("Trades", week_trades)
```

**Actual value:** `week_trades` in `get_weekly_stats()` is `_get_closed_trades(since_date=week_start)` — a **list of row dicts**, not an integer count.

**Impact:** `st.metric("Trades", week_trades)` passes a list object to Streamlit's metric widget. Streamlit expects a scalar (int, float, or str). This causes either a runtime error or renders `[{...}, {...}]` as the metric value.

**Expected:** The count of trades this week.  
**Fix:** Change dashboard access to `len(wk.get("week_trades") or [])`, or add a separate `week_trade_count` key to `get_weekly_stats()`.

---

## 9. `get_ipo_data()` — TWO DEFECTS

**Module:** `ipo.py`

Each mainboard/SME entry returns:
```
'name', 'gmp' (float), 'gmp_pct', 'trend', 'price_band' (float | None),
'est_listing', 'dates', 'type', 'status', 'rec', 'rec_reason'
```

### Defect 9a — `gmp_str` key does not exist (MEDIUM)

**Dashboard code:**
```python
"GMP": ipo.get("gmp_str") or ipo.get("gmp", "—"),
```

**Expected key:** `gmp_str` (a pre-formatted string like "₹75")  
**Actual key:** `gmp` (a raw float, e.g. `75.0`)

`get_ipo_data()` stores `_num(gmp_str)` under the key `gmp`, which discards the original formatted string. The `gmp_str` key is never created.

**Impact:** The GMP column falls back to the raw float (e.g. `75.0` instead of "₹75"). Display is technically correct numerically, but loses the original currency formatting.

**Fix:** Either rename the dashboard access to `ipo.get("gmp", "—")` or have `get_ipo_data()` preserve `'gmp_str': gmp_str` in the entry dict.

### Defect 9b — `price_band` is a parsed float, not the band string (MEDIUM)

**Dashboard code:**
```python
"Price Band": ipo.get("price_band") or ipo.get("price", "—"),
```

**Expected:** The original price band string, e.g. "₹420–440"  
**Actual:** `ipo.get("price_band")` returns a float — specifically `_num(price_band)` which extracts only the first number (lower bound), e.g. `420.0`. The full band string is discarded. The `price` fallback key does not exist.

**Impact:** Price Band column shows only the lower bound as a float (e.g. `420.0`) instead of the full band range (e.g. "₹420–440"). No fallback is available since `price` is not in the dict.

**Fix:** Preserve the original string in `get_ipo_data()`:
```python
'price_band_str': price_band,   # original scraped string
'price_band':     _num(price_band),  # parsed float
```
Then in dashboard: `ipo.get("price_band_str") or ipo.get("price_band", "—")`

---

## Summary Table

| # | Function | Key / Issue | Severity | Effect |
|---|----------|-------------|----------|--------|
| 5b | `run_exit_signals()` | `watch_signals` never read; reasons blank for WATCH/HOLD | HIGH | WATCH and HOLD exit cards show empty reason |
| 8a | `get_weekly_stats()` | `nifty_benchmark` key absent | CRITICAL | Entire Nifty Benchmark section never renders |
| 8b | `get_weekly_stats()` | `stcg` key absent | CRITICAL | Entire Tax Estimate section never renders |
| 8c | `get_weekly_stats()` | `week_trades` is list, used as scalar in `st.metric` | HIGH | Trades metric in "This Week" shows a list object or errors |
| 9a | `get_ipo_data()` | `gmp_str` absent; falls back to raw float `gmp` | MEDIUM | GMP column shows raw float instead of formatted string |
| 9b | `get_ipo_data()` | `price_band` is float (lower bound only); string discarded | MEDIUM | Price Band shows only lower bound, no range |
| 5a | `run_exit_signals()` | `symbol` dead top-level lookup (graceful fallback exists) | LOW | No visible impact; fallback to `trade.symbol` works |

---

## Keys That Pass (No Mismatch)

- All `get_capital_allocation()` keys ✓
- All `get_market_decision()` keys ✓  
- All `get_portfolio_health()` keys ✓
- All `get_todays_plan()` keys used by dashboard ✓
- All `get_breadth_data()` keys ✓
- All `get_eod_data()` top-level keys ✓
- All position-level `eod_data['positions']` keys ✓
- All `get_ipo_data()` top-level keys (`mainboard`, `sme`, `recent`, `error`) ✓
- All `get_ipo_data()` recent listing keys ✓
- `monthly_pnl`, `best_trade`, `worst_trade`, `lessons`, `week_pnl`, `week_wins` from `get_weekly_stats()` ✓
