# tests/test_research_agent.py — network-free tests for the LangGraph research agent.
#
# No test here touches the network. The NIM model is replaced by monkeypatching
# langchain_nim.grounded_structured / langchain_nim.available so the real LangGraph
# wiring (StateGraph + nodes + edges + conditional routing) is exercised
# deterministically.
#
# Tests also assert the layer's safety contract: no trading imports, no score
# computation, no broker access.

import json
import os
import sys
import types

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import langchain_nim
import multibagger_research_agent as mra
from multibagger_research_agent import (
    TSAnswer,
    ResearchProfile,
    ResearchState,
    _validate_answers,
    _LLMAnswerSet,
    _LLMAnswer,
    TS_QUESTIONS,
    _TS_IDS,
    _TS_MAP,
    node_plan,
    node_gather,
    node_assess,
    node_synthesize,
    node_finalize,
    route_after_assess,
    build_graph,
)
from research.research_profile import (
    ResearchProfile as ContractProfile,
    TSAnswer as ContractTSAnswer,
)


# ─── helpers ─────────────────────────────────────────────────────────────────

def _stub_research_tools():
    """Return a stub of research_tools with all providers returning empty/unavailable."""
    rt = types.ModuleType("research_tools")
    rt.CAT_FINANCIALS = "financials"
    rt.CAT_PRICE = "price"
    rt.CAT_NEWS = "news"
    rt.CAT_SECTOR = "sector"
    rt.CAT_FILINGS = "filings"
    rt.CAT_PROFILE = "profile"

    def _empty(source="stub", note="stub"):
        return {"available": False, "source": source, "data": {}, "note": note}

    rt.get_financials = lambda sym: _empty()
    rt.get_price_context = lambda sym, **kw: _empty()
    rt.get_news = lambda sym, **kw: _empty()
    rt.get_filings = lambda sym, **kw: _empty()
    rt.get_sector_context = lambda sym: _empty()
    rt.get_company_profile = lambda sym: _empty()
    return rt


def _minimal_state(symbol="TESTCO", categories=None, max_iterations=4) -> ResearchState:
    return {
        "symbol": symbol,
        "company": "",
        "categories": categories or ["financials", "sector"],
        "gathered": {},
        "evidence": [],
        "iterations": 0,
        "max_iterations": max_iterations,
        "status": "gathering",
        "ai_used": False,
        "profile": None,
        "notes": [],
    }


def _all_yes_answer_set() -> _LLMAnswerSet:
    return _LLMAnswerSet(answers=[
        _LLMAnswer(question_id=qid, answer="YES",
                   evidence="Revenue grew 35% YoY.", source="revenue_growth_pct",
                   confidence="high")
        for qid in _TS_IDS
    ])


def _all_yes_structural_answer_set() -> _LLMAnswerSet:
    """All-YES with question-SPECIFIC structural evidence from a first-party source,
    so every YES survives the evidence-quality validator (unlike the generic-financial
    _all_yes_answer_set, whose YES answers are correctly downgraded)."""
    ev = {
        "new_growth_engine": "We are launching a new specialty genomics segment.",
        "expansion": "We commissioned a new plant, adding production capacity.",
        "structurally_larger_opportunity": "Import substitution structurally expands the addressable market.",
        "durable_vs_cyclical": "70% of revenue is recurring annuity income under multi-year contracts.",
        "path_to_larger_earnings": "Management guidance to reach INR 2000 cr by FY28 as new capacity comes online.",
    }
    return _LLMAnswerSet(answers=[
        _LLMAnswer(question_id=qid, answer="YES", evidence=ev[qid],
                   source="BSE: Concall Transcript (2026-05-14)", confidence="high")
        for qid in _TS_IDS
    ])


def _all_unknown_answer_set() -> _LLMAnswerSet:
    return _LLMAnswerSet(answers=[
        _LLMAnswer(question_id=qid, answer="UNKNOWN", evidence="",
                   source="", confidence="low")
        for qid in _TS_IDS
    ])


# ─── 1. TS questions & ResearchProfile schema ─────────────────────────────────

def test_ts_questions_count():
    assert len(TS_QUESTIONS) == 5


def test_ts_question_ids_unique():
    assert len(set(_TS_IDS)) == len(_TS_IDS)


def test_ts_answer_defaults():
    a = TSAnswer(question_id="new_growth_engine", question="Is there a new growth engine?")
    assert a.answer == "UNKNOWN"
    assert a.confidence == "low"


def test_research_profile_has_ts_score():
    prof = ResearchProfile(symbol="RELIANCE")
    assert hasattr(prof, "ts_score")
    assert prof.ts_score == 0


def test_research_profile_has_ready_flag():
    prof = ResearchProfile(symbol="RELIANCE")
    assert hasattr(prof, "ready_for_conviction_v2")
    assert prof.ready_for_conviction_v2 is False


def test_ts_score_all_yes():
    """5 YES answers → ts_score = 100."""
    answers = [TSAnswer(question_id=q, question=_TS_MAP[q], answer="YES",
                        evidence="data present", source="src")
               for q in _TS_IDS]
    score_map = {"YES": 20, "UNKNOWN": 10, "NO": 0}
    total = sum(score_map[a.answer] for a in answers)
    assert total == 100


def test_ts_score_all_unknown():
    """5 UNKNOWN answers → ts_score = 50."""
    answers = [TSAnswer(question_id=q, question=_TS_MAP[q], answer="UNKNOWN",
                        evidence="", source="")
               for q in _TS_IDS]
    score_map = {"YES": 20, "UNKNOWN": 10, "NO": 0}
    total = sum(score_map[a.answer] for a in answers)
    assert total == 50


def test_ts_score_all_no():
    """5 NO answers → ts_score = 0."""
    answers = [TSAnswer(question_id=q, question=_TS_MAP[q], answer="NO",
                        evidence="contradicted", source="src")
               for q in _TS_IDS]
    score_map = {"YES": 20, "UNKNOWN": 10, "NO": 0}
    total = sum(score_map[a.answer] for a in answers)
    assert total == 0


def test_ts_score_mixed():
    """2 YES + 1 UNKNOWN + 2 NO → 40 + 10 + 0 = 50."""
    answers = [
        TSAnswer(question_id=_TS_IDS[0], question="q", answer="YES",
                 evidence="e", source="s"),
        TSAnswer(question_id=_TS_IDS[1], question="q", answer="YES",
                 evidence="e", source="s"),
        TSAnswer(question_id=_TS_IDS[2], question="q", answer="UNKNOWN",
                 evidence="", source=""),
        TSAnswer(question_id=_TS_IDS[3], question="q", answer="NO",
                 evidence="e", source="s"),
        TSAnswer(question_id=_TS_IDS[4], question="q", answer="NO",
                 evidence="e", source="s"),
    ]
    score_map = {"YES": 20, "UNKNOWN": 10, "NO": 0}
    total = sum(score_map[a.answer] for a in answers)
    assert total == 50


# ─── 2. _validate_answers: anti-fabrication guard ────────────────────────────

def test_validate_all_yes_with_evidence():
    raw = _all_yes_structural_answer_set()
    answers = _validate_answers(raw)
    assert len(answers) == 5
    assert all(a.answer == "YES" for a in answers)


def test_validate_yes_without_evidence_downgrades_to_unknown():
    """YES with no evidence string must be downgraded to UNKNOWN."""
    raw = _LLMAnswerSet(answers=[
        _LLMAnswer(question_id=_TS_IDS[0], answer="YES", evidence="",
                   source="", confidence="high"),
    ])
    answers = _validate_answers(raw)
    match = next((a for a in answers if a.question_id == _TS_IDS[0]), None)
    assert match is not None
    assert match.answer == "UNKNOWN"


def test_validate_no_without_evidence_downgrades_to_unknown():
    """NO with no evidence string must be downgraded to UNKNOWN."""
    raw = _LLMAnswerSet(answers=[
        _LLMAnswer(question_id=_TS_IDS[1], answer="NO", evidence="",
                   source="", confidence="medium"),
    ])
    answers = _validate_answers(raw)
    match = next((a for a in answers if a.question_id == _TS_IDS[1]), None)
    assert match is not None
    assert match.answer == "UNKNOWN"


def test_validate_unknown_question_id_dropped():
    """LLM returning an unknown question_id must be silently dropped."""
    raw = _LLMAnswerSet(answers=[
        _LLMAnswer(question_id="invented_question", answer="YES",
                   evidence="some evidence", source="src", confidence="high"),
    ])
    answers = _validate_answers(raw)
    ids = {a.question_id for a in answers}
    assert "invented_question" not in ids


def test_validate_missing_question_defaults_unknown():
    """Questions not answered by LLM must default to UNKNOWN."""
    raw = _LLMAnswerSet(answers=[])
    answers = _validate_answers(raw)
    assert len(answers) == 5
    assert all(a.answer == "UNKNOWN" for a in answers)


def test_validate_invalid_answer_coerced_to_unknown():
    """Unexpected answer values like 'MAYBE' must be coerced to UNKNOWN."""
    raw = _LLMAnswerSet(answers=[
        _LLMAnswer(question_id=_TS_IDS[2], answer="MAYBE",
                   evidence="some facts", source="src", confidence="high"),
    ])
    answers = _validate_answers(raw)
    match = next((a for a in answers if a.question_id == _TS_IDS[2]), None)
    assert match is not None
    assert match.answer == "UNKNOWN"


def test_validate_none_input():
    """None LLMAnswerSet returns all UNKNOWN."""
    answers = _validate_answers(None)
    assert len(answers) == 5
    assert all(a.answer == "UNKNOWN" for a in answers)


# ─── 3. Graph nodes (deterministic, no LLM) ──────────────────────────────────

def test_node_plan_initialises_state(monkeypatch):
    monkeypatch.setattr(mra, "research_tools", _stub_research_tools(), raising=False)
    state = _minimal_state()
    result = node_plan(state)
    assert result["status"] == "gathering"
    assert result["iterations"] == 0
    assert isinstance(result["gathered"], dict)
    assert isinstance(result["evidence"], list)


def test_node_assess_flips_to_sufficient_when_all_gathered(monkeypatch):
    monkeypatch.setattr(mra, "research_tools", _stub_research_tools(), raising=False)
    state = _minimal_state(categories=["financials"])
    state["gathered"] = {"financials": {"available": False, "source": "", "data": {}, "note": ""}}
    state["iterations"] = 1
    result = node_assess(state)
    assert result["status"] == "sufficient"


def test_node_assess_stays_gathering_when_remaining(monkeypatch):
    monkeypatch.setattr(mra, "research_tools", _stub_research_tools(), raising=False)
    state = _minimal_state(categories=["financials", "sector"])
    state["gathered"] = {}
    state["iterations"] = 0
    result = node_assess(state)
    assert result["status"] == "gathering"


def test_route_after_assess_synthesize_when_sufficient():
    state = _minimal_state()
    state["status"] = "sufficient"
    assert route_after_assess(state) == "synthesize"


def test_route_after_assess_gather_when_not_sufficient():
    state = _minimal_state()
    state["status"] = "gathering"
    assert route_after_assess(state) == "gather"


def test_node_synthesize_all_unknown_when_nim_unavailable(monkeypatch):
    monkeypatch.setattr(langchain_nim, "available", lambda force=False: False)
    state = _minimal_state()
    state["evidence"] = []
    result = node_synthesize(state)
    ts_answers = result.get("profile", {}).get("_ts_answers", [])
    assert len(ts_answers) == 5
    assert all(a["answer"] == "UNKNOWN" for a in ts_answers)
    assert result["ai_used"] is False


def test_node_synthesize_uses_llm_when_available(monkeypatch):
    monkeypatch.setattr(langchain_nim, "available", lambda force=False: True)
    monkeypatch.setattr(
        langchain_nim, "grounded_structured",
        lambda **kw: _all_yes_structural_answer_set()
    )
    state = _minimal_state()
    state["evidence"] = [
        {"category": "financials", "statement": "Revenue grew 35%",
         "fact_type": "VERIFIED_FACT", "source": "fetch"},
    ]
    result = node_synthesize(state)
    ts_answers = result.get("profile", {}).get("_ts_answers", [])
    assert result["ai_used"] is True
    # YES with question-specific structural evidence should remain YES
    yes_count = sum(1 for a in ts_answers if a["answer"] == "YES")
    assert yes_count == 5


def test_node_finalize_computes_ts_score(monkeypatch):
    monkeypatch.setattr(mra, "research_tools", _stub_research_tools(), raising=False)
    state = _minimal_state()
    state["gathered"] = {"financials": {"available": False, "source": "", "data": {}, "note": ""}}
    state["categories"] = ["financials"]
    # Set up 2 YES + 3 UNKNOWN answers
    answers = [
        {"question_id": _TS_IDS[0], "question": "q0", "answer": "YES",
         "evidence": "Revenue grew 35%", "source": "src", "confidence": "high"},
        {"question_id": _TS_IDS[1], "question": "q1", "answer": "YES",
         "evidence": "Margins expanded 3pp", "source": "src", "confidence": "high"},
        {"question_id": _TS_IDS[2], "question": "q2", "answer": "UNKNOWN",
         "evidence": "", "source": "", "confidence": "low"},
        {"question_id": _TS_IDS[3], "question": "q3", "answer": "UNKNOWN",
         "evidence": "", "source": "", "confidence": "low"},
        {"question_id": _TS_IDS[4], "question": "q4", "answer": "UNKNOWN",
         "evidence": "", "source": "", "confidence": "low"},
    ]
    state["profile"] = {"_ts_answers": answers}
    state["ai_used"] = False
    state["notes"] = []
    result = node_finalize(state)
    profile_dict = result.get("profile", {})
    # 2 YES × 20 + 3 UNKNOWN × 10 = 40 + 30 = 70
    assert profile_dict["ts_score"] == 70


def test_node_finalize_ready_for_conviction_v2_when_few_unknowns(monkeypatch):
    monkeypatch.setattr(mra, "research_tools", _stub_research_tools(), raising=False)
    state = _minimal_state()
    state["gathered"] = {"financials": {"available": False, "source": "", "data": {}, "note": ""}}
    state["categories"] = ["financials"]
    # Only 2 UNKNOWNs → unknown_count < 3 → ready_for_conviction_v2 = True
    answers = [
        {"question_id": _TS_IDS[0], "question": "q0", "answer": "YES",
         "evidence": "Revenue grew", "source": "src", "confidence": "high"},
        {"question_id": _TS_IDS[1], "question": "q1", "answer": "YES",
         "evidence": "Margin exp", "source": "src", "confidence": "high"},
        {"question_id": _TS_IDS[2], "question": "q2", "answer": "YES",
         "evidence": "ROCE up", "source": "src", "confidence": "high"},
        {"question_id": _TS_IDS[3], "question": "q3", "answer": "UNKNOWN",
         "evidence": "", "source": "", "confidence": "low"},
        {"question_id": _TS_IDS[4], "question": "q4", "answer": "UNKNOWN",
         "evidence": "", "source": "", "confidence": "low"},
    ]
    state["profile"] = {"_ts_answers": answers}
    state["ai_used"] = False
    state["notes"] = []
    result = node_finalize(state)
    profile_dict = result.get("profile", {})
    assert profile_dict["ready_for_conviction_v2"] is True


def test_node_finalize_not_ready_when_many_unknowns(monkeypatch):
    monkeypatch.setattr(mra, "research_tools", _stub_research_tools(), raising=False)
    state = _minimal_state()
    state["gathered"] = {"financials": {"available": False, "source": "", "data": {}, "note": ""}}
    state["categories"] = ["financials"]
    answers = [
        {"question_id": q, "question": "q", "answer": "UNKNOWN",
         "evidence": "", "source": "", "confidence": "low"}
        for q in _TS_IDS
    ]
    state["profile"] = {"_ts_answers": answers}
    state["ai_used"] = False
    state["notes"] = []
    result = node_finalize(state)
    profile_dict = result.get("profile", {})
    assert profile_dict["ready_for_conviction_v2"] is False
    assert profile_dict["needs_human_review"] is True


# ─── 4. Graph build (no network) ──────────────────────────────────────────────

def test_build_graph_compiles():
    graph = build_graph()
    assert graph is not None


def test_build_graph_with_checkpointer_compiles():
    from langgraph.checkpoint.memory import MemorySaver
    cp = MemorySaver()
    graph = build_graph(checkpointer=cp)
    assert graph is not None


def test_graph_full_run_no_llm(monkeypatch):
    """Full graph traversal with NIM unavailable — all TS answers default UNKNOWN."""
    import research_tools as rt
    monkeypatch.setattr(rt, "get_financials", lambda s: {"available": False, "source": "stub", "data": {}, "note": ""})
    monkeypatch.setattr(rt, "get_price_context", lambda s, **kw: {"available": False, "source": "stub", "data": {}, "note": ""})
    monkeypatch.setattr(rt, "get_news", lambda s, **kw: {"available": False, "source": "stub", "data": {}, "note": ""})
    monkeypatch.setattr(rt, "get_sector_context", lambda s: {"available": False, "source": "stub", "data": {}, "note": ""})
    monkeypatch.setattr(rt, "get_filings", lambda s, **kw: {"available": False, "source": "stub", "data": {}, "note": ""})
    monkeypatch.setattr(langchain_nim, "available", lambda force=False: False)

    graph = build_graph()
    state = {
        "symbol": "STUBCO",
        "categories": ["financials"],
        "max_iterations": 2,
    }
    final = graph.invoke(state)
    profile = final.get("profile", {})
    assert "ts_score" in profile
    assert "ready_for_conviction_v2" in profile
    # All UNKNOWN → ts_score = 50
    assert profile["ts_score"] == 50


def test_graph_full_run_with_llm(monkeypatch):
    """Full graph traversal with mocked LLM returning all-YES answers."""
    import research_tools as rt
    monkeypatch.setattr(rt, "get_financials", lambda s: {"available": False, "source": "stub", "data": {}, "note": ""})
    monkeypatch.setattr(rt, "get_price_context", lambda s, **kw: {"available": False, "source": "stub", "data": {}, "note": ""})
    monkeypatch.setattr(rt, "get_news", lambda s, **kw: {"available": False, "source": "stub", "data": {}, "note": ""})
    monkeypatch.setattr(rt, "get_sector_context", lambda s: {"available": False, "source": "stub", "data": {}, "note": ""})
    monkeypatch.setattr(rt, "get_filings", lambda s, **kw: {"available": False, "source": "stub", "data": {}, "note": ""})
    monkeypatch.setattr(langchain_nim, "available", lambda force=False: True)
    monkeypatch.setattr(
        langchain_nim, "grounded_structured",
        lambda **kw: _all_yes_structural_answer_set()
    )

    graph = build_graph()
    state = {
        "symbol": "RELIANCE",
        "categories": ["financials"],
        "max_iterations": 2,
    }
    final = graph.invoke(state)
    profile = final.get("profile", {})
    assert profile["ts_score"] == 100
    assert profile["ai_used"] is True


# ─── 5. Profile serialization and contract schema ─────────────────────────────

def test_research_profile_json_roundtrip():
    """ResearchProfile serializes to JSON and can be loaded by contract schema."""
    answers = [
        TSAnswer(question_id=q, question=_TS_MAP[q], answer="YES",
                 evidence="Revenue grew 35%", source="revenue_growth_pct",
                 confidence="high")
        for q in _TS_IDS
    ]
    score = 100
    prof = ResearchProfile(
        symbol="INFY",
        ts_answers=answers,
        ts_score=score,
        ready_for_conviction_v2=True,
    )
    d = prof.model_dump()
    loaded = ContractProfile.from_json_dict(d)
    assert loaded.symbol == "INFY"
    assert loaded.ts_score == 100
    assert loaded.ready_for_conviction_v2 is True
    assert len(loaded.ts_answers) == 5


def test_contract_profile_ts_score_computation():
    """Contract schema's compute_ts_score classmethod is consistent with agent formula."""
    answers = [
        ContractTSAnswer(question_id=q, question="q", answer="YES",
                         evidence="e", source="s")
        for q in [_TS_IDS[0], _TS_IDS[1]]
    ] + [
        ContractTSAnswer(question_id=q, question="q", answer="UNKNOWN",
                         evidence="", source="")
        for q in [_TS_IDS[2], _TS_IDS[3], _TS_IDS[4]]
    ]
    # compute_ts_score is a classmethod on ContractProfile
    score = ContractProfile.compute_ts_score(answers)
    # 2×20 + 3×10 = 70
    assert score == 70


# ─── 6. ai_insights refactor: uses langchain_nim, not nvidia_nim ──────────────

def test_ai_insights_available_delegates_to_langchain_nim(monkeypatch):
    import ai_insights
    monkeypatch.setattr(langchain_nim, "available", lambda force=False: True)
    assert ai_insights.available() is True
    monkeypatch.setattr(langchain_nim, "available", lambda force=False: False)
    assert ai_insights.available() is False


def test_ai_insights_no_direct_nvidia_nim_calls():
    """ai_insights.py must NOT import or call nvidia_nim directly."""
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "ai_insights.py")
    with open(path, "r", encoding="utf-8") as fh:
        src = fh.read()
    assert "import nvidia_nim" not in src, "ai_insights must not import nvidia_nim directly"
    assert "nvidia_nim.chat" not in src, "ai_insights must not call nvidia_nim.chat directly"


def test_ai_insights_uses_langchain_nim_grounded_text():
    """ai_insights.py must use langchain_nim.grounded_text for model calls."""
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "ai_insights.py")
    with open(path, "r", encoding="utf-8") as fh:
        src = fh.read()
    assert "langchain_nim.grounded_text" in src


def test_ai_insights_narrate_candidates_empty_when_unavailable(monkeypatch):
    import ai_insights
    monkeypatch.setattr(langchain_nim, "available", lambda force=False: False)
    result = ai_insights.narrate_candidates([{"symbol": "INFY", "theme": "AI"}])
    assert result == {}


def test_ai_insights_narrate_candidates_parses_json(monkeypatch):
    import ai_insights
    monkeypatch.setattr(langchain_nim, "available", lambda force=False: True)
    fake_reply = '[{"symbol": "INFY", "thesis": "AI pivot.", "main_risk": "Valuation."}]'
    monkeypatch.setattr(langchain_nim, "grounded_text", lambda **kw: fake_reply)
    result = ai_insights.narrate_candidates([{"symbol": "INFY", "theme": "AI"}])
    assert "INFY" in result
    assert result["INFY"]["thesis"] == "AI pivot."


def test_ai_insights_executive_summary_none_when_unavailable(monkeypatch):
    import ai_insights
    monkeypatch.setattr(langchain_nim, "available", lambda force=False: False)
    assert ai_insights.executive_summary("Market opened flat.") is None


def test_ai_insights_explain_stock_none_when_unavailable(monkeypatch):
    import ai_insights
    monkeypatch.setattr(langchain_nim, "available", lambda force=False: False)
    assert ai_insights.explain_stock("RELIANCE", {"pe": 25}) is None


def test_ai_insights_summarize_none_when_unavailable(monkeypatch):
    import ai_insights
    monkeypatch.setattr(langchain_nim, "available", lambda force=False: False)
    assert ai_insights.summarize("Revenue grew 35%.", "Summarise.") is None


def test_ai_insights_summarize_delegates_to_grounded_text(monkeypatch):
    import ai_insights
    monkeypatch.setattr(langchain_nim, "available", lambda force=False: True)
    monkeypatch.setattr(langchain_nim, "grounded_text",
                        lambda **kw: "Revenue acceleration confirmed.")
    result = ai_insights.summarize("Revenue grew 35%.", "Summarise the growth.")
    assert result == "Revenue acceleration confirmed."


# ─── 7. Safety contract ──────────────────────────────────────────────────────

def test_research_agent_no_trading_imports():
    """The agent must never pull in any trading / order-placement module."""
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "multibagger_research_agent.py")
    with open(path, "r", encoding="utf-8") as fh:
        src = fh.read()
    for banned in ("import paper_engine", "import broker", "import paper_scheduler",
                   "SmartConnect", "place_order", "vivek_paper_runner"):
        assert banned not in src, "multibagger_research_agent.py must not reference %s" % banned


def test_research_tools_no_trading_imports():
    """research_tools.py must never pull in any trading module."""
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "research_tools.py")
    with open(path, "r", encoding="utf-8") as fh:
        src = fh.read()
    for banned in ("import paper_engine", "import broker", "place_order",
                   "SmartConnect", "vivek_paper_runner"):
        assert banned not in src, "research_tools.py must not reference %s" % banned


def test_research_profile_module_no_trading_imports():
    """research/research_profile.py must never pull in any trading module."""
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "research", "research_profile.py")
    with open(path, "r", encoding="utf-8") as fh:
        src = fh.read()
    for banned in ("import paper_engine", "import broker", "place_order",
                   "SmartConnect", "vivek_paper_runner"):
        assert banned not in src, "research/research_profile.py must not reference %s" % banned


def test_agent_does_not_modify_conviction_score():
    """ResearchProfile must have no field named after Conviction V2's composite score."""
    prof = ResearchProfile(symbol="TEST")
    profile_dict = prof.model_dump()
    for forbidden in ("conviction_score", "multibagger_radar_score",
                      "conviction_v2_score", "final_score"):
        assert forbidden not in profile_dict, \
            "ResearchProfile must not have %s field" % forbidden


def test_agent_does_not_have_score_pillar_fields():
    """ResearchProfile must not contain Conviction V2's internal pillar score fields."""
    prof = ResearchProfile(symbol="TEST")
    profile_dict = prof.model_dump()
    for forbidden in ("score_business_transformation", "score_earnings_inflection",
                      "score_runway_proxy", "score_risk"):
        assert forbidden not in profile_dict, \
            "ResearchProfile must not expose pillar score: %s" % forbidden


# ─── 8. Conviction V2 consumption contract ───────────────────────────────────

def test_ts_score_field_accessible_for_conviction_v2():
    """ts_score must be directly accessible as an int on ResearchProfile."""
    prof = ResearchProfile(symbol="TCS", ts_score=80, ready_for_conviction_v2=True)
    assert isinstance(prof.ts_score, int)
    assert 0 <= prof.ts_score <= 100


def test_conviction_v2_can_read_profile_from_dict():
    """Conviction V2 reads ts_score from a profile dict (JSON-loaded)."""
    profile_dict = {
        "symbol": "HDFCBANK",
        "ts_score": 60,
        "ready_for_conviction_v2": True,
        "ts_answers": [],
        "unknown_count": 2,
        "generated_at": "2026-08-15T10:00:00+00:00",
    }
    loaded = ContractProfile.from_json_dict(profile_dict)
    assert loaded.ts_score == 60
    assert loaded.ready_for_conviction_v2 is True
    # Conviction V2 applies its own weight; we only verify the value is readable.
    ts_contribution = loaded.ts_score * 0.30
    assert 0 <= ts_contribution <= 30
