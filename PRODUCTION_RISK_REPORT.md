# PRODUCTION RISK REPORT — NSE AI Terminal v1.0
**Date:** 2026-08-05 | **Adversarial Regression Audit**

---

## EXECUTIVE SUMMARY

**Overall Risk Level: HIGH**

Three independent failure modes can cause real capital loss today:
1. Safety circuit breakers are misconfigured (wrong capital base → 3.3× too loose)
2. Position entry race condition can duplicate open positions (double-debit cash)
3. Platform runs with zero test coverage, so any regression is invisible until real-money impact

The intraday alert system has been down for an unknown number of days. No one noticed until this audit.

---

## SECTION 1 — SECURITY FINDINGS

### SEC-001 · Broker Tokens World-Readable
**Severity: CRITICAL**  
**File:** `broker_auth.py:58`, `~/swing_broker_tokens.json`

Access tokens for all connected brokers (Zerodha, Angel One, Fyers, Upstox) are written with permissions `644` (rw-r--r--). Any local user account, browser extension with disk access, or compromised process on this Mac can read live API tokens directly.

**Attack scenario:** Malicious browser extension reads `~/swing_broker_tokens.json`, uses Zerodha token to place unauthorized orders.

**Remediation:** `os.chmod(TOKEN_FILE, 0o600)` immediately after `json.dump()`. Audit `~/swing_broker_tokens.json` now.

---

### SEC-002 · SSL Certificate Verification Disabled in 3 Files
**Severity: HIGH**  
**Files:** `entry_report.py:54-56`, `market_data.py:222-224`, `mf_tracker.py:98-100`

```python
ctx.check_hostname = False
ctx.verify_mode = ssl.CERT_NONE
```

All three files disable TLS certificate validation. Price data, MF NAVs, and entry reports are fetched without verifying server identity.

**Attack scenario:** On the same Wi-Fi network (coffee shop, hotel), an ARP-spoofing attack can intercept and replace any NSE price data response with manipulated values. The platform would trade on injected prices.

**Remediation:** `pip install certifi && export REQUESTS_CA_BUNDLE=$(python -m certifi)`. Remove the SSL overrides.

---

### SEC-003 · Telegram Bot Token Leaks in Error Prints
**Severity: HIGH**  
**File:** `notify.py:1139, 1150`

```python
url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
...
print(f"Telegram error: {e}")  # exception string may contain the full URL
```

The token appears in the URL path. If `requests.RequestException` is raised (network error, timeout), `str(e)` may contain the full request URL — with the token — which is then printed to the cron log at `~/swing_screener_cron.log`.

**Remediation:** Log `str(e).replace(BOT_TOKEN, "[REDACTED]")` or use `notify.py`'s existing `logger` object (which never logs the URL, only the status code).

---

### SEC-004 · `subprocess.run()` Has No Timeout — Process Can Hang Indefinitely
**Severity: MEDIUM**  
**File:** `notify.py:1634`

```python
result = subprocess.run(['osascript', '-e', applescript_code])
```

No `timeout=` parameter. If AppleScript hangs (display is asleep, UI permission not granted), this call blocks the notify thread forever. `paper_monitor` runs every minute — a hung AppleScript call stacks up 420 blocked threads/day.

**Remediation:** `subprocess.run([...], timeout=10)`, wrap in `try/except subprocess.TimeoutExpired`.

---

### SEC-005 · Credential Files Potentially World-Readable
**Severity: MEDIUM**  
**Pattern confirmed:** `broker_auth.py` writes token JSON with no `chmod`. Other state files (`intraday_last_run.json`, `alert_state.json`, `universe_cache.json`) likely similar.

Check with: `ls -la ~/swing_*.json`

---

### SEC-006 · `.env` File Not Found — Credentials Likely in `credentials.py`
**Severity: INFORMATIONAL**  
No `.env` file in project root. `credentials.py` appears to be the credentials store. Confirm it is in `.gitignore` and its permissions are 600.

---

## SECTION 2 — SAFETY CIRCUIT BREAKER FAILURES

### RISK-001 · Daily Loss Limit Is 3.3× Too Loose
**Severity: CRITICAL**  
**File:** `broker_safety.py:225, 258, 281`

```python
def get_daily_pnl_pct(self, starting_capital=1_000_000):    # ← should be 300_000
def check_limits(self, starting_capital=1_000_000):          # ← should be 300_000
def get_summary(self, starting_capital=1_000_000):           # ← should be 300_000
```

`config.py` defines `CAPITAL = 300_000` (₹3 lakh). `broker_safety.py` defaults to ₹10 lakh. No caller passes the parameter (confirmed by grep). The 2% daily loss limit therefore triggers at:
- **Intended:** 2% × ₹3,00,000 = **₹6,000** loss
- **Actual:** 2% × ₹10,00,000 = **₹20,000** loss

The platform can lose ₹20,000 in a single day before the circuit breaker fires — a 6.67% drawdown on actual capital.

**Remediation:** Change all three defaults to `starting_capital=None`, compute `from config import CAPITAL; capital = starting_capital or CAPITAL` inside each method.

---

### RISK-002 · `max_positions` Safety Fallback Is 12 Instead of 5
**Severity: HIGH**  
**File:** `broker_safety.py:386-388`

```python
try:
    max_positions = PAPER_RULES.get("max_positions", 12)
except ImportError:
    max_positions = 12   # ← should be 5 to match config.MAX_POSITIONS
```

If `paper_risk` fails to import (dependency error at startup), the position count check allows up to 12 open positions — 2.4× the intended 5. The platform would open 7 unauthorized positions before the safety check fires.

---

### RISK-003 · Open Position Race Condition — Double Cash Debit Possible
**Severity: HIGH**  
**File:** `paper_engine.py:438`

```python
# After INSERT COMMIT:
cur2 = conn2.execute("SELECT * FROM positions ORDER BY entry_date DESC LIMIT 1")
```

A concurrent invocation (Streamlit approval + scheduled paper_scan firing simultaneously) could:
1. Both read `portfolio.cash` before either updates it
2. Both INSERT successfully
3. Both read "their" position row back as `entry_date DESC LIMIT 1` — but get the wrong row
4. Cash debited twice; two positions opened for same symbol

**Remediation:** Use `cur.lastrowid` within the original connection/transaction, not a second connection with a `LIMIT 1` query. Add a `UNIQUE` constraint on positions`(symbol)` WHERE `status='OPEN'` as a second guard.

---

### RISK-004 · `paper_risk.compute_position_size()` Makes Inline yfinance Call on Buy Path — No Timeout
**Severity: HIGH**  
**File:** `paper_risk.py`

Every position sizing call makes a live yfinance fetch. No `timeout=` parameter. If yfinance hangs:
- Paper_scan stalls for 60+ seconds per symbol
- No fallback: function raises exception, position sizing returns `None`, entry is skipped with no log entry

**Remediation:** Add `timeout=10` to the yfinance call; add explicit log entry when fallback is triggered.

---

## SECTION 3 — CRON JOB RISK ASSESSMENT

### CRON-001 · Cron Daemon Had No Health Monitor — Failed Silently
**Risk: CRITICAL**  
The daemon was not running at audit time. `check_prod.sh` only verifies git branch, not cron daemon status. `health_check.sh` verified some module health but not daemon process. The result: all 14 scheduled jobs were silently disabled, and the alert system had been broken for days, with no notification to the user.

**Remediation:** Add to `health_check.sh`:
```bash
pgrep cron > /dev/null || echo "CRITICAL: cron daemon not running" | mail -s "CRON DEAD" user@email.com
```

---

### CRON-002 · `intraday_alert.py` SyntaxError — 10-Minute Job Fails Every Run
**Risk: CRITICAL**  
Cron log evidence: `IndentationError` at 15:10, 15:19, 15:29, 15:30. Cron calls `python3 intraday_alert.py` directly. SyntaxError is raised at parse time. Exit code: 1. Cron receives FAILED exit but has no mechanism to alert; logs rotate and grow silently.

---

### CRON-003 · `install_schedule.py` Would Overwrite 14 Working Jobs With Broken Ones
**Risk: CRITICAL**  
`install_schedule.py` uses `/usr/bin/python3` (system Python 3.9.6 — no project deps installed). Re-running this file would replace all 14 production cron jobs with invocations that crash on `import yfinance`. Production crontab correctly uses `venv/bin/python3`.

---

### CRON-004 · Paper_scan Has Only 10-Minute Fragile Window After Screener
**Risk: HIGH**  
Screener at 09:15 → paper_scan at 09:25. No staleness check on snapshot age. If screener takes >10 min (observed with yfinance errors on 21 symbols), paper_scan reads yesterday's snapshot and trades on stale data.

**Remediation:** `paper_scan` should check `snapshot_date == date.today()` before proceeding.

---

### CRON-005 · Paper_monitor Is Invoked 420 Times/Day With Zero Concurrency Guard
**Risk: MEDIUM**  
`* 9-15 * * 1-5` fires every minute. Job takes ~30 seconds (Nifty download + position checks). If job takes >60 seconds, two invocations overlap. No `flock` or PID file prevents concurrent execution. SQLite WAL mode reduces corruption risk but double-monitor logic (double T1/SL check) is possible.

**Remediation:** Add `flock -n /tmp/paper_monitor.lock` in the cron command.

---

### CRON-006 · NSE Holidays Expire 2026-12-31 — Trading on 2027 Holidays
**Risk: HIGH**  
`NSE_HOLIDAYS_2026` is a hardcoded set in `paper_scheduler.py:53-58`. Expires December 31. From January 1, 2027, all NSE holidays are treated as trading days.

---

### CRON-007 · No Cron Job Failure Alerting
**Risk: HIGH**  
14 scheduled jobs fail completely silently. Cron by default sends email to local user (disabled on most macOS configs). No Telegram/email alert on job failure. BUG-001 ran silently for an unknown number of days.

---

## SECTION 4 — FAILURE MODE ANALYSIS

### FAIL-001 · yfinance Returns None for 3-21 Symbols on Every Run
**Evidence:** Cron log confirms `TypeError("'NoneType' object is not subscriptable")` since 2026-07-31 — every paper_scan and opportunity_finder execution.  
**Risk:** Inconsistent universe coverage. A trending stock may miss entry signal on the days yfinance fails for it.  
**Missing:** No telemetry on which symbols fail how often.

---

### FAIL-002 · Weekend/Holiday Run Behavior Undefined
**Paper_monitor at weekend:** If cron daemon is running Saturday, `run_paper_monitor()` executes but `is_market_open()` from `market_data` (BUG-003) doesn't check holidays. The paper monitor may fire SL/T1 logic against a silent yfinance session (market closed).  
**Observed behavior:** Code reaches `yf.download()`, yfinance returns empty DataFrame, position logic skips. Not harmful, but wastes 60 API calls.

---

### FAIL-003 · Database Full — No Space Check
If the disk fills up during a `paper_engine.py` INSERT, SQLite raises `OperationalError: database or disk is full`. The exception propagates up without: (1) notification, (2) rollback of partial work, (3) recovery path.

---

### FAIL-004 · Token Expiry Detected Locally Only — Stale Comparison
**File:** `broker_auth.py` (token expiry check)  
Token expiry is determined by local date comparison only (`token_date != today`). No server-side validation is attempted. An expired-but-locally-valid token triggers a live order that is then rejected by the broker with no retry.

---

## SECTION 5 — DATA INTEGRITY RISKS

### DATA-001 · Sector Map for ~120 Stocks Is Permanently Wrong
**File:** `config.py` (duplicate keys in SECTOR_MAP)  
DEEPAKNTR (active holding) returns "Other" in all sector lookups. Risk concentration in DEEPAKNTR sector is underreported. `MAX_STOCKS_PER_SECTOR` is not enforced for the three affected sectors.

---

### DATA-002 · Journal Trades Has 3 Duplicate Entries
**Evidence:** E2E, HEG, KSHINTL appear twice each (6 duplicate rows total). No `UNIQUE` constraint on `(symbol, entry_date)`. Win-rate, expectancy, and drawdown analytics are inflated.

---

### DATA-003 · Journal DB Growing to 500MB With No Purge Policy
**Current:** 53MB (31,236 rows). Rate: ~1,250 rows/day. Projection: ~500MB by 2027-02.  
**Risk:** SQLite queries become slow, disk space depleted, backup time increases.  
**Recommended:** Purge or archive `scan_snapshots` older than 90 days.

---

### DATA-004 · Stub Zero-Byte DBs in Project Directory
**Files:** `swing_screener/paper_trading.db` (0 bytes), `swing_screener/swing_journal.db` (0 bytes)  
Real databases are at `~/swing_paper_trading.db` and `~/swing_screener_journal.db`. These stubs mislead backup scripts and operators who inspect the project directory.

---

## SECTION 6 — RISK REGISTER SUMMARY

| ID | Category | Severity | Status |
|----|----------|----------|--------|
| SEC-001 | Security | CRITICAL | Open |
| SEC-002 | Security | HIGH | Open |
| SEC-003 | Security | HIGH | Open |
| SEC-004 | Security | MEDIUM | Open |
| RISK-001 | Capital Safety | CRITICAL | Open |
| RISK-002 | Capital Safety | HIGH | Open |
| RISK-003 | Trade Execution | HIGH | Open |
| RISK-004 | Trade Execution | HIGH | Open |
| CRON-001 | Operations | CRITICAL | Open |
| CRON-002 | Operations | CRITICAL | Open (BUG-001 fix needed) |
| CRON-003 | Operations | CRITICAL | Open |
| CRON-004 | Operations | HIGH | Open |
| CRON-005 | Operations | MEDIUM | Open |
| CRON-006 | Operations | HIGH | Open |
| CRON-007 | Operations | HIGH | Open |
| FAIL-001 | Data | HIGH | Open |
| DATA-001 | Data | HIGH | Open |
| DATA-002 | Data | MEDIUM | Open |
| DATA-003 | Data | MEDIUM | Open |
| DATA-004 | Data | LOW | Open |

**CRITICAL items: 5. HIGH items: 10. Total: 20 open risk items.**
