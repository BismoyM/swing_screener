"""external_apis.py — Unified wrapper for all free/keyed external APIs.

Sources (no key required):
  - open.er-api.com      → USD/INR live rate
  - cdn.jsdelivr.net     → currency-api USD/INR (fallback)
  - api.mfapi.in         → Indian mutual fund NAV data
  - tradestie.com        → WallStreetBets sentiment (US proxy)

Sources (key in credentials.py):
  - MarketAux            → MARKETAUX_KEY  — NSE-tagged stock news + sentiment
  - Finnhub              → FINNHUB_KEY    — earnings calendar, company news
  - Alpha Vantage        → ALPHAVANTAGE_KEY — OHLCV fallback, fundamentals
  - Twelve Data          → TWELVEDATA_KEY — OHLCV fallback (India coverage)
  - StockData.org        → STOCKDATA_KEY  — stock news + sentiment

All functions degrade gracefully when keys are missing or APIs are down.
"""

from __future__ import annotations

import logging
from typing import Optional

import requests

logger = logging.getLogger(__name__)
_TIMEOUT = 8


def _cred(attr: str, default: str = "") -> str:
    try:
        import credentials as _c
        return getattr(_c, attr, default) or default
    except ImportError:
        return default


# ─────────────────────────────────────────────────────────────────────────────
# 1. USD/INR (free, no key)
# ─────────────────────────────────────────────────────────────────────────────

def get_usd_inr() -> Optional[float]:
    """Return current USD/INR exchange rate. Tries two free endpoints."""
    # Primary: open.er-api.com
    try:
        r = requests.get("https://open.er-api.com/v6/latest/USD", timeout=_TIMEOUT)
        if r.status_code == 200:
            rate = r.json().get("rates", {}).get("INR")
            if rate:
                return float(rate)
    except Exception:
        pass

    # Fallback: jsdelivr currency-api
    try:
        url = "https://cdn.jsdelivr.net/npm/@fawazahmed0/currency-api@latest/v1/currencies/usd.json"
        r = requests.get(url, timeout=_TIMEOUT)
        if r.status_code == 200:
            rate = r.json().get("usd", {}).get("inr")
            if rate:
                return float(rate)
    except Exception:
        pass

    return None


def get_usd_inr_context() -> dict:
    """Return USD/INR with context dict for morning report.

    Returns:
        {
            "rate": float | None,
            "label": str,        # "₹95.4/USD"
            "signal": str,       # "WEAK_INR" | "STRONG_INR" | "NEUTRAL" | "UNAVAILABLE"
            "note": str
        }
    Typical thresholds:
      USD/INR > 85 = INR weak vs history (FII caution zone)
      USD/INR < 82 = INR strong (FII inflow friendly)
    """
    rate = get_usd_inr()
    if rate is None:
        return {"rate": None, "label": "N/A", "signal": "UNAVAILABLE", "note": "FX data unavailable"}

    label = f"₹{rate:.1f}/USD"

    if rate > 86:
        signal = "WEAK_INR"
        note = f"INR weak ({label}) — FII outflow risk, watch for regime deterioration"
    elif rate < 82:
        signal = "STRONG_INR"
        note = f"INR strong ({label}) — FII inflow friendly, supports BULL regime"
    else:
        signal = "NEUTRAL"
        note = f"INR stable ({label}) — no significant FX pressure"

    return {"rate": rate, "label": label, "signal": signal, "note": note}


# ─────────────────────────────────────────────────────────────────────────────
# 2. Indian MF Flows via mfapi.in (free, no key)
# ─────────────────────────────────────────────────────────────────────────────

# Key large-cap / equity MF scheme codes from mfapi.in
# Nifty 50 index funds / large-cap funds as FII proxy
_MF_SCHEMES = {
    "Nifty 50 Index (UTI)":      "120716",
    "Nifty 50 Index (SBI)":      "125497",
    "Large Cap (Mirae)":         "118834",
    "Flexi Cap (Parag Parikh)":  "122639",
}


def get_mf_nav_trend(scheme_code: str, days: int = 5) -> Optional[dict]:
    """Return NAV trend for a single MF scheme.

    Returns:
        {"name": str, "latest_nav": float, "change_pct": float, "date": str}
    """
    try:
        r = requests.get(f"https://api.mfapi.in/mf/{scheme_code}", timeout=_TIMEOUT)
        if r.status_code != 200:
            return None
        data = r.json()
        navs = data.get("data", [])
        if len(navs) < days:
            return None
        latest = float(navs[0]["nav"])
        prev = float(navs[days - 1]["nav"])
        change_pct = (latest / prev - 1) * 100 if prev else 0
        return {
            "name": data["meta"]["scheme_name"][:40],
            "latest_nav": latest,
            "change_pct": round(change_pct, 2),
            "date": navs[0]["date"],
        }
    except Exception as exc:
        logger.debug("mfapi error for %s: %s", scheme_code, exc)
        return None


def get_mf_flows_summary() -> dict:
    """Return a summary of equity MF NAV trends as a regime proxy.

    Returns:
        {
            "funds": [{"name", "change_pct", "date"}, ...],
            "avg_change_pct": float,
            "signal": "BULLISH" | "BEARISH" | "NEUTRAL" | "UNAVAILABLE",
            "note": str
        }
    """
    results = []
    for name, code in _MF_SCHEMES.items():
        trend = get_mf_nav_trend(code, days=5)
        if trend:
            results.append(trend)

    if not results:
        return {
            "funds": [], "avg_change_pct": 0.0,
            "signal": "UNAVAILABLE", "note": "MF data unavailable"
        }

    avg = sum(f["change_pct"] for f in results) / len(results)

    if avg > 1.0:
        signal = "BULLISH"
        note = f"Equity MFs up avg {avg:.1f}% (5d) — institutional buying supports BULL"
    elif avg < -1.0:
        signal = "BEARISH"
        note = f"Equity MFs down avg {avg:.1f}% (5d) — caution, institutional selling"
    else:
        signal = "NEUTRAL"
        note = f"Equity MFs flat avg {avg:.1f}% (5d) — sideways institutional flow"

    return {
        "funds": results,
        "avg_change_pct": round(avg, 2),
        "signal": signal,
        "note": note,
    }


# ─────────────────────────────────────────────────────────────────────────────
# 3. MarketAux — NSE-tagged news + sentiment (needs MARKETAUX_KEY)
# ─────────────────────────────────────────────────────────────────────────────

def get_marketaux_news(symbol: str, max_results: int = 5) -> list:
    """Return news articles tagged to *symbol* from MarketAux.

    MarketAux tags articles to actual stock tickers — better quality than GNews.
    Sign up: https://www.marketaux.com/  →  free 100 req/day
    Set MARKETAUX_KEY in credentials.py.
    """
    key = _cred("MARKETAUX_KEY")
    if not key:
        return []
    try:
        r = requests.get(
            "https://api.marketaux.com/v1/news/all",
            params={
                "symbols": f"{symbol}.NSE",
                "filter_entities": "true",
                "language": "en",
                "api_token": key,
                "limit": max_results,
            },
            timeout=_TIMEOUT,
        )
        if r.status_code != 200:
            return []
        articles = r.json().get("data", [])
        return [
            {
                "title": a.get("title", ""),
                "sentiment": a.get("entities", [{}])[0].get("sentiment_score", 0)
                if a.get("entities") else 0,
                "url": a.get("url", ""),
                "published_at": a.get("published_at", ""),
            }
            for a in articles
        ]
    except Exception as exc:
        logger.debug("MarketAux error: %s", exc)
        return []


# ─────────────────────────────────────────────────────────────────────────────
# 4. Finnhub — earnings calendar + news (needs FINNHUB_KEY)
# ─────────────────────────────────────────────────────────────────────────────

def get_finnhub_earnings(symbol: str) -> Optional[dict]:
    """Return next earnings date for *symbol* from Finnhub.

    Sign up: https://finnhub.io/  →  free 60 req/min
    Set FINNHUB_KEY in credentials.py.
    India NSE format: "NSE:{symbol}"  e.g. "NSE:BRITANNIA"
    """
    key = _cred("FINNHUB_KEY")
    if not key:
        return None
    try:
        from datetime import date, timedelta
        today = date.today()
        to_date = today + timedelta(days=60)
        r = requests.get(
            "https://finnhub.io/api/v1/calendar/earnings",
            params={
                "symbol": f"NSE:{symbol}",
                "from": str(today),
                "to": str(to_date),
                "token": key,
            },
            timeout=_TIMEOUT,
        )
        if r.status_code != 200:
            return None
        data = r.json().get("earningsCalendar", [])
        if data:
            e = data[0]
            days_away = (date.fromisoformat(e["date"]) - today).days
            return {"date": e["date"], "days_away": days_away, "symbol": symbol}
        return None
    except Exception as exc:
        logger.debug("Finnhub earnings error: %s", exc)
        return None


# ─────────────────────────────────────────────────────────────────────────────
# 5. Alpha Vantage — OHLCV fallback (needs ALPHAVANTAGE_KEY)
# ─────────────────────────────────────────────────────────────────────────────

def get_alphavantage_ohlcv(symbol: str, outputsize: str = "compact"):
    """Return daily OHLCV DataFrame for *symbol* from Alpha Vantage.

    Sign up: https://www.alphavantage.co/support/#api-key  →  free 25 req/day
    Set ALPHAVANTAGE_KEY in credentials.py.
    NSE symbol format: "BSE:{symbol}" or just "{symbol}.BSE"
    Note: Alpha Vantage coverage of NSE stocks varies — best for large caps.
    outputsize: "compact" (100 rows) | "full" (20 years)
    """
    key = _cred("ALPHAVANTAGE_KEY")
    if not key:
        return None
    try:
        import pandas as pd
        r = requests.get(
            "https://www.alphavantage.co/query",
            params={
                "function": "TIME_SERIES_DAILY",
                "symbol": f"BSE:{symbol}",
                "outputsize": outputsize,
                "apikey": key,
            },
            timeout=15,
        )
        if r.status_code != 200:
            return None
        raw = r.json().get("Time Series (Daily)", {})
        if not raw:
            return None
        records = []
        for date_str, vals in raw.items():
            records.append({
                "Date": date_str,
                "Open": float(vals["1. open"]),
                "High": float(vals["2. high"]),
                "Low": float(vals["3. low"]),
                "Close": float(vals["4. close"]),
                "Volume": float(vals["5. volume"]),
            })
        df = pd.DataFrame(records)
        df["Date"] = pd.to_datetime(df["Date"])
        df = df.sort_values("Date").set_index("Date")
        return df if len(df) >= 5 else None
    except Exception as exc:
        logger.debug("Alpha Vantage error for %s: %s", symbol, exc)
        return None


# ─────────────────────────────────────────────────────────────────────────────
# 6. Twelve Data — OHLCV fallback (needs TWELVEDATA_KEY)
# ─────────────────────────────────────────────────────────────────────────────

def get_twelvedata_ohlcv(symbol: str, outputsize: int = 90):
    """Return daily OHLCV DataFrame from Twelve Data.

    Sign up: https://twelvedata.com/  →  free 800 credits/day
    Set TWELVEDATA_KEY in credentials.py.
    NSE exchange code: "NSE"
    """
    key = _cred("TWELVEDATA_KEY")
    if not key:
        return None
    try:
        import pandas as pd
        r = requests.get(
            "https://api.twelvedata.com/time_series",
            params={
                "symbol": symbol,
                "exchange": "NSE",
                "interval": "1day",
                "outputsize": outputsize,
                "apikey": key,
                "format": "JSON",
            },
            timeout=15,
        )
        if r.status_code != 200:
            return None
        values = r.json().get("values", [])
        if not values:
            return None
        import pandas as pd
        records = [
            {
                "Date": v["datetime"],
                "Open": float(v["open"]),
                "High": float(v["high"]),
                "Low": float(v["low"]),
                "Close": float(v["close"]),
                "Volume": float(v.get("volume", 0)),
            }
            for v in values
        ]
        df = pd.DataFrame(records)
        df["Date"] = pd.to_datetime(df["Date"])
        df = df.sort_values("Date").set_index("Date")
        return df if len(df) >= 5 else None
    except Exception as exc:
        logger.debug("Twelve Data error for %s: %s", symbol, exc)
        return None


# ─────────────────────────────────────────────────────────────────────────────
# 7. Macro summary for morning report
# ─────────────────────────────────────────────────────────────────────────────

def get_macro_context() -> dict:
    """Return combined macro context for morning report.

    Returns:
        {
            "usd_inr": dict (from get_usd_inr_context),
            "mf_flows": dict (from get_mf_flows_summary),
            "overall_signal": "BULLISH" | "BEARISH" | "NEUTRAL" | "MIXED",
            "summary_line": str
        }
    """
    fx = get_usd_inr_context()
    mf = get_mf_flows_summary()

    signals = [fx["signal"], mf["signal"]]
    bull_count = sum(1 for s in signals if "BULL" in s or "STRONG" in s)
    bear_count = sum(1 for s in signals if "BEAR" in s or "WEAK" in s)

    if bull_count >= 2:
        overall = "BULLISH"
    elif bear_count >= 2:
        overall = "BEARISH"
    elif bull_count > bear_count:
        overall = "BULLISH"
    elif bear_count > bull_count:
        overall = "BEARISH"
    else:
        overall = "NEUTRAL"

    summary_line = f"FX: {fx['label']} ({fx['signal']})  |  MF 5d avg: {mf['avg_change_pct']:+.1f}% ({mf['signal']})"

    return {
        "usd_inr": fx,
        "mf_flows": mf,
        "overall_signal": overall,
        "summary_line": summary_line,
    }


# ─────────────────────────────────────────────────────────────────────────────
# CLI test
# ─────────────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    print("\n📊 External APIs Status Check")
    print("=" * 50)

    print("\n💱 USD/INR:")
    fx = get_usd_inr_context()
    print(f"  {fx['label']}  |  {fx['signal']}  |  {fx['note']}")

    print("\n📈 MF Flows (5d):")
    mf = get_mf_flows_summary()
    for f in mf["funds"]:
        print(f"  {f['name'][:35]:<35} {f['change_pct']:+.2f}%")
    print(f"  → {mf['signal']}: {mf['note']}")

    print("\n🌐 Macro Context:")
    macro = get_macro_context()
    print(f"  {macro['summary_line']}")
    print(f"  Overall: {macro['overall_signal']}")

    print("\n🔑 Keyed APIs (status):")
    for key_name, api_name in [
        ("MARKETAUX_KEY", "MarketAux (stock news)"),
        ("FINNHUB_KEY",   "Finnhub (earnings cal)"),
        ("ALPHAVANTAGE_KEY", "Alpha Vantage (OHLCV)"),
        ("TWELVEDATA_KEY",   "Twelve Data (OHLCV)"),
        ("MARKETSTACK_KEY",  "Marketstack (OHLCV)"),
    ]:
        status = "✅ configured" if _cred(key_name) else "⚠️  key not set"
        print(f"  {api_name:<30} {status}")
