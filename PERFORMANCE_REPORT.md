# Performance Report

Validation date: 2026-08-04  
Repository: `/Users/bismoy.maharana/Documents/Personal/swing_screener`  
Scope: V1 release-candidate performance checks for continuous paper trading

## Summary

Performance is acceptable for small local DB reads and dashboard server startup, but the platform is not yet performance-certified for continuous unattended use because the most important load paths depend on live market data, hardcoded user-home DBs, and cron execution. Network failure also produces high-volume noisy logs, which can mask real defects and degrade operator experience.

## Measured results

| Area | Measurement | Result | Assessment |
|---|---:|---:|---|
| Dashboard import | `import dashboard` | ~5.4 s | Acceptable but heavy for import-time UI/data work |
| Dashboard HTTP startup | Streamlit on port 8503 | HTTP 200 + health `ok` | Pass |
| Journal DB size | `~/swing_screener_journal.db` | 41 MB | OK |
| Paper DB size | `~/swing_paper_trading.db` | 512 KB | OK |
| Repo size | working tree | 7.8 MB | OK |
| `scan_snapshots` count query | SQLite readonly | ~6.8 ms | Good |
| journal DB `PRAGMA integrity_check` | SQLite readonly | ~216 ms | Good for current size |
| paper DB `positions` count query | SQLite readonly | ~0.9 ms | Good |
| paper DB `PRAGMA integrity_check` | SQLite readonly | ~5.6 ms | Good |
| Unit test runtime | `pytest -q` | ~7.2 s | Good, but 2 env-sensitive failures |

## Commands executed

```bash
/usr/bin/time -l python3 - <<'PY'
import time
s=time.perf_counter()
import dashboard
print('dashboard_import_seconds', round(time.perf_counter()-s,3))
PY
```

Evidence:

```text
dashboard_import_seconds 5.402
5.66 real
1.63 user
2.21 sys
```

Note: `/usr/bin/time -l` could not read all sysctl metrics in this environment:

```text
time: sysctl kern.clockrate: Operation not permitted
```

```bash
PYTHONDONTWRITEBYTECODE=1 python3 - <<'PY'
import sqlite3, os, time
for p in [os.path.expanduser('~/swing_screener_journal.db'), os.path.expanduser('~/swing_paper_trading.db')]:
    con=sqlite3.connect(f'file:{p}?mode=ro', uri=True)
    queries=["SELECT COUNT(*) FROM scan_snapshots" if 'journal' in p else "SELECT COUNT(*) FROM positions", "SELECT COUNT(*) FROM sqlite_master", "PRAGMA integrity_check"]
    print('DB', p)
    for q in queries:
        t=time.perf_counter(); res=con.execute(q).fetchone()[0]; dt=(time.perf_counter()-t)*1000
        print('query_ms', round(dt,3), q, '=>', res)
    con.close()
PY
```

Evidence:

```text
DB /Users/bismoy.maharana/swing_screener_journal.db
query_ms 6.843 SELECT COUNT(*) FROM scan_snapshots => 21769
query_ms 0.049 SELECT COUNT(*) FROM sqlite_master => 8
query_ms 216.004 PRAGMA integrity_check => ok

DB /Users/bismoy.maharana/swing_paper_trading.db
query_ms 0.897 SELECT COUNT(*) FROM positions => 5
query_ms 0.026 SELECT COUNT(*) FROM sqlite_master => 11
query_ms 5.613 PRAGMA integrity_check => ok
```

```bash
du -sh . ~/swing_screener_journal.db ~/swing_paper_trading.db
```

Evidence:

```text
7.8M .
41M  /Users/bismoy.maharana/swing_screener_journal.db
512K /Users/bismoy.maharana/swing_paper_trading.db
```

```bash
python3 -m streamlit run dashboard.py --server.port 8503 --server.headless true --browser.gatherUsageStats false
curl -I --max-time 10 http://localhost:8503
curl --max-time 10 http://localhost:8503/_stcore/health
```

Evidence:

```text
Local URL: http://localhost:8503
HTTP/1.1 200 OK
/_stcore/health => ok
```

## Startup and UI performance observations

Dashboard startup was functionally successful. Importing `dashboard.py` outside Streamlit is heavy and triggers many Streamlit bare-mode warnings plus market-data attempts. This indicates the module does meaningful work at import/render setup time rather than only after explicit user actions.

Observed warning:

```text
For better performance, install the Watchdog module
```

This is not a release blocker, but installing watchdog can improve local Streamlit reload behavior.

## Database performance observations

SQLite read performance is currently adequate for the observed database sizes.

Important constraints:

- The journal DB is only ~41 MB; this does not prove performance after months of daily scans.
- The paper DB is only ~512 KB; this does not prove performance under continuous minute-level monitoring history.
- Several expected analytics/replay/intraday/alerts tables are not present as DB tables, so performance of those logical areas depends on code paths and JSON files rather than indexed DB reads.

## Scan/intraday duration

Full healthy-network scan duration was not measured. During validation, market-data requests failed with DNS errors:

```text
Could not resolve host: guce.yahoo.com
```

Dry-run paper scan still attempted many yfinance calls and produced high-volume error output. This is a performance and operability issue because one external outage can flood logs and obscure actionable failures.

## CPU and memory

CPU/memory for the live Streamlit process could not be measured reliably in this environment. Process introspection failed:

```text
sysmon request failed with error: sysmond service not found
pgrep: Cannot get process list
```

The available `/usr/bin/time` data for dashboard import showed:

```text
5.66 real
1.63 user
2.21 sys
```

This measures import only, not interactive page switching or continuous dashboard use.

## Performance risks

### P1 — Import-time work is too heavy

Severity: High  
Evidence: `import dashboard` took ~5.4 s and emitted thousands of Streamlit/network warnings in bare mode.  
Risk: tests, CLI tools, and dashboard reruns can pay unnecessary startup cost and trigger external work unexpectedly.  
Recommendation: defer expensive market-data/report loading to cached functions invoked only by the relevant UI path.

### P2 — Network outage log amplification

Severity: High  
Evidence: yfinance DNS failure generated very large output during import/workflow probes.  
Risk: cron logs become noisy; real errors are hidden; terminal/dashboard responsiveness suffers.  
Recommendation: centralize market-data access with bounded retries, rate-limited logging, and cached fallback.

### P3 — DB growth unproven

Severity: Medium  
Evidence: current DB sizes are small/moderate: journal 41 MB, paper 512 KB.  
Risk: query performance may degrade after months of minute-level monitoring, alert history, and scan snapshots.  
Recommendation: add DB-size/load tests using generated fixtures for 6-12 months of data.

### P4 — Cron frequency may overlap

Severity: Medium  
Evidence: `paper_monitor` is scheduled every minute during market hours.  
Risk: slow network/API response can overlap the next cron invocation unless a lock is enforced.  
Recommendation: add explicit lockfile/SQLite advisory guard and validate overlap behavior.

### P5 — Browser page-switch performance unmeasured

Severity: Medium  
Evidence: CLI-only environment could not drive real browser tab switching.  
Risk: charts, filters, and large HTML blocks may degrade real trader UX.  
Recommendation: add Playwright/Selenium smoke tests or Streamlit testing harness with timing thresholds.

## Performance verdict

Do not performance-certify V1 for continuous unattended paper trading yet.

The current system is likely usable manually on a local machine with current DB sizes, but it needs isolated load tests, browser workflow timing, and bounded external-data failure handling before it should be trusted as a daily unattended paper-trading platform.
