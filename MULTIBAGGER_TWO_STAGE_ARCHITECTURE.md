# MULTIBAGGER TWO-STAGE ARCHITECTURE
**Status:** Design document — pre-implementation (rev. 2)  
**Conviction V2:** FROZEN (no changes)  
**Stage 1 data layer:** `screener_in.py` (primary) + yfinance (price/pre-filter only)  
**Date:** 2026-08-14

---

## The Core Problem This Resolves

V2 was doing two jobs with one model:

1. **Discovery** — "Which of 1,500+ NSE companies might be transforming?"  
2. **Conviction** — "Among a shortlist I already believe in, which deserve priority?"

These require different tools. Discovery must be automated and cheap to run at scale. Conviction requires judgment and can only be applied to a small set. Mixing them forces either a weak conviction model (no TS) or an unscalable discovery engine (manual TS on 1,500 stocks).

The fix: separate stages, clear handoffs.

---

## System Data Flow

```
NSE / BSE FULL UNIVERSE
(~1,500 – 2,000 listed companies)
          │
          ▼
┌─────────────────────────────────────────┐
│  STAGE 1: DISCOVERY FUNNEL              │
│  Fully automated. No human judgment.    │
│  Output: 30 – 100 candidate companies.  │
└─────────────────────────────────────────┘
          │
          ▼
┌─────────────────────────────────────────┐
│  BRIDGE: HUMAN / AI RESEARCH            │
│  Read filings, news, annual reports.    │
│  Apply TS qualitative checklist.        │
│  Eliminate weak candidates.             │
│  Output: 15 – 30 structural candidates. │
└─────────────────────────────────────────┘
          │
          ▼
┌─────────────────────────────────────────┐
│  STAGE 2: CONVICTION V2 (FROZEN)        │
│  TS 30% + RR 30% + SQ 25% + FQ 15%     │
│  Output: TOP 5 / TOP 10 ranked.         │
└─────────────────────────────────────────┘
          │
          ▼
┌─────────────────────────────────────────┐
│  PORTFOLIO LAYER                        │
│  Position sizing, sector concentration, │
│  liquidity, risk per position.          │
│  Output: 5 – 7 final portfolio names.   │
└─────────────────────────────────────────┘
```

---

## Stage 1 — Discovery Funnel

### Purpose
Surface companies that deserve a closer human look. Not a buy signal. Not a prediction. Output is a research queue, not a portfolio.

### Inputs (all automated)

**Primary source: `screener_in.py` (Screener.in live scrape, 6h cache).**  
yfinance is a *fallback only* for price/market-cap — its fundamentals are unreliable for Indian mid-caps (ROE/FCF frequently return `None`, only 4–5y history, occasional bad growth artifacts). Verified on NETWEB / POWERINDIA / CUPID: all returned `ROE=None, FCF=None` from yfinance, while `screener_in` returns clean ROCE, ROE, promoter trend, debt signal, and 5y CAGR for the same names.

| Input | Source | Point-in-time? |
|---|---|---|
| Current price and market cap | yfinance.info | Yes (live) |
| Historical price series | yfinance.history() | Yes |
| Revenue / PAT (5 FY) + CAGR | screener_in.fetch_company_extended | Current snapshot only |
| ROCE, ROE (5 FY) | screener_in | Current snapshot only |
| OPM % (5 FY) | screener_in | Current snapshot only |
| Debt signal (borrowings YoY) | screener_in | Current snapshot only |
| FCF + positive-FCF streak | screener_in | Current snapshot only |
| Promoter holding + 4Q change | screener_in | Current snapshot only |
| Pledging % | screener_in | Current snapshot only |
| D/E, PE, dividend yield | screener_in / yfinance.info | Current only |
| Sector classification | yfinance.info + SECTOR_MAP | Static |
| Listing age proxy | yfinance.history start date | Approx |

**Note:** Screener.in provides *current* snapshots, not as-reported historical values. This is fine for LIVE discovery but does NOT enable a clean point-in-time historical backtest (see Validation Plans).

### Automated Gates (applied sequentially, each reduces universe)

**Gate 1 — Eligibility**
- Listing age ≥ 12 months (price history must start before eval date − 12M)
- Average daily traded value ≥ ₹1 Cr (avoid illiquid traps)
- At least 2 fiscal years of revenue data available

**Gate 2 — Size**
- Market cap ₹200 Cr → ₹75,000 Cr
- Below ₹200 Cr: insufficient data coverage and liquidity risk
- Above ₹75,000 Cr: re-rating room severely compressed; most opportunity already captured

**Gate 3 — Financial signal (at least ONE must fire)**

All computed from `screener_in.fetch_company_extended()`.

| Signal | Rule | Source field |
|---|---|---|
| REVENUE_ACCELERATION | Sales CAGR 5y ≥ 15%, or latest YoY > prior YoY | sales_growth_5y / sales_growth_yoy |
| EARNINGS_ACCELERATION | PAT CAGR 5y ≥ 20%, or negative→positive turnaround | pat_growth_5y / pat_growth_yoy |
| MARGIN_EXPANSION | OPM improved ≥ 2pp over the 5y series | opm_5y |
| OPERATING_LEVERAGE | PAT growth > sales growth over same period | pat_5y vs sales_5y |
| DEBT_REDUCTION | Debt signal REDUCING / REDUCING_FAST | debt_signal |
| PROMOTER_ACCUMULATION | Promoter holding rising over last 4 quarters | promoter_change_4q > 0 |
| HIGH_RETURNS | ROCE ≥ 20% (quality compounder tell) | roce |
| CASH_GENERATIVE | Positive FCF streak ≥ 3 years | positive_fcf_streak_yrs |

The last four (DEBT_REDUCTION, PROMOTER_ACCUMULATION, HIGH_RETURNS, CASH_GENERATIVE) are historically the strongest structural multibagger tells and are already computed by `screener_in.get_multibagger_score()`. Reuse that scorer directly rather than re-deriving signals.

**Gate 4 — Cyclical filter**
- If business_type == CYCLICAL and NO revenue or earnings signal: **exclude**
- Cyclical businesses with only margin or OL signals are noise, not transformation

**Gate 5 — Valuation sanity**
- PE < 200 (or PE data unavailable)
- Avoids profitless-with-extreme-rating stocks where signal is meaningless

**Gate 6 — Red-flag exclusion (from screener_in)**
- Pledging > 25%: **exclude** (governance / forced-sale risk)
- Debt signal == INCREASING_FAST with no offsetting earnings signal: **exclude**
- Promoter selling > 3pp over last 4 quarters: **exclude** (loss of insider conviction)
- These reuse `screener_in.get_multibagger_score()` red-flag detection directly.

### Discovery Score (for ranking the filtered output)

This is not V2. It is a cheap, fully automated triage score used only to order the research queue.

```
discovery_score = (
    rev_signal_pts   × 0.35    # 0–35: revenue growth magnitude + acceleration
  + earn_signal_pts  × 0.30    # 0–30: earnings momentum or turnaround quality
  + size_pts         × 0.20    # 0–20: smaller mcap = higher score (more room)
  + valuation_pts    × 0.15    # 0–15: sector-relative PE (cheaper = higher score)
)
```

No TS. No qualitative judgment. The score only determines research priority, not conviction.

### Output
- 30–100 companies with at least one financial signal, passing all gates
- Ranked by discovery_score
- Delivered as a research queue, NOT a buy list

### Full-Universe Scaling & Caching (operational constraint)

`screener_in` scrapes one page per company with a 1.5s polite gap. Naively scanning 1,500 stocks = ~37 min/run and risks an IP block. Required strategy:

1. **Cheap gates first, on local/free data.** Apply Gate 1 (listing age, liquidity) and Gate 2 (market cap) using price history + `yfinance.info` (or a cached EQUITY_L universe) *before* any Screener.in call. This typically cuts 1,500 → 300–500.
2. **Screener.in only on survivors.** Fetch fundamentals (Gates 3–6) only for the reduced set. 400 × 1.5s ≈ 10 min.
3. **Persistent 6h cache** (already implemented in `screener_in` via `.screener_cache/`). A daily full run mostly hits cache; only new/expired names are re-fetched.
4. **Incremental refresh.** Run the funnel nightly; persist the passing set + discovery_score to disk so the dashboard reads instantly without re-scraping.
5. **Backoff on block.** On repeated non-200 responses, pause and fall back to yfinance price-only gates for that run rather than hammering the endpoint.

---

## Bridge — Human / AI Research

### Purpose
Convert a 30–100 company research queue into 15–30 structural candidates by applying judgment that cannot be automated.

### What happens here

For each company in the discovery output:

1. **Read the most recent annual report** — Does the management describe a structural shift, a new market, a new product line, a capacity expansion?
2. **Check last 2–4 quarters of results** — Is growth accelerating, decelerating, or one-off?
3. **Apply the TS qualitative checklist** (5 questions, V2's 30% pillar):
   - Q1: Is there a clearly identifiable new growth engine?
   - Q2: Is there evidence of capacity / order / customer / distribution expansion?
   - Q3: Is the growth opportunity structurally larger than the historical business?
   - Q4: Is earnings acceleration durable — not primarily cyclical or commodity spike?
   - Q5: Is there a credible path for earnings to materially exceed historical base in 2–3 years?

Companies with < 3 YES answers on TS are eliminated here, before V2 scoring.

### What is human / AI-assisted (not automatable)

| Task | Why not automatable |
|---|---|
| Reading annual report narrative | Unstructured text; requires judgment on intent vs. capability |
| TS Q1: New growth engine | Requires distinguishing genuine pivot from marketing language |
| TS Q3: Structurally larger opportunity | Requires external market knowledge (TAM, competition) |
| TS Q4: Cyclical vs. durable | Requires commodity cycle awareness, not just financials |
| TS Q5: Credible path to 2–3× earnings | Requires forward reasoning, not backward data |

### Output
15–30 companies with TS checklist filled in. Ready for Conviction V2.

---

## Stage 2 — Conviction V2 (frozen)

**This model is not changed.**

### Inputs (from Bridge output)
- TS checklist answers (5 questions per company) → TS score 0–5 → scaled 0–100
- Signal labels from discovery (for SQ computation)
- Market cap and sector-relative PE at eval date (for RR computation)
- D/E and ROE (for FQ computation) — sourced from `screener_in`

### Scoring (unchanged from current V2)

```
conviction = TS × 0.30 + RR × 0.30 + SQ × 0.25 + FQ × 0.15
```

- **TS (30%):** Qualitative checklist score × 20, capped 0–100
- **RR (30%):** mcap percentile + sector-relative PE, penalties for >₹1L Cr and >3.5× sector median PE
- **SQ (25%):** Signal quality with solo OL fix, TINY_BASE_FLAG cap, cyclical penalty
- **FQ (15%):** D/E and ROE scoring

### Output
- Ranked list of 15–30 companies
- Top 5 / Top 10 extracted for portfolio consideration

---

## Portfolio Layer

Applied after V2 ranking. Not part of conviction scoring.

| Check | Rule |
|---|---|
| Sector concentration | No more than 2 positions in same sector within Top 5 |
| Liquidity | Each position must have avg daily volume ≥ ₹50 L (practical exit possible) |
| Market cap balance | Top 5 should not be all micro-cap or all mid-cap |
| Risk per position | Based on user's position sizing framework |
| Max drawdown tolerance | Flag any V2 Top 5 stock with business_type == CYCLICAL as higher-risk |

### Output
5–7 names ready for portfolio entry with explicit risk notes per name.

---

## Validation Plans

### What is validatable RIGHT NOW (with current data)

**Conviction V2 as a within-shortlist ranker** — ALREADY DONE.  
The Jan 2024 → Jul 2025 validation (31 pre-screened stocks) confirms that:
- V2 top-5 hit rate: 60% vs old proxy's 40%
- V2 correctly de-ranked VLSFINANCE, CGPOWER, KAYNES at peak valuation
- V2 correctly elevated CUPID, BSE, LUMAXTECH, POWERINDIA

Limitation documented: universe was pre-selected at Jan 2025; SQ and TS have look-ahead.

**Discovery Funnel validation (approximate)** — POSSIBLE, with caveats:  
Using Nifty 500 as proxy universe + `screener_in` fundamentals:
- Survivorship bias: current Nifty 500 ≠ 2019 Nifty 500
- **Snapshot, not point-in-time:** `screener_in` returns *today's* financials, not as-reported-in-2021. A backward test therefore uses restated/current numbers — a look-ahead source that must be labeled
- Scope: Can run for 2021–2025 with reasonable confidence; 2019–2020 data is sparse for small/mid caps
- Result would show: "Did automated gates surface the eventual multibaggers?"
- This is buildable and honest if limitations are stated

### What requires better data before a clean test is possible

| Requirement | Why needed | Source |
|---|---|---|
| Historical NSE listing roster | Know which stocks were eligible on each eval date | NSE ARCHIVES / SEBI data |
| Point-in-time financials (as-reported) | Avoid restatement look-ahead. **Screener.in gives current snapshots only** — not as-reported-in-year values — so it does NOT solve this | CMIE Prowess / Capitaline |
| Historical sector PE medians | RR component currently uses 2026 medians | Compiled from historical data |
| Historical index constituents | Proper benchmark and universe boundary | NSE historical data |

Until these are available, any "full-market historical backtest" result must be labeled:
**APPROXIMATE — SURVIVORSHIP AND LOOK-AHEAD BIAS PRESENT**

### Benchmark comparison (required for every future test)

Each annual result must compare against:

| Benchmark | Ticker | Represents |
|---|---|---|
| Nifty 50 | `^NSEI` | Large-cap market (✅ verified working) |
| Nifty Midcap 50 | `^NSEMDCP50` | Mid-cap — **most relevant** (✅ verified working) |
| Nifty Smallcap | `^CNXSC` | Small-cap (⚠️ sparse/stale on yfinance — verify or source elsewhere) |

**Ticker caveat:** `NIFTYMIDCAP100.NS` (a common guess) **404s on yfinance** — do not use it. `^NSEMDCP50` (Nifty Midcap 50) is the verified working mid-cap proxy. `^CNXSC` returns unreliable history; if it fails, use a midcap ETF (e.g. an index-tracking `.NS` ETF) as the small/mid proxy. Verify every benchmark ticker returns data before relying on a comparison.

Question to answer: **Did V2 Top 5/10 generate alpha over simply owning Nifty Midcap?**

A +60% from V2 Top 10 is meaningless if Nifty Midcap returned +70%.

---

## Summary: Automated vs Human/AI-Assisted

| Component | Automated? | Tool |
|---|---|---|
| Universe construction | Partial (Nifty 500 proxy) | yfinance + listing filter |
| Gate 1: eligibility | Yes | yfinance.history() (cheap, pre-filter) |
| Gate 2: size filter | Yes | yfinance.info market cap (cheap, pre-filter) |
| Gate 3: financial signals | Yes | **screener_in.fetch_company_extended** |
| Gate 4: cyclical filter | Yes | SECTOR_MAP + business_type |
| Gate 5: valuation sanity | Yes | screener_in PE |
| Gate 6: red-flag exclusion | Yes | **screener_in** (pledging, debt, promoter) |
| Discovery score | Yes | Deterministic formula |
| TS checklist (Q1–Q5) | **NO — human/AI-assisted** | Annual reports, filings, news |
| RR scoring | Yes | Price + sector PE |
| SQ scoring | Yes | Signal labels |
| FQ scoring | Yes | D/E, ROE from screener_in |
| Conviction V2 composite | Yes (once TS is filled) | Frozen formula |
| Portfolio constraints | Partial (liquidity, concentration) | Rule-based |
| Benchmark comparison | Yes | yfinance index data (verify tickers) |

---

## What Has NOT Changed

- Conviction V2 formula: **unchanged**
- TS weights: **unchanged**
- RR formula (sector-relative PE, mcap percentile): **unchanged**
- SQ rules (solo OL fix, TINY_BASE_FLAG, cyclical penalty): **unchanged**
- FQ scoring: **unchanged**
- The 31-stock Jan 2024 validation: **stands as-is with documented limitations**

---

## Immediate Next Steps (in order)

1. Build Discovery Funnel (Stage 1) — cheap yfinance pre-filter (Gates 1–2) then `screener_in` fundamentals (Gates 3–6) + discovery score on Nifty 500 proxy, with 6h cache and nightly incremental refresh
2. Test Discovery Funnel backward on 2021–2025: did it surface eventual multibaggers? (label snapshot look-ahead)
3. Compare Discovery output to benchmark (Nifty Midcap 50 `^NSEMDCP50`) year by year — verify ticker returns data first
4. Once Discovery Funnel is validated, use it to produce the first live research queue
5. Human/AI Bridge applies TS checklist to live research queue → feed into V2
6. V2 produces Top 5/10 → Portfolio Layer applies final constraints

**Do not begin Step 1 until user confirms this architecture.**

---

*Document status: FOR REVIEW — no code written, no model changed*
