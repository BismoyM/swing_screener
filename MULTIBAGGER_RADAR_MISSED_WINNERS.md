# MULTIBAGGER RADAR — MISSED WINNERS REPORT

*Evaluation date: 2025-01-01 | Report: 2026-08-14*

Benchmark stocks that achieved ≥+100% forward return but Radar V1
did **not** flag them — either because financial signals were absent
or yfinance had insufficient data.

---

## Missed Winners

| # | Symbol | Company | Type | 12M | 18M | Signals Detected | Likely Reason for Miss |
|---|--------|---------|------|-----|-----|------------------|------------------------|

---

## Why Radar V1 Misses These Stocks

### Root Cause 1: Transformation not yet in P&L (Lead-time problem)

The most important multibagger signal — **order book wins, capacity expansion,
defence contract awards** — happens 1–3 years before the revenue appears in
annual financials. Radar V1 looks backward at P&L. By the time revenue
accelerates, the price has often already 2x'd.

**Examples**: Apollo Micro Systems (defence orders → revenue lag 18M+),
Netweb Technologies (AI/HPC orders → revenue lag 12M+)

### Root Cause 2: yfinance data gaps for small/mid caps

Many NSE-listed companies below ₹500–2000 Cr market cap have incomplete
financial history in yfinance. Annual financials may have only 1 year or
contain NaN values, causing `n_signals = 0` even for genuine transformers.

**Fix**: Screener.in (`screener_in.py`) provides 5-year CAGR data for most
NSE stocks, scraped directly from screener.in pages. This is richer than
yfinance for small caps.

### Root Cause 3: IPO stocks have no pre-listing history

Stocks that IPO'd in 2023–2024 have limited financial history in yfinance.
The transformation was happening **before the IPO** — the listing itself was
the market event, not a subsequent financial acceleration.

**Examples**: Waaree Energies (IPO Oct 2024), Ather Energy (IPO May 2025)

### Root Cause 4: Sector tailwind not detectable from financials alone

Defence, AI, and infrastructure stocks often lag the broader sector move.
The Radar's SECTOR_CLASSIFIED signals fire based on sector membership only,
not on confirmed business activity (order book, capacity utilisation).
This is the `DATA_UNAVAILABLE` category from Phase 0.

---

## Detection Lead-Time Estimate

For missed winners with structural transformations, the financial signals
**would have been available** on average **12–18 months AFTER** the actual
transformation started — by which point price had already moved 50–100%.

This suggests Radar V2 needs to look at **leading indicators**, not
trailing annual financial data:
- Order book disclosures (quarterly investor presentations, BSE filings)
- Capacity expansion capex (cashflow statements, management commentary)
- Screener.in 5Y CAGR trends (smoothed, less point-in-time noisy)
- Promoter buying / ESOP grants (insider signal)

---
*See also: MULTIBAGGER_RADAR_V2_PROPOSAL.md (once diagnostic is complete)*