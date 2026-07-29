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
from typing import Optional

logger = logging.getLogger(__name__)

# ── Holdings config ────────────────────────────────────────────────────────────
# Units calculated from: current_value (29-Jul-2026) ÷ latest NAV
# avg_nav = invested ÷ units  (your average purchase price per unit)
# Update `units` after each new SIP instalment.

MF_HOLDINGS: dict = {
    "Quant Multi Asset Allocation": {
        "scheme_code": 120821,
        "units":       1024.173,
        "avg_nav":     168.8788,
        "invested":    172961,
        "sip_amount":  10000,
    },
    "Parag Parikh Flexi Cap": {
        "scheme_code": 122639,
        "units":       1939.032,
        "avg_nav":     87.5292,
        "invested":    169722,
        "sip_amount":  10000,
    },
    "Axis Small Cap": {
        "scheme_code": 125354,
        "units":       1126.606,
        "avg_nav":     114.4979,
        "invested":    128994,
        "sip_amount":  7000,
    },
    "HDFC Mid Cap": {
        "scheme_code": 118989,
        "units":       224.040,
        "avg_nav":     219.7951,
        "invested":    49243,
        "sip_amount":  6000,
    },
    "Nippon India Small Cap": {
        "scheme_code": 118777,
        "units":       34.683,
        "avg_nav":     186.7498,
        "invested":    6477,
        "sip_amount":  0,
    },
    "Quant Small Cap": {
        "scheme_code": 120828,
        "units":       16.961,
        "avg_nav":     274.6360,
        "invested":    4658,
        "sip_amount":  0,
    },
}

# Monthly SIP total for display
MONTHLY_SIP_TOTAL = sum(m["sip_amount"] for m in MF_HOLDINGS.values())


def _fetch_latest_nav(scheme_code: int) -> tuple[Optional[float], Optional[str]]:
    """Fetch latest NAV from mfapi.in. Returns (nav, date_str) or (None, None)."""
    import ssl
    url = f"https://api.mfapi.in/mf/{scheme_code}/latest"
    try:
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        req = urllib.request.Request(url, headers={"User-Agent": "swing-screener/1.0"})
        with urllib.request.urlopen(req, context=ctx, timeout=10) as resp:
            data = json.loads(resp.read())
        nav_entry = data["data"][0]
        return float(nav_entry["nav"]), nav_entry["date"]
    except Exception as e:
        logger.warning("mfapi.in fetch failed for scheme %s: %s", scheme_code, e)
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
        nav, nav_date, current_value, pnl, pnl_pct
    """
    funds       = []
    total_inv   = 0.0
    total_curr  = 0.0
    nav_date    = None
    errors      = []

    for name, meta in MF_HOLDINGS.items():
        scheme_code = meta["scheme_code"]
        units       = meta["units"]
        avg_nav     = meta["avg_nav"]
        invested    = meta["invested"]

        nav, date = _fetch_latest_nav(scheme_code)

        if nav is not None:
            current_value = units * nav
            pnl           = current_value - invested
            pnl_pct       = (pnl / invested * 100) if invested > 0 else 0.0
            nav_date      = nav_date or date
        else:
            current_value = None
            pnl           = None
            pnl_pct       = None
            errors.append(name)

        total_inv  += invested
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
