# ─────────────────────────────────────────────────────────────
# nse_holidays.py — NSE trading holiday calendar
#
# Architecture tier: DATA (pure lookup, no I/O, no side effects)
# Imported by: readiness.py, paper_scheduler.py, intraday_alert.py,
#              any cron script that must skip NSE holidays.
#
# Source: NSE circular NSCCL/CMPT/54148 (2026 holiday list)
#         https://www.nseindia.com/regulations/circulars-and-notices
#
# Usage:
#   from nse_holidays import is_market_open, get_next_trading_day
#   if not is_market_open():
#       sys.exit(0)   # skip today
# ─────────────────────────────────────────────────────────────
from __future__ import annotations

import datetime

__all__ = [
    "NSE_HOLIDAYS_2026",
    "is_holiday",
    "is_market_open",
    "get_next_trading_day",
    "get_holidays_remaining",
    "market_open_time",
    "market_close_time",
]

# ── NSE Equity Segment Holidays 2026 ─────────────────────────────────────────
# Source: NSE circular + BSE notice for FY 2025-26 and 2026-27
# All dates are YYYY-MM-DD strings.

NSE_HOLIDAYS_2026: list = [
    # Already past (included for completeness / yearly stats)
    "2026-01-26",  # Republic Day
    "2026-02-19",  # Chhatrapati Shivaji Maharaj Jayanti (Maharashtra only — NSE closed)
    "2026-03-02",  # Mahashivratri
    "2026-03-25",  # Holi
    "2026-03-31",  # Id-Ul-Fitr (Ramzan Eid)
    "2026-04-02",  # Ram Navami
    "2026-04-03",  # Good Friday
    "2026-04-14",  # Dr. Baba Saheb Ambedkar Jayanti
    "2026-05-01",  # Maharashtra Day
    "2026-06-29",  # Id-Ul-Adha (Bakri Eid)
    "2026-07-29",  # Muharram
    # Upcoming
    "2026-08-15",  # Independence Day
    "2026-10-02",  # Gandhi Jayanti / Dussehra (tentative — to confirm)
    "2026-10-20",  # Diwali Laxmi Pujan (muhurat trading day — NSE closed normal session)
    "2026-10-21",  # Diwali Balipratipada
    "2026-11-04",  # Gurunanak Jayanti
    "2026-12-25",  # Christmas
]

# Market timings (IST)
market_open_time  = datetime.time(9, 15)
market_close_time = datetime.time(15, 30)

# Pre-open session: 09:00–09:15 (orders accepted but no trades)
_PRE_OPEN_START = datetime.time(9, 0)


# ── Core helpers ──────────────────────────────────────────────────────────────

def is_holiday(date: datetime.date = None) -> bool:
    """Return True if the given date (default: today) is an NSE trading holiday."""
    date = date or datetime.date.today()
    return date.isoformat() in NSE_HOLIDAYS_2026


def is_weekday(date: datetime.date = None) -> bool:
    """Return True if the given date is Mon–Fri."""
    date = date or datetime.date.today()
    return date.weekday() < 5   # 0=Mon … 4=Fri


def is_market_open(dt: datetime.datetime = None, include_pre_open: bool = False) -> bool:
    """
    Return True if NSE equity market is currently open.

    Args:
        dt:               datetime to check (default: now)
        include_pre_open: if True, also returns True during 09:00–09:15 pre-open

    Returns True only if:
        - Weekday (Mon–Fri)
        - Not a holiday
        - Time between 09:15 (or 09:00 if include_pre_open) and 15:30
    """
    dt   = dt or datetime.datetime.now()
    date = dt.date()
    t    = dt.time()

    if not is_weekday(date):
        return False
    if is_holiday(date):
        return False

    start = _PRE_OPEN_START if include_pre_open else market_open_time
    return start <= t <= market_close_time


def get_next_trading_day(from_date: datetime.date = None) -> datetime.date:
    """
    Return the next NSE trading day after from_date (default: today).
    Skips weekends and holidays.
    """
    date = (from_date or datetime.date.today()) + datetime.timedelta(days=1)
    for _ in range(30):   # safety cap — won't loop more than 30 days
        if is_weekday(date) and not is_holiday(date):
            return date
        date += datetime.timedelta(days=1)
    return date   # fallback (should never reach here)


def get_holidays_remaining(year: int = None) -> list:
    """
    Return list of upcoming NSE holidays in the given year (default: current year).
    """
    today = datetime.date.today()
    year  = year or today.year
    upcoming = []
    for h in NSE_HOLIDAYS_2026:
        try:
            d = datetime.date.fromisoformat(h)
        except ValueError:
            continue
        if d.year == year and d >= today:
            upcoming.append(d)
    return sorted(upcoming)


def trading_days_between(start: datetime.date, end: datetime.date) -> int:
    """
    Count NSE trading days between start (inclusive) and end (inclusive).
    """
    count = 0
    date  = start
    while date <= end:
        if is_weekday(date) and not is_holiday(date):
            count += 1
        date += datetime.timedelta(days=1)
    return count


# ── Cron guard — call at top of any scheduled script ─────────────────────────

def exit_if_market_closed(include_pre_open: bool = False) -> None:
    """
    Exit the calling process immediately (sys.exit(0)) if the market is not open.
    Use at the top of any cron script to skip non-trading time.

    Example:
        from nse_holidays import exit_if_market_closed
        exit_if_market_closed()   # silently exits if weekend/holiday/off-hours
    """
    import sys
    if not is_market_open(include_pre_open=include_pre_open):
        sys.exit(0)


# ── CLI ───────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    today = datetime.date.today()
    now   = datetime.datetime.now()

    print(f"\nNSE Holiday & Market Status")
    print(f"{'='*40}")
    print(f"Today          : {today.strftime('%A, %d %b %Y')}")
    print(f"Is weekday     : {'Yes' if is_weekday() else 'No — weekend'}")
    print(f"Is NSE holiday : {'Yes ⛔' if is_holiday() else 'No ✅'}")
    print(f"Market open now: {'Yes ✅' if is_market_open() else 'No'}")
    print(f"Next trading   : {get_next_trading_day().strftime('%A, %d %b %Y')}")

    upcoming = get_holidays_remaining()
    if upcoming:
        print(f"\nUpcoming holidays ({len(upcoming)} remaining in 2026):")
        for h in upcoming:
            days = (h - today).days
            print(f"  {h.strftime('%d %b %Y')}  ({days}d away)")
    print()
