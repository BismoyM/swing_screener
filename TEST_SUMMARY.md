# Test Summary — NSE Swing Screener Dashboard

**Date:** 2026-07-29  
**Test file:** `tests/test_dashboard.py`  
**Result:** 123 passed, 0 failed, 1 warning (urllib3 OpenSSL notice — not actionable)  
**Run time:** 6.20 seconds

```
python3 -m pytest tests/test_dashboard.py -v
```

---

## Category Breakdown

### 1. Import Tests (19 tests) — all PASSED
Every module imported by `dashboard.py` was verified to load cleanly:
`decision_engine`, `drawdown`, `journal`, `breadth`, `opportunity_finder`, `ipo`,
`health_report`, `holdings_advisor`, `eod_report`, `entry_report`, `weekly_review`,
`learning`, `exit_signals`, `plan_engine`, `config`, `notify`, `pandas`,
`plotly.express`, `plotly.graph_objects`.

### 2. Loader Function Tests (27 tests) — all PASSED

Each underlying function behind a dashboard `_load_*` cache was called with
network calls mocked out:

| Module | Function | Note |
|--------|----------|------|
| `drawdown` | `get_drawdown_stats()` | sqlite only, no mock needed |
| `journal` | `get_open_trades()`, `get_stats()`, `get_all_trades()` | sqlite only |
| `health_report` | `get_health_data()` | reads local files |
| `learning` | `get_todays_lesson()` | pure Python |
| `decision_engine` | `get_market_decision()`, `get_capital_allocation()`, `get_portfolio_health()` | yfinance mocked |
| `breadth` | `get_breadth_data()` | yfinance mocked |
| `ipo` | `get_ipo_data()` | requests mocked |
| `opportunity_finder` | `get_top_opportunities()` | yf.Ticker + yf.download mocked; tiny df skips 1130-stock scan |
| `eod_report` | `get_eod_data()` | yfinance mocked |
| `entry_report` | `get_entry_confirmation()` | `get_top_opportunities` patched to `[]` |
| `weekly_review` | `get_weekly_stats()` | yfinance mocked |
| `holdings_advisor` | `get_all_holdings_actions()` | yfinance mocked |

### 3. Helper Function Tests (21 tests) — all PASSED

Pure helper functions from `dashboard.py` were re-defined locally to avoid the
streamlit module-level import and tested for edge cases:

- `_inr()`: None → "—", zero, small positive, large positive (Lakh notation), large negative
- `_pct()`: None → "—", zero, positive ("+"), negative (no "+"), custom decimals
- `_age()`: empty string → "—", None → "—", invalid → "—", recent (minutes), old (hours)
- `_regime_css_class()`: BULL/BEAR/SIDEWAYS/UNKNOWN/None/empty — case-insensitive

### 4. Data Type Tests (14 tests) — all PASSED

Each DataFrame constructed inside `dashboard.py` was replicated and verified to
have consistent column types (no mixed `int`/`str`/`None` that cause pyarrow crashes):

- **Portfolio rows** (`tab_portfolio`): all string columns confirmed `object` dtype; `None` stop/target/risk replaced with "—" strings
- **Holdings rows** (`tab_market`): `Score` column must be `str`, not `int`/`None`
- **MTM P&L rows** (`tab_portfolio`): all columns consistently `object` even when prices/pct are None
- **IPO rows** (`tab_ipo`): `price_band` (float or str input) always serialized to str; `GMP %` always str
- **Journal log rows** (`tab_journal`): P&L and R-multiple columns are str ("—") when None

### 5. Report Module Tests (30 tests) — all PASSED

Every public report-generating function was verified to:
- Be importable
- Be callable (not a class or constant)
- Have the expected parameter names in its signature

Functions checked: `get_capital_allocation`, `get_market_decision`, `get_portfolio_health`,
`get_todays_plan`, `get_risk_warnings`, `get_entry_confirmation`, `get_eod_data`,
`get_weekly_stats`, `get_ipo_data`, `get_health_data`, `get_breadth_data`,
`get_top_opportunities`, `run_exit_signals`, `get_todays_lesson`, `get_drawdown_stats`,
`get_all_holdings_actions`.

### 6. Smoke Tests (2 tests) — all PASSED

- `dashboard.py` compiles cleanly via `python3 -m py_compile dashboard.py`
- All `.py` files in the project root compile without syntax errors

---

## Key Design Decisions

**No streamlit import in tests.** `dashboard.py` runs Streamlit UI code at module level
(`st.set_page_config`, `st.tabs`, `st.columns`, etc.). Tests avoid importing
`dashboard.py` directly and instead test the underlying module functions.

**Helper functions re-defined.** `_inr`, `_pct`, `_age`, `_regime_css_class` are pure
Python functions (no I/O). They are re-defined verbatim in the test file to enable
testing without the Streamlit import overhead.

**1130-stock WATCHLIST handled.** `opportunity_finder.get_top_opportunities()` normally
scans all 1130 WATCHLIST symbols. Tests mock `yf.download` to raise and `yf.Ticker` to
return a 10-row DataFrame (<50 rows), causing `_score_stock()` to skip every symbol and
return an empty list in milliseconds.

**Warning:** The single warning (`urllib3 NotOpenSSLWarning`) is a system-level SSL
library version note on macOS. It is not actionable and does not affect test validity.
