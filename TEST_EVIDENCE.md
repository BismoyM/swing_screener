# TEST EVIDENCE — ui/premium-redesign

**Date:** 2026-08-04 17:34 IST
**Branch:** `ui/premium-redesign` @ `62d3535` · **Base:** `main` @ `ca5f7d6`
**Working dir:** `/Users/bismoy.maharana/Documents/Personal/swing_screener_ui`
All commands were executed read-only. No project files were modified; scratch test
artifacts were created inside the project dir and deleted afterward.

---

## Commands Executed (with actual output)

### Phase 1 — Project Health
```
$ python3 -m py_compile dashboard.py ui_components.py tab_alerts.py   → OK
$ for f in *.py; do python3 -m py_compile "$f"; done                  → All compiled OK (no FAIL)
$ cat requirements.txt                                                → (absent)
$ ls .env*                                                            → (none)
$ git check-ignore credentials.py                                     → credentials.py (IS gitignored)
$ ls -l credentials.py                                                → -rw-r--r--@  (644, world-readable)
```
`credentials.py` contains live values (SMTP_PASS, EMAIL_FROM/TO, CHAT_ID, EXECUTION_MODE="paper").

### Phase 2 — Databases
```
$ find . ../swing_screener -name "*.db"       → ../swing_screener/swing_journal.db  (0 bytes, empty stub)
$ grep DB_PATH *.py                            → real DBs are ~/swing_screener_journal.db + ~/swing_paper_trading.db
$ ls -la ~/*.db
  -rw-r--r--  499712    /Users/…/swing_paper_trading.db
  -rw-r--r--  42070016  /Users/…/swing_screener_journal.db
```
Journal DB tables: `trades` (11 rows), `scan_snapshots` (21,769 rows), `sqlite_sequence`.
Paper DB tables: `portfolio` (1), `positions` (5), `orders` (5), `signals` (2519), `exits` (0),
`daily_snapshots` (2), `paper_settings` (3), `pending_approvals` (0).
```
$ # duplicate / freshness check
Recent scan_time batches: 2026-08-04T09:51:39=669, 09:44:42=668, 09:41:56=674 …
Latest scan_time: 2026-08-04T09:51:39   Distinct symbols: 669   Duplicate symbols: 0
```

### Phase 3 — Snapshot Architecture
```
$ python3 -c "import snapshot; print(snapshot.get_latest_scan())"
{'scan_time':'2026-08-04T09:51:39','symbol_count':669,'top_score':95,'avg_score':60.5,
 'freshness':'stale','is_stale':True,'version_ok':True,'indicator_version':'v3','score_version':'v5'}

$ get_top_opportunities_from_snapshot()  → list, len=65  (never None)
  sample: GHCLTEXTIL score=95 entry=[111.22,115.57] stop=105.10 t1=124.90 rr=4.0

$ # random 5-symbol consistency (latest scan)
ASHIANA close=383.8 ez=[380.85,385.72] stop=365.89 t1=435.9 rsi=54.2 adx=45.5 score=69
NCC      close=145.37 ez=[141.92,145.32] stop=138.56 t1=152.8 rsi=56.6 score=52
INDUSINDBK close=1021.1 ez=[998.83,1023.73] stop=973.99 t1=1077.85 score=63
CNL      close=1010.95 ez=[918.71,967.82] stop=862.76 t1=1080.25 adx=73.7 score=76
DCAL     close=188.3 ez=[186.03,189.24] stop=179.89 t1=204.5 rsi=41.8 score=42
Consistency issues in sample: 0    Global bad rows (close<=0/atr<0/rsi oob): 0
```

### Phase 4 — Dashboard Syntax / Import
```
$ # duplicate Streamlit key literals in dashboard.py → 23 literals, 23 unique → none duplicate
$ # duplicate function names in ui_components.py     → 37 funcs, 0 duplicates
$ # business-logic imports in ui_components.py       → none (imports only: datetime, streamlit)
```

### Phase 5 — UI Component Validation
```
$ # 37 symbols imported from ui_components → MISSING in ui_components: none — all resolve
$ grep ALERT_SCORE_WEIGHTS tab_alerts.py → defined ("= {") and used ("w = ALERT_SCORE_WEIGHTS")
```

### Phase 6 — Backend Modules
```
OK   nse_holidays   OK corp_actions   OK replay   OK strategy_report   OK daily_health   OK readiness
WARN weekly_audit missing=['get_weekly_audit']   (actual: generate_weekly_audit)

$ nse_holidays: is_market_open()=False  next_trading_day=2026-08-05
                get_holidays_remaining()=[2026-08-15, 2026-10-02, 2026-10-20, 2026-10-21, 2026-11-04, 2026-12-25]
$ nse_holidays.is_holiday(2026-08-04)=False   weekday=1 (Tuesday)

$ readiness.get_readiness_report()  → overall: FAIL (9 checks)
  WARN Market Hours   — Market closed — post 15:30
  WARN NSE Holiday    — NSE holiday today — next trading day: 2026-08-05     ← FALSE (H1)
  PASS Kill Switch / Execution Mode(PAPER) / Daily Risk Limits
  WARN Snapshot Freshness — stale — last scan 2026-08-04 09:51
  PASS Capital & Cash — ₹268,255 available (89%) — 4 slot(s) open   (source: journal + config.CAPITAL)
  FAIL Universe Cache — missing — run: python3 universe.py
  PASS Open Positions — 1/5 positions open   (source: journal, i.e. LIVE account)

$ daily_health.get_health_report()  → overall: FAIL (6 PASS / 2 WARN / 1 FAIL)
  FAIL snapshot_freshness — Stale
  PASS cron_status — 8 cron job(s) active
  PASS paper_engine — DB OK (0.48 MB)
  WARN broker_status — No broker API key — paper mode
  PASS replay_status — 7d: 165 signals, 52.7% win, EV=+1.05%/trade
  PASS holiday_status — Market open today. Next holiday: 15 Aug (11d)   ← CONTRADICTS readiness H1
  WARN automation_status — intraday_alert.py ✓ | intraday cron NOT installed

$ strategy_report.generate_strategy_report(days=7)
  meta: v5.4/v3/v5, min_score=65, 2026-07-28 → 2026-08-04
  replay: total_signals=165, settled_trades=113, wins=87, losses=26, break_even=0, pending=0,
          win_rate_pct=52.7, avg_win=2.41, avg_loss=-1.38, EV=1.05, profit_factor=5.85, maxDD=-6.72

$ corp_actions.get_alerts_for_open_trades()  → list, count=0
```

### Phase 6 — H1 / H2 root-cause evidence
```
$ grep -n holiday readiness.py
59 def _check_holiday():
61   from nse_holidays import is_market_open, get_next_trading_day
62   if not is_market_open():
63     next_day = get_next_trading_day()
64     return _WARN, f"NSE holiday today — next trading day: {next_day}"   ← uses market-hours as holiday proxy

$ from replay import run_replay; r=run_replay(7, min_score=65)
  total trades: 165   outcome distribution: {'WIN':87, 'LOSS':26, 'PENDING':52}
  wins=87 losses=26 BE=0 pending=0                    ← pending counter WRONG (52 real)
  win_rate (wins/total)=52.7    win_rate over settled (wins/(wins+losses))=77.0
$ replay.py:310  self.win_rate = wins/self.total       (total includes 52 pending)
$ replay.py:308  self.pending  = sum(1 for t in trades if "outcome" not in t)   (pending have outcome="PENDING")
```

### Phase 7 — Paper Trading
```
$ get_portfolio_state()
  {cash:527562.15, equity_value:484592.65, total_value:1012154.8, total_pnl:12154.8,
   total_pnl_pct:1.22, n_positions:5, capital_deployed_pct:48.5, updated_at:2026-08-04 09:21:23}
$ get_open_positions() → 5
  HESTERBIO +0.21% | GANESHBE +7.57% | TTKPRESTIG -4.6% | PFOCUS +7.1% | KPITTECH +3.82%
$ get_recent_exits() → 0     get_signals_today() → 20
$ paper_analytics.get_performance_stats() → total_trades=0, win_rate=0, profit_factor=0 (all zero — no exits)
$ paper_analytics.get_equity_curve() → 2 points   (exits=0, daily_snapshots=2)
```
NOTE: `paper_engine.get_paper_portfolio` (script name) does not exist; real API is `get_portfolio_state`.

### Phase 8 — Intraday
```
$ tab_intraday.py parses OK; public: render_intraday_tab, DECISION_CONFIG, SIGNAL_LABELS, AUTO_REFRESH_SECONDS
$ intraday_log_2026-08-04.json → 156 alerts   by tier {CRITICAL:34, HIGH:44, MEDIUM:78}
  required fields [logged_at,symbol,exchange,tier,price,price_chg,vol_ratio,volume] → all present
  sample: DIGILOGIC.BO CRITICAL price=161.3 chg=37.1% vol_ratio=15.4 volume=511200
$ ls intraday_alert.py           → MISSING in RC branch
$ ls ../swing_screener/intraday_alert.py → present (23,692 bytes) in prod only
```

### Phase 9 — Replay Look-Ahead
```
$ negative-shift occurrences: 0   look-ahead heuristic: CLEAN
$ replay.py:8-11  entry on close of signal day, exit at stop/T1/T2/time-stop(20 bars), forward walk
$ simulate_exit(): checks stop FIRST (worst-case intrabar) then T2 then T1 — conservative, no bias
```

### Phase 10 — Automation
```
$ crontab -l | grep swing   → 13 jobs, ALL pointing to …/swing_screener (PROD), none to the RC branch
  (morning 08:30, screener 09:00, entry 09:50, eod 15:40, paper_scan 09:20,
   paper_monitor * 9-15, paper_eod 15:30, weekly Sat, health Sun, check_prod 07:55, health_check 16:00)
  → NO intraday cron entry
$ py_compile: morning_brief.py OK, entry_report.py OK, paper_scheduler.py OK, automate.py OK,
              intraday_alert.py → MISSING (branch)
$ git status --porcelain
   M replay.py
  ?? .corp_actions_cache.json
  ?? tab_intraday.py
$ git diff --stat replay.py                → 117 insertions (run_intraday_replay uncommitted)
$ git show HEAD:replay.py | grep -c run_intraday_replay → 0
$ git cat-file -e HEAD:tab_intraday.py     → NOT in committed tree
$ git cat-file -e main:tab_intraday.py     → NOT in main
$ git show HEAD:dashboard.py | grep tab_intraday → 19: from tab_intraday import render_intraday_tab
  ⇒ committed dashboard imports a module absent from the commit → ImportError on clean checkout (C1)
$ git merge-base main HEAD = 1461a62 ; branch +29 / main +2 (divergent)
$ git cat-file -e main:intraday_alert.py   → YES (main retains the intraday writer)
```

### Phase 11 — Security
```
$ grep hardcoded secrets in tracked *.py           → none (excluding getenv/example/None)
$ git ls-files | grep -Ei "credential|secret|.env" → only credentials.py.example (no real secrets tracked)
$ grep -c os.environ|getenv|dotenv *.py            → 3 total (config mostly hardcoded)
$ notify.py:1160  smtplib.SMTP("in-v3.mailjet.com",587)   (== main:notify.py → no SMTP regression)
```

### Phase 12 — Broker Abstraction
```
$ import broker_abstraction → No module named 'broker_abstraction'   (does not exist)
$ import angel_broker       → No module named 'angel_broker'          (does not exist)
$ import broker             → OK (no auto-connect)
$ import broker_safety      → OK (no auto-connect)
```

### Phase 13 — Failure Modes
```
$ get_top_opportunities_from_snapshot() → list len=65 (returns None? False)   PASS contract
$ journal.get_open_trades() w/ DB_PATH=nonexistent → [] (len 0)               PASS graceful
$ tab_alerts._load_alerts() over corrupt JSON      → [] (list)               PASS graceful
$ snapshot.get_latest_scan() w/ DB_PATH=nonexistent → {'scan_time':None,'symbol_count':0,'is_stale':True}  PASS
```

### Phase 14 — Performance
```
nse_holidays 3ms | readiness 7ms | daily_health 16ms | strategy_report 2ms |
corp_actions 30ms | snapshot 0ms | opportunity_finder 811ms
wc -l: dashboard.py 5453 | ui_components.py 919 | tab_alerts.py 571
```

### Phase 15 — Code Quality
```
Large functions (>80 lines):
  dashboard.py: _render_entry_tab(402), _build_card_v2(194), _render_paper_controls(187), _build_entry_card(145)
  ui_components.py: position_card(153)
  tab_alerts.py: render_alerts_tab(268)   tab_intraday.py: render_intraday_tab(308)
  replay.py: run_intraday_replay(112), simulate_exit(95)
  opportunity_finder.py: get_top_opportunities(167), _compute_indicators(147),
                         get_top_opportunities_from_snapshot(135), _compute_levels(91)
Unused imports (heuristic):
  ui_components.py: ['annotations']  (false positive — __future__)
  dashboard.py:     ['score_grade','signal_css','metric_card']
  tab_alerts.py:    clean
```

---

## Modules Tested (import + functional)

`snapshot`, `opportunity_finder`, `nse_holidays`, `corp_actions`, `replay`, `strategy_report`,
`daily_health`, `readiness`, `weekly_audit`, `paper_engine`, `paper_analytics`, `tab_intraday`,
`tab_alerts`, `ui_components`, `journal`, `broker`, `broker_safety`, `notify` (SMTP inspection),
`dashboard` (AST parse + committed-import analysis).

## Database Queries Used

- `SELECT name FROM sqlite_master WHERE type='table'` on both `~/swing_screener_journal.db` and
  `~/swing_paper_trading.db`; per-table `COUNT(*)` + `PRAGMA table_info`.
- `SELECT scan_time, COUNT(*) … GROUP BY scan_time ORDER BY scan_time DESC LIMIT 5` (freshness/batches).
- `SELECT symbol, COUNT(*) c … WHERE scan_time=? GROUP BY symbol HAVING c>1` (duplicate symbols → 0).
- `SELECT COUNT(*) … WHERE scan_time=? AND (close<=0 OR atr<0 OR rsi<0 OR rsi>100)` (bad rows → 0).
- Random 5-row `SELECT *` from the latest scan for level/indicator sanity.
- Paper DB counts: `daily_snapshots`=2, `exits`=0, `signals`=2519.

## Sample Outputs (captured above)

- **Readiness report** — overall FAIL, 9 checks (incl. false "NSE holiday today").
- **Daily health report** — overall FAIL, 6P/2W/1F (holiday_status correctly "Market open today").
- **Strategy report (7d)** — 165 signals / 113 settled, win_rate 52.7% (settled 77%), EV +1.05%, PF 5.85.
- **Paper portfolio** — ₹1,012,154 total (+1.22%), 5 open positions, 0 exits.

## Logs Examined

- `../swing_screener/intraday_log_2026-08-04.json` — 156 alerts, all required fields present.
- `crontab -l` — 13 scheduled jobs, all targeting the production directory.
- `git status` / `git diff` / `git cat-file` — branch divergence and uncommitted/untracked state.

## Issues Reproduced

| ID | Reproduced | Command / Evidence |
|----|-----------|--------------------|
| C1 | ✅ | `git cat-file -e HEAD:tab_intraday.py` → absent, while `HEAD:dashboard.py:19` imports it → ImportError on clean checkout |
| C2 | ✅ | `git status` ` M replay.py`, `?? tab_intraday.py`; `git diff --stat replay.py`=117 ins; `HEAD:replay.py` lacks `run_intraday_replay` |
| H1 | ✅ | `readiness` says "NSE holiday today" for 2026-08-04 while `is_holiday(2026-08-04)=False` and `daily_health` says "Market open today" |
| H2 | ✅ | `run_replay(7,65)` outcome `{WIN:87,LOSS:26,PENDING:52}`; win_rate 52.7% vs settled 77%; pending counter reports 0 |
| M1 | ✅ | `ls -l credentials.py` → `-rw-r--r--` with live `SMTP_PASS` |
| M2 | ✅ | `snapshot.get_latest_scan()['freshness']='stale'` (last scan 7.7 h prior) |
| M3 | ✅ | `grep -rl weekly_audit dashboard.py tab_*.py` → no consumer; only self-referenced |
| M4 | ✅ | `intraday_alert.py` missing from branch; `crontab` has no intraday job |
| M5 | ✅ | paper `exits`=0; `get_performance_stats()` all-zero; equity curve 2 points |

## Scratch/Cleanup

Temporary test files were written **inside the project dir** (never /tmp) and removed:
`__qa_corrupt_test.json`, `__nonexistent_test.db*`, `__nonexistent_snap.db*`.
Final `ls __* *test*.db` → clean. Only `REGRESSION_REPORT.md` and `TEST_EVIDENCE.md` were created.
