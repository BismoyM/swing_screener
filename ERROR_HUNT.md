# ERROR HUNT — NSE Swing Screener Dashboard
Generated: 2026-07-29  
Scope: dashboard.py (~1937 lines) + decision_engine.py, plan_engine.py, exit_signals.py,
holdings_advisor.py, eod_report.py, entry_report.py, weekly_review.py, ipo.py, health_report.py

---

## CRITICAL

### C1 — `week_trades` passes a list to st.metric()
**File:** `dashboard.py:1696`  
**Also:** `weekly_review.py:282`

`get_weekly_stats()` returns `week_trades` as a list of trade dicts (raw rows from the DB).
The dashboard does `week_trades = wk.get("week_trades", 0)` and then passes that list
directly to `st.metric("Trades", week_trades)`. Streamlit metric expects a str/int/float,
not a list — in recent Streamlit versions this will either display `[{…}, {…}]` as the
metric value or throw a TypeError.

Fix: change line 1696 to `st.metric("Trades", len(week_trades) if isinstance(week_trades, list) else week_trades)`.
Or in `weekly_review.py`, rename the list to `week_trade_list` and add a separate
`week_trade_count` int key to the return dict.

---

### C2 — Journal Lessons rendered as raw Python dict repr
**File:** `dashboard.py:1748`  
**Also:** `weekly_review.py:290` (`_get_lessons_from_journal` returns dicts)

`_get_lessons_from_journal()` returns `list[dict]` where each dict has keys `{symbol, lesson, exit_date}`.
The dashboard iterates and renders `f'...{lesson}...'` directly, so every card shows
`{'symbol': 'X', 'lesson': '...text...', 'exit_date': '2025-06-01'}` as raw Python repr.

Fix at dashboard.py:1748:
```python
for item in lessons[:5]:
    if isinstance(item, dict):
        txt = item.get("lesson") or str(item)
        src = item.get("symbol", "")
    else:
        txt, src = str(item), ""
    st.markdown(f'<div class="plan-card"...>{src}: {txt}</div>', ...)
```

---

## HIGH

### H1 — Nifty Benchmark and STCG Tax sections permanently blank
**File:** `dashboard.py:1653, 1671`  
**Also:** `weekly_review.py:280–292`

`get_weekly_stats()` does NOT include `nifty_benchmark` or `stcg` in its return dict.
The dashboard does `wk.get("nifty_benchmark") or {}` and `wk.get("stcg") or {}`, both
always `{}`, so the "Nifty Benchmark" and "Indian Tax Estimate" sections (lines 1654–1686)
will never render — they are feature-complete code that is permanently dead.

`_fetch_nifty_benchmark()` and `_compute_stcg_tax()` are both defined in weekly_review.py
but are only called in the CLI printer (`print_weekly_review`) and never in `get_weekly_stats()`.

Fix: add these calls to `get_weekly_stats()`:
```python
return {
    **base_stats,
    ...existing keys...,
    'nifty_benchmark': _fetch_nifty_benchmark(),
    'stcg':            _compute_stcg_tax(),
}
```

---

### H2 — Multiple st.dataframe() calls without try/except (pyarrow crash kills entire tab)
**File:** `dashboard.py` at lines: 925, 1349, 1414, 1602, 1620, 1793, 1826, 1892

Eight `st.dataframe()` calls have no surrounding try/except. If pyarrow fails to serialize
any column (mixed types, unhashable objects, timezone-aware timestamps), the entire tab
raises an unhandled exception and the user sees a full tab crash instead of a graceful
fallback message.

The highest-risk calls are:
- Line 925: holdings table (`h_rows`) — Score column uses `h.get("score", "—")`, will always
  be "—" string since holdings_advisor returns no `score` key, but any future schema change
  adding an int would produce mixed str/int.
- Line 1793: IPO table — "Price Band" column is `ipo.get("price_band") or "—"` where
  `price_band` is stored as `_num(price_band)` (float or None). If any row has an unparseable
  price band, `None or "—"` produces a string, creating a float/string mixed column.
- Line 1826: Recent listings — "IPO Price" and "Listing Price" use `r.get("ipo_price") or "—"`
  which is safe in practice (ipo.py filters out unparseable rows), but defensive coding required.

Fix pattern for every st.dataframe call:
```python
try:
    st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
except Exception as e:
    st.warning(f"Table render error: {e}")
    st.json(rows[:5])  # fallback
```

Additionally, for IPO table "Price Band" column, force string before building the DataFrame:
```python
"Price Band": str(ipo.get("price_band") or ipo.get("price", "—")),
```

---

### H3 — Direct key access on opportunity dicts in entry_report.py (KeyError)
**File:** `entry_report.py:403–408`

```python
for o in raw_opps:
    sym       = o['symbol']          # KeyError if missing
    zone_low  = o['entry_zone_low']  # KeyError if missing
    zone_high = o['entry_zone_high'] # KeyError if missing
    ...
    t1 = o['target_1']               # KeyError if missing
```

If `get_top_opportunities()` returns any dict with a missing key (e.g., during a partial
screener run or a schema change), the entire `get_entry_confirmation()` call raises
`KeyError` and the Entry tab shows an error page.

Fix: use `.get()` with safe defaults:
```python
sym       = o.get('symbol', '?')
zone_low  = o.get('entry_zone_low')
zone_high = o.get('entry_zone_high')
t1        = o.get('target_1')
if zone_low is None or zone_high is None:
    skip_list.append({...})
    continue
```

---

### H4 — Direct key access on trade dicts in eod_report.py (KeyError)
**File:** `eod_report.py:97–102`

```python
for t in open_trades:
    sym    = t['symbol']       # KeyError
    entry  = float(t['entry_price'])  # KeyError or TypeError if None
    stop   = float(t['stop_loss'])    # KeyError
    shares = int(t['shares'])         # KeyError
    t1     = float(t['target_1']) if t['target_1'] else None  # KeyError if key absent
```

The last line `t['target_1']` (not `t.get('target_1')`) will raise `KeyError` if the key
is absent from the trade dict. This crashes the entire EOD data fetch and the Portfolio
tab's MTM section.

Fix:
```python
sym    = t.get('symbol', '?')
entry  = float(t.get('entry_price') or 0)
stop   = float(t.get('stop_loss')   or 0)
shares = int(t.get('shares')        or 0)
t1_raw = t.get('target_1')
t1     = float(t1_raw) if t1_raw else None
```

---

### H5 — `build_ai_summary` and `get_capital_allocation` use bare key access on potentially-empty dicts
**File:** `decision_engine.py:229–230, 377–379, 396–402`

`get_capital_allocation()`:
```python
deploy_pct     = market_decision['capital_deploy_pct'] / 100.0  # KeyError if {} passed
effective_risk = drawdown_stats['effective_risk']                # KeyError if {} passed
```

`build_ai_summary()`:
```python
regime = market['regime']             # KeyError
vix    = market['vix']                # KeyError
deploy = market['capital_deploy_pct'] # KeyError
...
capital['max_capital_to_deploy']      # KeyError
capital['max_new_trades']             # KeyError
```

In `_load_market()` (dashboard.py:412–413) `cap = get_capital_allocation(...)` is inside
`try/except Exception: cap = {}`. If that exception is caught, `cap = {}` propagates into
`_load_home()` which then calls `build_ai_summary(..., capital_alloc={}, ...)`, and the
KeyError from `capital['max_capital_to_deploy']` would surface there instead.

Fix: use `.get()` with safe defaults:
```python
deploy_pct     = (market_decision.get('capital_deploy_pct') or 0) / 100.0
effective_risk = drawdown_stats.get('effective_risk', 3000)
```
And in `build_ai_summary`:
```python
regime = market.get('regime', 'UNKNOWN')
...
capital.get('max_capital_to_deploy', 0)
```

---

### H6 — `holdings_advisor.py` module-level import from notify.py
**File:** `holdings_advisor.py:21`

```python
from notify import HOLDINGS   # live holdings list
```

This is a module-level import (not inside a function). If `notify.py` is missing, was
renamed, or `HOLDINGS` is not defined in it, `import holdings_advisor` fails with
`ImportError` or `AttributeError`. This causes the entire `_load_holdings()` cached
loader in dashboard.py to throw an exception, and the Home and Market tabs both show
holdings-related errors.

The `from notify import HOLDINGS_META` imports in dashboard.py itself (lines 406, 494)
are correctly guarded with try/except. The holdings_advisor import is not.

Fix: guard the import inside the function:
```python
def get_all_holdings_actions(skip_fundamentals=True):
    try:
        from notify import HOLDINGS
    except ImportError:
        return []
    ...
```

---

## MEDIUM

### M1 — Bare `except Exception` with no logging (swallows errors silently)
**File:** `dashboard.py`

| Lines | Context |
|-------|---------|
| 408–409 | `except Exception: hd = 0` — HOLDINGS_META import error |
| 412–413 | `except Exception: cap = {}` — capital allocation failure |
| 854–855 | `except Exception: pass` — home tab holdings section |
| 1912–1913 | `except Exception:` — crontab reading |

None of these log to console or display any warning. The 854–855 case is especially
dangerous — if `_load_holdings()` raises an unrelated bug (e.g., a TypeError in the
indicator logic), it is silently swallowed and the Holdings Actions section simply
disappears with no user-visible indication.

Fix: at minimum, log to stderr:
```python
except Exception as e:
    import traceback; traceback.print_exc()  # or st.warning(f"Holdings error: {e}")
    pass
```

---

### M2 — IPO table displays GMP as raw float, not formatted string
**File:** `dashboard.py:1787`  
**Also:** `ipo.py:276`

Dashboard uses `ipo.get("gmp_str") or ipo.get("gmp", "—")`. The key `gmp_str` does not
exist in the IPO dict returned by `get_ipo_data()` — only `gmp` (float) exists. So this
always evaluates to the float value (e.g., `45.0`), not a formatted "₹45 (12%)" string.
The GMP column shows raw floats like `45.0` instead of something human-readable.

Fix: either store `gmp_str` in the IPO dict from ipo.py, or format in the dashboard:
```python
gmp_val = ipo.get("gmp", 0)
gmp_pct = ipo.get("gmp_pct", 0)
"GMP": f"₹{gmp_val:.0f} ({gmp_pct:+.1f}%)" if gmp_val else "—",
```

---

### M3 — `_build_next_week_plan` defined but never called (dead code)
**File:** `weekly_review.py:295–348`

The function `_build_next_week_plan(stats, market_decision, drawdown_stats)` is fully
implemented (53 lines) but is never called from `get_weekly_stats()`, from any public
API, or from any imported module. The dashboard never sees its output.

Fix: either call it from `get_weekly_stats()` and include `'next_week_plan'` in the
return dict, or delete it.

---

### M4 — `score` column in holdings table always displays "—"
**File:** `dashboard.py:920–925`

`holdings_advisor.get_all_holdings_actions()` does not return a `score` key in any of
its result dicts. The dashboard builds `"Score": h.get("score", "—")` which will be "—"
for every row. Users see a Score column that is always blank.

Fix: either remove the Score column from the table, or add `score` to the
holdings_advisor return dict (it computes signals_positive which could serve as a proxy).

---

## LOW

### L1 — `deploy_amt` falsiness treats 0 as "no deploy" amount
**File:** `dashboard.py:706`

```python
deploy_txt = f" · Deploy up to ₹{deploy_amt:,.0f}" if deploy_amt else ""
```

If `deploy_amt` is 0 (legitimate: "deploy 0 capital today"), the falsy check suppresses
the deploy amount display. This is logically incorrect — 0 is meaningful (it means "do
not trade today"). The user sees no deploy amount note when the system is saying
"deploy nothing."

Fix: `if deploy_amt is not None else ""`

---

### L2 — Hardcoded home-directory path for cron log
**File:** `health_report.py:18`

```python
LOG_PATH = os.path.expanduser('~/swing_screener_cron.log')
```

This assumes the log lives in the user's home directory. If the installation uses a
different log path (e.g., `/var/log/`, a project-local `logs/` folder, or a different
username), health delivery stats will always show 0 (sent=0, email_ok=0, etc.) because
the file won't be found. The `_delivery_health()` function checks `os.path.exists()` and
returns safely, but the UI will show all zeroes with no indication of why.

This should be sourced from config.py or an environment variable.

---

### L3 — `max_drawdown_pct` used with wrong sign direction
**File:** `dashboard.py:1536`

```python
st.metric("Max Drawdown", _pct(-dd_pct))
```

`dd_pct = stats.get("max_drawdown_pct", 0)` from journal.py `get_stats()` — this value
is already stored as a positive float (e.g., 8.2 means 8.2% drawdown). Negating it
produces -8.2% in the metric. `_pct(-dd_pct)` renders as `-8.2%`. This is correct for
display (drawdown is a negative concept), but if `max_drawdown_pct` were ever stored as
a negative float in the DB, the double-negation would show +8.2% instead. Verify the
sign convention is consistent.

---

## Summary Table

| ID  | Severity | File | Lines | Category |
|-----|----------|------|-------|----------|
| C1  | CRITICAL | dashboard.py / weekly_review.py | 1696 / 282 | Wrong type to st.metric |
| C2  | CRITICAL | dashboard.py / weekly_review.py | 1748 / 290 | Dict rendered as repr |
| H1  | HIGH | dashboard.py / weekly_review.py | 1653–1686 / 280–292 | Dead feature (missing return keys) |
| H2  | HIGH | dashboard.py | 925,1349,1414,1602,1620,1793,1826,1892 | st.dataframe unguarded (pyarrow crash) |
| H3  | HIGH | entry_report.py | 403–408 | Bare key access → KeyError |
| H4  | HIGH | eod_report.py | 97–102 | Bare key access → KeyError |
| H5  | HIGH | decision_engine.py | 229–230, 377–402 | Bare key access on possibly-empty dicts |
| H6  | HIGH | holdings_advisor.py | 21 | Module-level import, no guard |
| M1  | MEDIUM | dashboard.py | 408–413, 854–855, 1912–1913 | Silent error swallowing |
| M2  | MEDIUM | dashboard.py / ipo.py | 1787 / 276 | Missing gmp_str key, display bug |
| M3  | MEDIUM | weekly_review.py | 295–348 | Dead function, never called |
| M4  | MEDIUM | dashboard.py | 920–925 | Score column always "—" |
| L1  | LOW | dashboard.py | 706 | 0 treated as falsy (deploy_amt) |
| L2  | LOW | health_report.py | 18 | Hardcoded home-dir log path |
| L3  | LOW | dashboard.py | 1536 | Double-negation sign risk |
