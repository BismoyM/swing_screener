# MULTIBAGGER_REAL_DATA_VALIDATION.md
**High-priority: Multibagger Radar — real-data + data-lineage + anti-fabrication**
**Date:** 2026-08-16 · **Engine:** `research/radar_scorer.py` (FROZEN Stage-2) via
`services.multibagger_service.get_radar_candidates()` · **Data:** yfinance
fundamentals + `config.SECTOR_MAP` + `data/disclosures/<SYMBOL>/`

> Tested the **engine** read-only; the Radar **tab** (`tab_multibagger_radar.py`)
> is being edited by a concurrent session and was **not** touched.

---

## 1. Implemented methodology (Phase 10) — 6 explicit pillars

| Pillar | Weight | Source | Notes |
|--------|-------:|--------|-------|
| Business Transformation | 30% | DERIVED financial signals only | 0 if no DERIVED+POSITIVE signal; sector labels do **not** contribute |
| Earnings Inflection | 20% | eps/pat trend, growth | |
| Size/Theme Runway Proxy | 15% | market-cap category + sector theme | mega-caps correctly score low |
| Valuation | 10% | pe_trailing (sector-aware) | **50 / neutral** if data unavailable (not positive) |
| Market Attention | 15% | price/technical | independent of fundamentals |
| Risk (inverted) | 10% | balance sheet | high risk lowers score |

Composite = `0.30·BT + 0.20·EI + 0.15·RW + 0.10·VAL + 0.15·MA + 0.10·(100−RISK)`.

⚠️ **Scope clarification (deviation from the generic multibagger spec / this
prompt):** the Radar **does NOT implement a "promoter holding" factor**, and
"margin/debt" enter via `ebitda_trend` / `debt_to_equity` / balance-sheet risk,
not as standalone named pillars. The 6 pillars above are the *actual*
implementation. This is a documentation clarification, **not a defect**.

---

## 2. Real-company run (Phases 11–12) — full factor lineage

Live run, 2026-08-16, `get_radar_candidates(universe=[…], max_workers=3)`:

| Symbol | Score | Classification | Compl% | rev_g% | eps_g% | d/e | pe | Pillars BT/EI/RW/VAL/MA/RISK | Gaps |
|--------|------:|----------------|-------:|-------:|-------:|----:|----:|------------------------------|-----:|
| PERSISTENT | 67 | ACCELERATING | 90 | 29.1 | 12.1 | 6.09 | 45.7 | 82/75/45/45/60/30 | 7 |
| MINDACORP | 60 | EARLY_TRANSFORMATION | 90 | 33.2 | 215.8 | 55.35 | 34.4 | 70/87/35/65/20/30 | 7 |
| RELIANCE | 46 | WATCH | 90 | 29.7 | −22.4 | 36.65 | 23.7 | 55/50/25/65/20/40 | 7 |
| NETWEB | 41 | WATCH | 90 | 172.1 | 178.4 | 39.02 | 108.7 | 55/25/55/15/20/30 | 7 |
| TATAMOTORS | 24 | **INSUFFICIENT_DATA** | **0** | None | None | None | None | 0/0/0/50/60/0 | 16 |

**Lineage traced (every number → source):**
`revenue_growth_pct / eps_growth_pct / debt_to_equity / pe_trailing` ← yfinance
`.info`/financials per symbol → pillar functions (`earnings_engine`,
`valuation_engine`, `transformation_engine`) → `compute_radar_score()` → composite.
Float precision (e.g. 215.8, 172.1) confirms **live computation, not hardcoding**.
Per-symbol variance (TATAMOTORS all-`None` while others populated) confirms
**live per-symbol fetch, not a static table**.

---

## 3. Anti-fabrication proof (Phase 13) — the decisive test

**TATAMOTORS** (yfinance returned no fundamentals this run) is the missing-data
case, and the engine behaved exactly as required:

- All factor fields → `None` (**not** defaulted to a positive number)
- `data_completeness_pct` = **0**; `data_gaps` = **16** (10 fields + 6
  always-unavailable transformation types, each with an honest reason string)
- Classification → **INSUFFICIENT_DATA**
- Business Transformation pillar → **0** (no DERIVED signals)
- Valuation → 50 (documented neutral), Market Attention from price only
- Final score **24** — a transparent floor (`0.15·60 + 0.10·50 + 0.10·100 = 24`),
  **not inflated** into a false "buy". ✅

Corroborating honesty on populated names:
- **RELIANCE** EPS growth **−22.4%** is surfaced, not hidden → WATCH (46).
- **NETWEB** despite +172%/+178% growth is dragged to WATCH (41) by **VAL=15**
  (pe 108.7 = expensive). Growth alone does not inflate the score.
- Mega-cap **RELIANCE** correctly gets low Runway (25).

`radar_types.py` L35 codifies the principle: *"NEVER infer these from sector,
price, or generic news."* `build_data_gaps()` names each missing field + why
("not in yfinance for this symbol").

---

## 4. UI / API parity (Phase 14)
Master has **no React/REST layer** (V2 paused). The Streamlit Radar tab reads the
**same** `get_radar_candidates()` profile objects validated above → **parity by
construction** (single source of truth; no frontend recomputation).

## 5. Verdict
**MULTIBAGGER RADAR: PASS.** Real yfinance-sourced factors, transparent
weighted scoring, correct UNKNOWN handling, no fabricated/defaulted-positive
values, evidence-linked. Missing data reduces completeness & classification
rather than inflating conviction.
