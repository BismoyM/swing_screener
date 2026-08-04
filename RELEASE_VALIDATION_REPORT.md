# V1 Release Validation Report

Validation date: 2026-08-04  
Branch under test: `main` local checkout  
Scope: production-readiness regression for continuous paper trading  
Constraint: validation only; no fixes, no feature work, no refactors

## Final verdict

Do not deploy this as a production-ready V1 for unattended continuous paper trading.

The dashboard can start, core syntax compiles when bytecode cache is redirected, the main historical DBs pass SQLite integrity checks, and most unit tests pass. However, the release candidate has multiple production-readiness blockers:

- The local `main` checkout is not a clean release candidate: it is ahead of `origin/main` by 33 commits and has modified/untracked files.
- No `requirements.txt`, `pyproject.toml`, lockfile, or local virtual environment was found.
- `python` is unavailable; only `python3` works.
- Paper-trading modules initialize/write the hardcoded production DB during import.
- `batch_pretrade.py` has a broken import from `pretrade_check`.
- Paper/live broker mode handling is inconsistent: safety accepts `live`, broker factory rejects `live`.
- Snapshot freshness was stale at validation time.
- Dashboard uses Streamlit `use_container_width`, which emitted a removal warning after the announced 2025-12-31 cutoff.
- Some CLI entry points treat `--help` as live execution and trigger real workflow/network behavior.
- Yahoo/network outage paths create noisy failures and incomplete data rather than clean, bounded degradation.
- The requested top-level dashboard pages do not fully match the implemented dashboard tabs.

Production readiness score: 5/10.

## Release answers

1. Would I deploy this today? No.
2. Would I trust this for continuous paper trading? No, not unattended.
3. Top 10 remaining risks:
   1. Dirty/non-reproducible release state.
   2. Missing dependency manifest and no isolated virtual environment.
   3. Import-time DB writes against production DB paths.
   4. Broken `batch_pretrade` import.
   5. `EXECUTION_MODE=live` mismatch between safety and broker factory.
   6. Hardcoded DB paths under `~/...`, preventing safe isolated regression runs.
   7. Snapshot staleness and scheduler freshness dependency.
   8. Network outage behavior floods logs and leaves market regime/data as UNKNOWN.
   9. CLI contracts are inconsistent; `--help` can run real workflows.
   10. Dashboard tab/page contract does not match the requested user workflow.
4. Fix before V1.1:
   - Add reproducible dependency management.
   - Add test/prod DB path injection.
   - Remove import-time DB mutation.
   - Fix broken imports and make all entry points support real `--help`.
   - Align broker execution modes.
   - Add automated dashboard smoke tests and isolated paper lifecycle tests.
   - Convert network failure handling into bounded, actionable warnings.
5. Overall production readiness score: 5/10.

## Phase results

### Phase 1 — Environment

Status: Fail for release reproducibility.

Evidence:

- Python: `Python 3.9.6`
- `python` command: unavailable (`zsh: command not found: python`)
- `python3 -m pip --version`: pip 21.2.4
- Installed packages include Streamlit 1.50.0, pandas 2.3.3, numpy 2.0.2, yfinance 1.2.0, smartapi-python 1.5.5, pytest 8.4.2.
- No `requirements.txt`, `pyproject.toml`, `setup.py`, `Pipfile`, `poetry.lock`, `.venv`, `venv`, or `env` found at repo root.
- Relevant environment variables were unset: `VIRTUAL_ENV`, `EXECUTION_MODE`, `ANGEL_API_KEY`, `ANGEL_ONE_API_KEY`, `ANGEL_CLIENT_ID`, `EMAIL_USER`, `SMTP_USER`, `TELEGRAM_BOT_TOKEN`.
- SQLite DBs exist under user home:
  - `~/swing_screener_journal.db`, 41 MB
  - `~/swing_paper_trading.db`, 512 KB
  - repo-local `swing_journal.db`, 0 bytes, no tables

Warnings:

- Release cannot be recreated from the repository alone.
- Secrets are not configured in environment; broker/email workflows cannot be fully validated.
- Production data lives outside repo and paths are hardcoded.

### Phase 2 — Application startup

Status: Partial pass with warnings.

Evidence:

- First launch on port 8502 failed because port was already in use.
- Launch on 8503 succeeded:
  - `python3 -m streamlit run dashboard.py --server.port 8503 --server.headless true --browser.gatherUsageStats false`
  - Streamlit reported local URL `http://localhost:8503`.
- HTTP checks passed:
  - `curl -I http://localhost:8503` returned `HTTP/1.1 200 OK`.
  - `/_stcore/health` returned `ok`.
- Dashboard import time measured at about 5.4 seconds.
- Shutdown emitted Streamlit warning: replace `use_container_width` with `width`; `use_container_width` removal after 2025-12-31.

Limitations:

- A true browser click-through of every Streamlit tab was not possible from this CLI-only environment.
- Tab code paths were inspected statically and dashboard server health was validated.

### Phase 3 — Database validation

Status: Partial pass; schema contract mismatch.

`~/swing_screener_journal.db`:

- SQLite integrity: `ok`
- journal mode: WAL
- Tables: `scan_snapshots`, `trades`, `sqlite_sequence`
- `scan_snapshots`: 21,769 rows
- latest `scan_time`: `2026-08-04T09:51:39`
- latest `data_timestamp`: `2026-08-04`
- Indexes exist on scan symbol/time/score.
- No duplicate `(symbol, scan_time)` rows found.

`~/swing_paper_trading.db`:

- SQLite integrity: `ok`
- journal mode: WAL
- Tables: `daily_snapshots`, `exits`, `orders`, `paper_settings`, `pending_approvals`, `portfolio`, `positions`, `signals`, `sqlite_sequence`
- `positions`: 5 rows
- `signals`: 2,519 rows
- latest portfolio update: `2026-08-04 09:21:23`
- latest position update: `2026-08-04 15:30:08`

Issue:

- Mission tables `paper_positions`, `paper_trades`, `journal`, `analytics`, `replay`, `intraday`, and `alerts` do not exist under those exact names. The implementation uses different table/file names.

### Phase 4 — Dashboard

Status: Partial pass.

Implemented top-level tabs in `dashboard.py`:

- Home
- Market
- Screener
- Entry
- Portfolio
- 💼 MF
- Journal
- IPO
- 📄 Paper
- ⚡ Intraday
- 🚨 Alerts
- System

Mismatch:

- No top-level `Holdings` tab.
- No top-level `AI Command Center` tab.
- Holdings sections are embedded under portfolio-style views.

Startup and HTTP health passed, but browser-level validation of filters, sorting, search, responsive behavior, and charts remains unverified.

### Phase 5 — Snapshot architecture

Status: Partial pass with consistency risk.

Validated latest scan sample of 20 symbols directly from `scan_snapshots`. Fields inspected:

- EMA21 / EMA50 / EMA200
- RSI / ADX / ATR
- Volume ratio
- Relative strength position
- Score / confidence
- Entry / stop / targets
- Setup/recommendation

Comparison against `opportunity_finder.get_top_opportunities_from_snapshot()`:

- Numeric parity matched for symbols returned by the loader.
- Loader returned 65 records and omitted several high-score rows from the latest snapshot. This may be intended filtering, but it means “snapshot → dashboard/opportunity loader” is not a simple full-fidelity projection.

### Phase 6 — Morning pipeline

Status: Partial pass.

Observed:

- Morning/report commands can execute enough to produce report text.
- Network outage caused Yahoo DNS failures and market regime became UNKNOWN.
- Email delivery could not be validated because email env vars/secrets were unset.

Risk:

- `--help` behavior is inconsistent; some scripts perform real work instead of displaying help.

### Phase 7 — Paper trading

Status: Fail for safe regression lifecycle.

Reason:

- Paper DB path is hardcoded to `~/swing_paper_trading.db`.
- `paper_engine.py` initializes/mutates DB at import time.
- There is no safe CLI-supported isolated test DB mode.

Safe checks:

- Dry-run scan/monitor paths were attempted.
- Status/import paths failed in sandboxed readonly context with `sqlite3.OperationalError: attempt to write a readonly database`.

Blocked validation:

- Full Signal → Entry → Hold → Partial Exit → Close lifecycle was not run against the real DB because it would mutate production paper-trading state.

### Phase 8 — Intraday entry assistant

Status: Partial pass.

Evidence:

- `intraday_entry.py --help` works.
- Supported flags: `--run`, `--show`, `--symbol`, `--n`.
- Existing files present: `intraday_active.json`, `intraday_cooldown.json`, `intraday_log_2026-08-04.json`, `intraday_universe.json`, `intraday_weights.py`.

Risk:

- The intraday files are untracked in git, so current behavior is not fully represented by committed `main`.

### Phase 9 — Alert engine

Status: Partial pass.

Evidence:

- `intraday_alert.py --help` works.
- Supported flags: `--build-universe`, `--scan`, `--full`, `--stats`.
- Alerts dashboard code exists in `tab_alerts.py`.

Risk:

- JSON/state files are local/untracked.
- Full scan depends on market data availability.

### Phase 10 — Replay

Status: Partial pass.

Evidence:

- `replay.py --help` works.
- `replay.py --days 7 --json` produced structured replay output.

Gap:

- No automated comparison of Daily vs Daily+Intraday was found/executed.
- No explicit look-ahead-bias assertion exists in the tested CLI output.

### Phase 11 — Automation

Status: Partial pass.

Installed cron entries:

- 8 report jobs through `install_schedule.py --status`
- 3 paper trading jobs
- 2 safeguard jobs visible in raw crontab

Risk:

- `paper_monitor` runs every minute from 09:00-15:59 on weekdays. Overlap protection was not proven.
- Cron uses hardcoded local paths and user-home logs.

### Phase 12 — Holiday / market guards

Status: Pass for basic helpers; warning for duplicated calendars.

Evidence:

- `2026-08-04 09:20` => market open true.
- `2026-08-08` Saturday => market closed.
- `2026-08-15` Independence Day/Saturday => holiday true, market closed.
- Next trading day after `2026-08-15` => `2026-08-17`.

Warning:

- `paper_scheduler.py` carries its own holiday list instead of using only `nse_holidays.py`, creating drift risk.

### Phase 13 — Broker

Status: Fail for mode consistency.

Evidence:

- `broker_safety.get_execution_mode()` resolves unset/invalid to paper.
- `EXECUTION_MODE=paper` creates `PaperBroker`.
- `EXECUTION_MODE=semi_auto` creates `SemiAutoBroker`.
- `EXECUTION_MODE=live` is accepted by safety but rejected by `BrokerFactory.create()` with `ValueError`.
- Angel credentials were not set, so authentication/token refresh could not be validated.

### Phase 14 — Performance

Status: Partial pass.

Measured:

- Dashboard import: ~5.4 s
- SQLite `scan_snapshots` count: ~6.8 ms
- Journal DB integrity check: ~216 ms
- Paper DB integrity check: ~5.6 ms
- Repo size: 7.8 MB
- Journal DB: 41 MB
- Paper DB: 512 KB

Not measured:

- Browser page switching.
- CPU/memory under live dashboard load; process introspection was blocked by environment permissions.
- Full scan duration under healthy network.

### Phase 15 — Failure tests

Status: Partial pass; degradation is noisy.

Observed failures:

- Yahoo unavailable / DNS failure produced repeated yfinance errors.
- Market regime degraded to UNKNOWN.
- Holdings/opportunities often showed unavailable/no qualifying data.
- Readiness detected stale snapshot.

Not safely executed:

- Renaming/removing production DB/snapshot/JSON files.
- Corrupting real DB files.
- Cron overlap simulation against production scheduler.

### Phase 16 — Code quality

Status: Warning.

Findings:

- Large functions exist in dashboard/reporting modules, including `_render_entry_tab`, `format_entry_html`, `format_eod_html`, `_build_opp_cards_html`, and paper scheduler scan functions.
- Many broad `except Exception` blocks and silent `pass` handlers exist.
- `dashboard.py` is very large and tightly couples UI, data loading, controls, and workflow actions.
- Several modules perform I/O or DB work at import time.

### Phase 17 — User workflow

Status: Not approved for unattended workflow.

Trader-day walkthrough gaps:

- Dashboard starts, but browser tab-by-tab validation was not possible here.
- Morning readiness warns snapshot stale after market close.
- Entry/screener depend heavily on snapshot freshness and network state.
- Paper-trade lifecycle was not safely testable without mutating production DB.
- Intraday and alert state depends on untracked local JSON files.

## Issues

### C1 — Release candidate is dirty/non-reproducible

Severity: Critical  
Reproduction: `git status --short --branch`  
Root cause: Local `main` is ahead of origin and contains modified/untracked files.  
Recommended fix: Cut a clean tagged RC from pushed `origin/main`; commit or remove generated/runtime files deliberately.  
Estimated effort: 0.5-1 day.

### C2 — Missing dependency manifest

Severity: Critical  
Reproduction: no `requirements.txt`, `pyproject.toml`, or lockfile found.  
Root cause: Runtime dependencies are installed globally/user-local, not declared.  
Recommended fix: Add pinned requirements or pyproject/lockfile and validate fresh install in a venv.  
Estimated effort: 0.5-1 day.

### C3 — Paper DB writes at import time

Severity: Critical  
Reproduction: importing `paper_engine`, `paper_analytics`, or `paper_risk` in readonly context fails with `attempt to write a readonly database`.  
Root cause: `_init_db()` runs at import and DB path is hardcoded.  
Recommended fix: Move initialization behind explicit startup/command path; inject DB path for tests.  
Estimated effort: 1-2 days.

### C4 — Broken `batch_pretrade` import

Severity: High  
Reproduction: `import batch_pretrade` fails: cannot import `_fetch_nifty_regime` from `pretrade_check`.  
Root cause: Function removed/renamed without updating dependent module.  
Recommended fix: Update import/call contract and add import smoke test.  
Estimated effort: 0.5 day.

### C5 — Broker live mode mismatch

Severity: High  
Reproduction: set `EXECUTION_MODE=live`; safety accepts it, broker factory rejects it.  
Root cause: Safety mode enum and broker factory mode enum are not aligned.  
Recommended fix: Define one canonical execution-mode enum and map live explicitly to the selected provider or reject it consistently.  
Estimated effort: 0.5-1 day.

### H1 — Streamlit deprecated API in active UI path

Severity: High  
Reproduction: dashboard shutdown emitted `use_container_width` deprecation/removal warning.  
Root cause: UI still uses old Streamlit parameter after announced removal date.  
Recommended fix: Replace with `width='stretch'` / `width='content'`.  
Estimated effort: 0.5 day.

### H2 — CLI help can execute workflows

Severity: High  
Reproduction: running `--help` on some modules executed readiness/health/corporate-action/report logic.  
Root cause: inconsistent argparse/main guard implementation.  
Recommended fix: Add standard argparse handling to every CLI entry point.  
Estimated effort: 1 day.

### M1 — Snapshot freshness stale

Severity: Medium  
Reproduction: readiness reported snapshot stale; latest scan was `2026-08-04T09:51:39` during evening validation.  
Root cause: dashboard relies on scheduled freshness; no on-demand guaranteed refresh for all workflows.  
Recommended fix: clarify freshness thresholds, surface staleness prominently, and validate scheduler success.  
Estimated effort: 0.5-1 day.

### M2 — Offline/network failure is noisy

Severity: Medium  
Reproduction: yfinance DNS failures generated hundreds of repeated errors.  
Root cause: retry/logging is unbounded/noisy and fallback behavior is inconsistent.  
Recommended fix: centralize market-data failure handling with rate-limited logging and cached fallback.  
Estimated effort: 1-2 days.

### M3 — Dashboard page contract mismatch

Severity: Medium  
Reproduction: implemented tabs do not include top-level Holdings or AI Command Center.  
Root cause: product spec and dashboard navigation diverged.  
Recommended fix: reconcile user-facing navigation contract before release notes.  
Estimated effort: 0.5-1 day.
