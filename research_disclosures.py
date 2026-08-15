# research_disclosures.py — BSE concall-transcript / investor-presentation evidence
#
# Architecture tier: SERVICE (read-only evidence enrichment; NO trading logic)
#
#   Discovery Funnel -> candidates -> LangGraph research agent -> [THIS layer] ->
#   grounded TS evidence (concall transcripts / investor presentations) ->
#   ResearchProfile -> Conviction V2 (downstream, UNCHANGED)
#
# This module ONLY fetches, caches, extracts, chunks, and searches company
# disclosures published on BSE (plus a manual drop-folder escape hatch). It
# NEVER scores, and it NEVER invents facts: every returned excerpt carries a
# document_id + page number + publication_date + source URL so the LLM answer
# can be traced to a real page in a real filing.
#
# POINT-IN-TIME SAFETY: discover_disclosures(symbol, max_publication_date=...)
# filters OUT every document published after the cutoff, enforced HERE (in the
# tool), not merely in a prompt. Documents with an unknown publication date are
# excluded by default (the safe choice for historical evaluation).
#
# Source preference (per approved design):
#     BSE  ->  manual drop folder (data/disclosures/drop/<SYMBOL>/*.pdf)  ->  UNKNOWN
# Screener.in is deliberately NOT a primary transcript source.

from __future__ import annotations

import csv
import hashlib
import io
import json
import logging
import os
import re
from datetime import datetime, timezone, timedelta
from typing import Dict, List, Optional

logger = logging.getLogger(__name__)

# ── document types ───────────────────────────────────────────────────────────
CONCALL_TRANSCRIPT = "CONCALL_TRANSCRIPT"
INVESTOR_PRESENTATION = "INVESTOR_PRESENTATION"
ANALYST_QA = "ANALYST_QA"
OTHER_RELEVANT = "OTHER_RELEVANT_COMPANY_DISCLOSURE"

# Priority when several documents are available for the same company (higher first).
_TYPE_PRIORITY = {
    CONCALL_TRANSCRIPT: 3,
    INVESTOR_PRESENTATION: 2,
    ANALYST_QA: 1,
    OTHER_RELEVANT: 0,
}

# ── paths / cache ────────────────────────────────────────────────────────────
_DISCLOSURE_DIR = os.path.join("data", "disclosures")
_DROP_DIR = os.path.join(_DISCLOSURE_DIR, "drop")
_SCRIP_MAP_PATH = os.path.join(_DISCLOSURE_DIR, "_scrip_map.json")
_EQUITY_L = "EQUITY_L.csv"

# ── BSE endpoints / http ─────────────────────────────────────────────────────
_TIMEOUT = 20
_BSE_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://www.bseindia.com/",
    "Origin": "https://www.bseindia.com",
}
_BSE_SEARCH = "https://api.bseindia.com/BseIndiaAPI/api/PeerSmartSearch/w?Type=SS&text={q}"
_BSE_ANN = (
    "https://api.bseindia.com/BseIndiaAPI/api/AnnSubCategoryGetData/w?"
    "pageno=1&strCat=-1&strPrevDate={frm}&strScrip={code}&strSearch=P&strToDate={to}&strType=C"
)
_BSE_ATTACH = (
    "https://www.bseindia.com/xml-data/corpfiling/AttachLive/{name}",
    "https://www.bseindia.com/xml-data/corpfiling/AttachHis/{name}",
)

_LOOKBACK_DAYS = 900  # ~2.5 years of announcements

# Regex to classify a BSE announcement subject/subcategory into a document_type.
_RX_TRANSCRIPT = re.compile(r"transcript|earnings\s*call|con\.?\s*call|concall", re.I)
_RX_PRESENTATION = re.compile(r"investor\s*presentation|investor\s*deck|analyst\s*presentation", re.I)
_RX_ANALYST = re.compile(r"analyst|institutional\s*investor|investor\s*meet", re.I)
_RX_ANY = re.compile(
    r"transcript|earnings\s*call|con\.?\s*call|concall|investor\s*presentation|"
    r"investor\s*deck|analyst|institutional\s*investor|investor\s*meet|audio",
    re.I,
)

_session = None  # lazily-primed requests.Session


# ═══════════════════════════════════════════════════════════════════════════
# HTTP seams (mocked wholesale in unit tests — no network there)
# ═══════════════════════════════════════════════════════════════════════════
def _get_session():
    global _session
    if _session is not None:
        return _session
    import requests
    s = requests.Session()
    s.headers.update(_BSE_HEADERS)
    try:
        s.get("https://www.bseindia.com/", timeout=_TIMEOUT)  # prime cookies
    except Exception as e:  # pragma: no cover - network
        logger.debug("BSE cookie prime failed: %s", e)
    _session = s
    return s


def _http_text(url: str) -> Optional[str]:
    try:
        r = _get_session().get(url, timeout=_TIMEOUT)
        if r.status_code == 200:
            return r.text
    except Exception as e:  # pragma: no cover - network
        logger.debug("GET text failed %s: %s", url, e)
    return None


def _http_json(url: str) -> Optional[dict]:
    try:
        r = _get_session().get(url, timeout=_TIMEOUT)
        if r.status_code == 200:
            return r.json()
    except Exception as e:  # pragma: no cover - network
        logger.debug("GET json failed %s: %s", url, e)
    return None


def _http_pdf_bytes(url: str) -> Optional[bytes]:
    try:
        r = _get_session().get(url, timeout=max(_TIMEOUT, 30))
        ct = r.headers.get("content-type", "").lower()
        if r.status_code == 200 and (r.content[:4] == b"%PDF" or "pdf" in ct):
            return r.content
    except Exception as e:  # pragma: no cover - network
        logger.debug("GET pdf failed %s: %s", url, e)
    return None


# ═══════════════════════════════════════════════════════════════════════════
# NSE symbol -> ISIN -> BSE scrip code (cached)
# ═══════════════════════════════════════════════════════════════════════════
_isin_cache: Optional[Dict[str, str]] = None


def _isin_for_symbol(symbol: str) -> Optional[str]:
    global _isin_cache
    if _isin_cache is None:
        _isin_cache = {}
        try:
            with open(_EQUITY_L, newline="") as f:
                for row in csv.reader(f):
                    if len(row) >= 7 and row[0].strip() and row[0].strip().upper() != "SYMBOL":
                        _isin_cache[row[0].strip().upper()] = row[6].strip()
        except Exception as e:
            logger.debug("EQUITY_L.csv read failed: %s", e)
    return _isin_cache.get(symbol.upper())


def _load_scrip_map() -> Dict[str, str]:
    try:
        with open(_SCRIP_MAP_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _save_scrip_map(m: Dict[str, str]) -> None:
    try:
        os.makedirs(_DISCLOSURE_DIR, exist_ok=True)
        with open(_SCRIP_MAP_PATH, "w", encoding="utf-8") as f:
            json.dump(m, f, indent=2)
    except Exception as e:  # pragma: no cover
        logger.debug("scrip map save failed: %s", e)


def _resolve_scrip_via_search(query: str) -> Optional[str]:
    """Return a 6-digit BSE scrip code for an ISIN or symbol/name via BSE search."""
    html = _http_text(_BSE_SEARCH.format(q=query))
    if not html:
        return None
    m = re.findall(r"scripcode=(\d{6})", html) or re.findall(r"\b(5\d{5})\b", html)
    return m[0] if m else None


def resolve_bse_scrip(symbol: str, use_cache: bool = True) -> Optional[str]:
    """NSE symbol -> BSE scrip code. Bridges via ISIN (most reliable), then name.
    Result is cached on disk so we never re-resolve the same symbol."""
    symbol = symbol.upper()
    cache = _load_scrip_map() if use_cache else {}
    if use_cache and symbol in cache:
        return cache[symbol] or None
    code = None
    for q in [x for x in (_isin_for_symbol(symbol), symbol) if x]:
        code = _resolve_scrip_via_search(q)
        if code:
            break
    if use_cache:
        cache[symbol] = code or ""
        _save_scrip_map(cache)
    return code


# ═══════════════════════════════════════════════════════════════════════════
# classification + date parsing
# ═══════════════════════════════════════════════════════════════════════════
def classify_document(text: str) -> str:
    t = text or ""
    if _RX_TRANSCRIPT.search(t):
        return CONCALL_TRANSCRIPT
    if _RX_PRESENTATION.search(t):
        return INVESTOR_PRESENTATION
    if _RX_ANALYST.search(t):
        return ANALYST_QA
    return OTHER_RELEVANT


def _parse_bse_date(raw: str) -> Optional[str]:
    """BSE NEWS_DT looks like '2026-08-05T18:30:00' -> return 'YYYY-MM-DD'."""
    if not raw:
        return None
    s = str(raw).strip()
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", s)
    if m:
        return "%s-%s-%s" % m.groups()
    for fmt in ("%d %b %Y", "%d-%b-%Y", "%d/%m/%Y", "%Y%m%d"):
        try:
            return datetime.strptime(s[:11].strip(), fmt).strftime("%Y-%m-%d")
        except Exception:
            continue
    return None


def _within_cutoff(pub_date: Optional[str], max_publication_date: Optional[str]) -> bool:
    """POINT-IN-TIME gate. Unknown date -> excluded (safe). No cutoff -> allowed."""
    if not max_publication_date:
        return True
    if not pub_date:
        return False
    return pub_date <= str(max_publication_date)[:10]


# ═══════════════════════════════════════════════════════════════════════════
# SOURCE DISCOVERY
# ═══════════════════════════════════════════════════════════════════════════
def _mk_doc(symbol, company, title, doc_type, pub_date, source_url, source,
            document_id, content_hash="") -> dict:
    return {
        "symbol": symbol.upper(),
        "company": company or "",
        "title": (title or "").strip()[:180],
        "document_type": doc_type,
        "publication_date": pub_date or "",
        "source_url": source_url or "",
        "source": source,
        "document_id": document_id,
        "content_hash": content_hash or "",
    }


def _normalise_attachment(name: str) -> Optional[str]:
    """A BSE ATTACHMENTNAME is a bare filename (usually '<uuid>.pdf'). Accept a
    full URL too and pull the filename. Returns the bare attachment name."""
    if not name:
        return None
    name = str(name).strip()
    if "/" in name:
        name = name.rsplit("/", 1)[-1]
    return name or None


def _document_id_from_attachment(name: str) -> str:
    base = _normalise_attachment(name) or name
    return re.sub(r"\.pdf$", "", base, flags=re.I)


def _discover_bse(symbol: str, max_publication_date: Optional[str]) -> List[dict]:
    code = resolve_bse_scrip(symbol)
    if not code:
        return []
    to_dt = datetime.now().strftime("%Y%m%d")
    frm_dt = (datetime.now() - timedelta(days=_LOOKBACK_DAYS)).strftime("%Y%m%d")
    payload = _http_json(_BSE_ANN.format(frm=frm_dt, code=code, to=to_dt))
    if not payload:
        return []
    rows = payload.get("Table", []) if isinstance(payload, dict) else []
    seen_ids, docs = set(), []
    for a in rows:
        attach = a.get("ATTACHMENTNAME")
        if not attach:
            continue
        subject = "%s %s %s %s" % (a.get("NEWSSUB", ""), a.get("HEADLINE", ""),
                                   a.get("CATEGORYNAME", ""), a.get("SUBCATNAME", ""))
        if not _RX_ANY.search(subject):
            continue
        pub = _parse_bse_date(a.get("NEWS_DT", ""))
        if not _within_cutoff(pub, max_publication_date):
            continue
        doc_id = _document_id_from_attachment(attach)
        if doc_id in seen_ids:
            continue
        seen_ids.add(doc_id)
        # Prefer the explicit BSE sub-category for classification; fall back to text.
        doc_type = classify_document(a.get("SUBCATNAME", "") or subject)
        title = (a.get("NEWSSUB") or a.get("HEADLINE") or a.get("SUBCATNAME") or "").strip()
        docs.append(_mk_doc(
            symbol=symbol, company=a.get("SLONGNAME", ""), title=title,
            doc_type=doc_type, pub_date=pub,
            source_url=_BSE_ATTACH[0].format(name=_normalise_attachment(attach)),
            source="BSE", document_id=doc_id,
        ))
    return docs


def _discover_drop(symbol: str, max_publication_date: Optional[str]) -> List[dict]:
    """Escape hatch: manually-dropped PDFs at data/disclosures/drop/<SYMBOL>/*.pdf.
    publication_date is parsed from a leading 'YYYY-MM-DD' in the filename, else the
    file mtime."""
    folder = os.path.join(_DROP_DIR, symbol.upper())
    if not os.path.isdir(folder):
        return []
    out = []
    for fn in sorted(os.listdir(folder)):
        if not fn.lower().endswith(".pdf"):
            continue
        path = os.path.join(folder, fn)
        m = re.match(r"(\d{4}-\d{2}-\d{2})", fn)
        if m:
            pub = m.group(1)
        else:
            pub = datetime.fromtimestamp(os.path.getmtime(path)).strftime("%Y-%m-%d")
        if not _within_cutoff(pub, max_publication_date):
            continue
        doc_id = "drop-" + hashlib.sha1(fn.encode("utf-8")).hexdigest()[:12]
        out.append(_mk_doc(
            symbol=symbol, company="", title=fn, doc_type=classify_document(fn),
            pub_date=pub, source_url="file://" + os.path.abspath(path),
            source="MANUAL_DROP", document_id=doc_id,
        ))
    return out


def discover_disclosures(symbol: str, max_publication_date: Optional[str] = None,
                         doc_types: Optional[List[str]] = None) -> List[dict]:
    """Read-only source discovery. Returns document metadata (NEWEST first),
    de-duplicated by document_id, filtered by the point-in-time cutoff. BSE is
    preferred; the manual drop folder is a fallback."""
    symbol = symbol.upper()
    docs = _discover_bse(symbol, max_publication_date) + _discover_drop(symbol, max_publication_date)
    # de-dup across sources by document_id (BSE wins — appended first)
    uniq, seen = [], set()
    for d in docs:
        if d["document_id"] in seen:
            continue
        seen.add(d["document_id"])
        uniq.append(d)
    if doc_types:
        want = set(doc_types)
        uniq = [d for d in uniq if d["document_type"] in want]
    uniq.sort(key=lambda d: d.get("publication_date", ""), reverse=True)
    return uniq


def prioritise_documents(docs: List[dict]) -> List[dict]:
    """Order documents by (type priority, recency) so we read transcripts first."""
    return sorted(
        docs,
        key=lambda d: (_TYPE_PRIORITY.get(d.get("document_type"), 0), d.get("publication_date", "")),
        reverse=True,
    )


# ═══════════════════════════════════════════════════════════════════════════
# DOWNLOAD + CACHE
# ═══════════════════════════════════════════════════════════════════════════
def _symbol_dir(symbol: str) -> str:
    return os.path.join(_DISCLOSURE_DIR, symbol.upper())


def _index_path(symbol: str) -> str:
    return os.path.join(_symbol_dir(symbol), "index.json")


def _load_index(symbol: str) -> Dict[str, dict]:
    try:
        with open(_index_path(symbol), "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _save_index(symbol: str, index: Dict[str, dict]) -> None:
    try:
        os.makedirs(_symbol_dir(symbol), exist_ok=True)
        with open(_index_path(symbol), "w", encoding="utf-8") as f:
            json.dump(index, f, indent=2, default=str)
    except Exception as e:  # pragma: no cover
        logger.debug("index save failed for %s: %s", symbol, e)


def _pdf_cache_path(symbol: str, document_id: str) -> str:
    return os.path.join(_symbol_dir(symbol), "%s.pdf" % document_id)


def _read_drop_bytes(source_url: str) -> Optional[bytes]:
    if source_url.startswith("file://"):
        path = source_url[len("file://"):]
        try:
            with open(path, "rb") as f:
                return f.read()
        except Exception as e:  # pragma: no cover
            logger.debug("drop read failed %s: %s", path, e)
    return None


def download_disclosure(doc: dict, use_cache: bool = True) -> Optional[bytes]:
    """Download (or load cached) a document's PDF bytes. Deterministic cache key
    = symbol + document_id. Records provenance (source_url, publication_date,
    fetched_at, content_hash) in the per-symbol index. Never re-downloads a
    cached document."""
    symbol, doc_id = doc["symbol"], doc["document_id"]
    cache_path = _pdf_cache_path(symbol, doc_id)
    if use_cache and os.path.exists(cache_path):
        try:
            with open(cache_path, "rb") as f:
                return f.read()
        except Exception:  # pragma: no cover
            pass

    content = None
    if doc.get("source") == "MANUAL_DROP":
        content = _read_drop_bytes(doc.get("source_url", ""))
    else:
        attach = _normalise_attachment(doc.get("source_url", "")) or (doc_id + ".pdf")
        for base in _BSE_ATTACH:
            content = _http_pdf_bytes(base.format(name=attach))
            if content:
                break
    if not content:
        return None

    content_hash = hashlib.sha256(content).hexdigest()[:16]
    try:
        os.makedirs(_symbol_dir(symbol), exist_ok=True)
        with open(cache_path, "wb") as f:
            f.write(content)
    except Exception as e:  # pragma: no cover
        logger.debug("pdf cache write failed: %s", e)
    index = _load_index(symbol)
    index[doc_id] = {
        **{k: doc.get(k) for k in ("title", "document_type", "publication_date",
                                    "source_url", "source", "company")},
        "content_hash": content_hash,
        "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    _save_index(symbol, index)
    doc["content_hash"] = content_hash
    return content


# ═══════════════════════════════════════════════════════════════════════════
# PDF EXTRACTION (page provenance preserved)
# ═══════════════════════════════════════════════════════════════════════════
def _pages_cache_path(symbol: str, document_id: str) -> str:
    return os.path.join(_symbol_dir(symbol), "%s.pages.json" % document_id)


def extract_pages(doc: dict, content: Optional[bytes] = None,
                  use_cache: bool = True) -> List[dict]:
    """Extract text page-by-page with pypdf. Returns [{page_number, text}]. Page
    numbers are 1-based and preserved so evidence is always traceable. Malformed
    PDFs yield [] (never raise)."""
    symbol, doc_id = doc["symbol"], doc["document_id"]
    cache_path = _pages_cache_path(symbol, doc_id)
    if use_cache and os.path.exists(cache_path):
        try:
            with open(cache_path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:  # pragma: no cover
            pass
    if content is None:
        content = download_disclosure(doc, use_cache=use_cache)
    if not content:
        return []
    try:
        import pypdf
        reader = pypdf.PdfReader(io.BytesIO(content))
        pages = []
        for i, pg in enumerate(reader.pages):
            try:
                txt = pg.extract_text() or ""
            except Exception:
                txt = ""
            pages.append({"page_number": i + 1, "text": txt})
    except Exception as e:
        logger.debug("pypdf extract failed for %s: %s", doc_id, e)
        return []
    try:
        os.makedirs(_symbol_dir(symbol), exist_ok=True)
        with open(cache_path, "w", encoding="utf-8") as f:
            json.dump(pages, f)
    except Exception:  # pragma: no cover
        pass
    return pages


# ═══════════════════════════════════════════════════════════════════════════
# CHUNKING (≈2–3k tokens, provenance preserved)
# ═══════════════════════════════════════════════════════════════════════════
def _est_tokens(text: str) -> int:
    return max(1, len(text or "") // 4)  # ~4 chars/token heuristic


def chunk_pages(pages: List[dict], document_id: str = "", title: str = "",
                target_tokens: int = 2500, overlap_pages: int = 1) -> List[dict]:
    """Group consecutive pages into ~target_tokens chunks with a modest page
    overlap. Every chunk keeps document_id + page range so nothing loses
    provenance. A long transcript is never arbitrarily truncated."""
    pages = [p for p in (pages or []) if (p.get("text") or "").strip()]
    if not pages:
        return []
    chunks: List[dict] = []
    cur: List[dict] = []
    cur_tok = 0
    idx, n = 0, len(pages)
    while idx < n:
        pg = pages[idx]
        cur.append(pg)
        cur_tok += _est_tokens(pg.get("text", ""))
        idx += 1
        if cur_tok >= target_tokens or idx == n:
            nums = [p["page_number"] for p in cur]
            chunks.append({
                "document_id": document_id,
                "title": title,
                "page_start": nums[0],
                "page_end": nums[-1],
                "pages": nums,
                "text": "\n".join(p.get("text", "") for p in cur).strip(),
                "tokens": cur_tok,
            })
            if idx < n and overlap_pages > 0:
                cur = cur[-overlap_pages:]
                cur_tok = sum(_est_tokens(p.get("text", "")) for p in cur)
            else:
                cur, cur_tok = [], 0
    return chunks


# ═══════════════════════════════════════════════════════════════════════════
# SEARCH (grounded excerpt retrieval)
# ═══════════════════════════════════════════════════════════════════════════
def _tokenise(s: str) -> List[str]:
    return re.findall(r"[a-z0-9]+", (s or "").lower())


# Operator / Q&A / legal / CSR noise that dilutes a transcript. Excerpts and
# chunks dominated by these markers are down-weighted so retrieval surfaces
# substantive management commentary instead of call logistics.
_BOILERPLATE_MARKERS = (
    "ladies and gentlemen", "good morning", "good afternoon", "good evening",
    "good day", "welcome to", "thank you for joining", "thank you all",
    "thank you so much", "thank you very much", "on behalf of", "moderator",
    "the next question", "question is from", "question comes from", "next follow-up",
    "call is being recorded", "conference call", "earnings call", "webcast",
    "replay", "touch-tone", "press star", "star and then", "instructions will be given",
    "safe harbor", "safe harbour", "forward-looking", "forward looking",
    "over to you", "hand it over", "hand over", "i now hand", "best of luck",
    "all the best", "floor is open", "that concludes",
)


def _boiler_score(text: str) -> int:
    low = (text or "").lower()
    return sum(1 for m in _BOILERPLATE_MARKERS if m in low)


def _split_sentences(text: str) -> List[str]:
    """Robust, dependency-free sentence/line split for excerpt windowing."""
    parts = re.split(r"(?<=[\.\?\!])\s+|\n+", text or "")
    return [p.strip() for p in parts if p and p.strip()]


def _excerpt(text: str, terms: List[str], width: int = 520) -> str:
    """Return the best ~width window (1-3 consecutive sentences) for the query
    terms: maximise DISTINCT term coverage while avoiding operator/Q&A/legal
    boilerplate, so the snippet is substantive rather than call logistics."""
    text = text or ""
    if not text.strip():
        return ""
    low_terms = [t.lower() for t in terms]
    norm = re.sub(r"\s+", " ", text).strip()
    sents = _split_sentences(text)
    best = None  # (rank_tuple, window_text)
    for i in range(len(sents)):
        acc = ""
        for j in range(i, min(i + 3, len(sents))):
            acc = (acc + " " + sents[j]).strip() if acc else sents[j]
            low = acc.lower()
            distinct = sum(1 for t in low_terms if t in low)
            if distinct:
                # prefer: more distinct terms, then less boilerplate, then MORE
                # context (avoid trivially short fragments like "this opportunity.")
                rank = (distinct, -_boiler_score(acc), len(acc))
                if best is None or rank > best[0]:
                    best = (rank, acc)
            if len(acc) >= width:
                break
    if best is None:
        # no term-bearing sentence window: fall back to a window around first hit
        pos = min((p for p in (norm.lower().find(t) for t in low_terms) if p >= 0),
                  default=-1)
        if pos < 0:
            return norm[:width].strip()
        start = max(0, pos - width // 2)
        end = min(len(norm), start + width)
        return ("… " if start > 0 else "") + norm[start:end].strip() + (" …" if end < len(norm) else "")
    acc_norm = re.sub(r"\s+", " ", best[1]).strip()
    idx = norm.find(acc_norm)
    lead = "… " if idx > 0 else ""
    trail = " …" if (idx < 0 or idx + len(acc_norm) < len(norm)) else ""
    return lead + acc_norm + trail


def score_chunk(chunk_text: str, query_terms: List[str]) -> float:
    """Relevance score for a chunk. Rewards DISTINCT theme-term coverage and
    on-topic density (hits per 1k tokens, capped) so crisp management-commentary
    pages outrank long Q&A pages that merely repeat one keyword. 0.0 = no term."""
    low = (chunk_text or "").lower()
    hits = [low.count(t.lower()) for t in query_terms]
    distinct = sum(1 for h in hits if h > 0)
    if distinct == 0:
        return 0.0
    toks = max(1, len(low) // 4)
    density = sum(hits) / (toks / 1000.0)
    return round(3.0 * distinct + min(density, 6.0), 3)


def search_chunks(chunks: List[dict], query_terms: List[str], top: int = 3) -> List[dict]:
    """Rank chunks by keyword frequency; return top matches with a grounded
    excerpt + page provenance. Chunks with zero hits are dropped."""
    scored = []
    for c in chunks:
        s = score_chunk(c.get("text", ""), query_terms)
        if s > 0:
            scored.append((s, c))
    scored.sort(key=lambda x: x[0], reverse=True)
    out = []
    for s, c in scored[:top]:
        out.append({
            "document_id": c.get("document_id"),
            "title": c.get("title"),
            "page_start": c.get("page_start"),
            "page_end": c.get("page_end"),
            "score": s,
            "excerpt": _excerpt(c.get("text", ""), query_terms),
        })
    return out


# TS-question -> retrieval keywords (used to pull the most relevant evidence).
TS_THEME_QUERIES: Dict[str, List[str]] = {
    "new_growth_engine": ["new", "launch", "foray", "enter", "segment", "vertical",
                           "diversif", "greenfield", "new product", "new business"],
    "expansion": ["capacity", "capex", "order book", "order-book", "expansion", "plant",
                  "commission", "brownfield", "greenfield", "new customer", "utiliz"],
    "structurally_larger_opportunity": ["addressable", "opportunity", "tam", "pli",
                                        "policy", "import substitution", "localis",
                                        "localiz", "market size", "structural"],
    "durable_vs_cyclical": ["long-term", "long term", "structural", "multi-year",
                             "sustainable", "durable", "recurring", "annuity", "visibility"],
    "path_to_larger_earnings": ["margin", "operating leverage", "ebitda", "guidance",
                                 "target", "ramp", "execution", "revenue growth", "double"],
}


# ═══════════════════════════════════════════════════════════════════════════
# HIGH-LEVEL: evidence bundle for the research agent
# ═══════════════════════════════════════════════════════════════════════════
def get_disclosure_evidence(symbol: str, max_publication_date: Optional[str] = None,
                            max_docs: int = 2, per_theme: int = 2,
                            use_cache: bool = True) -> dict:
    """Discover -> download -> extract -> chunk the highest-priority documents,
    then return grounded, page-cited excerpts mapped to each TS theme.

    Return contract (fabrication-safe):
        {"available": bool, "source": str, "data": {...}, "note": str}
    `data.evidence[*]` each carry theme, excerpt, document_id, title, page,
    publication_date and source — so nothing is untraceable. POINT-IN-TIME safe:
    only documents published on/before max_publication_date are ever read."""
    symbol = symbol.upper()
    source = "BSE disclosures"
    docs = discover_disclosures(symbol, max_publication_date=max_publication_date)
    if not docs:
        return {"available": False, "source": source, "data": {},
                "note": "no concall/investor-presentation disclosures found within cutoff"}

    picks = prioritise_documents(docs)[:max_docs]
    all_chunks: List[dict] = []
    used_docs: List[dict] = []
    for d in picks:
        content = download_disclosure(d, use_cache=use_cache)
        if not content:
            continue
        pages = extract_pages(d, content, use_cache=use_cache)
        if not pages:
            continue
        title = "%s (%s)" % (d.get("document_type", "").replace("_", " ").title(),
                             d.get("publication_date", ""))
        chunks = chunk_pages(pages, document_id=d["document_id"], title=title)
        for c in chunks:
            c["_doc"] = d
        all_chunks.extend(chunks)
        used_docs.append(d)

    if not all_chunks:
        return {"available": False, "source": source, "data": {"discovered": len(docs)},
                "note": "documents found but no extractable text (scanned/malformed PDF)"}

    evidence: List[dict] = []
    seen: set = set()
    for theme, terms in TS_THEME_QUERIES.items():
        for m in search_chunks(all_chunks, terms, top=per_theme):
            page = m["page_start"] if m["page_start"] == m["page_end"] \
                else "%s-%s" % (m["page_start"], m["page_end"])
            dedupe_key = (m["document_id"], page, (m["excerpt"] or "")[:80])
            if dedupe_key in seen:
                continue
            seen.add(dedupe_key)
            doc = next((c["_doc"] for c in all_chunks
                        if c.get("document_id") == m["document_id"]), {})
            evidence.append({
                "theme": theme,
                "excerpt": m["excerpt"],
                "document_id": m["document_id"],
                "title": m["title"] or doc.get("title", ""),
                "document_type": doc.get("document_type", ""),
                "page": page,
                "publication_date": doc.get("publication_date", ""),
                "source": "%s: %s p.%s" % (doc.get("source", "BSE"), m["title"], page),
                "source_url": doc.get("source_url", ""),
            })

    data = {
        "documents": [{k: d.get(k) for k in (
            "title", "document_type", "publication_date", "source",
            "document_id", "source_url", "content_hash")} for d in used_docs],
        "evidence": evidence,
        "n_documents": len(used_docs),
        "n_chunks": len(all_chunks),
        "discovered": len(docs),
    }
    return {"available": True, "source": source, "data": data, "note": ""}


# ── named helpers used by the LangChain tool wrappers ───────────────────────
def get_concall_transcripts(symbol: str, max_publication_date: Optional[str] = None) -> List[dict]:
    return discover_disclosures(symbol, max_publication_date, doc_types=[CONCALL_TRANSCRIPT])


def get_investor_presentations(symbol: str, max_publication_date: Optional[str] = None) -> List[dict]:
    return discover_disclosures(symbol, max_publication_date, doc_types=[INVESTOR_PRESENTATION])


def search_disclosure_text(symbol: str, query: str, max_publication_date: Optional[str] = None,
                           max_docs: int = 3, top: int = 5, use_cache: bool = True) -> List[dict]:
    """Full-text search across a symbol's (PIT-filtered) disclosures. Returns
    ranked excerpts with document_id + page provenance."""
    docs = prioritise_documents(discover_disclosures(symbol, max_publication_date))[:max_docs]
    chunks: List[dict] = []
    for d in docs:
        pages = extract_pages(d, use_cache=use_cache)
        title = "%s (%s)" % (d.get("document_type", "").replace("_", " ").title(),
                             d.get("publication_date", ""))
        for c in chunk_pages(pages, document_id=d["document_id"], title=title):
            c["_doc"] = d
            chunks.append(c)
    return search_chunks(chunks, _tokenise(query) or [query], top=top)


def read_disclosure(document_id: str, page_range: Optional[tuple] = None,
                    symbol: Optional[str] = None) -> dict:
    """Return the text of specific pages of a cached document. page_range is an
    inclusive (start, end) 1-based tuple; None returns all pages."""
    symbols = [symbol.upper()] if symbol else []
    if not symbols and os.path.isdir(_DISCLOSURE_DIR):
        symbols = [d for d in os.listdir(_DISCLOSURE_DIR)
                   if os.path.isdir(os.path.join(_DISCLOSURE_DIR, d)) and not d.startswith("_")]
    for sym in symbols:
        path = _pages_cache_path(sym, document_id)
        if os.path.exists(path):
            try:
                with open(path, "r", encoding="utf-8") as f:
                    pages = json.load(f)
            except Exception:
                continue
            if page_range:
                lo, hi = page_range
                pages = [p for p in pages if lo <= p.get("page_number", 0) <= hi]
            return {"available": bool(pages), "document_id": document_id,
                    "pages": pages, "source": "BSE disclosures (%s)" % sym}
    return {"available": False, "document_id": document_id, "pages": [],
            "source": "BSE disclosures", "note": "document not cached"}
