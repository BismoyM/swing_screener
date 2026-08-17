"""
Tests for the morning-brief Kronos embedding (daily_engine.report.render_kronos_html
and daily_engine.morning_kronos.build_kronos_section_html).

Everything runs offline — the Kronos torch subprocess and market data are never
touched; the pipeline is monkeypatched where a run is exercised.
"""
from daily_engine import report, morning_kronos


def _krec(symbol, state, score, probs=(0.9, 1.0, 1.0), our=(27, "NONE"),
          vivek="HOLD", category="KRONOS ONLY"):
    by_h = {}
    for h, p in zip((5, 10, 20), probs):
        by_h[h] = {"prob_up": p, "exp_move_pct": (p - 0.5) * 20}
    return {
        "symbol": symbol, "in_kronos": True, "vivek": vivek, "category": category,
        "our": {"score": our[0], "state": our[1]},
        "kronos": {"state": state, "score": score, "by_h": by_h},
    }


def test_render_kronos_html_lists_discoveries():
    ctx = {"ranked": [
        _krec("TCS", "FAVORABLE", 0.97, category="KRONOS ONLY"),
        _krec("INFY", "FAVORABLE", 0.9, our=(74, "STRONG"), category="KRONOS + OUR"),
        {"symbol": "ZZZ", "in_kronos": False, "kronos": {}},  # excluded (not in_kronos)
    ]}
    html = report.render_kronos_html(ctx)
    assert "KRONOS DISCOVERIES (2)" in html          # only the two in_kronos recs
    assert "TCS" in html and "INFY" in html and "ZZZ" not in html
    assert "FAVORABLE" in html
    assert "5D" in html and "20D" in html            # horizon line rendered
    # highest kronos score ranked first
    assert html.index("TCS") < html.index("INFY")
    # guardrail framing is present
    assert "never affects any score" in html
    assert "Not a multibagger predictor" in html


def test_render_kronos_html_empty_when_no_discoveries():
    assert report.render_kronos_html({"ranked": []}) == ""
    assert report.render_kronos_html({"ranked": [{"symbol": "X", "in_kronos": False}]}) == ""


def test_render_kronos_html_unavailable_note():
    html = report.render_kronos_html({"ranked": [], "kronos_available": False})
    assert "unavailable" in html.lower()


def test_build_section_disabled_via_env(monkeypatch):
    monkeypatch.setenv("MORNING_KRONOS_ENABLED", "0")
    assert morning_kronos.build_kronos_section_html() == ""


def test_build_section_is_fail_safe(monkeypatch):
    monkeypatch.setenv("MORNING_KRONOS_ENABLED", "1")

    def _boom(*a, **k):
        raise RuntimeError("kronos exploded")

    monkeypatch.setattr("daily_engine.pipeline.run", _boom)
    out = morning_kronos.build_kronos_section_html()   # must NOT raise
    assert isinstance(out, str)
    assert "Kronos" in out and "unavailable" in out.lower()


def test_build_section_happy_path(monkeypatch):
    monkeypatch.setenv("MORNING_KRONOS_ENABLED", "1")
    fake_ctx = {"ranked": [_krec("TCS", "FAVORABLE", 0.97)], "kronos_available": True}
    monkeypatch.setattr("daily_engine.pipeline.run", lambda *a, **k: fake_ctx)
    html = morning_kronos.build_kronos_section_html()
    assert "KRONOS DISCOVERIES (1)" in html
    assert "TCS" in html and "FAVORABLE" in html
