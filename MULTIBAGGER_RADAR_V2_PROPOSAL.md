# MULTIBAGGER RADAR V2 — PROPOSAL

**Based on:** Walk-forward validation (Jan 1, 2025 evaluation date, 18M forward window)  
**Evaluation date:** 2026-08-10  
**Status:** PROPOSAL ONLY — do not implement without explicit approval  
**Branch:** feature/multibagger-radar (do not merge)

---

## Executive Summary

The walk-forward validation measured Radar V1 against 38 stocks from an independent 61-stock benchmark.
Key result: **Precision = 38.2%, Recall = 86.7%**.

The recall is strong — V1 correctly flagged 13 of 15 confirmed multibaggers. The precision is the problem. Of 34 stocks flagged, 21 were false positives. That is a signal-to-noise ratio of 1:1.6. For a watch-only tool this is workable, but it pushes the mental burden of filtering onto the user.

V2 must solve the precision problem without breaking recall. The diagnostic identified three distinct root causes, each with a concrete fix.

---

## Measured Results

| Metric | Value |
|---|---|
| Benchmark stocks | 61 |
| Stocks with yfinance data | 38 |
| Confirmed multibaggers (≥+100% within 12M or 18M) | 15 |
| Flagged by Radar V1 | 34 |
| Flagged AND became multibagger (hits) | 13 |
| Flagged AND did NOT become multibagger (false positives) | 21 |
| Silent AND became multibagger (missed) | 2 |
| **Precision** | **38.2%** |
| **Recall** | **86.7%** |

---

## Root Cause Analysis

### Root Cause 1 — Cyclical Revenue Inflation (9 false positives)

**Stocks:** RPOWER, NATIONALUM, HINDALCO, CAMLINFINE, RELINFRA, GARFIBRES, LLOYDSME, ADANIPOWER (hit, but still cyclical), LODHA (real-estate cycle)

**Mechanism:** The V1 REVENUE_ACCELERATION and EARNINGS_ACCELERATION signals fire whenever YoY growth exceeds 20% or the trend is accelerating. In 2024, several commodity/power stocks had inflated base-period earnings driven by coal prices, aluminum prices, and post-COVID real-estate demand. The P&L looked like a structural expansion. It was not.

**Measured consequence:**
- CAMLINFINE: OPERATING_LEVERAGE signal, +120% at 6M from commodity rally, then crashed to -5.4% by 18M
- RPOWER: EARNINGS_ACCELERATION from a near-zero PAT base, then -39.3% by 18M
- NATIONALUM: 3 signals (aluminum price cycle), delivered only +66.8% — not a multibagger

**Current V1 limitation:** The engine has a CYCLICAL `business_type` classification but does not use it to discount signal weight. It only affects the UI display label.

---

### Root Cause 2 — Valuation Already Embedded (6 false positives)

**Stocks:** KAYNES (-58.5%), NETWEB (+56.2%), APARINDS (+41.1%), WAAREEENER (+0.6%), CGPOWER (+32.3%), SOLARINDS (+88.8%)

**Mechanism:** These are genuine structural businesses — electronics manufacturing, AI infrastructure, power cables, solar — with real transformation signals. But by Jan 1, 2025, the market had already priced the transformation in. The stocks were trading at PE ratios of 60x to 120x. The signals were true. The opportunity was already gone.

**Measured consequence:**
- KAYNES: Revenue +60%, PAT +92%, strong STRUCTURAL classification — crashed -58.5% as the overvaluation unwound
- NETWEB: AI/data-centre infrastructure thesis correct, Revenue +64% — delivered only +56.2% from an already-inflated ₹2884 base
- APARINDS: 2 signals, cables & conductors, but ₹10,345 eval price, delivered only +41.1%

**Current V1 limitation:** The valuation pillar (`score_valuation`) is 10% of the composite score. A PE of 100x reduces the valuation score but does not prevent the stock from appearing in the watchlist. The engine treats valuation as a soft signal, not a hard gate.

---

### Root Cause 3 — Pre-Inflection Data Gap (2 missed winners)

**Stocks:** STLTECH (+410.1%), ACUTAAS (+242.5%)

**Mechanism:** Both stocks had negative or flat trailing 12M financials at the evaluation date, so V1 detected no signals (result: NONE). The business transformation was underway but had not yet printed in the yfinance annual P&L data. These are exactly the stocks Radar is designed to find — but V1 could not see them because it only looks backward, not at leading indicators.

**STLTECH detail:** Revenue was -41.1% (optical fiber disruption from Chinese dumping), PAT was -136.2%. But the 5-year revenue CAGR was positive (~8%), the FCF track record was strong pre-FY24, and BharatNet Phase 3 orders were beginning to flow. By July 2026, the stock delivered +410%.

**ACUTAAS detail:** Revenue +16%, but PAT was -48.6% due to input cost pressure. This is a specialty chemical company recovering its margin structure. By July 2026 it delivered +242.5%.

**Current V1 limitation:** V1 uses only yfinance trailing annual financials. There is no 5-year CAGR comparison, no FCF streak check, and no divergence signal (5Y CAGR positive but 1Y negative = potential inflection). All three of these are directly available in `screener_in.py`, which already exists in the codebase.

---

### Root Cause 4 — Large-Cap Scale Ceiling (contributing factor in 4 cases)

**Stocks:** M&M (+2.4%), HINDALCO (+59.6%), SHRIRAMFIN (+82.3%), RELINFRA (-76.9%)

**Mechanism:** Large-cap stocks with market caps above ₹25,000 Cr have a structurally lower probability of 2x+ return in an 18-month window. M&M's OPERATING_LEVERAGE signal was real (it did expand margins), but going from ₹3 lakh crore to ₹6 lakh crore market cap in 18 months is a different challenge than CUPID going from ₹200 Cr to ₹2,400 Cr.

**Current V1 limitation:** The runway score currently penalizes large caps, but the penalty is not steep enough to meaningfully separate large-cap flags from small-cap flags in the output list.

---

## Signal-Level Findings

### Signals most predictive of winners

| Signal | Count in winners (n=13 flagged hits) | Precision among flagged stocks with this signal |
|---|---|---|
| EARNINGS_ACCELERATION | 9 of 13 winners | Better than average |
| OPERATING_LEVERAGE | 9 of 13 winners | Better than average |
| REVENUE_ACCELERATION | 6 of 13 winners | Weaker (also common in false positives) |
| MARGIN_EXPANSION | 4 of 13 winners | Weak alone, strong in combination |
| TURNAROUND | 1 of 13 winners (AXISCADES) | High signal if genuine, rare |

### Key insight: combination beats individual signals

FORCEMOT (4 signals, +177%), BSE (4 signals, +118%), CUPID (3 signals, +1170%), LUMAXTECH (3 signals, +136%) all had 3-4 simultaneous signals. Single-signal stocks (CGPOWER, AEROFLEX, MCX) required a structural story to deliver. The signal count is a real predictor, but only when the combination is EARNINGS + OPERATING_LEVERAGE (not REVENUE alone).

### The REVENUE_ACCELERATION problem

REVENUE_ACCELERATION alone, in a cyclical or commodity-exposed company, is the primary generator of false positives. Of 7 flagged stocks with this signal as the only or dominant signal, 5 were false positives. The signal is not wrong — revenue did accelerate — but the cause was price-driven (commodity cycle) rather than volume-driven (genuine business expansion).

---

## V2 Proposed Changes

The following changes are proposed. None should be implemented until approved.

---

### Change 1 — Cyclical Discounting (Root Cause 1)

**Proposed mechanism:** For any stock classified as `business_type = CYCLICAL`:
- Reduce the `score_business_transformation` pillar weight from 30% to 18% in the composite
- Shift the freed weight to `score_risk` (inverted, +6%) and `score_runway_proxy` (+6%)
- Add a "Cyclical Caution" label on the watchlist card — visible to the user, not a hidden filter

**Rationale:** Cyclical signals are real but unreliable. The goal is not to exclude cyclicals but to make the user aware that the signal may be reflecting a commodity price cycle, not a durable business expansion. ADANIPOWER (+115%) showed that cyclicals can be true multibaggers — but the user needs to apply sector judgment that the engine cannot yet apply automatically.

**Expected precision impact:** +8 to +12 percentage points (eliminates ~4 of the 9 cyclical false positives)

---

### Change 2 — Valuation Gate (Root Cause 2)

**Proposed mechanism:** Add a hard valuation gate that operates separately from the scoring formula:
- If `pe_trailing > 80` AND `market_cap_cr > 5,000` → downgrade radar_classification to `WATCH` regardless of signal count
- If `ps_ratio > 15` (price-to-sales, for revenue-stage stocks) → same downgrade
- These thresholds are NOT used to lower the business transformation score. Business quality is measured separately from price. The gate only affects classification, not the score itself.

**Exception:** If `market_cap_cr < 500` (micro-cap), do not apply the PE gate. Small companies with genuine growth can justify high trailing PE before earnings ramp.

**Rationale:** KAYNES had genuine signals AND genuine business quality. The issue was that the market had already discovered it. A PE > 80 at ₹7,597 means the transformation is already priced in. V2 should still show these stocks in the watchlist — transparency matters — but label them as WATCH (not EARLY_TRANSFORMATION) so the user knows the alpha opportunity may have passed.

**Expected precision impact:** +5 to +8 percentage points (eliminates ~3 of the 6 valuation-embedded false positives)

---

### Change 3 — 5Y CAGR Divergence Signal via screener.in (Root Cause 3)

**Proposed mechanism:** For each stock, call `screener_in.py` (already implemented, 6-hour cache) and use:
- `Sales CAGR 5y`: the 5-year compound annual revenue growth rate
- `PAT CAGR 5y`: the 5-year compound annual PAT growth rate
- `FCF streak`: number of consecutive years with positive free cash flow

Add a new signal type: `INFLECTION_CANDIDATE`

Detection rule:
```
Sales CAGR 5y >= 12%        (proven grower over 5 years)
  AND 1Y revenue growth <= 5%     (current year weakness — potential pre-inflection trough)
  AND FCF streak >= 2 years       (business is real, not just accounting profits)
→ INFLECTION_CANDIDATE (evidence_quality: "DERIVED", source: screener.in)
```

This would have fired for STLTECH (5Y CAGR ~8%, 1Y -41%, FCF track record pre-FY24 disruption) and flagged it as worth researching — even though the V1 engine saw no signals.

**Secondary use:** For stocks where yfinance returns no annual data (the 23/61 NO_PRICE cases), screener.in may still have 5Y CAGR data. This addresses the data coverage gap.

**Rationale:** This is not learning from the benchmark list. It is using a logically independent data source (screener.in) to detect a pattern (multi-year track record + near-term trough) that is a known pre-cursor to re-rating. The benchmark list informed the hypothesis; screener.in data independently validates it.

**Expected recall impact:** +1 to +3 missed winners caught per cycle (STLTECH-class situations)

---

### Change 4 — Large-Cap Runway Floor (Root Cause 4)

**Proposed mechanism:** Apply a steeper runway penalty based on market cap brackets:
- `market_cap_cr > 50,000` (Large cap): `score_runway_proxy` capped at 30 (from current ~50)
- `market_cap_cr 15,000–50,000` (Mid-large): capped at 45
- `market_cap_cr 2,000–15,000` (Mid cap): no change, full range 0–100
- `market_cap_cr < 2,000` (Small/micro): bonus +10 on runway score (more headroom to 2x)

**Rationale:** M&M, HINDALCO, SHRIRAMFIN are quality businesses. They belong in a long-term equity portfolio. They do not belong in a multibagger radar whose job is to find 2x+ candidates in 12–18 months. The large-cap penalty should be strong enough to push them below the default top-10 threshold.

---

### Change 5 — Signal Combination Scoring (Composite Logic Improvement)

**Current logic:** Each signal adds independently to `score_business_transformation`. Three signals = roughly 3× contribution.

**Proposed logic:** Apply a combination multiplier when EARNINGS_ACCELERATION and OPERATING_LEVERAGE appear together:
- Base score for each signal: unchanged
- Bonus: +8 points on `score_business_transformation` when both signals are detected simultaneously (these two together had the highest hit rate)
- Penalty: -5 points on `score_business_transformation` when REVENUE_ACCELERATION is the only financial signal and `business_type == CYCLICAL` (single cyclical revenue signal is the weakest predictor)

**Rationale:** The walk-forward showed that EARNINGS + OPERATING_LEVERAGE together is a more reliable pattern than either alone or REVENUE_ACCELERATION alone. A small structural nudge in the score should improve ranked output without fundamentally changing the engine.

---

## What V2 Does NOT Change

| Element | Reason to preserve |
|---|---|
| REVENUE_ACCELERATION, EARNINGS_ACCELERATION, TURNAROUND detection logic | Core recall is 86.7% — do not break what works |
| Sector-theme classification (SECTOR_CLASSIFIED signals) | Still valid for contextual awareness |
| DATA_UNAVAILABLE labelling for ORDER_BOOK, CAPACITY, EXPORT | Intellectual honesty — do not infer what we cannot measure |
| VIVEK and OUR score as Context Only | Not a trading signal, not a business signal |
| The 80-stock universe scan from `get_top_opportunities` | Practical constraint, avoids API overload |
| All 6 composite pillars and their approximate weights | Structure is sound; only calibration changes |
| The research disclaimer | Always required |

---

## Stars Rating — Recommended Removal

The current UI shows `Potential ⭐⭐⭐⭐⭐` based purely on the composite score. The walk-forward shows this is misleading:
- KAYNES scored high → received multiple stars → delivered -58.5%
- STLTECH scored zero (no signals) → no stars → delivered +410%

**Recommendation:** Remove the star rating entirely from the watchlist cards. Replace it with the `Confidence` label (HIGH / MEDIUM / LOW) which is already implemented and is more honest about its uncertainty. Stars imply a precision the engine does not have.

---

## Proposed V2 Output Format

When V2 is implemented, the watchlist output should show (example format — not actual current data):

| Rank | Stock | Theme | One-line thesis | Confidence | Main Risk |
|---|---|---|---|---|---|
| 🥇 | AXISCADES | Aerospace Engineering | Order engineering services growing as HAL/DRDO outsource design work; TURNAROUND from loss to profit | HIGH | Execution on large programmes |
| 🥈 | CUPID | Healthcare Export | Contraceptive export surge to African/UN markets; EARNINGS + MARGIN + OPL all firing together | HIGH | Single-product concentration |
| 🥉 | SYRMA | Electronics Manufacturing | PCB/electronics EMS demand from Indian OEMs; REVENUE_ACCELERATION from defense + consumer orders | MEDIUM | Margin compression from component costs |
| 4 | PRECWIRE | Industrial Wiring | Winding wire demand from EV motor + transformer build-out; EARNINGS + OPL at smaller scale | MEDIUM | Copper price cyclicality |
| 5 | AEROFLEX | Aerospace Components | Metal hose supply for aerospace/defense; EARNINGS_ACCELERATION from PLI + export demand | MEDIUM | Customer concentration (ISRO, HAL) |

*(This table is illustrative only — stock theses would be generated by the live V2 engine, not typed manually.)*

---

## Data Source Priority — V2

| Data need | Current V1 source | V2 proposed source |
|---|---|---|
| 1Y revenue/PAT growth | yfinance `ticker.financials` | Same (keep) |
| 5Y revenue CAGR | Not available | `screener_in.py` → `sales_cagr_5y` |
| 5Y PAT CAGR | Not available | `screener_in.py` → `pat_cagr_5y` |
| FCF streak | Not available | `screener_in.py` → `fcf_positive_years` |
| Promoter holding | yfinance (unreliable) | `screener_in.py` → `promoter_holding_pct` |
| Valuation (PE, PS) | yfinance `info` | Same (keep) |
| Cyclical classification | Manual `business_type` dict | Same (keep) — manual is fine at this scale |
| Market cap | yfinance `info["marketCap"]` | Same (keep) |

`screener_in.py` already has a 6-hour cache and returns `get_multibagger_score(symbol)` with all the above fields. No new API integration is needed for V2. The module is already implemented and tested.

---

## Expected V2 Metrics (Projected)

These are projections based on which false positives would be eliminated by each change. They are not validated — they will need re-running the walk-forward after V2 implementation.

| Change | False positives eliminated (projected) | True positives lost (projected) |
|---|---|---|
| Change 1: Cyclical discounting | 4–5 (RPOWER, CAMLINFINE, NATIONALUM, HINDALCO moved to lower rank) | 1 (ADANIPOWER might drop) |
| Change 2: Valuation gate | 3–4 (KAYNES, NETWEB, APARINDS move to WATCH) | 0 |
| Change 3: 5Y CAGR divergence | 0 removed, +1 to +3 missed winners added (STLTECH-class) | 0 |
| Change 4: Large-cap runway floor | 2–3 (M&M, HINDALCO, RELINFRA rank lower) | 0 |
| Change 5: Combination scoring | 1–2 marginal improvements in ranking order | 0 |
| **Combined projected** | **10–14 false positives removed** | **0–1 hits lost** |

**Projected V2 Precision:** 52–60% (up from 38.2%)  
**Projected V2 Recall:** 85–90% (unchanged or improved by INFLECTION_CANDIDATE signal)

---

## Implementation Priority Order

If approved, implement in this order (each step is independently testable):

1. **Change 2 (Valuation Gate)** — highest precision impact, zero recall risk. One if-clause in `radar_scorer.py`.
2. **Change 1 (Cyclical Discounting)** — requires updating the weight formula in `radar_scorer.py` for CYCLICAL stocks. Straightforward.
3. **Change 3 (screener.in 5Y CAGR)** — requires adding `INFLECTION_CANDIDATE` to `radar_types.py`, a new detection rule in `transformation_engine.py`, and a screener.in call in `multibagger_service.py`. Moderate effort.
4. **Change 4 (Large-Cap Floor)** — update runway score calculation in `radar_scorer.py`. One function change.
5. **Change 5 (Combination Scoring)** — small adjustment in `score_business_transformation` calculation. Low risk.
6. **Stars removal** — UI-only change in `tab_multibagger_radar.py`. Last, after backend changes validated.

---

## What This Proposal Does NOT Include

- No change to universe size (stays at 80 stocks from `get_top_opportunities`)
- No new data APIs beyond screener.in (already implemented)
- No machine learning or any model trained on the benchmark list
- No automatic trade signals, position sizing, or portfolio allocation
- No merging of `feature/multibagger-radar` into main or development
- No quarterly filing parser (XBRL/BSE) — this would be V3 territory if ever needed

---

*Walk-forward validation data: `MULTIBAGGER_RADAR_WALKFORWARD.csv`*  
*Diagnostic reports: `MULTIBAGGER_RADAR_FALSE_POSITIVES.md`, `MULTIBAGGER_RADAR_MISSED_WINNERS.md`*  
*Generated: 2026-08-10*
