# TEST_SUMMARY.md — Test Suite Analysis

_Analysis of `tests/test_core.py` (918 lines) and `tests/test_dashboard.py` (1099 lines). Tests were read, not executed. ~212 test cases across ~55 test classes._

---

## 1. What is currently tested

### `tests/test_core.py` — pure logic (no network)
| Area | Classes | Coverage |
|------|---------|----------|
| Risk sizing | `TestAtrStop`, `TestSupportStop`, `TestEntryZone`, `TestCalculateTrade`, `TestPortfolioRiskCheck` | Strong — stop math, target ordering, 1% risk, share sizing, invalid-stop `{}`, partial-exit sums, deployment/risk warnings |
| Technical indicators | `TestAddEma/Rsi/Macd/Adx/Atr/Bollinger/Volume`, `TestRelativeStrength`, `TestCrossoverDetected` | Strong — column presence, ranges, RS >1/<1, corrected RS formula, missing-column -> False |
| Drawdown | `TestDrawdownAlertLevels` | Good — NORMAL/CAUTION(3%)/DANGER(7%)/STOP(10%), consecutive-loss counting, empty-DB defaults (sqlite mocked) |
| Patterns | `TestPatternResultDataclass`, `TestStageAnalyzer` | Moderate — dataclass fields/snapshot, stage 0/2/4 classification, None input |
| Reports (format) | `TestFormatEodReport`, `TestEntryVerdictLogic`, `TestFormatEntryReport` | Moderate — output strings contain expected sections/symbols; verdict logic IN ZONE/CHASING/NOT YET/SKIP/EXPIRED/None |
| Opportunity sizing | `TestOpportunityFinderPositionSizing` | Weak — see quality notes (documents a bug scenario, asserts 40% cap) |

### `tests/test_dashboard.py` — loaders, helpers, DataFrame safety
| Area | Classes | Coverage |
|------|---------|----------|
| Imports | `TestImports` (19 tests) | Every dashboard dependency imports; notify guarded |
| Loader smoke | `TestDrawdownLoader`, `TestJournalLoaders`, `TestHealthLoader`, `TestLearningLoader`, `TestDecisionEngineLoader`, `TestBreadthLoader`, `TestIpoLoader`, `TestOpportunityFinderLoader`, `TestEodReportLoader`, `TestEntryReportLoader`, `TestWeeklyReviewLoader`, `TestHoldingsAdvisorLoader` | Type/shape only (dict/list, key presence, ranges) with yfinance mocked |
| Dashboard helpers | `TestHelperFunctions` | `_inr`, `_pct`, `_age`, `_regime_css_class` — good edge coverage (None, zero, large +/-, invalid) |
| DataFrame Arrow-safety | `TestPortfolioDataFrame`, `TestHoldingsDataFrame`, `TestMtmDataFrame`, `TestIpoDataFrame`, `TestJournalLogDataFrame` | Good — asserts string columns are object dtype, None coerced to placeholder (prevents Arrow crashes) |
| Signatures | `TestReportModuleSignatures` (28 tests) | Confirms required params exist (e.g. `get_capital_allocation` has `holdings_deployed`) |
| Smoke | `TestSmokeTest` | `dashboard.py` compiles; all root `.py` compile |

---

## 2. What is NOT tested (gaps)

**Modules with zero tests:**
`fetch`, `regime`, `screener`, `screener_in`, `batch_pretrade`, `stock_check`, `sector_rotation`, `news_sentiment`, `backtest`, `pretrade_check`, `portfolio`, `main`, `morning_brief`, `automate`, `report` (only its imported fns are signature-checked), `notify` (import-only), `universe`, `ipo` (loader smoke only).

**Only import/signature coverage (no behavior):**
`config`, `plan_engine` (signature existence only), most of `decision_engine`, `exit_signals` (signature only).

**Patterns package:** only `base` and `stage` tested — `vcp`, `ema_pullback`, `cup_handle`, `darvas`, `registry`, `_legacy_patterns` untested.

**Business logic never asserted:**
- `decision_engine.get_capital_allocation` cash math **with** vs **without** `holdings_deployed` (the highest-risk bug C2 has no regression test).
- `plan_engine.get_todays_plan` output keys / `get_risk_warnings` tuple contract.
- `get_stats_by_setup` (would catch the `pattern_snapshot` KeyError C1).
- STCG tax computation, nifty benchmark, monthly P&L.
- Regime detection thresholds.

---

## 3. Test quality assessment

**Strengths**
- Risk/indicator/drawdown tests are genuine behavior tests with meaningful assertions.
- DataFrame Arrow-safety tests are excellent and directly prevent a real class of dashboard crashes.
- yfinance is consistently mocked; no test *requires* network.
- Signature tests lock the public API used by the dashboard (guards against key-drift regressions).

**Weaknesses**
- **Smoke-heavy:** many `TestImports`/`TestReportModuleSignatures`/loader tests assert only `isinstance`, `not None`, or key existence — they pass even if the computed values are wrong.
- **Exception-swallowing tests:** `TestIpoLoader`, `TestEntryReportLoader`, `TestEodReportLoader`, `TestWeeklyReviewLoader`, `TestHoldingsAdvisorLoader` catch exceptions and substitute fallback dicts — a real crash inside the loader would still let the test pass (`test_not_none` becomes meaningless).
- **Documentation tests:** `TestOpportunityFinderPositionSizing.test_position_value_capped` documents a bug scenario rather than asserting the fix deterministically.
- **Reimplemented helpers:** some `test_dashboard.py` helper tests re-implement `_inr/_pct` logic instead of importing the production functions, so they don't verify the shipped code (verify they import from `dashboard`).
- **Smoke compile gap:** `test_all_module_files_compile` compiles only root `.py`, skipping `patterns/` and `dashboard/`.
- **Redundant:** `TestDrawdownLoader.test_not_none` duplicates `test_returns_dict`.

---

## 4. Missing test cases to write (high value first)

1. **`get_capital_allocation` cash correctness** — assert cash with `holdings_deployed=186248` ≈ Rs99,202 and that omitting it overstates cash (regression for C2).
2. **`journal.get_stats_by_setup`** on a closed trade — must not raise (regression for C1).
3. **Div-by-zero guards** — `risk.calculate_trade(capital=0)`, `technical.crossover_detected(pd.DataFrame())`, RSI with zero losses.
4. **Empty/partial data** — reports with an open trade missing `stop_loss`/`entry_price` (regression for H1).
5. **Falsey-zero** — `breadth` with `vix=0.0`, `exit_signals` with `ema21=0`.
6. **`get_risk_warnings` returns list of `(severity, message)` tuples** — assert type contract.
7. **`get_todays_plan` key contract** — assert `overall_action`, `avoid_rules`, `regime`, `deploy_amt` present.
8. **STCG** — `weekly_review._compute_stcg_tax` with FY-boundary trades.
9. **Pattern detectors** — VCP/EMA-pullback on synthetic frames; stub patterns return not-detected.
10. **Timezone** — entry-report zone labels near 15:30 IST.

---

## 5. Integration test gaps

- No end-to-end: `market_decision -> capital_allocation -> plan -> entry_confirmation`.
- No cross-module schema-consistency test (report generators vs dashboard tables sharing the same dict keys).
- No journal persistence integration test (real temp SQLite: add -> stats -> close -> stats).
- No test that the email HTML and the dashboard render from the same numbers (would catch REPORT_PARITY drift).
- No Streamlit runtime/render test (only compile + loader smoke).

---

## 6. Mock strategy analysis

- **yfinance:** `_yf_ticker_mock()` returns a `MagicMock` with `.history()`/`.info`; `_make_ohlcv_df()` builds synthetic OHLCV. `yf.Ticker` is patched per-module (`decision_engine`, `breadth`, `eod_report`, `entry_report`, `weekly_review`, `holdings_advisor`, `opportunity_finder`), and `opportunity_finder.yf.download` is patched to raise (short-circuits the scan).
- **SQLite:** `drawdown` tests patch `sqlite3.connect` with mock rows — good isolation, no real DB.
- **Verdict:** mocking is disciplined and network-free. Main risk: **over-mocking** — several loader tests wrap calls in `try/except`, so an exception inside production code is hidden. Tighten these to fail on exception.
