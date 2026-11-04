"""
install_schedule.py — Cron Job Installer for Swing Screener Automation

Installs (or removes) 4 scheduled cron jobs that deliver daily reports
via email and Telegram using automate.py.

Schedule
--------
    Mon-Fri  08:30   Morning brief    (run before 9:15 AM open)
    Mon-Fri  09:50   Entry confirmation (35 min after open)
    Mon-Fri  15:40   End-of-day review (20 min after close)
    Saturday 09:00   Weekly performance review

Usage
-----
    python3 install_schedule.py           # install / update jobs
    python3 install_schedule.py --remove  # remove all jobs
    python3 install_schedule.py --status  # show current swing-screener jobs

All cron lines are tagged with the comment '# swing-screener-auto' so they
can be safely updated or removed on re-run without touching other jobs.
"""

import os
import subprocess
import sys

TAG          = '# swing-screener-auto'
LOG_PATH     = os.path.expanduser('~/swing_screener_cron.log')
SCRIPT_DIR   = os.path.dirname(os.path.abspath(__file__))
PYTHON       = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'venv', 'bin', 'python3')
AUTOMATE     = os.path.join(SCRIPT_DIR, 'automate.py')

PAPER_SCHEDULER   = os.path.join(SCRIPT_DIR, 'paper_scheduler.py')
INTRADAY_ALERT    = os.path.join(SCRIPT_DIR, 'intraday_alert.py')

# ── Report jobs (automate.py) ──────────────────────────────────────────────────
# Reports, emails, screener, MF NAV refresh
JOBS = [
    ('0  8  * * 1-5', 'news',      'News sweep         (8:00 AM Mon-Fri, before brief)'),
    ('30 8  * * 1-5', 'morning',   'Morning brief      (8:30 AM Mon-Fri, before open)'),
    ('30 12 * * 1-5', 'news',      'News sweep         (12:30 PM Mon-Fri, intraday catalysts)'),
    ('15 8  * * 1-5', 'angel_auth','Angel token refresh (8:15 AM Mon-Fri, pre-open)'),
    ('0  9  * * 1-5', 'screener',  'NSE Screener       (9:00 AM Mon-Fri)'),
    ('50 9  * * 1-5', 'entry',     'Entry confirm      (9:50 AM Mon-Fri)'),
    ('40 15 * * 1-5', 'eod',       'EOD review         (3:40 PM Mon-Fri)'),
    ('30 21 * * 1-5', 'mf_nav',    'MF NAV refresh     (9:30 PM Mon-Fri)'),
    ('0  7  * * 6',   'universe',  'Universe rebuild   (7:00 AM Saturday)'),
    ('30 16 * * 1-5', 'radar',     'Radar rebuild      (4:30 PM Mon-Fri, after close)'),
    ('0  8  * * 6',   'radar',     'Radar rebuild      (8:00 AM Saturday, post-universe)'),
    ('0  9  * * 6',   'weekly',    'Weekly review      (9:00 AM Saturday)'),
    ('30 9  * * 0',   'health',    'System health      (9:30 AM Sunday)'),
]

# ── Intraday volume alert (intraday_alert.py) ──────────────────────────────────
# Scans NSE + BSE (~3-5K stocks) every 10 min for volume spikes + price surges
ALERT_TAG  = '# swing-screener-alert'
ALERT_JOBS = [
    # Every 10 min, 9:20–15:20 IST (script's own hours check handles exact bounds)
    ('*/10 9-15 * * 1-5', 'Intraday alert  (every 10 min, market hours, NSE+BSE)'),
]

# ── Intraday entry signals (intraday_entry.py) ────────────────────────────────
# Computes ICS for today's top 20 swing candidates only — NOT a full universe scan
INTRADAY_ENTRY_TAG  = '# swing-screener-intraday-entry'
INTRADAY_ENTRY_FILE = os.path.join(SCRIPT_DIR, 'intraday_entry.py')
INTRADAY_ENTRY_JOBS = [
    # Every 15 min, 9:30–14:30 (only top 20 candidates, runs in ~3s)
    ('*/15 9-14 * * 1-5', 'Intraday entry signals (every 15 min, top 20 only)'),
]

# ── Paper trading jobs (automate.py → paper_scheduler.py) ─────────────────────
# Separate schedule for virtual trading — never touches real money
# NIFTY is used only as regime filter; actual trades are NSE equity stocks
PAPER_TAG  = '# swing-screener-paper'
PAPER_JOBS = [
    # 9:20 AM — scan NSE stocks, score, pick top candidates, paper BUY
    ('20 9  * * 1-5', 'paper_scan',    'Paper scan         (9:20 AM Mon-Fri, ~500 stocks)'),
    # Every 1 minute 9-15 — check stops/targets/exits for open positions only
    # Script exits in <1s if market is closed or no positions open (lightweight)
    ('* 9-15 * * 1-5', 'paper_monitor', 'Paper monitor      (every 1 min, market hours)'),
    # 3:30 PM — daily snapshot, P&L, performance stats
    ('30 15 * * 1-5', 'paper_eod',     'Paper EOD snapshot (3:30 PM Mon-Fri)'),
]

# ── Backup jobs (backup_engine.py) ────────────────────────────────────────────
# Nightly consistent, verified, versioned backup of all trading state DBs +
# key JSON state. stdlib-only, no network — safe to run headless under cron.
BACKUP_TAG  = '# swing-screener-backup'
BACKUP_FILE = os.path.join(SCRIPT_DIR, 'backup_engine.py')
BACKUP_JOBS = [
    # 10:30 PM daily — after all market-hours + EOD/MF jobs have written state
    ('30 22 * * *', 'Nightly state backup (10:30 PM daily, all DBs + JSON, verified)'),
]

# ── Self-healing watchdog (self_healing.py) ───────────────────────────────────
# Periodic health check + safe auto-remediation: restarts any of the 3 dev
# servers (Streamlit/FastAPI/Vite) that stop serving — guarded by a 30-min
# cooldown and verified afterwards — and refreshes a stale/missing backup.
# Never touches trading logic or model parameters.
SELFHEAL_TAG  = '# swing-screener-selfheal'
SELFHEAL_FILE = os.path.join(SCRIPT_DIR, 'self_healing.py')
SELFHEAL_JOBS = [
    # every 15 min, 8 AM–11 PM — recover crashed servers quickly (cooldown-safe)
    ('*/15 8-23 * * *', 'Self-healing watchdog (servers + backup freshness)'),
]

# ── Self-learning engine (learning_engine.py) ─────────────────────────────────
# Nightly SHADOW-MODE analysis of realised paper-trade outcomes -> ranked,
# evidence-backed recommendations written to a review ledger. RECOMMEND-ONLY:
# it never mutates a gate, config, or model (respects the "no auto-optimise"
# firewall). A human/Claude accepts or rejects proposals out of band.
LEARN_TAG  = '# swing-screener-learn'
LEARN_FILE = os.path.join(SCRIPT_DIR, 'learning_engine.py')
LEARN_JOBS = [
    # 11:00 PM daily — after square-off + EOD + nightly backup have settled
    ('0 23 * * *', 'Shadow self-learning: refresh outcome-based recommendations'),
]

# ── Self-improving coordinator (self_engine.py) ───────────────────────────────
# The "brain" (loop 4): a read-only coordinator that reads the other three loops
# (backup freshness, server health, shadow recommendations), reflects on whether
# the engine's OWN healing actions are working, forms one system verdict, and
# appends a compact digest to ~/self_engine_digest.jsonl. RECOMMEND-ONLY: it
# never restarts a server and never mutates a trading gate/model.
COORD_TAG  = '# swing-screener-coord'
COORD_FILE = os.path.join(SCRIPT_DIR, 'self_engine.py')
COORD_JOBS = [
    # 08:10 AM daily — just after the 08:00 watchdog tick has ensured the
    # servers are up, so the morning digest reflects a settled system
    ('10 8 * * *', 'Self-engine coordinator: unified system + learning digest'),
]

# ── Forward-test evidence accumulator (forward_test.py) ───────────────────────
# The out-of-sample layer of the self-learning engine: every night it appends
# one (day, hypothesis) observation comparing the live book against each shadow
# hypothesis, then syncs the auto-computed evidence tier
# (OBSERVED->SUGGESTIVE->REPEATED->ROBUST) into the shadow ledger. RECOMMEND-ONLY:
# reads the paper book read-only, writes only ~/forward_test.db and the ledger's
# evidence_tier column — never a gate, model, config, or live position. ROBUST
# can only be earned from genuinely NEW days beyond the seed, so it can never
# "learn" an edge off the same historical trades.
FORWARD_TAG  = '# swing-screener-forward'
FORWARD_FILE = os.path.join(SCRIPT_DIR, 'forward_test.py')
FORWARD_JOBS = [
    # 11:20 PM daily — after the 11:00 shadow-learning refresh has (re)written
    # the proposals, so --sync-tiers has current keys to annotate
    ('20 23 * * *', 'Forward-test: accumulate out-of-sample evidence + sync tiers'),
]

# ── Apply engine (apply_engine.py) ────────────────────────────────────────────
# Loop 5: the ACT lane. Loops 3/4 could only ever recommend, so proposals piled
# up unread. This one closes the loop — but only inside a hard box:
#   * it may write ONLY ~/intraday_overrides.json (delete it to restore source
#     defaults exactly); it never edits a source file
#   * only params in intraday_overrides.ALLOWED_PARAMS are reachable, all
#     clamped to NUMERIC_BOUNDS. VIVEK / OUR / ICS / Conviction V2 and every
#     other production knob are absent from that whitelist, so the production
#     firewall holds by construction rather than by care
#   * asymmetric evidence bar: DE-RISKING may act on SUGGESTIVE evidence that
#     also loses in BOTH chronological halves; EXPANDING risk requires ROBUST
#   * max 1 change per run, 7-day cooldown, auto-revert on degradation
#   * never overrides a human REJECTED verdict; kill switch BRAIN_AUTOPILOT=0
APPLY_TAG  = '# swing-screener-apply'
APPLY_FILE = os.path.join(SCRIPT_DIR, 'apply_engine.py')
APPLY_JOBS = [
    # 07:50 AM weekdays — after the 11:20 PM tier sync has settled overnight,
    # before the 08:10 digest (so loop 4 reports fresh state) and well before
    # the 09:15 open, so a change is in force for a whole clean session
    ('50 7 * * 1-5', 'Apply engine: act on robust evidence within bounds + rollback watch'),
]

# ── Shadow book (shadow_book.py) ──────────────────────────────────────────────
# The counterfactual half of the loop. Loop 5 could only ever DE-RISK, and a
# declined candidate left no trace, so an exclusion was unfalsifiable: a
# deprioritised setup takes no trades, therefore generates no evidence,
# therefore can never be restored. That ratchet converges on trading nothing.
# The runner now records every decline WITH A FULL PLAN; this job scores those
# declines against what actually happened, using the live exit rules and
# deliberately pessimistic fills (a bar straddling both stop and target is
# resolved as a STOP). Read-only w.r.t. the trade book; writes only
# ~/shadow_book.db.
SHADOW_TAG  = '# swing-screener-shadow'
SHADOW_FILE = os.path.join(SCRIPT_DIR, 'shadow_book.py')
SHADOW_JOBS = [
    # 4:30 PM weekdays — well after the 3:15 square-off, so the day's 15-minute
    # candles are complete and settled before we score against them
    ('30 16 * * 1-5', 'Shadow book: score declined candidates (counterfactual)'),
]


# ─────────────────────────────────────────────────────────────
# CRONTAB HELPERS
# ─────────────────────────────────────────────────────────────

def _read_crontab():
    """Return the current crontab as a list of lines (empty list if none)."""
    result = subprocess.run(['crontab', '-l'], capture_output=True, text=True)
    if result.returncode != 0:
        return []
    return result.stdout.splitlines()


def _write_crontab(lines):
    """Write a list of lines to the crontab."""
    content = '\n'.join(lines) + '\n'
    proc = subprocess.run(['crontab', '-'], input=content, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"crontab write failed: {proc.stderr.strip()}")


def _build_cron_line(cron_expr, report_type, tag=TAG):
    """Build a single cron line that runs automate.py and appends to the log."""
    cmd = (
        f'{PYTHON} {AUTOMATE} {report_type} '
        f'>> {LOG_PATH} 2>&1'
    )
    return f'{cron_expr}   {cmd}  {tag}'


# ─────────────────────────────────────────────────────────────
# COMMANDS
# ─────────────────────────────────────────────────────────────

def _build_alert_cron_line(cron_expr, tag=ALERT_TAG):
    """Build a cron line that runs intraday_alert.py."""
    cmd = f'{PYTHON} {INTRADAY_ALERT} >> {LOG_PATH} 2>&1'
    return f'{cron_expr}   {cmd}  {tag}'


def _build_intraday_entry_cron_line(cron_expr, tag=INTRADAY_ENTRY_TAG):
    """Build a cron line that runs intraday_entry.py --run (top 20 candidates only)."""
    cmd = f'{PYTHON} {INTRADAY_ENTRY_FILE} --run >> {LOG_PATH} 2>&1'
    return f'{cron_expr}   {cmd}  {tag}'


def _build_backup_cron_line(cron_expr, tag=BACKUP_TAG):
    """Build a cron line that runs backup_engine.py (create + verify + prune)."""
    cmd = f'{PYTHON} {BACKUP_FILE} >> {LOG_PATH} 2>&1'
    return f'{cron_expr}   {cmd}  {tag}'


def _build_selfheal_cron_line(cron_expr, tag=SELFHEAL_TAG):
    """Build a cron line that runs self_healing.py (check + safe auto-heal)."""
    cmd = f'{PYTHON} {SELFHEAL_FILE} >> {LOG_PATH} 2>&1'
    return f'{cron_expr}   {cmd}  {tag}'


def _build_learn_cron_line(cron_expr, tag=LEARN_TAG):
    """Build a cron line that runs learning_engine.py (shadow recommendations)."""
    cmd = f'{PYTHON} {LEARN_FILE} >> {LOG_PATH} 2>&1'
    return f'{cron_expr}   {cmd}  {tag}'


def _build_coord_cron_line(cron_expr, tag=COORD_TAG):
    """Build a cron line that runs self_engine.py (read-only unified digest).

    `--notify` pushes a Telegram report only when the brain changed something,
    reverted something, or the verdict is DEGRADED/CRITICAL. It is deliberately
    quiet otherwise: a digest that always fires gets muted, which is exactly how
    loop 3's proposals went unread for months."""
    cmd = f'{PYTHON} {COORD_FILE} --notify >> {LOG_PATH} 2>&1'
    return f'{cron_expr}   {cmd}  {tag}'


def _build_forward_cron_line(cron_expr, tag=FORWARD_TAG):
    """Build a cron line that runs forward_test.py: accumulate the day's
    out-of-sample evidence, then sync the computed tiers into the shadow ledger
    (recommend-only; never touches live behaviour)."""
    cmd = (f'{PYTHON} {FORWARD_FILE} --accumulate >> {LOG_PATH} 2>&1 && '
           f'{PYTHON} {FORWARD_FILE} --sync-tiers >> {LOG_PATH} 2>&1')
    return f'{cron_expr}   {cmd}  {tag}'


def _build_apply_cron_line(cron_expr, tag=APPLY_TAG):
    """Build a cron line that runs apply_engine.py (loop 5: the act lane).

    Bounded + revertible by construction: writes only ~/intraday_overrides.json,
    one change per run, and reverts itself if the change underperforms."""
    cmd = f'{PYTHON} {APPLY_FILE} >> {LOG_PATH} 2>&1'
    return f'{cron_expr}   {cmd}  {tag}'


def _build_shadow_cron_line(cron_expr, tag=SHADOW_TAG):
    """Build a cron line that runs shadow_book.py --score (counterfactual).

    Scores what we DECLINED so an exclusion stays falsifiable; without it the
    brain can only ever remove things."""
    cmd = f'{PYTHON} {SHADOW_FILE} --score >> {LOG_PATH} 2>&1'
    return f'{cron_expr}   {cmd}  {tag}'
# WARNING: Running this script overwrites ALL cron jobs. Diff against `crontab -l` first.
def install():
    """Install or update all cron jobs. Idempotent."""
    existing = _read_crontab()
    # Remove all old swing-screener jobs
    cleaned  = [l for l in existing if TAG not in l and PAPER_TAG not in l
                and ALERT_TAG not in l and INTRADAY_ENTRY_TAG not in l
                and BACKUP_TAG not in l and SELFHEAL_TAG not in l
                and LEARN_TAG not in l and COORD_TAG not in l
                and FORWARD_TAG not in l and APPLY_TAG not in l
                and SHADOW_TAG not in l]

    # Build report jobs
    report_lines  = [_build_cron_line(expr, rtype, TAG) for expr, rtype, _ in JOBS]
    # Build paper trading jobs
    paper_lines   = [_build_cron_line(expr, rtype, PAPER_TAG) for expr, rtype, _ in PAPER_JOBS]
    # Build intraday alert jobs
    alert_lines   = [_build_alert_cron_line(expr) for expr, _ in ALERT_JOBS]
    # Build intraday entry signal jobs (top 20 only, fast)
    ie_lines      = [_build_intraday_entry_cron_line(expr) for expr, _ in INTRADAY_ENTRY_JOBS]
    # Build nightly backup jobs
    backup_lines  = [_build_backup_cron_line(expr) for expr, _ in BACKUP_JOBS]
    # Build self-healing watchdog jobs
    selfheal_lines = [_build_selfheal_cron_line(expr) for expr, _ in SELFHEAL_JOBS]
    # Build nightly self-learning jobs
    learn_lines   = [_build_learn_cron_line(expr) for expr, _ in LEARN_JOBS]
    # Build coordinator (unified digest) jobs
    coord_lines   = [_build_coord_cron_line(expr) for expr, _ in COORD_JOBS]
    # Build forward-test accumulator jobs
    forward_lines = [_build_forward_cron_line(expr) for expr, _ in FORWARD_JOBS]
    # Build apply-engine (loop 5 / act lane) jobs
    apply_lines   = [_build_apply_cron_line(expr) for expr, _ in APPLY_JOBS]
    # Build shadow-book (counterfactual scoring) jobs
    shadow_lines  = [_build_shadow_cron_line(expr) for expr, _ in SHADOW_JOBS]

    final = cleaned + report_lines + paper_lines + alert_lines + ie_lines + backup_lines + selfheal_lines + learn_lines + coord_lines + forward_lines + apply_lines + shadow_lines
    _write_crontab(final)

    print(f'Installed {len(JOBS)} report job(s):')
    for expr, rtype, desc in JOBS:
        print(f'  {expr}  {rtype:<15}  {desc}')

    print(f'\nInstalled {len(PAPER_JOBS)} paper trading job(s):')
    for expr, rtype, desc in PAPER_JOBS:
        print(f'  {expr}  {rtype:<15}  {desc}')

    print(f'\nInstalled {len(ALERT_JOBS)} intraday alert job(s):')
    for expr, desc in ALERT_JOBS:
        print(f'  {expr}  {desc}')

    print(f'\nInstalled {len(INTRADAY_ENTRY_JOBS)} intraday entry signal job(s):')
    for expr, desc in INTRADAY_ENTRY_JOBS:
        print(f'  {expr}  {desc}')

    print(f'\nInstalled {len(BACKUP_JOBS)} backup job(s):')
    for expr, desc in BACKUP_JOBS:
        print(f'  {expr}  {desc}')

    print(f'\nInstalled {len(SELFHEAL_JOBS)} self-healing job(s):')
    for expr, desc in SELFHEAL_JOBS:
        print(f'  {expr}  {desc}')

    print(f'\nInstalled {len(LEARN_JOBS)} self-learning job(s):')
    for expr, desc in LEARN_JOBS:
        print(f'  {expr}  {desc}')

    print(f'\nInstalled {len(COORD_JOBS)} coordinator job(s):')
    for expr, desc in COORD_JOBS:
        print(f'  {expr}  {desc}')

    print(f'\nInstalled {len(FORWARD_JOBS)} forward-test job(s):')
    for expr, desc in FORWARD_JOBS:
        print(f'  {expr}  {desc}')

    print(f'\nInstalled {len(APPLY_JOBS)} apply-engine job(s):')
    for expr, desc in APPLY_JOBS:
        print(f'  {expr}  {desc}')

    print(f'\nInstalled {len(SHADOW_JOBS)} shadow-book job(s):')
    for expr, desc in SHADOW_JOBS:
        print(f'  {expr}  {desc}')

    print(f'\nOutput logged to: {LOG_PATH}')
    print(f'Python          : {PYTHON}')
    print(f'\nPaper trading uses virtual money only — never touches real capital.')
    print(f'Verify with: crontab -l | grep swing-screener')


def remove():
    """Remove all swing-screener cron jobs."""
    existing = _read_crontab()
    cleaned  = [l for l in existing if TAG not in l and PAPER_TAG not in l
                and ALERT_TAG not in l and INTRADAY_ENTRY_TAG not in l
                and BACKUP_TAG not in l and SELFHEAL_TAG not in l
                and LEARN_TAG not in l and COORD_TAG not in l
                and FORWARD_TAG not in l and APPLY_TAG not in l
                and SHADOW_TAG not in l]
    removed  = len(existing) - len(cleaned)

    if removed == 0:
        print('No swing-screener jobs found in crontab.')
        return

    _write_crontab(cleaned)
    print(f'Removed {removed} cron job(s).')


def status():
    """Show all swing-screener cron entries currently installed."""
    existing       = _read_crontab()
    report_jobs    = [l for l in existing if TAG in l and ALERT_TAG not in l and INTRADAY_ENTRY_TAG not in l]
    paper_jobs     = [l for l in existing if PAPER_TAG in l]
    alert_jobs     = [l for l in existing if ALERT_TAG in l and INTRADAY_ENTRY_TAG not in l]
    ie_jobs        = [l for l in existing if INTRADAY_ENTRY_TAG in l]
    backup_jobs    = [l for l in existing if BACKUP_TAG in l]
    selfheal_jobs  = [l for l in existing if SELFHEAL_TAG in l]
    learn_jobs     = [l for l in existing if LEARN_TAG in l]
    coord_jobs     = [l for l in existing if COORD_TAG in l]
    forward_jobs   = [l for l in existing if FORWARD_TAG in l]

    if not report_jobs and not paper_jobs and not alert_jobs and not ie_jobs and not backup_jobs and not selfheal_jobs and not learn_jobs and not coord_jobs and not forward_jobs:
        print('No swing-screener jobs found in crontab.')
        print('Run: python3 install_schedule.py  to install.')
        return

    if report_jobs:
        print(f'{len(report_jobs)} report job(s):')
        for line in report_jobs:
            print(f'  {line}')

    if paper_jobs:
        print(f'\n{len(paper_jobs)} paper trading job(s):')
        for line in paper_jobs:
            print(f'  {line}')

    if alert_jobs:
        print(f'\n{len(alert_jobs)} intraday alert job(s):')
        for line in alert_jobs:
            print(f'  {line}')

    if ie_jobs:
        print(f'\n{len(ie_jobs)} intraday entry signal job(s):')
        for line in ie_jobs:
            print(f'  {line}')

    if backup_jobs:
        print(f'\n{len(backup_jobs)} backup job(s):')
        for line in backup_jobs:
            print(f'  {line}')

    if selfheal_jobs:
        print(f'\n{len(selfheal_jobs)} self-healing job(s):')
        for line in selfheal_jobs:
            print(f'  {line}')

    if learn_jobs:
        print(f'\n{len(learn_jobs)} self-learning job(s):')
        for line in learn_jobs:
            print(f'  {line}')

    if coord_jobs:
        print(f'\n{len(coord_jobs)} coordinator job(s):')
        for line in coord_jobs:
            print(f'  {line}')

    if forward_jobs:
        print(f'\n{len(forward_jobs)} forward-test job(s):')
        for line in forward_jobs:
            print(f'  {line}')


# ─────────────────────────────────────────────────────────────
# CLI
# ─────────────────────────────────────────────────────────────

if __name__ == '__main__':
    arg = sys.argv[1] if len(sys.argv) > 1 else ''

    if arg == '--remove':
        remove()
    elif arg == '--status':
        status()
    elif arg in ('', '--install'):
        install()
    else:
        print(f'Unknown argument: {arg}')
        print('Usage: python3 install_schedule.py [--remove | --status]')
        sys.exit(1)
