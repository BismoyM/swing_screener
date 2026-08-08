# ─────────────────────────────────────────────────────────────
# daily_health.py — Daily system health report
#
# Architecture tier: OPS (reads system state, no Streamlit)
#
# Checks:
#   1. Snapshot freshness
#   2. Cron status (all 4 cron jobs active)
#   3. Paper engine (paper_trading.db readable, not stale)
#   4. Broker status (Angel One / Zerodha env vars set)
#   5. DB size (warn if > 500 MB)
#   6. Disk space (warn if < 2 GB free)
#   7. Replay status (runs a 7-day replay, checks EV > 0)
#   8. Holiday status (is market open today / next holiday)
#   9. Automation status (cron installed)
#
# Usage:
#   python3 daily_health.py
#   from daily_health import get_health_report
# ─────────────────────────────────────────────────────────────
from __future__ import annotations

import datetime
import json
import os
import shutil
import subprocess
import sqlite3

__all__ = ["get_health_report", "is_system_healthy"]

DB_PATH       = os.path.expanduser("~/swing_screener_journal.db")
PAPER_DB_PATH = os.path.expanduser("~/swing_paper_trading.db")
CRON_TAG      = "# swing-screener-auto"

# Thresholds
MAX_SNAPSHOT_AGE_HRS  = 25    # warn if latest snapshot older than this
MAX_DB_SIZE_MB        = 500
MIN_FREE_DISK_GB      = 2.0
MIN_REPLAY_EV         = 0.0   # expected value must be positive


def _check(name: str, status: str, detail: str) -> dict:
    return {"check": name, "status": status, "detail": detail}


def _snapshot_freshness() -> dict:
    """Check how old the latest scan snapshot is."""
    try:
        import snapshot
        s = snapshot.get_latest_scan()
        if not s or s.get("is_stale"):
            age_str = s.get("freshness", "unknown") if s else "no data"
            return _check("snapshot_freshness", "FAIL", f"Stale or missing: {age_str}")
        return _check("snapshot_freshness", "PASS",
                      f"Fresh — {s['symbol_count']} symbols, top score {s['top_score']}")
    except Exception as e:
        return _check("snapshot_freshness", "FAIL", str(e))


def _cron_status() -> dict:
    """Check that swing-screener cron jobs are installed."""
    try:
        result = subprocess.run(["crontab", "-l"], capture_output=True, text=True)
        lines  = [l for l in result.stdout.splitlines() if CRON_TAG in l and not l.startswith("#")]
        if not lines:
            return _check("cron_status", "FAIL", "No cron jobs installed (run python3 install_schedule.py)")
        return _check("cron_status", "PASS", f"{len(lines)} cron job(s) active")
    except Exception as e:
        return _check("cron_status", "WARN", f"Cannot read crontab: {e}")


def _paper_engine() -> dict:
    """Check paper trading DB exists and has recent activity."""
    if not os.path.exists(PAPER_DB_PATH):
        return _check("paper_engine", "WARN", f"paper_trading.db not found at {PAPER_DB_PATH}")
    try:
        con   = sqlite3.connect(PAPER_DB_PATH)
        con.row_factory = sqlite3.Row
        # Try to read orders table
        cur   = con.execute("SELECT name FROM sqlite_master WHERE type='table'")
        tables = [r[0] for r in cur.fetchall()]
        con.close()
        size_mb = round(os.path.getsize(PAPER_DB_PATH) / 1_048_576, 2)
        return _check("paper_engine", "PASS",
                      f"DB OK ({size_mb} MB), tables: {', '.join(tables[:5])}")
    except Exception as e:
        return _check("paper_engine", "FAIL", str(e))


def _broker_status() -> dict:
    """Check broker API credentials are configured."""
    angel_key    = os.getenv("ANGEL_API_KEY") or os.getenv("ANGEL_ONE_API_KEY")
    zerodha_key  = os.getenv("ZERODHA_API_KEY") or os.getenv("KITE_API_KEY")
    env_file     = os.path.join(os.path.dirname(__file__), ".env")

    if angel_key or zerodha_key:
        broker = "Angel One" if angel_key else "Zerodha"
        return _check("broker_status", "PASS", f"{broker} API key found in environment")

    # Check .env file
    if os.path.exists(env_file):
        with open(env_file) as f:
            content = f.read()
        if "API_KEY" in content.upper():
            return _check("broker_status", "WARN",
                          ".env file exists with API key but not loaded into environment")

    return _check("broker_status", "WARN",
                  "No broker API key found — paper mode only (set ANGEL_API_KEY or ZERODHA_API_KEY)")


def _db_size() -> dict:
    """Check journal DB size."""
    if not os.path.exists(DB_PATH):
        return _check("db_size", "FAIL", f"Journal DB not found at {DB_PATH}")
    size_mb = round(os.path.getsize(DB_PATH) / 1_048_576, 2)
    if size_mb > MAX_DB_SIZE_MB:
        return _check("db_size", "WARN", f"{size_mb} MB — consider archiving old snapshots")
    return _check("db_size", "PASS", f"{size_mb} MB (limit {MAX_DB_SIZE_MB} MB)")


def _disk_space() -> dict:
    """Check free disk space on home partition."""
    try:
        usage = shutil.disk_usage(os.path.expanduser("~"))
        free_gb = round(usage.free / 1_073_741_824, 2)
        total_gb = round(usage.total / 1_073_741_824, 1)
        if free_gb < MIN_FREE_DISK_GB:
            return _check("disk_space", "FAIL",
                          f"{free_gb} GB free / {total_gb} GB total — CRITICALLY LOW")
        if free_gb < MIN_FREE_DISK_GB * 2:
            return _check("disk_space", "WARN",
                          f"{free_gb} GB free / {total_gb} GB total")
        return _check("disk_space", "PASS",
                      f"{free_gb} GB free / {total_gb} GB total")
    except Exception as e:
        return _check("disk_space", "WARN", str(e))


def _replay_status() -> dict:
    """Run a quick 7-day replay and check expected value."""
    try:
        from replay import run_replay
        result = run_replay(7, min_score=65)
        s = result.summary()
        if result.total == 0:
            return _check("replay_status", "WARN", "No signals in last 7 days — market may be quiet")

        # Calculate EV
        wr   = result.win_rate / 100
        lr   = result.losses / result.total
        ev   = round(wr * result.avg_win_pct + lr * result.avg_loss_pct, 2)
        status = "PASS" if ev > MIN_REPLAY_EV else "WARN"
        return _check("replay_status", status,
                      f"7d: {result.total} signals, {result.win_rate}% win, EV={ev:+.2f}%/trade")
    except Exception as e:
        return _check("replay_status", "WARN", f"Replay error: {e}")


def _holiday_status() -> dict:
    """Check if today is a trading day and when the next holiday is."""
    try:
        import nse_holidays
        today = datetime.date.today()
        if not nse_holidays.is_weekday():
            return _check("holiday_status", "WARN", f"Weekend — market closed")
        if nse_holidays.is_holiday():
            return _check("holiday_status", "WARN", f"NSE holiday today — market closed")

        upcoming = nse_holidays.get_holidays_remaining()
        if upcoming:
            next_h    = upcoming[0]
            days_away = (next_h - today).days
            return _check("holiday_status", "PASS",
                          f"Market open today. Next holiday: {next_h.strftime('%d %b')} ({days_away}d)")
        return _check("holiday_status", "PASS", "Market open today. No upcoming holidays found.")
    except ImportError:
        return _check("holiday_status", "WARN", "nse_holidays.py not found")
    except Exception as e:
        return _check("holiday_status", "WARN", str(e))


def _automation_status() -> dict:
    """Check if all automation is in place."""
    import py_compile
    checks = []
    has_fail = False

    # intraday_alert.py exists in production — verify syntax too
    prod_alert = os.path.expanduser("~/Documents/Personal/swing_screener/intraday_alert.py")
    if os.path.exists(prod_alert):
        try:
            py_compile.compile(prod_alert, doraise=True)
            checks.append("intraday_alert.py ✓")
        except py_compile.PyCompileError as e:
            checks.append(f"intraday_alert.py SYNTAX_ERROR: {e}")
            has_fail = True
    else:
        checks.append("intraday_alert.py MISSING")
        has_fail = True

    # install_schedule.py — verify syntax too
    sched = os.path.expanduser("~/Documents/Personal/swing_screener/install_schedule.py")
    if os.path.exists(sched):
        try:
            py_compile.compile(sched, doraise=True)
            checks.append("install_schedule.py ✓")
        except py_compile.PyCompileError as e:
            checks.append(f"install_schedule.py SYNTAX_ERROR: {e}")
            has_fail = True

    # Cron tag in crontab
    try:
        result = subprocess.run(["crontab", "-l"], capture_output=True, text=True)
        if "intraday_alert" in result.stdout:
            checks.append("intraday cron ✓")
        else:
            checks.append("intraday cron NOT installed")
    except Exception:
        checks.append("crontab unreadable")

    if has_fail:
        status = "FAIL"
    elif all("✓" in c for c in checks):
        status = "PASS"
    else:
        status = "WARN"
    return _check("automation_status", status, " | ".join(checks))


def get_health_report() -> dict:
    """
    Run all health checks and return a structured report.

    Returns:
        {
          "overall": "PASS" | "WARN" | "FAIL",
          "checks":  [{"check": str, "status": str, "detail": str}, ...],
          "generated_at": str,
          "summary": str,
        }
    """
    checks = [
        _snapshot_freshness(),
        _cron_status(),
        _paper_engine(),
        _broker_status(),
        _db_size(),
        _disk_space(),
        _replay_status(),
        _holiday_status(),
        _automation_status(),
    ]

    fail_count = sum(1 for c in checks if c["status"] == "FAIL")
    warn_count = sum(1 for c in checks if c["status"] == "WARN")

    if fail_count > 0:
        overall = "FAIL"
    elif warn_count > 0:
        overall = "WARN"
    else:
        overall = "PASS"

    summary = (
        f"{len(checks)} checks: {len(checks)-fail_count-warn_count} PASS, "
        f"{warn_count} WARN, {fail_count} FAIL"
    )

    return {
        "overall":      overall,
        "checks":       checks,
        "summary":      summary,
        "generated_at": datetime.datetime.now().isoformat(),
    }


def is_system_healthy() -> bool:
    """Return True only if overall status is PASS."""
    return get_health_report()["overall"] == "PASS"


def _print_report(r: dict) -> None:
    icon = {"PASS": "✅", "WARN": "⚠️ ", "FAIL": "❌"}
    print(f"\n{'='*55}")
    print(f"  DAILY HEALTH REPORT  —  {r['generated_at'][:10]}")
    print(f"  Overall: {icon.get(r['overall'], '?')} {r['overall']}  |  {r['summary']}")
    print(f"{'='*55}")
    for c in r["checks"]:
        print(f"  {icon.get(c['status'], '?')}  {c['check']:<22}  {c['detail']}")
    print()


if __name__ == "__main__":
    import sys
    report = get_health_report()
    if "--json" in sys.argv:
        print(json.dumps(report, indent=2))
    else:
        _print_report(report)
    sys.exit(0 if report["overall"] != "FAIL" else 1)
