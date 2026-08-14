"""calendar_client.py — NSE holiday fetcher via Calendarific API.

Usage:
    from calendar_client import get_nse_holidays
    holidays = get_nse_holidays(year=2027)
    # returns list of "YYYY-MM-DD" strings

Wire into paper_scheduler.py:
    from calendar_client import get_nse_holidays
    # Replace hard-coded list with get_nse_holidays(year) during startup or cron.

Calendarific free plan: 1000 req/year → ample for annual refresh.
Sign up at: https://calendarific.com/ → API Keys
Set CALENDARIFIC_KEY in credentials.py.
"""

from __future__ import annotations

import logging
from typing import List

import requests

logger = logging.getLogger(__name__)

# NSE-relevant Indian national holiday types (Calendarific type codes)
_NATIONAL_TYPES = {"national", "observance"}

# Expected NSE market holidays (subset of Indian national holidays).
# Calendarific returns ALL Indian public holidays; we filter to the ones
# NSE typically observes (they publish the official list each Oct/Nov).
_NSE_HOLIDAY_NAMES_PARTIAL = {
    "republic",         # Republic Day (Jan 26)
    "holi",             # Holi
    "good friday",      # Good Friday
    "ambedkar",         # Dr. Ambedkar Jayanti (Apr 14)
    "labour",           # Maharashtra Labour Day / May Day
    "independence",     # Independence Day (Aug 15)
    "ganesh",           # Ganesh Chaturthi
    "dussehra",         # Dussehra / Vijaya Dashami
    "diwali",           # Diwali (Laxmi Pujan)
    "balipratipada",    # Diwali Balipratipada
    "guru nanak",       # Guru Nanak Jayanti
    "christmas",        # Christmas Day
    "bakri",            # Bakr-Id / Eid ul Adha (approx)
    "eid",              # Eid ul Fitr
    "muharram",         # Muharram
    "ram navami",       # Ram Navami
    "mahavir",          # Mahavir Jayanti
}


def _cred(attr: str, default: str = "") -> str:
    try:
        import credentials as _c
        return getattr(_c, attr, default) or default
    except ImportError:
        return default


def get_nse_holidays(year: int) -> List[str]:
    """Return NSE market holidays for *year* as a list of 'YYYY-MM-DD' strings.

    Tries Calendarific API if key is set; falls back to empty list (caller
    should use hard-coded list in paper_scheduler.py).
    """
    key = _cred("CALENDARIFIC_KEY")
    if not key:
        logger.warning(
            "CALENDARIFIC_KEY not set in credentials.py — "
            "using hard-coded NSE holiday list in paper_scheduler.py"
        )
        return []

    url = (
        "https://calendarific.com/api/v2/holidays"
        f"?api_key={key}&country=IN&year={year}&type=national"
    )
    try:
        r = requests.get(url, timeout=10)
        r.raise_for_status()
        data = r.json()
    except Exception as exc:
        logger.warning("Calendarific API error: %s", exc)
        return []

    holidays_raw = data.get("response", {}).get("holidays", [])
    result = []
    for h in holidays_raw:
        name_lower = h.get("name", "").lower()
        date_iso = h.get("date", {}).get("iso", "")
        if not date_iso or len(date_iso) < 10:
            continue
        date_str = date_iso[:10]  # "YYYY-MM-DD"
        if any(kw in name_lower for kw in _NSE_HOLIDAY_NAMES_PARTIAL):
            result.append(date_str)

    result = sorted(set(result))
    logger.info("Calendarific: %d NSE holidays found for %d", len(result), year)
    return result


def refresh_paper_scheduler_holidays(year: int) -> bool:
    """Fetch holidays and write them back to paper_scheduler.py NSE_HOLIDAYS.

    Returns True if holidays were updated, False otherwise.
    This is a development helper — call from a cron or admin script in Oct/Nov
    once NSE publishes the official holiday list for the next year.
    """
    holidays = get_nse_holidays(year)
    if not holidays:
        logger.warning("No holidays fetched for %d — paper_scheduler.py unchanged", year)
        return False

    # Verify the file exists
    import os
    scheduler_path = os.path.join(os.path.dirname(__file__), "paper_scheduler.py")
    if not os.path.exists(scheduler_path):
        logger.error("paper_scheduler.py not found at %s", scheduler_path)
        return False

    with open(scheduler_path, "r") as f:
        content = f.read()

    # Build replacement block for the year
    lines = [f'    "{d}",  # {_holiday_label(d)}' for d in holidays]
    block = "\n".join(lines)

    logger.info(
        "Calendarific returned %d holidays for %d. "
        "Review and manually update paper_scheduler.py NSE_HOLIDAYS list.",
        len(holidays),
        year,
    )
    # Print for manual review — do NOT auto-write production schedules
    print(f"\n# --- Calendarific NSE holidays {year} ---")
    for d in holidays:
        print(f'    "{d}",  # {_holiday_label(d)}')
    print("# --- end ---\n")
    return True


def _holiday_label(date_str: str) -> str:
    """Return a short label like 'Mon Jan 26' for a date string."""
    try:
        from datetime import datetime
        dt = datetime.strptime(date_str, "%Y-%m-%d")
        return dt.strftime("%a %b %d")
    except Exception:
        return date_str


if __name__ == "__main__":
    import sys
    year = int(sys.argv[1]) if len(sys.argv) > 1 else 2027
    refresh_paper_scheduler_holidays(year)
