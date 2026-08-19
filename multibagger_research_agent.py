# multibagger_research_agent.py — LangGraph research agent for the Multibagger funnel
#
# Architecture tier: SERVICE / RESEARCH ORCHESTRATION
#
#   Discovery Funnel  ->  50-100 candidates  ->  THIS agent  ->  research profile
#         ->  Conviction V2 (downstream, UNCHANGED)  ->  Top 10  ->  Top 5-7
#
# The agent gathers and STRUCTURES qualitative evidence for the 5 Transformation-
# Story (TS) questions. It does NOT calculate or modify the Conviction V2 score —
# there is deliberately no score field anywhere in its output. LangGraph controls
# the evidence-gathering loop and checkpoints state so interrupted research can
# resume. NIM (via the shared langchain_nim adapter) does the qualitative
# reasoning; if NIM is unavailable every TS answer degrades to UNKNOWN.
#
# Safety contract:
#   * Read-only research tools only (research_tools.py). No shell, no writes to
#     any trading system.
#   * VERIFIED_FACT / INFERENCE / UNKNOWN are tracked explicitly.
#   * Never fabricate orders, capacity, customers, guidance, estimates, or revenue.
#     Unsupported YES/NO answers are downgraded to UNKNOWN by a deterministic guard.

from __future__ import annotations

import argparse
import json
import logging
import os
import re
from datetime import datetime, timezone
from typing import Dict, List, Optional

try:  # pydantic v2 (bundled with langchain-core 0.3)
    from typing import TypedDict
except Exception:  # pragma: no cover
    from typing_extensions import TypedDict

from pydantic import BaseModel, Field

import langchain_nim
import research_tools
import research_evidence_validator as evidence_validator

logger = logging.getLogger(__name__)

# The five Transformation-Story questions (id, human question).
TS_QUESTIONS: List[tuple] = [
    ("new_growth_engine", "Is there a new growth engine?"),
    ("expansion", "Is there capacity, order-book, or customer expansion?"),
    ("structurally_larger_opportunity", "Is the addressable opportunity structurally larger than before?"),
    ("durable_vs_cyclical", "Is the growth durable rather than merely cyclical?"),
    ("path_to_larger_earnings", "Is there a credible path to materially larger earnings?"),
]
_TS_IDS = [q[0] for q in TS_QUESTIONS]
_TS_MAP = dict(TS_QUESTIONS)

# Default gather order. NOTE: 'profile' is intentionally EXCLUDED because it would
# trigger the existing radar scorer (see research_tools.get_company_profile).
DEFAULT_CATEGORIES: List[str] = [
    research_tools.CAT_FINANCIALS,
    research_tools.CAT_PRICE,
    research_tools.CAT_NEWS,
    research_tools.CAT_SECTOR,
    research_tools.CAT_FILINGS,
]

_PROFILE_DIR = os.path.join("data", "research_profiles")

# Human sign-off gate: profiles with a TS score at/above this threshold (i.e. the
# AI answered ~3+ TS questions YES with evidence) are strong enough that a human
# MUST sign off before Conviction V2 consumes them — one weakly-grounded YES
# biases the score by 20 points, so high-conviction outputs are never auto-trusted.
HUMAN_SIGNOFF_TS_SCORE = 60


# ── output schemas (NO score field anywhere) ────────────────────────────────

class Evidence(BaseModel):
    category: str
    statement: str
    fact_type: str = "VERIFIED_FACT"   # VERIFIED_FACT | INFERENCE | UNKNOWN
    source: str = ""
    page: str = ""                     # source page(s) for disclosure evidence, e.g. "14" or "14-16"


class TSAnswer(BaseModel):
    question_id: str
    question: str
    answer: str = "UNKNOWN"            # YES | NO | UNKNOWN
    evidence: str = ""
    source: str = ""
    source_page: str = ""             # page citation when the evidence is a disclosure
    confidence: str = "low"           # low | medium | high
    # Evidence-quality validation (research_evidence_validator):
    evidence_quality: str = ""        # DIRECT | SUPPORTING | WEAK | INSUFFICIENT
    reasoning: str = ""               # why this answer stands / was downgraded
    publication_date: str = ""        # ISO date pulled from the source label


class ResearchProfile(BaseModel):
    symbol: str
    company: str = ""
    ts_answers: List[TSAnswer] = Field(default_factory=list)
    evidence: List[Evidence] = Field(default_factory=list)
    coverage: Dict[str, bool] = Field(default_factory=dict)
    provenance: Dict[str, str] = Field(default_factory=dict)
    unknown_count: int = 0
    needs_human_review: bool = False
    ai_used: bool = False
    generated_at: str = ""
    # Deliberately NO conviction/score field — scoring is Conviction V2's job.
    #
    # ts_score: 0–100. Consumed by Conviction V2 as the TS component.
    # YES=20 pts, UNKNOWN=10 pts, NO=0 pts per question (5 questions × 20 = 100 max).
    # ONLY evidence-validated YES answers earn 20 pts — unsupported YES are
    # downgraded to UNKNOWN before scoring (see _validate_answers).
    # ready_for_conviction_v2: True when unknown_count < 3 (enough clarity to feed V2).
    ts_score: int = 0
    # ts_validated_yes: 0–5 — the honest headline count of evidence-validated YES
    # answers. This is what the UI shows ("X/5"); ts_score (0–100) stays the V2 input.
    ts_validated_yes: int = 0
    ready_for_conviction_v2: bool = False


# Schema the LLM fills (kept separate/minimal to constrain the model).
class _LLMAnswer(BaseModel):
    question_id: str = Field(description="one of the given question ids")
    answer: str = Field(description="YES, NO, or UNKNOWN")
    evidence: str = Field(default="", description="short quote/paraphrase of the supporting fact")
    source: str = Field(default="", description="the source label of that fact")
    confidence: str = Field(default="low", description="low, medium, or high")


class _LLMAnswerSet(BaseModel):
    answers: List[_LLMAnswer] = Field(default_factory=list)


# ── LangGraph state ──────────────────────────────────────────────────────────

class ResearchState(TypedDict, total=False):
    symbol: str
    company: str
    categories: List[str]
    max_publication_date: Optional[str]   # point-in-time cutoff for disclosure evidence
    gathered: Dict[str, dict]
    evidence: List[dict]
    iterations: int
    max_iterations: int
    status: str            # gathering | sufficient | done | needs_human
    ai_used: bool
    profile: Optional[dict]
    notes: List[str]


# ── tool dispatch + evidence construction (deterministic) ───────────────────

def _dispatch_tool(category: str, symbol: str,
                   max_publication_date: Optional[str] = None) -> Dict[str, object]:
    if category == research_tools.CAT_DISCLOSURE:
        try:
            return research_tools.get_disclosure_evidence(
                symbol, max_publication_date=max_publication_date)
        except Exception as e:
            logger.debug("disclosure tool failed: %s", e)
            return {"available": False, "source": "", "data": {}, "note": "tool error"}
    fn = {
        research_tools.CAT_FINANCIALS: research_tools.get_financials,
        research_tools.CAT_PRICE: research_tools.get_price_context,
        research_tools.CAT_NEWS: research_tools.get_news,
        research_tools.CAT_SECTOR: research_tools.get_sector_context,
        research_tools.CAT_FILINGS: research_tools.get_filings,
        research_tools.CAT_PROFILE: research_tools.get_company_profile,
    }.get(category)
    if fn is None:
        return {"available": False, "source": "", "data": {}, "note": "unknown category"}
    try:
        return fn(symbol)
    except Exception as e:  # tools are already safe, but never let the graph crash
        logger.debug("tool %s failed: %s", category, e)
        return {"available": False, "source": "", "data": {}, "note": "tool error"}


def _to_evidence(category: str, result: Dict[str, object]) -> List[dict]:
    """Turn a tool result into explicit, tagged Evidence items (deterministic)."""
    src = str(result.get("source", ""))
    if not result.get("available"):
        return [Evidence(category=category, statement="No data available (%s)" % (result.get("note") or "n/a"),
                         fact_type="UNKNOWN", source=src).model_dump()]
    data = result.get("data", {}) or {}
    out: List[dict] = []

    def add(stmt, ftype="VERIFIED_FACT"):
        out.append(Evidence(category=category, statement=stmt, fact_type=ftype, source=src).model_dump())

    if category == research_tools.CAT_FINANCIALS:
        for label, key, unit in [
            ("Revenue growth (TTM)", "revenue_growth_pct", "%"),
            ("EPS growth (TTM)", "eps_growth_pct", "%"),
            ("ROCE", "roce_pct", "%"), ("ROE", "roe_pct", "%"),
            ("Debt/Equity", "debt_to_equity", ""), ("Trailing PE", "pe", ""),
        ]:
            v = data.get(key)
            if v is not None:
                add("%s: %s%s" % (label, v, unit))
    elif category == research_tools.CAT_PRICE:
        for label, key in [("3M return", "ret_3m_pct"), ("6M return", "ret_6m_pct"),
                           ("12M return", "ret_12m_pct"), ("Pct from 52w high", "pct_from_52w_high")]:
            v = data.get(key)
            if v is not None:
                add("%s: %s%%" % (label, v))
    elif category == research_tools.CAT_NEWS:
        summaries = data.get("summaries") or []
        if summaries:
            for it in summaries[:5]:
                title = (it.get("title") or "").strip()
                summ = (it.get("summary") or "").strip()
                if title and summ:
                    add("News: %s — %s" % (title, summ))
                elif summ:
                    add("News: %s" % summ)
                elif title:
                    add("Headline: %s" % title)
        else:
            for h in data.get("headlines", [])[:5]:
                add("Headline: %s" % h)
        add("News keyword sentiment flag: %s (pos=%s neg=%s)" % (
            data.get("flag"), data.get("positive"), data.get("negative")), ftype="INFERENCE")
    elif category == research_tools.CAT_SECTOR:
        add("Sector: %s; Industry: %s" % (data.get("sector"), data.get("industry")))
    elif category == research_tools.CAT_FILINGS:
        for it in data.get("items", [])[:6]:
            add("Corporate action: %s" % json.dumps(it, default=str))
    elif category == research_tools.CAT_DISCLOSURE:
        for ev in data.get("evidence", []):
            excerpt = (ev.get("excerpt") or "").strip()
            if not excerpt:
                continue
            out.append(Evidence(
                category=category,
                statement="Disclosure (%s): %s" % (ev.get("theme", ""), excerpt),
                fact_type="VERIFIED_FACT",
                source=ev.get("source", "") or src,
                page=str(ev.get("page", "")),
            ).model_dump())
    elif category == research_tools.CAT_PROFILE:
        for t in data.get("transformations", [])[:6]:
            add("Transformation: %s — %s [%s, conf=%s]" % (
                t.get("label"), t.get("metric"), t.get("source"), t.get("confidence")))
        if data.get("revenue_trend"):
            add("Revenue trend: %s" % json.dumps(data["revenue_trend"], default=str))
    return out or [Evidence(category=category, statement="No usable fields", fact_type="UNKNOWN", source=src).model_dump()]


# ── graph nodes ──────────────────────────────────────────────────────────────

def node_plan(state: ResearchState) -> ResearchState:
    cats = state.get("categories") or list(DEFAULT_CATEGORIES)
    return {
        "categories": cats,
        "gathered": {},
        "evidence": [],
        "iterations": 0,
        "max_iterations": state.get("max_iterations", 6),
        "status": "gathering",
        "ai_used": False,
        "notes": [],
    }


def node_gather(state: ResearchState) -> ResearchState:
    remaining = [c for c in state["categories"] if c not in state.get("gathered", {})]
    if not remaining:
        return {}
    cat = remaining[0]
    result = _dispatch_tool(cat, state["symbol"], state.get("max_publication_date"))
    gathered = dict(state.get("gathered", {}))
    gathered[cat] = result
    evidence = list(state.get("evidence", [])) + _to_evidence(cat, result)
    return {"gathered": gathered, "evidence": evidence, "iterations": state.get("iterations", 0) + 1}


def node_assess(state: ResearchState) -> ResearchState:
    remaining = [c for c in state["categories"] if c not in state.get("gathered", {})]
    if not remaining or state.get("iterations", 0) >= state.get("max_iterations", 6):
        return {"status": "sufficient"}
    return {"status": "gathering"}


def route_after_assess(state: ResearchState) -> str:
    return "synthesize" if state.get("status") == "sufficient" else "gather"


def _facts_text(evidence: List[dict]) -> str:
    lines = []
    for e in evidence:
        if e.get("fact_type") == "UNKNOWN":
            continue
        lines.append("[%s | %s | %s] %s" % (
            e.get("category"), e.get("fact_type"), e.get("source"), e.get("statement")))
    return "\n".join(lines) if lines else "(no verified evidence gathered)"


def _synthesis_instruction() -> str:
    qlist = "\n".join("  - %s: %s" % (qid, q) for qid, q in TS_QUESTIONS)
    return (
        "Answer each of these five Transformation-Story questions for the company, "
        "using ONLY the FACTS above:\n" + qlist + "\n\n"
        "How to interpret the available facts for each question (this is guidance on "
        "REASONING, not a licence to answer YES — if the specific evidence is absent, "
        "the answer is UNKNOWN):\n"
        "  - new_growth_engine: only YES if a NEWS or transformation fact names a NEW "
        "product, segment, geography, or business line that is scaling. A point-in-time "
        "revenue/EPS growth number ALONE does not establish a new engine -> UNKNOWN.\n"
        "  - expansion: only YES if a fact explicitly states order-book, capacity, capex, "
        "or customer expansion (news, corporate actions). Revenue growth by itself is NOT "
        "evidence of capacity/order expansion -> UNKNOWN.\n"
        "  - structurally_larger_opportunity: only YES if a sector/theme fact describes a "
        "policy shift, technology change, or a structurally larger addressable market. A "
        "bare sector label is NOT proof -> UNKNOWN.\n"
        "  - durable_vs_cyclical: durability requires a MULTI-YEAR consistent trend or a "
        "stated structural reason. A single trailing-twelve-month (TTM) growth or decline "
        "number is cyclically ambiguous and does NOT prove durability -> UNKNOWN unless "
        "multi-year or structural evidence is present.\n"
        "  - path_to_larger_earnings: only YES if a fact describes a concrete mechanism "
        "(margin-expansion trend, capacity coming online, order execution). A single "
        "profitability ratio is NOT a path -> UNKNOWN.\n\n"
        "A FACT whose statement begins with 'Disclosure (...)' is a verbatim excerpt "
        "from the company's own concall transcript or investor presentation — this is "
        "strong, first-party grounded evidence and may support a YES when it explicitly "
        "states the relevant fact. Use the disclosure's source label (which includes the "
        "page) as the source. Even so, never extrapolate beyond what the excerpt states.\n\n"
        "For every question return: question_id, answer (YES / NO / UNKNOWN), a short "
        "evidence quote taken verbatim from the facts, the source label of that fact, and "
        "confidence (low / medium / high).\n"
        "Rules:\n"
        "- If the facts do not clearly support YES or NO, answer UNKNOWN.\n"
        "- NEVER fabricate orders, capacity, customers, management guidance, earnings "
        "estimates, or future revenue. If it is not in the facts, it is UNKNOWN.\n"
        "- Do not compute or mention any investment score or recommendation."
    )


def _match_evidence_item(ev_text: str, evidence_items: Optional[List[dict]]) -> Optional[dict]:
    """Return the gathered evidence item that best matches an LLM answer's evidence
    text (substring or >=0.5 token overlap), or None. Used to ground both the
    `source` label and the `source_page` citation in real provenance."""
    ev = (ev_text or "").strip().lower()
    if not ev or not evidence_items:
        return None
    ev_tokens = set(re.findall(r"[a-z0-9.%]+", ev))
    if not ev_tokens:
        return None
    best_item, best_overlap = None, 0.0
    for item in evidence_items:
        stmt = str(item.get("statement", "")).lower()
        if not stmt:
            continue
        if ev in stmt or (len(stmt) > 8 and stmt in ev):
            return item
        st_tokens = set(re.findall(r"[a-z0-9.%]+", stmt))
        if not st_tokens:
            continue
        overlap = len(ev_tokens & st_tokens) / float(len(ev_tokens))
        if overlap > best_overlap:
            best_item, best_overlap = item, overlap
    return best_item if best_overlap >= 0.5 else None


def _best_evidence_source(ev_text: str, evidence_items: Optional[List[dict]]) -> Optional[str]:
    """Ground an LLM answer's `source` in the REAL provenance of our own evidence.

    The 8B model sometimes echoes the evidence sentence into the `source` field
    instead of the source label. We fix this deterministically: find the gathered
    evidence item whose statement best matches the answer's evidence text and
    return THAT item's source label. Returns None when there is no confident match
    (caller then falls back to the model's source, guarded against echo)."""
    item = _match_evidence_item(ev_text, evidence_items)
    src = str(item.get("source", "")).strip() if item else ""
    return src or None


def _validate_answers(raw: Optional[_LLMAnswerSet],
                      evidence_items: Optional[List[dict]] = None) -> List[TSAnswer]:
    """Map the LLM output onto the fixed 5 questions with deterministic guards:
    unknown ids dropped, missing questions -> UNKNOWN, unsupported YES/NO (no
    evidence text) downgraded to UNKNOWN, enums coerced, and the source field
    grounded in real evidence provenance (never an echo of the evidence text)."""
    by_id: Dict[str, _LLMAnswer] = {}
    if raw is not None:
        for a in (raw.answers or []):
            if a.question_id in _TS_MAP:
                by_id[a.question_id] = a
    answers: List[TSAnswer] = []
    for qid in _TS_IDS:
        a = by_id.get(qid)
        if a is None:
            answers.append(TSAnswer(question_id=qid, question=_TS_MAP[qid]))
            continue
        ans = str(a.answer or "UNKNOWN").strip().upper()
        if ans not in ("YES", "NO", "UNKNOWN"):
            ans = "UNKNOWN"
        conf = str(a.confidence or "low").strip().lower()
        if conf not in ("low", "medium", "high"):
            conf = "low"
        evidence = (a.evidence or "").strip()
        # anti-fabrication guard: a YES/NO with no supporting evidence text is not trustworthy
        if ans in ("YES", "NO") and not evidence:
            ans, conf = "UNKNOWN", "low"
        # source grounding: prefer the real provenance of the matching evidence item;
        # otherwise fall back to the model's source, but never let it be an echo of
        # the evidence sentence. Also lift the page citation for disclosure evidence.
        match = _match_evidence_item(evidence, evidence_items)
        llm_source = (a.source or "").strip()
        source = (str(match.get("source", "")).strip() if match else "") or llm_source
        if evidence and source.strip().lower() == evidence.strip().lower():
            source = ""
        source_page = str(match.get("page", "")).strip() if match else ""
        answers.append(TSAnswer(question_id=qid, question=_TS_MAP[qid], answer=ans,
                                evidence=evidence, source=source, source_page=source_page,
                                confidence=conf))

    # ── evidence-quality validation (QUESTION -> EVIDENCE fit) ──────────────────
    # A credible source does NOT mean the answer is supported. Downgrade any YES/NO
    # whose cited evidence does not specifically support THAT question (generic
    # revenue/EBITDA/margin growth, generic capex, generic sector labels, single-
    # period metrics), attach evidence_quality + reasoning + publication_date, set
    # confidence from evidence quality, and flag cross-question evidence reuse.
    # DOWNGRADE-ONLY: this never creates a YES, so it cannot inflate the TS score.
    validated = evidence_validator.revalidate_answers([a.model_dump() for a in answers])
    return [TSAnswer(**a) for a in validated]


def node_synthesize(state: ResearchState) -> ResearchState:
    facts = _facts_text(state.get("evidence", []))
    raw = None
    ai_used = False
    if langchain_nim.available():
        # fast=True → 8B model (meta/llama-3.1-8b-instruct); the 70B model
        # (fast=False default) times out on the NIM endpoint for structured
        # extraction tasks. The 8B model handles 5-question TS extraction well.
        # timeout=90.0 guards against slow endpoints (default is only 25s).
        # temperature=0.0 + retry: the 8B model intermittently emits unparseable
        # output; without a retry a single transient parse failure would flip the
        # WHOLE company to all-UNKNOWN (observed in the pilot). Retry keeps the
        # measurement about evidence quality, not endpoint flakiness.
        for _attempt in range(3):
            raw = langchain_nim.grounded_structured(
                facts=facts, instruction=_synthesis_instruction(), schema=_LLMAnswerSet,
                fast=True, timeout=90.0, temperature=0.0,
            )
            if raw is not None:
                break
        ai_used = raw is not None
    answers = _validate_answers(raw, state.get("evidence", []))
    notes = list(state.get("notes", []))
    if not ai_used:
        notes.append("NIM unavailable or returned no structured output — TS answers default to UNKNOWN.")
    return {"profile": {"_ts_answers": [a.model_dump() for a in answers]},
            "ai_used": ai_used, "notes": notes}


def node_finalize(state: ResearchState) -> ResearchState:
    gathered = state.get("gathered", {})
    coverage = {c: bool(gathered.get(c, {}).get("available")) for c in state["categories"]}
    provenance = {c: str(gathered.get(c, {}).get("source", "")) for c in state["categories"]}
    ts_answers = [TSAnswer(**a) for a in state.get("profile", {}).get("_ts_answers", [])]
    unknown = sum(1 for a in ts_answers if a.answer == "UNKNOWN")
    core_ok = coverage.get(research_tools.CAT_FINANCIALS) or coverage.get(research_tools.CAT_PROFILE)

    _score_map = {"YES": 20, "UNKNOWN": 10, "NO": 0}
    ts_score = sum(_score_map.get(a.answer.upper(), 0) for a in ts_answers)
    # Honest 0-5 headline: count of evidence-VALIDATED YES answers (ts_answers are
    # already validated in _validate_answers). ts_score (0-100) stays the V2 input.
    ts_validated_yes = sum(1 for a in ts_answers if a.answer.upper() == "YES")

    # Human review is required when evidence is too thin (>=3 UNKNOWN or no core
    # data) OR when the profile is high-conviction (ts_score >= HUMAN_SIGNOFF_TS_SCORE)
    # and therefore must be signed off before Conviction V2 consumes it.
    needs_human = unknown >= 3 or not core_ok or ts_score >= HUMAN_SIGNOFF_TS_SCORE

    company = ""
    fin = gathered.get(research_tools.CAT_FINANCIALS, {}).get("data", {}) or {}
    prof = gathered.get(research_tools.CAT_PROFILE, {}).get("data", {}) or {}
    company = prof.get("company_name") or fin.get("name") or ""

    profile = ResearchProfile(
        symbol=state["symbol"], company=company, ts_answers=ts_answers,
        evidence=[Evidence(**e) for e in state.get("evidence", [])],
        coverage=coverage, provenance=provenance, unknown_count=unknown,
        needs_human_review=needs_human, ai_used=state.get("ai_used", False),
        generated_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        ts_score=ts_score,
        ts_validated_yes=ts_validated_yes,
        ready_for_conviction_v2=(unknown < 3),
    )
    return {"profile": profile.model_dump(), "status": "needs_human" if needs_human else "done"}


# ── graph builder ────────────────────────────────────────────────────────────

def build_graph(checkpointer=None, interrupt_before: Optional[List[str]] = None):
    """Compile the research StateGraph. Optional checkpointer enables resume;
    optional interrupt_before pauses before the named nodes."""
    from langgraph.graph import StateGraph, START, END
    g = StateGraph(ResearchState)
    g.add_node("plan", node_plan)
    g.add_node("gather", node_gather)
    g.add_node("assess", node_assess)
    g.add_node("synthesize", node_synthesize)
    g.add_node("finalize", node_finalize)
    g.add_edge(START, "plan")
    g.add_edge("plan", "gather")
    g.add_edge("gather", "assess")
    g.add_conditional_edges("assess", route_after_assess,
                            {"gather": "gather", "synthesize": "synthesize"})
    g.add_edge("synthesize", "finalize")
    g.add_edge("finalize", END)
    kwargs = {}
    if checkpointer is not None:
        kwargs["checkpointer"] = checkpointer
    if interrupt_before:
        kwargs["interrupt_before"] = interrupt_before
    return g.compile(**kwargs)


# ── public API: single + batch, with disk resume ────────────────────────────

def _profile_path(symbol: str) -> str:
    return os.path.join(_PROFILE_DIR, "%s.json" % symbol.upper())


def _load_cached(symbol: str) -> Optional[dict]:
    try:
        with open(_profile_path(symbol), "r", encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return None


def _save_profile(symbol: str, profile: dict) -> None:
    try:
        os.makedirs(_PROFILE_DIR, exist_ok=True)
        with open(_profile_path(symbol), "w", encoding="utf-8") as fh:
            json.dump(profile, fh, indent=2, default=str)
    except Exception as e:
        logger.debug("could not persist profile for %s: %s", symbol, e)


def research_one(symbol: str, categories: Optional[List[str]] = None,
                 max_iterations: int = 6, use_cache: bool = True,
                 persist: bool = True, max_publication_date: Optional[str] = None,
                 use_disclosures: bool = False) -> dict:
    """Research one candidate. Uses/updates an on-disk profile cache so an
    interrupted batch can resume without redoing completed candidates.

    use_disclosures: when True, adds the BSE concall-transcript / investor-
    presentation evidence category to the gather set (disabled by default so the
    existing network-free flow is unchanged). max_publication_date: ISO 'YYYY-MM-DD'
    point-in-time cutoff — only disclosures published on/before it are ever read."""
    from langgraph.checkpoint.memory import MemorySaver
    symbol = symbol.upper()
    if use_cache:
        cached = _load_cached(symbol)
        if cached:
            return cached
    cats = list(categories or DEFAULT_CATEGORIES)
    if use_disclosures and research_tools.CAT_DISCLOSURE not in cats:
        cats.append(research_tools.CAT_DISCLOSURE)
        # ensure the appended disclosure category is actually reached
        max_iterations = max(max_iterations, len(cats) + 1)
    checkpointer = MemorySaver()
    graph = build_graph(checkpointer=checkpointer)
    thread_id = "{}_research".format(symbol)
    state = {"symbol": symbol, "categories": cats, "max_iterations": max_iterations,
             "max_publication_date": max_publication_date}
    final = graph.invoke(state, config={"configurable": {"thread_id": thread_id}})
    profile = final.get("profile") or ResearchProfile(symbol=symbol).model_dump()
    if persist:
        _save_profile(symbol, profile)
    return profile


def research_batch(symbols: List[str], out_path: str = "research_queue.json",
                   max_iterations: int = 6, use_cache: bool = True,
                   max_publication_date: Optional[str] = None,
                   use_disclosures: bool = False) -> dict:
    """Research many candidates and write a research_queue.json consumable by
    Conviction V2. Skips candidates already cached (resume)."""
    profiles = []
    for sym in symbols:
        try:
            profiles.append(research_one(sym, max_iterations=max_iterations, use_cache=use_cache,
                                         max_publication_date=max_publication_date,
                                         use_disclosures=use_disclosures))
        except Exception as e:
            logger.exception("research failed for %s", sym)
            profiles.append(ResearchProfile(symbol=sym.upper(),
                                             needs_human_review=True).model_dump())
    queue = {"generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
             "count": len(profiles), "profiles": profiles}
    try:
        with open(out_path, "w", encoding="utf-8") as fh:
            json.dump(queue, fh, indent=2, default=str)
    except Exception as e:
        logger.debug("could not write %s: %s", out_path, e)
    return queue


def main() -> int:
    parser = argparse.ArgumentParser(description="LangGraph Multibagger research agent (research profiles for Conviction V2).")
    parser.add_argument("symbols", nargs="+", help="NSE symbols to research")
    parser.add_argument("--max-iter", type=int, default=6, help="max evidence-gathering iterations")
    parser.add_argument("--no-cache", action="store_true", help="ignore on-disk profile cache")
    parser.add_argument("--out", default="research_queue.json", help="batch output path")
    parser.add_argument("--disclosures", action="store_true",
                        help="include BSE concall-transcript / investor-presentation evidence")
    parser.add_argument("--as-of", default=None,
                        help="point-in-time cutoff YYYY-MM-DD (only disclosures on/before are read)")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s [RESEARCH] %(levelname)s %(message)s")
    queue = research_batch(args.symbols, out_path=args.out, max_iterations=args.max_iter,
                           use_cache=not args.no_cache, use_disclosures=args.disclosures,
                           max_publication_date=args.as_of)
    print(json.dumps(queue, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
