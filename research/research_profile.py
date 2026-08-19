# research/research_profile.py — public schema contract for ResearchProfile consumers.
#
# Architecture tier: RESEARCH ONLY.
# No imports from paper_engine, broker, paper_scheduler, or any trading module.
#
# This module exposes the canonical field names that external consumers (e.g.
# Conviction V2) should use when reading research_profile.json files written by
# multibagger_research_agent.py.
#
# Key field for Conviction V2:
#   profile["ts_score"]              — int 0-100  (YES=20, UNKNOWN=10, NO=0 per question)
#   profile["ready_for_conviction_v2"] — bool  (True when unknown_count < 3)
#   profile["ts_answers"]            — list of TSAnswer dicts
#
# Scoring formula (immutable here — only Conviction V2 applies the weight):
#   ts_score = sum(20 if a == "YES" else 10 if a == "UNKNOWN" else 0
#                  for a in [item["answer"] for item in profile["ts_answers"]])

from __future__ import annotations

from typing import Dict, List, Literal, Optional

from pydantic import BaseModel, Field

# ── Five Transformation-Story (TS) questions ──────────────────────────────────
# These are the question IDs used in multibagger_research_agent.TS_QUESTIONS.
TS_QUESTION_IDS = [
    "new_growth_engine",
    "expansion",
    "structurally_larger_opportunity",
    "durable_vs_cyclical",
    "path_to_larger_earnings",
]

# ── Per-question result schema ────────────────────────────────────────────────
class TSAnswer(BaseModel):
    """One evaluated TS checklist question. Matches the agent's output format."""

    question_id: str
    question: str
    answer: str = "UNKNOWN"           # "YES" | "NO" | "UNKNOWN"
    evidence: str = ""                # direct quote/paraphrase of supporting fact
    source: str = ""                  # fact source label
    page: str = ""                    # source page(s) for disclosure evidence, e.g. "14" or "14-16"
    source_page: str = ""             # agent's page-citation field (kept for round-trip)
    confidence: str = "low"           # "low" | "medium" | "high" — reflects EVIDENCE quality
    evidence_quality: str = ""        # "DIRECT" | "SUPPORTING" | "WEAK" | "INSUFFICIENT"
    reasoning: str = ""               # why this answer stands / was downgraded to UNKNOWN
    publication_date: str = ""        # ISO date of the cited source (point-in-time provenance)


# ── Full research profile schema ──────────────────────────────────────────────
class ResearchProfile(BaseModel):
    """Schema for research_profile.json files written by multibagger_research_agent.

    The only field Conviction V2 should READ is ``ts_score``.
    Everything else is provenance / audit trail.
    """

    symbol: str
    company: str = ""

    # TS checklist (5 questions, each YES/NO/UNKNOWN)
    ts_answers: List[TSAnswer] = Field(default_factory=list)

    # KEY FIELD for Conviction V2 consumption:
    # YES=20, UNKNOWN=10, NO=0 per question; 5 questions → 0-100 range.
    # This is the TS component of the Conviction V2 formula. Only evidence-VALIDATED
    # YES answers earn 20 pts (unsupported YES are downgraded to UNKNOWN upstream).
    ts_score: int = Field(default=0, ge=0, le=100)

    # Honest 0-5 headline: count of evidence-validated YES answers. The AI Research
    # Center displays this ("X/5"); ts_score (0-100) remains the V2 input. A truthful
    # 2/5 is better than a fabricated 5/5.
    ts_validated_yes: int = Field(default=0, ge=0, le=5)

    # Handoff gate: True when unknown_count < 3 (enough clarity for Conviction V2)
    ready_for_conviction_v2: bool = False

    # Evidence + provenance
    evidence: List[Dict] = Field(default_factory=list)
    coverage: Dict[str, bool] = Field(default_factory=dict)
    provenance: Dict[str, str] = Field(default_factory=dict)

    # Metadata
    unknown_count: int = 0
    needs_human_review: bool = False
    ai_used: bool = False
    generated_at: str = ""

    @classmethod
    def compute_ts_score(cls, answers: List[TSAnswer]) -> int:
        """Deterministic: YES=20, UNKNOWN=10, NO=0. Sum of all answers (0-100)."""
        score_map = {"YES": 20, "UNKNOWN": 10, "NO": 0}
        return min(100, max(0, sum(
            score_map.get(a.answer.upper(), 0) for a in answers
        )))

    @classmethod
    def from_json_dict(cls, d: dict) -> "ResearchProfile":
        """Load from a research_profile.json dict (as written by the agent)."""
        answers_raw = d.get("ts_answers", []) or []
        answers = [TSAnswer(**a) if isinstance(a, dict) else a for a in answers_raw]
        return cls(
            symbol=d.get("symbol", ""),
            company=d.get("company", ""),
            ts_answers=answers,
            ts_score=d.get("ts_score", cls.compute_ts_score(answers)),
            ts_validated_yes=d.get("ts_validated_yes",
                                   sum(1 for a in answers if a.answer.upper() == "YES")),
            ready_for_conviction_v2=d.get("ready_for_conviction_v2", False),
            evidence=d.get("evidence", []),
            coverage=d.get("coverage", {}),
            provenance=d.get("provenance", {}),
            unknown_count=d.get("unknown_count", 0),
            needs_human_review=d.get("needs_human_review", False),
            ai_used=d.get("ai_used", False),
            generated_at=d.get("generated_at", ""),
        )
