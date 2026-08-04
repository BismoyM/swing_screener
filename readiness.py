# ─────────────────────────────────────────────────────────────
# readiness.py — Morning readiness checklist
#
# Runs a series of PASS/FAIL/WARN checks before the day's first
# scan so the trader knows the system is healthy before capital
# is put at risk.
#
# Architecture tier: DATA (read-only, no side effects)
# Imported by: dashboard.py (Home tab), paper_scheduler.py
#
# Usage:
#   from readiness import get_readiness_report
#   report = get_readiness_report()
#   for item in report["checks"]:
#       print(item["status"], item["label"], item["detail"])
# ─────────────────────────────────────────────────────────────
from __future__ import annotations

import datetime
import os
from typing import Optional

__all__ = ["get_readiness_report", "is_ready"]

_PASS  = "PASS"
_WARN  = "WARN"
_FAIL  = "FAIL"
_SKIP  = "SKIP"


def _check(label, fn):
    """Run fn() safely; return a check dict."""
    try:
        status, detail = fn()
    except Exception as e:
        status, detail = _WARN, f"Check error: {e}"
    return {"label": label, "status": status, "detail": detail}


# ── Individual checks ─────────────────────────────────────────────────────────

def _check_market_hours():
    now = datetime.datetime.now()
    weekday = now.weekday()       # 0=Mon … 4=Fri
    if weekday >= 5:
        return _WARN, f"Today is {'Saturday' if weekday == 5 else 'Sunday'} — NSE closed"
    t = now.time()
    market_open  = datetime.time(9, 15)
    market_close = datetime.time(15, 30)
    if t < datetime.time(8, 0):
        return _WARN, "Pre-market — NSE opens at 09:15"
    if t < market_open:
        return _WARN, f"Pre-open session — market opens at 09:15 ({(datetime.datetime.combine(now.date(), market_open) - now).seconds // 60}m)"
    if t > market_close:
        return _WARN, "Market closed — post 15:30"
    return _PASS, f"Market open — {now.strftime('%H:%M')}"


def _check_holiday():
    try:
        import datetime as _dt
        from nse_holidays import is_holiday, is_weekday, get_next_trading_day
        today = _dt.date.today()
        if not is_weekday(today):
            next_day = get_next_trading_day()
            return _WARN, f"Weekend — next trading day: {next_day}"
        if is_holiday(today):
            next_day = get_next_trading_day()
            return _WARN, f"NSE holiday today — next trading day: {next_day}"
        return _PASS, "Trading day — no NSE holiday today"
    except ImportError:
        return _SKIP, "nse_holidays module not installed"
    except Exception as e:
        return _SKIP, str(e)


def _check_kill_switch():
    try:
        from broker_safety import KillSwitch
        status = KillSwitch.get_status()
        if status.get("active"):
            reason = status.get("reason") or "no reason recorded"
            ts     = status.get("timestamp", "")
            return _FAIL, f"Kill switch ACTIVE since {ts} — {reason}"
        return _PASS, "Kill switch inactive — trading allowed"
    except Exception as e:
        return _WARN, f"Cannot read kill switch: {e}"


def _check_execution_mode():
    try:
        from broker_safety import get_execution_mode
        mode = get_execution_mode().upper()
        if mode == "LIVE":
            return _WARN, "Execution mode: LIVE — real money at risk"
        if mode == "SEMI_AUTO":
            return _PASS, "Execution mode: SEMI_AUTO — orders need approval"
        return _PASS, f"Execution mode: {mode}"
    except Exception as e:
        return _WARN, f"Cannot read execution mode: {e}"


def _check_daily_risk():
    try:
        from broker_safety import DailyRiskLimits
        from paper_engine import PAPER_CAPITAL
        summary = DailyRiskLimits.get_summary(float(PAPER_CAPITAL))
        if not summary.get("within_limits"):
            rules = ", ".join(summary.get("triggered_rules", []))
            return _FAIL, f"Daily risk limits breached: {rules}"
        loss_pct = summary.get("loss_pct", 0) or 0
        return _PASS, f"Daily risk OK — {loss_pct:.1f}% of daily limit used"
    except Exception as e:
        return _WARN, f"Cannot read daily risk: {e}"


def _check_snapshot_freshness():
    try:
        import snapshot
        meta = snapshot.get_latest_scan()
        if not meta.get("scan_time"):
            return _FAIL, "No scan data — run morning scan first"
        if meta.get("is_stale"):
            age = meta.get("scan_time", "?")[:16].replace("T", " ")
            if not meta.get("version_ok", True):
                return _FAIL, f"Snapshot version mismatch — rescan needed (last: {age})"
            return _WARN, f"Snapshot stale — last scan at {age}"
        cnt = meta.get("symbol_count", 0)
        ts  = meta.get("scan_time", "")[:16].replace("T", " ")
        return _PASS, f"{cnt} symbols scanned at {ts}"
    except Exception as e:
        return _WARN, f"Cannot read snapshot: {e}"


def _check_capital():
    try:
        from config import CAPITAL
        from journal import get_open_trades
        trades       = get_open_trades() or []
        deployed     = sum(
            (t.get("entry_price") or 0) * (t.get("shares") or 0)
            for t in trades
        )
        cash         = max(0, CAPITAL - deployed)
        cash_pct     = cash / CAPITAL * 100
        from config import MAX_POSITIONS
        slots        = MAX_POSITIONS - len(trades)
        if cash_pct < 10:
            return _FAIL, f"Cash critically low: ₹{cash:,.0f} ({cash_pct:.1f}%) — {slots} slot(s) left"
        if cash_pct < 20:
            return _WARN, f"Cash low: ₹{cash:,.0f} ({cash_pct:.1f}%) — {slots} slot(s) left"
        return _PASS, f"₹{cash:,.0f} available ({cash_pct:.0f}%) — {slots} slot(s) open"
    except Exception as e:
        return _WARN, f"Cannot read capital status: {e}"


def _check_universe():
    try:
        import universe
        stats = universe.cache_stats()
        if not stats:
            return _FAIL, "Universe cache missing — run: python3 universe.py"
        age_days = stats.get("age_days", 0)
        count    = stats.get("symbol_count", 0)
        if stats.get("cache_version") != universe.CACHE_VERSION:
            return _WARN, f"Universe cache version outdated (v{stats.get('cache_version')} → v{universe.CACHE_VERSION})"
        if age_days > 7:
            return _WARN, f"Universe {age_days}d old ({count} symbols) — consider rebuild"
        return _PASS, f"{count} symbols, built {age_days}d ago"
    except Exception as e:
        return _WARN, f"Cannot read universe: {e}"


def _check_open_positions():
    try:
        from journal import get_open_trades
        from config import MAX_POSITIONS
        trades = get_open_trades() or []
        n      = len(trades)
        if n >= MAX_POSITIONS:
            return _WARN, f"All {MAX_POSITIONS} slots used — no new entries today"
        return _PASS, f"{n}/{MAX_POSITIONS} positions open"
    except Exception as e:
        return _WARN, f"Cannot read positions: {e}"


# ── Public API ────────────────────────────────────────────────────────────────

def get_readiness_report() -> dict:
    """
    Run all readiness checks and return a structured report.

    Returns:
        {
            "timestamp": "2026-08-04T09:15:00",
            "overall":   "PASS" | "WARN" | "FAIL",
            "checks": [
                {"label": "...", "status": "PASS"|"WARN"|"FAIL"|"SKIP", "detail": "..."},
                ...
            ]
        }
    """
    checks = [
        _check("Market Hours",        _check_market_hours),
        _check("NSE Holiday",         _check_holiday),
        _check("Kill Switch",         _check_kill_switch),
        _check("Execution Mode",      _check_execution_mode),
        _check("Daily Risk Limits",   _check_daily_risk),
        _check("Snapshot Freshness",  _check_snapshot_freshness),
        _check("Capital & Cash",      _check_capital),
        _check("Universe Cache",      _check_universe),
        _check("Open Positions",      _check_open_positions),
    ]

    statuses = [c["status"] for c in checks]
    if _FAIL in statuses:
        overall = _FAIL
    elif _WARN in statuses:
        overall = _WARN
    else:
        overall = _PASS

    return {
        "timestamp": datetime.datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
        "overall":   overall,
        "checks":    checks,
    }


def is_ready() -> bool:
    """Quick boolean — True only if all checks pass or skip (no WARN/FAIL)."""
    report = get_readiness_report()
    return report["overall"] == _PASS


if __name__ == "__main__":
    report = get_readiness_report()
    icon   = {"PASS": "✅", "WARN": "⚠️", "FAIL": "❌", "SKIP": "⬜"}
    print(f"\n{'='*60}")
    print(f"  MORNING READINESS — {report['timestamp']}")
    print(f"  Overall: {icon.get(report['overall'], '?')} {report['overall']}")
    print(f"{'='*60}")
    for c in report["checks"]:
        print(f"  {icon.get(c['status'], '?')}  {c['label']:<22} {c['detail']}")
    print(f"{'='*60}\n")
