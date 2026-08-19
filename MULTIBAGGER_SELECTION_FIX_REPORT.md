# Multibagger Selection Fix — Implementation Report

**Branch:** `feature/multibagger-selection-fix`
**Status:** Implemented + validated. **Not committed** (awaiting explicit instruction).
**Scope rule honoured:** no change to the Conviction V2 score, TS checklist, RR/SQ/FQ,
VIVEK, OUR, portfolio-filter core, Outcome-Engine logic, or Kronos. No new scoring
formula, no `Conviction × TS`, no new model/LLM.

---

## 1. The problem

The Radar ranked the Multibagger shortlist by `conviction_score DESC`. Because the
Conviction V2 score is driven substantially by quantitative/financial components, a
stock with **strong financials but zero structural-transformation evidence (TS 0)**
could outrank a genuine transformation. The reported dashboard put:

```
CHENNPETRO   Conviction 77   TS 0   ← rank #1
GPPL         Conviction 76   TS 0
THYROCARE    Conviction 75   TS 5   ← the real transformation, ranked below
MANALIPETC   Conviction 73   TS 0
```

That is a generic *quality* screener, not a *multibagger* finder.

## 2. The fix — Qualification, *then* ranking

The pipeline is now **QUALIFICATION → RANKING**, not `sort(score)`:

```
DISCOVERY  →  RESEARCH  →  TRANSFORMATION-EVIDENCE GATE  →  Conviction V2 ranking
           →  Portfolio Filter  →  Top 5–7
```

The Conviction V2 score is **unchanged** — it is used as a *ranking input* **after**
a stock has passed the evidence gate, never as the gate itself.

### Three output levels (presentation only)

| Section | Gate | Meaning |
|---|---|---|
| 🔥 **Multibagger Shortlist** | TS 4–5 **and structural** (not cyclical) | Passed the evidence gate; ranked by Conviction V2 |
| 📋 **Transformation Watchlist** | TS 2–3, *or* a cyclical high-TS spike | Early / partial / cyclical evidence |
| 🔎 **Discovery Candidates** | TS 0–1 | Quantitatively interesting only — **not** multibaggers |
| ⚠ **Data Incomplete / Review** | data-incomplete | Not ranked; needs a complete profile first |

An **empty shortlist is allowed and messaged**: *"No strong multibagger candidates
today"* — preferable to filling the list with ordinary quality companies.

### Scale asymmetry (context only)

Each candidate carries `SCALE_ASYMMETRY = HIGH / MEDIUM / LOW / UNKNOWN`, derived
deterministically from market-cap band and TS. It is **context** shown on the card and
it demotes *ordering* for scale-constrained large/mega-caps — it does **not** alter the
score and does not hard-exclude a name that passed the evidence gate.

### Cyclical vs structural

A TS 4–5 that comes **purely from financial acceleration** (DERIVED signals, no
structural theme) is classified `CYCLICAL` and **demoted from the shortlist to the
watchlist**. A TS 4–5 with a structural theme (SECTOR_CLASSIFIED / `primary_theme`) is
`STRUCTURAL` and eligible for the shortlist. TS is never changed.

---

## 3. Before / after (the reported dashboard rows)

**BEFORE — `sort by conviction DESC`:**

| # | Symbol | Conv | TS |
|---|---|---|---|
| 1 | CHENNPETRO | 77 | 0 |
| 2 | GPPL | 76 | 0 |
| 3 | THYROCARE | 75 | 5 |
| 4 | MANALIPETC | 73 | 0 |
| 5 | MINDACORP | 72 | 2 |
| 6 | NAVINFLUOR | 71 | 3 |
| 7 | PRECWIRE | 69 | 2 |
| 8 | BHARTIARTL | 68 | 4 |

**AFTER — qualification-then-ranking:**

```
🔥 MULTIBAGGER SHORTLIST
    THYROCARE    conv 75   TS 5   asym HIGH
    BHARTIARTL   conv 68   TS 4   asym LOW · scale-constrained   (ranked last)

📋 TRANSFORMATION WATCHLIST
    MINDACORP    conv 72   TS 2   asym HIGH
    NAVINFLUOR   conv 71   TS 3   asym MEDIUM
    PRECWIRE     conv 69   TS 2   asym HIGH

🔎 DISCOVERY CANDIDATES
    CHENNPETRO   conv 77   TS 0   asym MEDIUM
    GPPL         conv 76   TS 0   asym HIGH
    MANALIPETC   conv 73   TS 0   asym HIGH
```

### Changed-ranking examples

- **CHENNPETRO** 77/TS0: was **#1** → now **Discovery** (not shortlist). *Exactly the
  requested behaviour.*
- **GPPL** 76/TS0, **MANALIPETC** 73/TS0: were top-4 → now **Discovery**.
- **THYROCARE** 75/TS5: was **#3** → now **shortlist #1** — not from any artificial
  bonus, but because it *passes the evidence gate*.
- **BHARTIARTL** 68/TS4: qualifies on evidence but is **ranked last** in the shortlist
  and annotated `scale-constrained · asymmetry LOW` (a ₹12.4-lakh-Cr business needs an
  enormous absolute expansion to 2×).

### Summary metrics for this set

- **TS0 candidates removed from the shortlist:** 3 (CHENNPETRO, GPPL, MANALIPETC).
- **Shortlist (TS 4–5, structural):** 2.
- **Transformation-watchlist (TS 2–3):** 3.
- **Discovery (TS 0–1):** 3.
- **Evidence coverage:** every shortlist/watchlist row is gated by an explicit TS count
  and, where present, source/page provenance carried on the ResearchProfile TS answers.

---

## 4. What changed in code (surgical)

| File | Change |
|---|---|
| `research/evidence_gate.py` | `SCALE_ASYMMETRY_*` + `scale_asymmetry()`; `SECTION_*` + `section_for()` / `section_label()`; refreshed tier labels. Pure module, computes **no score**. |
| `research/transformation_engine.py` | `classify_cyclicality()` → STRUCTURAL / CYCLICAL / UNKNOWN (context only; never touches TS). |
| `research/radar_types.py` | `CompanyRadarProfile` gains `scale_asymmetry`, `cyclicality`, `multibagger_section`. |
| `research/radar_scorer.py` | `finalize_profile()` sets the three fields **after** scoring (single source of truth). |
| `research/research_profile.py` | `TSAnswer` gains a `page` field (BSE disclosure provenance). |
| `multibagger_pipeline.py` | Stage 3 **partitions by section**; feeds **only** shortlist-eligible profiles to the frozen portfolio filter; three-level `format_shortlist`; `PipelineResult` gains watchlist/discovery/review rows. |
| `tab_multibagger_radar.py` | Streamlit UI renders 🔥 Shortlist / 📋 Watchlist / 🔎 Discovery / ⚠ Review; shortlist hero-cards show Scale-asymmetry badge + TS + evidence + risk; empty-shortlist message. |
| `outcome_tracker.py` | `snapshot_today` `meta_json` **append-only** adds `scale_asymmetry`, `cyclicality`, `multibagger_tier`, `multibagger_section`, `transformation_count`. No schema change; existing snapshots untouched. |

**Frozen / untouched:** Conviction V2 formula, `count_active_transformations` (TS),
RR/SQ/FQ pillars, VIVEK, OUR, portfolio-filter core logic, Outcome-Engine schema/logic,
Kronos.

---

## 5. Tests

New file **`tests/test_multibagger_selection_v2.py`** — the 10 required scenarios plus
an empty-shortlist case and an architecture-only validation benchmark (12 tests):

1. High conviction + TS0 → stays **Discovery**, not shortlist.
2. Lower conviction + TS5 (structural) → **qualifies** for the shortlist.
3. TS **UNKNOWN** is never converted to YES (UNKNOWN=10, never 20; no signals ⇒ UNKNOWN cyclicality).
4. **DATA_INCOMPLETE** → **Review**, never promoted.
5. **Cyclical** financial spike (TS5, no theme) → Watchlist, not shortlist; structural TS5 → shortlist.
6. **Large-cap** → scale asymmetry LOW/MEDIUM; missing mcap → UNKNOWN (never silently HIGH).
7. **Strong small/mid-cap** transformation → scale asymmetry HIGH.
8. **BSE evidence page provenance** preserved through the ResearchProfile round-trip.
9. **ResearchProfile preserved verbatim** in the immutable outcome snapshot (+ v2 meta fields).
10. The evidence gate **never mutates** the Conviction V2 score.
11. All-TS0 universe → **empty shortlist** + "No strong multibagger candidates today".
12. **Validation benchmark:** a themed set (AI/HPC, defence, EMS, grid, solar, aerospace,
    diagnostics/pharma, industrial, chemicals, auto) is partitioned **by evidence, not
    conviction** — the two highest-conviction names (a cyclical TS5 spike and a TS0
    quality large-cap) are kept **out** of the shortlist. *The benchmark validates
    architecture only; the model is not tuned to reproduce any ticker list.*

### Regression

- Focused suite (gate, pipeline, portfolio, radar, radar-UI, outcome, research):
  **220 passed**.
- **Full suite: `676 passed, 2 skipped, 0 failed`** (baseline was 663; +12 v2 + 1).

---

## 6. Notes / decisions

- **Scale = context, not a gate.** Per the spec ("scale asymmetry is context only; do
  not alter Conviction V2"), the shortlist gate is the *transformation* gate; a
  large-cap that passes it stays in the shortlist but is ranked last and annotated
  `scale-constrained · asymmetry LOW`. (If you would rather *hard-exclude* LOW-asymmetry
  names from the shortlist entirely, that is a one-line change — say the word.)
- **UNKNOWN stays UNKNOWN** end-to-end; no silent promotion.
- **Discovery Funnel, Conviction V2, TS checklist, Outcome Engine, Kronos remain
  frozen.** This is a presentation/qualification layer on top.

## 7. Git

- Work is on **`feature/multibagger-selection-fix`**; `main` is untouched by v2.
- Per instruction, **nothing is committed**. Ready to commit on your explicit go-ahead.
