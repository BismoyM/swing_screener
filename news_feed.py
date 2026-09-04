"""Daily market-wide news sweep with symbol attribution.

The platform could already answer "what is the news for RELIANCE?" -- but only
if you already knew to ask about RELIANCE. That makes news a confirmation step,
never a source of ideas. Nothing scanned the market and reported back which
stocks were in the news today, and none of the 21 scheduled jobs touched news
at all.

This module runs the query in the other direction. It sweeps catalyst-shaped
queries across the market, attributes each headline to an NSE symbol via
news_resolve, and persists the result so a day's news becomes a searchable
record rather than a transient fetch.

Two corrections to how news was being read before:

* Recency is enforced. A Google News query for a symbol happily returns items
  from weeks ago; treating those as "today's news" manufactures catalysts that
  have already played out. Anything older than MAX_AGE_HOURS is dropped at
  ingest, and the publish timestamp is stored so downstream can weight by age.
* Attribution is checked. Headlines that resolve to no symbol are stored as
  market-level context instead of being forced onto a ticker.

Data tier: reads news_client and news_resolve, writes SQLite. Never raises at
the call site -- an offline morning degrades to the stored history, and an
empty history degrades to an empty list.
"""

from __future__ import annotations

import logging
import os
import re
import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional

logger = logging.getLogger(__name__)

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "news_feed.db")

# Anything older than this is not news for trading purposes.
MAX_AGE_HOURS = 36

# Google News relevance-ranks by default, which returns items up to *seven
# months* old for these queries -- measured, not assumed. The `when:` operator
# constrains recency at the source so the sweep spends its budget on today's
# news instead of discarding 94% of what it downloads. The client-side
# is_fresh() gate is kept as well: this operator is undocumented and the other
# providers do not support it.
RECENCY_OPERATOR = "when:2d"

# Catalyst-shaped queries. These look for the *event* rather than the company,
# which is what lets a stock surface without being asked for by name.
SWEEP_QUERIES = (
    "stock order win contract",
    "Q results profit surge",
    "brokerage upgrade target price",
    "block deal stake buy",
    "stock hits 52 week high",
    "company expansion capex approval",
    "stock buyback dividend announcement",
    "sector outlook demand growth",
)

CATALYSTS = {
    "ORDER_WIN": ("order", "contract", "bags", "wins", "awarded", "loi"),
    "EARNINGS": ("q1", "q2", "q3", "q4", "results", "profit", "revenue",
                 "earnings", "margin"),
    "UPGRADE": ("upgrade", "target price", "buy rating", "outperform",
                "initiate coverage", "raises target"),
    "DOWNGRADE": ("downgrade", "cut target", "sell rating", "underperform"),
    "CORP_ACTION": ("dividend", "buyback", "bonus", "split", "record date"),
    "DEAL": ("acquisition", "merger", "stake", "block deal", "acquire"),
    "EXPANSION": ("capex", "expansion", "new plant", "capacity", "launch"),
    "REGULATORY": ("sebi", "probe", "penalty", "ban", "investigation",
                   "fraud", "raid", "supreme court", "tribunal", "notice"),
    "PRICE_ACTION": ("52 week high", "52-week high", "record high", "jumps",
                     "jump", "surges", "soars", "zooms", "rallies", "spikes",
                     "hits upper circuit", "multibagger"),
}


def _connect(db_path: Optional[str] = None) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path or DB_PATH)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS news_items (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            fingerprint   TEXT UNIQUE,
            symbol        TEXT,
            confidence    REAL,
            matched_on    TEXT,
            title         TEXT NOT NULL,
            url           TEXT,
            source        TEXT,
            published_at  TEXT,
            catalyst      TEXT,
            sentiment     TEXT,
            fetched_at    TEXT NOT NULL
        )
    """)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_news_symbol ON news_items(symbol)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_news_fetched ON news_items(fetched_at)")
    conn.commit()
    return conn


def _fingerprint(title: str) -> str:
    """Same story from three outlets should be stored once."""
    t = re.sub(r"[^a-z0-9 ]", " ", (title or "").lower())
    t = re.sub(r"\s+", " ", t).strip()
    words = [w for w in t.split() if len(w) > 2]
    return " ".join(words[:12])


def parse_published(raw: Optional[str]) -> Optional[datetime]:
    """RFC-822 or ISO-8601 to an aware UTC datetime. None when unparseable."""
    if not raw:
        return None
    try:
        from email.utils import parsedate_to_datetime
        dt = parsedate_to_datetime(raw)
        if dt is not None:
            return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except Exception:
        pass
    try:
        cleaned = raw.replace("Z", "+00:00")
        dt = datetime.fromisoformat(cleaned)
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except Exception:
        return None


def is_fresh(published: Optional[datetime], now: Optional[datetime] = None,
             max_age_hours: int = MAX_AGE_HOURS) -> bool:
    """Undated items are kept -- feeds omit dates and dropping them loses real
    news. Dated-but-old items are the actual problem and are rejected."""
    if published is None:
        return True
    ref = now or datetime.now(timezone.utc)
    if ref.tzinfo is None:
        ref = ref.replace(tzinfo=timezone.utc)
    age = ref - published
    return timedelta(hours=-6) <= age <= timedelta(hours=max_age_hours)


def _catalyst_patterns():
    """Compile each catalyst's keywords into one word-boundary regex.

    Plain substring matching mis-reads ordinary words that merely contain a
    keyword: 'Border tensions escalate' and 'reorder of inventory' both look
    like an order win, which would put an unrelated stock on a catalyst list.
    Boundaries keep multi-word phrases ('target price', '52 week high')
    working while refusing to match inside a longer word."""
    import re
    compiled = {}
    for name, words in CATALYSTS.items():
        parts = [r"\b%s\b" % re.escape(w) for w in words]
        compiled[name] = re.compile("|".join(parts), re.IGNORECASE)
    return compiled


_CATALYST_RE = None


def classify_catalyst(title: str) -> Optional[str]:
    global _CATALYST_RE
    if _CATALYST_RE is None:
        _CATALYST_RE = _catalyst_patterns()
    t = title or ""
    best = None
    best_hits = 0
    for name, pattern in _CATALYST_RE.items():
        hits = len(set(m.group(0).lower() for m in pattern.finditer(t)))
        if hits > best_hits:
            best, best_hits = name, hits
    return best


def classify_sentiment(title: str) -> str:
    try:
        from news_client import _NEGATIVE_WORDS, _POSITIVE_WORDS
    except Exception:
        return "neutral"
    t = (title or "").lower()
    pos = sum(1 for w in _POSITIVE_WORDS if w in t)
    neg = sum(1 for w in _NEGATIVE_WORDS if w in t)
    if pos > neg:
        return "positive"
    if neg > pos:
        return "negative"
    return "neutral"


def _fetch(query: str, max_results: int) -> List:
    try:
        from news_client import _fetch_rss
        return _fetch_rss(query, max_results) or []
    except Exception as exc:
        logger.debug("news fetch failed for %r: %s", query, exc)
        raise


def sweep(queries=None, max_per_query: int = 12,
          db_path: Optional[str] = None, now: Optional[datetime] = None,
          recency: Optional[str] = RECENCY_OPERATOR) -> Dict:
    """Fetch, attribute and store today's market news.

    Returns a summary dict. Never raises -- but a failure is reported in the
    'error' key rather than being flattened into an innocent-looking zero. A
    silent zero is indistinguishable from a quiet news day, and that ambiguity
    is how a dead feed survives unnoticed for days."""
    queries = list(queries or SWEEP_QUERIES)
    ref = now or datetime.now(timezone.utc)
    stored = 0
    resolved = 0
    seen = set()
    stale = 0
    errors = []
    conn = None
    try:
        import news_resolve
        names = news_resolve.load_names()
        conn = _connect(db_path)
        for q in queries:
            full_q = "%s %s" % (q, recency) if recency else q
            try:
                articles = _fetch(full_q, max_per_query)
            except Exception as exc:
                errors.append("%s: %s" % (type(exc).__name__, exc))
                continue
            for art in articles:
                title = getattr(art, "title", "") or ""
                fp = _fingerprint(title)
                if not fp or fp in seen:
                    continue
                seen.add(fp)
                pub = parse_published(getattr(art, "published_at", None))
                if not is_fresh(pub, ref):
                    stale += 1
                    continue
                hits = news_resolve.resolve(title, names)
                sym, conf, matched = (hits[0] if hits else (None, 0.0, ""))
                if sym:
                    resolved += 1
                try:
                    cur = conn.execute(
                        """INSERT OR IGNORE INTO news_items
                           (fingerprint, symbol, confidence, matched_on, title,
                            url, source, published_at, catalyst, sentiment,
                            fetched_at)
                           VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                        (fp, sym, conf, matched, title,
                         getattr(art, "url", "") or "",
                         getattr(art, "source", "") or "",
                         pub.isoformat() if pub else None,
                         classify_catalyst(title),
                         classify_sentiment(title),
                         ref.isoformat()))
                    stored += cur.rowcount or 0
                except Exception as exc:
                    logger.debug("store failed: %s", exc)
        conn.commit()
    except Exception as exc:
        logger.warning("news sweep failed: %s", exc)
        errors.append("%s: %s" % (type(exc).__name__, exc))
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass
    return {"fetched": len(seen), "stored": stored, "resolved": resolved,
            "stale_dropped": stale, "queries": len(queries),
            "swept_at": ref.isoformat(),
            "error": "; ".join(errors[:3]) if errors else None}


def get_recent(hours: int = 24, symbol: Optional[str] = None,
               only_resolved: bool = True, limit: int = 200,
               db_path: Optional[str] = None,
               now: Optional[datetime] = None) -> List[Dict]:
    """Stored news, newest first. Returns [] on any failure."""
    ref = now or datetime.now(timezone.utc)
    cutoff = (ref - timedelta(hours=hours)).isoformat()
    conn = None
    try:
        conn = _connect(db_path)
        conn.row_factory = sqlite3.Row
        sql = "SELECT * FROM news_items WHERE fetched_at >= ?"
        args: List = [cutoff]
        if symbol:
            sql += " AND symbol = ?"
            args.append(symbol.upper())
        elif only_resolved:
            sql += " AND symbol IS NOT NULL"
        sql += " ORDER BY COALESCE(published_at, fetched_at) DESC LIMIT ?"
        args.append(limit)
        return [dict(r) for r in conn.execute(sql, args).fetchall()]
    except Exception as exc:
        logger.debug("get_recent failed: %s", exc)
        return []
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


def symbols_in_news(hours: int = 24, min_confidence: float = 0.8,
                    db_path: Optional[str] = None,
                    now: Optional[datetime] = None) -> Dict[str, List[Dict]]:
    """{symbol: [items]} for symbols confidently in the news."""
    out: Dict[str, List[Dict]] = {}
    for item in get_recent(hours=hours, db_path=db_path, now=now):
        sym = item.get("symbol")
        if not sym or (item.get("confidence") or 0) < min_confidence:
            continue
        out.setdefault(sym, []).append(item)
    return out
