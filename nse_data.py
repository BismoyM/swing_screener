"""nse_data.py — NSE official data: FII/DII flows, block deals, corporate actions.

All endpoints are free, no API key required.
Uses session cookie (NSE requires homepage visit first).
Data is official NSE published data — same source as NSE website.

Public functions:
    get_fii_dii()              → FII/DII net buy/sell for today
    get_block_deals(symbol)    → Block deals (during market hours only)
    get_corporate_actions(symbol, days_ahead) → Dividends/splits/bonus upcoming
    get_nse_context()          → Combined summary for morning report / pretrade check
"""

from __future__ import annotations

import logging
from datetime import datetime, date, timedelta
from typing import Optional
import requests

logger = logging.getLogger(__name__)

_SESSION: Optional[requests.Session] = None
_SESSION_PRIMED = False


def _get_session() -> requests.Session:
    """Return a primed NSE session (hits homepage once to get cookies)."""
    global _SESSION, _SESSION_PRIMED
    if _SESSION is None:
        _SESSION = requests.Session()
        _SESSION.headers.update({
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36",
            "Accept": "*/*",
            "Accept-Language": "en-US,en;q=0.9",
            "Referer": "https://www.nseindia.com/",
        })
    if not _SESSION_PRIMED:
        try:
            _SESSION.get("https://www.nseindia.com", timeout=10)
            _SESSION_PRIMED = True
        except Exception as exc:
            logger.debug("NSE session prime failed: %s", exc)
    return _SESSION


def _reset_session():
    """Force a new session on next call (call if getting 401/403)."""
    global _SESSION, _SESSION_PRIMED
    _SESSION = None
    _SESSION_PRIMED = False


# ─────────────────────────────────────────────────────────────────────────────
# 1. FII / DII Daily Flows
# ─────────────────────────────────────────────────────────────────────────────

def get_fii_dii() -> dict:
    """Return today's FII and DII net buy/sell in ₹ Crore.

    Returns:
        {
            "date": "13-Aug-2026",
            "fii_net": -510.69,       # negative = net seller
            "dii_net": 4353.09,       # positive = net buyer
            "fii_buy": 14492.46,
            "fii_sell": 15003.15,
            "dii_buy": 16565.14,
            "dii_sell": 12212.05,
            "signal": "DII_SUPPORTING" | "FII_BUYING" | "BOTH_BUYING" | "BOTH_SELLING" | "MIXED",
            "note": str,
            "available": bool
        }
    """
    try:
        s = _get_session()
        r = s.get("https://www.nseindia.com/api/fiidiiTradeReact", timeout=10)
        if r.status_code != 200:
            _reset_session()
            return {"available": False, "signal": "UNAVAILABLE", "note": "NSE FII/DII data unavailable"}

        data = r.json()
        fii = next((x for x in data if "FII" in x.get("category", "").upper()), None)
        dii = next((x for x in data if x.get("category", "").upper() == "DII"), None)

        if not fii or not dii:
            return {"available": False, "signal": "UNAVAILABLE", "note": "NSE FII/DII parse error"}

        fii_net = float(fii["netValue"])
        dii_net = float(dii["netValue"])
        trade_date = fii.get("date", "")

        if fii_net > 500 and dii_net > 500:
            signal = "BOTH_BUYING"
            note = f"FII +₹{fii_net:,.0f}Cr & DII +₹{dii_net:,.0f}Cr — strong institutional buying"
        elif fii_net > 500:
            signal = "FII_BUYING"
            note = f"FII net buying +₹{fii_net:,.0f}Cr — foreign inflows supporting market"
        elif dii_net > 500 and fii_net < 0:
            signal = "DII_SUPPORTING"
            note = f"DII buying +₹{dii_net:,.0f}Cr absorbing FII outflow ₹{fii_net:,.0f}Cr"
        elif fii_net < -500 and dii_net < -500:
            signal = "BOTH_SELLING"
            note = f"FII ₹{fii_net:,.0f}Cr & DII ₹{dii_net:,.0f}Cr both selling — avoid new entries"
        elif fii_net < -1000:
            signal = "FII_SELLING"
            note = f"FII selling ₹{fii_net:,.0f}Cr — significant foreign outflow, caution"
        else:
            signal = "MIXED"
            note = f"FII ₹{fii_net:+,.0f}Cr | DII ₹{dii_net:+,.0f}Cr — mixed institutional flow"

        return {
            "date": trade_date,
            "fii_net": fii_net,
            "dii_net": dii_net,
            "fii_buy": float(fii["buyValue"]),
            "fii_sell": float(fii["sellValue"]),
            "dii_buy": float(dii["buyValue"]),
            "dii_sell": float(dii["sellValue"]),
            "signal": signal,
            "note": note,
            "available": True,
        }
    except Exception as exc:
        logger.debug("FII/DII error: %s", exc)
        _reset_session()
        return {"available": False, "signal": "UNAVAILABLE", "note": str(exc)}


# ─────────────────────────────────────────────────────────────────────────────
# 2. Block Deals (live during market hours)
# ─────────────────────────────────────────────────────────────────────────────

def get_block_deals(symbol: Optional[str] = None) -> list:
    """Return today's block deals, optionally filtered by symbol.

    Block deals: trades ≥ 5 lakh shares or ₹5 Cr in a single transaction.
    Only available during market hours (09:15–15:30 IST).

    Returns list of dicts:
        [{"symbol", "client", "deal_type", "quantity", "price", "value_cr"}, ...]
    Returns [] outside market hours or if no deals today.
    """
    try:
        s = _get_session()
        r = s.get("https://www.nseindia.com/api/block-deal", timeout=10)
        if r.status_code != 200:
            return []

        data = r.json()
        deals_raw = data.get("data", [])
        if not deals_raw:
            return []

        result = []
        for d in deals_raw:
            sym = d.get("symbol", "").upper()
            if symbol and sym != symbol.upper():
                continue
            qty = float(d.get("qty", 0) or 0)
            price = float(d.get("price", 0) or 0)
            result.append({
                "symbol":    sym,
                "client":    d.get("client", ""),
                "deal_type": d.get("buyOrSell", ""),
                "quantity":  qty,
                "price":     price,
                "value_cr":  round(qty * price / 1e7, 2),
            })
        return result
    except Exception as exc:
        logger.debug("Block deals error: %s", exc)
        return []


# ─────────────────────────────────────────────────────────────────────────────
# 3. Corporate Actions (ex-date warnings)
# ─────────────────────────────────────────────────────────────────────────────

def get_corporate_actions(symbol: Optional[str] = None, days_ahead: int = 15) -> list:
    """Return upcoming corporate actions within *days_ahead* days.

    Covers: Dividend, Bonus, Split, Rights, Buyback.
    If *symbol* is given, filters to that stock only.

    Returns list of dicts:
        [{"symbol", "company", "subject", "ex_date", "days_away"}, ...]
    """
    try:
        s = _get_session()
        r = s.get(
            "https://www.nseindia.com/api/corporates-corporateActions?index=equities",
            timeout=10,
        )
        if r.status_code != 200:
            return []

        today = date.today()
        actions = []
        for item in r.json():
            sym = item.get("symbol", "").upper()
            if symbol and sym != symbol.upper():
                continue

            ex_date_str = item.get("exDate", "-")
            if ex_date_str == "-" or not ex_date_str:
                continue

            try:
                ex_dt = datetime.strptime(ex_date_str, "%d-%b-%Y").date()
            except ValueError:
                continue

            days_away = (ex_dt - today).days
            if 0 <= days_away <= days_ahead:
                subject = item.get("subject", "")
                # Categorise
                subj_lower = subject.lower()
                if "dividend" in subj_lower:
                    action_type = "DIVIDEND"
                elif "bonus" in subj_lower:
                    action_type = "BONUS"
                elif "split" in subj_lower:
                    action_type = "SPLIT"
                elif "rights" in subj_lower:
                    action_type = "RIGHTS"
                elif "buyback" in subj_lower:
                    action_type = "BUYBACK"
                else:
                    action_type = "CORPORATE_ACTION"

                actions.append({
                    "symbol":      sym,
                    "company":     item.get("comp", ""),
                    "subject":     subject,
                    "action_type": action_type,
                    "ex_date":     ex_date_str,
                    "days_away":   days_away,
                })

        return sorted(actions, key=lambda x: x["days_away"])
    except Exception as exc:
        logger.debug("Corporate actions error: %s", exc)
        return []


def get_corp_action_warning(symbol: str, days_ahead: int = 10) -> Optional[dict]:
    """Return the most imminent corporate action for *symbol*, or None.

    Use in pretrade_check to warn before ex-dividend/split/bonus.
    """
    actions = get_corporate_actions(symbol=symbol, days_ahead=days_ahead)
    return actions[0] if actions else None


# ─────────────────────────────────────────────────────────────────────────────
# 4. Combined context for morning report
# ─────────────────────────────────────────────────────────────────────────────

def get_nse_context() -> dict:
    """Return combined NSE institutional context for morning report.

    Returns:
        {
            "fii_dii": dict,
            "block_deals": list,
            "corp_actions_today": list,   # ex-date today or tomorrow
            "overall_signal": str,
            "summary_line": str
        }
    """
    fii_dii = get_fii_dii()
    block_deals = get_block_deals()
    corp_actions = get_corporate_actions(days_ahead=3)  # only imminent ones

    overall = fii_dii.get("signal", "UNAVAILABLE")
    summary = fii_dii.get("note", "FII/DII data unavailable")

    if block_deals:
        bd_line = f" | {len(block_deals)} block deal(s) today"
        summary += bd_line

    return {
        "fii_dii":           fii_dii,
        "block_deals":       block_deals,
        "corp_actions_today": corp_actions,
        "overall_signal":    overall,
        "summary_line":      summary,
    }


# ─────────────────────────────────────────────────────────────────────────────
# CLI test
# ─────────────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    import sys

    print("\n📊 NSE Official Data\n" + "=" * 50)

    print("\n💰 FII / DII Flows:")
    fd = get_fii_dii()
    if fd["available"]:
        print(f"  Date : {fd['date']}")
        print(f"  FII  : Buy ₹{fd['fii_buy']:,.0f}Cr  |  Sell ₹{fd['fii_sell']:,.0f}Cr  |  Net ₹{fd['fii_net']:+,.0f}Cr")
        print(f"  DII  : Buy ₹{fd['dii_buy']:,.0f}Cr  |  Sell ₹{fd['dii_sell']:,.0f}Cr  |  Net ₹{fd['dii_net']:+,.0f}Cr")
        print(f"  → {fd['signal']}: {fd['note']}")
    else:
        print(f"  {fd['note']}")

    symbol_arg = sys.argv[1] if len(sys.argv) > 1 else None

    print(f"\n📋 Corporate Actions (next 15 days{' for ' + symbol_arg if symbol_arg else ''}):")
    actions = get_corporate_actions(symbol=symbol_arg, days_ahead=15)
    if actions:
        for a in actions[:10]:
            print(f"  {a['symbol']:<12} {a['action_type']:<12} ex-date {a['ex_date']}  ({a['days_away']}d)  {a['subject'][:50]}")
    else:
        print("  None found")

    print(f"\n🔷 Block Deals{' for ' + symbol_arg if symbol_arg else ' (today)'}:")
    deals = get_block_deals(symbol=symbol_arg)
    if deals:
        for d in deals[:5]:
            print(f"  {d['symbol']:<12} {d['deal_type']:<4} {d['quantity']:>10,.0f} shares @ ₹{d['price']:,.0f}  (₹{d['value_cr']:.1f}Cr)  {d['client'][:30]}")
    else:
        print("  No block deals (market closed or none today)")
