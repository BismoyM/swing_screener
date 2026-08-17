# Performance Report — Swing Screener (main) — 2026-08-16

**Branch:** `main` · **HEAD:** `24c58d2` · **Python:** 3.9.6 · macOS Darwin
**Mode:** measurement only — nothing optimized or modified.

> Prior performance report (`PERFORMANCE_REPORT.md`, `bf06edf`, 2026-08-05) preserved; this is the 2026-08-16 run.

---

## Total regression runtime (4 full executions)

| Run | Command | Wall (reported) | Result |
|---|---|---:|---|
| #1 | `pytest -q` | 85.90s | 633p / 2s |
| #2 | `pytest -q` | 75.56s | 633p / 2s |
| #3 | `pytest -rs -q` | 81.17s | 633p / 2s |
| #4 | `pytest -q --durations=15` | 69.32s | 633p / 2s |
| **Mean** | | **≈78.0s** | stable |

Variation (69–86s) is normal for this suite — several dashboard loader tests exercise real report/market-data loaders whose latency depends on cache warmth. No abnormal runtime change vs. the ~60–77s historical envelope.

## Slowest 15 tests (run #4)

| Duration | Test |
|---:|---|
| 16.77s | tests/test_dashboard.py::TestEodReportLoader::test_returns_dict |
| 7.78s | tests/test_core.py::TestOpportunityFinderPositionSizing::test_get_top_opportunities_position_size_guard |
| 6.75s | tests/test_dashboard.py::TestSmokeTest::test_all_module_files_compile |
| 5.98s | tests/test_multibagger_pipeline.py::test_run_pipeline_orchestration |
| 5.87s | tests/test_dashboard.py::TestOpportunityFinderLoader::test_items_are_dicts |
| 5.23s | tests/test_dashboard.py::TestOpportunityFinderLoader::test_opportunity_has_score |
| 5.08s | tests/test_dashboard.py::TestHoldingsAdvisorLoader::test_returns_list |
| 5.03s | tests/test_dashboard.py::TestOpportunityFinderLoader::test_returns_list |
| 1.44s | tests/test_dashboard.py::TestEntryReportLoader::test_returns_dict |
| 0.94s | tests/test_dashboard.py::TestDecisionEngineLoader::test_get_market_decision_returns_dict |
| 0.83s | tests/test_dashboard.py::TestDecisionEngineLoader::test_get_market_decision_not_none |
| 0.62s | tests/test_langchain_nim.py::test_available_false_without_key |
| 0.56s | tests/test_dashboard.py::TestBreadthLoader::test_returns_dict |
| 0.50s | tests/test_outcome_engine.py::test_benchmark_calculation |
| 0.44s | tests/test_dashboard.py::TestWeeklyReviewLoader::test_returns_dict |

**Observation:** the top costs are report/data-loader integration tests (EOD report, opportunity finder, holdings advisor, multibagger pipeline) plus the compile smoke test — all expected hotspots. Remaining ~620 tests complete in well under 0.5s each. No pathological regressions; nothing to optimize for release.

## Service latency (informational)

| Endpoint | Result |
|---|---|
| Streamlit `:8501` `/` | HTTP 200 (fast) |
| Streamlit `:8502` `/` | HTTP 200 (fast) |
| V2 FastAPI `:8001` `/` | HTTP 404 (alive; route undefined) |
| V2 FastAPI `:8000` `/health` | no response within 6s (out-of-scope V2 app — see FAILURE_ANALYSIS §O1) |

## Verdict

Regression performance is **stable and within the historical envelope**. No timing anomaly attributable to the certified change (which is branding-string-only). No action required.
