# LangChain–NIM Implementation Report

**Branch:** `feature/langchain-nim-layer` (based on `c3de1d5`)
**Status:** Implemented, tested, **NOT committed** — left in the working tree for manual review per standing instruction.
**Scope:** Introduce LangChain as the orchestration/tool layer **around** the existing NVIDIA NIM model, for the regression-monitoring use case. No trading logic touched.

---

## 1. Design principle

```
Regression / Multibagger / Morning Brief
      ↓
existing deterministic Python facts
      ↓
LangChain      (prompt + tools + output parser)   ← orchestrates
      ↓
NVIDIA NIM     (the model)                          ← reasons
      ↓
structured, grounded response
      ↓
existing deterministic output
```

**LangChain orchestrates. NIM reasons. Deterministic Python computes.**
No component in this layer reads, writes, or influences any score, rank, threshold, or trading decision. Every AI call is **fail-safe**: on missing deps, missing key, network timeout, or unparseable output the helpers return `None`/`False` and the caller falls back to its deterministic path.

---

## 2. Existing NIM architecture (unchanged)

`nvidia_nim.py` remains the single owner of the NIM configuration:
- Endpoint `https://integrate.api.nvidia.com/v1` (OpenAI-compatible).
- Models: `DEFAULT_CHAT_MODEL = meta/llama-3.3-70b-instruct` (reasoning), `FAST_CHAT_MODEL = meta/llama-3.1-8b-instruct` (quick).
- Key read from **gitignored** `credentials.NVIDIA_NIM_KEY` — never hardcoded, never logged.
- Fail-fast: `DEFAULT_TIMEOUT = 25s`, `DEFAULT_RETRIES = 0`.

`ai_insights.py` (direct-NIM narration layer) is **unchanged** by this phase. The LangChain layer is **additive**, reusing `nvidia_nim`'s key-reader, base URL, model IDs and timeout — so there is still exactly one NIM client configuration in the repo.

---

## 3. New LangChain layer

### 3.1 Model adapter — `langchain_nim.py`
- `get_chat_model(fast, temperature, max_tokens, timeout)` → `langchain_openai.ChatOpenAI` pointed at the NIM endpoint, using `nvidia_nim`'s key + models + fail-fast timeout + zero retries. Returns `None` if langchain/openai/key are unavailable.
- `available(force=False)` → cheap, **network-free**, cached boolean (import + key presence). Network failures are handled per-call by the timeout.
- `grounded_text(facts, instruction, fast=True)` → grounded free-text chain `prompt | model | StrOutputParser`. Returns `str` or `None`.
- `grounded_structured(facts, instruction, schema, fast=False)` → grounded structured chain `prompt | model | PydanticOutputParser`. Returns a validated pydantic instance or `None`.
- **Grounding contract** (`GROUNDING_SYSTEM`): use ONLY the supplied facts; never invent numbers/names/paths; no financial advice/price targets; no authority over any score or decision.
- **Privacy:** `LANGCHAIN_TRACING_V2`/`LANGCHAIN_TRACING` forced to `"false"` at import so nothing (including the key) is shipped to LangSmith. `ChatOpenAI` stores the key as a `SecretStr` (not printed in repr).

### 3.2 Structured output
Uses `PydanticOutputParser` (format-instruction based), **not** server-side function-calling. This is model-agnostic and works across NIM models regardless of tool-calling support. Parsing failures are swallowed → `None` (fallback).

### 3.3 Fallback behavior (fail-safe matrix)
| Condition | Result |
|---|---|
| langchain / openai not installed | `available()` False; helpers return `None` |
| NIM key missing/empty | `available()` False; `get_chat_model()` None |
| Network timeout / cold endpoint | call raises → caught → `None` |
| Model returns non-JSON / bad schema | parser raises → caught → `None` |
| Any of the above in `regression_monitor` | deterministic report still produced |

---

## 4. Tools exposed — `langchain_tools.py`

Pure, deterministic functions (no LLM, no trading logic), also wrapped as LangChain `StructuredTool`s via `build_tools()`:

| Tool | Purpose |
|---|---|
| `parse_pytest_summary` | pytest output → pass/fail/error/skip/warning counts, duration, `ok` |
| `extract_failures` | failing/erroring test node ids + one-line reasons |
| `extract_error_types` | distinct exception/error type names present |
| `git_recent_commits` | last N commits (short hash + subject), read-only |
| `git_changed_files` | working-tree changed/untracked files, read-only |

These are the "existing Python facts" the model is allowed to reason over.

---

## 5. Concrete use case — `regression_monitor.py`

Regression logs → deterministic facts (tools) → grounded structured chain (NIM) → `RootCauseReport` (advisory).

- `RootCauseReport` (pydantic): `headline`, `likely_causes[]`, `suspect_areas[]`, `suggested_checks[]`, `confidence`.
- `analyze(pytest_output, use_ai=True, fast=False)` always returns the deterministic report; attaches the AI hypothesis **only when there are failures/errors AND NIM is available**. Fully fail-safe.
- CLI: `python3 -m pytest tests/ -q | python3 regression_monitor.py` (or pass a file). Flags: `--no-ai`, `--fast`.
- The AI reasons about **test** failures only. It never runs, changes, or reads a trading score.

---

## 6. Tests — `tests/test_langchain_nim.py`

**19 tests, network-free.** The NIM model is replaced by langchain-core's `FakeListChatModel`, so the real chain wiring (`prompt | model | parser`) is exercised without any network.

Coverage: deterministic parsing (pass/fail/empty), failure & error-type extraction, git-facts shape, tool names, availability true/false, model-adapter None-without-key, grounded_text (fake model + unavailable), grounded_structured (valid JSON parse / bad JSON → None / unavailable → None), orchestration (deterministic-only, mocked-AI success, AI-failure fallback, skip-AI-when-green), grounding-prompt assertions, and a guard that the layer **does not import** `paper_engine`/`decision_engine`/`broker`/`vivek_paper_runner`/`MIN_SCORE`.

---

## 7. Regression count

- Before this phase: **426 passed**.
- After this phase: **445 passed** (+19), full suite `python3 -m pytest tests/ -q` in ~61s.

---

## 8. Performance

- `available()` is network-free and cached (µs).
- Live end-to-end structured call on the **fast 8B** model completed within the 25s fail-fast budget and correctly tied a `test_market_data` failure to the changed `market_data.py` file (genuine grounding).
- 70B remains available for higher-quality analysis (`--fast` off) but can queue on the free tier; the timeout guarantees graceful fallback.

---

## 9. Known limitations

1. **Small-model fidelity:** the 8B model occasionally mangles an identifier (observed one dropped leading character in a filename). Output is **advisory only** and grounded; it never feeds any decision. Use 70B for higher fidelity.
2. **Not a free agent:** for safety, `regression_monitor` gathers facts deterministically in Python and hands them to a single grounded chain — it does **not** let the LLM autonomously loop over tools. Autonomous tool-calling / state loops are intentionally deferred to the LangGraph phase.
3. **Advisory scope:** the AI diagnoses *test* regressions; it has no visibility into or authority over trading logic, scores, or thresholds by design.
4. **Free-tier latency:** 70B can queue; mitigated by timeout + fast-model default in latency-sensitive paths.

---

## 10. Safety & Git compliance

- **Not modified:** VIVEK, OUR, `paper_engine`, broker, trading logic, `MIN_SCORE`, Conviction V2 scoring, Discovery Funnel scoring.
- **No credentials committed / no keys in logs:** key stays in gitignored `credentials.py`; LangSmith tracing disabled; key held as `SecretStr`.
- **Not committed:** per standing instruction, all changes are left in the working tree on `feature/langchain-nim-layer` for manual review. `master` untouched.

### New / changed files (this phase)
```
NEW  langchain_nim.py
NEW  langchain_tools.py
NEW  regression_monitor.py
NEW  tests/test_langchain_nim.py
NEW  LANGCHAIN_NIM_IMPLEMENTATION_REPORT.md
MOD  requirements.txt   (adds langchain / langchain-core / langchain-openai)
```
All other working-tree changes are pre-existing parallel work (KRONOS, market_data, walkforward, etc.) and are **not** part of this phase.
