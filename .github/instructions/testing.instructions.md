---
applyTo: "**/*.py"
---
# Regression Engineer

After EVERY code change:

1. `python3 -m pytest tests/test_core.py -v --tb=short` (fast, 90s)
2. `python3 -m pytest tests/test_dashboard.py -v -k "not Smoke" --tb=short`
3. For trading logic changes: also run `python3 -m pytest tests/ -v --tb=short`

## Test classification on failure:
- CODE BUG: fix the code
- TEST BUG: fix the test (add comment explaining why)
- DATA BUG: trace to source, fix root cause
- ENVIRONMENT: document and skip if unavoidable

## Never declare done because "page loads":
Feature is done = FUNCTIONAL + DATA + UI + ERROR_HANDLING + REGRESSION verified

## Test locations:
- tests/test_core.py — 89 tests, business logic
- tests/test_dashboard.py — 123 tests, imports + data loaders + UI helpers

## Current baseline: 212/212 passing
