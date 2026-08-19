"""research_evidence_validator.py — deterministic question -> evidence FIT validator.

Architecture tier: RESEARCH ONLY. Pure stdlib (no pydantic/langchain/network).
No imports from paper_engine, broker, decision_engine, or any trading module.

WHY THIS EXISTS
---------------
The LangGraph research agent (multibagger_research_agent.py) asks an 8B NIM model
five Transformation-Story (TS) questions and parses YES/NO/UNKNOWN answers. The
model routinely answered YES using a *generic financial outcome* (revenue / EBITDA
/ PAT / margin growth) or *generic capex* as if it were structural proof — e.g.
THYROCARE returned all five YES (ts_score 100/100) with TS4 and TS5 citing the
IDENTICAL sentence "EBITDA growing 34% year-on-year".

A credible source does NOT automatically mean the answer is supported. The agent
must reason about QUESTION -> EVIDENCE fit. This module does that deterministically:

  * classify each answer's cited evidence into DIRECT / SUPPORTING / WEAK / INSUFFICIENT
    using per-question structural keyword sets + first-party (disclosure) source signal,
  * DOWNGRADE-ONLY: a YES/NO that lacks question-specific evidence becomes UNKNOWN.
    This never *creates* a YES, so it cannot be used to inflate scores.
  * set confidence from EVIDENCE QUALITY (not model certainty),
  * attach a human-readable `reasoning`,
  * extract `publication_date` from the source label,
  * flag evidence REUSE across questions.

Prefer UNKNOWN over weak inference. A truthful 2/5 beats a fabricated 5/5.
"""

from __future__ import annotations

import re
from typing import Dict, List, Optional

# ── evidence-quality tiers ────────────────────────────────────────────────────
DIRECT = "DIRECT"              # question-specific signal, first-party (disclosure/filing) source
SUPPORTING = "SUPPORTING"      # question-specific signal, secondary source
WEAK = "WEAK"                  # generic financial outcome / generic capex — not structural proof
INSUFFICIENT = "INSUFFICIENT"  # empty or nothing relevant to this question

# Answer-worthy qualities: only these keep a YES.
_ANSWER_WORTHY = (DIRECT, SUPPORTING)

# ── first-party source markers (a claim's provenance being first-party matters) ──
_DISCLOSURE_MARKERS = (
    "concall", "transcript", "investor presentation", "earnings call",
    "annual report", "disclosure", "bse", "nse", "filing", "regulation 30",
    "exchange filing", "press release", "shareholder letter", "integrated report",
)

# ── generic financial OUTCOMES: results, never structural proof for any TS ──────
_FINANCIAL_OUTCOME = (
    "revenue growth", "revenue grew", "revenue increased", "revenue rose",
    "revenue doubled", "sales grew", "sales growth", "sales increased", "topline",
    "top line", "eps growth", "eps grew", "earnings per share", "ebitda grow",
    "ebitda grew", "ebitda margin", "ebitda increased", "ebitda of", "ebitda was",
    "ebitda more than doubled", "ebitda doubled", "pat grew", "pat growth",
    "pat increased", "net profit", "profit after tax", "profit grew", "profit growth",
    "profit increased", "profit doubled", "margin expansion", "margin improve",
    "margins improved", "margin improved", "roce", "roe", "return on capital",
    "return on equity", "bottom line", "bottomline", "profitability", "doubled to",
    "tripled to", "more than doubled", "year-on-year", "year on year", "yoy",
    "q-o-q", "qoq",
)

# ── generic capex tokens (insufficient ALONE for TS2 without a capacity/order link) ──
_GENERIC_CAPEX = (
    "capex", "capital expenditure", "capitalization", "capitalisation",
    "capitalized", "capitalised", "invested inr", "investment of inr", "spent inr",
)

# ── per-question ACCEPT signals (structural evidence the question actually needs) ──
_ACCEPT: Dict[str, List[str]] = {
    # TS1 — Is there a NEW growth engine?
    "new_growth_engine": [
        "new product", "new products", "new segment", "new vertical", "new business",
        "new geography", "new geographies", "new market", "new category", "new offering",
        "new service", "new brand", "launch", "launching", "launched", "foray", "forayed",
        "entering into", "enter into", "entered into", "entering", "expanding into",
        "expand into", "diversif", "partnership", "joint venture", "acquisition",
        "acquired", "new distribution", "new channel", "specialty segment",
        "new customer segment", "adjacenc", "greenfield expansion", "new plant",
        "new division", "division scaling", "new subsidiary", "genomics", "allergy",
    ],
    # TS2 — Is there CAPACITY / ORDER-BOOK / CUSTOMER expansion?
    "expansion": [
        "capacity", "order book", "orderbook", "order inflow", "order intake",
        "order pipeline", "orders worth", "order of", "new plant", "new facility",
        "new lab", "commission", "commissioned", "greenfield", "brownfield",
        "debottleneck", "new customer", "customer addition", "added customers",
        "new client", "contracted", "expand capacity", "capacity expansion",
        "new line", "production capacity", "utilization", "utilisation", "tons per",
        "tonnes per", "mtpa", "installed capacity", "capacity addition", "scale up",
        "doubling capacity", "additional capacity",
    ],
    # TS3 — Is the addressable opportunity STRUCTURALLY LARGER than before?
    "structurally_larger_opportunity": [
        "import substitution", "penetration", "underpenetrat", "under-penetrat",
        "regulation", "regulatory", "policy change", "addressable market", "tam",
        "structural", "structurally", "new market", "market opening", "demand shift",
        "secular", "disease burden", "burden of", "burdens of", "china plus",
        "china+1", "china +1", "pli ", "incentive scheme", "formaliz", "import ban",
        "localization", "localisation", "make in india", "unmet need", "unmet demand",
        "large opportunity", "expanding market",
    ],
    # TS4 — Is the growth DURABLE rather than merely cyclical?
    "durable_vs_cyclical": [
        "recurring", "annuity", "multi-year", "multi year", "multiyear",
        "long-term contract", "long term contract", "long-term contracts",
        "diversified", "diversification", "sustained", "sustainable", "consistent",
        "visibility", "non-cyclical", "noncyclical", "non cyclical", "subscription",
        "repeat business", "repeat customer", "repeat orders", "contracted revenue",
        "predictable", "stable demand", "stickiness", "sticky", "retention",
        "durable competitive", "structural demand",
    ],
    # TS5 — Is there a credible PATH to MATERIALLY LARGER EARNINGS (2-3 yr)?
    # Forward-looking drivers only. Bare "double/triple" is deliberately EXCLUDED
    # because it collides with historical financial outcomes ("EBITDA doubled");
    # only forward doubling phrases are accepted below.
    "path_to_larger_earnings": [
        "guidance", "guided", "we expect", "expect to", "expecting", "target",
        "targeting", "outlook", "coming online", "come online", "ramp-up", "ramp up",
        "ramping", "order pipeline", "commission", "aim to", "plan to reach",
        "plan to grow", "will contribute", "expected to", "roadmap", "reach inr",
        "reach rs", "capacity addition", "new capacity", "will add", "over the next",
        "next two years", "next three years", "next 2-3 years", "will double",
        "to double", "aim to double", "plan to double", "expect to double",
        "double revenue", "double our", "double capacity", "double by", "double over",
    ],
}

# Literal (production/order) capacity co-markers — distinguish real capacity
# expansion from figurative "balance-sheet capacity to build a position".
_LITERAL_CAPACITY = (
    "add capacity", "add the capacity", "adding capacity", "installed capacity",
    "production capacity", "capacity addition", "manufacturing capacity", "mtpa",
    "tons", "tonnes", "new plant", "commission", "utiliz", "utilis",
    "expand capacity", "capacity expansion", "debottleneck", "greenfield",
    "brownfield", "new line", "new facility",
)

# TS5 also accepts forward-looking numeric horizons.
_TS5_REGEXES = (
    re.compile(r"next\s+\d+\s+year", re.I),
    re.compile(r"by\s+fy\s*\d{2}", re.I),
    re.compile(r"by\s+20\d{2}", re.I),
    re.compile(r"in\s+fy\s*2[0-9]", re.I),
)

# Per-question downgrade explanation (QUESTION -> EVIDENCE fit failed).
_DOWNGRADE_REASON: Dict[str, str] = {
    "new_growth_engine": (
        "Cited evidence describes a financial/generic outcome, not a specific new "
        "growth engine (new product/segment/geography/partnership); insufficient for YES."
    ),
    "expansion": (
        "Cited evidence is generic capex/financial detail, not explicit capacity, "
        "order-book, or customer expansion; insufficient for YES."
    ),
    "structurally_larger_opportunity": (
        "Cited evidence is a generic sector/financial description, not a structural "
        "TAM change (import substitution, penetration, regulation, structural demand); "
        "insufficient for YES."
    ),
    "durable_vs_cyclical": (
        "Cited evidence is a single-period financial metric, which does not establish "
        "durability versus cyclicality; insufficient for YES."
    ),
    "path_to_larger_earnings": (
        "Cited evidence is a historical financial metric, not a forward earnings "
        "pathway (guidance, capacity coming online, contracted ramp); insufficient for YES."
    ),
}

_PUB_DATE_RE = re.compile(r"(\d{4}-\d{2}-\d{2})")

# The model sometimes answers YES/NO while its OWN evidence sentence explicitly
# says nothing was found ("No specific ... mentioned in the facts."). Treat such
# self-negating placeholders as INSUFFICIENT regardless of stray keyword hits.
_NO_EVIDENCE_MARKERS = (
    "no specific", "not mentioned", "no evidence", "none mentioned", "no mention",
    "not disclosed", "no explicit", "no clear", "cannot be determined",
    "no data available", "no information", "no such", "not available in the facts",
    "no relevant",
)
_NO_MENTION_RE = re.compile(r"\bno\b[^.]*\bmention", re.I)


def _is_no_evidence(text: str) -> bool:
    return _matches_any(text, _NO_EVIDENCE_MARKERS) or bool(_NO_MENTION_RE.search(text))


def _accept_signal(question_id: str, text: str) -> bool:
    """Question-specific structural signal, with context vetoes that reject
    keyword collisions (figurative 'capacity to build a position', etc.)."""
    hits = [k for k in _ACCEPT.get(question_id, []) if k in text]
    if question_id == "path_to_larger_earnings":
        if any(rx.search(text) for rx in _TS5_REGEXES):
            hits.append("_horizon")
    # VETO: figurative balance-sheet "capacity to <verb>" is not production capacity.
    if question_id == "expansion" and hits == ["capacity"]:
        if "capacity to " in text and not _matches_any(text, _LITERAL_CAPACITY):
            hits = []
    return bool(hits)


# ── helpers ───────────────────────────────────────────────────────────────────

def _norm(text: Optional[str]) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip().lower()


def _matches_any(text: str, needles) -> bool:
    return any(n in text for n in needles)


def _is_first_party(evidence: str, source: str) -> bool:
    hay = evidence + " " + source
    return _matches_any(hay, _DISCLOSURE_MARKERS)


def _has_accept_signal(question_id: str, text: str) -> bool:
    return _accept_signal(question_id, text)


def extract_publication_date(source: Optional[str]) -> str:
    """Pull an ISO date (YYYY-MM-DD) out of a source label like
    'BSE: Concall Transcript (2026-05-14) p.11-14'. Returns '' when absent."""
    m = _PUB_DATE_RE.search(source or "")
    return m.group(1) if m else ""


# ── core classification ───────────────────────────────────────────────────────

def classify_evidence(question_id: str, evidence: str, source: str = "") -> str:
    """Classify how well the cited evidence FITS the specific question.

    Returns DIRECT / SUPPORTING / WEAK / INSUFFICIENT. Never raises."""
    ev = _norm(evidence)
    src = _norm(source)
    if not ev:
        return INSUFFICIENT
    # self-negating placeholder ("No specific ... mentioned") -> no real evidence
    if _is_no_evidence(ev):
        return INSUFFICIENT

    if _has_accept_signal(question_id, ev):
        return DIRECT if _is_first_party(ev, src) else SUPPORTING

    # No question-specific structural signal present.
    if _matches_any(ev, _FINANCIAL_OUTCOME):
        return WEAK  # a financial OUTCOME is not structural proof for any TS question
    if question_id == "expansion" and _matches_any(ev, _GENERIC_CAPEX):
        return WEAK  # generic capex without a capacity/order/customer link
    return INSUFFICIENT


def _confidence_for(quality: str) -> str:
    return {DIRECT: "high", SUPPORTING: "medium"}.get(quality, "low")


def validate_answer(question_id: str, answer: str, evidence: str = "",
                    source: str = "") -> Dict[str, str]:
    """Validate ONE answer. DOWNGRADE-ONLY: never turns a non-YES into YES.

    Returns a dict with the possibly-downgraded ``answer`` plus
    ``evidence_quality``, ``confidence``, ``reasoning`` and ``publication_date``."""
    ans = str(answer or "UNKNOWN").strip().upper()
    if ans not in ("YES", "NO", "UNKNOWN"):
        ans = "UNKNOWN"
    quality = classify_evidence(question_id, evidence, source)
    pub_date = extract_publication_date(source)
    first_party = _is_first_party(_norm(evidence), _norm(source))

    if ans == "YES":
        if quality in _ANSWER_WORTHY:
            reason = "YES supported by question-specific %s evidence%s." % (
                quality.lower(), " (first-party disclosure)" if first_party else "")
            return {"answer": "YES", "evidence_quality": quality,
                    "confidence": _confidence_for(quality), "reasoning": reason,
                    "publication_date": pub_date}
        # weak / insufficient -> demote to the safe UNKNOWN
        reason = _DOWNGRADE_REASON.get(
            question_id, "Cited evidence does not specifically support this question; insufficient for YES.")
        return {"answer": "UNKNOWN", "evidence_quality": quality, "confidence": "low",
                "reasoning": reason + " Downgraded YES -> UNKNOWN.",
                "publication_date": pub_date}

    if ans == "NO":
        # A NO is a CONSERVATIVE answer (it lowers ts_score), so it is never an
        # inflation risk — keep it, but annotate its evidence quality. (Empty-evidence
        # NO is already downgraded to UNKNOWN by the agent's upstream guard.)
        if quality in _ANSWER_WORTHY:
            reason = "NO backed by question-specific contradictory evidence."
        else:
            reason = "NO based on weak/negative evidence (conservative; not an inflation risk)."
        return {"answer": "NO", "evidence_quality": quality,
                "confidence": _confidence_for(quality), "reasoning": reason,
                "publication_date": pub_date}

    # already UNKNOWN
    return {"answer": "UNKNOWN", "evidence_quality": quality, "confidence": "low",
            "reasoning": "Insufficient evidence for a confident YES/NO -> UNKNOWN.",
            "publication_date": pub_date}


# ── answer-set level: validation + evidence-reuse detection ───────────────────

def _answer_source(a: Dict) -> str:
    return str(a.get("source", "") or "")


def _answer_page(a: Dict) -> str:
    return str(a.get("source_page", "") or a.get("page", "") or "")


def revalidate_answers(answers: List[Dict]) -> List[Dict]:
    """Validate a list of answer dicts (question_id, answer, evidence, source[,
    source_page/page, question]) and detect cross-question evidence reuse.

    Returns NEW dicts preserving provenance (source, source_page/page, question)
    with validated ``answer`` + ``evidence_quality`` + ``confidence`` +
    ``reasoning`` + ``publication_date``. Downgrade-only; never creates a YES."""
    out: List[Dict] = []
    for a in (answers or []):
        qid = str(a.get("question_id", "") or "")
        res = validate_answer(qid, a.get("answer", "UNKNOWN"),
                              a.get("evidence", ""), _answer_source(a))
        merged = dict(a)
        merged.update({
            "answer": res["answer"],
            "evidence_quality": res["evidence_quality"],
            "confidence": res["confidence"],
            "reasoning": res["reasoning"],
            "publication_date": res["publication_date"] or a.get("publication_date", ""),
        })
        out.append(merged)

    # ── reuse detection: same evidence text cited YES for >= 2 questions ──
    groups: Dict[str, List[int]] = {}
    for i, a in enumerate(out):
        if a.get("answer") == "YES":
            ev = _norm(a.get("evidence"))
            if ev:
                groups.setdefault(ev, []).append(i)
    for ev, idxs in groups.items():
        if len(idxs) >= 2:
            qs = ", ".join(out[i].get("question_id", "?") for i in idxs)
            for i in idxs:
                out[i]["reasoning"] = (out[i].get("reasoning", "").rstrip(".")
                                       + ". Note: identical evidence is reused across "
                                       + "multiple TS questions (%s); each YES must carry "
                                       % qs + "question-specific support.")
    return out


def count_validated_yes(answers: List[Dict]) -> int:
    """0-5 count of VALIDATED YES answers — the honest headline for the UI."""
    return sum(1 for a in (answers or []) if str(a.get("answer", "")).upper() == "YES")


def used_sources(answers: List[Dict]) -> List[str]:
    """Distinct source labels that actually back a VALIDATED YES answer.

    The UI must only claim "cited to <source>" for sources genuinely used by a
    surviving YES — not merely available in coverage."""
    seen: List[str] = []
    for a in (answers or []):
        if str(a.get("answer", "")).upper() == "YES":
            src = _answer_source(a).strip()
            if src and src not in seen:
                seen.append(src)
    return seen


def citation_summary(answers: List[Dict]) -> str:
    """Honest one-line description of what the validated YES answers are cited to.

    Distinguishes: (a) no YES survived, (b) YES cited to first-party disclosures,
    (c) YES cited only to secondary sources. Never overclaims 'every claim is
    cited to filing sources' when no filing evidence was used."""
    srcs = used_sources(answers)
    if not srcs:
        return "No Transformation-Story claim met the evidence bar; all answers are UNKNOWN/NO."
    first_party = [s for s in srcs if _is_first_party("", _norm(s))]
    if first_party:
        return ("Validated YES answers are cited to first-party disclosures: "
                + "; ".join(first_party[:4]) + ".")
    return "Validated YES answers are cited to: " + "; ".join(srcs[:4]) + "."


# ── profile-level re-validation (offline correction of stored profiles) ───────

_SCORE_MAP = {"YES": 20, "UNKNOWN": 10, "NO": 0}


def revalidate_profile_dict(profile: Dict) -> Dict:
    """Return a corrected COPY of a stored research-profile dict.

    Re-validates ``ts_answers`` (downgrade-only), recomputes ``ts_score`` (0-100,
    same YES=20/UNKNOWN=10/NO=0 formula so Conviction V2 is unaffected but now
    fed VALIDATED answers), sets ``ts_validated_yes`` (0-5), refreshes
    ``unknown_count`` and keeps ``ready_for_conviction_v2 = unknown_count < 3``.
    Does NOT touch any non-research fields."""
    out = dict(profile)
    validated = revalidate_answers(profile.get("ts_answers", []) or [])
    out["ts_answers"] = validated
    unknown = sum(1 for a in validated if str(a.get("answer", "")).upper() == "UNKNOWN")
    ts_score = sum(_SCORE_MAP.get(str(a.get("answer", "")).upper(), 0) for a in validated)
    out["unknown_count"] = unknown
    out["ts_score"] = max(0, min(100, ts_score))
    out["ts_validated_yes"] = count_validated_yes(validated)
    out["ready_for_conviction_v2"] = unknown < 3
    return out
