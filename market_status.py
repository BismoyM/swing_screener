#!/usr/bin/env python3
"""market_status.py — NSE session status helpers for the dashboard."""

import datetime

import pytz

IST = pytz.timezone('Asia/Kolkata')

SESSION_OPEN = datetime.time(9, 15)
SESSION_CLOSE = datetime.time(15, 30)
PRE_MARKET_OPEN = datetime.time(9, 0)
AFTER_MARKET_CLOSE = datetime.time(16, 0)

NSE_HOLIDAYS_2026 = {
    "2026-01-26",  # Republic Day
    "2026-02-18",  # Mahashivratri
    "2026-03-20",  # Holi
    "2026-04-02",  # Ram Navami
    "2026-04-03",  # Good Friday
    "2026-04-14",  # Dr. Ambedkar Jayanti / Mahavir Jayanti
    "2026-04-30",  # Buddha Purnima
    "2026-08-15",  # Independence Day
    "2026-10-02",  # Gandhi Jayanti / Dussehra
    "2026-10-21",  # Diwali Laxmi Puja
    "2026-10-22",  # Diwali Balipratipada
    "2026-11-05",  # Gurunanak Jayanti
    "2026-11-26",  # Constitution Day (if declared)
    "2026-12-25",  # Christmas
}


def _is_trading_day(day):
    if day.weekday() >= 5:
        return False
    return day.isoformat() not in NSE_HOLIDAYS_2026


def _session_dt(day, at_time):
    return IST.localize(datetime.datetime.combine(day, at_time))


def _previous_trading_day(day):
    probe = day - datetime.timedelta(days=1)
    while not _is_trading_day(probe):
        probe -= datetime.timedelta(days=1)
    return probe


def _next_trading_day(day):
    probe = day
    while not _is_trading_day(probe):
        probe += datetime.timedelta(days=1)
    return probe


def _default_last_update(now):
    if _is_trading_day(now.date()) and now.time() >= SESSION_CLOSE:
        return _session_dt(now.date(), SESSION_CLOSE)
    prev_day = _previous_trading_day(now.date())
    return _session_dt(prev_day, SESSION_CLOSE)


def _next_open_dt(now, status):
    today = now.date()
    if status in ("PRE-MARKET", "CLOSED") and _is_trading_day(today) and now.time() < SESSION_OPEN:
        return _session_dt(today, SESSION_OPEN)
    if status == "LIVE":
        return _session_dt(_next_trading_day(today + datetime.timedelta(days=1)), SESSION_OPEN)
    if status == "AFTER-MARKET" and _is_trading_day(today):
        return _session_dt(_next_trading_day(today + datetime.timedelta(days=1)), SESSION_OPEN)
    return _session_dt(_next_trading_day(today + datetime.timedelta(days=1)), SESSION_OPEN)


def _format_age(delta):
    total_seconds = max(int(delta.total_seconds()), 0)
    days = total_seconds // 86400
    hours = (total_seconds % 86400) // 3600
    minutes = (total_seconds % 3600) // 60
    if days:
        return "{0}d {1}h".format(days, hours)
    if hours:
        return "{0}h {1}m".format(hours, minutes)
    return "{0}m".format(minutes)


def _get_source():
    try:
        from market_data import get_data_source
        src = get_data_source()
        return "Angel One" if src == "angel" else "Yahoo Finance"
    except Exception:
        return "Angel One"


def get_market_status():
    now = datetime.datetime.now(IST)
    today = now.strftime('%Y-%m-%d')
    time_now = now.time()

    is_weekend = now.weekday() >= 5
    is_holiday = today in NSE_HOLIDAYS_2026
    is_trading_day = not is_weekend and not is_holiday

    status = "CLOSED"
    label = "⚫ Market Closed"
    is_live = False

    if is_weekend:
        status = "WEEKEND"
        label = "⚫ Weekend"
    elif is_holiday:
        status = "HOLIDAY"
        label = "🔴 Holiday"
    elif PRE_MARKET_OPEN <= time_now < SESSION_OPEN:
        status = "PRE-MARKET"
        label = "🟡 Pre-Market"
    elif SESSION_OPEN <= time_now <= SESSION_CLOSE:
        status = "LIVE"
        label = "🟢 LIVE"
        is_live = True
    elif SESSION_CLOSE < time_now <= AFTER_MARKET_CLOSE:
        status = "AFTER-MARKET"
        label = "🟠 After-Market"

    if is_live:
        last_update_dt = now.replace(second=0, microsecond=0)
    else:
        last_update_dt = _default_last_update(now)

    next_open_dt = _next_open_dt(now, status)

    return {
        "status": status,
        "label": label,
        "is_live": is_live,
        "is_trading_day": is_trading_day,
        "session_open": "09:15",
        "session_close": "15:30",
        "last_update": last_update_dt.strftime("%Y-%m-%d %H:%M:%S"),
        "data_age_str": _format_age(now - last_update_dt),
        "next_open": next_open_dt.strftime("%a %H:%M IST"),
        "source": _get_source(),
    }
