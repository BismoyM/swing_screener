# Architecture Audit — swing_screener

**Date:** 2026-07-29  
**Scope:** dashboard.py (1937 lines) vs. decision_engine.py, plan_engine.py, entry_report.py, eod_report.py, weekly_review.py, health_report.py, morning_brief.py, notify.py, config.py

---

## Executive Summary

The dashboard's cached loaders (`_load_*`) are architecturally sound — they call module public APIs and do not reimplement logic. However, there are two CRITICAL violations where business logic is duplicated directly in the render layer, plus a systemic issue in `decision_engine.py` that ignores `config.py` entirely.

No circular imports were detected between `dashboard.py` and any module.

---

## Findings

### CRITICAL — dashboard.py:629-634 — Cash fallback re-implements capital calculation

**File:** `dashboard.py`, lines 629–634  
**Criterion violated:** Dashboard must not re-implement logic that exists in a module.

```python
cash = cap_alloc.get("cash_available") or (
    300_000 - sum(
        (t.get("entry_price", 0) or 0) * (t.get("shares", 0) or 0)
        for t in open_trades
    )
)
```

`decision_engine.get_capital_allocation()` already computes `cash_available` correctly, accounting for holdings and open journal trades. This fallback silently diverges from the engine's logic and hardcodes `300_000` rather than using `config.CAPITAL`. If the primary value is `None` (API failure), this fallback produces a wrong result.

**Fix:** Remove the fallback or replace `300_000` with `config.CAPITAL` and accept that if `cap_alloc` returns no value, the display shows `—` rather than a stale calculation.

---

### CRITICAL — decision_engine.py:19-20 — Module ignores config.py constants

**File:** `decision_engine.py`, lines 19–20  
**Criterion violated:** Authoritative constants must live in one place (`config.py`).

```python
CAPITAL   = 300_000
MAX_POS   = 5
```

`config.py` already defines `CAPITAL = 300_000` and `MAX_POSITIONS = 5`. `decision_engine.py` defines its own copies at module level instead of importing them. If `config.CAPITAL` is ever updated, all capital allocation calculations in `decision_engine.py` (cash available, open risk pct, per-trade risk) will silently use the old value.

`BASE_RISK = 3_000` (line 21) is also hardcoded at 1% of 300 000. It should be derived: `BASE_RISK = int(CAPITAL * config.RISK_PER_TRADE_PCT / 100)`.

**Fix:**
```python
from config import CAPITAL, MAX_POSITIONS as MAX_POS, RISK_PER_TRADE_PCT
BASE_RISK = int(CAPITAL * RISK_PER_TRADE_PCT / 100)
```

---

### HIGH — dashboard.py:1327-1334 — Near-stop/near-T1 flag logic duplicated from eod_report

**File:** `dashboard.py`, lines 1327–1334  
**Criterion violated:** Dashboard re-implements business logic already returned by a module.

```python
pct_to_stop = ((entry - stop_l) / entry * 100) if entry and stop_l else None
pct_to_t1   = ((t1 - entry)    / entry * 100) if t1 and entry else None
flags = []
if pct_to_stop is not None and pct_to_stop < 5:
    flags.append("⚠ Near Stop")
if pct_to_t1 is not None and pct_to_t1 < 3:
    flags.append("★ Near T1")
```

`eod_report.get_eod_data()` already returns `near_stop` and `near_target` boolean fields (consumed correctly elsewhere on lines 1394–1400 and 1475–1476). This block recomputes the same logic with hardcoded thresholds (`< 5` and `< 3`) that are not defined in config. The thresholds can drift independently from the eod_report thresholds.

**Fix:** Use `eod_report` data or expose the thresholds in `config.py` and import them in both places. If the Portfolio tab needs this data before `eod` is loaded, pipe `near_stop`/`near_target` from the open-trades data structure directly.

---

### HIGH — plan_engine.py:21 — _MAX_RISK hardcoded instead of config-derived

**File:** `plan_engine.py`, line 21  
**Criterion violated:** Risk-per-trade is a business parameter that must come from `config.py`.

```python
_MAX_RISK = 3000  # ₹ per trade, system default
```

`plan_engine.py` correctly imports `CAPITAL` and `MAX_POSITIONS` from `config.py` (line 16). But it defines `_MAX_RISK = 3000` as a magic number rather than deriving it. `config.py` has `RISK_PER_TRADE_PCT = 1.0`, so the correct expression is `_MAX_RISK = int(CAPITAL * RISK_PER_TRADE_PCT / 100)`.

**Fix:**
```python
from config import CAPITAL, MAX_POSITIONS, RISK_PER_TRADE_PCT
_MAX_RISK = int(CAPITAL * RISK_PER_TRADE_PCT / 100)
```

---

### MEDIUM — dashboard.py:1383 — Hardcoded 300_000 in MTM percentage display

**File:** `dashboard.py`, line 1383

```python
f' ({("+" if total_mtm >= 0 else "")}{total_mtm/300_000*100:.2f}%)'
```

This is a display calculation that divides by capital — it should divide by `config.CAPITAL`. Currently, if capital is changed in `config.py`, the MTM percentage displayed will be wrong.

**Fix:** Import `CAPITAL` from `config` at the top of the file and use `total_mtm / CAPITAL * 100`.

---

### MEDIUM — dashboard.py:653 — Hardcoded 5 for MAX_POSITIONS in KPI bar

**File:** `dashboard.py`, line 653

```python
_kpi(k3, "Open Trades", f"{len(open_trades)} / 5", "c-text")
```

The `5` is `config.MAX_POSITIONS`. If max positions is adjusted in `config.py`, the KPI bar will show a stale denominator.

**Fix:** Import `MAX_POSITIONS` from `config` and use `f"{len(open_trades)} / {MAX_POSITIONS}"`.

---

### MEDIUM — dashboard.py — holdings_deployed computation duplicated in _load_market() and _load_home()

**Files:** `dashboard.py`, `_load_market()` (lines 406–408) and `_load_home()` (lines 494–496)

Both loaders independently compute:
```python
from notify import HOLDINGS_META
hd = sum(m.get('allocated', 0) for m in HOLDINGS_META.values())
```

This is not display logic — it is a data aggregation step that feeds into `get_capital_allocation()` and `get_portfolio_health()`. The two loaders are also separately cached with different TTLs (600 s for `_load_market()`, 300 s for `_load_home()`), so the same HOLDINGS_META could produce different `holdings_deployed` values during a window.

**Fix:** Extract a single `_get_holdings_deployed()` helper (with its own cache) and call it from both loaders. Better still, move this computation into `decision_engine.get_capital_allocation()` so callers do not need to supply it.

---

### MEDIUM — dashboard.py:803 — Risk coloring thresholds hardcoded as magic numbers

**File:** `dashboard.py`, line 803

```python
rcolor = "c-red" if open_risk_pct > 4 else ("c-amber" if open_risk_pct > 2 else "c-green")
```

The thresholds `4%` and `2%` are business risk limits. They originate from `decision_engine.py` logic but are not exported as named constants. If the risk tolerance changes, the dashboard coloring will not be updated automatically.

**Fix:** Add `RISK_ALERT_RED_PCT = 4` and `RISK_ALERT_AMBER_PCT = 2` to `config.py` and import them here.

---

### LOW — dashboard.py:1048-1052 — Score color thresholds hardcoded in screener tab

**File:** `dashboard.py`, lines 1048–1052

```python
score_color = (
    "#22C55E" if score >= 85
    else "#F59E0B" if score >= 70
    else "#EF4444"
)
```

`config.py` defines `MIN_SCORE = 40` and `ENTRY_REPORT_MIN_SCORE`. The screener color bands (85/70) are purely presentational, but they encode an implicit quality opinion. If the scoring criteria change, this coloring may need adjustment.

**Fix (optional):** Add `SCORE_BAND_HIGH = 85` and `SCORE_BAND_MED = 70` to `config.py`.

---

## Circular Import Check

All modules examined for reverse imports of `dashboard.py`:

| Module | Imports dashboard? |
|---|---|
| decision_engine.py | No |
| plan_engine.py | No |
| entry_report.py | No |
| eod_report.py | No |
| weekly_review.py | No |
| health_report.py | No |
| morning_brief.py | No |
| notify.py | No |

**Result: No circular imports detected.**

---

## Cached Loader Delegation Audit

All `_load_*` functions verified against the criterion that they must call module APIs and not reimplement logic:

| Loader | Delegates to | Logic reimplemented? |
|---|---|---|
| `_load_market()` | `get_market_decision`, `get_capital_allocation`, `get_drawdown_stats` | No (aside from `holdings_deployed` aggregation — flagged above) |
| `_load_breadth()` | `get_breadth_data` | No |
| `_load_opportunities()` | `get_top_opportunities` | No |
| `_load_portfolio()` | `get_open_trades` | No |
| `_load_stats()` | `get_stats`, `get_all_trades` | No |
| `_load_ipo()` | `get_ipo_data` | No |
| `_load_health()` | `get_health_data` | No |
| `_load_holdings()` | `get_all_holdings_actions` | No |
| `_load_eod()` | `get_eod_data` | No |
| `_load_entry()` | `get_entry_confirmation` | No |
| `_load_weekly()` | `get_weekly_stats` | No |
| `_load_home()` | `get_market_decision`, `get_capital_allocation`, `get_portfolio_health`, `build_ai_summary`, `get_todays_plan`, `get_risk_warnings`, etc. | No (aside from `holdings_deployed` aggregation — flagged above) |

---

## Priority Order for Fixes

| Priority | File | Change |
|---|---|---|
| 1 | `decision_engine.py` | Import `CAPITAL`, `MAX_POSITIONS`, `RISK_PER_TRADE_PCT` from config; derive `BASE_RISK` |
| 2 | `plan_engine.py` | Derive `_MAX_RISK` from config instead of hardcoding `3000` |
| 3 | `dashboard.py:630` | Remove fallback cash calculation or replace `300_000` with `config.CAPITAL` |
| 4 | `dashboard.py:1327-1334` | Remove duplicate near-stop/near-T1 logic; use eod_report fields |
| 5 | `dashboard.py:1383` | Replace `300_000` with `config.CAPITAL` in MTM % formula |
| 6 | `dashboard.py:653` | Replace `5` with `config.MAX_POSITIONS` in KPI bar |
| 7 | `dashboard.py` | Extract shared `_get_holdings_deployed()` helper used by both loaders |
| 8 | `config.py` + `dashboard.py:803` | Add risk alert thresholds to config; import in dashboard |
| 9 | `config.py` + `dashboard.py:1048` | Optionally add score band constants to config |
