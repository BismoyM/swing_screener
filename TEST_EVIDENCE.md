# Test Evidence

Validation date: 2026-08-04  
Repository: `/Users/bismoy.maharana/Documents/Personal/swing_screener`  
Branch: local `main`

This file records commands executed and material evidence. Some command output was truncated by the execution harness because workflows produced very large yfinance/network error logs; the important pass/fail lines are preserved here.

## Commands executed

### Workspace and git

```bash
pwd
ls -la
find . -maxdepth 2 -type f | sort | sed -n '1,200p'
git status --short --branch
git log --oneline -5
```

Evidence:

```text
/Users/bismoy.maharana/Documents/Personal/swing_screener
## main...origin/main [ahead 33]
 M install_schedule.py
 M paper_scheduler.py
?? intraday_active.json
?? intraday_cooldown.json
?? intraday_entry.py
?? intraday_log_2026-08-04.json
?? intraday_universe.json
?? intraday_weights.py
```

Latest commits observed:

```text
70e8606 Fix MF tab: kpi_strip returns HTML string, must wrap with glass_panel+st.markdown
5e53173 Restore MF portfolio tab (💼 MF)
67f48ba Merge branch 'ui/premium-redesign'
8213257 Regression fixes: C1 C2 H1 H2 + security + gitignore
62d3535 Add global alert banner: shows NEW CRITICAL/HIGH alerts from last 15 min above all tabs
```

### Python and dependency environment

```bash
python3 --version
python --version || true
ls -la requirements.txt pyproject.toml setup.py Pipfile poetry.lock .venv venv env 2>/dev/null || true
python3 -m pip --version
python3 -m pip list --format=freeze | sed -n '1,160p'
env | sort | rg -n 'ANGEL|ZERODHA|KITE|FYERS|UPSTOX|EMAIL|SMTP|TELEGRAM|EXECUTION_MODE|PAPER|STREAMLIT|PYTHON|VIRTUAL_ENV'
```

Evidence:

```text
Python 3.9.6
zsh: command not found: python
pip 21.2.4
VIRTUAL_ENV UNSET
EXECUTION_MODE UNSET
ANGEL_API_KEY UNSET
ANGEL_ONE_API_KEY UNSET
ANGEL_CLIENT_ID UNSET
EMAIL_USER UNSET
SMTP_USER UNSET
TELEGRAM_BOT_TOKEN UNSET
```

No dependency manifest or venv was found at repo root.

Selected installed packages:

```text
streamlit==1.50.0
pandas==2.3.3
numpy==2.0.2
yfinance==1.2.0
smartapi-python==1.5.5
pytest==8.4.2
plotly==6.9.0
requests==2.31.0
```

### Syntax and tests

```bash
python3 -m compileall -q .
mkdir -p /private/tmp/swing_screener_pycache
PYTHONPYCACHEPREFIX=/private/tmp/swing_screener_pycache python3 -m compileall -q .
python3 -m pytest -q
```

Evidence:

```text
Initial compile failed due Python writing pyc files outside the sandbox:
PermissionError: Operation not permitted: /Users/.../Library/Caches/com.apple.python/...

Compile with PYTHONPYCACHEPREFIX=/private/tmp/swing_screener_pycache passed.

pytest:
210 passed, 2 failed
```

The two pytest failures were both py_compile cache permission failures from tests that invoke `python3 -m py_compile` without redirecting bytecode cache:

```text
FAILED tests/test_dashboard.py::TestSmokeTest::test_all_module_files_compile
FAILED tests/test_dashboard.py::TestSmokeTest::test_dashboard_compiles
PermissionError: Operation not permitted: /Users/.../Library/Caches/com.apple.python/...
```

Assessment: direct syntax is OK when bytecode cache is writable; test harness is environment-sensitive.

### Import smoke test

```bash
PYTHONDONTWRITEBYTECODE=1 python3 - <<'PY'
import importlib, pathlib, time
mods=[]
for p in pathlib.Path('.').glob('*.py'):
    if p.name.startswith('test_') or p.name == 'credentials.py':
        continue
    mods.append(p.stem)
fail=[]
for m in sorted(mods):
    try:
        importlib.import_module(m)
        print(f'IMPORT OK {m}')
    except Exception as e:
        print(f'IMPORT FAIL {m}: {type(e).__name__}: {e}')
        fail.append((m,type(e).__name__,str(e)))
print(f'SUMMARY imports={len(mods)} failures={len(fail)}')
PY
```

Evidence:

```text
SUMMARY imports=67 failures=4
FAIL_DETAIL ('batch_pretrade', 'ImportError', "cannot import name '_fetch_nifty_regime' from 'pretrade_check'")
FAIL_DETAIL ('paper_analytics', 'OperationalError', 'attempt to write a readonly database')
FAIL_DETAIL ('paper_engine', 'OperationalError', 'attempt to write a readonly database')
FAIL_DETAIL ('paper_risk', 'OperationalError', 'attempt to write a readonly database')
```

Additional observed warnings during import:

```text
Failed to get ticker '^NSEI' reason: Could not resolve host: guce.yahoo.com
Failed to get ticker '^INDIAVIX' reason: Could not resolve host: guce.yahoo.com
```

### Dashboard startup

```bash
python3 -m streamlit run dashboard.py --server.port 8502 --server.headless true --browser.gatherUsageStats false
python3 -m streamlit run dashboard.py --server.port 8503 --server.headless true --browser.gatherUsageStats false
curl -I --max-time 10 http://localhost:8503
curl --max-time 10 http://localhost:8503/_stcore/health
```

Evidence:

```text
Port 8502 is already in use

You can now view your Streamlit app in your browser.
Local URL: http://localhost:8503
Network URL: http://192.168.1.4:8503

HTTP/1.1 200 OK
/_stcore/health => ok
```

Shutdown warning:

```text
Please replace `use_container_width` with `width`.
`use_container_width` will be removed after 2025-12-31.
```

### Dashboard tabs inspected

```bash
sed -n '1308,1330p' dashboard.py
rg -n 'Home|Screener|Entry|Portfolio|Paper|Intraday|Alerts|Holdings|Journal|IPO|AI Command|System|st.tabs' dashboard.py
```

Evidence:

```text
["Home", "Market", "Screener", "Entry",
 "Portfolio", "💼 MF", "Journal", "IPO", "📄 Paper", "⚡ Intraday", "🚨 Alerts", "System"]
```

No top-level `Holdings` or `AI Command Center` tab was found.

### Database inventory and integrity

```bash
find . -maxdepth 2 -name '*.db' -o -name '*.sqlite' -o -name '*.sqlite3' | sort
PYTHONDONTWRITEBYTECODE=1 python3 - <<'PY'
import os, sqlite3, pathlib
dbs=sorted(pathlib.Path('.').glob('*.db'))+sorted(pathlib.Path.home().glob('*swing*.db'))
for db in dbs:
    p=str(db.resolve())
    con=sqlite3.connect(f'file:{p}?mode=ro', uri=True)
    print('DB', p, 'size', db.stat().st_size)
    print('integrity', con.execute('PRAGMA integrity_check').fetchone()[0])
    print('tables', [t[0] for t in con.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")])
    con.close()
PY
```

Evidence:

```text
DB /Users/bismoy.maharana/Documents/Personal/swing_screener/swing_journal.db size 0
integrity ok
tables []

DB /Users/bismoy.maharana/swing_paper_trading.db size 499712
integrity ok
tables ['daily_snapshots', 'exits', 'orders', 'paper_settings', 'pending_approvals', 'portfolio', 'positions', 'signals', 'sqlite_sequence']

DB /Users/bismoy.maharana/swing_screener_journal.db size 42070016
integrity ok
tables ['scan_snapshots', 'sqlite_sequence', 'trades']
```

Important row counts:

```text
scan_snapshots: 21769
trades: 11
paper positions: 5
paper signals: 2519
paper orders: 5
paper exits: 0
```

Latest timestamps:

```text
scan_snapshots scan_time: 2026-07-31T11:08:42 to 2026-08-04T09:51:39
paper portfolio updated_at: 2026-08-04 09:21:23
paper positions updated_at: 2026-08-04 15:30:05 to 2026-08-04 15:30:08
paper signals created_at: 2026-07-31 00:27:21 to 2026-08-04 09:21:23
```

### Snapshot sample and parity check

```bash
PYTHONDONTWRITEBYTECODE=1 python3 - <<'PY'
import sqlite3, json, os
DB=os.path.expanduser('~/swing_screener_journal.db')
con=sqlite3.connect(DB); con.row_factory=sqlite3.Row
latest=con.execute('SELECT MAX(scan_time) FROM scan_snapshots').fetchone()[0]
rows=con.execute('SELECT * FROM scan_snapshots WHERE scan_time=? ORDER BY RANDOM() LIMIT 20', (latest,)).fetchall()
print('latest_scan_time', latest, 'sample_count', len(rows))
PY
```

Evidence:

```text
latest_scan_time 2026-08-04T09:51:39 sample_count 20
duplicates symbol, scan_time []
```

Comparison against `opportunity_finder.get_top_opportunities_from_snapshot()`:

```text
snapshot_loader_count 65
COMPARE GHCLTEXTIL loader_present True mismatches []
COMPARE COMSYN loader_present True mismatches []
COMPARE EXIDEIND loader_present False
COMPARE HESTERBIO loader_present False
COMPARE KTKBANK loader_present True mismatches []
COMPARE APCOTEXIND loader_present False
COMPARE ESAFSFB loader_present False
COMPARE LXCHEM loader_present False
COMPARE NIVABUPA loader_present True mismatches []
COMPARE SAMBHV loader_present False
```

Interpretation: numeric fields matched where rows were present, but not all latest snapshot rows flow through the loader.

### CLI/workflow entry points

```bash
python3 automate.py --help || true
python3 paper_scheduler.py --help || true
python3 intraday_entry.py --help || true
python3 intraday_alert.py --help || true
python3 replay.py --help || true
python3 readiness.py --help || true
python3 daily_health.py --help || true
python3 corp_actions.py --help || true
python3 weekly_audit.py --help || true
python3 entry_report.py --help || true
python3 opportunity_finder.py --help || true
python3 morning_brief.py --help || true
```

Evidence:

```text
Usage: python3 automate.py {morning|entry|eod|weekly}
Usage: python3 paper_scheduler.py [scan/monitor/eod/morning/status] [--dry]
intraday_entry.py argparse help displayed
intraday_alert.py argparse help displayed
replay.py argparse help displayed
weekly_audit.py argparse help displayed
```

Counter-evidence:

```text
readiness.py --help executed readiness checks
daily_health.py --help executed health report
corp_actions.py --help executed lookup using "--help" as a filter
morning/report paths triggered Yahoo network attempts
```

### Readiness and health

Observed from `readiness.py --help`:

```text
MORNING READINESS — 2026-08-04T23:05:54
Overall: WARN
Market Hours: Market closed — post 15:30
NSE Holiday: Trading day — no NSE holiday today
Execution Mode: PAPER
Daily Risk Limits: Cannot read daily risk: attempt to write a readonly database
Snapshot Freshness: Snapshot stale — last scan at 2026-08-04 09:51
Capital & Cash: ₹268,255 available (89%) — 4 slot(s) open
Universe Cache: 1125 symbols, built 3d ago
Open Positions: 1/5 positions open
```

Observed from `daily_health.py --help`:

```text
Overall: FAIL | 9 checks: 5 PASS, 3 WARN, 1 FAIL
snapshot_freshness FAIL: Stale or missing
cron_status WARN: Cannot read crontab in sandbox
broker_status WARN: No broker API key found
replay_status PASS: 7d: 165 signals, 77.0% win, EV=+1.64%/trade
holiday_status PASS: Market open today. Next holiday: 15 Aug
```

### Automation / cron

```bash
python3 install_schedule.py --status
crontab -l | sed -n '1,120p'
```

Evidence:

```text
8 report job(s)
3 paper trading job(s)
2 safeguard jobs visible in raw crontab
```

Raw crontab includes:

```text
30 8  * * 1-5 automate.py morning
0  9  * * 1-5 automate.py screener
50 9  * * 1-5 automate.py entry
40 15 * * 1-5 automate.py eod
30 21 * * 1-5 automate.py mf_nav
0  7  * * 6 automate.py universe
0  9  * * 6 automate.py weekly
30 9  * * 0 automate.py health
20 9  * * 1-5 automate.py paper_scan
* 9-15 * * 1-5 automate.py paper_monitor
30 15 * * 1-5 automate.py paper_eod
55 7  * * 1-5 check_prod.sh
0 16 * * 1-5 health_check.sh --no-color
```

### Paper trading dry-run

```bash
python3 paper_scheduler.py status
python3 paper_scheduler.py scan --dry
python3 paper_scheduler.py monitor --dry
python3 paper_scheduler.py eod --dry
```

Evidence:

```text
paper_scheduler.py status failed:
sqlite3.OperationalError: attempt to write a readonly database
```

Dry-run scan emitted many Yahoo DNS failures:

```text
[PAPER] INFO === Paper Signal Scan ===
[PAPER] INFO Market regime: UNKNOWN
[PAPER] ERROR Failed to get ticker ... Could not resolve host: guce.yahoo.com
```

Full lifecycle was intentionally not executed against the real production paper DB.

### Intraday and alert engines

```bash
python3 intraday_entry.py --help
python3 intraday_alert.py --help
python3 intraday_alert.py --stats
```

Evidence:

```text
intraday_entry.py supports --run, --show, --symbol, --n
intraday_alert.py supports --build-universe, --scan, --full, --stats
```

State files present:

```text
intraday_active.json
intraday_cooldown.json
intraday_log_2026-08-04.json
intraday_universe.json
intraday_weights.py
```

Git status shows these are untracked.

### Replay and weekly audit

```bash
python3 replay.py --days 7 --json
python3 weekly_audit.py --days 7 --json
```

Evidence:

```text
replay.py produced JSON with trades, win/loss outcomes, r_multiple, exit_reason, and pending/no-data rows.
weekly_audit.py produced JSON:
entered_this_week: 11
exited_this_week: 10
open_positions: 1
settled_trades: 10
wins: 9
losses: 1
win_rate_pct: 90.0
profit_factor: 26.69
```

### Holiday and market guards

```bash
PYTHONDONTWRITEBYTECODE=1 python3 - <<'PY'
from datetime import date, datetime
import nse_holidays as h
for d in [date(2026,8,4), date(2026,8,8), date(2026,8,15), date(2026,8,17)]:
    print(d.isoformat(), 'weekday', h.is_weekday(d), 'holiday', h.is_holiday(d), 'next', h.get_next_trading_day(d))
for dt in [datetime(2026,8,4,8,30), datetime(2026,8,4,9,20), datetime(2026,8,4,15,31), datetime(2026,8,8,10,0), datetime(2026,8,15,10,0)]:
    print(dt.isoformat(), 'market_open', h.is_market_open(dt), 'preopen', h.is_market_open(dt, include_pre_open=True))
PY
```

Evidence:

```text
2026-08-04 weekday True holiday False next 2026-08-05
2026-08-08 weekday False holiday False next 2026-08-10
2026-08-15 weekday False holiday True next 2026-08-17
2026-08-17 weekday True holiday False next 2026-08-18
2026-08-04T08:30:00 market_open False preopen False
2026-08-04T09:20:00 market_open True preopen True
2026-08-04T15:31:00 market_open False preopen False
2026-08-08T10:00:00 market_open False preopen False
2026-08-15T10:00:00 market_open False preopen False
```

### Broker mode validation

```bash
PYTHONDONTWRITEBYTECODE=1 python3 - <<'PY'
import broker_safety, broker, os
for m in [None,'paper','semi_auto','live','invalid']:
    if m is None: os.environ.pop('EXECUTION_MODE', None)
    else: os.environ['EXECUTION_MODE']=m
    print('mode',m,'resolved',broker_safety.get_execution_mode())
    try:
        print('broker', type(broker.BrokerFactory.create()).__name__)
    except Exception as e:
        print('broker_fail', type(e).__name__, e)
PY
```

Evidence:

```text
mode None resolved paper
broker PaperBroker
mode paper resolved paper
broker PaperBroker
mode semi_auto resolved semi_auto
broker SemiAutoBroker
mode live resolved live
broker_fail ValueError Unknown execution mode: 'live'. Valid modes: paper, semi_auto, zerodha, fyers, angel, upstox
mode invalid resolved paper
broker PaperBroker
```

### Code quality scan

```bash
PYTHONDONTWRITEBYTECODE=1 python3 - <<'PY'
import ast, pathlib
for p in pathlib.Path('.').glob('*.py'):
    tree=ast.parse(p.read_text())
    funcs=[(n.name,n.lineno,n.end_lineno or n.lineno) for n in ast.walk(tree) if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef))]
    large=[(name,end-start+1) for name,start,end in funcs if end-start+1>=120]
    print(p.name, 'functions', len(funcs), 'large_funcs', large[:8])
PY

rg -n "TODO|FIXME|pass$|except Exception|NotImplemented|return None|unsafe_allow_html|st\\.tabs|key=" *.py tests docs .github -S
```

Evidence examples:

```text
dashboard.py large_funcs [('_render_entry_tab', 403), ('_build_entry_card', 146), ('_render_paper_controls', 188), ('_build_card_v2', 195)]
entry_report.py large_funcs [('get_entry_confirmation', 235), ('format_entry_report', 313), ('format_entry_html', 630), ('_opp_card_html', 183)]
notify.py large_funcs [('_build_opp_cards_html', 437), ...]
paper_scheduler.py large_funcs [('run_signal_scan', 182), ('run_scan_from_opportunities', 134)]
```

Many broad `except Exception` and silent `pass` handlers were found across trading, dashboard, broker, notification, and data modules.

## Screens/workflows tested

Directly runtime-tested:

- Streamlit dashboard startup and health endpoint.
- Dashboard top-level tab definitions by source inspection.
- Readiness and daily health report paths.
- Cron status and raw crontab.
- Replay and weekly audit JSON outputs.
- Holiday/market helper behavior.
- Broker factory/safety mode resolution.
- Snapshot DB and loader parity sample.
- Intraday/alert CLI contract discovery.

Not fully tested due environment/safety limits:

- Browser click-through of every tab.
- Actual email delivery.
- Angel authentication/token refresh.
- Mutating paper lifecycle against production DB.
- DB corruption/missing-file tests against real files.
- Cron overlap with production scheduler.
- Live network-normal full scan duration.
