"""Network-free tests for the AI narration layer (NVIDIA NIM) and its wiring.

Every test stubs ``nvidia_nim`` so nothing here touches the network or needs a
real API key. The point is to verify grounding-plumbing, JSON parsing, and the
fail-safe fallback behaviour — never to call the live model.
"""

import json
import types

import pytest

import ai_insights


@pytest.fixture(autouse=True)
def _reset_available_cache(monkeypatch):
    monkeypatch.setattr(ai_insights, "_available_cache", None, raising=False)
    yield


def _patch_nim(monkeypatch, *, available=True, reply=""):
    import nvidia_nim
    monkeypatch.setattr(nvidia_nim, "is_available", lambda: available)

    def _chat(prompt, system="", max_tokens=400, temperature=0.2, model=None):
        return reply

    def _chat_fast(prompt, **kw):
        return reply

    monkeypatch.setattr(nvidia_nim, "chat", _chat)
    monkeypatch.setattr(nvidia_nim, "chat_fast", _chat_fast)


# ── availability ────────────────────────────────────────────────────────────────
def test_available_true_and_false(monkeypatch):
    _patch_nim(monkeypatch, available=True)
    assert ai_insights.available(force=True) is True
    _patch_nim(monkeypatch, available=False)
    assert ai_insights.available(force=True) is False


def test_functions_noop_when_unavailable(monkeypatch):
    _patch_nim(monkeypatch, available=False, reply="whatever")
    assert ai_insights.narrate_candidates([{"symbol": "AAA"}]) == {}
    assert ai_insights.executive_summary("Market is BULL.") is None
    assert ai_insights.explain_stock("AAA", {"roce_pct": 20}) is None
    assert ai_insights.summarize("facts", "summarise") is None


# ── JSON extraction ──────────────────────────────────────────────────────────────
def test_first_json_variants():
    assert ai_insights._first_json('[{"a":1}]') == [{"a": 1}]
    assert ai_insights._first_json('{"a":1}') == {"a": 1}
    assert ai_insights._first_json('```json\n[{"a":1}]\n```') == [{"a": 1}]
    assert ai_insights._first_json("prose then [1,2] tail") == [1, 2]
    assert ai_insights._first_json("no json here") is None
    assert ai_insights._first_json("") is None


# ── shortlist narration ──────────────────────────────────────────────────────────
def test_narrate_candidates_parses_array(monkeypatch):
    reply = json.dumps([
        {"symbol": "AAA", "thesis": "Defence order pipeline expanding.",
         "main_risk": "execution delays"},
        {"symbol": "bbb", "thesis": "Margins expanding on operating leverage.",
         "main_risk": "raw-material cost"},
    ])
    _patch_nim(monkeypatch, available=True, reply=reply)
    out = ai_insights.narrate_candidates([{"symbol": "AAA"}, {"symbol": "BBB"}])
    assert out["AAA"]["thesis"].startswith("Defence")
    assert out["BBB"]["main_risk"] == "raw-material cost"  # symbol upper-cased


def test_narrate_candidates_bad_json_falls_back(monkeypatch):
    _patch_nim(monkeypatch, available=True, reply="sorry, I cannot help")
    assert ai_insights.narrate_candidates([{"symbol": "AAA"}]) == {}


def test_narrate_candidates_empty_input(monkeypatch):
    _patch_nim(monkeypatch, available=True, reply="[]")
    assert ai_insights.narrate_candidates([]) == {}


# ── executive summary + explain ──────────────────────────────────────────────────
def test_executive_summary_and_explain(monkeypatch):
    _patch_nim(monkeypatch, available=True, reply="Clean natural summary.")
    assert ai_insights.executive_summary("Market is BULL. Deploy 50%.") == "Clean natural summary."
    assert ai_insights.executive_summary("") is None  # empty input guarded
    assert ai_insights.explain_stock("AAA", {"roce_pct": 22}) == "Clean natural summary."
    assert ai_insights.explain_stock("AAA", {}) is None  # no metrics guarded


# ── pipeline wiring: apply_ai_narration never touches score/rank ──────────────────
def _fake_profile():
    return types.SimpleNamespace(
        primary_theme="Defence", secondary_themes=[], sector="Industrials",
        company_name="Acme Defence Ltd", radar_classification="ACCELERATING",
        why_on_radar="Revenue +34%, margins expanding, low debt.",
        active_transformations=[
            types.SimpleNamespace(direction="POSITIVE",
                                  narrative="Revenue accelerating for 3 years",
                                  label="REVENUE_ACCELERATION"),
        ],
        top_risks=["Valuation rich", "Client concentration"],
        market_cap_cr=4200.0, multibagger_radar_score=71,
    )


def test_candidate_facts_extracts_grounding():
    import multibagger_pipeline as mp
    facts = mp._candidate_facts(_fake_profile())
    assert facts["theme"] == "Defence"
    assert facts["classification"] == "Accelerating"
    assert "Revenue" in facts["evidence"]
    assert facts["transformations"] and "accelerating" in facts["transformations"][0].lower()
    assert "score" not in facts  # numeric score must NOT be fed to the narrator


def test_apply_ai_narration_replaces_text_only(monkeypatch):
    import multibagger_pipeline as mp

    result = types.SimpleNamespace(shortlist=[
        types.SimpleNamespace(symbol="AAA", profile=_fake_profile(), notes=[]),
    ])
    rows = [{"symbol": "AAA", "thesis": "template thesis",
             "main_risk": "template risk", "thesis_source": "template", "score": 71}]

    monkeypatch.setattr(ai_insights, "available", lambda force=False: True)
    monkeypatch.setattr(ai_insights, "narrate_candidates",
                        lambda cards, **kw: {"AAA": {"thesis": "AI thesis",
                                                    "main_risk": "AI risk"}})
    notes = []
    n = mp.apply_ai_narration(result, rows, notes)
    assert n == 1
    assert rows[0]["thesis"] == "AI thesis"
    assert rows[0]["main_risk"] == "AI risk"
    assert rows[0]["thesis_source"] == "ai"
    assert rows[0]["score"] == 71          # score untouched
    assert notes and "NVIDIA NIM" in notes[0]


def test_apply_ai_narration_unavailable_leaves_rows(monkeypatch):
    import multibagger_pipeline as mp

    result = types.SimpleNamespace(shortlist=[
        types.SimpleNamespace(symbol="AAA", profile=_fake_profile(), notes=[]),
    ])
    rows = [{"symbol": "AAA", "thesis": "template thesis",
             "main_risk": "template risk", "thesis_source": "template", "score": 71}]

    monkeypatch.setattr(ai_insights, "available", lambda force=False: False)
    notes = []
    n = mp.apply_ai_narration(result, rows, notes)
    assert n == 0
    assert rows[0]["thesis"] == "template thesis"   # unchanged
    assert rows[0]["thesis_source"] == "template"
