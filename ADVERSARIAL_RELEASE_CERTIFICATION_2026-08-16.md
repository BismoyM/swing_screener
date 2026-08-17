# Adversarial Release Certification — Swing Screener (main) — 2026-08-16

**Certifier:** Adversarial Release Gate (independent, READ-ONLY, attempted to DISPROVE readiness)
**Run:** 2026-08-16 (~11:45–12:00 IST) · **Repo:** `/Users/bismoy.maharana/Documents/Personal/swing_screener`
**Mandate:** try to break master; only certify if no defect is found after actively hunting one. No code/tests/config/deps/DBs modified; nothing committed/checked-out/pushed.

---

## 1. Executive Decision

**ADVERSARIAL CERTIFICATION: PASS (RELEASE READY WITH WARNINGS).**
The master build (the git-tracked **Streamlit** application) has **no true regressions, no release blockers, no hidden/suppressed tests, no demo-data leakage, no hardcoded secrets, and healthy runtime + data stores.** The delta under test is provably branding-string-only across *every* file type. The only warnings are **non-blocking and mostly out-of-scope** (a stale *separate* V2 FastAPI process; empty paper-ledger DBs; 2 environment skips). I could not manufacture a master defect.

## 2. Git Integrity (read-only guard)

| Check | START | END |
|---|---|---|
| HEAD | `24c58d2` | `24c58d2` (unchanged ✅) |
| Branch | `main` | `main` ✅ |
| Staged (`--cached`) | 0 | 0 ✅ |
| Modified tracked files | only `sector_rotation_history.json` | only `sector_rotation_history.json` ✅ |
| `git status` porcelain SHA-256 | `50e031d1…` | `50e031d1…` (identical ✅) |

`sector_rotation_history.json` content drifted (`c0f39c…`→`ef2112…`) because the **running Streamlit sector engine** rewrites it live; it was already dirty before this certification. **I wrote to no tracked file, staged nothing, committed nothing.** Byte-for-byte unchanged by me.

## 3. Change Impact (proven, not assumed)

- `git diff --summary 554f0d5..HEAD` = **empty** → no file creates, deletes, renames, mode/permission flips, or symlink changes. All 33 files are content-`M`.
- Whole delta = **84 content ± lines; 84/84 contain a branding token; 0 non-branding lines** (verified across `.py`, `.md`, `.sh`, `.txt`).
- `requirements.txt` change = a **comment** only (`# NSE Swing Screener`→`# Swing Screener`) — **no dependency added/removed/version-bumped.**
- `health_check.sh` change = a **comment** only — no shell logic.
- Change-specific: `NSE AI Terminal` now appears in **0** tracked files; `Swing Screener` in **43**. No identifier/route/selector/filename was renamed (proven by empty `--summary` + literal-only diff).

**Conclusion:** the recent work is behaviourally inert. This directly refutes "a template/config/dep/shell change could affect runtime" — none exists.

## 4. Test Discovery Audit

| Field | Value |
|---|---|
| Collected | **635** |
| Collection errors | **0** |
| Deselected | 0 (no `addopts`, no `-k`, no markers) |
| Ignored | 0 (no `--ignore`, `norecursedirs`, `collect_ignore`) |
| Config/conftest | **none** (no pytest.ini/pyproject/setup.cfg/tox.ini/conftest.py) |
| Hard skips (`@pytest.mark.skip/skipif/xfail`) in tracked tests | **0** |
| Runtime skips | 2 (`pytest.importorskip`/guarded import of `streamlit.testing.v1`) |

Nothing is hiding, deselecting, or silently excluding tests. The prior "25 collection errors" artifact is **gone** (co-located V2 `backend/tests` no longer on disk).

## 5. Full Regression Results

`python3 -m pytest -q -p no:cacheprovider` (no config → default discovery over `tests/`).

| Run | Order | Passed | Failed | Skipped | Errors | rc | Duration |
|---|---|---:|---:|---:|---:|---:|---:|
| #1 | forward | 633 | 0 | 2 | 0 | 0 | 85.9s |
| #2 | forward | 633 | 0 | 2 | 0 | 0 | 75.6s |
| #3 (`-rs`) | forward | 633 | 0 | 2 | 0 | 0 | 81.2s |
| #4 (`--durations`) | forward | 633 | 0 | 2 | 0 | 0 | 69.3s |
| #5 (adversarial) | forward | 633 | 0 | 2 | 0 | 0 | 73.4s |
| #6 | **reverse file order** | 633 | 0 | 2 | 0 | 0 | 63.3s |

Real exit code `0` every time (verified, not inferred).

## 6. Repeatability & Order-Independence

6/6 identical (633p/2s/0f/0e). No `pytest-randomly`/`pytest-random-order` installed, so order-independence was tested by **reversing file execution order** (run #6) → identical result. Heavy use of `with patch(...)` context managers + `monkeypatch` (auto-reverting) + `unittest.TestCase` isolation limits global-state leakage. **No flaky or order-dependent test detected.**

## 7. Runtime / Application Validation

| Service | Port | Check | Result |
|---|---|---|---|
| Streamlit (master UI) | 8501 | `/_stcore/health` | **ok** · HTTP 200 |
| Streamlit | 8502 | `/_stcore/health` | **ok** · HTTP 200 |

Real (no-network) runtime path exercised directly:
- `phase9_morning_section.get_phase9_morning_data()` → returns structured `dict` with keys `vivek_signals, our_crossups, confluence, open_positions, run_log, today` (reads `phase9.db`). Real data, no error, no fabrication.
- `import eod_report`, `import screener` → clean (no import-time error). `import dashboard` intentionally hangs on live-network loaders under bare import (designed for `streamlit run`) — not a defect; the loader **tests** cover those paths deterministically.

## 8. API Validation

- **Master (Streamlit) is a display app — it exposes no REST API.** Its "API" is the internal loader layer, covered by tests §11 and exercised in §7.
- **Separate V2 FastAPI (gitignored `backend/`, NOT part of master):** `:8000` (PID 59692) is **stale/hung** — process state `S`, 0% CPU, uptime **5d 22h**, times out (HTTP 000) on `/`, `/health`, `/api/health`, `/openapi.json`. `:8001` (PID 34819) is alive (HTTP 404 on `/`). See Anomaly A1. Out of master scope; does not affect the Streamlit release.

## 9. Database Validation (read-only, `mode=ro&immutable=1`)

| DB | Size | Tables | Status |
|---|---:|---:|---|
| `data/outcomes/outcome_store.db` | 184 KB | 4 | **Healthy** — `outcomes` 340, `snapshots` 68, `benchmark_prices` 14 (live forward-validation experiment) |
| `phase9.db` | 32 KB | 4 | **Healthy** — `p9_our_shadow` 1, `p9_run_log` 1, `p9_vivek_positions` 0 |
| `swing_journal.db` | 0 B | 0 | **Empty** (no journal entries yet) — A2 |
| `paper_trading.db` | 0 B | 0 | **Empty** (no paper trades yet) — A2 |
| `swing_paper_trading.db` | 0 B | 0 | **Empty** — A2 |

Core research/telemetry stores are populated and read cleanly. Empty paper ledgers are a valid initial state; the app renders healthy (200), so emptiness is handled gracefully.

## 10. External Dependency Audit

| Dependency | In tests | At runtime |
|---|---|---|
| yfinance (market data) | mocked (`*.yf.Ticker`) | REAL |
| Angel One (LTP/candles/tokens) | mocked (`get_ltp/get_candles`) | REAL (creds via gitignored `credentials.py`; returns `False` if unconfigured) |
| NVIDIA NIM / LangChain LLM | mocked (`langchain_nim`, `nvidia_nim`) | optional |
| news / IPO HTTP | mocked (`news_client`, `ipo.requests`) | REAL |
| Telegram / SMTP (notify) | not invoked | REAL (no live sends in tests) |

Mocks sit at the **external-I/O boundary**; real business logic runs. Tests are **not** falsely green from mocking the code under test. No live trades/notifications are emitted by the suite.

## 11. Mock / Demo Data Audit

- **Mock surface:** 23/25 test files use mock/patch, but targets are external I/O (above). Unmocked loaders (EOD report, opportunity finder, holdings advisor) run real code (5–16s) = genuine integration coverage.
- **Demo/fake data in `swing_screener` runtime:** **NONE.** `DEMO_MODE=true` exists only in a *different* sibling project (`nse-ai-terminal/backend/server.py`), not this repo. Runtime "synthetic" hits are a Kronos `__main__` self-test and a paper-equity seed point (benign). `notify.py` "hardcoded" = a static 2026 economic-calendar, not fabricated signals.
- **No silent demo fallback** can display fabricated financial data in the Streamlit app.

## 12. Critical Workflow Validation

| Workflow | Evidence | Status |
|---|---|---|
| App startup / render | Streamlit `/_stcore/health`=ok, HTTP 200 | PASS |
| Morning research data | `get_phase9_morning_data()` real dict from DB | PASS |
| Decision engine / market status | `TestDecisionEngineLoader` (real logic, yf mocked) | PASS |
| Breadth | `TestBreadthLoader` (real logic) | PASS |
| Screener / opportunities | `TestOpportunityFinderLoader` (real, unmocked, ~5s) | PASS |
| EOD report | `TestEodReportLoader` (real, unmocked, ~17s) | PASS |
| Portfolio / holdings advisor | `TestHoldingsAdvisorLoader` (real) | PASS |
| Paper trading | `vivek_paper_runner` suite (engine mocked at feed boundary) | PASS |
| Outcome / forward validation | `test_outcome_engine` + DB 340 rows | PASS |
| System health | `TestHealthLoader` + `health_check.sh` | PASS |

## 13. Security Audit

- No tracked `.env` / `.key` / `.pem` / `credentials.py` (only `credentials.py.example` template; `.gitignore` excludes the real one).
- Secret-scan hits in `angel_instruments.py` / `market_data.py` are **false positives** — Angel *instrument tokens* (public numeric NSE IDs, e.g. RELIANCE→`2885`), not auth secrets.
- **No hardcoded API keys/passwords/tokens in tracked files.** Secrets are sourced from gitignored `credentials.py` / environment.
- **Security: PASS.**

## 14. Performance

Regression wall time 63–86s (mean ≈75s) — within the historical envelope. Slowest tests are the real data loaders (EOD 16.8s, position-sizing 7.8s, compile smoke 6.8s, multibagger pipeline 6.0s). A branding-only change introduced no performance regression.

## 15. Anomalies

| ID | Observed | Root cause | Severity | Class | Blocking? |
|---|---|---|---|---|---|
| A1 | V2 FastAPI `:8000` times out on all routes | Stale/hung process (5d22h, sleeping, 0% CPU) in a **separate gitignored V2 app** | P2 (for V2), N/A for master | External/adjacent service | **No** (out of master scope) |
| A2 | 3 paper-trading DBs are 0-byte/empty | No paper trades/journal entries recorded yet; app handles gracefully | P3 | Test-data/runtime state | No |
| A3 | 2 tests skipped | `streamlit.testing.v1` not importable in this interpreter (optional harness) | P3 | Environment/dependency | No |
| A4 | 1 warning | `LangChainPendingDeprecationWarning` from langgraph | P3 | Dependency (third-party) | No |

## 16. Root-Cause Findings

There are **zero test failures**. Every non-pass signal is explained above with evidence: A1 is a separate hung process (not master code), A2 is an empty-but-valid initial DB state, A3 is an optional test harness absent from the environment, A4 is a third-party deprecation notice. None is a product defect in master, and none is caused by the branding delta (which contains no executable change).

## 17. Release Blockers

**NONE** for the master (Streamlit) build. Checked against every Phase-19 blocker rule: no discovery loss, no hidden/disabled tests, production paths exercised, app starts, DB schema valid, no silent demo data, no secret exposure, critical workflows pass, no reproducible runtime exception, no merge-caused regression, mocks at correct boundary, no unexplained env discrepancy.

## 18. Release Decision

# ✅ RELEASE READY WITH WARNINGS

**Why the build is SAFE (not merely "tests passed"):**
1. **The change cannot alter behaviour** — proven branding-string-only across all files; empty `--summary`; comment-only `requirements.txt`/`health_check.sh`.
2. **Discovery is honest** — 635 collected, 0 config/ignore/deselect, 0 hard skips; nothing hidden.
3. **Green is real, not mocked-away** — mocks target external I/O only; unmocked loaders + DB-backed paths run for real; 6/6 runs identical incl. reverse order.
4. **The live app is genuinely healthy** — Streamlit `/_stcore/health`=ok; a real DB-backed workflow returns structured data; core modules import clean.
5. **Data + security are sound** — core DBs populated; no demo-data leakage; no hardcoded secrets.

**Warnings (non-blocking, do not block master):** A1 stale V2 `:8000` process (separate app — recommend a restart of that service, outside this cert), A2 empty paper ledgers, A3 optional-harness skips, A4 third-party deprecation.

## 19. Evidence / Commands

```
git rev-parse HEAD / --show-current / status --short / diff / diff --cached   (START & END identical: 50e031d1…)
git diff --summary 554f0d5..HEAD            → empty (no create/delete/rename/mode)
git diff 554f0d5..HEAD | grep '^[+-]'       → 84/84 lines are branding; 0 non-branding
python3 -m pytest --collect-only -q         → 635 collected, 0 errors
python3 -m pytest -q -p no:cacheprovider    → 633 passed, 2 skipped (×5 forward)
python3 -m pytest <files reversed> -q       → 633 passed, 2 skipped (order-independence)
curl :8501,:8502 /_stcore/health            → ok / ok (HTTP 200)
curl :8000 /,/health,/openapi.json          → HTTP 000 (stale V2 process; out of scope)
sqlite3 (mode=ro&immutable=1) × 5 DBs        → outcome_store 340/68/14, phase9 populated, 3 paper DBs empty
git grep 'NSE AI Terminal' (tracked)        → 0 files ; 'Swing Screener' → 43 files
```
Raw logs: `.cert_logs/` (`regression_*`, `adv_reg1_*`, `adv_reverse_*`, `durations_*`).
