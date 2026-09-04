"""Tests for news-driven stock discovery: resolver, feed and picks.

No network. The RSS fetch is always mocked -- a test suite that reaches the
internet is a test suite that fails on a train.
"""

import sqlite3
from datetime import datetime, timedelta, timezone

import pandas as pd
import pytest

import news_feed as NF
import news_picks as NP
import news_resolve as NR


# ── resolver ────────────────────────────────────────────────────────────────

@pytest.fixture
def names():
    """A small name table shaped like the real EQUITY_L.csv."""
    return NR.load_names()


def test_explicit_ticker_beats_everything(names):
    hits = NR.resolve("NSE: CEIGALL wins a road order", names)
    assert hits[0][0] == "CEIGALL"
    assert hits[0][1] == NR.CONF_TICKER


def test_longest_name_wins_over_shorter_competitor(names):
    """The motivating case: 'Reliance Power' must not be filed under
    RELIANCE. Both are real registered names and one contains the other."""
    assert NR.best_symbol("Reliance Power arm wins order", names) == "RPOWER"
    assert NR.best_symbol("Reliance Industries Q1 profit rises", names) == "RELIANCE"


def test_index_only_headline_resolves_to_nothing(names):
    """'Sensex' and 'Nifty' are not tradeable symbols here. A guess would put
    an arbitrary stock on the candidate list."""
    assert NR.resolve("Sensex, Nifty close higher on global cues", names) == []


def test_ambiguous_name_needs_a_company_cue(names):
    """'BSE' is both an exchange and a listed company."""
    assert NR.best_symbol("BSE shares rally 5% on volume growth", names) == "BSE"
    assert NR.best_symbol("Sensex on the BSE closed higher", names) != "BSE"
    assert NR.best_symbol("Company listed on BSE today", names) != "BSE"


def test_empty_and_none_text_are_survived(names):
    assert NR.resolve("", names) == []
    assert NR.resolve(None, names) == []
    assert NR.best_symbol("", names) is None


def test_resolution_is_case_insensitive(names):
    assert NR.best_symbol("ceigall india share price", names) == "CEIGALL"


def test_name_table_loads_and_is_normalised():
    table = NR.load_names()
    assert len(table) > 1000
    assert all(k == k.lower() for k in table)
    assert all(v == v.upper() for v in table.values())


def test_corporate_suffixes_are_stripped():
    assert NR._strip_suffix("reliance industries limited") == "reliance industries"
    # Stripping repeats, so stacked corporate forms all come off.
    assert NR._strip_suffix("some company ltd") == "some"
    assert NR._strip_suffix("bombay burmah trading corporation ltd") == "bombay burmah trading"


def test_no_name_normalises_to_empty_and_matches_everything():
    """An empty key would be a substring of every headline and would attach a
    symbol to unrelated news."""
    table = NR.load_names()
    assert "" not in table
    assert all(k.strip() for k in table)


def test_short_tickers_do_not_hijack_unrelated_headlines():
    """Names like ACC and DLF are short enough to appear by accident."""
    table = NR.load_names()
    assert NR.resolve("Markets open flat on Tuesday morning", table) == []


# ── catalyst classification ─────────────────────────────────────────────────

def test_keyword_inside_a_longer_word_does_not_match():
    """Substring matching read 'Border tensions' and 'reorder' as order wins,
    which would put an unrelated stock on a catalyst list."""
    assert NF.classify_catalyst("Border tensions escalate for defence stocks") is None
    assert NF.classify_catalyst("Company announces reorder of inventory") is None


@pytest.mark.parametrize("headline,expected", [
    ("L&T bags Rs 5000 crore order from NHAI", "ORDER_WIN"),
    ("Infosys Q1 results beat estimates, profit up", "EARNINGS"),
    ("Brokerage raises target price on HDFC Bank", "UPGRADE"),
    ("Analyst cut target on the stock, sell rating", "DOWNGRADE"),
    ("Board approves dividend and buyback", "CORP_ACTION"),
    ("SEBI probe into fraud at the company", "REGULATORY"),
    ("Stock hits 52 week high on volumes", "PRICE_ACTION"),
    ("Company announces capex for a new plant", "EXPANSION"),
])
def test_catalyst_classification(headline, expected):
    assert NF.classify_catalyst(headline) == expected


def test_unclassifiable_headline_returns_none():
    assert NF.classify_catalyst("Markets open flat on Tuesday") is None


def test_multi_word_phrases_still_match():
    assert NF.classify_catalyst("Brokerage sets a new target price") == "UPGRADE"


# ── freshness ───────────────────────────────────────────────────────────────

def test_recent_item_is_fresh():
    now = datetime.now(timezone.utc)
    assert NF.is_fresh(now - timedelta(hours=2), now=now)


def test_old_item_is_not_fresh():
    now = datetime.now(timezone.utc)
    assert not NF.is_fresh(now - timedelta(days=30), now=now)


def test_undated_item_is_kept():
    """Feeds routinely omit a date. Dropping undated items throws away real
    news; only a date that is provably old is a reason to discard."""
    assert NF.is_fresh(None)


def test_parse_published_handles_rfc822_and_garbage():
    assert NF.parse_published("Mon, 01 Sep 2026 10:30:00 GMT") is not None
    assert NF.parse_published("not a date") is None
    assert NF.parse_published(None) is None


# ── sweep, with the network mocked ──────────────────────────────────────────

class _Item:
    """Shaped like the article objects the feed client yields. The date
    attribute must be `published_at` -- reading the wrong name silently makes
    every item look undated, which the pipeline then keeps as fresh."""

    def __init__(self, title, url="http://x/1", published_at=None):
        self.title = title
        self.url = url
        self.source = "test"
        self.published_at = published_at or datetime.now(timezone.utc).strftime(
            "%a, %d %b %Y %H:%M:%S GMT")


def test_sweep_stores_and_resolves(monkeypatch, tmp_path):
    db = str(tmp_path / "n.db")
    monkeypatch.setattr(NF, "_fetch", lambda q, m: [
        _Item("Ceigall India bags Rs 5300 crore order from REC"),
        _Item("Infosys Q1 results beat estimates"),
    ])
    out = NF.sweep(queries=("test",), db_path=db)
    assert out["error"] is None
    assert out["fetched"] == 2
    assert out["stored"] == 2
    assert out["resolved"] >= 1

    rows = NF.get_recent(hours=24, db_path=db)
    assert rows
    assert any(r["catalyst"] == "ORDER_WIN" for r in rows)


def test_duplicate_headlines_are_stored_once(monkeypatch, tmp_path):
    db = str(tmp_path / "n.db")
    monkeypatch.setattr(NF, "_fetch", lambda q, m: [
        _Item("Ceigall India bags Rs 5300 crore order"),
        _Item("Ceigall India bags Rs 5300 crore order"),
    ])
    out = NF.sweep(queries=("a",), db_path=db)
    assert out["stored"] == 1


def test_stale_items_are_dropped(monkeypatch, tmp_path):
    db = str(tmp_path / "n.db")
    old = (datetime.now(timezone.utc) - timedelta(days=200)).strftime(
        "%a, %d %b %Y %H:%M:%S GMT")
    monkeypatch.setattr(NF, "_fetch", lambda q, m: [
        _Item("Ancient headline about an order win", published_at=old)])
    out = NF.sweep(queries=("a",), db_path=db)
    assert out["stale_dropped"] == 1
    assert out["stored"] == 0


def test_a_broken_feed_reports_an_error_not_a_quiet_day(monkeypatch, tmp_path):
    """A silent zero is indistinguishable from 'no news today', which is how a
    dead feed goes unnoticed for weeks."""
    db = str(tmp_path / "n.db")

    def _boom(q, m):
        raise RuntimeError("feed down")

    monkeypatch.setattr(NF, "_fetch", _boom)
    out = NF.sweep(queries=("a",), db_path=db)
    assert out["fetched"] == 0
    assert out["error"] is not None


def test_recency_operator_is_applied_to_queries(monkeypatch, tmp_path):
    """Google News relevance-ranks rather than date-ranks and will happily
    return months-old items; the operator fixes it at source."""
    seen = []
    monkeypatch.setattr(NF, "_fetch", lambda q, m: seen.append(q) or [])
    NF.sweep(queries=("order win",), db_path=str(tmp_path / "n.db"))
    assert seen and NF.RECENCY_OPERATOR in seen[0]


def test_get_recent_returns_empty_on_a_missing_db():
    assert NF.get_recent(db_path="/nonexistent/dir/none.db") == []


def test_symbols_in_news_filters_low_confidence(tmp_path):
    db = str(tmp_path / "n.db")
    conn = NF._connect(db)
    now = datetime.now(timezone.utc).isoformat()
    conn.execute(
        "INSERT INTO news_items (fingerprint, title, url, symbol, confidence, "
        "fetched_at) VALUES (?,?,?,?,?,?)",
        ("a", "strong", "u1", "AAA", 1.0, now))
    conn.execute(
        "INSERT INTO news_items (fingerprint, title, url, symbol, confidence, "
        "fetched_at) VALUES (?,?,?,?,?,?)",
        ("b", "weak", "u2", "BBB", 0.5, now))
    conn.commit()
    conn.close()
    out = NF.symbols_in_news(hours=24, min_confidence=0.8, db_path=db)
    assert "AAA" in out and "BBB" not in out


# ── picks ───────────────────────────────────────────────────────────────────

def _item(title, catalyst=None, sentiment="neutral"):
    return {"title": title, "url": "http://x", "catalyst": catalyst,
            "sentiment": sentiment}


def test_hard_catalyst_outranks_price_commentary():
    """'Stock jumps 10%' describes a move that already happened -- ranking it
    alongside an order win is how a retail workflow buys tops."""
    news = {
        "AAA": [_item("bags order", "ORDER_WIN", "positive")],
        "BBB": [_item("stock jumps 10%", "PRICE_ACTION", "positive")],
    }
    picks = NP.get_news_picks(news_map=news, with_technicals=False)["picks"]
    assert [p["symbol"] for p in picks] == ["AAA", "BBB"]


def test_repeated_coverage_of_one_story_cannot_dominate():
    """Syndication means one wire story appears many times."""
    news = {
        "MANY": [_item("stock jumps", "PRICE_ACTION", "positive")] * 8,
        "ONE": [_item("bags order", "ORDER_WIN", "positive")],
    }
    picks = NP.get_news_picks(news_map=news, with_technicals=False)["picks"]
    assert picks[0]["symbol"] == "ONE"
    assert picks[1]["coverage_bonus"] <= NP.MAX_COVERAGE_BONUS


def test_best_catalyst_wins_not_the_sum():
    news = {"AAA": [_item("t", "ORDER_WIN", "positive"),
                    _item("t2", "PRICE_ACTION", "positive")]}
    pick = NP.get_news_picks(news_map=news, with_technicals=False)["picks"][0]
    assert pick["catalyst"] == "ORDER_WIN"


def test_sentiment_is_the_majority_not_the_first_item():
    news = {"AAA": [_item("a", "EARNINGS", "negative"),
                    _item("b", "EARNINGS", "negative"),
                    _item("c", "EARNINGS", "positive")]}
    pick = NP.get_news_picks(news_map=news, with_technicals=False)["picks"][0]
    assert pick["sentiment"] == "negative"


def test_empty_news_is_not_an_error():
    out = NP.get_news_picks(news_map={}, with_technicals=False)
    assert out["picks"] == []
    assert out["error"] is None


def test_feed_failure_propagates_as_an_error(monkeypatch):
    import news_feed
    monkeypatch.setattr(news_feed, "symbols_in_news",
                        lambda **k: (_ for _ in ()).throw(RuntimeError("db gone")))
    out = NP.get_news_picks()
    assert out["error"] is not None and "db gone" in out["error"]
    assert out["picks"] == []


def test_limit_is_respected():
    news = {"S%02d" % i: [_item("t", "EARNINGS", "positive")] for i in range(40)}
    out = NP.get_news_picks(news_map=news, with_technicals=False, limit=5)
    assert len(out["picks"]) == 5
    assert out["symbols_in_news"] == 40


# ── picks: technical cross-check ────────────────────────────────────────────

def _frame(bars=120, close=100.0, volume=1000, trend_up=True):
    idx = pd.date_range("2025-01-01", periods=bars, freq="D")
    base = [50.0 + (i * 0.5 if trend_up else -i * 0.2) for i in range(bars)]
    df = pd.DataFrame({
        "Open": base, "High": [b * 1.01 for b in base],
        "Low": [b * 0.99 for b in base], "Close": base,
        "Volume": [volume] * bars,
    }, index=idx)
    df.iloc[-1, df.columns.get_loc("Close")] = close
    return df


def test_volume_surge_raises_the_score():
    news = {"AAA": [_item("bags order", "ORDER_WIN", "positive")]}
    quiet = _frame(volume=1000)
    loud = _frame(volume=1000)
    loud.iloc[-1, loud.columns.get_loc("Volume")] = 5000

    a = NP.get_news_picks(news_map=news, price_data={"AAA": quiet})["picks"][0]
    b = NP.get_news_picks(news_map=news, price_data={"AAA": loud})["picks"][0]
    assert b["total_score"] > a["total_score"]


def test_missing_technicals_are_reported_not_assumed_good():
    news = {"AAA": [_item("bags order", "ORDER_WIN", "positive")]}
    out = NP.get_news_picks(news_map=news, price_data={})
    pick = out["picks"][0]
    assert pick["tech_note"] == "insufficient history"
    assert pick["vol_ratio"] is None
    assert pick["tech_bonus"] == 0
    # The candidate survives -- absent technicals must not delete the news.
    assert pick["symbol"] == "AAA"


def test_short_history_is_reported_not_dropped():
    news = {"AAA": [_item("bags order", "ORDER_WIN", "positive")]}
    out = NP.get_news_picks(news_map=news, price_data={"AAA": _frame(bars=10)})
    assert out["picks"][0]["tech_note"] == "insufficient history"


def test_extended_rsi_is_penalised():
    """Buying after the move is the standard news-trading mistake."""
    news = {"AAA": [_item("bags order", "ORDER_WIN", "positive")]}
    normal = _frame(close=100.0)
    spiked = _frame(close=100.0)
    # a long unbroken advance drives RSI toward 100
    spiked["Close"] = [50.0 + i for i in range(len(spiked))]
    a = NP.get_news_picks(news_map=news, price_data={"AAA": normal})["picks"][0]
    b = NP.get_news_picks(news_map=news, price_data={"AAA": spiked})["picks"][0]
    if b["rsi"] is not None and b["rsi"] >= 80:
        assert b["tech_bonus"] <= a["tech_bonus"]


def test_partial_session_uses_the_last_closed_volume():
    """Mid-session the final bar is a part-day count; left alone the volume
    bonus can never fire."""
    news = {"S%d" % i: [_item("t", "ORDER_WIN", "positive")] for i in range(8)}
    data = {}
    for i in range(8):
        df = _frame(volume=1000)
        df.iloc[-1, df.columns.get_loc("Volume")] = 10      # unfinished day
        df.iloc[-2, df.columns.get_loc("Volume")] = 4000    # real surge
        data["S%d" % i] = df
    out = NP.get_news_picks(news_map=news, price_data=data)
    assert out["session_partial"] is True
    assert out["picks"][0]["vol_ratio"] > 1.5


def test_technicals_never_outrank_the_catalyst():
    """Technicals order the news list; they do not decide what is on it."""
    news = {
        "STRONG": [_item("bags order", "ORDER_WIN", "positive")],
        "WEAK": [_item("stock jumps", "PRICE_ACTION", "neutral")],
    }
    loud = _frame(volume=1000)
    loud.iloc[-1, loud.columns.get_loc("Volume")] = 20000
    out = NP.get_news_picks(news_map=news,
                            price_data={"WEAK": loud, "STRONG": _frame()})
    assert out["picks"][0]["symbol"] == "STRONG"


# ── output contract ─────────────────────────────────────────────────────────

def test_picks_carry_the_keys_the_brief_renders():
    news = {"AAA": [_item("bags order", "ORDER_WIN", "positive")]}
    pick = NP.get_news_picks(news_map=news, with_technicals=False)["picks"][0]
    for key in ("symbol", "news_score", "total_score", "catalyst", "sentiment",
                "mentions", "headline", "url", "tech_bonus"):
        assert key in pick


def test_format_picks_is_plain_text_and_carries_the_disclaimer():
    news = {"AAA": [_item("bags a big order", "ORDER_WIN", "positive")]}
    text = NP.format_picks(NP.get_news_picks(news_map=news, with_technicals=False))
    assert "AAA" in text
    assert "not entry signals" in text
    assert "<" not in text


def test_format_picks_reports_an_error_rather_than_an_empty_list():
    text = NP.format_picks({"error": "feed down", "picks": []})
    assert "feed down" in text


def test_format_picks_handles_no_news():
    text = NP.format_picks({"picks": [], "hours": 24, "symbols_in_news": 0})
    assert "No stocks surfaced" in text


def test_no_pick_key_reads_as_a_trading_instruction():
    news = {"AAA": [_item("bags order", "ORDER_WIN", "positive")]}
    pick = NP.get_news_picks(news_map=news, with_technicals=False)["picks"][0]
    for banned in ("entry", "stop", "target", "shares", "size", "action", "buy"):
        assert banned not in pick
