# AI Research Agent — Evidence-Quality Audit (Phase 1 + 2)

**Scope:** trace how the Multibagger AI Research Agent arrives at each Transformation-Story
(TS) answer, and audit whether the evidence actually supports the answer.
**Constraint:** trace/audit only — Conviction V2, Discovery Funnel, Portfolio Filter,
Outcome Engine, VIVEK/OUR/Kronos are **not** touched. The model was **not** tuned to
produce more YES.

---

## Phase 1 — the current agent, traced

### Files in the workflow
| File | Role |
|---|---|
| `multibagger_research_agent.py` | THE LangGraph agent (nodes, TS parser, guard, scoring) |
| `research/research_profile.py` | V2-facing schema (`ts_score` 0–100 contract) |
| `research_tools.py` | read-only tool wrappers (financials/price/news/sector/filings/disclosure) |
| `research_disclosures.py` | BSE/NSE concall + investor-presentation evidence, **point-in-time gated** |
| `langchain_nim.py` | NIM adapter (`grounded_structured`, 8B fast model) |
| `tab_research_agent.py` | Streamlit "AI Research Center" |
| `nse-ai-terminal/backend/live_bridge.py` + `frontend/src/pages/ResearchAgent.jsx` | React terminal Research Agent |

### Node order (LangGraph `StateGraph`)
```
plan → gather (loops categories) → assess → route_after_assess
     → synthesize (NIM)          → finalize → END
```
- **plan/gather/assess** collect deterministic `Evidence` items via `research_tools`
  (financials, price, news, sector, filings) plus, when `use_disclosures=True`, concall /
  investor-presentation excerpts from `research_disclosures` (each carries a real `source`
  label + `page`, and is filtered by `_within_cutoff` for point-in-time safety).
- **synthesize** sends `_facts_text()` + `_synthesis_instruction()` to NIM
  (`grounded_structured(fast=True, timeout=90, temperature=0.0)`, retried 3×) → `_LLMAnswerSet`.
  If NIM is unavailable → every TS answer defaults to UNKNOWN.
- **finalize** builds the `ResearchProfile`, computes `ts_score` and the human-review gate.

### TS answer parser + guard — `_validate_answers()`
Before the fix this was the ONLY guard. It:
- dropped unknown ids, filled missing questions with UNKNOWN, coerced enums,
- **downgraded a YES/NO to UNKNOWN only when the evidence _text_ was empty**,
- grounded `source`/`source_page` in real evidence provenance.

**It never checked whether the evidence actually supported the specific question.** Any
non-empty sentence — including generic revenue/EBITDA/margin growth or generic capex —
passed a YES straight through.

### Scoring — `node_finalize()`
```
ts_score = YES×20 + UNKNOWN×10 + NO×0        (0–100, consumed by Conviction V2)
needs_human_review = unknown≥3 or no core data or ts_score≥60
ready_for_conviction_v2 = unknown < 3
```
Because UNKNOWN is worth 10, even an all-UNKNOWN profile scores 50/100, and five weak YES
score a fabricated **100/100**.

### UI overclaim
- `live_bridge.py` hard-coded *"Every claim is cited to concall/filing sources"* into the
  verdict summary and displayed **`{ts_score}/100`** as the headline — even when
  `coverage.filings = false` and the YES answers were backed by generic financials.
- `coverage` reflects category **availability**, not whether a source was **used** by a
  surviving YES.

---

## Phase 2 — per-TS evidence audit (flagship example: THYROCARE)

Stored profile before the fix: **TS1–TS5 all YES → ts_score 100/100**, `coverage.filings=false`.

| TS | Question | Cited evidence (from the profile) | Verdict | Classification |
|---|---|---|---|---|
| TS1 | New growth engine? | "…what **segments we are entering into**… overall **launch** plan…" (Concall 2026-05-14) | **DIRECT** | first-party statement of a new specialty **segment launch** → legitimately YES |
| TS2 | Capacity / order-book / customer expansion? | "Total **capitalization** during the year is around INR35 crores…" (Concall) | **WEAK** | generic capex, no capacity/order/customer link → **UNKNOWN** |
| TS3 | Structurally larger opportunity? | "India with one of the highest **burdens of genetic disorders**… **structurally underpenetrated** opportunity" (Concall) | **DIRECT** | first-party structural-demand / TAM statement → legitimately YES |
| TS4 | Durable rather than cyclical? | "Our **EBITDA margin** for the quarter was 32.2%, with **EBITDA growing 34% YoY**" (Concall) | **WEAK** | single-period cyclical metric — does **not** establish durability → **UNKNOWN** |
| TS5 | Credible path to larger earnings? | **identical** "EBITDA growing 34% YoY" sentence | **WEAK** | historical metric, no forward pathway → **UNKNOWN**; also **evidence reuse** (same sentence as TS4) |

**Root causes**
1. **No QUESTION → EVIDENCE fit check.** Generic financial *outcomes* (revenue/EPS/EBITDA/
   PAT/margin growth) and generic capex were accepted as structural proof.
2. **Evidence reuse.** One sentence ("EBITDA grew 34%") justified two different YES answers
   (TS4 and TS5).
3. **Scoring inflation.** UNKNOWN=10 and five weak YES = 100/100.
4. **UI overclaim.** "Every claim is cited to concall/filing sources" was hard-coded even
   when no filing evidence was used, and the headline led with `/100`.
5. **No `evidence_quality` / `reasoning` / `publication_date`; `confidence` came from the
   model, not from evidence strength.**

The audit confirmed the same failure pattern on other stored profiles — e.g. **PRECWIRE**
answered TS2 and TS5 **YES while its own evidence sentence literally said "No specific …
mentioned in the facts."**, and **MINDACORP** answered TS2 YES citing *"highest ever revenue"*
(a pure financial outcome).

**Already correct (left untouched):** point-in-time safety —
`research_disclosures._within_cutoff` excludes unknown-dated and future-dated documents
(`pub_date <= cutoff`), so current research cannot leak future disclosures.

The remediation is in **AI_RESEARCH_AGENT_EVIDENCE_FIX_REPORT.md**.
