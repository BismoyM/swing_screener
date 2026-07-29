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
PYTHON       = '/usr/bin/python3'  # fixed path — sys.executable can point to Xcode Python in cron
AUTOMATE     = os.path.join(SCRIPT_DIR, 'automate.py')

# Cron entries: (cron_expr, report_type, description)
JOBS = [
    ('30 8  * * 1-5', 'morning',   'Morning brief    (8:30 AM Mon-Fri)'),
    ('0  9  * * 1-5', 'screener',  'NSE Screener     (9:00 AM Mon-Fri)'),
    ('50 9  * * 1-5', 'entry',     'Entry confirm    (9:50 AM Mon-Fri)'),
    ('40 15 * * 1-5', 'eod',       'EOD review       (3:40 PM Mon-Fri)'),
    ('30 21 * * 1-5', 'mf_nav',    'MF NAV refresh   (9:30 PM Mon-Fri)'),
    ('0  7  * * 6',   'universe',  'Universe rebuild  (7:00 AM Saturday)'),
    ('0  9  * * 6',   'weekly',    'Weekly review    (9:00 AM Saturday)'),
    ('30 9  * * 0',   'health',    'System health    (9:30 AM Sunday)'),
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


def _build_cron_line(cron_expr, report_type):
    """Build a single cron line that runs automate.py and appends to the log."""
    cmd = (
        f'{PYTHON} {AUTOMATE} {report_type} '
        f'>> {LOG_PATH} 2>&1'
    )
    return f'{cron_expr}   {cmd}  {TAG}'


# ─────────────────────────────────────────────────────────────
# COMMANDS
# ─────────────────────────────────────────────────────────────

def install():
    """Install or update the 4 cron jobs (idempotent)."""
    existing = _read_crontab()
    # Remove any old swing-screener jobs
    cleaned  = [line for line in existing if TAG not in line]
    # Append new jobs
    new_lines = [_build_cron_line(expr, rtype) for expr, rtype, _ in JOBS]
    final = cleaned + new_lines

    _write_crontab(final)

    print(f'Installed {len(JOBS)} cron jobs:')
    for expr, rtype, desc in JOBS:
        print(f'  {expr}  {rtype:<10}  {desc}')
    print(f'\nOutput logged to: {LOG_PATH}')
    print(f'Python          : {PYTHON}')
    print(f'Script          : {AUTOMATE}')
    print(f'\nVerify with: crontab -l | grep swing-screener')


def remove():
    """Remove all swing-screener cron jobs."""
    existing = _read_crontab()
    cleaned  = [line for line in existing if TAG not in line]
    removed  = len(existing) - len(cleaned)

    if removed == 0:
        print('No swing-screener jobs found in crontab.')
        return

    _write_crontab(cleaned)
    print(f'Removed {removed} cron job(s).')


def status():
    """Show all swing-screener cron entries currently installed."""
    existing = _read_crontab()
    jobs     = [line for line in existing if TAG in line]

    if not jobs:
        print('No swing-screener jobs found in crontab.')
        return

    print(f'{len(jobs)} swing-screener job(s) installed:')
    for line in jobs:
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
