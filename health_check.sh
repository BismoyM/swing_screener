#!/bin/bash
# health_check.sh — Production Health Dashboard for NSE Swing Screener
#
# Exit codes: 0=HEALTHY  1=WARNING  2=CRITICAL
#
# Usage:
#   ./health_check.sh             — full dashboard
#   ./health_check.sh --email     — also email on WARNING/CRITICAL
#   ./health_check.sh --no-color  — plain output (for log files)
#
# Cron (4:00 PM weekdays, post-market):
#   0 16 * * 1-5  /Users/bismoy.maharana/Documents/Personal/swing_screener/health_check.sh \
#                 >> /Users/bismoy.maharana/swing_screener_cron.log 2>&1

PROD_DIR="$(cd "$(dirname "$0")" && pwd)"
SNAP_DB="$HOME/swing_screener_journal.db"
PAPER_DB="$HOME/swing_paper_trading.db"
CRON_LOG="$HOME/swing_screener_cron.log"
SNAP_WARN_HOURS=6
SNAP_CRIT_HOURS=12
DISK_WARN_GB=5
DISK_CRIT_GB=2
EXPECTED_CRON_JOBS=14
EMAIL_FLAG="${1:-}"

# ── Color support ─────────────────────────────────────────────────────────────
if [ "$EMAIL_FLAG" = "--no-color" ] || [ ! -t 1 ]; then
    GRN="" YLW="" RED="" CYN="" BLD="" DIM="" RST=""
else
    GRN="\033[0;32m" YLW="\033[0;33m" RED="\033[0;31m"
    CYN="\033[0;36m" BLD="\033[1m"    DIM="\033[2m"    RST="\033[0m"
fi

WARNS=0; CRITS=0
declare -a WARN_LIST; declare -a CRIT_LIST

pass() { printf "  ${GRN}✓${RST} %s\n" "$1"; }
warn() { printf "  ${YLW}⚠${RST} %s\n" "$1"; ((WARNS++)); WARN_LIST+=("$1"); }
crit() { printf "  ${RED}✗${RST} %s\n" "$1"; ((CRITS++)); CRIT_LIST+=("$1"); }
info() { printf "  ${DIM}·${RST} %s\n" "$1"; }
section() {
    local t="$1"
    printf "\n${BLD}${CYN}%s${RST}\n" "$t"
    printf '%0.s-' $(seq 1 ${#t}); printf "\n"
}

START_TS=$(date +%s)

printf "\n${BLD}=========================================================${RST}\n"
printf "${BLD}  Swing Screener — Production Health Dashboard${RST}\n"
printf "  %s\n" "$(date '+%A, %d %b %Y · %H:%M:%S')"
printf "${BLD}=========================================================${RST}\n"

# ── Environment ───────────────────────────────────────────────────────────────
section "Environment"

BRANCH=$(git -C "$PROD_DIR" branch --show-current 2>/dev/null || echo "unknown")
[ "$BRANCH" = "main" ] && pass "Branch: main" || crit "Branch: '$BRANCH' — expected main. Cron is running non-production code!"

GIT_DIRTY=$(git -C "$PROD_DIR" status --porcelain 2>/dev/null)
if [ -z "$GIT_DIRTY" ]; then
    pass "Git status: clean"
else
    NCHANGED=$(echo "$GIT_DIRTY" | wc -l | tr -d ' ')
    warn "Git status: $NCHANGED uncommitted file(s) in production"
fi

if echo "$PROD_DIR" | grep -qE "swing_screener_ui|_dev|_test"; then
    crit "Working tree: looks like a dev copy, not production!"
else
    pass "Working tree: production"
fi

PY_VER=$(/usr/bin/python3 --version 2>&1 | awk '{print $2}')
/usr/bin/python3 -c "import sys; exit(0 if sys.version_info>=(3,9) else 1)" 2>/dev/null \
    && pass "Python: $PY_VER" || warn "Python $PY_VER — need 3.9+"

# ── Scheduler ─────────────────────────────────────────────────────────────────
section "Scheduler"

# pgrep cron may fail on macOS when cron runs as root; fall back to ps
CRON_PID=$(pgrep cron 2>/dev/null | head -1)
if [ -z "$CRON_PID" ]; then
    CRON_PID=$(ps aux | awk '/\/usr\/sbin\/cron/ && !/awk/ {print $2}' | head -1)
fi
[ -n "$CRON_PID" ] && pass "Cron daemon: running (PID $CRON_PID)" || crit "Cron daemon: NOT running — all scheduled jobs are dead!"

NJOBS=$(crontab -l 2>/dev/null | grep -c "swing-screener-" || true)
if [ "$NJOBS" -ge "$EXPECTED_CRON_JOBS" ]; then
    pass "Cron jobs: $NJOBS installed (expected $EXPECTED_CRON_JOBS)"
elif [ "$NJOBS" -gt 0 ]; then
    warn "Cron jobs: only $NJOBS of $EXPECTED_CRON_JOBS installed"
else
    crit "Cron jobs: none found!"
fi

BAD=$(crontab -l 2>/dev/null | grep "swing_screener" | grep -v "^#" | grep -vc "$PROD_DIR" || true)
[ "$BAD" = "0" ] && pass "Cron paths: all point to production directory" || crit "Cron paths: $BAD job(s) point to wrong directory!"

CAFF_PID=$(launchctl list 2>/dev/null | grep "com.user.caffeinate" | awk '{print $1}')
if [ -n "$CAFF_PID" ] && [ "$CAFF_PID" != "-" ]; then
    pass "caffeinate: active via launchd (PID $CAFF_PID) — sleep prevented"
elif pgrep -x caffeinate > /dev/null 2>&1; then
    warn "caffeinate: running but not via launchd — may not survive reboot"
else
    warn "caffeinate: not running — Mac may sleep and miss cron jobs"
fi

# ── Database ──────────────────────────────────────────────────────────────────
section "Database"

if [ ! -f "$SNAP_DB" ]; then
    crit "Snapshot DB: not found at $SNAP_DB"
else
    DB_MB=$(python3 -c "import os; print(f'{os.path.getsize(\"$SNAP_DB\")/1024/1024:.1f}')" 2>/dev/null || echo "?")
    pass "Snapshot DB: exists (${DB_MB} MB)"

    INTEGRITY=$(python3 -c "
import sqlite3
c=sqlite3.connect('$SNAP_DB')
print(c.execute('PRAGMA integrity_check').fetchone()[0])
c.close()
" 2>/dev/null || echo "error")
    [ "$INTEGRITY" = "ok" ] && pass "SQLite integrity: OK" || crit "SQLite integrity: FAILED — $INTEGRITY"

    SNAP_INFO=$(python3 - <<'PYEOF'
import sqlite3, os
from datetime import datetime
db = os.path.expanduser("~/swing_screener_journal.db")
c = sqlite3.connect(db)
total = c.execute("SELECT COUNT(*) FROM scan_snapshots").fetchone()[0]
row   = c.execute("SELECT scan_time, COUNT(*) FROM scan_snapshots WHERE scan_time=(SELECT MAX(scan_time) FROM scan_snapshots)").fetchone()
c.close()
if row and row[0]:
    age_m = (datetime.now() - datetime.strptime(row[0], "%Y-%m-%dT%H:%M:%S")).total_seconds()/60
    print(f"TOTAL:{total}|AGE_MIN:{age_m:.0f}|SYM:{row[1]}|TIME:{row[0]}")
else:
    print("TOTAL:0|AGE_MIN:9999|SYM:0|TIME:none")
PYEOF
)
    SNAP_TOTAL=$(echo "$SNAP_INFO" | grep -o 'TOTAL:[^|]*' | cut -d: -f2)
    AGE_MIN=$(echo "$SNAP_INFO"    | grep -o 'AGE_MIN:[^|]*' | cut -d: -f2)
    SYM_CNT=$(echo "$SNAP_INFO"    | grep -o 'SYM:[^|]*' | cut -d: -f2)
    LAST_T=$(echo "$SNAP_INFO"     | grep -o 'TIME:[^|]*' | cut -d: -f2-)
    AGE_H=$(python3 -c "print(f'{$AGE_MIN/60:.1f}')" 2>/dev/null || echo "?")

    pass "Snapshot rows: $SNAP_TOTAL total"
    pass "Latest snapshot: $LAST_T — $SYM_CNT symbols"

    WARN_MIN=$((SNAP_WARN_HOURS * 60))
    CRIT_MIN=$((SNAP_CRIT_HOURS * 60))
    if python3 -c "exit(0 if $AGE_MIN>$CRIT_MIN else 1)" 2>/dev/null; then
        crit "Snapshot freshness: STALE — ${AGE_H}h old (threshold: ${SNAP_CRIT_HOURS}h)"
    elif python3 -c "exit(0 if $AGE_MIN>$WARN_MIN else 1)" 2>/dev/null; then
        warn "Snapshot freshness: WARNING — ${AGE_H}h old (threshold: ${SNAP_WARN_HOURS}h)"
    else
        FLABEL="FRESH"; python3 -c "exit(0 if $AGE_MIN>120 else 1)" 2>/dev/null && FLABEL="RECENT"
        pass "Snapshot freshness: $FLABEL (${AGE_H}h old)"
    fi
fi

# ── Paper Trading ─────────────────────────────────────────────────────────────
section "Paper Trading"

if [ ! -f "$PAPER_DB" ]; then
    warn "Paper DB: not found at $PAPER_DB"
else
    PMB=$(python3 -c "import os; print(f'{os.path.getsize(\"$PAPER_DB\")/1024/1024:.1f}')" 2>/dev/null || echo "?")
    pass "Paper DB: exists (${PMB} MB)"

    PAPER_INFO=$(python3 - <<'PYEOF'
import sqlite3, os
db = os.path.expanduser("~/swing_paper_trading.db")
c = sqlite3.connect(db)
tables = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
req = {'portfolio','positions','orders'}
missing = req - tables
open_p = c.execute("SELECT COUNT(*) FROM positions WHERE status='OPEN'").fetchone()[0] if 'positions' in tables else '?'
total_p = c.execute("SELECT COUNT(*) FROM positions").fetchone()[0] if 'positions' in tables else '?'
orders  = c.execute("SELECT COUNT(*) FROM orders").fetchone()[0] if 'orders' in tables else '?'
cash    = c.execute("SELECT cash FROM portfolio LIMIT 1").fetchone()
cash_v  = round(cash[0]) if cash else 0
integ   = c.execute("PRAGMA integrity_check").fetchone()[0]
c.close()
print(f"MISSING:{'|'.join(missing) if missing else 'none'}|OPEN:{open_p}|TOTAL:{total_p}|ORDERS:{orders}|CASH:{cash_v}|INTEG:{integ}")
PYEOF
)
    P_MISSING=$(echo "$PAPER_INFO" | grep -o 'MISSING:[^|]*' | cut -d: -f2)
    P_OPEN=$(echo "$PAPER_INFO"    | grep -o 'OPEN:[^|]*'    | cut -d: -f2)
    P_TOTAL=$(echo "$PAPER_INFO"   | grep -o 'TOTAL:[^|]*'   | cut -d: -f2)
    P_ORDERS=$(echo "$PAPER_INFO"  | grep -o 'ORDERS:[^|]*'  | cut -d: -f2)
    P_CASH=$(echo "$PAPER_INFO"    | grep -o 'CASH:[^|]*'    | cut -d: -f2)
    P_INTEG=$(echo "$PAPER_INFO"   | grep -o 'INTEG:[^|]*'   | cut -d: -f2)

    [ "$P_MISSING" = "none" ] && pass "Portfolio tables: all present" || crit "Paper DB: missing tables — $P_MISSING"
    [ "$P_INTEG" = "ok" ] && pass "Paper DB integrity: OK" || crit "Paper DB integrity: FAILED"
    pass "Open positions: $P_OPEN  |  Total trades: $P_TOTAL  |  Orders: $P_ORDERS"
    CASH_FMT=$(python3 -c "print(f'₹{$P_CASH:,.0f}')" 2>/dev/null || echo "₹$P_CASH")
    pass "Paper cash: $CASH_FMT"

    # paper_scheduler import check
    PAPER_SCHED=$(cd "$PROD_DIR" && python3 -c "
import ast
try:
    ast.parse(open('paper_scheduler.py').read())
    print('OK')
except SyntaxError as e:
    print(f'FAIL:{e}')
" 2>/dev/null || echo "FAIL:error")
    echo "$PAPER_SCHED" | grep -q "^OK" && pass "paper_scheduler.py: syntax OK" || crit "paper_scheduler.py: ${PAPER_SCHED#FAIL:}"
fi

# ── Automation ────────────────────────────────────────────────────────────────
section "Automation"

CORE=("automate.py" "opportunity_finder.py" "snapshot.py" "paper_scheduler.py" "decision_engine.py" "journal.py" "config.py" "notify.py")
ALL_OK=true
for f in "${CORE[@]}"; do
    [ ! -f "$PROD_DIR/$f" ] && { crit "Missing: $f"; ALL_OK=false; }
done
[ "$ALL_OK" = true ] && pass "Core modules: all ${#CORE[@]} found"

SYNTAX=$(cd "$PROD_DIR" && python3 -c "
import ast
failed=[]
for m in ['automate','opportunity_finder','snapshot','journal','paper_scheduler']:
    try: ast.parse(open(f'{m}.py').read())
    except SyntaxError as e: failed.append(f'{m}: {e}')
print('FAIL:'+'; '.join(failed) if failed else 'OK')
" 2>/dev/null || echo "FAIL:python error")
echo "$SYNTAX" | grep -q "^OK" && pass "Syntax check: all core modules clean" || crit "Syntax error: ${SYNTAX#FAIL:}"

# ── Recent Activity ───────────────────────────────────────────────────────────
section "Recent Activity"

check_log() {
    local label="$1" pat="$2"
    [ ! -f "$CRON_LOG" ] && { info "$label: no log file"; return; }
    local line=$(grep -E "$pat" "$CRON_LOG" 2>/dev/null | tail -1)
    [ -z "$line" ] && { warn "$label: no log entries found"; return; }
    local ts=$(echo "$line" | grep -o '\[20[^]]*\]' | head -1 | tr -d '[]')
    local age=""
    [ -n "$ts" ] && age=$(python3 -c "
from datetime import datetime
try:
    h=(datetime.now()-datetime.strptime('$ts','%Y-%m-%d %H:%M:%S')).total_seconds()/3600
    print(f'({h:.0f}h ago)' if h>=1 else f'({h*60:.0f}m ago)')
except: pass
" 2>/dev/null)
    echo "$line" | grep -q "email=FAIL" && crit "$label: last run FAILED $age" || pass "$label: OK $age"
}

check_log "Morning scan"  "\] morning\s"
check_log "Entry report"  "\] entry\s"
check_log "EOD report"    "\] eod\s"
check_log "Paper EOD"     "\] paper_eod\s"
check_log "MF NAV"        "\] mf_nav\s"
check_log "Weekly review" "\] weekly\s"
check_log "Health report" "\] health\s"

# ── Resources ─────────────────────────────────────────────────────────────────
section "Resources"

FREE_GB=$(python3 -c "import shutil; s=shutil.disk_usage('/'); print(f'{s.free/1024**3:.1f}')" 2>/dev/null || echo "0")
TOTAL_GB=$(python3 -c "import shutil; s=shutil.disk_usage('/'); print(f'{s.total/1024**3:.0f}')" 2>/dev/null || echo "?")
python3 -c "exit(0 if float('$FREE_GB')<$DISK_CRIT_GB else 1)" 2>/dev/null \
    && crit "Disk space: ${FREE_GB}GB free — CRITICAL!" \
    || { python3 -c "exit(0 if float('$FREE_GB')<$DISK_WARN_GB else 1)" 2>/dev/null \
        && warn "Disk space: ${FREE_GB}GB free of ${TOTAL_GB}GB — running low" \
        || pass "Disk space: ${FREE_GB}GB free of ${TOTAL_GB}GB"; }

MEM=$(python3 -c "
import subprocess, re
try:
    out=subprocess.check_output(['vm_stat'],text=True)
    pg={m.group(1):int(m.group(2)) for m in re.finditer(r'Pages (.+?):\s+(\d+)',out)}
    sz=16384
    used=round((pg.get('active',0)+pg.get('wired down',0))*sz/1024**3,1)
    free=round((pg.get('free',0)+pg.get('inactive',0))*sz/1024**3,1)
    print(f'{used}GB used / {free}GB available')
except: print('unavailable')
" 2>/dev/null)
pass "Memory: $MEM"

PY_PROCS=$(pgrep -c python3 2>/dev/null || echo "0")
pass "Python processes: $PY_PROCS"

# ── Git ───────────────────────────────────────────────────────────────────────
section "Git"

pass "Branch: $BRANCH"
[ -z "$GIT_DIRTY" ] && pass "Uncommitted changes: none" || warn "Uncommitted changes: $NCHANGED file(s)"
COMMIT=$(git -C "$PROD_DIR" log --oneline -1 2>/dev/null || echo "unknown")
pass "Latest commit: $COMMIT"
TAG=$(git -C "$PROD_DIR" describe --tags --abbrev=0 2>/dev/null || echo "no tags")
info "Latest tag: $TAG"
AHEAD=$(git -C "$PROD_DIR" rev-list --count origin/main..HEAD 2>/dev/null || echo "0")
[ "$AHEAD" = "0" ] && pass "Remote sync: up to date with origin/main" || info "Ahead of origin/main by $AHEAD commit(s)"

# ── Overall ───────────────────────────────────────────────────────────────────
RUNTIME=$(( $(date +%s) - START_TS ))
printf "\n${BLD}=========================================================${RST}\n"

if [ "$CRITS" -gt 0 ]; then
    SLABEL="CRITICAL ❌"; SCOLOR="$RED"; EXIT_CODE=2
elif [ "$WARNS" -gt 0 ]; then
    SLABEL="WARNING ⚠️ "; SCOLOR="$YLW"; EXIT_CODE=1
else
    SLABEL="HEALTHY ✅";  SCOLOR="$GRN"; EXIT_CODE=0
fi

printf "  ${SCOLOR}${BLD}STATUS: %s${RST}\n" "$SLABEL"

if [ "$CRITS" -gt 0 ]; then
    printf "\n  ${RED}Critical (%d):${RST}\n" "$CRITS"
    for m in "${CRIT_LIST[@]}"; do printf "    ${RED}✗${RST} %s\n" "$m"; done
fi
if [ "$WARNS" -gt 0 ]; then
    printf "\n  ${YLW}Warnings (%d):${RST}\n" "$WARNS"
    for m in "${WARN_LIST[@]}"; do printf "    ${YLW}⚠${RST} %s\n" "$m"; done
fi

printf "\n  Runtime: %ds\n" "$RUNTIME"
printf "${BLD}=========================================================${RST}\n\n"

# ── Email on failure ──────────────────────────────────────────────────────────
if [ "$EMAIL_FLAG" = "--email" ] && [ "$EXIT_CODE" -gt 0 ]; then
    python3 - <<PYEOF 2>/dev/null
import sys; sys.path.insert(0, '$PROD_DIR')
try:
    from notify import send_email
    all_issues = [$(for m in "${CRIT_LIST[@]}" "${WARN_LIST[@]}"; do printf '"%s",' "$m"; done)]
    items = ''.join(f'<li>{i}</li>' for i in all_issues if i)
    body  = f'<h2>$SLABEL</h2><ul>{items}</ul><p>$(date)</p>'
    send_email('$SLABEL — Swing Screener Health Alert', body)
    print('  📧 Alert email sent')
except Exception as e:
    print(f'  Email skipped: {e}')
PYEOF
fi

exit $EXIT_CODE
