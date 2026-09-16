"""Rank the stocks that today's news surfaced.

The point of this module
------------------------
The existing news path can only *confirm* a symbol you already hold or already
screened -- you ask "what's the news on RELIANCE" and it answers. It can never
*surface* a name you weren't already looking at. news_feed sweeps the market
and resolves headlines to symbols; this module turns that raw stream into a
ranked shortlist.

What it deliberately does not do
--------------------------------
It does not generate entries, sizes, stops or scores that feed any trading
path. A catalyst is a reason to look, not a reason to buy -- news is the most
over-traded input in a retail workflow precisely because a headline feels like
information when it is usually already in the price. Every row here is a
research candidate.

The technical cross-check exists for that reason: a stock can be in the news
all day and still be untradeable (illiquid, gapped, mid-downtrend). Ranking on
news alone would produce a list of loud stocks rather than interesting ones.
Where technicals are unavailable the row is kept and marked, never silently
dropped and never assumed good.

Architecture tier: ANALYSIS. Reads news_feed + fetch + technical. Writes nothing.
"""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

# How much each catalyst type is worth as a *reason to look*. Hard events that
# change a company's cash flows outrank commentary about the share price:
# PRICE_ACTION is the weakest because "stock jumps 10%" is a description of a
# move that has already happened, which is the classic way to buy a top.
CATALYST_WEIGHT = {
    "ORDER_WIN": 25,
    "EARNINGS": 22,
    "DEAL": 20,
    "UPGRADE": 18,
    "EXPANSION": 16,
    "CORP_ACTION": 12,
    "REGULATORY": 10,   # usually bad news, but always worth seeing
    "DOWNGRADE": 10,
    "PRICE_ACTION": 5,
}

SENTIMENT_WEIGHT = {"positive": 12, "neutral": 4, "negative": 0}

# Several outlets carrying the same story is mild corroboration, so it is
# capped hard -- syndication means one wire story can appear five times and
# would otherwise dominate the ranking on its own.
MAX_COVERAGE_BONUS = 12
COVERAGE_PER_ITEM = 4

MIN_CONFIDENCE = 0.8     # name-level resolution or better; skip the weak rescues
DEFAULT_HOURS = 24
MIN_TECH_BARS = 60


def _finite(value: Any) -> Optional[float]:
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    if f != f or f in (float("inf"), float("-inf")):
        return None
    return f


def _news_score(items: List[Dict]) -> Dict[str, Any]:
    """Score a symbol's news cluster. Best catalyst wins, not the sum --
    five mentions of one order win is still one order win."""
    best_cat = None
    best_weight = 0
    for it in items:
        cat = it.get("catalyst")
        w = CATALYST_WEIGHT.get(cat or "", 0)
        if w > best_weight:
            best_cat, best_weight = cat, w

    sentiments = [(i.get("sentiment") or "neutral") for i in items]
    pos = sentiments.count("positive")
    neg = sentiments.count("negative")
    if pos > neg:
        mood = "positive"
    elif neg > pos:
        mood = "negative"
    else:
        mood = "neutral"

    coverage = min(MAX_COVERAGE_BONUS, COVERAGE_PER_ITEM * (len(items) - 1))
    score = best_weight + SENTIMENT_WEIGHT.get(mood, 0) + coverage
    return {
        "news_score": int(score),
        "catalyst": best_cat,
        "sentiment": mood,
        "mentions": len(items),
        "coverage_bonus": int(coverage),
    }


def _tech_snapshot(symbol: str, df, session_partial: bool = False) -> Dict[str, Any]:
    """Liquidity and trend context. Reports what it could not compute rather
    than substituting a neutral-looking default."""
    out: Dict[str, Any] = {
        "price": None, "vol_ratio": None, "rsi": None,
        "above_50dma": None, "tech_note": "",
    }
    if df is None or len(df) < MIN_TECH_BARS:
        out["tech_note"] = "insufficient history"
        return out
    try:
        from technical import add_volume, add_rsi, add_sma
        work = add_volume(df.copy())
        work = add_rsi(work)
        work = add_sma(work)
        last = work.iloc[-1]
        out["price"] = _finite(last.get("Close"))
        out["rsi"] = _finite(last.get("RSI"))
        # Mid-session the final bar carries a part-day volume count, which
        # would hold every ratio near zero and quietly disable the volume
        # bonus below. Read conviction from the last session that closed.
        if session_partial and len(work) >= 2:
            out["vol_ratio"] = _finite(work.iloc[-2].get("Vol_Ratio"))
            out["vol_partial"] = True
        else:
            out["vol_ratio"] = _finite(last.get("Vol_Ratio"))
            out["vol_partial"] = False
        dma50 = _finite(last.get("SMA50"))
        close = out["price"]
        if dma50 is not None and close is not None:
            out["above_50dma"] = close > dma50
    except Exception as exc:
        logger.debug("tech snapshot failed for %s: %s", symbol, exc)
        out["tech_note"] = "technicals unavailable"
    return out


def _tech_bonus(tech: Dict[str, Any]) -> int:
    """Small, bounded adjustment. Technicals rank the news list; they never
    outweigh the catalyst that put the stock on it."""
    bonus = 0
    vr = tech.get("vol_ratio")
    if vr is not None and vr >= 1.5:
        bonus += 10          # the market is actually reacting
    if tech.get("above_50dma") is True:
        bonus += 6
    rsi = tech.get("rsi")
    if rsi is not None and rsi >= 80:
        bonus -= 8           # already extended; a late entry is the usual trap
    return bonus


def get_news_picks(hours: int = DEFAULT_HOURS,
                   min_confidence: float = MIN_CONFIDENCE,
                   limit: int = 25,
                   with_technicals: bool = True,
                   news_map: Optional[Dict[str, List[Dict]]] = None,
                   price_data: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Ranked research candidates drawn from the last `hours` of news.

    Always returns a dict. On failure the list is empty and 'error' says why,
    so a broken feed cannot be mistaken for a quiet news day -- the same
    failure mode that once let the sweep silently return zero articles."""
    result: Dict[str, Any] = {
        "picks": [], "hours": hours, "symbols_in_news": 0,
        "generated_at": None, "error": None, "technicals": False,
        "session_partial": False,
    }
    try:
        from datetime import datetime, timezone
        result["generated_at"] = datetime.now(timezone.utc).isoformat()
    except Exception:
        pass

    if news_map is None:
        try:
            from news_feed import symbols_in_news
            news_map = symbols_in_news(hours=hours, min_confidence=min_confidence)
        except Exception as exc:
            logger.warning("news picks could not read the feed: %s", exc)
            result["error"] = "%s: %s" % (type(exc).__name__, exc)
            return result

    result["symbols_in_news"] = len(news_map)
    if not news_map:
        return result

    rows = []
    for symbol, items in news_map.items():
        row = {"symbol": symbol}
        row.update(_news_score(items))
        row["headline"] = (items[0].get("title") or "") if items else ""
        row["url"] = (items[0].get("url") or "") if items else ""
        rows.append(row)

    # Rank on news first so the technical fetch is limited to the shortlist
    # rather than every symbol that appeared in a headline.
    rows.sort(key=lambda r: -r["news_score"])
    shortlist = rows[:limit]

    if with_technicals and shortlist:
        if price_data is None:
            try:
                from fetch import get_ohlcv
                price_data = get_ohlcv([r["symbol"] for r in shortlist], days=120) or {}
            except Exception as exc:
                logger.debug("news picks technicals unavailable: %s", exc)
                price_data = {}
        result["technicals"] = bool(price_data)
        from technical import is_partial_session
        partial = is_partial_session(
            price_data[r["symbol"]] for r in shortlist if r["symbol"] in price_data)
        result["session_partial"] = partial
        for row in shortlist:
            tech = _tech_snapshot(row["symbol"], price_data.get(row["symbol"]), partial)
            row.update(tech)
            row["tech_bonus"] = _tech_bonus(tech)
            row["total_score"] = row["news_score"] + row["tech_bonus"]
    else:
        for row in shortlist:
            row["tech_bonus"] = 0
            row["total_score"] = row["news_score"]
            row["tech_note"] = "not requested"

    shortlist.sort(key=lambda r: (-r["total_score"], r["symbol"]))
    result["picks"] = shortlist
    return result


def format_picks(data: Dict[str, Any], top: int = 10) -> str:
    """Plain-text block for the morning brief and the CLI."""
    if data.get("error"):
        return "News picks unavailable — %s" % data["error"]
    picks = data.get("picks") or []
    if not picks:
        return "No stocks surfaced from news in the last %sh." % data.get("hours")

    lines = ["Stocks in the news (%d symbols, last %sh)"
             % (data.get("symbols_in_news", 0), data.get("hours"))]
    for i, p in enumerate(picks[:top], 1):
        bits = [p.get("catalyst") or "NEWS", p.get("sentiment") or ""]
        if p.get("mentions", 0) > 1:
            bits.append("%dx" % p["mentions"])
        if p.get("vol_ratio"):
            bits.append("vol %.1fx" % p["vol_ratio"])
        lines.append("%2d. %-12s %3d  [%s]" % (
            i, p["symbol"], p.get("total_score", 0),
            " · ".join(b for b in bits if b)))
        head = (p.get("headline") or "")[:88]
        if head:
            lines.append("    %s" % head)
    lines.append("")
    lines.append("Research candidates only — not entry signals.")
    return "\n".join(lines)
