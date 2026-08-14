# ─────────────────────────────────────────────────────────────
# corp_actions.py — Corporate action alerts for held positions
#
# Architecture tier: DATA (fetches NSE/BSE announcements,
#                    returns plain dicts — no Streamlit imports)
#
# What it does:
#   - Fetches corporate action calendar from NSE (ex-date feed)
#   - Filters for symbols currently held in the journal
#   - Returns alerts: dividends, splits, bonus issues, rights
#   - Caches results for 4 hours so the dashboard doesn't
#     hammer the NSE server on every rerender
#
# Usage:
#   from corp_actions import get_alerts_for_holdings
#   alerts = get_alerts_for_holdings(["RELIANCE", "INFY"])
#
# Caller is responsible for displaying alerts — no st.* calls here.
# ─────────────────────────────────────────────────────────────
from __future__ import annotations

import datetime
import json
import os
import time
import urllib.request
import urllib.error
from typing import Optional

__all__ = [
    "get_alerts_for_holdings",
    "get_all_upcoming_actions",
    "fetch_nse_corp_actions",
    "ALERT_TYPES",
]

# ── Constants ─────────────────────────────────────────────────────────────────

# Actions we care about (NSE uses these exact purpose strings)
ALERT_TYPES = {"Dividend", "Bonus", "Rights", "Split", "Buyback", "AGM/EGM"}

# Lookahead window: warn if ex-date is within this many days
LOOKAHEAD_DAYS = 30

# Cache TTL in seconds (4 hours)
_CACHE_TTL = 4 * 60 * 60

# Local cache file (avoids repeat network calls during the same session)
_CACHE_FILE = os.path.join(os.path.dirname(__file__), ".corp_actions_cache.json")

# NSE corporate action calendar endpoint (public, no auth needed)
# Returns last 3 months + next 3 months of actions
_NSE_CA_URL = (
    "https://www.nseindia.com/api/corporates-corporateActions"
    "?index=equities"
)

# BSE corporate action calendar (fallback)
_BSE_CA_URL = (
    "https://api.bseindia.com/BseIndiaAPI/api/DefaultData/w"
    "?Type=EQ&Category=CA&flag=CA"
)

# User-agent required by NSE (plain urllib without it gets 403)
_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json",
    "Referer": "https://www.nseindia.com/",
}


# ── Cache helpers ──────────────────────────────────────────────────────────────

def _load_cache() -> Optional[dict]:
    """Return cached data if still fresh, else None."""
    if not os.path.exists(_CACHE_FILE):
        return None
    try:
        with open(_CACHE_FILE) as f:
            c = json.load(f)
        if time.time() - c.get("ts", 0) < _CACHE_TTL:
            return c.get("data")
    except Exception:
        pass
    return None


def _save_cache(data: list) -> None:
    try:
        with open(_CACHE_FILE, "w") as f:
            json.dump({"ts": time.time(), "data": data}, f)
    except Exception:
        pass


# ── NSE fetch ─────────────────────────────────────────────────────────────────

def _fetch_url(url: str, timeout: int = 10) -> Optional[list]:
    """Fetch JSON from url, return list or None on failure.

    Uses nse_data session (cookie-primed) for NSE endpoints;
    falls back to plain urllib for BSE and other URLs.
    """
    if "nseindia.com" in url:
        # Use the shared nse_data session which handles cookie priming
        try:
            from nse_data import _get_session
            r = _get_session().get(url, timeout=timeout)
            if r.status_code != 200:
                return None
            raw = r.json()
            if isinstance(raw, list):
                return raw
            if isinstance(raw, dict) and "data" in raw:
                return raw["data"]
            return None
        except Exception:
            return None

    # Non-NSE URLs (BSE fallback): plain urllib
    try:
        req = urllib.request.Request(url, headers=_HEADERS)
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = json.loads(r.read().decode())
        if isinstance(raw, list):
            return raw
        if isinstance(raw, dict) and "data" in raw:
            return raw["data"]
    except Exception:
        pass
    return None


def fetch_nse_corp_actions(force: bool = False) -> list:
    """
    Fetch corporate actions from NSE.  Uses 4-hour local cache.

    Returns a list of dicts with at least:
        symbol, series, purpose, exDate, recordDate, bcStartDate, bcEndDate

    Returns [] on network failure (caller should handle gracefully).
    """
    if not force:
        cached = _load_cache()
        if cached is not None:
            return cached

    data = _fetch_url(_NSE_CA_URL)

    # Fallback: try BSE if NSE fails (BSE has different schema — normalise)
    if not data:
        data = _fetch_url(_BSE_CA_URL)
        if data:
            data = _normalise_bse(data)

    if data:
        _save_cache(data)
        return data
    return []


def _normalise_bse(rows: list) -> list:
    """Map BSE field names → NSE field names so callers see one schema."""
    out = []
    for r in rows:
        out.append({
            "symbol":     r.get("scrip_cd", r.get("SCRIP_CD", "")),
            "series":     "EQ",
            "purpose":    r.get("Category", r.get("CATEGORY", "")),
            "exDate":     r.get("Ex_date", r.get("EX_DATE", "")),
            "recordDate": r.get("Record_date", r.get("RECORD_DATE", "")),
            "bcStartDate": "",
            "bcEndDate":   "",
            "remarks":    r.get("Remarks", r.get("REMARKS", "")),
            "source":     "BSE",
        })
    return out


# ── Date parsing ───────────────────────────────────────────────────────────────

def _parse_date(s: str) -> Optional[datetime.date]:
    """Parse NSE/BSE date strings like '04-Aug-2026' or '2026-08-04'."""
    if not s or s.strip() in ("-", ""):
        return None
    for fmt in ("%d-%b-%Y", "%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
        try:
            return datetime.datetime.strptime(s.strip(), fmt).date()
        except ValueError:
            continue
    return None


# ── Core filter ───────────────────────────────────────────────────────────────

def get_all_upcoming_actions(
    lookahead_days: int = LOOKAHEAD_DAYS,
    force: bool = False,
) -> list[dict]:
    """
    Return all upcoming corporate actions within the lookahead window.

    Each item:
        {
          "symbol":      str,
          "purpose":     str,       # "Dividend", "Bonus", "Split", …
          "ex_date":     date,
          "record_date": date | None,
          "remarks":     str,
          "days_away":   int,       # days from today to ex_date
          "urgency":     str,       # "high" (≤7d) / "medium" (≤14d) / "low"
        }
    """
    today  = datetime.date.today()
    cutoff = today + datetime.timedelta(days=lookahead_days)

    rows   = fetch_nse_corp_actions(force=force)
    alerts = []

    for r in rows:
        purpose = r.get("purpose", "")
        # Skip actions we don't care about
        if not any(a.lower() in purpose.lower() for a in ALERT_TYPES):
            continue

        ex_date = _parse_date(r.get("exDate", ""))
        if ex_date is None:
            continue
        if ex_date < today or ex_date > cutoff:
            continue

        days_away = (ex_date - today).days
        urgency   = "high" if days_away <= 7 else ("medium" if days_away <= 14 else "low")

        alerts.append({
            "symbol":      r.get("symbol", "").upper().strip(),
            "purpose":     purpose,
            "ex_date":     ex_date,
            "record_date": _parse_date(r.get("recordDate", "")),
            "remarks":     r.get("remarks", ""),
            "days_away":   days_away,
            "urgency":     urgency,
            "source":      r.get("source", "NSE"),
        })

    # Sort: soonest first
    alerts.sort(key=lambda x: x["ex_date"])
    return alerts


def get_alerts_for_holdings(
    symbols: list[str],
    lookahead_days: int = LOOKAHEAD_DAYS,
    force: bool = False,
) -> list[dict]:
    """
    Return upcoming corporate actions filtered to the given holdings symbols.

    Args:
        symbols:        list of ticker strings e.g. ["RELIANCE", "INFY"]
        lookahead_days: how many calendar days ahead to look (default 30)
        force:          bypass cache and fetch fresh from NSE

    Returns:
        Sorted list of alert dicts (same schema as get_all_upcoming_actions).
        Returns [] if network unavailable or no actions found.
    """
    if not symbols:
        return []

    # Normalise to uppercase set for O(1) lookup
    sym_set = {s.upper().strip() for s in symbols}

    all_actions = get_all_upcoming_actions(
        lookahead_days=lookahead_days,
        force=force,
    )

    return [a for a in all_actions if a["symbol"] in sym_set]


# ── Convenience: pull held symbols from journal ────────────────────────────────

def get_alerts_for_open_trades(
    lookahead_days: int = LOOKAHEAD_DAYS,
    force: bool = False,
) -> list[dict]:
    """
    Auto-detect currently held symbols from journal.py open trades,
    then return their corporate action alerts.

    This is the zero-argument convenience wrapper for the dashboard.
    """
    try:
        import journal
        trades = journal.get_all_trades()
        open_syms = [
            t["symbol"]
            for t in trades
            if t.get("status") in ("OPEN", "WATCHING", "PARTIAL")
            and t.get("symbol")
        ]
        return get_alerts_for_holdings(open_syms, lookahead_days=lookahead_days, force=force)
    except Exception:
        return []


# ── Summary string for dashboard header ───────────────────────────────────────

def alerts_summary(alerts: list[dict]) -> str:
    """
    Return a short summary string for dashboard display.
    e.g. "3 corp actions in next 30d (1 HIGH)"

    Returns "" if no alerts.
    """
    if not alerts:
        return ""
    high  = sum(1 for a in alerts if a["urgency"] == "high")
    parts = [f"{len(alerts)} corp action{'s' if len(alerts)>1 else ''} upcoming"]
    if high:
        parts.append(f"{high} within 7d ⚠️")
    return " · ".join(parts)


# ── CLI ───────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import sys

    print("\nCorporate Actions — Upcoming 30 days")
    print("=" * 50)

    symbols = sys.argv[1:] if len(sys.argv) > 1 else []

    if symbols:
        print(f"Filtering for: {', '.join(symbols)}")
        alerts = get_alerts_for_holdings(symbols)
    else:
        print("Fetching ALL upcoming actions (pass symbol args to filter)")
        alerts = get_all_upcoming_actions()

    if not alerts:
        print("  No corporate actions found (network may be unavailable offline)")
    else:
        for a in alerts:
            rec = a["record_date"].strftime("%d %b") if a["record_date"] else "—"
            print(
                f"  [{a['urgency'].upper():6}] "
                f"{a['symbol']:12} "
                f"{a['purpose']:20} "
                f"Ex: {a['ex_date'].strftime('%d %b %Y')} "
                f"({a['days_away']}d)  Rec: {rec}"
            )
    print()
