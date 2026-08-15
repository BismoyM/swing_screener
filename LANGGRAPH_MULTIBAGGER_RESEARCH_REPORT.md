# LangGraph Multibagger Research Agent — Implementation Report

**Branch:** `feature/langgraph-multibagger-research` (uncommitted — left in working tree for manual review)
**Status:** Implemented + fully tested, network-free. **Not committed.**

---

## 1. Purpose & position in the pipeline

The agent automates the tedious *"research this company, gather evidence, revisit
if incomplete, hand a clean research profile to Conviction V2"* loop. It sits
**between** the Discovery Funnel and Conviction V2:

```
1,500+ stocks
   -> Discovery Funnel          (unchanged)
   -> 50-100 candidates
   -> LangGraph Research Agent  (THIS: gather + structure qualitative evidence)
   -> research_queue.json
   -> Conviction V2             (unchanged — does the scoring)
   -> Top 10 -> Portfolio Filter -> Top 5-7
```

**Hard architectural rule honoured throughout:**

> **LangChain orchestrates · LangGraph controls the loop · NIM/GLM reasons ·
> deterministic Python computes.**
> No AI component reads, writes, or influences any trading score, rank,
> threshold, or decision.

The agent **structures evidence**; it **does not score**. There is deliberately
**no conviction/score field anywhere** in its output (`ResearchProfile`).

---

## 2. Files

| File | Type | Role |
|---|---|---|
| `multibagger_research_agent.py` | NEW | The LangGraph agent: state machine, 5 TS questions, grounded synthesis, anti-fabrication guard, disk-resume, batch export, CLI. |
| `research_tools.py` | NEW | Read-only research tools reusing existing providers. Fabrication-safe. Kept **separate** from `langchain_tools.py` (regression tools) per directive. |
| `langchain_nim.py` | MOD | Shared model adapter — now **provider-pluggable** (NIM default, GLM opt-in, fail-safe fallback). |
| `tests/test_multibagger_research_agent.py` | NEW | 26 network-free tests. |
| `tests/test_langchain_nim.py` | MOD | +9 GLM-provider tests (28 total); dict-cache fixture fix. |
| `requirements.txt` | MOD | +`langgraph>=0.6,<0.7`. |

`langchain_nim.py` remains the **single** model layer shared by both the
regression monitor and this research agent — no second NIM client was created.

---

## 3. The graph

```
        START
          |
        plan                     initialise state, choose categories
          |
        gather  <-------+        fetch the NEXT ungathered category
          |             |
        assess ---------+        more categories AND under iteration cap? -> gather
          |  (sufficient)
      synthesize                 NIM/GLM answers the 5 TS questions from FACTS only
          |
       finalize                  build ResearchProfile, coverage, needs_human flag
          |
         END
```

### Nodes

| Node | Deterministic? | What it does |
|---|---|---|
| `node_plan` | yes | Sets `categories`, empties `gathered`/`evidence`, `iterations=0`, `max_iterations` (default 6), `status="gathering"`. |
| `node_gather` | yes | Fetches the **next single** ungathered category via a read-only tool; appends explicit, tagged `Evidence`; `iterations += 1`. Models the evidence loop. |
| `node_assess` | yes | `status="sufficient"` when the queue is exhausted **or** `iterations >= max_iterations`; else `"gathering"`. This is the loop's safety valve. |
| `route_after_assess` | yes | Conditional edge: `"sufficient" -> synthesize`, else `-> gather`. |
| `node_synthesize` | **AI** | If `langchain_nim.available()`, calls `grounded_structured(...)` to fill `_LLMAnswerSet` from the gathered FACTS; then `_validate_answers` applies deterministic guards. If NIM/GLM is down or returns nothing, every answer degrades to `UNKNOWN`. |
| `node_finalize` | yes | Computes `coverage`/`provenance` per category, `unknown_count`, `needs_human_review`; emits the `ResearchProfile` (no score field). |

### State (`ResearchState`, TypedDict)

`symbol, company, categories, gathered, evidence, iterations, max_iterations,
status, ai_used, profile, notes`. Nodes return partial-state dicts; list/dict
channels are read-append-return (no reducers needed on LangGraph 0.6.11).

---

## 4. Read-only research tools (`research_tools.py`)

All reuse **existing** project providers/caches. Each returns a uniform
`{"available": bool, "source": str, "data": {...}, "note": str}` and is
**fabrication-safe** — on any missing data/error it returns `available=False`
rather than inventing numbers.

| Tool | Provider reused | Notes |
|---|---|---|
| `get_financials` | `fetch.get_fundamentals` | ROE/ROCE/D-E/EPS & revenue growth/PE/market cap. No scoring. |
| `get_price_context` | `market_data.get_candles[_with_source]` | 3M/6M/12M returns, 52w high/low, % from high. |
| `get_news` | `news_client.get_stock_news` + `news_sentiment_summary` | Headlines are `VERIFIED_FACT`; the keyword sentiment flag is tagged `INFERENCE`. |
| `get_filings` | `nse_data.get_corporate_actions` | Corporate actions proxy (dividends/splits/board meetings). Honestly **not** full regulatory filings/concalls. |
| `get_sector_context` | `config.SECTOR_MAP` / fundamentals | Sector + industry classification. |
| `get_company_profile` | `services.multibagger_service.build_company_profile` | **OPT-IN only** (see §6). Factual fields only; all `score_*` keys dropped. |

No unrestricted shell tool is ever exposed. `build_research_tools()` also wraps
these as LangChain `StructuredTool`s for future tool-calling use.

---

## 5. The five Transformation-Story (TS) questions

Fixed ids, asked for every candidate:

1. `new_growth_engine` — Is there a new growth engine?
2. `expansion` — Capacity / order-book / customer expansion?
3. `structurally_larger_opportunity` — Is the addressable opportunity structurally larger?
4. `durable_vs_cyclical` — Is the growth durable rather than cyclical?
5. `path_to_larger_earnings` — Credible path to materially larger earnings?

Each answer: `YES / NO / UNKNOWN` + evidence quote + source label + confidence.

---

## 6. Conviction-V2-score avoidance (design decision)

`build_company_profile()` runs the existing radar scorer
(`research.radar_scorer.finalize_profile`) **as a byproduct**. To literally honour
*"do NOT calculate or modify the Conviction V2 score"*:

- `get_company_profile` is **excluded** from `DEFAULT_CATEGORIES`. A normal run
  touches only financials/price/news/sector/filings — **none compute any score.**
- The tool is opt-in, returns **factual fields only**, and defensively drops every
  `score_*` / `multibagger_radar_score` / `radar_classification` key.
- `ResearchProfile` has **no** score/conviction/rank field (asserted by test).

---

## 7. Anti-fabrication guardrails

Multiple layers, all deterministic and tested:

1. **Grounding system prompt** (`langchain_nim.GROUNDING_SYSTEM`) — answer only
   from supplied facts; never invent; no advice/recommendations.
2. **Explicit fact typing** — evidence tagged `VERIFIED_FACT` / `INFERENCE` /
   `UNKNOWN`; only non-UNKNOWN facts are fed to the model.
3. **`_validate_answers` guard** — unknown question_ids dropped; missing questions
   default to `UNKNOWN`; a `YES/NO` with **empty evidence text** is downgraded to
   `UNKNOWN`+low confidence; enums coerced to the allowed set.
4. **Fail-safe** — NIM/GLM unavailable or bad output ⇒ all answers `UNKNOWN`,
   `ai_used=False`, `needs_human_review=True`.

---

## 8. NIM / GLM integration (pluggable model layer)

`langchain_nim.py` is now provider-aware while keeping **NIM as the default**:

- `PROVIDER_NIM="nim"` (default), `PROVIDER_GLM="glm"` (optional).
- `resolve_provider()` returns `"glm"` **only** when explicitly requested **and**
  a `credentials.GLM_KEY` is present; otherwise falls back to `"nim"`.
- `get_chat_model(provider=...)` builds the right OpenAI-compatible `ChatOpenAI`
  (NIM or GLM base_url/model); GLM requests **degrade gracefully to NIM** when no
  GLM key exists.
- `available(provider=...)` reports the **raw** requested provider (per-provider
  dict cache), so `available("glm")` truly answers "is GLM usable?".
- GLM config overridable via optional `credentials.GLM_BASE_URL/GLM_DEFAULT_MODEL/
  GLM_FAST_MODEL`. Defaults: `https://open.bigmodel.cn/api/paas/v4/`,
  `glm-4-plus` / `glm-4-flash`.
- Env override `LC_MODEL_PROVIDER=glm` selects GLM globally (still key-gated).

No GLM key is configured today, so the system runs on NIM exactly as before.

---

## 9. Retry / iteration limits & checkpointing

- **Iteration cap:** `max_iterations` (default 6) bounds the gather loop; with 5
  default categories the loop terminates when the queue empties (≤5 iterations).
  A lower cap (e.g. 2) forces early "sufficient" — tested.
- **NIM retries:** 0 (fail-fast) with a 25s timeout, inherited from `nvidia_nim`.
- **Graph-level checkpointing:** `build_graph(checkpointer=MemorySaver(),
  interrupt_before=["synthesize"])` pauses before synthesis; `get_state(cfg).next
  == ("synthesize",)`; `invoke(None, cfg)` resumes to completion — tested.
- **Batch-level resume:** `research_one` reads/writes
  `data/research_profiles/<SYMBOL>.json`; an interrupted `research_batch` skips
  already-cached candidates on restart. `research_batch` writes
  `research_queue.json` (consumed by Conviction V2 downstream).

---

## 10. Example (deterministic dry-run, NIM off)

Input `FOO` with financials+price available, news/sector/filings empty, NIM
unavailable:

```
symbol       : FOO
company      : Foo Ltd
ai_used      : False
coverage     : {financials: True, price: True, news: False, sector: False, filings: False}
ts answers   : all 5 -> UNKNOWN         (NIM down => honest UNKNOWN, no fabrication)
unknown_count: 5 / 5
needs_human  : True
has score?   : False                    (no score field exists)
evidence     : 7 tagged items
```

With NIM available and grounded on those same facts, supported questions become
`YES/NO` with an evidence quote + source; unsupported ones stay `UNKNOWN`.

---

## 11. Tests

**`tests/test_multibagger_research_agent.py` — 26 tests, network-free** (research
tools monkeypatched with canned dicts; LLM disabled or mocked). Coverage:

- schema/safety: 5 fixed TS questions; **no score field**; profile excluded from
  defaults; **no import** of `paper_engine`/`decision_engine`/`broker`/
  `radar_scorer`/`vivek_paper_runner`/`MIN_SCORE`.
- state machine: plan init; gather consumes one category at a time; assess routes
  back to gather until exhausted; full loop covers all categories.
- iteration limit stops gathering early.
- NIM failure ⇒ all UNKNOWN; NIM returns None ⇒ still UNKNOWN.
- NIM available ⇒ answers applied; **empty-evidence YES downgraded**; bogus id
  dropped + missing defaults to UNKNOWN; bad enums coerced; `_validate_answers(None)`.
- tool exception contained; unknown category safe.
- evidence tagging: UNKNOWN when unavailable, VERIFIED for financials, sentiment
  flag = INFERENCE.
- checkpoint interrupt + resume (MemorySaver); disk cache resume; `no-cache`
  bypasses disk.
- batch writes `research_queue.json`; batch survives a single-symbol failure.

**`tests/test_langchain_nim.py` — +9 GLM tests (28 total):** NIM default; GLM key
absent ⇒ unusable + resolves to NIM; GLM resolves/available when keyed;
per-provider cache; GLM provider config endpoint/models; GLM `get_chat_model`
falls back to NIM without key and uses GLM when keyed.

**Full regression:** `480 passed` (445 prior + 9 GLM + 26 agent) in ~166s. One
benign warning originates inside the LangGraph library's own serializer
(`allowed_objects` pending-deprecation), not this code.

---

## 12. Known limitations

- **`get_filings` is a corporate-actions proxy**, not full regulatory
  filings/concalls — the closest read-only source in the repo. Documented, not
  fabricated.
- **Evidence breadth** is bounded by existing providers (yfinance fundamentals,
  candles, keyword news sentiment). Qualitative depth depends on NIM/GLM quality.
- **No live smoke test** was run — the NIM key was exposed in chat and must be
  rotated first (see below). All tests are deliberately network-free.
- **`needs_human_review`** is a simple heuristic (`unknown_count >= 3` or no core
  data), intended to route ambiguous candidates to a human, not to score them.
- Graph-level `MemorySaver` is in-process; cross-process resume relies on the
  disk profile cache.

---

## 13. Safety / git

- No trading module modified: VIVEK, OUR, `paper_engine`, broker, `MIN_SCORE`,
  Conviction V2 scoring, Discovery Funnel scoring — all untouched.
- No secrets in any new/modified file (scanned). `credentials.py` stays
  untracked/gitignored and **must not be committed**.
- **Not committed** — per standing instruction, the diff is left in the working
  tree on `feature/langgraph-multibagger-research` for manual review.

**Action required (user):** rotate the NVIDIA NIM key at build.nvidia.com — it was
exposed in chat earlier. GLM stays dormant until a `GLM_KEY` is added to
`credentials.py`.
