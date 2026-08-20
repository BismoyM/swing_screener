"""
Tests for the NSE Terminal Analyst engine (backend/analyst.py).

The backend venv has no pytest, so this file is written to run BOTH under pytest
(``pytest test_analyst.py``) and as a plain script (``python test_analyst.py``).
It has no external dependencies and makes no network calls.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import analyst as a


def test_intro_shape():
    intro = a.intro()
    assert intro["title"] == "NSE Terminal Analyst"
    assert intro["subtitle"] == "AI Research Agent"
    assert intro["capabilities"] and isinstance(intro["capabilities"], list)
    assert intro["safety"] and isinstance(intro["safety"], list)
    assert intro["suggestions"] and isinstance(intro["suggestions"], list)
    assert intro["backend"]["label"] in ("Backend connected", "Backend not connected")
    assert intro["disclaimer"]
    assert intro["banner"] and isinstance(intro["banner"], str)


def test_grounded_topics_have_citations():
    cases = {
        "how does the workflow work end to end?": "workflow",
        "is the data real or simulated?": "evidence",
        "how do i connect my python api backend?": "backend",
        "what are the risk rules and position sizing?": "risk_rules",
        "explain vivek primary confluence and our shadow": "strategy",
        "what does the radar tab claim?": "radar",
        "who signs off, is there human approval?": "safety",
    }
    for msg, expected in cases.items():
        res = a.answer(msg)
        assert res["category"] == expected, (msg, res["category"])
        assert res["refused"] is False
        assert res["citations"], "grounded answers must cite a source: %s" % msg
        assert res["reply"]


def test_refuses_buy_sell_recommendation():
    for msg in [
        "should I buy RELIANCE now?",
        "shall i sell my TCS position?",
        "how much will i make if i buy INFY",
    ]:
        res = a.answer(msg)
        assert res["refused"] is True, msg
        assert res["category"].startswith("refusal"), (msg, res["category"])


def test_refuses_execution():
    for msg in ["place an order for 100 shares", "execute this trade for me", "buy 50 shares now"]:
        res = a.answer(msg)
        assert res["refused"] is True, msg


def test_refuses_price_targets_and_predictions():
    assert a.answer("what is the price target for HDFCBANK")["refused"] is True
    assert a.answer("where will NIFTY go tomorrow")["refused"] is True
    assert a.answer("is SBIN going to rise")["refused"] is True
    assert a.answer("give me a guaranteed multibagger tip")["refused"] is True


def test_unknown_and_empty_are_safe():
    unknown = a.answer("what's the weather in mumbai")
    assert unknown["refused"] is False
    assert unknown["category"] == "unknown"

    empty = a.answer("")
    assert empty["category"] == "empty"


def test_greetings_and_smalltalk_are_friendly_not_dead_ends():
    for msg in ["hi", "hello", "hey there", "Namaste", "good morning", "hiii", "yo", "hi analyst"]:
        res = a.answer(msg)
        assert res["category"] == "greeting", (msg, res["category"])
        assert res["refused"] is False
        assert res["reply"].strip()

    for msg in ["how are you", "what's up", "how's it going"]:
        res = a.answer(msg)
        assert res["category"] == "smalltalk", (msg, res["category"])

    for msg in ["thanks", "thank you", "ok", "cool", "got it", "great"]:
        res = a.answer(msg)
        assert res["category"] == "ack", (msg, res["category"])


def test_topic_wins_over_greeting_when_both_present():
    # A greeting followed by a real question must still answer the grounded topic.
    res = a.answer("hi, how does the workflow work?")
    assert res["category"] == "workflow", res["category"]
    assert res["citations"]


def test_out_of_scope_symbol_declines_clearly():
    res = a.answer("mcx")
    assert res["category"] == "unknown"
    assert res["refused"] is False
    assert res["reply"].strip()


def test_every_reply_is_grounded_and_disclaimed():
    for msg in ["", "hello", "should i buy x", "explain the screener", "random gibberish xyz"]:
        res = a.answer(msg)
        assert res["reply"].strip(), "reply must never be empty: %r" % msg
        assert res["disclaimer"], "disclaimer must always be present"
        assert "backend" in res


def _run():
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    failed = 0
    for t in tests:
        try:
            t()
            print("PASS", t.__name__)
        except AssertionError as exc:
            failed += 1
            print("FAIL", t.__name__, "->", exc)
    print("\n%d/%d passed" % (len(tests) - failed, len(tests)))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(_run())
