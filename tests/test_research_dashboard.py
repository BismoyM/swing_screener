# tests/test_research_dashboard.py — network-free tests for the Research Agent
# dashboard (tab_research_agent.py).
#
# Covers the pure data layer (load/summarise/filter/sign-off IO over temp dirs)
# and a headless Streamlit render smoke test via streamlit.testing AppTest.
# No network, no NIM, no real profiles required.

import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


@pytest.fixture
def temp_paths(tmp_path, monkeypatch):
    pdir = tmp_path / "profiles"
    monkeypatch.setenv("RESEARCH_PROFILE_DIR", str(pdir))
    monkeypatch.setenv("RESEARCH_QUEUE_PATH", str(tmp_path / "research_queue.json"))
    monkeypatch.setenv("RESEARCH_SIGNOFF_PATH", str(tmp_path / "research_signoff.json"))
    import importlib
    import tab_research_agent as t
    importlib.reload(t)   # pick up env each test
    return t, tmp_path


def test_load_profiles_empty(temp_paths):
    t, _ = temp_paths
    assert t.load_profiles() == []


def test_write_and_load_sample_profiles(temp_paths):
    t, _ = temp_paths
    n = t.write_sample_profiles()
    assert n == 3
    profs = t.load_profiles()
    syms = {p["symbol"] for p in profs}
    assert syms == {"DIXON", "CDSL", "IRFC"}
    # sorted by ts_score desc
    scores = [p["ts_score"] for p in profs]
    assert scores == sorted(scores, reverse=True)


def test_load_profiles_dedups_by_generated_at(temp_paths):
    t, tmp_path = temp_paths
    pdir = tmp_path / "profiles"
    pdir.mkdir(parents=True, exist_ok=True)
    old = {"symbol": "FOO", "ts_score": 20, "generated_at": "2020-01-01T00:00:00+00:00"}
    new = {"symbol": "FOO", "ts_score": 80, "generated_at": "2026-01-01T00:00:00+00:00"}
    (pdir / "FOO_old.json").write_text(json.dumps(old))
    (pdir / "FOO_new.json").write_text(json.dumps(new))
    profs = t.load_profiles()
    assert len(profs) == 1
    assert profs[0]["ts_score"] == 80   # newest wins


def test_load_profiles_reads_research_queue(temp_paths):
    t, tmp_path = temp_paths
    queue = {"count": 2, "profiles": [
        {"symbol": "AAA", "ts_score": 60, "generated_at": "2026-01-01T00:00:00+00:00"},
        {"symbol": "BBB", "ts_score": 30, "generated_at": "2026-01-01T00:00:00+00:00"},
    ]}
    (tmp_path / "research_queue.json").write_text(json.dumps(queue))
    profs = t.load_profiles()
    assert {p["symbol"] for p in profs} == {"AAA", "BBB"}


def test_summarize_profiles(temp_paths):
    t, _ = temp_paths
    t.write_sample_profiles()
    profs = t.load_profiles()
    s = t.summarize_profiles(profs, {})
    assert s["total"] == 3
    assert s["ready"] == 1          # only DIXON (2 unknowns)
    assert s["needs_review"] == 3   # all three need review
    assert s["signed_off"] == 0


def test_signoff_roundtrip_and_count(temp_paths):
    t, _ = temp_paths
    t.write_sample_profiles()
    profs = t.load_profiles()
    t.save_signoff("DIXON", "approved", note="strong")
    t.save_signoff("CDSL", "rejected", note="declining")
    so = t.load_signoffs()
    assert so["DIXON"]["decision"] == "approved"
    assert so["DIXON"]["note"] == "strong"
    assert so["CDSL"]["decision"] == "rejected"
    assert t.summarize_profiles(profs, so)["signed_off"] == 2
    # pending does not count as signed off
    t.save_signoff("IRFC", "pending")
    assert t.summarize_profiles(profs, t.load_signoffs())["signed_off"] == 2


def test_filter_modes(temp_paths):
    t, _ = temp_paths
    t.write_sample_profiles()
    profs = t.load_profiles()
    assert {p["symbol"] for p in t.filter_profiles(profs, "All")} == {"DIXON", "CDSL", "IRFC"}
    assert {p["symbol"] for p in t.filter_profiles(profs, "Ready for Conviction V2")} == {"DIXON"}
    assert {p["symbol"] for p in t.filter_profiles(profs, "High conviction (TS≥60)")} == {"DIXON"}
    assert {p["symbol"] for p in t.filter_profiles(profs, "Needs sign-off")} == {"DIXON", "CDSL", "IRFC"}


def test_dashboard_writes_nothing_to_profiles_on_signoff(temp_paths):
    """Sign-off must only touch the sidecar file, never the research profiles."""
    t, tmp_path = temp_paths
    t.write_sample_profiles()
    before = (tmp_path / "profiles" / "DIXON.json").read_text()
    t.save_signoff("DIXON", "approved")
    after = (tmp_path / "profiles" / "DIXON.json").read_text()
    assert before == after   # profile JSON untouched


# ── headless Streamlit render smoke ──────────────────────────────────────────

def test_apptest_renders_empty_state(temp_paths):
    t, _ = temp_paths
    AppTest = pytest.importorskip("streamlit.testing.v1").AppTest
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "tab_research_agent.py")
    at = AppTest.from_file(path, default_timeout=30).run()
    assert not at.exception
    blob = "\n".join(m.value for m in at.markdown) + "\n".join(s.value for s in at.subheader)
    assert "Multibagger Research Agent" in blob


def test_apptest_renders_populated(temp_paths):
    t, _ = temp_paths
    t.write_sample_profiles()
    AppTest = pytest.importorskip("streamlit.testing.v1").AppTest
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "tab_research_agent.py")
    at = AppTest.from_file(path, default_timeout=30).run()
    assert not at.exception
    labels = [m.label for m in at.metric]
    assert "Candidates" in labels
    # the high-conviction DIXON card should be present as an expander
    assert any("DIXON" in str(e.label) for e in at.expander)
