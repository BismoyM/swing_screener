# MULTIBAGGER RADAR — FALSE POSITIVES REPORT

*Evaluation date: 2025-01-01 | Report: 2026-08-14*

Stocks that Radar V1 **would have flagged** (≥1 financial signal) but did **not**
achieve ≥+100% forward return within 18 months.

---

## False Positive List

| # | Symbol | Company | Type | 12M | 18M | Signals | Why It's a FP |
|---|--------|---------|------|-----|-----|---------|---------------|
| 1 | RELINFRA | Reliance Infrastructure | MIXED | -48.5% | -76.9% | OPERATING_LEVERAGE, MARGIN_EXPANSION | Financial momentum without structural expansion |
| 2 | KAYNES | Kaynes Technology | STRUCTURAL | -48.1% | -58.5% | REVENUE_ACCELERATION, EARNINGS_ACCELERAT | High rev growth already priced in |
| 3 | RPOWER | Reliance Power | CYCLICAL | -22.4% | -39.3% | EARNINGS_ACCELERATION | Commodity price cycle, not structural |
| 4 | LODHA | Lodha Developers | MIXED | -21.1% | -27.1% | EARNINGS_ACCELERATION, OPERATING_LEVERAG | Financial momentum without structural expansion |
| 5 | VLSFINANCE | VLS Finance | UNKNOWN | -10.3% | -24.8% | REVENUE_ACCELERATION, EARNINGS_ACCELERAT | High rev growth already priced in |
| 6 | GARFIBRES | Garware Hi-Tech Films | MIXED | -24.1% | -20.6% | EARNINGS_ACCELERATION, OPERATING_LEVERAG | Financial momentum without structural expansion |
| 7 | CAMLINFINE | Camlin Fine Sciences | CYCLICAL | +5.4% | -5.4% | OPERATING_LEVERAGE | Commodity price cycle, not structural |
| 8 | WAAREEENER | Waaree Energies | STRUCTURAL | +3.3% | +0.6% | REVENUE_ACCELERATION, EARNINGS_ACCELERAT | High rev growth already priced in |
| 9 | M&M | Mahindra & Mahindra | MIXED | +23.0% | +2.4% | OPERATING_LEVERAGE | Financial momentum without structural expansion |
| 10 | IXIGO | Le Travenues Technology | STRUCTURAL | +34.3% | +19.3% | REVENUE_ACCELERATION, EARNINGS_ACCELERAT | Financial momentum without structural expansion |
| 11 | KIRLPNU | Kirloskar Oil Engines | MIXED | -32.1% | +31.2% | EARNINGS_ACCELERATION, OPERATING_LEVERAG | Financial momentum without structural expansion |
| 12 | CGPOWER | CG Power | STRUCTURAL | -13.7% | +32.3% | EARNINGS_ACCELERATION | Financial momentum without structural expansion |
| 13 | APARINDS | Apar Industries | STRUCTURAL | -19.5% | +41.1% | EARNINGS_ACCELERATION, OPERATING_LEVERAG | Financial momentum without structural expansion |
| 14 | LLOYDSME | Lloyds Metals & Energy | STRUCTURAL | +7.2% | +43.2% | REVENUE_ACCELERATION, TURNAROUND, OPERAT | High rev growth already priced in |
| 15 | NETWEB | Netweb Technologies | STRUCTURAL | +6.6% | +56.2% | REVENUE_ACCELERATION, EARNINGS_ACCELERAT | High rev growth already priced in |
| 16 | HINDALCO | Hindalco Industries | CYCLICAL | +52.0% | +59.6% | OPERATING_LEVERAGE | Commodity price cycle, not structural |
| 17 | NATIONALUM | NALCO | CYCLICAL | +54.1% | +66.8% | EARNINGS_ACCELERATION, OPERATING_LEVERAG | Commodity price cycle, not structural |
| 18 | SHRIRAMFIN | Shriram Finance | STRUCTURAL | +77.4% | +82.3% | EARNINGS_ACCELERATION | Financial momentum without structural expansion |
| 19 | AVALON | Avalon Technologies | STRUCTURAL | -9.3% | +84.5% | REV_CAGR5Y_SCR, PAT_CAGR5Y_SCR | Financial momentum without structural expansion |
| 20 | CARTRADE | CarTrade Tech | STRUCTURAL | +86.8% | +85.8% | REVENUE_ACCELERATION, OPERATING_LEVERAGE | Financial momentum without structural expansion |
| 21 | HFCL | HFCL | STRUCTURAL | -39.5% | +86.3% | REV_CAGR5Y_SCR, PAT_CAGR5Y_SCR | Financial momentum without structural expansion |
| 22 | SOLARINDS | Solar Industries India | STRUCTURAL | +23.4% | +88.8% | OPERATING_LEVERAGE, MARGIN_EXPANSION | Financial momentum without structural expansion |
| 23 | SHAILY | Shaily Engineering Plastic | MIXED | +54.8% | +99.6% | EARNINGS_ACCELERATION, OPERATING_LEVERAG | Financial momentum without structural expansion |

---

## Cyclical vs Structural Breakdown

| Category | Count | Share of FPs |
|----------|-------|--------------|
| CYCLICAL | 4 | 17% |
| MIXED | 6 | 26% |
| STRUCTURAL | 12 | 52% |

---

## Root Cause Analysis

### Pattern 1: Cyclical Revenue Acceleration (Commodity Tailwind)

A REVENUE_ACCELERATION signal fires when revenue grows ≥20% YoY.
For commodity businesses (aluminium, power, chemicals), this is often driven
by **price cycles**, not structural capacity expansion.
When the commodity cycle reverses, earnings collapse — no sustained 2x.

**Examples**: NATIONALUM (aluminium cycle), HINDALCO (copper/aluminium cycle)

**V2 fix needed**: Distinguish commodity-driven revenue growth from
volume/capacity-driven growth. Screener.in 5-year CAGR is less cyclical
than a single-year TTM growth rate.

### Pattern 2: One-Year Earnings Spike (Base Effect)

A stock shows EARNINGS_ACCELERATION because it had a bad prior year (Covid,
one-off writedown). The current year's profit looks explosive vs. a depressed
base, but underlying business momentum is not structural.

**V2 fix needed**: Require 2+ consecutive years of acceleration, not just
the most recent year vs. prior year.

### Pattern 3: Good Financials ≠ Multibagger

Some stocks showed financial signals (revenue acceleration, operating leverage)
but were already well-followed and fully valued at the evaluation date.
Radar V1 has no valuation awareness — it fires signals regardless of
whether the market has already priced in the transformation.

**V2 fix needed**: Screener.in's own Pros/Cons scoring and ROCE trend
provide better structural-business identification than single-year TTM.

---
*See also: MULTIBAGGER_RADAR_MISSED_WINNERS.md*