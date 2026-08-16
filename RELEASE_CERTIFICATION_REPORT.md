# RELEASE CERTIFICATION REPORT — NSE AI Terminal V1

**Certifier:** Principal QA / Release Engineering / SDET (independent certification)
**Date:** 2026-08-05 13:2x IST
**Repo:** `/Users/bismoy.maharana/Documents/Personal/swing_screener`
**Branch:** `main` (post-V1 merge) · `HEAD = bf06edf`
**Platform:** macOS Darwin · Python 3.9.6 (system)
**Scope:** Read-only certification. No bugs fixed, no features added, no refactors. Investigate → execute → validate → report.

> **Safety note:** This is a *live* unattended platform. I deliberately **did not** run
> commands with real side effects — `automate.py morning/entry/eod/weekly/screener/health`
> (all send real Mailjet email — `send_email()` has no dry-run/enable guard), `paper_scan`
> / `paper_monitor` (place paper trades), or a bare `intraday_alert.py` during market hours
> (sends alert emails). I validated those paths by code inspection + safe read-only equivalents
> (`--stats`, health scripts, direct data-layer calls). My headless dashboard ran on an isolated
> port (8899) and was stopped; the pre-existing production dashboards were left untouched.

---

## FINAL VERDICT: ⚠️ CONDITIONAL APPROVAL

**Production readiness score: 7.5 / 10**

The core trading engine, data pipeline, database integrity, test suite, and failure-degradation
behavior are **solid and trustworthy for continuous *paper* trading**. Approval is conditional on
resolving the operational/reliability P1 items below (dependency isolation, email delivery retry,
and version-controlling untracked production source). **Not certified for live real-money execution**
until those are closed.

| Question | Answer |
|----------|--------|
| Is V1 suitable for continuous **paper** trading? | **Yes**, with the P1 conditions tracked below. Engine is stable, tests green, data fresh, degradation graceful. |
| Would you approve this release? | **Conditional approval** — approve for paper; block live until P1s closed. |
| Overall score | **7.5 / 10** |

---

## Issue Register

| ID | Sev | Area | Issue |
|----|-----|------|-------|
| — | **P0** | — | **None.** No correctness or safety defect that blocks paper trading. |
| I-1 | **P1** | Env | No virtualenv — production runs on **system `python3`** with globally-installed packages. Pinned versions currently match `requirements.txt`, but nothing enforces them at runtime; an unrelated `pip3` change can silently break the platform. No reproducibility/rollback isolation. |
| I-2 | **P1** | Reliability | `notify.send_email()` catches all exceptions, returns `False`, **no retry / no fallback**. On **2026-08-04 15:40 the EOD report was permanently lost** to a transient DNS blip (`nodename nor servname`). health_check flags this **CRITICAL**. A single network hiccup silently drops a daily report on an unattended box. |
| I-3 | **P1** | SCM | **Untracked production source:** `intraday_entry.py` (18 KB) and `intraday_weights.py` are in the working tree but **not in git** (`??`). `paper_scheduler.py` imports `get_confidence` from `intraday_entry`. Currently dormant (`USE_INTRADAY_GATE=False`) and import is try/except-guarded, but if the gate is enabled or the tree is lost: silent behavior change / no rollback / no audit trail. |
| I-4 | **P2** | SCM | Local `main` is **4 commits ahead of `origin/main`** and has **8 uncommitted files**. Production code is not backed up to remote. |
| I-5 | **P2** | Ops | `health_check.sh` hard-codes `EXPECTED_CRON_JOBS=11` but **14 jobs are installed**. The safeguard's expectation is stale — masks detection of a genuinely missing/extra job. |
| I-6 | **P2** | Security | `credentials.py` holds **live** Telegram BOT_TOKEN and Mailjet SMTP key/secret in plaintext. Correctly **gitignored + untracked** (verified), but there is no secret manager; anyone with disk read access obtains live credentials. Rotate if exposure is suspected. |
| I-7 | **P2** | Ops/Noise | With `EXECUTION_MODE=paper`, the every-minute `paper_monitor` cron still invokes Angel SmartAPI, emitting `Exception while retriving IP Address` every minute into the cron log. Harmless (falls back) but pollutes logs; a live-broker lib is being touched in paper mode. |
| I-8 | **P3** | Perf/Maint | `import dashboard` (cold) = **55.5 s** — top-level render fetches live market data at import time. Cached afterward (ttl 60–3600) but slow first paint. `dashboard.py` is **5,608 lines** (monolith). |
| I-9 | **P3** | Data | Stored `portfolio` row is stale (`equity_value=0`, `total_value=1000000` defaults); only recomputed on read via `get_portfolio_state()`. All current readers use the API, so cosmetic — but any direct table read would misreport. |
| I-10 | **P3** | Data | `position_value` column not adjusted after partial exit (SUBROS: `shares=122`, `shares_open=86`, `position_value` still full-122). Equity math uses `shares_open` (correct); only the stored `position_value` is overstated. |
| I-11 | **P3** | Hygiene | Stray **0-byte** `./paper_trading.db` and `./swing_journal.db` in repo dir. Not referenced by any code, not tracked. Real DBs live in `$HOME`. Clutter/confusion risk only. |

---

## PHASE 1 — ENVIRONMENT · ✅ PASS

| Check | Result |
|-------|--------|
| `python3 --version` | Python **3.9.6** (`/usr/bin/python3`) — meets 3.9+ | ✅ |
| `pip3 list` vs `requirements.txt` | **All 17 pinned packages present at exact versions** (streamlit 1.50.0, plotly 6.9.0, altair 5.5.0, pandas 2.3.3, numpy 2.0.2, yfinance 1.2.0, beautifulsoup4 4.15.0, kiteconnect 5.2.1, smartapi-python 1.5.5, fyers_apiv3 3.1.14, upstox-python-sdk 2.28.0, requests 2.31.0, openpyxl 3.1.5, PyOTP 2.10.0, tzdata 2026.3, tradingview-ta 3.3.0) | ✅ |
| Virtual environment | **None** (no venv/.venv/env, `$VIRTUAL_ENV` empty) — system Python | ⚠️ (I-1) |
| Import every `.py` | **68/68 modules import cleanly**, 0 failures | ✅ |
| `compileall` (byte-compile) | All files compile, exit 0 | ✅ |
| Missing referenced files | Cron script paths all exist; no hardcoded `/Users/` paths in `.py` (uses `expanduser`) | ✅ |
| Config / secrets loading | `credentials.py` present, **gitignored + untracked** (verified `git ls-files` empty). No `.env`. `EXECUTION_MODE="paper"`, `TELEGRAM_ENABLED=False` | ✅ / see I-6 |
| SQLite access | `~/swing_paper_trading.db` (516 KB, live), `~/swing_screener_journal.db` (48.6 MB, live). Local `paper_trading.db`/`swing_journal.db` = 0 bytes, unused (I-11) | ✅ |

Third-party imports all covered by `requirements.txt` (`patterns` is a local package). No broken imports.

---

## PHASE 2 — TEST EXECUTION · ✅ PASS

```
python3 -m pytest tests/ -v --tb=short
======================== 212 passed in 78.07s (0:01:18) ========================
```

- **212 passed, 0 failed, 0 skipped, 0 errors** — matches the documented 212/212 baseline.
- Breakdown: `test_core.py` = **89** (risk, indicators, patterns), `test_dashboard.py` = **123** (loaders, helpers, DataFrame schemas, module signatures, smoke compile).
- Duration: **78.07 s**. No network in tests (yfinance mocked).
- Full log in `TEST_EXECUTION_REPORT.md`.

---

## PHASE 3 — DASHBOARD · ✅ PASS (with I-8)

- Launched headless on isolated port 8899: `streamlit run dashboard.py --server.headless true --server.port 8899 --browser.gatherUsageStats false`.
- Startup log clean — **no import errors, no startup exceptions**. `HTTP 200` on `/`; `/_stcore/health` → `ok`.
- **No duplicate static widget keys** (28 unique static `key=` values). Dynamic keys are uniquely indexed (`f"expand_{sym}_{i}"`, `f"approve_{_ap['id']}"`, etc.) — no loop-collision risk.
- Tab render functions present & importable: `_render_entry_tab` (dashboard.py), `render_alerts_tab` (tab_alerts.py), `render_intraday_tab` (tab_intraday.py).
- `dashboard.py` = 5,608 lines (monolith — maintainability note, I-8). Cold import 55.5 s (I-8).
- My instance stopped cleanly; pre-existing production dashboards (PIDs 19601, 93893) left running.

---

## PHASE 4 — DATABASES · ✅ PASS

**`~/swing_paper_trading.db`** — `PRAGMA integrity_check` = **ok**.
Tables present: `positions, orders, signals, exits, portfolio, pending_approvals, daily_snapshots, paper_settings` — all required paper-trading tables ✅.

| Check | Result |
|-------|--------|
| Open positions | 6 (GANESHBE, TTKPRESTIG, PFOCUS, KPITTECH, HESTERBIO, SUBROS) |
| Duplicate OPEN positions (same symbol) | **0** ✅ |
| Orphaned orders (position_id ∉ positions) | **0** ✅ |
| Orphaned exits | **0** ✅ |
| Row counts | orders 7 · signals 2605 · exits 1 · pending_approvals 0 · daily_snapshots 2 |
| Portfolio (live via `get_portfolio_state`) | cash ₹458,147 · 6 open · equity recomputed from `shares_open × last_price` ✅ |
| Stored portfolio row | `equity_value=0`, `total_value=1000000` (stale defaults) — recomputed on read; cosmetic (I-9) |
| Latest daily_snapshots | 2026-08-04 (₹1,013,813, n=5), 2026-07-31 (₹999,557, n=4) |

**`~/swing_screener_journal.db`** (scan snapshots + journal) — integrity **ok**, 25,830 snapshot rows, latest scan **2026-08-05T12:43:44 (666 symbols)**, freshness **0.6 h (FRESH)**.

Note I-10: partial-exit `position_value` not repriced (SUBROS).

---

## PHASE 5 — AUTOMATION · ✅ PASS (validated safely)

- **Cron:** 14 swing jobs installed; **all 4 distinct script paths exist** (`automate.py`, `check_prod.sh`, `health_check.sh`, `intraday_alert.py`). ✅
- `./check_prod.sh` → **✅ OK — on `main`**, exit 0.
- `./health_check.sh --no-color` → exit 2 **CRITICAL**, driven entirely by **I-2** (EOD email delivery failure 22 h ago). All other checks green: branch main, cron daemon running, caffeinate active, both DBs integrity OK, snapshot FRESH, paper tables present, disk/memory healthy. Warnings: uncommitted files (I-4). Cron count 14 vs expected 11 shown as ✓ but expectation is stale (I-5).
- `python3 intraday_alert.py --stats` → universe fresh (3,811 tickers, built 0d ago), 20-stock active list, cooldown state readable. ✅
- **Not executed (real side effects):** `automate.py morning/entry/eod/weekly/screener/health` (send email), `paper_scan`/`paper_monitor` (place trades), bare `intraday_alert.py` (market-hours alerts). Validated by code inspection instead — see safety note. No `--dry-run` flag exists on `automate.py`.

---

## PHASE 6 — SNAPSHOT VALIDATION · ✅ PASS

- Latest scan `2026-08-05T12:43:44` = **today** (last trading day). 666 symbols.
- **Indicator sanity across all 666 rows: 0 violations** — `bad_rsi=0, bad_adx=0, bad_score=0, bad_close=0, null_ema=0, null_close=0`.
- 20-symbol random spot-check (EMA21/EMA50/RSI/ADX/score/recommendation) all internally consistent — e.g. RSI∈[46,74], ADX∈[15,59], EMA21>EMA50 in uptrends, scores 53–80, recommendations in {ENTRY_READY/WAIT/WATCH/SKIP}.
- **Reader parity:** dashboard consumes the same store the screener writes — both `snapshot.py` and `opportunity_finder` read `~/swing_screener_journal.db` `scan_snapshots` via `snapshot.get_all_latest()`. `get_top_opportunities_from_snapshot()` returned **66** opportunities from the current snapshot. ✅

---

## PHASE 7 — FAILURE / DEGRADATION · ✅ PASS

| Scenario | Result |
|----------|--------|
| Missing snapshot DB (`snapshot.DB_PATH` → nonexistent) | `get_top_opportunities_from_snapshot()` → `[]`, **no crash** ✅ |
| Corrupt JSON cache (`.corp_actions_cache.json` → garbage) | `corp_actions` reload → **no crash** (backed up & restored, 6,796 bytes intact) ✅ |
| `BrokerFactory.create('paper')` | → `PaperBroker` ✅ |
| `BrokerFactory.create('totally_unknown_broker')` | → **`ValueError`** with valid-modes list ✅ |
| Weekend (Sat 2026-08-08 11:00) | `is_market_open` → **False** ✅ |
| Weekday in hours (Wed 11:00) / after hours (18:00) | True / **False** ✅ |
| NSE holiday (2026-01-26 Republic Day) | `is_holiday` → **True** ✅ |

All moved/altered files were restored. No production data touched.

---

## PHASE 8 — PERFORMANCE · ✅ PASS (hot paths excellent)

| Metric | Value | Verdict |
|--------|-------|---------|
| `import opportunity_finder` | 0.72 s | ✅ |
| `get_top_opportunities_from_snapshot()` | **0.03 s** (66 results) | ✅ excellent |
| Paper DB queries (count / open positions / recent signals) | **≤ 1 ms** | ✅ |
| Snapshot full latest-scan read (666 rows) | **4.3 ms** | ✅ |
| `import dashboard` (cold, network-bound) | **55.5 s** | ⚠️ I-8 |

Full detail in `PERFORMANCE_REPORT.md`.

---

## PHASE 9 — CODE HEALTH · ✅ PASS

- **Duplicate function defs within a single file:** none at module scope. Cross-file name repeats (`_connect`, `main`, `_fetch_vix`, `_stars`) are independent modules/classes — not defects.
- **Silent failures:** 0 one-line `except: pass`; 6 multiline `except: pass`, all catching **narrow** exceptions (`OSError`/`ImportError`/`ValueError`/`TypeError`) — acceptable. Broader `except Exception:` blocks log/continue.
- **Hardcoded paths:** none in `.py` (all via `os.path.expanduser`).
- **Hardcoded credentials/API keys in tracked files:** **none** — secrets confined to untracked `credentials.py`.
- **TODO/FIXME/HACK/XXX:** 0.
- **Imports not in requirements:** none (all external deps pinned; `patterns` is local).

---

## Conditions to lift to FULL approval

1. **I-1** Pin the runtime to an isolated environment (venv/pipx) so cron uses a locked dependency set.
2. **I-2** Add retry-with-backoff (and a Telegram fallback, once enabled) to `send_email()` so a transient DNS/SMTP blip cannot silently drop a daily report.
3. **I-3** Commit `intraday_entry.py` + `intraday_weights.py` (or explicitly remove them and the gate) so production source is fully version-controlled.
4. **I-4** Push `main` to `origin` (currently 4 commits ahead) and clean the working tree.
5. **I-5** Reconcile `health_check.sh` `EXPECTED_CRON_JOBS` with the real count so the safeguard stays meaningful.

Once I-1..I-3 are closed I would raise this to **APPROVED** and the score to ~9/10. As-is, I trust
V1 to keep **paper** trading unattended, but not to place **real-money** orders.
