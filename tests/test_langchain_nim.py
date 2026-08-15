# tests/test_langchain_nim.py — network-free tests for the LangChain/NIM layer.
#
# No test here touches the network. The NIM model is replaced by
# langchain_core's FakeListChatModel, so the REAL LangChain chain wiring
# (prompt | model | parser) is exercised deterministically. These tests also
# assert the layer's safety contract: it never imports trading modules and never
# changes any score.

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import langchain_nim
import langchain_tools
import regression_monitor as rm


# ── fixtures ─────────────────────────────────────────────────────────────────

@pytest.fixture(autouse=True)
def _reset_available_cache():
    langchain_nim._available_cache = {}
    yield
    langchain_nim._available_cache = {}


def _fake_model(response: str):
    from langchain_core.language_models.fake_chat_models import FakeListChatModel
    return FakeListChatModel(responses=[response])


PYTEST_PASS = "........  [100%]\n426 passed, 1 warning in 78.19s (0:01:18)"
PYTEST_FAIL = (
    "FAILED tests/test_foo.py::test_bar - AssertionError: 1 != 2\n"
    "FAILED tests/test_baz.py::test_qux - KeyError: 'x'\n"
    "ERROR tests/test_err.py::test_boom - ImportError: no module named z\n"
    "3 failed, 420 passed, 1 error, 2 skipped in 12.34s"
)


# ── deterministic tool parsing ───────────────────────────────────────────────

def test_parse_pytest_summary_pass():
    s = langchain_tools.parse_pytest_summary(PYTEST_PASS)
    assert s["passed"] == 426 and s["failed"] == 0 and s["errors"] == 0
    assert s["ok"] is True
    assert s["duration_s"] == 78.19
    assert s["total"] == 426


def test_parse_pytest_summary_fail():
    s = langchain_tools.parse_pytest_summary(PYTEST_FAIL)
    assert s["failed"] == 3 and s["errors"] == 1 and s["passed"] == 420
    assert s["skipped"] == 2
    assert s["ok"] is False
    assert s["total"] == 426


def test_parse_pytest_summary_empty_is_safe():
    s = langchain_tools.parse_pytest_summary("")
    assert s["total"] == 0 and s["ok"] is False  # nothing ran


def test_extract_failures_and_error_types():
    failures = langchain_tools.extract_failures(PYTEST_FAIL)
    nodes = [f["node"] for f in failures]
    assert "tests/test_foo.py::test_bar" in nodes
    assert "tests/test_err.py::test_boom" in nodes
    assert any("AssertionError" in f["reason"] for f in failures)
    types = langchain_tools.extract_error_types(PYTEST_FAIL)
    assert types == ["AssertionError", "KeyError", "ImportError"]  # order-preserving, deduped


def test_git_facts_return_lists():
    # Read-only local git facts — shape only (no network, no repo-state assumptions).
    assert isinstance(langchain_tools.git_recent_commits(3), list)
    assert isinstance(langchain_tools.git_changed_files(), list)


def test_build_tools_names():
    names = [t.name for t in langchain_tools.build_tools()]
    assert names == [
        "parse_pytest_summary", "extract_failures", "extract_error_types",
        "git_recent_commits", "git_changed_files",
    ]


# ── availability + model adapter ─────────────────────────────────────────────

def test_available_false_without_key(monkeypatch):
    def _boom():
        raise RuntimeError("no key")
    monkeypatch.setattr(langchain_nim.nvidia_nim, "_get_key", _boom)
    assert langchain_nim.available(force=True) is False


def test_get_chat_model_none_without_key(monkeypatch):
    monkeypatch.setattr(langchain_nim.nvidia_nim, "_get_key",
                        lambda: (_ for _ in ()).throw(RuntimeError("no key")))
    assert langchain_nim.get_chat_model() is None


# ── provider selection: NIM default + GLM opt-in/fallback ────────────────────

def test_default_provider_is_nim():
    assert langchain_nim.PROVIDER_NIM == "nim"
    assert langchain_nim.resolve_provider(None) == "nim"


def test_glm_key_absent_by_default(monkeypatch):
    # No GLM key configured -> GLM is not usable and resolves back to NIM.
    monkeypatch.setattr(langchain_nim, "_get_glm_key", lambda: "")
    assert langchain_nim.available(force=True, provider="glm") is False
    assert langchain_nim.resolve_provider("glm") == "nim"


def test_resolve_provider_glm_when_keyed(monkeypatch):
    monkeypatch.setattr(langchain_nim, "_get_glm_key", lambda: "glm-secret")
    assert langchain_nim.resolve_provider("glm") == "glm"


def test_available_glm_true_when_keyed(monkeypatch):
    # available("glm") reflects the RAW requested provider (no fallback masking).
    monkeypatch.setattr(langchain_nim, "_get_glm_key", lambda: "glm-secret")
    assert langchain_nim.available(force=True, provider="glm") is True


def test_available_cache_is_per_provider(monkeypatch):
    # NIM available, GLM not — cached independently, no cross-contamination.
    monkeypatch.setattr(langchain_nim.nvidia_nim, "_get_key", lambda: "nim-key")
    monkeypatch.setattr(langchain_nim, "_get_glm_key", lambda: "")
    assert langchain_nim.available(force=True, provider="nim") is True
    assert langchain_nim.available(force=True, provider="glm") is False
    assert langchain_nim._available_cache.get("nim") is True
    assert langchain_nim._available_cache.get("glm") is False


def test_glm_provider_config_uses_glm_endpoint(monkeypatch):
    monkeypatch.setattr(langchain_nim, "_get_glm_key", lambda: "glm-secret")
    # Hermetic: pin the config so the test doesn't depend on credentials overrides.
    monkeypatch.setattr(langchain_nim, "_glm_cfg",
                        lambda: ("https://example.test/api/v1", "M-DEFAULT", "M-FAST"))
    base, key, model_id = langchain_nim._provider_config("glm", fast=False)
    assert base == "https://example.test/api/v1"
    assert key == "glm-secret"
    assert model_id == "M-DEFAULT"
    fbase, fkey, fmodel = langchain_nim._provider_config("glm", fast=True)
    assert fmodel == "M-FAST"


def test_glm_provider_config_none_without_key(monkeypatch):
    monkeypatch.setattr(langchain_nim, "_get_glm_key", lambda: "")
    assert langchain_nim._provider_config("glm", fast=False) is None


def test_get_chat_model_glm_falls_back_to_nim_without_key(monkeypatch):
    # Explicit GLM request with no GLM key must degrade to a working NIM model.
    monkeypatch.setattr(langchain_nim, "_get_glm_key", lambda: "")
    monkeypatch.setattr(langchain_nim.nvidia_nim, "_get_key", lambda: "nim-key")
    model = langchain_nim.get_chat_model(provider="glm")
    assert model is not None
    # NIM endpoint + NIM model id, not GLM.
    assert langchain_nim.GLM_BASE_URL not in str(getattr(model, "openai_api_base", ""))


def test_get_chat_model_glm_uses_glm_when_keyed(monkeypatch):
    monkeypatch.setattr(langchain_nim, "_get_glm_key", lambda: "glm-secret")
    # Hermetic: pin the config so the assertion is independent of credentials.
    monkeypatch.setattr(langchain_nim, "_glm_cfg",
                        lambda: ("https://example.test/api/v1", "M-DEFAULT", "M-FAST"))
    model = langchain_nim.get_chat_model(provider="glm")
    assert model is not None
    assert getattr(model, "model_name", "") == "M-DEFAULT"


# ── grounded chains (fake model, real chain wiring) ──────────────────────────

def test_grounded_text_with_fake_model(monkeypatch):
    monkeypatch.setattr(langchain_nim, "get_chat_model",
                        lambda **kw: _fake_model("Three tests failed; one import error."))
    out = langchain_nim.grounded_text("FACTS: 3 failed", "Summarise.")
    assert out == "Three tests failed; one import error."


def test_grounded_text_none_when_model_unavailable(monkeypatch):
    monkeypatch.setattr(langchain_nim, "get_chat_model", lambda **kw: None)
    assert langchain_nim.grounded_text("facts", "task") is None


def test_grounded_structured_parses_fake_json(monkeypatch):
    payload = (
        '{"headline": "3 tests failed after recent change", '
        '"likely_causes": ["AssertionError in test_bar"], '
        '"suspect_areas": ["tests/test_foo.py"], '
        '"suggested_checks": ["re-run test_bar in isolation"], '
        '"confidence": "medium"}'
    )
    monkeypatch.setattr(langchain_nim, "get_chat_model", lambda **kw: _fake_model(payload))
    report = langchain_nim.grounded_structured("facts", "task", rm.RootCauseReport)
    assert isinstance(report, rm.RootCauseReport)
    assert report.confidence == "medium"
    assert report.suspect_areas == ["tests/test_foo.py"]


def test_grounded_structured_none_on_bad_json(monkeypatch):
    monkeypatch.setattr(langchain_nim, "get_chat_model",
                        lambda **kw: _fake_model("this is not json at all"))
    assert langchain_nim.grounded_structured("facts", "task", rm.RootCauseReport) is None


def test_grounded_structured_none_when_unavailable(monkeypatch):
    monkeypatch.setattr(langchain_nim, "get_chat_model", lambda **kw: None)
    assert langchain_nim.grounded_structured("facts", "task", rm.RootCauseReport) is None


# ── regression_monitor orchestration ─────────────────────────────────────────

def test_analyze_deterministic_only():
    res = rm.analyze(PYTEST_FAIL, use_ai=False)
    assert res["ai_used"] is False
    assert res["ai_analysis"] is None
    assert res["deterministic_report"].startswith("REGRESSION STATUS: FAIL")
    assert res["facts"]["summary"]["failed"] == 3


def test_analyze_with_mocked_ai(monkeypatch):
    monkeypatch.setattr(langchain_nim, "available", lambda force=False: True)
    fake = rm.RootCauseReport(
        headline="3 tests failed", likely_causes=["c"], suspect_areas=["tests/test_foo.py"],
        suggested_checks=["check"], confidence="high",
    )
    monkeypatch.setattr(langchain_nim, "grounded_structured", lambda **kw: fake)
    res = rm.analyze(PYTEST_FAIL, use_ai=True)
    assert res["ai_used"] is True
    assert res["ai_analysis"]["confidence"] == "high"
    assert res["ai_analysis"]["suspect_areas"] == ["tests/test_foo.py"]


def test_analyze_ai_failure_falls_back(monkeypatch):
    monkeypatch.setattr(langchain_nim, "available", lambda force=False: True)
    monkeypatch.setattr(langchain_nim, "grounded_structured", lambda **kw: None)
    res = rm.analyze(PYTEST_FAIL, use_ai=True)
    assert res["ai_used"] is False
    assert res["ai_analysis"] is None
    assert "REGRESSION STATUS: FAIL" in res["deterministic_report"]


def test_analyze_skips_ai_when_green(monkeypatch):
    monkeypatch.setattr(langchain_nim, "available", lambda force=False: True)

    def _must_not_call(**kw):
        raise AssertionError("AI must not be called on a fully-green regression")
    monkeypatch.setattr(langchain_nim, "grounded_structured", _must_not_call)
    res = rm.analyze(PYTEST_PASS, use_ai=True)
    assert res["ai_used"] is False
    assert res["facts"]["summary"]["ok"] is True


# ── safety contract ──────────────────────────────────────────────────────────

def test_grounding_system_forbids_invention():
    sys_prompt = langchain_nim.GROUNDING_SYSTEM.lower()
    assert "only" in sys_prompt
    assert "do not invent" in sys_prompt
    assert "advice" in sys_prompt  # forbids financial advice / recommendations


def test_layer_does_not_import_trading_modules():
    # The whole point: this layer never pulls in trading/scoring logic.
    for mod in ("langchain_nim.py", "langchain_tools.py", "regression_monitor.py"):
        path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), mod)
        with open(path, "r", encoding="utf-8") as fh:
            src = fh.read()
        for banned in ("import paper_engine", "import decision_engine",
                       "import broker", "vivek_paper_runner", "MIN_SCORE"):
            assert banned not in src, "%s must not reference %s" % (mod, banned)
