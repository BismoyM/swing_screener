# Multibagger Radar — Data Source Audit (Phase 0)

Conducted: 2026-08-14  
Branch: feature/multibagger-radar  
Auditor: Automated (Claude Code)

---

## Summary

The Multibagger Radar implementation pass uses **only existing data sources**.
No new APIs are introduced. Below is every field, its source, freshness, coverage,
reliability, and what falls back to DATA_UNAVAILABLE.

---

## Data Source Inventory

### 1. Fundamental Data — `fetch.get_fundamentals(symbol)`

Module: `fetch.py:124`  
Source: `yfinance` → `yf.Ticker(f"{symbol}.NS").info`  
Freshness: TTM (trailing twelve months), updated at each earnings release  
Coverage: ~70–80% of NSE universe (large/mid caps better than small caps)  
Reliability: Medium — yfinance data quality varies by stock; NSE-listed stocks without F&O may have gaps

| Field | Key in dict | Evidence quality | Notes |
|---|---|---|---|
| ROE | `roe` | REPORTED | `returnOnEquity * 100`; None if missing |
| ROCE | `roce` | DERIVED | Computed: EBIT / (TotalAssets − CurrentLiab) × 100 |
| Debt / Equity | `debt_to_equity` | REPORTED | Raw ratio; None if missing |
| EPS growth % | `eps_growth` | REPORTED | `earningsGrowth * 100` (YoY TTM) |
| Revenue growth % | `revenue_growth` | REPORTED | `revenueGrowth * 100` (YoY TTM) |
| PE (trailing) | `pe` | REPORTED | `trailingPE`; 0.0 if missing (not None) |
| Market cap (₹) | `market_cap` | REPORTED | In absolute ₹; must convert to Crores |
| Sector | `sector` | REPORTED | yfinance sector string (not same as config.SECTOR_MAP keys) |
| Industry | `industry` | REPORTED | yfinance industry string |
| Name | `name` | REPORTED | `longName` |
| Promoter holding | `promoter_holding` | ESTIMATED | `heldPercentInsiders` — UNRELIABLE for NSE stocks |

**Not available in get_fundamentals:**
- Quarterly revenue / EBITDA / PAT (only TTM point-in-time)
- Cash flow from operations
- Capex
- Order book
- Capacity utilization
- Export data

---

### 2. Multi-Year Financial Trends — `yfinance` direct access

Module: Used directly in `services/multibagger_service.py`  
Source: `yf.Ticker(f"{symbol}.NS").financials` (Income Statement — annual)  
Source: `yf.Ticker(f"{symbol}.NS").balance_sheet` (Balance Sheet — annual)  
Source: `yf.Ticker(f"{symbol}.NS").cashflow` (Cash Flow — annual)  
Freshness: Annual, updated after full-year results (typically 3–6 months lag for Indian companies)  
Coverage: ~60–70% NSE universe; many small/micro caps absent  
Reliability: Low-to-medium — columns missing for ~30% of stocks; values in native currency (INR)

| Field | yfinance attribute | Evidence quality | Derivation |
|---|---|---|---|
| Annual Revenue | `financials.loc['Total Revenue']` | REPORTED | Direct |
| Annual EBIT (Operating Income) | `financials.loc['Operating Income']` | REPORTED | Direct |
| Annual Net Income (PAT) | `financials.loc['Net Income']` | REPORTED | Direct |
| EBITDA margin (derived) | Operating Income / Total Revenue | DERIVED | Computed per year |
| Revenue growth YoY | Year-over-year delta | DERIVED | Computed from 2–3 year trend |
| EBITDA growth YoY | Year-over-year delta | DERIVED | Computed |
| PAT growth YoY | Year-over-year delta | DERIVED | Computed |
| Total Assets | `balance_sheet.loc['Total Assets']` | REPORTED | For ROCE |
| Total Debt | `balance_sheet.loc['Total Debt']` | REPORTED | For D/E trend |
| Operating Cash Flow | `cashflow.loc['Operating Cash Flow']` | REPORTED | For FCF |
| Capex | `cashflow.loc['Capital Expenditure']` | REPORTED | For FCF; negative in yfinance |
| Free Cash Flow | Operating CF + Capex (capex is negative) | DERIVED | Computed |

**Label variants in yfinance (handled with try/fallback):**
- `'Operating Income'` vs `'EBIT'` vs `'Normalized EBITDA'`
- `'Total Current Liabilities'` vs `'Current Liabilities'`

---

### 3. OHLCV (Price + Volume) — `market_data.get_candles`

Module: `market_data.py:530`  
Source: Angel One SmartAPI → yfinance fallback  
Freshness: Daily (live during market hours); T+0 close available  
Coverage: ~99% NSE universe  
Reliability: High

| Field | Derivation | Evidence quality |
|---|---|---|
| Close price | Direct | REPORTED |
| Volume | Direct | REPORTED |
| Price vs EMA200 (%) | Derived from 400-day candles | DERIVED |
| 1M return (%) | (price / close[-21] − 1) × 100 | DERIVED |
| 3M return (%) | (price / close[-63] − 1) × 100 | DERIVED |

---

### 4. Technical Indicators — `opportunity_finder.score_single(df)`

Module: `opportunity_finder.py:577`  
Returns: `(score, ind, levels, setup_type)` or `None`  
Freshness: Computed from latest OHLCV; daily  
Coverage: ~99% NSE (min 50 bars required)  
Reliability: High  
**READ-ONLY: must not modify this function**

| Field | Dict key in `ind` | Evidence quality |
|---|---|---|
| OUR technical score | `score` (return[0]) | DERIVED |
| RSI | `ind['rsi']` | DERIVED |
| ADX | `ind['adx']` | DERIVED |
| Volume ratio (3d/avg) | `ind['vol_ratio']` | DERIVED |
| 1M return % | `ind['ret_1m']` | DERIVED |
| EMA200 | `ind['ema200']` | DERIVED |
| EMA21 | `ind['ema21']` | DERIVED |
| ATR | `ind['atr']` | DERIVED |
| Setup type | `setup_type` (return[3]) | DERIVED |

---

### 5. VIVEK Signal — `vivek_equity_tool.get_vivek_state(df)`

Module: `strategy/vivek_equity_tool.py:334`  
Returns: dict with signal, trend, golden_cross, ema10/20/sma40  
Freshness: Daily (computed from OHLCV)  
Coverage: ~99% NSE (min 40 bars required)  
Reliability: High  
**READ-ONLY: must not modify this function**

| Field | Dict key | Evidence quality |
|---|---|---|
| Signal | `signal` ("BUY"/"HOLD"/"SELL") | DERIVED |
| Trend | `trend` | DERIVED |
| Golden Cross | `golden_cross` | DERIVED |
| Death Cross | `death_cross` | DERIVED |
| EMA alignment | `ema_alignment` | DERIVED |

---

### 6. Sector Classification — `config.SECTOR_MAP`

Module: `config.py:80`  
Source: Static dict maintained in config.py  
Freshness: Static (updated manually)  
Coverage: All WATCHLIST symbols  
Reliability: High (manually maintained)

Sectors relevant to theme classification:
- `'Defence'` → DEFENCE_INDIGENISATION, GOVERNMENT_CAPEX_TAILWIND
- `'Power-Renewables'` → RENEWABLE_ENERGY, POWER_TRANSMISSION
- `'Cables-Wires'` → POWER_TRANSMISSION, GOVERNMENT_CAPEX_TAILWIND
- `'Capital-Goods'` → GOVERNMENT_CAPEX_TAILWIND
- `'Railways'` → GOVERNMENT_CAPEX_TAILWIND
- `'Semiconductor'` → SEMICONDUCTOR_EXPANSION
- `'IT'` → AI_INFRASTRUCTURE
- `'Telecom'`, `'Telecom-Infra'` → TELECOM_CAPEX, NETWORK_INFRASTRUCTURE

Note: sector classification is labeled `SECTOR_CLASSIFIED` (not REPORTED or DERIVED)
to distinguish it from financial measurement.

---

## UNAVAILABLE Fields

These fields are **NOT available** in the existing codebase for most NSE stocks.
They are always shown as `DATA_UNAVAILABLE` in the radar — never inferred from sector
or price.

| Field | Why unavailable | Transformation type affected |
|---|---|---|
| Order book | Requires DRHP / quarterly investor presentation | ORDER_BOOK_EXPANSION |
| Capacity utilization | Requires annual report / management commentary | CAPACITY_EXPANSION |
| Export revenue breakdown | Not in yfinance; requires company filings | EXPORT_EXPANSION |
| New product pipeline | Requires management call / press release | NEW_PRODUCT |
| New market entry | Requires company filings | NEW_MARKET |
| Customer concentration / new customers | Requires filings | CUSTOMER_EXPANSION |
| Technology stack changes | Requires company filings | TECHNOLOGY_TRANSITION |
| Vertical integration moves | Requires company filings | VERTICAL_INTEGRATION |
| Business model changes | Requires company filings | BUSINESS_MODEL_CHANGE |
| Promoter pledge | yfinance `heldPercentInsiders` is unreliable for NSE | Risk signal |
| Analyst estimate revisions | Not available | Valuation refinement |

---

## What Is Derivable Reliably

| Metric | Method | Reliability |
|---|---|---|
| Revenue acceleration (TTM) | `revenue_growth` from `get_fundamentals` | Medium |
| Revenue trend (multi-year) | `yf.Ticker.financials['Total Revenue']` YoY | Low-Medium |
| EBITDA trend (multi-year) | `financials['Operating Income']` YoY | Low-Medium |
| PAT trend (multi-year) | `financials['Net Income']` YoY | Low-Medium |
| EBITDA margin trend | Operating Income / Total Revenue per year | Low-Medium |
| Operating leverage | EBITDA growing faster than revenue | Low-Medium |
| Turnaround detection | PAT negative → positive | Low-Medium |
| Debt reduction | D/E ratio improved YoY | Low-Medium |
| FCF | Operating CF + Capex (yfinance cashflow) | Low-Medium |
| ROCE (current) | Computed in `_compute_roce()` | Medium |
| Market attention (technical) | vol_ratio, RSI, ADX, ret_1m, price_vs_200d | High |
| VIVEK signal | `get_vivek_state()` | High |
| OUR score | `score_single()` | High |
| Market cap (Crores) | `info['marketCap'] / 1e7` | Medium |

---

## Design Decisions Based on This Audit

1. **Sector-theme signals** use `SECTOR_CLASSIFIED` evidence quality — not REPORTED or DERIVED.
   They describe industry positioning, not measured financial outcomes.

2. **Multi-year trend extraction** attempts 3 years of yfinance financials but degrades
   gracefully when only 1–2 years are available.

3. **`DATA_UNAVAILABLE` for 9 transformation types**: ORDER_BOOK_EXPANSION,
   CAPACITY_EXPANSION, EXPORT_EXPANSION, NEW_PRODUCT, NEW_MARKET, CUSTOMER_EXPANSION,
   TECHNOLOGY_TRANSITION, VERTICAL_INTEGRATION, BUSINESS_MODEL_CHANGE.

4. **data_completeness_pct**: Computed from 10 key fields (revenue_growth_pct,
   eps_growth_pct, roe_pct, roce_pct, debt_to_equity, pe_trailing, revenue_trend,
   ebitda_trend, pat_trend, fcf_cr). Each non-None field = 10 pts.

5. **No new API calls**: This implementation does not add any new data sources.
   Phase 2+ could add BSE bulk deal data, NSE shareholding patterns, etc.

6. **`SIZE/THEME RUNWAY PROXY`** (not "Future Runway") — named to make clear this
   is a proxy based on market cap category + sector theme, NOT actual order book coverage
   or capacity pipeline data.
