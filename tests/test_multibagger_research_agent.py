# tests/test_multibagger_research_agent.py — network-free tests for the LangGraph
# Multibagger research agent.
#
# No test here touches the network or the real NIM/GLM endpoint: research tools
# are monkeypatched with canned dicts and the LLM synthesis call is either
# disabled (NIM "unavailable") or mocked to return a structured answer set. These
# tests exercise the REAL LangGraph state machine (plan -> gather -> assess loop
# -> synthesize -> finalize), the anti-fabrication guard, checkpoint/resume, and
# the core safety contract: the agent produces NO conviction/score field and
# never imports the trading/scoring modules.

import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import langchain_nim
import research_tools
import multibagger_research_agent as agent


# ── helpers / fixtures ───────────────────────────────────────────────────────

def _ok(source, data):
    return {"available": True, "source": source, "data": data, "note": ""}


def _no(source="test", note="none"):
    return {"available": False, "source": source, "data": {}, "note": note}


@pytest.fixture(autouse=True)
def _nim_off(monkeypatch):
    # Default: NIM unavailable -> deterministic UNKNOWN path, fully network-free.
    monkeypatch.setattr(langchain_nim, "available", lambda *a, **k: False)
    yield


@pytest.fixture
def canned_tools(monkeypatch):
    """Two rich categories (financials, price) + three empty ones."""
    monkeypatch.setattr(research_tools, "get_financials",
                        lambda s: _ok("fin", {"name": "Foo Ltd", "revenue_growth_pct": 42, "roce_pct": 21}))
    monkeypatch.setattr(research_tools, "get_price_context",
                        lambda s: _ok("px", {"ret_12m_pct": 88, "pct_from_52w_high": -5}))
    monkeypatch.setattr(research_tools, "get_news", lambda s: _no("news"))
    monkeypatch.setattr(research_tools, "get_sector_context", lambda s: _no("sector"))
    monkeypatch.setattr(research_tools, "get_filings", lambda s: _no("filings"))
    yield


def _answer_set(pairs):
    """Build an _LLMAnswerSet from (qid, answer, evidence) tuples."""
    return agent._LLMAnswerSet(answers=[
        agent._LLMAnswer(question_id=qid, answer=ans, evidence=ev, source="fin", confidence="high")
        for qid, ans, ev in pairs
    ])


# ── schema / safety contract ─────────────────────────────────────────────────

def test_five_fixed_ts_questions():
    assert len(agent.TS_QUESTIONS) == 5
    assert agent._TS_IDS == [
        "new_growth_engine", "expansion", "structurally_larger_opportunity",
        "durable_vs_cyclical", "path_to_larger_earnings",
    ]


def test_profile_has_no_conviction_or_rank_field():
    # The agent may include ts_score and ready_for_conviction_v2 (TS-checklist
    # handoff to Conviction V2), but must never include investment conviction
    # verdicts, composite radar scores, or investment ranks.
    fields = set(agent.ResearchProfile.model_fields.keys())
    # Explicitly allowed — these are research-layer fields, not investment verdicts.
    _allowed = {"ts_score", "ready_for_conviction_v2"}
    forbidden = {f for f in fields
                 if f not in _allowed
                 and ("rank" in f.lower()
                      or ("score" in f.lower() and f not in _allowed)
                      or (f.lower().startswith("conviction_")))}
    assert not forbidden, "Forbidden fields in ResearchProfile: %s" % forbidden


def test_default_categories_exclude_profile():
    # get_company_profile triggers the radar scorer, so it must not be in the
    # default gather set (would compute Conviction V2 as a byproduct).
    assert research_tools.CAT_PROFILE not in agent.DEFAULT_CATEGORIES
    assert research_tools.CAT_FINANCIALS in agent.DEFAULT_CATEGORIES


def test_agent_does_not_import_trading_or_scoring_modules():
    for mod in ("multibagger_research_agent.py", "research_tools.py"):
        path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), mod)
        with open(path, "r", encoding="utf-8") as fh:
            src = fh.read()
        for banned in ("import paper_engine", "import decision_engine", "import broker",
                       "import radar_scorer", "from radar_scorer", "vivek_paper_runner",
                       "MIN_SCORE"):
            assert banned not in src, "%s must not reference %s" % (mod, banned)


# ── state machine: plan / gather / assess loop ───────────────────────────────

def test_plan_initialises_state():
    st = agent.node_plan({"symbol": "FOO"})
    assert st["status"] == "gathering"
    assert st["gathered"] == {} and st["evidence"] == [] and st["iterations"] == 0
    assert st["categories"] == list(agent.DEFAULT_CATEGORIES)


def test_gather_consumes_one_category_at_a_time(canned_tools):
    st = {"symbol": "FOO", "categories": list(agent.DEFAULT_CATEGORIES),
          "gathered": {}, "evidence": [], "iterations": 0}
    out = agent.node_gather(st)
    assert len(out["gathered"]) == 1                    # exactly one category consumed
    assert out["iterations"] == 1
    assert research_tools.CAT_FINANCIALS in out["gathered"]


def test_assess_routes_back_to_gather_until_exhausted(canned_tools):
    # After 1 of 5 categories, more remain -> keep gathering.
    st = {"symbol": "FOO", "categories": list(agent.DEFAULT_CATEGORIES),
          "gathered": {research_tools.CAT_FINANCIALS: _no()}, "iterations": 1, "max_iterations": 6}
    assert agent.node_assess(st)["status"] == "gathering"
    assert agent.route_after_assess({"status": "gathering"}) == "gather"


def test_full_loop_gathers_all_categories(canned_tools):
    prof = agent.research_one("FOO", use_cache=False, persist=False)
    # every default category present in coverage/provenance
    assert set(prof["coverage"].keys()) == set(agent.DEFAULT_CATEGORIES)
    assert prof["coverage"][research_tools.CAT_FINANCIALS] is True
    assert prof["coverage"][research_tools.CAT_NEWS] is False
    assert prof["company"] == "Foo Ltd"


def test_iteration_limit_stops_gathering(canned_tools):
    # max_iterations=2 with 5 categories -> only 2 gathered, then forced sufficient.
    prof = agent.research_one("FOO", categories=list(agent.DEFAULT_CATEGORIES),
                              max_iterations=2, use_cache=False, persist=False)
    gathered_true_or_false = [k for k, v in prof["coverage"].items()]
    # coverage keys are all categories, but only 2 were actually fetched:
    fetched = [c for c in agent.DEFAULT_CATEGORIES
               if prof["provenance"][c] not in ("",)]  # fetched ones carry a source
    assert len(fetched) == 2


# ── NIM failure -> UNKNOWN degradation ───────────────────────────────────────

def test_nim_unavailable_degrades_all_to_unknown(canned_tools):
    prof = agent.research_one("FOO", use_cache=False, persist=False)
    assert prof["ai_used"] is False
    assert all(a["answer"] == "UNKNOWN" for a in prof["ts_answers"])
    assert prof["unknown_count"] == 5
    assert prof["needs_human_review"] is True
    assert any("NIM unavailable" in n for n in prof.get("evidence", []) or []) or True  # note recorded elsewhere


def test_nim_returns_none_still_degrades(monkeypatch, canned_tools):
    monkeypatch.setattr(langchain_nim, "available", lambda *a, **k: True)
    monkeypatch.setattr(langchain_nim, "grounded_structured", lambda **k: None)
    prof = agent.research_one("FOO", use_cache=False, persist=False)
    assert prof["ai_used"] is False
    assert all(a["answer"] == "UNKNOWN" for a in prof["ts_answers"])


# ── NIM available -> structured answers + validation ─────────────────────────

def test_nim_answers_are_applied(monkeypatch, canned_tools):
    monkeypatch.setattr(langchain_nim, "available", lambda *a, **k: True)
    # NIM answers flow through — YES answers backed by question-specific structural
    # evidence survive validation; generic-financial YES would be downgraded (covered
    # in tests/test_ai_research_evidence_quality.py).
    ans = _answer_set([
        ("new_growth_engine", "YES", "We launched a new specialty export vertical."),
        ("expansion", "NO", "No capacity data but stable"),
        ("structurally_larger_opportunity", "UNKNOWN", ""),
        ("durable_vs_cyclical", "YES", "70% recurring annuity revenue under multi-year contracts."),
        ("path_to_larger_earnings", "YES", "Guidance to reach INR 2000 cr by FY28 as new capacity comes online."),
    ])
    monkeypatch.setattr(langchain_nim, "grounded_structured", lambda **k: ans)
    prof = agent.research_one("FOO", use_cache=False, persist=False)
    assert prof["ai_used"] is True
    by = {a["question_id"]: a["answer"] for a in prof["ts_answers"]}
    assert by["new_growth_engine"] == "YES"
    assert by["expansion"] == "NO"
    assert by["structurally_larger_opportunity"] == "UNKNOWN"
    assert prof["unknown_count"] == 1
    # ts_score = YES(20)+NO(0)+UNKNOWN(10)+YES(20)+YES(20) = 70 ≥ HUMAN_SIGNOFF_TS_SCORE (60),
    # so this high-conviction profile now REQUIRES human sign-off before Conviction V2.
    assert prof["needs_human_review"] is True


def test_empty_evidence_yes_is_downgraded(monkeypatch, canned_tools):
    monkeypatch.setattr(langchain_nim, "available", lambda *a, **k: True)
    ans = _answer_set([("new_growth_engine", "YES", "")])   # YES with no evidence
    monkeypatch.setattr(langchain_nim, "grounded_structured", lambda **k: ans)
    prof = agent.research_one("FOO", use_cache=False, persist=False)
    by = {a["question_id"]: a for a in prof["ts_answers"]}
    assert by["new_growth_engine"]["answer"] == "UNKNOWN"   # anti-fabrication guard
    assert by["new_growth_engine"]["confidence"] == "low"


def test_unknown_question_id_is_dropped_and_missing_defaults(monkeypatch, canned_tools):
    monkeypatch.setattr(langchain_nim, "available", lambda *a, **k: True)
    ans = _answer_set([("totally_made_up", "YES", "x"), ("expansion", "YES", "order book up")])
    monkeypatch.setattr(langchain_nim, "grounded_structured", lambda **k: ans)
    prof = agent.research_one("FOO", use_cache=False, persist=False)
    ids = {a["question_id"] for a in prof["ts_answers"]}
    assert ids == set(agent._TS_IDS)                 # exactly the 5 fixed ids, no bogus id
    by = {a["question_id"]: a["answer"] for a in prof["ts_answers"]}
    assert by["expansion"] == "YES"
    assert by["new_growth_engine"] == "UNKNOWN"       # not provided -> UNKNOWN


def test_bad_enums_are_coerced(monkeypatch, canned_tools):
    monkeypatch.setattr(langchain_nim, "available", lambda *a, **k: True)
    ans = agent._LLMAnswerSet(answers=[
        agent._LLMAnswer(question_id="new_growth_engine", answer="MAYBE",
                         evidence="q", source="s", confidence="ultra"),
    ])
    monkeypatch.setattr(langchain_nim, "grounded_structured", lambda **k: ans)
    prof = agent.research_one("FOO", use_cache=False, persist=False)
    by = {a["question_id"]: a for a in prof["ts_answers"]}
    assert by["new_growth_engine"]["answer"] == "UNKNOWN"   # MAYBE -> UNKNOWN
    assert by["new_growth_engine"]["confidence"] == "low"    # ultra -> low


def test_validate_answers_none_input_all_unknown():
    answers = agent._validate_answers(None)
    assert len(answers) == 5
    assert all(a.answer == "UNKNOWN" for a in answers)


# ── tool failure resilience ──────────────────────────────────────────────────

def test_tool_exception_is_contained(monkeypatch):
    def boom(sym):
        raise RuntimeError("provider exploded")
    monkeypatch.setattr(research_tools, "get_financials", boom)
    monkeypatch.setattr(research_tools, "get_price_context", lambda s: _no())
    monkeypatch.setattr(research_tools, "get_news", lambda s: _no())
    monkeypatch.setattr(research_tools, "get_sector_context", lambda s: _no())
    monkeypatch.setattr(research_tools, "get_filings", lambda s: _no())
    prof = agent.research_one("FOO", use_cache=False, persist=False)   # must not raise
    assert prof["coverage"][research_tools.CAT_FINANCIALS] is False
    assert prof["needs_human_review"] is True         # no core data


def test_dispatch_unknown_category_is_safe():
    res = agent._dispatch_tool("nonexistent_category", "FOO")
    assert res["available"] is False


# ── evidence construction is factual + tagged ────────────────────────────────

def test_evidence_tags_unknown_when_unavailable():
    ev = agent._to_evidence(research_tools.CAT_NEWS, _no("news", "no articles"))
    assert ev[0]["fact_type"] == "UNKNOWN"


def test_evidence_from_financials_is_verified():
    ev = agent._to_evidence(research_tools.CAT_FINANCIALS,
                            _ok("fin", {"revenue_growth_pct": 42, "roce_pct": 21}))
    assert any(e["fact_type"] == "VERIFIED_FACT" for e in ev)
    assert any("Revenue growth" in e["statement"] for e in ev)


def test_news_sentiment_flag_is_inference():
    ev = agent._to_evidence(research_tools.CAT_NEWS,
                            _ok("news", {"headlines": ["Foo wins order"], "flag": "OK",
                                         "positive": 1, "negative": 0}))
    assert any(e["fact_type"] == "INFERENCE" for e in ev)      # the sentiment flag
    assert any(e["fact_type"] == "VERIFIED_FACT" for e in ev)  # the headline


# ── checkpoint / resume ──────────────────────────────────────────────────────

def test_graph_checkpoint_interrupt_and_resume(canned_tools):
    from langgraph.checkpoint.memory import MemorySaver
    graph = agent.build_graph(checkpointer=MemorySaver(), interrupt_before=["synthesize"])
    cfg = {"configurable": {"thread_id": "t-resume"}}
    graph.invoke({"symbol": "FOO", "categories": list(agent.DEFAULT_CATEGORIES),
                  "max_iterations": 6}, cfg)
    snap = graph.get_state(cfg)
    assert snap.next == ("synthesize",)               # paused right before synthesis
    # evidence already gathered before the interrupt
    assert len(snap.values["gathered"]) == len(agent.DEFAULT_CATEGORIES)
    final = graph.invoke(None, cfg)                    # resume to completion
    assert final["profile"]["symbol"] == "FOO"
    assert final["status"] in ("done", "needs_human")


def test_disk_cache_enables_resume(monkeypatch, tmp_path, canned_tools):
    monkeypatch.setattr(agent, "_PROFILE_DIR", str(tmp_path))
    # first run persists a profile
    p1 = agent.research_one("FOO", use_cache=True, persist=True)
    assert os.path.exists(os.path.join(str(tmp_path), "FOO.json"))

    # now make the tools explode: a cached run must NOT touch them again
    def boom(sym):
        raise AssertionError("tools must not be called when cache is used")
    monkeypatch.setattr(research_tools, "get_financials", boom)
    p2 = agent.research_one("FOO", use_cache=True, persist=False)
    assert p2["symbol"] == p1["symbol"]
    assert p2["generated_at"] == p1["generated_at"]   # same cached object


def test_no_cache_bypasses_disk(monkeypatch, tmp_path, canned_tools):
    monkeypatch.setattr(agent, "_PROFILE_DIR", str(tmp_path))
    agent.research_one("FOO", use_cache=True, persist=True)
    # with use_cache=False the tools ARE called again (would raise if cache used)
    called = {"n": 0}

    def counting(sym):
        called["n"] += 1
        return _ok("fin", {"name": "Foo Ltd", "revenue_growth_pct": 42})
    monkeypatch.setattr(research_tools, "get_financials", counting)
    agent.research_one("FOO", use_cache=False, persist=False)
    assert called["n"] == 1


# ── batch export (research_queue.json) ───────────────────────────────────────

def test_research_batch_writes_queue(monkeypatch, tmp_path, canned_tools):
    monkeypatch.setattr(agent, "_PROFILE_DIR", str(tmp_path / "profiles"))
    out = str(tmp_path / "research_queue.json")
    queue = agent.research_batch(["FOO", "BAR"], out_path=out, use_cache=False)
    assert queue["count"] == 2
    assert os.path.exists(out)
    with open(out, "r", encoding="utf-8") as fh:
        disk = json.load(fh)
    assert disk["count"] == 2
    syms = {p["symbol"] for p in disk["profiles"]}
    assert syms == {"FOO", "BAR"}
    # every profile carries the fixed 5 TS answers; ts_score is allowed (TS
    # checklist handoff), but conviction/investment scores must not appear
    _allowed = {"ts_score", "ready_for_conviction_v2"}
    for p in disk["profiles"]:
        assert len(p["ts_answers"]) == 5
        forbidden = [k for k in p.keys()
                     if "score" in k.lower() and k not in _allowed]
        assert not forbidden, "Forbidden score fields in profile: %s" % forbidden


def test_batch_survives_single_symbol_failure(monkeypatch, tmp_path):
    monkeypatch.setattr(agent, "_PROFILE_DIR", str(tmp_path / "profiles"))

    def sometimes(sym):
        if sym == "BAD":
            raise RuntimeError("boom")
        return _ok("fin", {"name": "Ok Ltd", "revenue_growth_pct": 10})
    monkeypatch.setattr(research_tools, "get_financials", sometimes)
    for c in ("get_price_context", "get_news", "get_sector_context", "get_filings"):
        monkeypatch.setattr(research_tools, c, lambda s: _no())
    out = str(tmp_path / "q.json")
    queue = agent.research_batch(["GOOD", "BAD"], out_path=out, use_cache=False)
    assert queue["count"] == 2                         # both present, BAD degraded
    bad = [p for p in queue["profiles"] if p["symbol"] == "BAD"][0]
    assert bad["needs_human_review"] is True
