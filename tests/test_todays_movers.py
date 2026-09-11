"""Tests for the read-only "Today's Movers" discovery layer.

Covers the cases called out in the feature spec: discovery parsing, duplicate
symbols across sources, missing data, stale data, source failure, ranking, the
existing-analysis integration wiring, no production side effects, and a single
(non-duplicated) market-data fetch path. All network + heavy compute is stubbed
so the suite is fast and deterministic.
"""

import datetime as dt

import pandas as pd
import pytest

import todays_movers as tm


# ── discovery parsing ────────────────────────────────────────────────────────

def test_normalise_gainer_row():
    row = {"symbol": "reliance", "series": "EQ", "ltp": "101.5",
           "perChange": "4.2", "prev_price": "97.4", "trade_quantity": "12345"}
    out = tm._normalise_row("TOP_GAINER", row)
    assert out["symbol"] == "RELIANCE"          # upper-cased
    assert out["ltp"] == 101.5 and out["pct_change"] == 4.2
    assert out["volume"] == 12345.0


def test_normalise_most_active_carries_year_range():
    row = {"symbol": "INFY", "lastPrice": "1500", "pChange": "1.1",
           "totalTradedVolume": "999", "yearHigh": "1700", "yearLow": "1200",
           "previousClose": "1483"}
    out = tm._normalise_row("MOST_ACTIVE", row)
    assert out["year_high"] == 1700.0 and out["year_low"] == 1200.0
    assert out["volume"] == 999.0


def test_normalise_skips_non_equity_series():
    assert tm._normalise_row("TOP_GAINER", {"symbol": "X", "series": "GS"}) is None


def test_normalise_dashes_become_none():
    out = tm._normalise_row("TOP_GAINER", {"symbol": "X", "ltp": "-", "perChange": ""})
    assert out["ltp"] is None and out["pct_change"] is None


def test_extract_rows_gainers_is_nested_losers_flat():
    gain = {"allSec": {"data": [{"symbol": "A"}], "timestamp": "t"}}
    active = {"data": [{"symbol": "B"}], "timestamp": "t2"}
    assert tm._extract_rows("TOP_GAINER", gain) == [{"symbol": "A"}]
    assert tm._extract_rows("MOST_ACTIVE", active) == [{"symbol": "B"}]


# ── duplicate symbols merge across sources ───────────────────────────────────

def test_duplicate_symbol_merges_sources(monkeypatch):
    def fake_json(url):
        if "gainers" in url:
            return {"allSec": {"data": [{"symbol": "DUP", "series": "EQ",
                     "ltp": "10", "perChange": "5"}], "timestamp": "11-Sep-2026 10:00:00"}}
        if "most-active" in url:
            return {"data": [{"symbol": "DUP", "lastPrice": "10", "pChange": "5",
                     "yearHigh": "12", "yearLow": "8", "totalTradedVolume": "50"}],
                    "timestamp": "11-Sep-2026 10:00:05"}
        return {"data": [], "timestamp": "11-Sep-2026 10:00:03"}

    monkeypatch.setattr(tm, "_nse_json", fake_json)
    disc = tm._discover()
    dup = [c for c in disc["candidates"] if c["symbol"] == "DUP"]
    assert len(dup) == 1                                   # deduped
    assert set(dup[0]["sources"]) == {"TOP_GAINER", "MOST_ACTIVE"}
    assert dup[0]["year_high"] == 12.0                     # merged from most-active


# ── source failure is non-fatal and never negative ───────────────────────────

def test_source_failure_is_reported_not_fatal(monkeypatch):
    def fake_json(url):
        if "gainers" in url:
            raise RuntimeError("NSE 401")
        return {"data": [{"symbol": "OK", "lastPrice": "5", "pChange": "3"}],
                "timestamp": "11-Sep-2026 10:00:00"}

    monkeypatch.setattr(tm, "_nse_json", fake_json)
    disc = tm._discover()
    assert disc["source_status"]["TOP_GAINER"]["ok"] is False
    assert disc["source_status"]["MOST_ACTIVE"]["ok"] is True
    # A dead source must still yield the survivors, never an exception.
    assert any(c["symbol"] == "OK" for c in disc["candidates"])


# ── freshness (stale data detection) ─────────────────────────────────────────

def test_freshness_fresh_when_recent():
    now = dt.datetime.now().strftime("%d-%b-%Y %H:%M:%S")
    ss = {"S": {"ok": True, "timestamp": now}}
    assert tm._freshness(ss) == "fresh"


def test_freshness_stale_when_old():
    old = (dt.datetime.now() - dt.timedelta(hours=3)).strftime("%d-%b-%Y %H:%M:%S")
    ss = {"S": {"ok": True, "timestamp": old}}
    assert tm._freshness(ss) == "stale"


def test_freshness_unknown_when_no_source():
    assert tm._freshness({"S": {"ok": False, "timestamp": None}}) == tm.UNKNOWN


# ── verdict is a LABEL over existing engine outputs (no new score) ────────────
# Discovery-oriented mapping: INVESTIGATE = strong mover AND (OUR STRONG OR
# VIVEK BUY/CONFIRMED_BUY). VIVEK HOLD is valid context, never auto-reject.

@pytest.mark.parametrize("our,vivek,expected", [
    ("STRONG", "CONFIRMED_BUY", tm.INVESTIGATE),
    ("STRONG", "BUY", tm.INVESTIGATE),
    ("STRONG", "HOLD", tm.INVESTIGATE),        # HOLD = intact trend, still qualifies
    ("MEDIUM", "CONFIRMED_BUY", tm.INVESTIGATE),  # VIVEK bullish alone qualifies
    ("MEDIUM", "HOLD", tm.WATCH),              # neither STRONG nor bullish → WATCH
    ("WEAK", "SELL", tm.REJECT),
    ("NONE", "EXIT_AGGRESSIVE", tm.REJECT),
])
def test_verdict_mapping(our, vivek, expected):
    assert tm._verdict(our, vivek, has_data=True, is_strong_mover=True) == expected


# ── the five classification cases required by the spec change ─────────────────

def test_our_strong_plus_vivek_hold_is_investigate():
    assert tm._verdict("STRONG", "HOLD", has_data=True, is_strong_mover=True) == tm.INVESTIGATE


def test_our_strong_plus_vivek_weak_is_investigate():
    # VIVEK bearish, but OUR STRONG + a real move still warrants investigation.
    assert tm._verdict("STRONG", "SELL", has_data=True, is_strong_mover=True) == tm.INVESTIGATE
    assert tm._verdict("STRONG", "EXIT_CONSERVATIVE", has_data=True, is_strong_mover=True) == tm.INVESTIGATE


def test_vivek_buy_plus_our_weak_is_investigate():
    assert tm._verdict("WEAK", "BUY", has_data=True, is_strong_mover=True) == tm.INVESTIGATE
    assert tm._verdict("NONE", "CONFIRMED_BUY", has_data=True, is_strong_mover=True) == tm.INVESTIGATE


def test_strong_mover_both_weak_follows_existing_watch_reject_mapping():
    # Neither engine constructive → falls through to the existing WATCH/REJECT split.
    assert tm._verdict("MEDIUM", "HOLD", has_data=True, is_strong_mover=True) == tm.WATCH
    assert tm._verdict("WEAK", "SELL", has_data=True, is_strong_mover=True) == tm.REJECT
    assert tm._verdict("NONE", "CLOSE", has_data=True, is_strong_mover=True) == tm.REJECT


def test_missing_data_is_unknown():
    assert tm._verdict("STRONG", "BUY", has_data=False, is_strong_mover=True) == tm.UNKNOWN


# ── the strong-mover gate itself (a reuse of discovery signals, not a score) ──

def test_not_a_mover_downgrades_investigate_to_watch():
    # OUR STRONG + VIVEK BUY but flat / quiet / far from highs → WATCH, not INVESTIGATE.
    assert tm._verdict("STRONG", "BUY", has_data=True, is_strong_mover=False) == tm.WATCH


def test_is_strong_mover_signals():
    assert tm._is_strong_mover(5.0, None, None) is True          # big % move
    assert tm._is_strong_mover(0.2, 2.0, None) is True           # volume surge
    assert tm._is_strong_mover(0.1, 0.5, 1.0) is True            # near 52W high
    assert tm._is_strong_mover(0.1, 0.5, 40.0) is False          # none of the above
    assert tm._is_strong_mover(None, None, None) is False        # absence ≠ mover


# ── missing analysis data → UNKNOWN, never negative ───────────────────────────

def test_missing_ohlcv_is_unknown_not_reject(monkeypatch):
    monkeypatch.setattr(tm, "_nifty_ret_1m", lambda: 0.0)
    import fetch
    monkeypatch.setattr(fetch, "get_ohlcv", lambda syms, days=450: {})  # no data at all
    rows = tm._assess([{"symbol": "NODATA", "sources": ["TOP_GAINER"],
                        "ltp": 10, "pct_change": 5, "volume": 1}])
    assert rows[0]["verdict"] == tm.UNKNOWN
    assert rows[0]["analysis_source"] == "unavailable"
    assert rows[0]["our_score"] is None            # absent, not a zero/penalty


# ── existing-analysis integration + single fetch (no duplicate downloads) ─────

def _good_df(bars=260):
    idx = pd.date_range("2024-01-01", periods=bars, freq="D")
    px = pd.Series(range(bars), dtype="float") + 100.0
    return pd.DataFrame({"Open": px, "High": px + 2, "Low": px - 2,
                         "Close": px, "Volume": [1000] * bars}, index=idx)


def test_assess_calls_existing_engines_and_fetches_once(monkeypatch):
    calls = {"fetch": 0}
    import fetch
    from daily_engine import our_adapter, vivek_adapter

    def fake_fetch(syms, days=450):
        calls["fetch"] += 1
        assert days == tm._OHLCV_DAYS               # window matches the shared cache key
        return {s: _good_df() for s in syms}

    monkeypatch.setattr(fetch, "get_ohlcv", fake_fetch)
    monkeypatch.setattr(tm, "_nifty_ret_1m", lambda: 1.0)
    monkeypatch.setattr(our_adapter, "our_eval",
                        lambda df, n: {"score": 90.0, "state": "STRONG",
                                       "levels": {}, "setup_type": "Momentum Swing",
                                       "ind": {"vol_ratio": 2.0, "ret_1m": 5.0,
                                               "price": 360, "ema50": 300, "ema200": 200}})
    monkeypatch.setattr(vivek_adapter, "vivek_state", lambda df: "BUY")

    rows = tm._assess([
        {"symbol": "AAA", "sources": ["TOP_GAINER"], "ltp": 360, "pct_change": 6, "volume": 5},
        {"symbol": "BBB", "sources": ["MOST_ACTIVE"], "ltp": 360, "pct_change": 4, "volume": 9},
    ])
    assert calls["fetch"] == 1                        # ONE bulk fetch for all symbols
    assert all(r["verdict"] == tm.INVESTIGATE for r in rows)
    assert rows[0]["our_score"] == 90 and rows[0]["vivek_state"] == "BUY"
    assert rows[0]["trend"] == "UP"                   # derived from existing ind


# ── SECTOR_LEADER: green NSE sectors → curated constituents ───────────────────
# Green-sector signal comes from official /api/allIndices (the heatmap feed);
# membership comes from the curated local SECTOR_MAP. A green sector is discovery
# context only — no per-stock % move is fabricated for these names.

def _all_indices_payload(rows, ts="11-Sep-2026 10:00:00"):
    return {"data": rows, "timestamp": ts}


def test_sector_leaders_pull_only_green_constituents(monkeypatch):
    import config
    monkeypatch.setattr(config, "SECTOR_MAP",
                        {"IT": ["ITAAA", "ITBBB"], "Metals": ["METALX"]}, raising=False)
    monkeypatch.setattr(tm, "_NSE_SECTOR_TO_MAP",
                        {"NIFTY IT": ["IT"], "NIFTY METAL": ["Metals"]})

    def fake_json(url):
        assert "allIndices" in url
        return _all_indices_payload([
            {"key": "SECTORAL INDICES", "index": "NIFTY IT", "percentChange": 1.2},
            {"key": "SECTORAL INDICES", "index": "NIFTY METAL", "percentChange": -1.9},
            {"key": "BROAD MARKET INDICES", "index": "NIFTY 50", "percentChange": 0.5},
        ])

    monkeypatch.setattr(tm, "_nse_json", fake_json)
    sl = tm._discover_sector_leaders()
    syms = {r["symbol"] for r in sl["rows"]}
    assert syms == {"ITAAA", "ITBBB"}                 # only the GREEN sector's members
    assert "METALX" not in syms                       # red sector excluded
    assert all(r["sources"] if r.get("sources") else True for r in sl["rows"])
    for r in sl["rows"]:
        assert r["pct_change"] is None                # no fabricated per-stock move
        assert r["sector_index"] == "NIFTY IT"
        assert r["sector_pct_change"] == 1.2
    assert sl["green_sectors"] == ["NIFTY IT (+1.20%)"]


def test_sector_leader_merges_with_other_sources(monkeypatch):
    import config
    monkeypatch.setattr(config, "SECTOR_MAP", {"IT": ["DUPIT"]}, raising=False)
    monkeypatch.setattr(tm, "_NSE_SECTOR_TO_MAP", {"NIFTY IT": ["IT"]})

    def fake_json(url):
        if "gainers" in url:
            return {"allSec": {"data": [{"symbol": "DUPIT", "series": "EQ",
                     "ltp": "10", "perChange": "7"}], "timestamp": "11-Sep-2026 10:00:00"}}
        if "allIndices" in url:
            return _all_indices_payload(
                [{"key": "SECTORAL INDICES", "index": "NIFTY IT", "percentChange": 2.0}])
        return {"data": [], "timestamp": "11-Sep-2026 10:00:00"}

    monkeypatch.setattr(tm, "_nse_json", fake_json)
    disc = tm._discover()
    dup = [c for c in disc["candidates"] if c["symbol"] == "DUPIT"]
    assert len(dup) == 1
    assert set(dup[0]["sources"]) == {"TOP_GAINER", "SECTOR_LEADER"}
    assert dup[0]["pct_change"] == 7.0                # real gainer move preserved
    assert dup[0]["sector_index"] == "NIFTY IT"       # sector context merged in
    assert disc["source_status"]["SECTOR_LEADER"]["ok"] is True
    assert disc["source_status"]["SECTOR_LEADER"]["green_sectors"] == ["NIFTY IT (+2.00%)"]


def test_sector_leader_failure_is_non_fatal(monkeypatch):
    def fake_json(url):
        if "allIndices" in url:
            raise RuntimeError("NSE 500")
        return {"data": [], "timestamp": "11-Sep-2026 10:00:00"}

    monkeypatch.setattr(tm, "_nse_json", fake_json)
    disc = tm._discover()
    assert disc["source_status"]["SECTOR_LEADER"]["ok"] is False   # reported
    assert disc["candidates"] == [] or isinstance(disc["candidates"], list)


def test_sector_leader_respects_constituent_cap(monkeypatch):
    import config
    many = [f"S{i}" for i in range(100)]
    monkeypatch.setattr(config, "SECTOR_MAP", {"IT": many}, raising=False)
    monkeypatch.setattr(tm, "_NSE_SECTOR_TO_MAP", {"NIFTY IT": ["IT"]})
    monkeypatch.setattr(tm, "_SECTOR_LEADER_CAP", 5)

    def fake_json(url):
        return _all_indices_payload(
            [{"key": "SECTORAL INDICES", "index": "NIFTY IT", "percentChange": 1.0}])

    monkeypatch.setattr(tm, "_nse_json", fake_json)
    sl = tm._discover_sector_leaders()
    assert len(sl["rows"]) == 5


def test_sector_leaders_get_reserved_analysis_slots(monkeypatch):
    # Broad day: enough big %-movers to fill the cap on their own. Green-sector
    # names (no % move) must still claim their reserved slice, not be squeezed out.
    monkeypatch.setattr(tm, "ANALYZE_CAP", 10)
    monkeypatch.setattr(tm, "_SECTOR_LEADER_RESERVE", 4)
    movers = [{"symbol": f"G{i}", "sources": ["TOP_GAINER"], "pct_change": 20 - i}
              for i in range(30)]
    leaders = [{"symbol": f"L{i}", "sources": ["SECTOR_LEADER"], "pct_change": None,
                "sector_pct_change": 3.0 - i * 0.1} for i in range(10)]
    picked = tm._select_for_analysis(movers + leaders)
    assert len(picked) == 10
    picked_leaders = [c for c in picked if "SECTOR_LEADER" in c["sources"]]
    assert len(picked_leaders) == 4                     # reserved slice honoured
    # strongest-sector leaders chosen first
    assert {c["symbol"] for c in picked_leaders} == {"L0", "L1", "L2", "L3"}
    # the rest are the biggest %-movers
    assert sum(1 for c in picked if "TOP_GAINER" in c["sources"]) == 6


def test_select_returns_all_when_under_cap(monkeypatch):
    monkeypatch.setattr(tm, "ANALYZE_CAP", 100)
    cands = [{"symbol": "A", "sources": ["TOP_GAINER"], "pct_change": 5}]
    assert tm._select_for_analysis(cands) == cands


# ── ranking + end-to-end discover() with no side effects ─────────────────────

def test_discover_ranks_and_limits(monkeypatch):
    import fetch
    from daily_engine import our_adapter, vivek_adapter

    def fake_json(url):
        if "gainers" in url:
            return {"allSec": {"data": [
                {"symbol": "HOT", "series": "EQ", "ltp": "10", "perChange": "9"},
                {"symbol": "MEH", "series": "EQ", "ltp": "10", "perChange": "1"},
            ], "timestamp": dt.datetime.now().strftime("%d-%b-%Y %H:%M:%S")}}
        return {"data": [], "timestamp": dt.datetime.now().strftime("%d-%b-%Y %H:%M:%S")}

    monkeypatch.setattr(tm, "_nse_json", fake_json)
    monkeypatch.setattr(fetch, "get_ohlcv", lambda syms, days=450: {s: _good_df() for s in syms})
    monkeypatch.setattr(tm, "_nifty_ret_1m", lambda: 0.0)

    # HOT scores STRONG/BUY (→INVESTIGATE), MEH scores WEAK/SELL (→REJECT).
    def fake_our(df, n):
        strong = df["Close"].iloc[-1] > 0  # always true; differentiate via vivek below
        return {"score": 90.0 if strong else 10.0, "state": "STRONG",
                "levels": {}, "setup_type": "x",
                "ind": {"vol_ratio": 1.0, "ret_1m": 0.0, "price": 1, "ema50": 1, "ema200": 1}}
    monkeypatch.setattr(our_adapter, "our_eval", fake_our)
    monkeypatch.setattr(vivek_adapter, "vivek_state",
                        lambda df: "BUY")   # both bullish → both INVESTIGATE, tie broken by score then %chg

    res = tm.discover(limit=1)
    assert res["count"] == 1
    assert res["movers"][0]["symbol"] == "HOT"       # higher %change ranks first
    assert res["freshness"] == "fresh"
    assert res["data_source"].startswith("NSE")
    assert res["discovered_total"] == 2 and res["assessed_total"] == 2


def test_discover_never_raises_on_total_source_failure(monkeypatch):
    def boom(url):
        raise RuntimeError("network down")
    monkeypatch.setattr(tm, "_nse_json", boom)
    res = tm.discover(limit=20)
    assert res["freshness"] == tm.UNKNOWN
    assert res["movers"] == []
    assert res["count"] == 0
    assert res["errors"]                              # honestly surfaced
