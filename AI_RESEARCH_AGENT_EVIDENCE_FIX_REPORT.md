# AI Research Agent — Evidence-Quality Fix Report

**Objective:** make every TS **YES** carry question-specific evidence, keep **UNKNOWN**
common when evidence is insufficient, stop generic financial metrics from masquerading as
structural evidence, and stop the UI overclaiming citations — **without** modifying
Conviction V2, Discovery Funnel, Portfolio Filter, Outcome Engine, VIVEK/OUR/Kronos, and
**without** tuning the model to produce more YES.

> A truthful **2/5** is better than a fabricated **5/5**.

---

## What changed (all additive / downgrade-only)

### 1. New deterministic validator — `research_evidence_validator.py`
Pure stdlib (no NIM / network / pydantic). For each answer it classifies the **cited**
evidence against the **specific** question and, when the fit is too weak, **downgrades the
answer** (never upgrades):

- `classify_evidence(qid, evidence, source) → DIRECT | SUPPORTING | WEAK | INSUFFICIENT`
  - **DIRECT** — question-specific structural signal in a **first-party** source (concall /
    filing / investor presentation).
  - **SUPPORTING** — question-specific signal from a secondary source.
  - **WEAK** — generic financial *outcome* (revenue/EPS/EBITDA/PAT/margin growth) or generic
    capex — not structural proof for the question.
  - **INSUFFICIENT** — empty, or a self-negating placeholder ("No specific … mentioned").
- **Per-question accept sets** encode exactly what each question needs (TS1 new
  product/segment/geography/partnership; TS2 capacity/order-book/customer/plant; TS3 import
  substitution/penetration/regulation/structural TAM; TS4 recurring/annuity/multi-year/
  durable mechanism; TS5 guidance/ramp/capacity coming online/forward horizon).
- **Context vetoes** kill keyword collisions that are exactly the target error class:
  - figurative *"balance-sheet **capacity to** build a position"* ≠ production capacity (TS2),
  - historical *"EBITDA more than **doubled**"* ≠ forward pathway (TS5),
  - self-negating *"No … mentioned"* → INSUFFICIENT.
- **Downgrade rule:** YES survives only when quality ∈ {DIRECT, SUPPORTING}; else → UNKNOWN.
  NO survives only with question-fit contradictory evidence; else → UNKNOWN.
- **Confidence now reflects EVIDENCE quality** (DIRECT→high, SUPPORTING→medium, else low),
  not model certainty.
- **Evidence reuse** across questions is detected and annotated in `reasoning`.
- `publication_date` is extracted from the source label (e.g. `(2026-05-14)`).
- `used_sources()` / `citation_summary()` power an **honest** UI citation line.

### 2. Wired into the agent (single choke point)
- `multibagger_research_agent._validate_answers()` now runs the validator as its final pass,
  so the **persisted `ts_answers` are already validated** and every downstream consumer
  (Conviction V2 + both UIs) sees the truthful answers.
- `TSAnswer` gained `evidence_quality`, `reasoning`, `publication_date`.
- `node_finalize()` adds **`ts_validated_yes` (0–5)** = count of validated YES.
- **`ts_score` stays 0–100** (unchanged formula, unchanged V2 contract) — it is simply now
  computed from *validated* answers, so it drops naturally (THYROCARE 100 → 70). The V2
  schema `research/research_profile.py` mirrors the new fields; `ge=0, le=100` is preserved.

### 3. UI honesty (both frontends)
- **Terminal** (`live_bridge.py` + `ResearchAgent.jsx`): headline is now **`X/5` validated
  YES** (with `V2: {ts_score}/100` as a secondary line); each verdict shows its
  `evidence_quality` badge, `publication_date` and downgrade `reasoning`; the citation line
  is **conditional** — it only names sources that actually back a validated YES, and says
  *"No transformation-story claim met the evidence bar"* when none do (the hard-coded
  *"Every claim is cited to concall/filing sources"* is gone). A **"cited by a validated
  YES"** row makes usage (not mere availability) explicit.
- **Streamlit** (`tab_research_agent.py`): card leads with **`X/5 validated YES`**, keeps
  **TS score (V2 input) `/100`** as a secondary metric, shows per-answer evidence-quality
  badge + page + publication date + reasoning, and a **"cited by a validated YES"** caption
  distinct from the coverage (availability) caption.

### 4. Tests — `tests/test_ai_research_evidence_quality.py` (28 tests, all green)
All 17 master-prompt cases (revenue↛TS1, EBITDA↛TS4/TS5, capex↛TS2, sector↛TS3; direct
mgmt→TS1, capacity→TS2, structural TAM→TS3, durable mechanism→TS4, multi-year→TS5; missing→
UNKNOWN; same weak evidence can't yield 5 YES; validated-YES capped at 5 & score 0–100;
provenance preserved; publication date preserved; **no future-dated disclosures** via
`_within_cutoff`; UI source coverage matches usage) plus figurative-capacity, past-tense-
double, self-negating-evidence, downgrade-only invariant, and an **agent-integration** test
that locks the `_validate_answers` wiring.

---

## BEFORE / AFTER — real stored profiles (deterministic re-validation, no LLM re-run)

`Y`=YES `U`=UNKNOWN. `score` = ts_score (0–100, V2 input). Corrected profiles were
re-persisted with `evidence_validated: true`.

| Symbol | BEFORE (TS1–TS5) | score | AFTER (TS1–TS5) | score | validated YES |
|---|---|---|---|---|---|
| **THYROCARE** | Y Y Y Y Y | **100** | Y U Y U U | **70** | **2 / 5** |
| **BHARTIARTL** | Y Y Y U Y | **90** | Y U U U U | **60** | **1 / 5** |
| **CHENNPETRO** | U U U U U | 50 | U U U U U | 50 | 0 / 5 |
| NAVINFLUOR | U Y Y U Y | 80 | U Y U U U | 60 | 1 / 5 |
| MINDACORP | U Y U U Y | 70 | U U U U U | 50 | 0 / 5 |
| PRECWIRE | U Y U U Y | 70 | U U U U U | 50 | 0 / 5 |
| BAJAJ-AUTO | U Y U U Y | 70 | U Y U U U | 60 | 1 / 5 |
| GLAND | U Y U U U | 60 | U Y U U U | 60 | 1 / 5 |
| GPPL | U U U U U | 50 | U U U U U | 50 | 0 / 5 |
| MANALIPETC | U U U U U | 50 | U U U U U | 50 | 0 / 5 |

**Requested companies not on disk:** `NETWEB`, `SYRMA`, `AVALON` have **no cached research
profile** — generating them needs a live NIM run (the NIM token and the Angel data token are
unavailable in this environment). The identical validator runs automatically inside
`_validate_answers`, so a live run will apply the same evidence bar with no further changes.

### Why each THYROCARE answer changed (the flagship 100→70)
- **TS1 new growth engine → YES (DIRECT, kept).** First-party concall statement about
  **entering new specialty segments** (allergy / genomics) with a **launch plan** — a real
  new growth engine.
- **TS2 expansion → UNKNOWN (was YES).** Cited only generic **capex** ("INR35 crores
  capitalization"); no capacity / order-book / customer link.
- **TS3 structurally larger opportunity → YES (DIRECT, kept).** First-party statement:
  India's **high genetic-disorder burden** = **structurally underpenetrated** opportunity.
- **TS4 durable vs cyclical → UNKNOWN (was YES).** Cited a **single-quarter EBITDA** metric —
  a cyclical outcome, not durability.
- **TS5 path to larger earnings → UNKNOWN (was YES).** Cited the **identical** EBITDA
  sentence (evidence reuse); a historical metric is not a forward earnings pathway.

**BHARTIARTL 90→60:** TS1 kept (new AI-led anti-spam **launch**); TS2 downgraded — matched
*"balance-sheet **capacity to** build a position"* (figurative, vetoed); TS3/TS5 downgraded
(generic addressable-opportunity / margin commentary).
**CHENNPETRO 50→50:** already all-UNKNOWN; unchanged — the fix does not manufacture YES.

---

## Success criteria — status

- ✅ YES answers are evidence-backed (question-specific DIRECT/SUPPORTING only).
- ✅ UNKNOWN stays common when evidence is insufficient (7 of 10 profiles now ≤1 YES).
- ✅ No generic financial metric is mistaken for structural evidence (revenue/EBITDA/capex all
  downgraded; verified on THYROCARE/MINDACORP/PRECWIRE/NAVINFLUOR/BHARTIARTL).
- ✅ Honest headline is **0–5**; `ts_score` stays **0–100** for V2 (never shows a fabricated
  5/5; THYROCARE no longer 100/100).
- ✅ Source/page/publication-date provenance preserved.
- ✅ No future-data leakage (`_within_cutoff`, unchanged).
- ✅ AI Research Center (both UIs) matches the validated `ResearchProfile`.
- ✅ Conviction V2 receives **validated** evidence only (validation happens before persistence).

## Safety / scope

- **Not modified:** Conviction V2, Discovery Funnel, Portfolio Filter, Outcome Engine,
  VIVEK, OUR, Kronos. `ts_score` remains the 0–100 V2 input (`ge=0, le=100`).
- **Downgrade-only:** the validator can only turn YES/NO → UNKNOWN, so it is structurally
  incapable of inflating scores or "optimising for more YES".
- **Not committed** (per instruction).

## Known limitations / follow-ups

- Keyword/veto heuristics are conservative by design (prefer UNKNOWN). A few genuinely
  borderline first-party statements (e.g. Airtel's "large addressable opportunity") are
  demoted to UNKNOWN rather than SUPPORTING — acceptable per "prefer UNKNOWN over weak
  inference", but a future pass could add a curated SUPPORTING tier for such phrasings.
- NETWEB / SYRMA / AVALON need a live NIM run to produce BEFORE/AFTER on real data.
