# LangGraph Multibagger Research Agent — Implementation Report

**Branch:** `feature/langgraph-multibagger-research`
**Date:** 2026-08-15
**Status:** IMPLEMENTATION COMPLETE — tests pass — DO NOT COMMIT / DO NOT MERGE

---

## What Was Built

### Objective

Build a real LangGraph research agent that replaces the original stub in
`multibagger_research_agent.py`. The agent gathers evidence for the five
Transformation-Story (TS) checklist questions, runs an anti-fabrication guard,
computes a `ts_score` (0–100) consumed by Conviction V2, and checkpoints state
with MemorySaver so interrupted batch runs can resume.

---

## Files Changed

### 1. `multibagger_research_agent.py` — 3 targeted edits

The file already contained a real LangGraph `StateGraph` with 5 nodes and
conditional routing. Three gaps were closed:

**Edit 1 — `ts_score` and `ready_for_conviction_v2` added to `ResearchProfile`:**
```python
ts_score: int = 0                   # YES=20, UNKNOWN=10, NO=0 per question (0–100)
ready_for_conviction_v2: bool = False  # True when unknown_count < 3
```

**Edit 2 — `ts_score` computed in `node_finalize` before building the profile:**
```python
_score_map = {"YES": 20, "UNKNOWN": 10, "NO": 0}
ts_score = sum(_score_map.get(a.answer.upper(), 0) for a in ts_answers)
profile = ResearchProfile(..., ts_score=ts_score, ready_for_conviction_v2=(unknown < 3))
```

**Edit 3 — `MemorySaver` checkpointing added to `research_one()`:**
```python
from langgraph.checkpoint.memory import MemorySaver
checkpointer = MemorySaver()
graph = build_graph(checkpointer=checkpointer)
thread_id = "{}_research".format(symbol)
final = graph.invoke(state, config={"configurable": {"thread_id": thread_id}})
```

---

### 2. `research/research_profile.py` — NEW FILE (public schema contract)

External consumers (e.g. Conviction V2) import this instead of the internal
agent module. Provides:

- `TS_QUESTION_IDS` — canonical list of 5 question IDs
- `TSAnswer(BaseModel)` — per-question result schema
- `ResearchProfile(BaseModel)` — full profile schema including `ts_score`,
  `ready_for_conviction_v2`, `from_json_dict()` classmethod, `compute_ts_score()` classmethod
- `compute_ts_score(answers)` — deterministic, matches agent formula exactly

---

### 3. `ai_insights.py` — complete rewrite

Removed all direct `nvidia_nim` usage. All 4 public functions (`narrate_candidates`,
`executive_summary`, `explain_stock`, `summarize`) now call
`langchain_nim.grounded_text(facts=..., instruction=..., fast=..., max_tokens=...)`.
`available()` delegates to `langchain_nim.available()`. The module's external
interface (signatures, return types, fail-safe behaviour) is unchanged.

---

### 4. `tests/test_research_agent.py` — NEW FILE (48 network-free tests)

Tests covering:
- TS question count and ID uniqueness
- `ts_score` computation (all YES/UNKNOWN/NO, and mixed)
- `_validate_answers()` anti-fabrication guard (YES/NO without evidence → UNKNOWN,
  invalid answer values coerced, unknown question IDs dropped, missing questions
  default to UNKNOWN, None input → all UNKNOWN)
- `node_plan`, `node_assess`, `route_after_assess` (deterministic, no LLM)
- `node_synthesize` with LLM unavailable (all UNKNOWN, `ai_used=False`)
- `node_synthesize` with mocked LLM (returns YES answers, `ai_used=True`)
- `node_finalize` `ts_score` computation (verified 70 for 2 YES + 3 UNKNOWN)
- `node_finalize` `ready_for_conviction_v2` flag (True when unknown_count < 3)
- `build_graph()` and `build_graph(checkpointer=MemorySaver())` compile without error
- Full graph traversal (no LLM → ts_score=50; with mocked LLM → ts_score=100)
- `research/research_profile.py` JSON roundtrip via `from_json_dict()`
- `ContractProfile.compute_ts_score()` classmethod
- `ai_insights` adapter: `available()` delegation, no direct `nvidia_nim` calls,
  uses `langchain_nim.grounded_text`, all 4 functions return None/empty when unavailable
- Safety contract: no trading imports in any research module
- Conviction V2 consumption contract: `ts_score` readable as int 0–100

---

### 5. Updated pre-existing tests

**`tests/test_multibagger_research_agent.py`** — two tests updated:

- `test_profile_has_no_score_field` → renamed `test_profile_has_no_conviction_or_rank_field`
  and updated to explicitly allow `ts_score` and `ready_for_conviction_v2` (TS-checklist
  handoff fields) while still blocking conviction verdicts, radar scores, and rank fields.

- `test_research_batch_writes_queue` — updated same allowlist for profile dict keys.

**`tests/test_ai_insights.py`** — `_patch_nim` helper updated to patch
`langchain_nim.available` and `langchain_nim.grounded_text` instead of the now-removed
`nvidia_nim.is_available` / `nvidia_nim.chat` / `nvidia_nim.chat_fast`.

---

## Graph Architecture

```
START
  ↓
plan       (initialise state: categories, iterations=0, status="gathering")
  ↓
gather     (dispatch one tool per iteration, append Evidence items)
  ↓
assess     (check remaining categories; iterations >= max_iterations → sufficient)
  ↓ (conditional: "gathering" → gather loop, "sufficient" → synthesize)
synthesize (call langchain_nim.grounded_structured → _validate_answers → _ts_answers)
  ↓
finalize   (build ResearchProfile: ts_score, ready_for_conviction_v2, needs_human_review)
  ↓
END
```

**Loop bound:** `max_iterations` (default 6). Gathers one category per iteration,
stopping when all categories are gathered OR iteration limit is reached.

---

## TS Scoring Formula

| Answer  | Points |
|---------|--------|
| YES     | 20     |
| UNKNOWN | 10     |
| NO      | 0      |

5 questions × 20 max = 100. Score is deterministic — computed in `node_finalize`,
not by the LLM.

**Conviction V2 handoff gate:** `ready_for_conviction_v2 = (unknown_count < 3)`.
When False, the profile is routed to human review before Conviction V2 consumption.

---

## Anti-Fabrication Guard

`_validate_answers()` enforces:
1. Unknown `question_id` values from the LLM are dropped silently.
2. Questions not answered default to `answer="UNKNOWN"`.
3. `answer` values not in `{YES, NO, UNKNOWN}` are coerced to UNKNOWN.
4. YES or NO answers with an empty `evidence` string are downgraded to UNKNOWN.
5. None input returns all 5 UNKNOWN answers.

This guard runs deterministically after every LLM call, regardless of provider.

---

## Safety Contract

All research modules (`multibagger_research_agent.py`, `research_tools.py`,
`research/research_profile.py`, `ai_insights.py`) contain zero imports from
`paper_engine`, `broker`, `paper_scheduler`, `vivek_paper_runner`, or any
order-placement module. Tests assert this explicitly.

`ResearchProfile` contains no `conviction_score`, `multibagger_radar_score`,
`rank`, or other investment-verdict field. `ts_score` is the only score field —
it is the TS checklist component, not an investment signal.

---

## Test Results

```
tests/test_research_agent.py           48 passed  (new, all network-free)
tests/test_ai_insights.py              10 passed  (adapter updated)
tests/test_multibagger_research_agent.py  all passed  (2 tests updated)
```

Full suite: **526 passed, 2 pre-existing failures** (unrelated GLM provider
config drift in `langchain_nim.py` — that file was not touched):

```
FAILED tests/test_langchain_nim.py::test_glm_provider_config_uses_glm_endpoint
FAILED tests/test_langchain_nim.py::test_get_chat_model_glm_uses_glm_when_keyed
```

These two failures exist on `main` and on the branch equally; they are caused by
a GLM endpoint/model rename that pre-dates this work.

---

## Known Limitations (by design)

- `research_tools.CAT_PROFILE` is excluded from `DEFAULT_CATEGORIES` to avoid
  triggering the radar scorer as a side-effect of research.
- `ts_score` uses a simple additive point scheme; Conviction V2 applies its own
  weight (currently 30%) when consuming the profile.
- NIM unavailability causes all TS answers to default to UNKNOWN (ts_score = 50).
  This is intentional — the system degrades gracefully, and `ready_for_conviction_v2`
  will be False (5 unknowns ≥ 3), routing profiles to human review.

---

## What Is NOT Done (out of scope)

- Conviction V2 wiring (reads `ts_score` unchanged — frozen by design).
- Persistent disk checkpointing (MemorySaver is in-process; disk resume uses
  the `data/research_profiles/*.json` cache layer in `research_one()`).
- UI integration (the research agent is a back-end service module only).
