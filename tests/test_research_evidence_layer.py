# tests/test_research_evidence_layer.py — network-free tests for the data-layer
# improvements to the Multibagger research agent:
#   * get_news surfaces article SUMMARIES (not just headlines)
#   * news summaries become evidence the LLM can reason over
#   * the answer `source` field is grounded in real evidence provenance
#     (fixes the cosmetic bug where the model echoed evidence into source)
#   * high-conviction profiles (ts_score >= HUMAN_SIGNOFF_TS_SCORE) force human review
#
# No network, no NIM: news_client is monkeypatched and the LLM synthesis call is
# mocked with a canned structured answer set.

import os
import sys
import types

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import langchain_nim
import research_tools
import multibagger_research_agent as agent


def _ok(source, data):
    return {"available": True, "source": source, "data": data, "note": ""}


def _no(source="test", note="none"):
    return {"available": False, "source": source, "data": {}, "note": note}


@pytest.fixture(autouse=True)
def _nim_off(monkeypatch):
    monkeypatch.setattr(langchain_nim, "available", lambda *a, **k: False)
    yield


@pytest.fixture
def canned_core(monkeypatch):
    """Financials available (core_ok True) so the sign-off gate is isolated."""
    monkeypatch.setattr(research_tools, "get_financials",
                        lambda s: _ok("fin", {"name": "Foo Ltd", "revenue_growth_pct": 42, "roce_pct": 21}))
    monkeypatch.setattr(research_tools, "get_price_context",
                        lambda s: _ok("px", {"ret_12m_pct": 88}))
    monkeypatch.setattr(research_tools, "get_news", lambda s: _no("news"))
    monkeypatch.setattr(research_tools, "get_sector_context", lambda s: _no("sector"))
    monkeypatch.setattr(research_tools, "get_filings", lambda s: _no("filings"))
    yield


def _answer_set(pairs):
    return agent._LLMAnswerSet(answers=[
        agent._LLMAnswer(question_id=qid, answer=ans, evidence=ev, source="fin", confidence="high")
        for qid, ans, ev in pairs
    ])


# ── 1. get_news surfaces article summaries ───────────────────────────────────

def test_get_news_includes_article_summaries(monkeypatch):
    import news_client
    fake = [
        types.SimpleNamespace(title="Foo bags mega order",
                              description="Foo Ltd won a 500 cr order to build a new semiconductor plant in Gujarat.",
                              source="gnews", url="http://x/1"),
        types.SimpleNamespace(title="Foo Q3 result",
                              description="Revenue up 42% led by the new electronics division.",
                              source="gnews", url="http://x/2"),
    ]
    monkeypatch.setattr(news_client, "get_stock_news", lambda s, max_results=5: fake)
    monkeypatch.setattr(news_client, "news_sentiment_summary",
                        lambda arts: {"count": len(arts), "positive": 1, "negative": 0, "flag": "OK"})
    res = research_tools.get_news("FOO")
    assert res["available"] is True
    summaries = res["data"]["summaries"]
    assert len(summaries) == 2
    assert any("semiconductor plant" in s["summary"] for s in summaries)
    # headlines still preserved for backward-compat
    assert "Foo bags mega order" in res["data"]["headlines"]


def test_get_news_empty_when_no_articles(monkeypatch):
    import news_client
    monkeypatch.setattr(news_client, "get_stock_news", lambda s, max_results=5: [])
    monkeypatch.setattr(news_client, "news_sentiment_summary", lambda arts: {"count": 0})
    res = research_tools.get_news("FOO")
    assert res["available"] is False


def test_news_evidence_surfaces_summary_text():
    data = {"summaries": [{"title": "Foo bags order",
                           "summary": "Won a 500 cr order for a brand new plant.",
                           "source": "gnews", "url": ""}],
            "flag": "OK", "positive": 1, "negative": 0}
    ev = agent._to_evidence(research_tools.CAT_NEWS, _ok("news", data))
    assert any(e["fact_type"] == "VERIFIED_FACT" and "new plant" in e["statement"] for e in ev)
    assert any(e["fact_type"] == "INFERENCE" for e in ev)   # sentiment flag still emitted


def test_news_evidence_falls_back_to_headlines_when_no_summaries():
    data = {"headlines": ["Foo wins order"], "flag": "OK", "positive": 1, "negative": 0}
    ev = agent._to_evidence(research_tools.CAT_NEWS, _ok("news", data))
    assert any("Foo wins order" in e["statement"] for e in ev)


# ── 2. source-field grounding (fixes the echo bug) ───────────────────────────

def test_source_field_grounded_to_real_provenance():
    # LLM echoes the evidence text into `source` (the CDSL TS4 cosmetic bug).
    raw = agent._LLMAnswerSet(answers=[
        agent._LLMAnswer(question_id=agent._TS_IDS[3], answer="NO",
                         evidence="EPS growth (TTM): -19.9%",
                         source="EPS growth (TTM): -19.9%", confidence="medium"),
    ])
    evidence_items = [
        {"category": "financials", "fact_type": "VERIFIED_FACT",
         "source": "fetch.get_fundamentals (yfinance)",
         "statement": "EPS growth (TTM): -19.9%"},
    ]
    answers = agent._validate_answers(raw, evidence_items)
    a = next(x for x in answers if x.question_id == agent._TS_IDS[3])
    assert a.answer == "NO"
    assert a.source == "fetch.get_fundamentals (yfinance)"   # grounded, not echoed
    assert a.source != a.evidence


def test_source_echo_blanked_when_no_evidence_match():
    raw = agent._LLMAnswerSet(answers=[
        agent._LLMAnswer(question_id=agent._TS_IDS[0], answer="YES",
                         evidence="Some evidence text",
                         source="Some evidence text", confidence="high"),
    ])
    answers = agent._validate_answers(raw, evidence_items=None)
    a = next(x for x in answers if x.question_id == agent._TS_IDS[0])
    assert a.source == ""   # pure echo with nothing to ground against -> blanked


def test_validate_answers_backward_compatible_without_evidence():
    # existing callers pass only `raw`; must still work
    raw = _answer_set([(agent._TS_IDS[0], "YES", "Real evidence")])
    answers = agent._validate_answers(raw)
    assert len(answers) == 5


# ── 3. human sign-off gate (ts_score >= 60) ──────────────────────────────────

def test_signoff_gate_high_score_forces_human_review(monkeypatch, canned_core):
    monkeypatch.setattr(langchain_nim, "available", lambda *a, **k: True)
    ans = _answer_set([
        ("new_growth_engine", "YES", "New electronics division scaling"),
        ("expansion", "YES", "500 cr new plant order"),
        ("structurally_larger_opportunity", "YES", "Govt PLI expands the market"),
        ("durable_vs_cyclical", "NO", "Single TTM number, cyclical"),
        ("path_to_larger_earnings", "NO", "No margin mechanism stated"),
    ])
    monkeypatch.setattr(langchain_nim, "grounded_structured", lambda **k: ans)
    prof = agent.research_one("FOO", use_cache=False, persist=False)
    assert prof["unknown_count"] == 0
    assert prof["ts_score"] >= agent.HUMAN_SIGNOFF_TS_SCORE
    assert prof["needs_human_review"] is True     # high-conviction -> sign-off required


def test_signoff_gate_low_score_no_forced_review(monkeypatch, canned_core):
    monkeypatch.setattr(langchain_nim, "available", lambda *a, **k: True)
    ans = _answer_set([
        ("new_growth_engine", "YES", "New division"),
        ("expansion", "YES", "New plant"),
        ("structurally_larger_opportunity", "NO", "no theme"),
        ("durable_vs_cyclical", "NO", "cyclical"),
        ("path_to_larger_earnings", "NO", "no mechanism"),
    ])
    monkeypatch.setattr(langchain_nim, "grounded_structured", lambda **k: ans)
    prof = agent.research_one("FOO", use_cache=False, persist=False)
    assert prof["ts_score"] == 40
    assert prof["needs_human_review"] is False    # < 60 and core present


# ── 4. TS-mapped framing hardens TS4 (durability) ────────────────────────────

def test_synthesis_instruction_has_ts4_durability_hardening():
    instr = agent._synthesis_instruction()
    assert "durable_vs_cyclical" in instr
    assert "TTM" in instr                     # single-number caveat present
    assert "multi-year" in instr.lower()
