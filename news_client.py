"""news_client.py — NSE-aware news fetcher for pretrade checks.

Tries sources in order:
  1. MarketAux  (MARKETAUX_KEY in credentials.py — best tagged India news)
  2. GNews API  (GNEWS_API_KEY in credentials.py)
  3. NewsAPI    (NEWSAPI_KEY in credentials.py)
  4. Google News RSS  (no key, free, rate-limited)
  5. Returns []  (graceful degradation)

Usage:
    from news_client import get_stock_news, news_sentiment_summary
    articles = get_stock_news("BRITANNIA", max_results=5)
    summary  = news_sentiment_summary(articles)
"""

from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import List, Optional
from urllib.parse import quote_plus

import requests

logger = logging.getLogger(__name__)

# ── key import (graceful if not set) ─────────────────────────────────────────
def _cred(attr: str, default: str = "") -> str:
    try:
        import credentials as _c
        return getattr(_c, attr, default) or default
    except ImportError:
        return default


# ── data model ────────────────────────────────────────────────────────────────
@dataclass
class NewsArticle:
    title: str
    description: str
    url: str
    published_at: Optional[str]  # ISO-8601 string or None
    source: str                  # "gnews" | "newsapi" | "rss"


# ── MarketAux (primary — best India/NSE tagging) ─────────────────────────────
def _fetch_marketaux(query: str, max_results: int = 5) -> List[NewsArticle]:
    key = _cred("MARKETAUX_KEY")
    if not key:
        return []
    url = "https://api.marketaux.com/v1/news/all"
    try:
        r = requests.get(url, params={
            "search": query,
            "language": "en",
            "limit": max_results,
            "api_token": key,
        }, timeout=8)
        if r.status_code != 200:
            logger.debug("MarketAux HTTP %s", r.status_code)
            return []
        articles = []
        for a in r.json().get("data", []):
            articles.append(NewsArticle(
                title=a.get("title", ""),
                description=a.get("description", "") or "",
                url=a.get("url", ""),
                published_at=a.get("published_at"),
                source="marketaux",
            ))
        return articles
    except Exception as exc:
        logger.debug("MarketAux error: %s", exc)
        return []


# ── GNews ─────────────────────────────────────────────────────────────────────
def _fetch_gnews(query: str, max_results: int = 5) -> List[NewsArticle]:
    key = _cred("GNEWS_API_KEY")
    if not key:
        return []
    url = (
        f"https://gnews.io/api/v4/search"
        f"?q={quote_plus(query)}&lang=en&country=in"
        f"&max={max_results}&apikey={key}"
    )
    try:
        r = requests.get(url, timeout=8)
        if r.status_code != 200:
            logger.debug("GNews HTTP %s", r.status_code)
            return []
        data = r.json()
        articles = []
        for a in data.get("articles", []):
            articles.append(NewsArticle(
                title=a.get("title", ""),
                description=a.get("description", "") or "",
                url=a.get("url", ""),
                published_at=a.get("publishedAt"),
                source="gnews",
            ))
        return articles
    except Exception as exc:
        logger.debug("GNews error: %s", exc)
        return []


# ── NewsAPI ───────────────────────────────────────────────────────────────────
def _fetch_newsapi(query: str, max_results: int = 5) -> List[NewsArticle]:
    key = _cred("NEWSAPI_KEY")
    if not key:
        return []
    url = (
        "https://newsapi.org/v2/everything"
        f"?q={quote_plus(query)}&language=en&sortBy=publishedAt"
        f"&pageSize={max_results}&apiKey={key}"
    )
    try:
        r = requests.get(url, timeout=8)
        if r.status_code != 200:
            logger.debug("NewsAPI HTTP %s", r.status_code)
            return []
        data = r.json()
        articles = []
        for a in data.get("articles", []):
            articles.append(NewsArticle(
                title=a.get("title", ""),
                description=a.get("description", "") or "",
                url=a.get("url", ""),
                published_at=a.get("publishedAt"),
                source="newsapi",
            ))
        return articles
    except Exception as exc:
        logger.debug("NewsAPI error: %s", exc)
        return []


# ── Google News RSS (no key) ──────────────────────────────────────────────────
def _fetch_rss(query: str, max_results: int = 5) -> List[NewsArticle]:
    """Parses Google News RSS without extra dependencies."""
    url = (
        "https://news.google.com/rss/search"
        f"?q={quote_plus(query + ' NSE India')}&hl=en-IN&gl=IN&ceid=IN:en"
    )
    try:
        r = requests.get(url, timeout=8, headers={"User-Agent": "Mozilla/5.0"})
        if r.status_code != 200:
            return []
        items = re.findall(r"<item>(.*?)</item>", r.text, re.DOTALL)
        articles = []
        for item in items[:max_results]:
            def _tag(t: str) -> str:
                m = re.search(rf"<{t}[^>]*>(.*?)</{t}>", item, re.DOTALL)
                return m.group(1).strip() if m else ""
            title = re.sub(r"<[^>]+>", "", _tag("title"))
            pub = _tag("pubDate")
            link = _tag("link") or _tag("guid")
            if title:
                articles.append(NewsArticle(
                    title=title,
                    description="",
                    url=link,
                    published_at=pub or None,
                    source="rss",
                ))
        return articles
    except Exception as exc:
        logger.debug("RSS error: %s", exc)
        return []


# ── public interface ──────────────────────────────────────────────────────────
def get_stock_news(symbol: str, max_results: int = 5) -> List[NewsArticle]:
    """Return news articles for *symbol* (NSE code, e.g. 'BRITANNIA').

    Falls through GNews → NewsAPI → RSS → [] gracefully.
    """
    query = f"{symbol} NSE"

    articles = _fetch_marketaux(query, max_results)
    if articles:
        return articles

    articles = _fetch_gnews(query, max_results)
    if articles:
        return articles

    articles = _fetch_newsapi(query, max_results)
    if articles:
        return articles

    articles = _fetch_rss(query, max_results)
    return articles


_NEGATIVE_WORDS = {
    "fraud", "scam", "probe", "investigation", "scandal", "loss", "bankrupt",
    "default", "debt", "downgrade", "sell-off", "recall", "ban", "penalty",
    "fine", "delist", "demotion", "strike", "fire", "layoff", "crash",
    "tumbles", "slumps", "falls", "drops", "plunges", "weak", "miss",
}
_POSITIVE_WORDS = {
    "profit", "record", "growth", "surge", "rally", "upgrade", "buy",
    "strong", "beat", "outperform", "award", "deal", "contract", "order",
    "expansion", "launch", "dividend", "buyback", "acquisition",
}


def news_sentiment_summary(articles: List[NewsArticle]) -> dict:
    """Return a lightweight sentiment dict from article titles.

    Returns:
        {
            "count": int,
            "negative": int,
            "positive": int,
            "flag": "CAUTION" | "OK" | "NO_DATA",
            "headlines": [str, ...]
        }
    """
    if not articles:
        return {"count": 0, "negative": 0, "positive": 0, "flag": "NO_DATA", "headlines": []}

    neg = pos = 0
    headlines = []
    for a in articles:
        text = (a.title + " " + a.description).lower()
        words = set(re.findall(r"\b\w+\b", text))
        if words & _NEGATIVE_WORDS:
            neg += 1
        if words & _POSITIVE_WORDS:
            pos += 1
        headlines.append(a.title[:120])

    flag = "CAUTION" if neg >= 2 else "OK"
    return {
        "count": len(articles),
        "negative": neg,
        "positive": pos,
        "flag": flag,
        "headlines": headlines,
    }


if __name__ == "__main__":
    import sys
    sym = sys.argv[1] if len(sys.argv) > 1 else "BRITANNIA"
    arts = get_stock_news(sym, max_results=5)
    summ = news_sentiment_summary(arts)
    print(f"\n📰 News for {sym}: {summ['count']} articles  |  flag={summ['flag']}")
    for h in summ["headlines"]:
        print(f"  • {h}")
