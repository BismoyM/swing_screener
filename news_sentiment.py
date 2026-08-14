"""
news_sentiment.py — Per-stock news sentiment via Google News RSS.

Fetches the 6 most recent headlines for a symbol, matches positive and
negative keywords, and returns a structured sentiment result.

Usage:
    from news_sentiment import get_news_sentiment
    result = get_news_sentiment('RELIANCE')
    # -> {'label': 'Positive', 'reason': '✓ ...', 'headlines': [...]}
"""

import html as _html_mod
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET


_POSITIVE_WORDS = [
    'order', 'contract', 'win', 'revenue', 'profit', 'growth', 'expansion',
    'record', 'strong results', 'capacity', 'export', 'partnership', 'launch',
    'outperform', 'upgrade', 'buy rating', 'acquisition', 'new high',
    'buyback', 'debt free', 'deleveraging', 'q4 beat', 'beat estimate',
]

_NEGATIVE_WORDS = [
    'sebi', 'raid', 'investigation', 'fraud', 'penalty', 'default', 'loss',
    'debt', 'downgrade', 'probe', 'insider', 'arrested', 'fine', 'npa',
    'bankruptcy', 'income tax', 'cbi', ' ed ', 'write-off', 'insolvency',
    'promoter pledge', 'promoter selling', 'governance concern',
]


def get_news_sentiment(symbol: str) -> dict:
    """
    Fetch recent headlines from Google News RSS and score sentiment.

    Returns dict with keys:
        label     - 'Positive' | 'Neutral' | 'Negative'
        reason    - short headline that drove the classification (empty if Neutral with no trigger)
        headlines - list of up to 3 recent headlines
        pos       - count of positive keyword matches
        neg       - count of negative keyword matches
    """
    _NEUTRAL = {'label': 'Neutral', 'reason': '', 'headlines': [], 'pos': 0, 'neg': 0}
    try:
        # Delegate HTTP fetch to news_client (GNews → NewsAPI → Google RSS chain)
        try:
            from news_client import get_stock_news as _get_news
            articles = _get_news(symbol, max_results=6)
            headlines = [a.title for a in articles if a.title]
        except ImportError:
            # news_client not available — fall back to direct RSS
            query = urllib.parse.quote(symbol + ' NSE India stock')
            url = (f'https://news.google.com/rss/search'
                   f'?q={query}&hl=en-IN&gl=IN&ceid=IN:en')
            req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
            with urllib.request.urlopen(req, timeout=5) as resp:
                root = ET.fromstring(resp.read())
            headlines = []
            for item in root.findall('.//item')[:6]:
                t = item.find('title')
                if t is not None and t.text:
                    headlines.append(_html_mod.unescape(t.text))

        if not headlines:
            return _NEUTRAL

        pos = neg = 0
        pos_reason = neg_reason = None

        for h in headlines:
            hl = h.lower()
            for w in _POSITIVE_WORDS:
                if w in hl:
                    pos += 1
                    if pos_reason is None:
                        pos_reason = '✓ ' + h[:70]
                    break
            for w in _NEGATIVE_WORDS:
                if w in hl:
                    neg += 1
                    if neg_reason is None:
                        neg_reason = '⚠ ' + h[:70]
                    break

        # Negative signals weighted 2× — one confirmed negative is enough to flip label
        score = pos - neg * 2
        if score >= 2:
            label  = 'Positive'
            reason = pos_reason or ''
        elif score <= -1 or neg >= 1:
            label  = 'Negative'
            reason = neg_reason or pos_reason or ''
        else:
            label  = 'Neutral'
            reason = pos_reason or neg_reason or (headlines[0][:70] if headlines else '')

        return {
            'label':     label,
            'reason':    reason,
            'headlines': headlines[:3],
            'pos':       pos,
            'neg':       neg,
        }

    except Exception:
        return _NEUTRAL
