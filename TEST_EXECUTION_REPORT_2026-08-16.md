# Test Execution Report — Swing Screener (main) — 2026-08-16

**Branch:** `main` · **HEAD:** `24c58d2` · **Baseline:** `554f0d5` (origin/main) · **Python:** 3.9.6 · **pytest** on macOS Darwin
**Mode:** certification only — no code/tests/config/deps modified.

> Prior execution report (`TEST_EXECUTION_REPORT.md`, `bf06edf`, 2026-08-05) preserved; this is the 2026-08-16 run.

---

## Commands executed

### C1 — Test collection (surface discovery)
```
python3 -m pytest --collect-only -q -p no:cacheprovider
```
- Result: **635 tests collected**, **0 collection errors**, 1.28s.

### C2 — Full regression, run #1 (authoritative)
```
python3 -m pytest -q -p no:cacheprovider
```
- Start: 2026-08-16T06:03:58Z · End: 2026-08-16T06:05:27Z · **Duration: 85.90s** (wall 89s incl. startup)
- **Passed: 633 · Failed: 0 · Skipped: 2 · Errors: 0 · Warnings: 1** · Exit code: **0**
- Log: `.cert_logs/regression_20260816_113358.log`

### C3 — Full regression, run #2 (consistency)
```
python3 -m pytest -q -p no:cacheprovider
```
- Start: 2026-08-16T06:06:56Z · End: 2026-08-16T06:08:13Z · **Duration: 75.56s**
- **Passed: 633 · Failed: 0 · Skipped: 2 · Errors: 0** · Exit code: **0**
- Log: `.cert_logs/regression_run2_20260816_113656.log`

### C4 — Full regression, run #3 with skip reasons (`-rs`)
```
python3 -m pytest -rs -q -p no:cacheprovider --no-header
```
- **Passed: 633 · Skipped: 2 · Duration: 81.17s**
- Skip reasons captured (see below). Log: `.cert_logs/skipreport_20260816_113358.log`

### C5 — Targeted validation: branding-changed module
```
python3 -m pytest tests/test_dashboard.py -q -p no:cacheprovider
```
- **123 passed** in 65.39s. (This is the only test module touched by the delta — docstring only.)

### C6 — Running-service liveness (no changes made)
```
curl --max-time 8 http://localhost:8501/   -> HTTP 200   (Streamlit, master UI)
curl --max-time 8 http://localhost:8502/   -> HTTP 200   (Streamlit)
curl --max-time 6 http://localhost:8001/   -> HTTP 404   (V2 FastAPI instance, alive)
curl --max-time 6 http://localhost:8000/health -> no response (V2 FastAPI, out of scope)
```

## Suite-by-suite results (run #1)

All tracked tests live under `tests/` (25 files). No `test_*.py` at repo root; V2 `backend/`/`frontend/` are gitignored and excluded from master's suite (and currently contain no test files on disk). Representative modules and status:

| Module | Status |
|---|---|
| tests/test_dashboard.py (123) | ✅ all passed |
| tests/test_research_dashboard.py | ✅ passed except 2 conditional skips (streamlit.testing harness absent) |
| tests/test_langchain_nim.py | ✅ passed |
| tests/test_morning_sequence.py | ✅ passed |
| tests/test_nifty_constituents.py | ✅ passed |
| tests/test_phase9_morning_section.py | ✅ passed |
| tests/test_vivek_paper_runner.py | ✅ passed |
| tests/test_strategy_center_ui.py | ✅ passed |
| … all remaining tracked suites | ✅ passed |
| **Aggregate** | **633 passed, 2 skipped, 0 failed, 0 errors** |

## Skipped tests (reasons)
```
SKIPPED tests/test_research_dashboard.py:121 — could not import 'streamlit.testing.v1':
        No module named 'streamlit.testing'; 'streamlit' is not a package
SKIPPED tests/test_research_dashboard.py:133 — (same cause)
```
Classification: ENVIRONMENT/DEPENDENCY (optional test harness not importable); pre-existing; non-blocking.

## Warnings
```
LangChainPendingDeprecationWarning — langgraph/checkpoint/base/__init__.py:18
  (default value of `allowed_objects` will change in a future version)
```
Third-party deprecation notice; benign.

## Environment
- Python 3.9.6; pydantic 2.13.4; streamlit 1.50.0; pandas 2.2.2; numpy 2.0.2.
- No `pytest.ini` / `pyproject.toml` / `setup.cfg` / `tox.ini` / `Makefile` / `conftest.py`; no `.github/workflows`; no regression shell scripts → pytest default discovery over `tests/`.
- Raw logs preserved under `.cert_logs/`.
