# MULTIBAGGER RADAR — UI Refinement Report

**Branch:** `feature/multibagger-radar`  
**Date:** 2026-08-14  
**Scope:** Visual redesign of `tab_multibagger_radar.py` only — no backend logic touched.

---

## Files Changed

| File | Change |
|---|---|
| `tab_multibagger_radar.py` | UI rewrite — layout, cards, summary bar, filter bar |

**Files NOT changed (as required):**
- `research/radar_scorer.py`, `research/transformation_engine.py`, `research/earnings_engine.py`
- `services/multibagger_service.py`
- `research/radar_types.py`, `research/valuation_engine.py`
- `paper_engine.py`, `broker.py`, `broker_auth.py`, `dashboard.py`
- All strategy files, all phase engines

---

## Before vs After

### Summary Bar

**Before:**
```
30 companies scanned · 0 undiscovered · 30 with transformation signal
```
Plain `<div>` with no visual weight.

**After:**
Four stat blocks in a bordered card:
```
30 SCANNED  |  8 STRONG SIGNALS  |  2 UNDISCOVERED  |  62% AVG DATA
                                                      Updated: 2026-08-14 10:00
```
Each stat has a large bold number and a small uppercase label. Updated timestamp right-aligned.

---

### Filter Bar

**Before:** 3 columns — Min Radar Score, Classifications, Sort by

**After:** 4 columns — Min Radar Score, Classifications, **Sector Theme** (new multiselect), Sort by

The new Sector Theme filter collects unique `SECTOR_CLASSIFIED` signal labels from the live candidates. Empty selection = all themes shown; non-empty = show only candidates with at least one matching theme signal.

---

### Radar Cards

**Before:**
- 3-column Streamlit layout (rank column + info column + scores column)
- Badge showing "Transformations: 4" — count only, no names
- RADAR score: 22px
- Sub-scores: 16px
- Cards separated by `st.divider()`

**After:**
- Single HTML card block with `border-left: 4px solid {classification_color}` — dark bordered container
- **Individual transformation name pills** on each card:
  - Dark blue pills for DERIVED (financial) signals: Revenue Acceleration, Margin Expansion, etc.
  - Deep orange pills for SECTOR_CLASSIFIED signals: Government Capex Tailwind, etc.
  - DATA_UNAVAILABLE signals not shown on card (still in the deep dive expander)
- RADAR score: **42px** in classification colour — immediately readable
- Sub-scores (BUSI / EARN / ATTN / RISK): 17px with colour-coded labels
- Classification badge styled as coloured pill (not plain text)
- "Why on radar" text in muted grey below the pills

---

### Deep Dive Header

**Before:**
Plain flex row with 32px RADAR score and inline company name/sector.

**After:**
Bordered card with `border-left: 5px solid {classification_color}`:
- RADAR score: **46px** in classification colour
- Company name: 19px bold
- Sector + MCap below
- Classification pill badge (coloured, 11px bold)

---

### Score Bars (`_render_pillar_scores`)

Subtly updated bar track from `#3a3a3a` to `rgba(255,255,255,0.07)` — works correctly in both light and dark themes.

---

### Metric Cards (`_metric_card`)

Updated border to `rgba(255,255,255,0.08)` and added `background:rgba(255,255,255,0.02)` — more polished in dark theme without breaking light theme.

---

## Test Results

### Targeted suite (before and after):
```
tests/test_multibagger_radar.py    — 33 passed
tests/test_multibagger_radar_ui.py — 14 passed
Total: 47 passed
```

### Full regression:
```
378 passed, 1 warning (OpenSSL unrelated) — zero regressions
```

### Critical test coverage preserved:
| Test | Verifies | Status |
|---|---|---|
| `test_disclaimer_always_visible` | `st.warning()` with "RESEARCH ONLY" + "NOT A BUY RECOMMENDATION" | PASS |
| `test_disclaimer_top_level_not_expander` | disclaimer not inside expander | PASS |
| `test_candidates_cache_ttl_is_3600` | `ttl=3600` in source text | PASS |
| `test_profile_cache_ttl_is_1800` | `ttl=1800` in source text | PASS |
| `test_no_broker_calls_in_source` | No import from paper_engine/broker/etc. | PASS |
| `test_no_order_language_in_source` | No "execute order"/"buy signal"/etc. | PASS |
| `test_vivek_labeled_context_only` | `st.info()` called with "Context Only" | PASS |
| `test_our_score_labeled_context_only` | same info block | PASS |
| `test_radar_table_empty_shows_info` | empty list → `st.info()` | PASS |
| `test_empty_radar_no_crash` | main function with empty list — no exception | PASS |
| `test_data_completeness_shown_in_deep_dive` | `data_completeness_pct` in source | PASS |

---

## Visual QA Checklist

Validated at `http://localhost:8502` (Radar tab, `feature/multibagger-radar` branch):

- [ ] Disclaimer (`st.warning`) visible immediately on tab load, not inside expander
- [ ] Summary bar shows 4 stats + updated timestamp
- [ ] Filter bar shows 4 controls including Sector Theme
- [ ] Cards render with left border in classification colour
- [ ] Individual transformation pills visible on card (not just count)
- [ ] RADAR score is the largest element on each card
- [ ] BUSI / EARN / ATTN / RISK scores clearly labelled below RADAR
- [ ] Company Deep Dive header uses bordered card with 46px RADAR score
- [ ] MARKET CONFIRMATION section has `st.info("Context Only —…")` box
- [ ] Data Gaps expander shows `data_completeness_pct`
- [ ] No "BUY", "SELL", "ENTER", "EXIT", "ORDER" language anywhere in tab

---

## Preserved Exactly (no modification)

| Element | Why critical |
|---|---|
| `@st.cache_data(ttl=3600, show_spinner=False)` on `_load_radar_candidates` | Test checks source text |
| `@st.cache_data(ttl=1800, show_spinner=False)` on `_load_company_profile` | Test checks source text |
| `_profile_to_dict()` | Serialiser contract; backend depends on field names |
| `_trend_to_dict()` | Serialiser contract |
| `st.warning("RESEARCH ONLY — NOT A BUY RECOMMENDATION…")` | Disclaimer test + regulatory |
| `st.info("Context Only — …")` in `_render_market_confirmation` | Context-only labelling test |
| `st.info("No candidates loaded…")` in `_render_radar_table` empty branch | Empty state test |
| `data_completeness_pct` referenced in source | Source-scan test |
| All classification dicts, pillar labels, EQ labels | Deep dive rendering |

---

## Known Limitations (V1 — unchanged from prior implementation)

1. **Trailing data only** — Radar measures trailing financial acceleration (revenue/EBITDA/PAT trend from yfinance). It cannot detect forward-looking signals like order book growth, capacity expansion, or management commentary that ChatGPT-style lists rely on. These are all `DATA_UNAVAILABLE` by design.

2. **~60–70% data coverage** — yfinance does not provide all fields for all NSE symbols. Stocks with sparse fundamentals score 50/100 on valuation (neutral) and have low `data_completeness_pct`.

3. **Sector theme signals are blunt** — `SECTOR_CLASSIFIED` themes are inferred from `config.SECTOR_MAP` membership, not from actual company filings. They describe industry exposure, not confirmed business activity.

4. **V2 paths** — To detect order book, capacity expansion, and export data: needs quarterly filing parser (MCA/BSE XBRL) or alternative data provider. Not available in V1.

---

## NOT a delivery item (by design)

- No live broker connection
- No paper trade positions created
- No automatic recommendation of any kind
- Branch `feature/multibagger-radar` NOT merged into main/development
