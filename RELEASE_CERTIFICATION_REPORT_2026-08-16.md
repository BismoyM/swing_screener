# Release Certification Report — Swing Screener (main)

**Certifier:** Release Regression & Failure Analysis Agent (independent certification)
**Run date/time:** 2026-08-16 · start 06:03:58Z / 11:33:58 IST
**Repo:** `/Users/bismoy.maharana/Documents/Personal/swing_screener`
**Certification mode:** CERTIFY ONLY — no production/test/config/dependency/data code was modified during this regression.

> History preserved: the prior certification (`RELEASE_CERTIFICATION_REPORT.md`, HEAD `bf06edf`, 2026-08-05) is untouched. This file is the 2026-08-16 run.

---

## Build

| Field | Value |
|---|---|
| Branch | `main` |
| HEAD SHA (certified) | `24c58d2` — "Rename product branding back to 'Swing Screener'" |
| Baseline SHA (last known-good, pushed) | `554f0d5` — `origin/main` (previously certified 633-green) |
| Recent work under test | `554f0d5..24c58d2` = `730140b` (docs/reports/dashboard modules) + `24c58d2` (branding rename) |
| Most recent structural merge in ancestry | `85031af` — multibagger research system (already inside the baseline; pushed) |
| Python | 3.9.6 (system `python3`) · pytest · macOS Darwin |
| Working tree during cert | clean except `sector_rotation_history.json` (live app drift) + `.cert_logs/` (this run's raw logs) |

## Change Impact

Net delta `554f0d5..24c58d2`: **33 files changed, 42 insertions(+), 42 deletions(-)**.

| Group | Files | Nature of change | Risk |
|---|---|---|---|
| Branding strings — Python | 13 (`dashboard.py`, `dashboard/app.py`, `main.py`, `screener.py`, `morning_brief.py`, `entry_report.py`, `eod_report.py`, `weekly_review.py`, `health_report.py`, `jobs_provider.py`, `notify.py`, `strategies/__init__.py`, `tests/test_dashboard.py`) | String literals only (docstrings, `page_title`, print/header text) | Negligible |
| Branding strings — docs | 19 markdown files (README, ARCHITECTURE, CHANGELOG, USER_GUIDE, …) | Header/name line only | None (non-executable) |
| Branding strings — config/script | `requirements.txt`, `health_check.sh` | Comment/echo text only | None |

**Objective proof of "name-only":** for every changed `.py` file, the count of added/removed lines that are **not** the branding string (`Swing Screener` / `NSE AI Terminal`) is **0**. No logic, strategy, scoring, schema, serialization, data-pipeline, or API code changed. The only test file touched (`tests/test_dashboard.py`) changed a module docstring, not an assertion.

**Affected suites / blast radius:** `tests/test_dashboard.py` (docstring only). All other suites structurally unaffected. Overall regression risk: **VERY LOW / NEGLIGIBLE.**

## Regression Summary (authoritative run #1)

| Metric | Result |
|---|---:|
| Total collected | 635 |
| Passed | 633 |
| Failed | 0 |
| Skipped | 2 |
| XFailed | 0 |
| Errors | 0 |
| Collection errors | 0 |
| Duration | 85.90s |
| Exit code | 0 |

**Consistency (3 full executions):** Run #1 `633p/2s` (85.9s) · Run #2 `633p/2s` (75.6s) · Run #3 (`-rs`) `633p/2s` (81.2s). Targeted `tests/test_dashboard.py` = `123 passed`. **Identical every time — 0 flakiness.**

## Failure Summary

| ID | Suite | Test | Classification | Severity | Confidence |
|---|---|---|---|---|---|
| — | — | — | **No failures / no errors** | — | — |

There were **zero** test failures and **zero** errors across all runs. See `FAILURE_ANALYSIS_2026-08-16.md`.

## True Regressions

**None.** The only code delta since the known-good baseline is branding string literals (proven above); no code path behaviour changed, and the full suite is green and stable.

## Pre-existing Non-Failures (Skips)

2 skips, both in `tests/test_research_dashboard.py` (lines 121, 133): the optional `streamlit.testing.v1` harness is not importable in this interpreter (`No module named 'streamlit.testing'`). These are **self-guarding conditional skips** — ENVIRONMENT/DEPENDENCY, pre-existing, non-blocking. They cannot be caused by a string rename. See `FAILURE_ANALYSIS_2026-08-16.md` §S1.

## Environment / Infrastructure Findings

- **No collection errors** (635 collected cleanly). The prior "25 collection errors from co-located V2 `backend/tests`" artifact is **gone** — `backend/tests` no longer contains test files on disk, so naive root `pytest` is clean.
- 1 warning: `LangChainPendingDeprecationWarning` from `langgraph/checkpoint/base` (`allowed_objects` default). Third-party deprecation notice — benign, no action required for release.

## Flaky Tests

**None.** 3 identical full runs; reproducibility of the green result = 100%.

## Non-blocking Advisories (out of master's git-tracked scope)

- **V2 FastAPI (separate production app, gitignored — NOT part of master):** process on `127.0.0.1:8000` (PID 59692) is bound but did not answer `/`, `/health`, or `/api/health` within 6s. A second instance on `:8001` answers (HTTP 404 for `/`, i.e. alive). This is informational for the V2 team and **does not affect** master's Streamlit app or the regression suite.
- **Master UI (Streamlit) is healthy:** `:8501` → HTTP 200, `:8502` → HTTP 200.

## Release Decision

# ✅ RELEASE READY

**Reason (evidence-based, not pass-% based):**
1. The entire code delta since the last known-good, previously-certified baseline (`554f0d5`) is **branding string literals only** — objectively 0 non-name lines in any `.py` file.
2. Full regression is **633 passed / 0 failed / 0 errors**, reproduced **identically 3×** (no flakiness), with **0 collection errors**.
3. The 2 skips are pre-existing, self-guarding environment skips for an optional test harness — not failures and unrelated to the change.
4. No P0/P1 (or any severity) regression exists.

Advisory to action separately (non-blocking): investigate the co-located V2 FastAPI `:8000` `/health` non-response — but that app is outside master's certified scope.

---
*Artifacts for this run: `TEST_EXECUTION_REPORT_2026-08-16.md`, `PERFORMANCE_REPORT_2026-08-16.md`, `FAILURE_ANALYSIS_2026-08-16.md`, raw logs in `.cert_logs/`.*
