# REGRESSION REPORT — ui/premium-redesign

**Date:** 2026-08-04 17:34 IST
**Branch under test:** `ui/premium-redesign` @ `62d3535`
**Base:** `main` @ `ca5f7d6` (merge-base `1461a62`; branch is +29 / −2 divergent)
**Working dir:** `/Users/bismoy.maharana/Documents/Personal/swing_screener_ui`
**Production (untouched):** `/Users/bismoy.maharana/Documents/Personal/swing_screener`
**Reviewer role:** Principal QA / SDET / Trading-Systems Engineer
**Verdict headline:** ❌ **DO NOT MERGE.** The *committed* state of the branch does not import.

---

## Executive Summary

The branch is functionally rich and, **as it exists in the working tree**, most subsystems
(snapshot, opportunity finder, paper engine, intraday log, replay, health/readiness reports)
run cleanly and handle failure modes gracefully. Data quality in the 21,769-row snapshot table
and the paper-trading DB is good — no duplicate rows, no out-of-range indicators, no look-ahead
bias in the replay engine.

**However, the branch is not mergeable and not release-ready today**, for reasons that are
independent of feature quality:

1. **`tab_intraday.py` is untracked.** `dashboard.py` (committed) does `from tab_intraday import
   render_intraday_tab` at module load. A clean checkout of `HEAD` — which is exactly what a merge
   into `main` produces — raises `ModuleNotFoundError` before the app can start. This is a hard
   merge blocker. It only "works" now because an uncommitted file happens to sit in the working tree.
2. **`replay.py` has 117 lines of uncommitted changes.** The tested behaviour ≠ the committed
   behaviour. Release hygiene fails.
3. **Two correctness/reporting bugs** were found that ship misleading numbers to the operator:
   a false "NSE holiday today" readiness gate, and a strategy win-rate that is diluted by
   non-entered signals (shows 52.7% where the true settled win rate is 77%, and "0 pending"
   while 52 trades are actually pending).

Everything else is WARN-level operational or technical-debt findings.

---

## Test Matrix (Phase 1–15)

| # | Phase | Result | Notes |
|---|-------|--------|-------|
| 1 | Project Health | ⚠️ WARN | All `.py` compile clean. No `requirements.txt`. `credentials.py` is 644 (world-readable) and holds a live SMTP password (gitignored, not committed). |
| 2 | Databases | ✅ PASS | Real DBs live in `~/` (`swing_screener_journal.db` 42 MB, `swing_paper_trading.db` 0.5 MB). 11 journal trades, 21,769 snapshots, 5 paper positions. No duplicate rows. (The repo-local `../swing_screener/swing_journal.db` is a 0-byte empty stub — unused.) |
| 3 | Snapshot Architecture | ⚠️ WARN | Module imports, data consistent (0 bad rows in 669-symbol latest scan, 0 dup symbols). **Snapshot is STALE** — last scan 09:51, ~7.7 h old, exceeds the 6 h stale threshold. |
| 4 | Dashboard Syntax/Import | ⚠️ WARN | No duplicate Streamlit keys, no duplicate functions, `ui_components` has no business-logic imports (clean tier separation). BUT committed import is broken — see Phase 8/10 / **C1**. |
| 5 | UI Component Validation | ✅ PASS | All 37 symbols imported from `ui_components` resolve. `ALERT_SCORE_WEIGHTS` is defined and used. |
| 6 | Backend Modules | ⚠️ WARN | `nse_holidays`, `corp_actions`, `replay`, `strategy_report`, `daily_health`, `readiness` all OK. `weekly_audit` exposes `generate_weekly_audit` (not `get_weekly_audit`) and is **orphaned** (no consumer). Readiness holiday bug (**H1**) + win-rate bug (**H2**) found here. |
| 7 | Paper Trading | ⚠️ WARN | `get_portfolio_state` / `get_open_positions` / `get_recent_exits` work. Portfolio ₹1,012,154 (+1.22%), 5 open positions. **0 completed exits** → analytics all-zero, equity curve only 2 points. Cycle unproven. |
| 8 | Intraday | ❌ FAIL (merge) | Today's log has 156 alerts (34 CRIT / 44 HIGH / 78 MED), all required fields present. BUT `tab_intraday.py` is **untracked** (**C1**) and `intraday_alert.py` (the writer) is **absent from the branch**. |
| 9 | Replay | ✅ PASS | No negative shifts, no look-ahead. Entry at signal-day close, forward-only walk, **stop checked before target intrabar** (conservative). Methodology sound. (Reporting layer has H2.) |
| 10 | Automation Dry-Run | ❌ FAIL | All 13 cron jobs point to **production**, not this branch. No intraday cron installed. `intraday_alert.py` missing from branch. Uncommitted `replay.py` + untracked `tab_intraday.py`. |
| 11 | Security | ⚠️ WARN | No secrets committed to git; `credentials.py` correctly gitignored. But it is world-readable (644) with a live SMTP password. Only 3 `getenv` uses — config is hardcoded, not env-driven. |
| 12 | Broker Abstraction | ✅ PASS (N/A) | `broker_abstraction`/`angel_broker` modules do not exist (script assumption). Actual `broker.py` / `broker_safety.py` import without auto-connect. |
| 13 | Failure Modes | ✅ PASS | Missing DB → `[]`; corrupt alert JSON → `[]`; missing snapshot → safe default dict (`is_stale=True`); empty opportunities → `[]` (never `None`). All graceful. |
| 14 | Performance | ✅ PASS | Module imports 0–30 ms; `opportunity_finder` 811 ms (heavy scan read). `dashboard.py` is 5,453 lines / 285 KB (monolith). |
| 15 | Code Quality | ⚠️ WARN | 3 unused imports in `dashboard.py` (`score_grade`, `signal_css`, `metric_card`). Very large render functions (`_render_entry_tab` 402 lines). Monolithic dashboard. |

---

## Issues Found

### 🔴 CRITICAL

#### C1 — Committed `dashboard.py` imports an untracked module (`tab_intraday`)
- **Description:** `dashboard.py:19` = `from tab_intraday import render_intraday_tab`, called at
  `dashboard.py:5080`. `tab_intraday.py` is **not tracked by git** (`git status` → `?? tab_intraday.py`;
  `git cat-file -e HEAD:tab_intraday.py` → not found; also not in `main`).
- **Reproduce:**
  ```bash
  git stash -u            # or: fresh clone / merge into main
  python3 -c "import ast; ast.parse(open('dashboard.py').read())"   # parses…
  python3 -c "import dashboard"   # ModuleNotFoundError: No module named 'tab_intraday'
  ```
  Equivalent: `git cat-file -e HEAD:tab_intraday.py` fails while `HEAD:dashboard.py` imports it.
- **Root cause:** New file was never `git add`-ed. The app currently runs only because the
  uncommitted working-tree copy exists on this machine.
- **Severity:** CRITICAL — merging the branch into `main` yields a dashboard that cannot import.
- **Fix:** `git add tab_intraday.py && git commit`. Then re-run the full import smoke test on a
  clean checkout.
- **Effort:** 5 min.

#### C2 — Tested state ≠ committed state (uncommitted `replay.py`, untracked cache)
- **Description:** `git status` shows ` M replay.py` (117 uncommitted insertions incl. the entire
  `run_intraday_replay` function — absent from `HEAD:replay.py`) and `?? .corp_actions_cache.json`.
- **Reproduce:** `git diff --stat replay.py` → `117 insertions`; `git show HEAD:replay.py | grep -c run_intraday_replay` → `0`.
- **Root cause:** Work in progress not committed before declaring the branch an RC.
- **Severity:** CRITICAL (release hygiene) — no reviewer can trust that what was tested is what merges.
- **Fix:** Commit or revert `replay.py`; add `.corp_actions_cache.json` to `.gitignore`. Re-test after commit.
- **Effort:** 15 min.

### 🟠 HIGH

#### H1 — Readiness falsely reports "NSE holiday today" on any normal weekday after 15:30
- **Description:** `readiness._check_holiday()` (readiness.py:59-65) calls `is_market_open()` and, when
  it returns `False`, emits `"NSE holiday today — next trading day: …"`. `is_market_open()` is
  time-of-day gated, so it is `False` after 15:30 on ordinary trading days.
- **Evidence:** For 2026-08-04 (a Tuesday, `is_holiday()==False`, not in the holiday list) at 17:34,
  `readiness.get_readiness_report()` → WARN "NSE holiday today". Meanwhile `daily_health` correctly
  says "Market open today. Next holiday: 15 Aug (11d)". The two modules disagree.
- **Root cause:** Conflates "market currently closed" with "exchange holiday". Should call
  `is_holiday(today)` / `is_weekday(today)` instead of `is_market_open()`.
- **Severity:** HIGH — this is a *production-readiness gate* shown to the operator; a false holiday
  banner erodes trust and could mask a genuine holiday check.
- **Fix:** In `_check_holiday`, use `nse_holidays.is_holiday()` + weekend check; keep the market-hours
  status in the separate "Market Hours" check that already exists.
- **Effort:** 30 min + test.

#### H2 — Strategy win-rate diluted by non-entered signals; "pending" counter always 0
- **Description:** `ReplayResult` (replay.py:302-311):
  `self.win_rate = wins/self.total` where `self.total = len(trades)` includes signals that never
  entered (outcome `"PENDING"`), and `self.pending = sum(1 for t in trades if "outcome" not in t)` —
  but pending trades carry `outcome="PENDING"`, so this always returns 0.
- **Evidence:** `run_replay(7, 65)` → 165 trades, outcome dist `{WIN:87, LOSS:26, PENDING:52}`.
  `win_rate_pct = 52.7%` (= 87/165) while settled win rate = 87/113 = **77.0%**. `strategy_report`
  then prints `"Win rate 52.7% (87W / 26L / 0BE / 0 pending)"` — internally inconsistent
  (87/(87+26) ≠ 52.7%, and "0 pending" while 52 are pending). EV (`wr × avg_win + (1-wr) × avg_loss`)
  is computed off the diluted `wr`, understating expectancy.
- **Root cause:** Denominator should be settled trades (`wins+losses+break_even`); pending detection
  should test `outcome == "PENDING"`, not key-absence.
- **Severity:** HIGH — these metrics are surfaced on the dashboard's strategy report and feed the
  operator's confidence in the edge. Understated EV is conservative, but the self-contradictory
  display and wrong denominator are a correctness defect.
- **Fix:** `settled = wins+losses+break_even`; `win_rate = wins/settled`; `pending = count(outcome=="PENDING")`.
  Keep total-signal and no-entry counts as separate reported fields.
- **Effort:** 1 h + regression of strategy_report/dashboard.

### 🟡 MEDIUM

- **M1 — `credentials.py` world-readable (644) with live SMTP password.** Gitignored (good) but any
  local user can read `SMTP_PASS`/email. Fix: `chmod 600 credentials.py`; prefer env vars / macOS
  keychain. Effort: 5 min.
- **M2 — Snapshot STALE (7.7 h).** `snapshot_freshness → "stale"`; both readiness and daily_health
  FAIL on it. This is operational (scheduler cadence), not code, but it gates every "ready?" surface.
  Fix: confirm the paper/screener scan cron cadence vs the 6 h threshold. Effort: config.
- **M3 — `weekly_audit.py` orphaned.** `generate_weekly_audit` has no consumer (`grep` finds it only
  in its own file); dashboard/tabs never call it. Dead code or missing wiring. Effort: decide + wire/remove.
- **M4 — Automation not wired to the branch.** All cron entries target `…/swing_screener` (prod);
  `intraday_alert.py` (the log writer the UI depends on) is absent from the branch; no intraday cron
  exists (daily_health: "intraday cron NOT installed"). The 156 alerts today came from prod/manual runs.
- **M5 — Paper trading has 0 completed exits.** `exits` table empty; `get_performance_stats()` returns
  all zeros; equity curve = 2 points. The strategy has open positions but no closed round-trip — analytics
  and drawdown/sharpe are effectively unvalidated.

### 🟢 LOW

- **L1 — No `requirements.txt` / manifest.** Environment is non-reproducible; onboarding/CI cannot pin deps.
- **L2 — Unused imports in `dashboard.py`:** `score_grade`, `signal_css`, `metric_card`.
- **L3 — Monolith:** `dashboard.py` 5,453 lines; `_render_entry_tab` 402 lines, `_build_card_v2` 194,
  `tab_intraday.render_intraday_tab` 308, `tab_alerts.render_alerts_tab` 268. Maintainability risk.
- **L4 — `.corp_actions_cache.json` untracked and not in `.gitignore`** (only `universe_cache.json` is) —
  risk of accidentally committing a cache artifact.
- **L5 — Readiness overall FAIL includes "Universe cache missing"** (`universe_cache.json` absent in the
  branch dir; prod has it). Run `python3 universe.py` or point at the shared cache.

---

## Performance Findings

- Module import latency healthy: `nse_holidays` 3 ms, `readiness` 7 ms, `daily_health` 16 ms,
  `strategy_report` 2 ms, `corp_actions` 30 ms, `snapshot` 0 ms.
- `opportunity_finder` import + first call ≈ **811 ms** (reads/derives from 21k-row snapshot). Acceptable
  for a batch/on-refresh path but should be cached (`@st.cache_data`) so every Streamlit rerun doesn't pay it.
- `dashboard.py` is a **285 KB / 5,453-line** single module. Streamlit re-executes the whole script on
  each interaction; the size + several 200–400-line render functions will slow reruns and complicate review.

## Security Findings

- ✅ No secrets tracked in git; `credentials.py` gitignored; no secret files under version control.
- ✅ `notify.py` uses Mailjet SMTP (`in-v3.mailjet.com`) — matches `main`; **no SMTP regression on merge.**
- ⚠️ **M1**: `credentials.py` mode 644 exposes a live SMTP password to any local user.
- ⚠️ Config secrets are hardcoded in `credentials.py`/`config.py` rather than env-driven (3 `getenv` sites total).
- ✅ Broker modules import without auto-connecting; execution mode defaults to `paper`.

## Architecture Assessment

- **Tier separation is good:** `ui_components.py` imports only `datetime` + `streamlit` — no DB/IO/business
  logic. All 37 UI helpers imported by the dashboard resolve. No duplicate Streamlit keys, no duplicate defs.
- **Single-source-of-truth snapshot design is sound** and consumed by opportunity_finder; replay methodology
  is bias-free and conservative.
- **Weak spots:** monolithic `dashboard.py`; an orphaned module (`weekly_audit`); a writer/reader split
  where the reader (`tab_intraday`/`tab_alerts`) lives in the branch but the writer (`intraday_alert.py`)
  lives only in `main`/prod — fragile across the merge boundary.

## Technical Debt

1. 5,453-line dashboard monolith with 400-line render functions (L3).
2. Missing dependency manifest (L1).
3. Dead/unwired module `weekly_audit` (M3) + unused imports (L2).
4. Config/secrets hardcoded instead of env/secret-store (Security).
5. Paper analytics unexercised (0 exits) — no closed-trade regression data (M5).

---

## Final Verdict

### 1. Would you merge this branch into `main` today?
**No.** `tab_intraday.py` is untracked, so the committed dashboard fails to import on a clean
checkout/merge (C1), and `replay.py` carries 117 uncommitted lines (C2). These are hard blockers
regardless of feature quality. Fixing them is ~20 minutes, after which re-test on a clean checkout.

### 2. Is it safe for continuous paper trading?
**Only via the existing production tree, not via this branch.** Paper cron jobs run against
`…/swing_screener` and the paper engine there is healthy. This *branch* is not wired to automation,
has 0 completed paper exits (unproven round-trip), and surfaces misleading strategy metrics (H2).
Safe to keep prod paper trading running; not safe to cut over to this branch's automation yet.

### 3. Is it production-ready?
**No.** Committed state is non-importable (C1), release hygiene fails (C2), and two operator-facing
numbers are wrong (H1 false holiday, H2 win-rate/pending). Readiness itself reports overall **FAIL**.

### 4. Top 10 remaining risks
1. Committed dashboard cannot import — `tab_intraday.py` untracked (C1).
2. Uncommitted `replay.py`; merged behaviour ≠ tested behaviour (C2).
3. False "NSE holiday" readiness gate every afternoon (H1).
4. Diluted/self-contradictory strategy win-rate & broken pending counter (H2).
5. Intraday writer (`intraday_alert.py`) absent from branch; UI depends on its output (M4).
6. Snapshot staleness (7.7 h) gates all readiness surfaces; scheduler cadence unverified (M2).
7. Live SMTP password in a world-readable file (M1).
8. Paper strategy has no closed trades — drawdown/sharpe/expectancy unvalidated (M5).
9. No dependency manifest → non-reproducible deploys/CI (L1).
10. Monolithic dashboard raises regression risk on every future change (L3).

### 5. Readiness score: **4 / 10**
**Justification:** Core engines (snapshot, opportunity finder, paper engine, replay) are well-built,
data is clean, failure handling is graceful, and architecture tiering is disciplined — that earns a
solid base. But an RC is judged on its *committed, reproducible* state, and there the branch does not
even import (C1), ships uncommitted work (C2), fails its own readiness gate, and displays two wrong
operator-facing metrics (H1, H2). Those are release-blocking. The fixes are small and well-scoped;
after committing the missing files, correcting the holiday and win-rate logic, and demonstrating a
clean-checkout import + one closed paper trade, this would rise toward 7–8/10.
