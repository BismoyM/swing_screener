# Multibagger Radar — Implementation Report

**Branch**: `feature/multibagger-radar`  
**Date**: 2026-08-14  
**Status**: COMPLETE — DO NOT MERGE  
**All Tests**: 378 passed, 0 failed (47 new + 331 pre-existing)

---

## What Was Built

A research-only layer inside the NSE Swing Screener Streamlit dashboard that identifies companies undergoing meaningful business transformations before full earnings impact is reflected in price.

**RESEARCH ONLY — NOT A BUY RECOMMENDATION**  
**NOT connected to paper trading. NOT connected to any broker. Does NOT generate buy signals.**

---

## Files Created

### `research/` — Core scoring engine

| File | Purpose |
|---|---|
| `research/__init__.py` | Package init (empty) |
| `research/radar_types.py` | Dataclasses: `TransformationSignal`, `FinancialTrend`, `CompanyRadarProfile`; type lists |
| `research/transformation_engine.py` | Detects financial transformations (DERIVED) and sector themes (SECTOR_CLASSIFIED); 9 types always UNAVAILABLE |
| `research/earnings_engine.py` | `score_earnings_inflection()` (0–100); `score_balance_sheet()` risk scoring |
| `research/valuation_engine.py` | `score_valuation()` sector-aware; `score_size_runway_proxy()` SIZE/THEME RUNWAY PROXY; `score_market_attention()` |
| `research/radar_scorer.py` | `finalize_profile()` orchestrator; composite formula; `compute_data_completeness()` |

### `services/` — Data orchestration

| File | Purpose |
|---|---|
| `services/__init__.py` | Package init (empty) |
| `services/multibagger_service.py` | `build_company_profile()` — fetches all data sources read-only; `get_radar_candidates()` — parallel scan |

### Streamlit + Dashboard

| File | Change |
|---|---|
| `tab_multibagger_radar.py` | Full Streamlit tab: Radar Table / Company Deep Dive / Themes / Case Studies sub-tabs |
| `dashboard.py` | 3-line addition only: `"Radar"` in `_TAB_LABELS`, `tab_radar` in unpack, `with tab_radar:` block |

### Supporting

| File | Purpose |
|---|---|
| `MULTIBAGGER_RADAR_AUDIT.md` | Phase 0 data source audit |
| `MULTIBAGGER_RADAR_BRANCH_BASELINE.md` | Branch creation baseline (331 tests at start) |
| `tests/test_multibagger_radar.py` | 33 unit tests for research/ and services/ modules |
| `tests/test_multibagger_radar_ui.py` | 14 UI tests for tab_multibagger_radar.py |

---

## Architecture

### Three Explicit Sections (WHAT IS CHANGING? / BUSINESS QUALITY / MARKET CONFIRMATION)

Every company deep dive renders three separate sections:

1. **WHAT IS CHANGING?** — Financial transformations detected from real data (DERIVED evidence quality), sector-theme signals (SECTOR_CLASSIFIED), and 9 types always explicitly shown as DATA_UNAVAILABLE
2. **BUSINESS QUALITY** — ROE, ROCE, D/E, FCF, EBITDA margin (quality context, not transformation signals)
3. **MARKET CONFIRMATION** — OUR score, RSI, ADX, vol ratio, VIVEK state — shown in `st.info("Context Only")` box; never feeds business transformation or earnings scores

### Six Pillar Scores (composite formula)

```
radar_score = round(
    score_business_transformation * 0.30  +   # DERIVED signals only
    score_earnings_inflection     * 0.20  +   # revenue/EBITDA/PAT acceleration
    score_runway_proxy            * 0.15  +   # SIZE/THEME RUNWAY PROXY
    score_valuation               * 0.10  +   # sector-aware; neutral (50) if data unavailable
    score_market_attention        * 0.15  +   # vol/RSI/ADX/price context
    max(0, 100 - score_risk)      * 0.10      # risk inverted
)
```

### Transformation Types

**FINANCIAL (7 types — DERIVED from yfinance data)**:
`REVENUE_ACCELERATION`, `EARNINGS_ACCELERATION`, `MARGIN_EXPANSION`, `OPERATING_LEVERAGE`, `TURNAROUND`, `DEBT_REDUCTION`, `ROCE_IMPROVEMENT`

**SECTOR THEME (9 types — SECTOR_CLASSIFIED from config.SECTOR_MAP)**:
`POWER_TRANSMISSION`, `RENEWABLE_ENERGY`, `DEFENCE_INDIGENISATION`, `GOVERNMENT_CAPEX_TAILWIND`, `SEMICONDUCTOR_EXPANSION`, `AI_INFRASTRUCTURE`, `DATA_CENTER_EXPANSION`, `NETWORK_INFRASTRUCTURE`, `TELECOM_CAPEX`

**ALWAYS DATA_UNAVAILABLE (9 types — never inferred from sector or price)**:
`ORDER_BOOK_EXPANSION`, `CAPACITY_EXPANSION`, `EXPORT_EXPANSION`, `NEW_PRODUCT`, `NEW_MARKET`, `CUSTOMER_EXPANSION`, `TECHNOLOGY_TRANSITION`, `VERTICAL_INTEGRATION`, `BUSINESS_MODEL_CHANGE`

### Evidence Quality Levels

| Level | Meaning |
|---|---|
| `REPORTED` | Direct yfinance field (revenue, net income) |
| `DERIVED` | Computed from reported data (margin %, growth rates) |
| `SECTOR_CLASSIFIED` | Inferred from config.SECTOR_MAP only |
| `UNAVAILABLE` | Data not available in yfinance; always explicitly shown |

### Radar Classifications

`EARLY_TRANSFORMATION` / `ACCELERATING` / `SCALING` / `WATCH` / `HIGH_RISK` / `INSUFFICIENT_DATA`

---

## Constraints Honoured

| Constraint | How enforced |
|---|---|
| RESEARCH ONLY label | `st.warning("RESEARCH ONLY — NOT A BUY RECOMMENDATION ...")` always at top-level render |
| No paper/broker connection | `test_no_broker_calls_in_source`, `test_no_trading_imports_in_research_modules` |
| VIVEK/OUR read-only | Only populate `score_market_attention`; tested via `test_vivek_state_read_only`, `test_our_score_read_only` |
| DO NOT MODIFY list | opportunity_finder.py, vivek_equity_tool.py, paper_engine.py, broker.py, phase5–10, MIN_SCORE, strategy params — all untouched |
| 9 types always UNAVAILABLE | Deterministic; tested for ORDER_BOOK, CAPACITY, EXPORT |
| Momentum-only stock ≠ transformation | `test_momentum_only_no_transformation`: OUR 80, RSI 72, vol 3x → `score_business_transformation == 0` |
| High-ROE alone ≠ transformation | `test_high_roe_alone_not_transformation`: ROE 28%, D/E 0.1 → 0 DERIVED signals |
| Multiple signals can coexist | `test_multiple_genuine_signals_coexist`: 3 simultaneous DERIVED signals |

---

## Test Coverage

```
tests/test_multibagger_radar.py      33 tests
tests/test_multibagger_radar_ui.py   14 tests
─────────────────────────────────────────────
New tests total                      47 tests
Pre-existing baseline                331 tests
─────────────────────────────────────────────
Grand total                          378 tests — ALL PASSED
```

Key test categories:
- Financial transformation detection (revenue, margin, leverage, turnaround)
- 9 unavailable types always DATA_UNAVAILABLE
- Market attention isolation (OUR/VIVEK/RSI never affect business score)
- Classification logic (EARLY_TRANSFORMATION, INSUFFICIENT_DATA, HIGH_RISK)
- Data completeness 50% and 100%
- Disclaimer always visible in st.warning()
- Cache TTL = 3600 (candidates) / 1800 (deep dive)
- No broker/trading imports in research/ or services/ modules

---

## Caching

| Loader | TTL | Purpose |
|---|---|---|
| `_load_radar_candidates()` | 3600s (1 hour) | Full 80-stock universe scan |
| `_load_company_profile(symbol)` | 1800s (30 min) | Single company deep dive |

---

## Known Data Limitations

- yfinance financial data has ~30-60 day lag from annual reports
- Coverage for NSE mid/small caps is ~60-70% (fundamentals) vs ~99% (OHLCV)
- No order book, capacity, export, or customer data — shown explicitly as UNAVAILABLE
- `pe == 0.0` from yfinance treated as missing (not literally zero P/E)
- INR raw values from yfinance divided by 1e7 for Crore display
- ROCE not in yfinance fundamentals for most NSE stocks; treated as data gap

---

## What Not To Do With This Branch

- **DO NOT MERGE** into main, master, or development
- **DO NOT REBASE** any base branch against this branch
- **DO NOT CHERRY-PICK** commits from this branch
- **DO NOT CONNECT** to paper trading, live broker, or any order placement
- **DO NOT use** the radar score as an automatic buy signal
