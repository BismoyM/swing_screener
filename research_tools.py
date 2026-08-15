# research_tools.py — read-only research tools for the Multibagger research agent
#
# Architecture tier: SERVICE (read-only data gathering; NO trading logic)
#
# These tools reuse EXISTING project data providers and caches. They are the
# only sources the LangGraph research agent may draw evidence from. Contract:
#   * READ-ONLY. No writes, no orders, no shell, no scoring.
#   * FABRICATION-SAFE. On any missing data or error, a tool returns
#     {"available": False, ...} — it NEVER invents numbers, orders, customers,
#     capacity, guidance, estimates, or revenue.
#   * Every result carries a `source` string for provenance.
#
# The DEFAULT agent flow uses providers that perform NO conviction scoring
# (get_fundamentals / market_data / news / corporate actions). get_company_profile
# is provided but OPT-IN, because build_company_profile() runs the existing radar
# scorer as a byproduct — the agent must never calculate the Conviction V2 score,
# so it is excluded from the default gather set. Even when used, only FACTUAL
# fields are returned; all score_* fields are dropped.

from __future__ import annotations

import logging
from typing import Dict, List, Optional

logger = logging.getLogger(__name__)

# Category names (also used as evidence categories by the agent)
CAT_FINANCIALS = "financials"
CAT_PRICE = "price"
CAT_NEWS = "news"
CAT_SECTOR = "sector"
CAT_FILINGS = "filings"
CAT_PROFILE = "profile"
CAT_DISCLOSURE = "disclosure"   # BSE concall transcripts / investor presentations


def _empty(source: str, note: str = "") -> Dict[str, object]:
    return {"available": False, "source": source, "data": {}, "note": note}


# ── financials (no scoring) ──────────────────────────────────────────────────

def get_financials(symbol: str) -> Dict[str, object]:
    """
    Reuse fetch.get_fundamentals(): ROE, ROCE, D/E, EPS growth, Revenue growth,
    PE, market cap, sector, industry. Read-only; no scoring. Fabrication-safe.
    """
    source = "fetch.get_fundamentals (yfinance)"
    try:
        from fetch import get_fundamentals
        f = get_fundamentals(symbol) or {}
    except Exception as e:
        logger.debug("get_financials(%s) failed: %s", symbol, e)
        return _empty(source, "provider error")
    # Consider it available only if at least one real metric is present.
    metrics = ("roe", "roce", "debt_to_equity", "eps_growth", "revenue_growth", "pe", "market_cap")
    if not any(f.get(k) is not None for k in metrics):
        return _empty(source, "no fundamentals returned")
    data = {
        "name": f.get("name"),
        "sector": f.get("sector"),
        "industry": f.get("industry"),
        "market_cap": f.get("market_cap"),
        "pe": f.get("pe"),
        "roe_pct": f.get("roe"),
        "roce_pct": f.get("roce"),
        "debt_to_equity": f.get("debt_to_equity"),
        "eps_growth_pct": f.get("eps_growth"),
        "revenue_growth_pct": f.get("revenue_growth"),
    }
    return {"available": True, "source": source, "data": data, "note": ""}


# ── price context (no scoring) ───────────────────────────────────────────────

def _pct(a: Optional[float], b: Optional[float]) -> Optional[float]:
    try:
        if a is None or b in (None, 0):
            return None
        return round((a / b - 1.0) * 100.0, 1)
    except Exception:
        return None


def get_price_context(symbol: str, days: int = 400) -> Dict[str, object]:
    """
    Reuse market_data candles to derive price context: last close, 3M/6M/12M
    return, 52-week high/low, distance from high. Read-only. Fabrication-safe.
    """
    source = "market_data.get_candles"
    try:
        try:
            from market_data import get_candles_with_source
            df, src = get_candles_with_source(symbol, interval="1d", days=days)
            if src:
                source = "market_data.get_candles (%s)" % src
        except Exception:
            from market_data import get_candles
            df = get_candles(symbol, interval="1d", days=days)
        if df is None or len(df) == 0:
            return _empty(source, "no candles")
        closes = df["close"].astype(float).tolist() if "close" in df.columns else \
            df["Close"].astype(float).tolist()
    except Exception as e:
        logger.debug("get_price_context(%s) failed: %s", symbol, e)
        return _empty(source, "provider error")
    if not closes:
        return _empty(source, "no closes")

    last = closes[-1]

    def _ago(n):  # close n trading days ago
        return closes[-n - 1] if len(closes) > n else None

    data = {
        "last_close": round(last, 2),
        "ret_3m_pct": _pct(last, _ago(63)),
        "ret_6m_pct": _pct(last, _ago(126)),
        "ret_12m_pct": _pct(last, _ago(252)),
        "high_52w": round(max(closes[-252:]), 2),
        "low_52w": round(min(closes[-252:]), 2),
    }
    data["pct_from_52w_high"] = _pct(last, data["high_52w"])
    return {"available": True, "source": source, "data": data, "note": ""}


# ── news (no scoring) ────────────────────────────────────────────────────────

def get_news(symbol: str, max_results: int = 5) -> Dict[str, object]:
    """
    Reuse news_client.get_stock_news() + news_sentiment_summary(). Returns real
    headlines AND their article summaries (NewsArticle.description) with sources,
    plus a lightweight keyword sentiment flag (the flag is an INFERENCE, the
    headlines/summaries are VERIFIED reported facts). The article summaries give
    the research agent qualitative text to reason over for the TS questions —
    headlines alone carry almost no TS signal. Fabrication-safe: no articles =>
    available False.
    """
    source = "news_client.get_stock_news"
    try:
        from news_client import get_stock_news, news_sentiment_summary
        articles = get_stock_news(symbol, max_results=max_results) or []
        summary = news_sentiment_summary(articles)
    except Exception as e:
        logger.debug("get_news(%s) failed: %s", symbol, e)
        return _empty(source, "provider error")
    if not articles:
        return _empty(source, "no articles")
    srcs = sorted({getattr(a, "source", "") for a in articles if getattr(a, "source", "")})
    items: List[Dict[str, str]] = []
    for a in articles[:max_results]:
        title = (getattr(a, "title", "") or "").strip()
        desc = (getattr(a, "description", "") or "").strip()
        if not title and not desc:
            continue
        items.append({
            "title": title,
            "summary": desc,
            "source": getattr(a, "source", "") or "",
            "url": getattr(a, "url", "") or "",
        })
    data = {
        "count": summary.get("count", len(articles)),
        "positive": summary.get("positive", 0),
        "negative": summary.get("negative", 0),
        "flag": summary.get("flag", "OK"),
        "headlines": [it["title"] for it in items if it["title"]][:max_results],
        "summaries": items,
        "providers": srcs,
    }
    if srcs:
        source = "news_client (%s)" % ", ".join(srcs)
    return {"available": True, "source": source, "data": data, "note": ""}


# ── filings / corporate actions (no scoring) ─────────────────────────────────

def get_filings(symbol: str, days_ahead: int = 30) -> Dict[str, object]:
    """
    Reuse nse_data.get_corporate_actions(). NOTE: this is corporate actions
    (dividends, splits, board meetings) — the closest READ-ONLY 'filings' proxy
    available in the repo, NOT full regulatory filings/concalls. Honest about
    that limitation; missing => available False (never fabricated).
    """
    source = "nse_data.get_corporate_actions (NSE)"
    try:
        from nse_data import get_corporate_actions
        actions = get_corporate_actions(symbol, days_ahead=days_ahead) or []
    except Exception as e:
        logger.debug("get_filings(%s) failed: %s", symbol, e)
        return _empty(source, "provider error")
    if not actions:
        return _empty(source, "no corporate actions in window")
    items = []
    for a in actions[:10]:
        if isinstance(a, dict):
            items.append({k: a.get(k) for k in ("subject", "purpose", "exDate", "date") if k in a})
        else:
            items.append({"subject": str(a)})
    return {"available": True, "source": source,
            "data": {"kind": "corporate_actions", "items": items}, "note": ""}


# ── sector context (no scoring) ──────────────────────────────────────────────

def get_sector_context(symbol: str) -> Dict[str, object]:
    """
    Reuse config.SECTOR_MAP / fundamentals for sector + industry classification.
    Read-only; no scoring; fabrication-safe.
    """
    source = "config.SECTOR_MAP / fetch.get_fundamentals"
    sector = None
    industry = None
    try:
        from config import SECTOR_MAP
        for sec, syms in SECTOR_MAP.items():
            if symbol in syms:
                sector = sec
                break
    except Exception:
        pass
    if sector is None:
        try:
            from fetch import get_fundamentals
            f = get_fundamentals(symbol) or {}
            sector = f.get("sector")
            industry = f.get("industry")
        except Exception as e:
            logger.debug("get_sector_context(%s) failed: %s", symbol, e)
    if not sector or sector == "Unknown":
        return _empty(source, "sector unknown")
    return {"available": True, "source": source,
            "data": {"sector": sector, "industry": industry}, "note": ""}


# ── company profile (OPT-IN — triggers existing radar scorer as byproduct) ──

_SCORE_KEYS_EXCLUDED = (
    "score_business_transformation", "score_earnings_inflection", "score_runway_proxy",
    "score_valuation", "score_market_attention", "score_risk", "multibagger_radar_score",
    "radar_classification",
)


def get_company_profile(symbol: str) -> Dict[str, object]:
    """
    OPT-IN. Reuse services.multibagger_service.build_company_profile() for rich
    qualitative evidence (multi-year trends + transformation signals with their
    own source/confidence). Returns ONLY factual fields — every score_* field and
    the composite radar score are DROPPED and never surfaced to the agent.

    WARNING: build_company_profile() runs the existing radar scorer internally as
    a byproduct. The research agent therefore excludes this tool from its DEFAULT
    gather set (see multibagger_research_agent.DEFAULT_CATEGORIES) so that a normal
    run performs NO conviction scoring. This tool exists for explicit, opt-in use.
    """
    source = "services.multibagger_service.build_company_profile"
    try:
        from services.multibagger_service import build_company_profile
        prof = build_company_profile(symbol)
    except Exception as e:
        logger.debug("get_company_profile(%s) failed: %s", symbol, e)
        return _empty(source, "provider error")
    if prof is None:
        return _empty(source, "profile unavailable")

    def g(attr, default=None):
        return getattr(prof, attr, default)

    trans = []
    for t in (g("active_transformations", None) or []):
        if str(getattr(t, "direction", "") or "").upper() != "POSITIVE":
            continue
        trans.append({
            "label": getattr(t, "label", ""),
            "metric": getattr(t, "metric", ""),
            "source": getattr(t, "source", ""),
            "confidence": getattr(t, "confidence", ""),
            "evidence_quality": getattr(t, "evidence_quality", ""),
        })

    def _trend(tr):
        if tr is None:
            return None
        return {
            "years": getattr(tr, "years", None),
            "growth_rates": getattr(tr, "growth_rates", None),
            "is_accelerating": getattr(tr, "is_accelerating", None),
            "latest_value": getattr(tr, "latest_value", None),
        }

    data = {
        "company_name": g("company_name"),
        "sector": g("sector"),
        "industry": g("industry"),
        "market_cap_cr": g("market_cap_cr"),
        "primary_theme": g("primary_theme"),
        "revenue_growth_pct": g("revenue_growth_pct"),
        "eps_growth_pct": g("eps_growth_pct"),
        "roe_pct": g("roe_pct"),
        "roce_pct": g("roce_pct"),
        "debt_to_equity": g("debt_to_equity"),
        "ebitda_margin_latest_pct": g("ebitda_margin_latest_pct"),
        "transformations": trans[:6],
        "revenue_trend": _trend(g("revenue_trend")),
        "pat_trend": _trend(g("pat_trend")),
        "why_on_radar": g("why_on_radar", ""),
        "top_risks": list(g("top_risks", []) or [])[:5],
    }
    # Defensive: guarantee no score field leaks through.
    for k in _SCORE_KEYS_EXCLUDED:
        data.pop(k, None)
    return {"available": True, "source": source, "data": data, "note": ""}


# ── company disclosures (BSE concall transcripts / investor presentations) ───
# These wrap research_disclosures.py — a read-only evidence layer. Every excerpt
# carries a document_id + page number + publication_date so TS answers stay
# traceable. POINT-IN-TIME safe: max_publication_date filters out newer docs IN
# the tool (never merely in a prompt). Fabrication-safe: missing => available False.

def get_disclosure_evidence(symbol: str, max_publication_date: Optional[str] = None) -> Dict[str, object]:
    """Grounded, page-cited TS evidence extracted from the company's most recent
    concall transcript / investor presentation (on/before the PIT cutoff)."""
    source = "research_disclosures (BSE)"
    try:
        import research_disclosures as rd
        return rd.get_disclosure_evidence(symbol, max_publication_date=max_publication_date)
    except Exception as e:
        logger.debug("disclosure evidence failed for %s: %s", symbol, e)
        return _empty(source, "provider error")


def search_company_disclosures(symbol: str, max_publication_date: Optional[str] = None) -> Dict[str, object]:
    """Read-only discovery of a company's concall/investor-presentation docs."""
    source = "research_disclosures.discover (BSE)"
    try:
        import research_disclosures as rd
        docs = rd.discover_disclosures(symbol, max_publication_date=max_publication_date)
    except Exception as e:
        logger.debug("disclosure discovery failed for %s: %s", symbol, e)
        return _empty(source, "provider error")
    if not docs:
        return _empty(source, "no disclosures found within cutoff")
    return {"available": True, "source": source, "data": {"documents": docs}, "note": ""}


def get_concall_transcripts(symbol: str, max_publication_date: Optional[str] = None) -> Dict[str, object]:
    """Read-only list of the company's concall-transcript documents."""
    source = "research_disclosures (BSE concall transcripts)"
    try:
        import research_disclosures as rd
        docs = rd.get_concall_transcripts(symbol, max_publication_date=max_publication_date)
    except Exception as e:
        logger.debug("concall lookup failed for %s: %s", symbol, e)
        return _empty(source, "provider error")
    if not docs:
        return _empty(source, "no concall transcripts found within cutoff")
    return {"available": True, "source": source, "data": {"documents": docs}, "note": ""}


def get_investor_presentations(symbol: str, max_publication_date: Optional[str] = None) -> Dict[str, object]:
    """Read-only list of the company's investor-presentation documents."""
    source = "research_disclosures (BSE investor presentations)"
    try:
        import research_disclosures as rd
        docs = rd.get_investor_presentations(symbol, max_publication_date=max_publication_date)
    except Exception as e:
        logger.debug("presentation lookup failed for %s: %s", symbol, e)
        return _empty(source, "provider error")
    if not docs:
        return _empty(source, "no investor presentations found within cutoff")
    return {"available": True, "source": source, "data": {"documents": docs}, "note": ""}


def search_disclosure_text(symbol: str, query: str,
                           max_publication_date: Optional[str] = None) -> Dict[str, object]:
    """Read-only full-text search across a company's disclosures. Returns ranked
    excerpts with document_id + page provenance."""
    source = "research_disclosures.search (BSE)"
    try:
        import research_disclosures as rd
        hits = rd.search_disclosure_text(symbol, query, max_publication_date=max_publication_date)
    except Exception as e:
        logger.debug("disclosure search failed for %s: %s", symbol, e)
        return _empty(source, "provider error")
    if not hits:
        return _empty(source, "no matching disclosure text")
    return {"available": True, "source": source, "data": {"matches": hits}, "note": ""}


def read_disclosure(document_id: str, page_start: Optional[int] = None,
                    page_end: Optional[int] = None, symbol: Optional[str] = None) -> Dict[str, object]:
    """Read-only page text of a cached disclosure (inclusive page_start..page_end)."""
    source = "research_disclosures.read (BSE)"
    try:
        import research_disclosures as rd
        page_range = (page_start, page_end) if (page_start and page_end) else None
        res = rd.read_disclosure(document_id, page_range=page_range, symbol=symbol)
    except Exception as e:
        logger.debug("read_disclosure failed for %s: %s", document_id, e)
        return _empty(source, "provider error")
    if not res.get("available"):
        return _empty(res.get("source", source), res.get("note", "document not cached"))
    return {"available": True, "source": res.get("source", source),
            "data": {"document_id": document_id, "pages": res.get("pages", [])}, "note": ""}


# ── LangChain tool wrappers ──────────────────────────────────────────────────

def build_research_tools() -> list:
    """Expose the read-only research tools as LangChain StructuredTools (or []
    if langchain-core is absent). No unrestricted shell tool is ever exposed."""
    try:
        from langchain_core.tools import StructuredTool
    except Exception:
        return []
    return [
        StructuredTool.from_function(func=get_financials, name="get_financials",
                                     description="Read-only fundamentals (ROE/ROCE/D-E/growth/PE/market cap) for an NSE symbol."),
        StructuredTool.from_function(func=get_price_context, name="get_price_context",
                                     description="Read-only price context (returns, 52w high/low) for an NSE symbol."),
        StructuredTool.from_function(func=get_news, name="get_news",
                                     description="Read-only recent news headlines + keyword sentiment for an NSE symbol."),
        StructuredTool.from_function(func=get_filings, name="get_filings",
                                     description="Read-only NSE corporate actions (dividends/splits/board meetings) for an NSE symbol."),
        StructuredTool.from_function(func=get_sector_context, name="get_sector_context",
                                     description="Read-only sector/industry classification for an NSE symbol."),
        StructuredTool.from_function(func=get_company_profile, name="get_company_profile",
                                     description="OPT-IN read-only rich profile (trends + transformations, no scores) for an NSE symbol."),
        StructuredTool.from_function(func=search_company_disclosures, name="search_company_disclosures",
                                     description="Read-only discovery of a company's BSE concall transcripts / investor presentations (optional max_publication_date ISO cutoff for point-in-time safety)."),
        StructuredTool.from_function(func=get_concall_transcripts, name="get_concall_transcripts",
                                     description="Read-only list of a company's BSE concall/earnings-call transcript documents (optional max_publication_date cutoff)."),
        StructuredTool.from_function(func=get_investor_presentations, name="get_investor_presentations",
                                     description="Read-only list of a company's BSE investor-presentation documents (optional max_publication_date cutoff)."),
        StructuredTool.from_function(func=search_disclosure_text, name="search_disclosure_text",
                                     description="Read-only full-text search over a company's disclosures; returns ranked excerpts with document_id + page provenance (optional max_publication_date cutoff)."),
        StructuredTool.from_function(func=read_disclosure, name="read_disclosure",
                                     description="Read-only page text of a cached disclosure by document_id (inclusive page_start..page_end)."),
        StructuredTool.from_function(func=get_disclosure_evidence, name="get_disclosure_evidence",
                                     description="Grounded, page-cited TS evidence extracted from a company's latest concall transcript / investor presentation on or before an optional max_publication_date cutoff."),
    ]
