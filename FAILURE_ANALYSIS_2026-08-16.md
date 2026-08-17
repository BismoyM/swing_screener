# Failure Analysis — Swing Screener (main) — 2026-08-16

**Branch:** `main` · **HEAD:** `24c58d2` · **Baseline:** `554f0d5` (origin/main) · **Python:** 3.9.6 · macOS Darwin
**Mode:** certification only — no code/tests/config/deps modified.

---

## Executive result

Across 3 full regression executions (633 passed / 2 skipped each) plus 1 targeted run (123 passed), there were **ZERO test failures and ZERO errors**. There is therefore **no failure inventory** in the traditional sense. Per the mandate, the only non-pass outcomes (2 skips) and the 1 warning are analysed below with the same rigor, including *why* they occur.

## Classification tally

| Classification | Count |
|---|---:|
| TRUE REGRESSION | 0 |
| PRODUCT DEFECT | 0 |
| PRE-EXISTING FAILURE | 0 |
| FLAKY | 0 |
| ENVIRONMENT / INFRASTRUCTURE (skips) | 2 |
| DEPENDENCY | 0 (root cause of the 2 skips) |
| TEST / AUTOMATION DEFECT | 0 |
| TEST DATA / SETUP | 0 |
| EXTERNAL SERVICE | 0 |
| UNKNOWN | 0 |
| **Critical P0/P1** | **0** |

---

## S1 — Skips (2) — `tests/test_research_dashboard.py:121` and `:133`

**Suite:** research dashboard UI · **File:** `tests/test_research_dashboard.py` · **Lines:** 121, 133

**Observed:**
```
SKIPPED — could not import 'streamlit.testing.v1':
          No module named 'streamlit.testing'; 'streamlit' is not a package
```

**Root-cause investigation:** these two tests require Streamlit's `streamlit.testing.v1` app-testing harness. In this interpreter the installed `streamlit` (1.50.0) does not expose an importable `streamlit.testing` submodule in the way the test imports it, so `importorskip`/guarded import yields a **skip**, not a failure. This is a property of the environment's Streamlit packaging, entirely independent of application code.

**Recent-code relationship:** NONE. The certified delta is branding string literals only; it does not touch Streamlit, imports, or these tests' logic. Baseline `554f0d5` exhibited the same 2 skips.

**Rerun results:** Run #1 SKIPPED, Run #2 SKIPPED, Run #3 SKIPPED — reproducibility 100% (deterministic, environment-driven).

**Classification:** ENVIRONMENT / DEPENDENCY (optional test harness not importable).
**Severity:** P3 (non-blocking; tests self-skip by design).
**Confidence:** HIGH.
**Conclusion:** Not a regression, not a defect. No action required for release. (Optional future improvement: install/enable the Streamlit app-testing harness in the test environment to exercise these 2 UI tests.)

---

## W1 — Warning (1) — `LangChainPendingDeprecationWarning` (langgraph)

**Source:** `langgraph/checkpoint/base/__init__.py:18`
**Message:** the default value of `allowed_objects` will change in a future version; pass an explicit value to suppress.

**Root cause:** third-party library (langgraph) forward-deprecation notice emitted at import time. Not raised by repository code and not an assertion/collection issue.

**Classification:** DEPENDENCY (informational deprecation).
**Severity:** P3 (benign).
**Confidence:** HIGH.
**Conclusion:** No test impact. Optional: pin/adjust when upgrading langgraph.

---

## O1 — Out-of-scope observation — V2 FastAPI `:8000` `/health` unresponsive

**Context:** The V2 React/FastAPI app lives in gitignored `backend/`/`frontend/` and is **not part of master's git-tracked suite** (it is a separate production app, intentionally unmerged on `feature/v2-react-fastapi`). During liveness probing:
- `:8000` (PID 59692, bound to `127.0.0.1`) did not answer `/`, `/health`, or `/api/health` within 6s.
- `:8001` answered HTTP 404 on `/` (process alive, route simply not defined).

**Root cause:** UNKNOWN from within cert scope (would require inspecting the running V2 process/logs, which is out of this certification's boundary and not permitted to modify). Possible: the `/health` route differs, the worker is busy/blocked, or that instance is stale.

**Classification:** EXTERNAL/ADJACENT SERVICE observation (out of master scope).
**Severity:** advisory — does not affect master's Streamlit app or the regression suite (both green/healthy).
**Confidence:** HIGH that it is out of scope; UNKNOWN on internal cause.
**Conclusion:** Flagged for the V2 team to investigate separately. It does **not** block master's release decision.

---

## Change-correlation summary

For the only code that changed since baseline (branding strings in 13 `.py` + 19 docs + 2 config/scripts):
- No changed module lies on the code path of any failing test (there are no failing tests).
- `git diff 554f0d5..24c58d2` shows 0 non-name added/removed lines in every `.py` file.
- The single test module touched (`tests/test_dashboard.py`) changed a docstring; its 123 tests pass.

**Verdict:** No failure is attributable to the recent work; the recent work is behaviourally inert (rename only).
