#!/usr/bin/env python3
"""
mf_tracker.py — Mutual Fund portfolio tracker

Fetches daily NAVs from mfapi.in (AMFI public data, no API key needed).
NAVs are published once per day after market close (~9–11 PM IST).

Holdings are stored as (units, avg_nav, invested) — update when you add
new SIP instalments or lump-sum purchases.
"""

import urllib.request
import json
import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Optional

logger = logging.getLogger(__name__)

# ── Holdings config ────────────────────────────────────────────────────────────
# Units calculated from: current_value (29-Jul-2026) ÷ latest NAV
# avg_nav = invested ÷ units  (your average purchase price per unit)
# Update `units` after each new SIP instalment.

MF_HOLDINGS: dict = {
    "Quant Multi Asset Allocation": {
        "scheme_code":    120821,
        "units":          1024.173,
        "avg_nav":        168.8788,
        "invested":       172961,     # Groww 30-Jul-2026
        "sip_amount":     10000,
        "last_known_nav": 182.6456,   # 29-Jul-2026 (HTTP fallback)
    },
    "Parag Parikh Flexi Cap": {
        "scheme_code":    122639,
        "units":          1939.032,
        "avg_nav":        87.5292,
        "invested":       169722,     # Groww 30-Jul-2026
        "sip_amount":     10000,
        "last_known_nav": 91.0119,    # 29-Jul-2026
    },
    "Axis Small Cap": {
        "scheme_code":    125354,
        "units":          1126.606,
        "avg_nav":        114.4979,
        "invested":       128994,     # Groww 30-Jul-2026
        "sip_amount":     7000,
        "last_known_nav": 133.12,     # 29-Jul-2026
    },
    "HDFC Mid Cap": {
        # SIP running — additional instalments received since last update
        "scheme_code":    118989,
        "units":          403.270,    # 93893 / 232.805  (30-Jul-2026)
        "avg_nav":        226.7170,   # 91399 / 403.270
        "invested":       91399,      # Groww 30-Jul-2026 (was 49243 — stale)
        "sip_amount":     6000,
        "last_known_nav": 232.805,    # 29-Jul-2026
    },
    "Nippon India Small Cap": {
        "scheme_code":    118777,
        "units":          34.683,
        "avg_nav":        186.7498,
        "invested":       6477,       # Groww 30-Jul-2026
        "sip_amount":     0,
        "last_known_nav": 202.895,    # 29-Jul-2026
    },
    "Quant Small Cap": {
        "scheme_code":    120828,
        "units":          16.961,
        "avg_nav":        274.6360,
        "invested":       4658,       # Groww 30-Jul-2026
        "sip_amount":     0,
        "last_known_nav": 308.8569,   # 29-Jul-2026
    },
}

# Monthly SIP total for display
MONTHLY_SIP_TOTAL = sum(m["sip_amount"] for m in MF_HOLDINGS.values())


def _fetch_latest_nav(scheme_code: int) -> tuple:
    """
    Fetch latest NAV from mfapi.in. Returns (nav, date_str) or (None, None).

    Strategy: try HTTPS first (short timeout), fall back to HTTP.
    Scheme 120821 (Quant Multi Asset) consistently times out on HTTPS/SSL
    on macOS due to LibreSSL incompatibility — HTTP works fine.
    """
    import ssl

    def _parse_response(raw: bytes):
        data = json.loads(raw)
        entry = data["data"][0]
        return float(entry["nav"]), entry["date"]

    # ── Try HTTPS first ────────────────────────────────────────
    https_url = f"https://api.mfapi.in/mf/{scheme_code}/latest"
    try:
        try:
            import certifi
            ctx = ssl.create_default_context(cafile=certifi.where())
        except ImportError:
            ctx = ssl.create_default_context()
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE
        req = urllib.request.Request(https_url, headers={"User-Agent": "swing-screener/1.0"})
        with urllib.request.urlopen(req, context=ctx, timeout=3) as resp:
            return _parse_response(resp.read())
    except Exception:
        pass  # Fall through to HTTP

    # ── Fall back to HTTP ──────────────────────────────────────
    http_url = f"http://api.mfapi.in/mf/{scheme_code}/latest"
    try:
        req = urllib.request.Request(http_url, headers={"User-Agent": "swing-screener/1.0"})
        with urllib.request.urlopen(req, timeout=4) as resp:
            return _parse_response(resp.read())
    except Exception as e:
        logger.warning("mfapi.in fetch failed for scheme %s (both HTTPS and HTTP): %s", scheme_code, e)
        return None, None


def get_mf_portfolio() -> dict:
    """
    Fetch latest NAVs and compute portfolio metrics for all MF holdings.

    Returns:
        {
            'funds': list[dict],       — one per fund
            'total_invested': float,
            'total_current':  float,
            'total_pnl':      float,
            'total_pnl_pct':  float,
            'nav_date':       str | None,   — date of NAV data
            'monthly_sip':    int,
            'error':          str | None,
        }

    Fund dict keys:
        name, scheme_code, units, avg_nav, invested,
        nav, nav_date, current_value, pnl, pnl_pct, nav_stale (bool)
    """
    funds      = []
    total_inv  = 0.0
    total_curr = 0.0
    nav_date   = None
    errors     = []

    # Fetch all schemes concurrently — worst case 7s total (3+4) instead of 42s sequential
    items = list(MF_HOLDINGS.items())
    _nav_cache = {}
    with ThreadPoolExecutor(max_workers=len(items)) as _ex:
        _futures = {_ex.submit(_fetch_latest_nav, meta["scheme_code"]): name for name, meta in items}
        for _fut in as_completed(_futures):
            try:
                _nav_cache[_futures[_fut]] = _fut.result()
            except Exception:
                _nav_cache[_futures[_fut]] = (None, None)

    for name, meta in items:
        scheme_code    = meta["scheme_code"]
        units          = meta["units"]
        avg_nav        = meta["avg_nav"]
        invested       = meta["invested"]
        fallback_nav   = meta.get("last_known_nav")

        nav, date = _nav_cache.get(name, (None, None))

        nav_stale = False
        if nav is None and fallback_nav is not None:
            # Use last known NAV as fallback so portfolio totals are always meaningful
            nav       = fallback_nav
            date      = "cached"
            nav_stale = True
            errors.append(name)

        if nav is not None:
            current_value = round(units * nav, 2)
            pnl           = round(current_value - invested, 2)
            pnl_pct       = round((pnl / invested * 100), 2) if invested > 0 else 0.0
            nav_date      = nav_date or (date if date != "cached" else nav_date)
        else:
            # No live nav AND no fallback — exclude from totals to avoid misleading figures
            current_value = None
            pnl           = None
            pnl_pct       = None
            errors.append(name)

        total_inv += invested
        if current_value is not None:
            total_curr += current_value

        funds.append({
            "name":          name,
            "scheme_code":   scheme_code,
            "units":         units,
            "avg_nav":       avg_nav,
            "invested":      invested,
            "sip_amount":    meta.get("sip_amount", 0),
            "nav":           nav,
            "nav_date":      date,
            "nav_stale":     nav_stale,
            "current_value": current_value,
            "pnl":           pnl,
            "pnl_pct":       pnl_pct,
        })

    total_pnl     = total_curr - total_inv if total_curr else 0.0
    total_pnl_pct = (total_pnl / total_inv * 100) if total_inv > 0 else 0.0

    return {
        "funds":          funds,
        "total_invested": total_inv,
        "total_current":  total_curr,
        "total_pnl":      total_pnl,
        "total_pnl_pct":  total_pnl_pct,
        "nav_date":       nav_date,
        "monthly_sip":    MONTHLY_SIP_TOTAL,
        "error":          ", ".join(errors) if errors else None,
    }
