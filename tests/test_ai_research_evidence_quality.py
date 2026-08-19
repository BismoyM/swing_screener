# tests/test_ai_research_evidence_quality.py
#
# Regression suite for the AI Research Agent evidence-quality fix.
#
# The LangGraph research agent used to answer the 5 Transformation-Story (TS)
# questions YES from generic financial metrics (revenue / EBITDA / margin growth)
# or generic capex, producing fabricated 100/100 scores (e.g. THYROCARE all YES).
# research_evidence_validator.py deterministically checks QUESTION -> EVIDENCE fit
# and DOWNGRADES unsupported YES/NO to UNKNOWN. These tests lock that behaviour in.
#
# The 17 cases map 1:1 to the master-prompt TEST CASES section.

import json
import os

import pytest

import research_evidence_validator as V

# TS question ids (must match multibagger_research_agent.TS_QUESTIONS).
TS1 = "new_growth_engine"
TS2 = "expansion"
TS3 = "structurally_larger_opportunity"
TS4 = "durable_vs_cyclical"
TS5 = "path_to_larger_earnings"

DISCLOSURE = "BSE: Concall Transcript (2026-05-14) p.8-11"
YFIN = "fetch.get_fundamentals (yfinance)"


def _validate(qid, answer, evidence, source=""):
    return V.validate_answer(qid, answer, evidence, source)


# ── 1. Revenue growth alone cannot produce TS1 YES ────────────────────────────
def test_1_revenue_growth_not_new_growth_engine():
    r = _validate(TS1, "YES", "Revenue growth (TTM): 24.3%", YFIN)
    assert r["answer"] == "UNKNOWN"
    assert r["evidence_quality"] in (V.WEAK, V.INSUFFICIENT)


# ── 2. EBITDA growth alone cannot produce TS4 YES ─────────────────────────────
def test_2_ebitda_growth_not_durable():
    r = _validate(TS4, "YES", "EBITDA margin was 32.2%, with EBITDA growing 34% year-on-year.", DISCLOSURE)
    assert r["answer"] == "UNKNOWN"
    assert r["evidence_quality"] == V.WEAK


# ── 3. EBITDA growth alone cannot produce TS5 YES ─────────────────────────────
def test_3_ebitda_growth_not_path_to_earnings():
    r = _validate(TS5, "YES", "EBITDA margin was 32.2%, with EBITDA growing 34% year-on-year.", DISCLOSURE)
    assert r["answer"] == "UNKNOWN"
    assert r["evidence_quality"] == V.WEAK


# ── 4. Capex alone cannot produce TS2 YES ─────────────────────────────────────
def test_4_generic_capex_not_expansion():
    r = _validate(TS2, "YES", "Total capitalization during the year is around INR35 crores.", DISCLOSURE)
    assert r["answer"] == "UNKNOWN"
    assert r["evidence_quality"] == V.WEAK


def test_4b_figurative_capacity_not_expansion():
    # "balance sheet ... capacity to build a position" is figurative, not production capacity.
    r = _validate(TS2, "YES",
                  "our balance sheet gives us the capacity to build a meaningful position in each area.",
                  DISCLOSURE)
    assert r["answer"] == "UNKNOWN"


# ── 5. Generic sector theme cannot produce TS3 YES ────────────────────────────
def test_5_generic_sector_not_structural_tam():
    r = _validate(TS3, "YES", "The company operates in the fast-growing specialty chemicals sector.",
                  "config.SECTOR_MAP")
    assert r["answer"] == "UNKNOWN"
    assert r["evidence_quality"] in (V.WEAK, V.INSUFFICIENT)


# ── 6. Direct management statement CAN produce TS1 YES ────────────────────────
def test_6_direct_statement_new_growth_engine():
    r = _validate(TS1, "YES",
                  "We are launching a new specialty genomics and allergy segment as a new growth engine.",
                  DISCLOSURE)
    assert r["answer"] == "YES"
    assert r["evidence_quality"] == V.DIRECT
    assert r["confidence"] == "high"


# ── 7. Explicit capacity expansion CAN produce TS2 YES ────────────────────────
def test_7_explicit_capacity_expansion():
    r = _validate(TS2, "YES",
                  "We are undertaking an expansion of capacity by 25% from 7 million units per annum to 9 million.",
                  DISCLOSURE)
    assert r["answer"] == "YES"
    assert r["evidence_quality"] == V.DIRECT


# ── 8. Structural TAM evidence CAN produce TS3 YES ────────────────────────────
def test_8_structural_tam():
    r = _validate(TS3, "YES",
                  "Import substitution as India localises API manufacturing structurally expands the addressable market.",
                  DISCLOSURE)
    assert r["answer"] == "YES"
    assert r["evidence_quality"] == V.DIRECT


# ── 9. Explicit durable-growth mechanism CAN produce TS4 YES ──────────────────
def test_9_durable_mechanism():
    r = _validate(TS4, "YES",
                  "About 70% of revenue is recurring annuity income under multi-year contracts, giving durable visibility.",
                  DISCLOSURE)
    assert r["answer"] == "YES"
    assert r["evidence_quality"] == V.DIRECT


# ── 10. Multi-year earnings pathway CAN produce TS5 YES ───────────────────────
def test_10_multi_year_pathway():
    r = _validate(TS5, "YES",
                  "Management guidance is to reach INR 2,000 crore revenue by FY28 as new capacity comes online.",
                  DISCLOSURE)
    assert r["answer"] == "YES"
    assert r["evidence_quality"] == V.DIRECT


def test_10b_past_tense_double_not_pathway():
    # "EBITDA more than doubled" is a HISTORICAL outcome, not a forward pathway.
    r = _validate(TS5, "YES", "Operating EBITDA more than doubled to INR1,082 crores.", DISCLOSURE)
    assert r["answer"] == "UNKNOWN"


# ── 11. Missing evidence → UNKNOWN ────────────────────────────────────────────
def test_11_missing_evidence_unknown():
    r = _validate(TS1, "YES", "", "")
    assert r["answer"] == "UNKNOWN"
    assert r["evidence_quality"] == V.INSUFFICIENT


def test_11b_self_negating_evidence_unknown():
    r = _validate(TS4, "YES", "No multi-year consistent trend or structural reason mentioned in the facts.", DISCLOSURE)
    assert r["answer"] == "UNKNOWN"
    assert r["evidence_quality"] == V.INSUFFICIENT


# ── 12. Same weak evidence cannot produce five YES answers ────────────────────
def test_12_same_weak_evidence_no_five_yes():
    weak = "Our EBITDA margin was 32.2%, with EBITDA growing 34% year-on-year."
    answers = [{"question_id": q, "answer": "YES", "evidence": weak, "source": DISCLOSURE}
               for q in (TS1, TS2, TS3, TS4, TS5)]
    out = V.revalidate_answers(answers)
    assert V.count_validated_yes(out) == 0
    assert all(a["answer"] == "UNKNOWN" for a in out)


# ── 13. ts_score cannot exceed 5 (validated) / 100 (V2 input) ─────────────────
def test_13_validated_yes_capped_at_five():
    strong = {
        TS1: "We are launching a new genomics segment.",
        TS2: "We commissioned a new plant adding production capacity.",
        TS3: "Import substitution structurally expands the addressable market.",
        TS4: "70% recurring annuity revenue under multi-year contracts.",
        TS5: "Guidance to reach INR 2000 cr by FY28 as new capacity comes online.",
    }
    answers = [{"question_id": q, "answer": "YES", "evidence": ev, "source": DISCLOSURE}
               for q, ev in strong.items()]
    prof = V.revalidate_profile_dict({"ts_answers": answers})
    assert prof["ts_validated_yes"] == 5
    assert prof["ts_validated_yes"] <= 5
    assert 0 <= prof["ts_score"] <= 100


def test_13b_thyrocare_not_hundred():
    path = os.path.join("data", "research_profiles", "THYROCARE.json")
    d = json.load(open(path, encoding="utf-8"))
    fixed = V.revalidate_profile_dict(d)
    assert fixed["ts_validated_yes"] <= 5
    assert fixed["ts_validated_yes"] < 5          # the fabricated 5/5 is gone
    assert fixed["ts_score"] < 100                # never 100/100 again


# ── 14. Evidence provenance is preserved ──────────────────────────────────────
def test_14_provenance_preserved():
    answers = [{"question_id": TS1, "answer": "YES",
                "evidence": "We are launching a new genomics segment.",
                "source": DISCLOSURE, "source_page": "8-11"}]
    out = V.revalidate_answers(answers)
    assert out[0]["source"] == DISCLOSURE
    assert out[0]["source_page"] == "8-11"


# ── 15. Publication date is preserved / extracted ─────────────────────────────
def test_15_publication_date_extracted():
    r = _validate(TS1, "YES", "We are launching a new genomics segment.", DISCLOSURE)
    assert r["publication_date"] == "2026-05-14"
    assert V.extract_publication_date("no date here") == ""


# ── 16. Current research cannot use future-dated disclosures ──────────────────
def test_16_no_future_dated_disclosures():
    import research_disclosures as RD
    cutoff = "2026-05-14"
    assert RD._within_cutoff("2026-05-01", cutoff) is True     # past — allowed
    assert RD._within_cutoff("2026-05-14", cutoff) is True     # same day — allowed
    assert RD._within_cutoff("2026-06-01", cutoff) is False    # future — excluded
    assert RD._within_cutoff(None, cutoff) is False            # unknown date — excluded (safe)


# ── 17. UI source coverage matches actual evidence usage ──────────────────────
def test_17_used_sources_match_validated_yes():
    answers = [
        {"question_id": TS1, "answer": "YES",
         "evidence": "We are launching a new genomics segment.", "source": DISCLOSURE},
        {"question_id": TS4, "answer": "YES",   # will be downgraded (cyclical EBITDA)
         "evidence": "EBITDA growing 34% year-on-year.", "source": "BSE: Concall (2026-07-27)"},
    ]
    out = V.revalidate_answers(answers)
    used = V.used_sources(out)
    assert DISCLOSURE in used
    assert "BSE: Concall (2026-07-27)" not in used   # downgraded YES is not cited
    summary = V.citation_summary(out)
    assert "first-party" in summary.lower() or DISCLOSURE in summary


def test_17b_citation_summary_no_overclaim_when_all_unknown():
    answers = [{"question_id": q, "answer": "UNKNOWN", "evidence": "", "source": ""}
               for q in (TS1, TS2, TS3, TS4, TS5)]
    out = V.revalidate_answers(answers)
    summary = V.citation_summary(out)
    assert "no transformation" in summary.lower()
    assert "every claim" not in summary.lower()      # the old overclaim must be gone


# ── downgrade-only invariant: validator NEVER upgrades a non-YES to YES ───────
@pytest.mark.parametrize("qid", [TS1, TS2, TS3, TS4, TS5])
def test_downgrade_only_never_creates_yes(qid):
    strong_ev = "We are launching a new plant with multi-year annuity contracts, guidance to double revenue by FY28, import substitution."
    for start in ("UNKNOWN", "NO"):
        r = _validate(qid, start, strong_ev, DISCLOSURE)
        assert r["answer"] != "YES"     # strong evidence can never manufacture a YES from a non-YES


# ── agent integration: _validate_answers actually applies the validator ───────
def test_agent_validate_answers_applies_evidence_validator():
    pytest.importorskip("langchain_core")
    pytest.importorskip("langgraph")
    A = pytest.importorskip("multibagger_research_agent")
    raw = A._LLMAnswerSet(answers=[
        A._LLMAnswer(question_id=TS1, answer="YES",
                     evidence="We are launching a new genomics segment.",
                     source=DISCLOSURE, confidence="high"),
        A._LLMAnswer(question_id=TS4, answer="YES",
                     evidence="EBITDA growing 34% year-on-year.",
                     source="BSE: Concall Transcript (2026-07-27) p.8-11", confidence="high"),
        A._LLMAnswer(question_id=TS5, answer="YES",
                     evidence="EBITDA growing 34% year-on-year.",
                     source="BSE: Concall Transcript (2026-07-27) p.8-11", confidence="high"),
    ])
    answers = A._validate_answers(raw, evidence_items=[])
    by = {a.question_id: a for a in answers}
    # TS1 kept (new segment launch, first-party) with quality + confidence set
    assert by[TS1].answer == "YES"
    assert by[TS1].evidence_quality == V.DIRECT
    assert by[TS1].confidence == "high"
    assert by[TS1].publication_date == "2026-05-14"
    # TS4 + TS5 downgraded (identical cyclical EBITDA evidence)
    assert by[TS4].answer == "UNKNOWN"
    assert by[TS5].answer == "UNKNOWN"
    assert by[TS4].reasoning and by[TS5].reasoning
    # only ONE validated YES survived — no fabricated 5/5
    assert sum(1 for a in answers if a.answer == "YES") == 1
