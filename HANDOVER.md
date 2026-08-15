# Handover — LangGraph Multibagger Research Agent

**Branch:** `feature/langgraph-multibagger-research`  
**Date:** 2026-08-15  
**Tests:** 528 passed, 2 pre-existing GLM failures (unrelated)  
**Status:** Implementation complete. Validated. NOT committed. NOT merged.

---

## What Was Built

A real LangGraph research agent (`multibagger_research_agent.py`) that:

1. Gathers evidence for a stock from `research_tools` (financials, price, news, sector, filings)
2. Runs the evidence through NIM (8B LLM) to answer the 5 Transformation-Story (TS) questions
3. Applies an anti-fabrication guard — YES/NO without evidence text is downgraded to UNKNOWN
4. Computes `ts_score` (0–100) and `ready_for_conviction_v2` flag
5. Checkpoints state with `MemorySaver` so interrupted batch runs can resume

The agent does **not** touch Conviction V2. It produces a `ResearchProfile` JSON that Conviction V2 will read when wired in a future step.

---

## TS Scoring

| Answer  | Points |
|---------|--------|
| YES     | 20     |
| UNKNOWN | 10     |
| NO      | 0      |

5 questions × 20 max = 100. `ready_for_conviction_v2 = (unknown_count < 3)`.

---

## Files Changed on This Branch

| File | Change |
|---|---|
| `multibagger_research_agent.py` | Added `ts_score`, `ready_for_conviction_v2` to `ResearchProfile`; computed in `node_finalize`; MemorySaver checkpointing in `research_one()`; `node_synthesize` now uses `fast=True, timeout=90.0` |
| `research/research_profile.py` | NEW — public schema contract for Conviction V2 to import |
| `ai_insights.py` | Complete rewrite — removed direct `nvidia_nim` calls; all calls go through `langchain_nim` |
| `tests/test_research_agent.py` | NEW — 48 network-free tests |
| `tests/test_multibagger_research_agent.py` | 2 tests updated (ts_score allowlist) |
| `tests/test_ai_insights.py` | `_patch_nim` helper updated to patch `langchain_nim` instead of `nvidia_nim` |
| `LANGGRAPH_MULTIBAGGER_RESEARCH_IMPLEMENTATION_REPORT.md` | NEW — full implementation record |
| `_validate_agent_output.py` | NEW (temp) — validation script, do not commit |

---

## Validation Results (live run on 6 real stocks)

Stocks: DIXON, POLYCAB, IRFC, TATAPOWER, CDSL, RAJESHEXPO

**What worked:**
- NIM connected and responded (8B model, ~4–6s per call)
- Anti-hallucination held: LLM said "No specific information" rather than inventing answers
- CDSL TS4: correctly answered NO — EPS growth (TTM): -19.9% — grounded and accurate

**What was found (human review):**
1. All 6 stocks returned 4–5 UNKNOWNS. Root cause: the data layer only provides 5 financial ratios + news headlines. This is insufficient for TS1/2/3/5 which require knowing the growth driver, what's expanding, and whether the opportunity is structural.
2. DIXON TS4 produced a YES in one run (evidence: EPS growth 154.6%). This is **weak evidence** — high EPS growth ≠ durable growth. The anti-fabrication guard passed it (has evidence text) but the evidence does not logically answer "durable vs cyclical." This is the one false-positive case.
3. The `ready_for_conviction_v2` gate is working correctly — all 6 profiles had `ready=False` (5 unknowns ≥ 3), all route to human review.

---

## NIM / Timeout Notes

- `fast=False` (70B model, `meta/llama-3.3-70b-instruct`) consistently times out on the NIM endpoint
- `fast=True` (8B model, `meta/llama-3.1-8b-instruct`) responds in ~4–6 seconds
- `node_synthesize` now explicitly passes `fast=True, timeout=90.0`
- NIM requires VPN to be OFF on this machine — VPN blocks the NIM endpoint

---

## Pre-existing Test Failures (not caused by this branch)

```
FAILED tests/test_langchain_nim.py::test_glm_provider_config_uses_glm_endpoint
FAILED tests/test_langchain_nim.py::test_get_chat_model_glm_uses_glm_when_keyed
```

Root cause: `credentials.py` overrides `GLM_BASE_URL` and `GLM_DEFAULT_MODEL` with OpenRouter values; tests assert the module-level constants. Pre-dates this branch. Neither file was touched here.

---

## What Needs to Happen Next (in priority order)

### 1. Earnings call transcript layer (highest ROI)

The biggest data gap. Without transcript content, TS1 ("new growth engine"), TS2 ("expansion"), and TS5 ("path to larger earnings") cannot be answered from public yfinance data alone.

**Plan:**
- Fetch concall PDFs from BSE announcements (`https://www.bseindia.com/corporates/ann.html`)
- Extract text with `pdfplumber` or `pymupdf`
- Add `research_tools.get_concall_transcript(symbol)` returning `{"available": True, "data": {"text": "..."}, "source": "BSE concall PDF"}`
- Add `CAT_CONCALL` to `DEFAULT_CATEGORIES` in `multibagger_research_agent.py`
- The existing LangGraph evidence pipeline picks it up automatically

**Expected outcome:** TS1/2/5 will have substantive evidence to reason over; UNKNOWN rate drops significantly.

### 2. Multi-year financial trend (low effort, good durability signal)

yfinance already has 5-year financials via `yf.Ticker.financials`. Currently only TTM ratios are extracted.

**Plan:** In `research_tools.get_financials()`, add year-over-year revenue, EBITDA, and PAT trend for last 4 years. This directly answers TS4 ("durable vs cyclical") — a stock with 3 consecutive years of accelerating revenue is structurally more durable than one with a single high-growth TTM.

### 3. Wire Conviction V2 to consume `ts_score`

`research/research_profile.py` is the public contract. Conviction V2 should import `ResearchProfile` from there and read `ts_score` as the TS component (currently weighted at 30% in the V2 formula). Do NOT change Conviction V2 until the data layer gaps above are addressed — feeding 50/100 UNKNOWN scores into V2 adds noise, not signal.

### 4. Persist profiles to disk and build a review UI

`research_one(..., persist=True)` already writes to `data/research_profiles/<SYMBOL>.json`. A simple Streamlit tab reading these files and flagging `needs_human_review=True` profiles for sign-off would close the human-review loop before V2 consumption.

---

## Key Commands

```bash
# Run tests
python3 -m pytest tests/ -q

# Research one stock (live NIM, no persist)
python3 -c "
from multibagger_research_agent import research_one
import research_tools
p = research_one('DIXON', categories=[research_tools.CAT_FINANCIALS, research_tools.CAT_SECTOR, research_tools.CAT_NEWS], use_cache=False, persist=False)
print(p['ts_score'], p['ready_for_conviction_v2'])
for a in p['ts_answers']: print(a['question_id'], a['answer'])
"

# Run full validation (6 stocks, live NIM)
python3 _validate_agent_output.py

# NIM note: disconnect VPN before running live NIM calls
```

---

## Do NOT

- Commit or merge this branch without explicit instruction
- Touch Conviction V2
- Use `fast=False` in `node_synthesize` — the 70B model times out on NIM
- Use `nvidia_nim` directly — all calls go through `langchain_nim`
- Do anything on server 10.128.80.28

---

## Architecture Diagram

```
Discovery Funnel (50–100 candidates)
         ↓
multibagger_research_agent.py (this branch)
  START → plan → gather (loop) → assess → synthesize (NIM 8B) → finalize → END
                                                    ↓
                                           _validate_answers()
                                           (anti-fabrication guard)
                                                    ↓
                                           ResearchProfile
                                           {ts_score, ready_for_conviction_v2}
         ↓
Conviction V2 (UNCHANGED — reads ts_score when wired)
         ↓
Top 10 → Top 5–7
```
