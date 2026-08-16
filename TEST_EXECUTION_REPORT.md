# TEST EXECUTION REPORT — NSE AI Terminal V1

**Date:** 2026-08-05 · **Branch:** `main` (`bf06edf`) · **Python:** 3.9.6 · **pytest** on macOS Darwin

---

## Summary

| Metric | Value |
|--------|-------|
| Command | `python3 -m pytest tests/ -v --tb=short` |
| **Total** | **212** |
| Passed | **212** ✅ |
| Failed | 0 |
| Skipped | 0 |
| Errors | 0 |
| Duration | **78.07 s** (0:01:18) |
| Baseline (AGENTS.md) | 212/212 — **MATCH** ✅ |
| Network in tests | None (yfinance mocked) |
| Collection warnings | 0 blocking |

```
======================== 212 passed in 78.07s (0:01:18) ========================
```

Also verified: `python3 -m compileall -q .` → exit 0 (all `.py` byte-compile);
68/68 top-level modules import cleanly.

---

## Test files

| File | Tests | Focus |
|------|-------|-------|
| `tests/test_core.py` | **89** | Risk sizing, indicators, patterns, drawdown, entry/EOD report formatting, position sizing |
| `tests/test_dashboard.py` | **123** | Cached loaders, helper functions, DataFrame Arrow-safety, module API signatures, smoke compile |

---

## Class-level breakdown (all PASS)

### test_core.py (89)
| Class | Tests |
|-------|-------|
| TestFormatEodReport | 9 |
| TestCalculateTrade | 9 |
| TestDrawdownAlertLevels | 7 |
| TestPatternResultDataclass | 6 |
| TestEntryVerdictLogic | 6 |
| TestStageAnalyzer | 5 |
| TestPortfolioRiskCheck | 5 |
| TestEntryZone | 5 |
| TestRelativeStrength | 4 |
| TestFormatEntryReport | 4 |
| TestAtrStop | 4 |
| TestOpportunityFinderPositionSizing | 3 |
| TestCrossoverDetected | 3 |
| TestAddEma / TestAddBollinger / TestAddAdx | 3 each |
| TestSupportStop / TestAddVolume / TestAddRsi / TestAddMacd / TestAddAtr | 2 each |
| (remaining smaller classes) | balance to 89 |

### test_dashboard.py (123)
| Class | Tests |
|-------|-------|
| TestReportModuleSignatures | 28 |
| TestHelperFunctions | 24 |
| TestImports | 19 |
| TestJournalLoaders | 7 |
| TestDrawdownLoader | 7 |
| TestHealthLoader | 5 |
| TestDecisionEngineLoader | 5 |
| TestPortfolioDataFrame | 4 |
| TestOpportunityFinderLoader / TestLearningLoader / TestIpoLoader / TestBreadthLoader | 3 each |
| TestSmokeTest / TestIpoDataFrame / TestHoldingsDataFrame | 2 each |
| TestWeeklyReviewLoader / TestMtmDataFrame / TestJournalLogDataFrame / TestHoldingsAdvisorLoader / TestEntryReportLoader / TestEodReportLoader | 1 each |
| (remaining) | balance to 123 |

Representative passing lines:
```
tests/test_core.py::TestPortfolioRiskCheck::test_total_risk_warning PASSED           [ 11%]
tests/test_dashboard.py::TestSmokeTest::test_all_module_files_compile PASSED          [ 99%]
tests/test_dashboard.py::TestSmokeTest::test_dashboard_compiles PASSED                [100%]
```

---

## Coverage

No coverage tool (`pytest-cov`) is configured in the repo, and none was added (certification is
non-invasive). Coverage was **not measured**. Structural signal instead:

- `TestReportModuleSignatures` (28) pins the public API of every decision/analysis module.
- `TestImports` (19) + `TestSmokeTest` guarantee every module imports and `dashboard.py` compiles.
- `TestHelperFunctions` (24) covers all dashboard formatters (`_inr`, `_pct`, `_age`, regime CSS).
- DataFrame classes assert Arrow-serialization safety (no mixed `str`/`None` columns).

**Gap (from AGENTS.md, confirmed):** there are still **no regression tests** dedicated to the
previously-fixed bugs, and no tests exercise the paper-trading engine (`paper_engine.py`,
`paper_scheduler.py`), broker adapters, or the intraday alert path. This is a coverage blind spot
for the money-path code, though that code was validated manually in Phases 4–7.

---

## Standalone / manual test execution (Phases 4–7)

| Check | Result |
|-------|--------|
| Paper DB `PRAGMA integrity_check` | ok |
| Journal DB `PRAGMA integrity_check` | ok |
| Snapshot indicator sanity (666 rows) | 0 violations |
| `get_top_opportunities_from_snapshot()` | 66 results, 0.03 s |
| BrokerFactory unknown mode | ValueError (expected) |
| Market-open weekend/holiday/after-hours | all correct |
| Missing-DB / corrupt-JSON degradation | graceful (no crash) |
| `check_prod.sh` | exit 0 (on main) |
| `health_check.sh --no-color` | exit 2 CRITICAL — EOD email delivery failure only (see cert report I-2) |

**Not executed** (real side effects on a live box): `automate.py` email commands, `paper_scan`/
`paper_monitor` (place trades), bare `intraday_alert.py` (market-hours alert emails). Validated by
code inspection + safe equivalents.
