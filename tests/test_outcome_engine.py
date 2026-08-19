"""Network-free tests for the forward-validation (outcome) engine.

Covers outcome_store.py + outcome_tracker.py + outcome_report.py. All providers
are mocked, so there is zero network / scoring dependency. Explicitly exercises the
five edge cases called out in the spec:

  1. threshold classification   (+30/+50/+100/+200/+300%)
  2. benchmark calculation      (Nifty / Midcap over matched windows)
  3. market-cap control         (size bucket + control cohort aggregation)
  4. missing future data        (no price for an elapsed window)
  5. partially-completed windows (horizon not yet elapsed -> pending)

plus snapshot immutability and Kronos-metadata isolation.
"""
from datetime import date, timedelta
from types import SimpleNamespace

import pandas as pd
import pytest

import outcome_store as store
import outcome_tracker as tr
import outcome_report as rep


# ── fixtures / helpers ───────────────────────────────────────────────────────
@pytest.fixture
def db(tmp_path):
    p = str(tmp_path / "outcome_store.db")
    store.init_db(p)
    return p


def _linear_frame(start_close, end_close, start_day, end_day):
    idx = pd.date_range(start_day, end_day, freq="D")
    n = len(idx)
    vals = [start_close + (end_close - start_close) * i / (n - 1) for i in range(n)]
    return pd.DataFrame({"Open": vals, "High": vals, "Low": vals,
                         "Close": vals, "Volume": 1}, index=idx)


def make_price_provider(mapping):
    """mapping: symbol -> DataFrame (or None). Returns (df, 'mock')."""
    def _p(symbol, days):
        df = mapping.get(symbol)
        return (df, "mock") if df is not None else (None, "none")
    return _p


# ── pure helpers ─────────────────────────────────────────────────────────────
def test_classify_bucket_boundaries():
    assert tr.classify_bucket(None) == "unknown"
    assert tr.classify_bucket(20000) == "large"
    assert tr.classify_bucket(19999.9) == "mid"
    assert tr.classify_bucket(5000) == "mid"
    assert tr.classify_bucket(4999.9) == "small"


def test_pct_return_and_thresholds():
    assert tr.pct_return(100, 250) == 150.0
    assert tr.pct_return(None, 250) is None
    assert tr.pct_return(0, 250) is None          # guard divide-by-zero
    # +35% return: hits +30 only, nothing higher (edge case 1)
    thr = tr.classify_thresholds(35.0)
    assert thr == {"hit_30": True, "hit_40": False, "hit_50": False,
                   "hit_100": False, "hit_200": False, "hit_300": False}
    # +40% exactly hits +30 and +40 (inclusive), not +50
    thr40 = tr.classify_thresholds(40.0)
    assert thr40["hit_30"] is True and thr40["hit_40"] is True and thr40["hit_50"] is False
    # exact boundary is inclusive
    assert tr.classify_thresholds(50.0)["hit_50"] is True
    # unknown return -> all None (never counts as a hit)
    assert all(v is None for v in tr.classify_thresholds(None).values())


def test_max_drawdown():
    idx = pd.date_range("2023-01-01", periods=5, freq="D")
    df = pd.DataFrame({"Close": [100, 120, 60, 90, 130]}, index=idx)
    # peak 120 -> trough 60 = -50%
    assert tr.max_drawdown_pct(df, date(2023, 1, 1), date(2023, 1, 5)) == -50.0
    # monotonic up -> 0 drawdown
    up = pd.DataFrame({"Close": [100, 110, 120]},
                      index=pd.date_range("2023-01-01", periods=3, freq="D"))
    assert tr.max_drawdown_pct(up, date(2023, 1, 1), date(2023, 1, 3)) == 0.0


# ── store: immutability ──────────────────────────────────────────────────────
def test_snapshot_is_immutable(db):
    sid = store.insert_snapshot(db, snapshot_date="2025-01-01", symbol="AAA",
                                cohort="radar_top10", entry_price=100.0, rank=1)
    # a repeated insert (same date/symbol/cohort) must NOT duplicate or mutate
    sid2 = store.insert_snapshot(db, snapshot_date="2025-01-01", symbol="AAA",
                                 cohort="radar_top10", entry_price=999.0, rank=5)
    assert sid == sid2
    rows = store.get_snapshots(db, symbol="AAA")
    assert len(rows) == 1
    assert rows[0]["entry_price"] == 100.0   # original preserved
    assert rows[0]["rank"] == 1
    # there is deliberately no update_snapshot API on the module
    assert not hasattr(store, "update_snapshot")


def test_outcome_is_upsertable(db):
    sid = store.insert_snapshot(db, snapshot_date="2025-01-01", symbol="AAA",
                                cohort="radar_top10", entry_price=100.0)
    store.upsert_outcome(db, snapshot_id=sid, horizon_days=90, status="pending")
    store.upsert_outcome(db, snapshot_id=sid, horizon_days=90, status="complete",
                         return_pct=120.0, hit_100=True)
    outs = store.get_outcomes(db, snapshot_id=sid, horizon_days=90)
    assert len(outs) == 1                     # upsert, not duplicate
    assert outs[0]["status"] == "complete" and outs[0]["return_pct"] == 120.0
    assert outs[0]["hit_100"] == 1


# ── tracker: snapshot + outcome edge cases ──────────────────────────────────
def _radar(profiles):
    return lambda n: profiles[:n]


def test_snapshot_today_records_scores_verbatim(db):
    profs = [SimpleNamespace(symbol="AAA", market_cap_cr=25000, sector="EMS",
                             multibagger_radar_score=91.5, radar_classification="STRONG",
                             our_score=8, primary_theme="theme")]
    prices = make_price_provider({"AAA": _linear_frame(100, 100, "2024-12-20", "2025-01-01")})
    research = lambda s: {"ts_answers": [{"answer": "YES"}, {"answer": "YES"},
                                          {"answer": "UNKNOWN"}, {"answer": "NO"},
                                          {"answer": "YES"}]}
    ids = tr.snapshot_today(db, as_of=date(2025, 1, 1), top_n=1, radar_provider=_radar(profs),
                            price_provider=prices, research_provider=research)
    assert len(ids) == 1
    s = store.get_snapshots(db, symbol="AAA")[0]
    assert s["conviction_score"] == 91.5          # radar score stored verbatim
    assert s["ts_score"] == 3.0                    # YES-count telemetry (not a strategy score)
    assert s["ts_unknown_count"] == 1
    assert s["market_cap_bucket"] == "large"
    assert s["entry_price"] == 100.0
    assert s["kronos_state"] == "unavailable"      # default metadata


def test_threshold_classification_via_update(db):
    """Edge case 1: a name that doubles crosses +30/+50/+100 but not +200/+300."""
    profs = [SimpleNamespace(symbol="DBL", market_cap_cr=8000, sector="X",
                             multibagger_radar_score=90, radar_classification="S",
                             our_score=7, primary_theme="t")]
    snap = date(2023, 1, 2)
    as_of = date(2024, 1, 10)   # ~373d later: 365D window elapsed
    df = _linear_frame(100, 260, "2022-12-25", "2024-01-10")   # ~+150% at the 365D mark
    prices = make_price_provider({"DBL": df})
    tr.snapshot_today(db, as_of=snap, top_n=1, radar_provider=_radar(profs), price_provider=prices)
    tr.update_outcomes(db, as_of=as_of, price_provider=prices)
    o365 = store.get_outcomes(db, horizon_days=365)[0]
    assert o365["status"] == "complete"
    assert o365["hit_30"] == 1 and o365["hit_50"] == 1 and o365["hit_100"] == 1
    assert o365["hit_40"] == 1                       # +150% clears the +40 rung too
    assert o365["hit_200"] == 0 and o365["hit_300"] == 0


def test_pending_and_missing_and_partial(db):
    """Edge cases 4 & 5: missing future data + partially-completed (pending) windows,
    plus a delisted series producing a `partial` window."""
    profs = [
        SimpleNamespace(symbol="WIN", market_cap_cr=3000, sector="A",
                        multibagger_radar_score=95, radar_classification="S",
                        our_score=8, primary_theme="t"),
        SimpleNamespace(symbol="GONE", market_cap_cr=None, sector="B",
                        multibagger_radar_score=70, radar_classification="W",
                        our_score=5, primary_theme="t"),
    ]
    snap = date(2024, 9, 1)
    as_of = snap + timedelta(days=100)        # 30/90 elapsed; 180/365/730 pending
    win_df = _linear_frame(100, 160, "2024-08-25", as_of.isoformat())
    # DELISTED stops trading ~40 days after snapshot -> 90D window is `partial`
    gone_df = _linear_frame(50, 55, "2024-08-25", (snap + timedelta(days=40)).isoformat())
    prices = make_price_provider({"WIN": win_df, "GONE": gone_df})
    tr.snapshot_today(db, as_of=snap, top_n=2, radar_provider=_radar(profs), price_provider=prices)
    tr.update_outcomes(db, as_of=as_of, price_provider=prices)

    def status(sym, h):
        rows = [r for r in store.get_outcome_rows(db) if r["symbol"] == sym and r["horizon_days"] == h]
        return rows[0]["outcome_status"]

    assert status("WIN", 30) == "complete"
    assert status("WIN", 90) == "complete"
    assert status("WIN", 180) == "pending"        # window not elapsed (edge case 5)
    assert status("GONE", 30) == "complete"        # priced within tolerance
    assert status("GONE", 90) == "partial"         # data ends before target
    # GONE has no data for 180D window AND it is future -> pending (future dominates)
    assert status("GONE", 180) == "pending"
    # a truly elapsed window with no price at all -> missing_data
    no_price = SimpleNamespace(symbol="NODATA", market_cap_cr=1000, sector="C",
                               multibagger_radar_score=60, radar_classification="W",
                               our_score=4, primary_theme="t")
    tr.snapshot_today(db, as_of=snap, top_n=1, radar_provider=_radar([no_price]),
                      price_provider=make_price_provider({}))
    tr.update_outcomes(db, as_of=as_of, price_provider=make_price_provider({}))
    assert status("NODATA", 30) == "missing_data"


def test_pending_window_has_no_threshold_hits(db):
    """Pending windows may carry an interim return but must never set hit flags,
    so they can't leak into hit-rate denominators."""
    profs = [SimpleNamespace(symbol="WIN", market_cap_cr=3000, sector="A",
                             multibagger_radar_score=95, radar_classification="S",
                             our_score=8, primary_theme="t")]
    snap = date(2024, 9, 1)
    as_of = snap + timedelta(days=100)
    df = _linear_frame(100, 300, "2024-08-25", as_of.isoformat())   # +200% interim
    prices = make_price_provider({"WIN": df})
    tr.snapshot_today(db, as_of=snap, top_n=1, radar_provider=_radar(profs), price_provider=prices)
    tr.update_outcomes(db, as_of=as_of, price_provider=prices)
    o180 = store.get_outcomes(db, horizon_days=180)[0]
    assert o180["status"] == "pending"
    assert o180["return_pct"] is not None          # interim return recorded (informational)
    assert o180["hit_100"] is None and o180["hit_200"] is None   # but NO threshold hits


# ── market-cap control (edge case 3) ─────────────────────────────────────────
def test_control_basket_snapshot_and_bucketing(db):
    basket = [{"symbol": "CTRLA", "market_cap_cr": 24000, "sector": "EMS"},
              {"symbol": "CTRLB", "market_cap_cr": 6000, "sector": "Chem"}]
    prices = make_price_provider({
        "CTRLA": _linear_frame(100, 100, "2024-12-20", "2025-01-01"),
        "CTRLB": _linear_frame(200, 200, "2024-12-20", "2025-01-01")})
    ids = tr.snapshot_control(db, basket=basket, as_of=date(2025, 1, 1), price_provider=prices)
    assert len(ids) == 2
    rows = store.get_snapshots(db, cohort="control")
    buckets = {r["symbol"]: r["market_cap_bucket"] for r in rows}
    assert buckets == {"CTRLA": "large", "CTRLB": "mid"}
    assert all(r["cohort"] == "control" for r in rows)


# ── benchmark calculation (edge case 2) ──────────────────────────────────────
def test_benchmark_calculation(db):
    # one radar name, and Nifty/Midcap frames spanning the window
    profs = [SimpleNamespace(symbol="AAA", market_cap_cr=25000, sector="EMS",
                             multibagger_radar_score=90, radar_classification="S",
                             our_score=8, primary_theme="t")]
    snap = date(2023, 1, 2)
    as_of = date(2024, 1, 10)
    frames = {
        "AAA": _linear_frame(100, 150, "2022-12-25", "2024-01-10"),
        "^NSEI": _linear_frame(1000, 1150, "2022-12-25", "2024-01-10"),      # +15%
        "^NSEMDCP50": _linear_frame(500, 650, "2022-12-25", "2024-01-10"),   # +30%
    }
    prices = make_price_provider(frames)
    tr.snapshot_today(db, as_of=snap, top_n=1, radar_provider=_radar(profs), price_provider=prices)
    tr.update_benchmarks(db, as_of=as_of, price_provider=prices)
    tr.update_outcomes(db, as_of=as_of, price_provider=prices)
    bench = rep.benchmark_stats(db, cohort="radar_top10", horizon_days=365)
    # 365D window is ~ the first year of a 2-year linear climb -> ~ half the total move
    assert bench["NIFTY"] is not None and 10 < bench["NIFTY"] < 16
    assert bench["MIDCAP"] is not None and 20 < bench["MIDCAP"] < 32
    cmp = rep.compare(db, cohort="radar_top10", horizon_days=365)
    assert cmp["alpha_vs_nifty"] is not None
    assert cmp["alpha_vs_midcap"] is not None


def test_benchmark_window_return_helper(db):
    store.record_benchmark(db, index_name="NIFTY", price_date="2023-01-02", close=1000.0)
    store.record_benchmark(db, index_name="NIFTY", price_date="2024-01-02", close=1200.0)
    r = rep._benchmark_window_return(db, "NIFTY", "2023-01-02", "2024-01-02")
    assert r == 20.0
    # uses latest close on/before the date
    assert rep._benchmark_window_return(db, "NIFTY", "2023-01-02", "2024-06-01") == 20.0
    # unknown index -> None
    assert rep._benchmark_window_return(db, "MISSING", "2023-01-02", "2024-01-02") is None


# ── report math ─────────────────────────────────────────────────────────────
def test_cohort_stats_math(db):
    snap = date(2023, 1, 2)
    as_of = date(2025, 1, 5)
    # three ranked names: +150% (2x+), +40%, -20%
    profs = [
        SimpleNamespace(symbol="A", market_cap_cr=25000, sector="S", multibagger_radar_score=95,
                        radar_classification="S", our_score=8, primary_theme="t"),
        SimpleNamespace(symbol="B", market_cap_cr=9000, sector="S", multibagger_radar_score=90,
                        radar_classification="S", our_score=7, primary_theme="t"),
        SimpleNamespace(symbol="C", market_cap_cr=4000, sector="S", multibagger_radar_score=85,
                        radar_classification="W", our_score=6, primary_theme="t"),
    ]
    frames = {
        "A": _linear_frame(100, 250, "2022-12-25", "2025-01-05"),
        "B": _linear_frame(100, 140, "2022-12-25", "2025-01-05"),
        "C": _linear_frame(100, 80, "2022-12-25", "2025-01-05"),
    }
    prices = make_price_provider(frames)
    tr.snapshot_today(db, as_of=snap, top_n=3, radar_provider=_radar(profs), price_provider=prices)
    tr.update_outcomes(db, as_of=as_of, price_provider=prices)
    stats = rep.cohort_stats(db, cohort="radar_top10", horizon_days=730)
    assert stats["measured"] == 3
    # only A doubles -> +100% rate = 1/3
    assert stats["rate_100"] == round(1 / 3, 4)
    assert stats["rate_30"] == round(2 / 3, 4)     # A and B
    assert stats["rate_40"] == round(1 / 3, 4)     # only A(+150); B lands ~+39% (<40)
    assert stats["meaningful_win_rate"] == round(2 / 3, 4)   # >=30% headline
    assert stats["multibagger_rate"] == round(1 / 3, 4)      # >=100%
    assert stats["top5_2x_rate"] == round(1 / 3, 4)
    assert stats["best_return"] > 140 and stats["worst_return"] < 0
    assert stats["median_return"] is not None
    # mutually-exclusive distribution: A=multibagger, B=good_win(~+39%), C=loss(-20)
    dist = stats["distribution"]
    assert dist["multibagger"]["n"] == 1
    assert dist["good_win"]["n"] == 1
    assert dist["loss"]["n"] == 1
    assert sum(b["n"] for b in dist.values()) == 3          # bands partition the cohort


# ── Kronos metadata isolation ────────────────────────────────────────────────
def test_kronos_is_metadata_only(db):
    """Kronos state is recorded but never affects conviction_score or any hit."""
    profs = [SimpleNamespace(symbol="A", market_cap_cr=25000, sector="S",
                             multibagger_radar_score=88.0, radar_classification="S",
                             our_score=8, primary_theme="t")]
    prices = make_price_provider({"A": _linear_frame(100, 100, "2024-12-20", "2025-01-01")})
    # a kronos provider that "confirms" and returns a score must NOT change conviction
    kron = lambda sym, df: {"state": "confirmed", "score": 0.9}
    tr.snapshot_today(db, as_of=date(2025, 1, 1), top_n=1, radar_provider=_radar(profs),
                      price_provider=prices, kronos_provider=kron)
    s = store.get_snapshots(db, symbol="A")[0]
    assert s["kronos_state"] == "confirmed"
    assert s["kronos_score"] == 0.9
    assert s["conviction_score"] == 88.0          # unchanged by Kronos


def test_kronos_segmentation_report(db):
    profs = [
        SimpleNamespace(symbol="K", market_cap_cr=25000, sector="S", multibagger_radar_score=95,
                        radar_classification="S", our_score=8, primary_theme="t"),
        SimpleNamespace(symbol="N", market_cap_cr=9000, sector="S", multibagger_radar_score=90,
                        radar_classification="S", our_score=7, primary_theme="t"),
    ]
    snap, as_of = date(2023, 1, 2), date(2025, 1, 5)
    frames = {"K": _linear_frame(100, 250, "2022-12-25", "2025-01-05"),
              "N": _linear_frame(100, 90, "2022-12-25", "2025-01-05")}
    prices = make_price_provider(frames)
    kron = lambda sym, df: {"state": "confirmed" if sym == "K" else "unavailable",
                            "score": 0.8 if sym == "K" else None}
    tr.snapshot_today(db, as_of=snap, top_n=2, radar_provider=_radar(profs),
                      price_provider=prices, kronos_provider=kron)
    tr.update_outcomes(db, as_of=as_of, price_provider=prices)
    seg = rep.kronos_segmentation(db, cohort="radar_top10", horizon_days=730)
    assert set(seg.keys()) == {"confirmed", "unavailable"}
    assert seg["confirmed"]["n"] == 1 and seg["unavailable"]["n"] == 1
    assert seg["confirmed"]["avg_return"] > seg["unavailable"]["avg_return"]


def test_format_report_runs_on_empty_db(db):
    text = rep.format_report(db)
    assert "OUTCOME / FORWARD-VALIDATION REPORT" in text
    assert "no completed outcomes yet" in text


def test_update_outcomes_is_idempotent(db):
    profs = [SimpleNamespace(symbol="A", market_cap_cr=25000, sector="S",
                             multibagger_radar_score=90, radar_classification="S",
                             our_score=8, primary_theme="t")]
    snap, as_of = date(2023, 1, 2), date(2024, 1, 10)
    prices = make_price_provider({"A": _linear_frame(100, 200, "2022-12-25", "2024-01-10")})
    tr.snapshot_today(db, as_of=snap, top_n=1, radar_provider=_radar(profs), price_provider=prices)
    tr.update_outcomes(db, as_of=as_of, price_provider=prices)
    tr.update_outcomes(db, as_of=as_of, price_provider=prices)   # run twice
    # exactly one outcome row per horizon (no duplication from re-runs)
    outs = store.get_outcomes(db, horizon_days=365)
    assert len(outs) == 1


# ── research enrichment (fill-once, immutability preserved) ──────────────────
def _snap_one(db, symbol="A", conviction=90.0, entry_frame=None):
    profs = [SimpleNamespace(symbol=symbol, market_cap_cr=25000, sector="S",
                             multibagger_radar_score=conviction, radar_classification="S",
                             our_score=8, primary_theme="t")]
    frame = entry_frame or _linear_frame(100, 100, "2024-12-20", "2025-01-01")
    prices = make_price_provider({symbol: frame})
    return tr.snapshot_today(db, as_of=date(2025, 1, 1), top_n=1,
                             radar_provider=_radar(profs), price_provider=prices)[0]


def test_attach_research_is_fill_once(db):
    sid = _snap_one(db)
    prof = {"ts_answers": [{"answer": "YES"}, {"answer": "YES"}, {"answer": "UNKNOWN"},
                           {"answer": "NO"}, {"answer": "YES"}]}
    ok = store.attach_research(db, snapshot_id=sid, research_profile=prof,
                               ts_score=3.0, ts_unknown_count=1)
    assert ok is True
    s = store.get_snapshot(db, snapshot_id=sid)
    assert s["ts_score"] == 3.0 and s["ts_unknown_count"] == 1
    assert s["research_profile_json"] is not None
    # a second attach with DIFFERENT data must be refused (fill-once) ...
    ok2 = store.attach_research(db, snapshot_id=sid, research_profile={"ts_answers": []},
                                ts_score=0.0, ts_unknown_count=5)
    assert ok2 is False
    s2 = store.get_snapshot(db, snapshot_id=sid)
    assert s2["ts_score"] == 3.0 and s2["ts_unknown_count"] == 1   # unchanged
    # ... and the frozen recommendation fields are never touched by enrichment
    assert s2["conviction_score"] == 90.0
    assert s2["entry_price"] == 100.0
    assert s2["snapshot_date"] == "2025-01-01"


def test_attach_research_cohort_and_idempotent(db):
    for sym, conv in (("A", 90.0), ("B", 85.0)):
        _snap_one(db, symbol=sym, conviction=conv)
    calls = {"n": 0}

    def research_provider(symbol, cutoff):
        calls["n"] += 1
        assert cutoff == "2025-01-01"      # PIT cutoff = recommendation date
        return {"ts_answers": [{"answer": "YES"}, {"answer": "NO"}, {"answer": "YES"},
                               {"answer": "UNKNOWN"}, {"answer": "YES"}]}

    summ = tr.attach_research(db, cohort="radar_top10", research_provider=research_provider)
    assert summ["attached"] == 2 and summ["skipped"] == 0
    assert calls["n"] == 2
    for sym in ("A", "B"):
        s = store.get_snapshots(db, symbol=sym)[0]
        assert s["ts_score"] == 3.0 and s["ts_unknown_count"] == 1
    # re-running must skip everything (fill-once) and NOT call research again
    summ2 = tr.attach_research(db, cohort="radar_top10", research_provider=research_provider)
    assert summ2["attached"] == 0 and summ2["skipped"] == 2
    assert calls["n"] == 2                 # no extra research calls


def test_attach_research_survives_one_bad_symbol(db):
    for sym in ("GOOD", "BAD"):
        _snap_one(db, symbol=sym)

    def research_provider(symbol, cutoff):
        if symbol == "BAD":
            raise RuntimeError("research blew up")
        return {"ts_answers": [{"answer": "YES"}] * 2 + [{"answer": "UNKNOWN"}] * 3}

    summ = tr.attach_research(db, cohort="radar_top10", research_provider=research_provider)
    assert summ["attached"] == 1 and summ["failed"] == 1
    good = store.get_snapshots(db, symbol="GOOD")[0]
    bad = store.get_snapshots(db, symbol="BAD")[0]
    assert good["ts_score"] == 2.0
    assert bad["research_profile_json"] is None      # failure left it untouched


def test_attach_research_guard_covers_all_three_columns(db):
    """Fill-once must refuse if ANY of the three research columns is already set,
    not just research_profile_json (hardening from code review)."""
    sid = _snap_one(db)
    with store.connect(db) as c:   # simulate a desync: ts_score set, profile NULL
        c.execute("UPDATE snapshots SET ts_score=2 WHERE snapshot_id=?", (sid,))
    ok = store.attach_research(db, snapshot_id=sid, research_profile={"ts_answers": []},
                               ts_score=0.0, ts_unknown_count=5)
    assert ok is False                                # refused (guard covers ts_score)
    assert store.get_snapshot(db, snapshot_id=sid)["research_profile_json"] is None


# ── price-lookup robustness (NaN closes + unsorted index) ────────────────────
def test_price_on_or_before_handles_nan_and_unsorted():
    import numpy as np
    # unsorted index with NaN closes; on/before 01-04 the last VALID close is 01-03
    idx = pd.to_datetime(["2023-01-05", "2023-01-01", "2023-01-03", "2023-01-04"])
    df = pd.DataFrame({"Close": [np.nan, 100.0, 110.0, np.nan]}, index=idx)
    price, actual = tr.price_on_or_before(df, date(2023, 1, 4))
    assert price == 110.0 and actual == date(2023, 1, 3)
    # all-NaN on/before target -> treated as no price
    df2 = pd.DataFrame({"Close": [np.nan, np.nan]},
                       index=pd.to_datetime(["2023-01-01", "2023-01-02"]))
    assert tr.price_on_or_before(df2, date(2023, 1, 5)) == (None, None)


def test_nan_close_near_target_is_not_a_clean_complete(db):
    """A NaN close around the target must NOT yield a NaN return classified complete —
    it falls back to the last valid price (flagged partial) and never stores NaN."""
    import math
    import numpy as np
    idx = pd.date_range("2022-12-25", "2024-01-10", freq="D")
    closes = [100.0 + i * 0.1 for i in range(len(idx))]
    for i in range(len(idx) - 60, len(idx)):   # blank the ~60 days around the 365D target
        closes[i] = np.nan
    df = pd.DataFrame({"Open": closes, "High": closes, "Low": closes,
                       "Close": closes, "Volume": 1}, index=idx)
    profs = [SimpleNamespace(symbol="NANP", market_cap_cr=8000, sector="X",
                             multibagger_radar_score=90, radar_classification="S",
                             our_score=7, primary_theme="t")]
    prices = make_price_provider({"NANP": df})
    tr.snapshot_today(db, as_of=date(2023, 1, 2), top_n=1,
                      radar_provider=_radar(profs), price_provider=prices)
    tr.update_outcomes(db, as_of=date(2024, 1, 10), price_provider=prices)
    o = store.get_outcomes(db, horizon_days=365)[0]
    assert o["status"] == "partial"                     # fell back to last valid price
    assert o["return_pct"] is not None and math.isfinite(o["return_pct"])   # never NaN


def test_report_excludes_nan_return(db):
    """Belt-and-suspenders: even if a NaN return were stored, the report drops it."""
    sid = store.insert_snapshot(db, snapshot_date="2023-01-02", symbol="X",
                                cohort="radar_top10", entry_price=100.0, rank=1)
    store.upsert_outcome(db, snapshot_id=sid, horizon_days=365, status="complete",
                         return_pct=float("nan"))
    stats = rep.cohort_stats(db, cohort="radar_top10", horizon_days=365)
    assert stats["measured"] == 0                        # NaN excluded
    assert stats["avg_return"] is None


# ── outcome ladder: mutually-exclusive distribution bands (30–50%+ = a win) ──
def test_classify_distribution_bucket_boundaries():
    # [low, high): low inclusive, high exclusive across the whole ladder
    assert tr.classify_distribution_bucket(-0.01) == "loss"
    assert tr.classify_distribution_bucket(0.0) == "flat"
    assert tr.classify_distribution_bucket(19.99) == "flat"
    assert tr.classify_distribution_bucket(20.0) == "positive"
    assert tr.classify_distribution_bucket(29.99) == "positive"
    assert tr.classify_distribution_bucket(30.0) == "good_win"
    assert tr.classify_distribution_bucket(39.99) == "good_win"
    assert tr.classify_distribution_bucket(40.0) == "strong_win"
    assert tr.classify_distribution_bucket(49.99) == "strong_win"
    assert tr.classify_distribution_bucket(50.0) == "major_winner"
    assert tr.classify_distribution_bucket(99.99) == "major_winner"
    assert tr.classify_distribution_bucket(100.0) == "multibagger"   # 2x+ preserved
    assert tr.classify_distribution_bucket(199.99) == "multibagger"
    assert tr.classify_distribution_bucket(200.0) == "three_x"       # 3x+ preserved
    assert tr.classify_distribution_bucket(299.99) == "three_x"
    assert tr.classify_distribution_bucket(300.0) == "exceptional"
    assert tr.classify_distribution_bucket(1000.0) == "exceptional"
    # unknown / non-finite -> None (never counted)
    assert tr.classify_distribution_bucket(None) is None
    assert tr.classify_distribution_bucket(float("nan")) is None
    # every band key is labelled
    for key in tr.DISTRIBUTION_BAND_KEYS:
        assert key in tr.DISTRIBUTION_BAND_LABELS


def test_is_meaningful_win_and_label():
    assert tr.is_meaningful_win(29.99) is False
    assert tr.is_meaningful_win(30.0) is True          # +30% is the success bar
    assert tr.is_meaningful_win(45.0) is True
    assert tr.is_meaningful_win(None) is None
    assert tr.distribution_label(42.0) == tr.DISTRIBUTION_BAND_LABELS["strong_win"]
    assert tr.distribution_label(150.0) == tr.DISTRIBUTION_BAND_LABELS["multibagger"]
    assert tr.distribution_label(None) is None


def test_store_hit40_roundtrip_and_migration(tmp_path):
    import sqlite3
    p = str(tmp_path / "o.db")
    store.init_db(p)
    sid = store.insert_snapshot(p, snapshot_date="2023-01-02", symbol="Z",
                                cohort="radar_top10", rank=1, entry_price=100.0)
    store.upsert_outcome(p, snapshot_id=sid, horizon_days=365, status="complete",
                         return_pct=42.0, **tr.classify_thresholds(42.0))
    row = store.get_outcome_rows(p, cohort="radar_top10", horizon_days=365)[0]
    assert row["hit_30"] == 1 and row["hit_40"] == 1 and row["hit_50"] == 0
    # simulate a pre-hit_40 database, then confirm init_db migrates it back in
    conn = sqlite3.connect(p)
    conn.execute("ALTER TABLE outcomes DROP COLUMN hit_40")
    conn.commit(); conn.close()
    cols = {r[1] for r in sqlite3.connect(p).execute("PRAGMA table_info(outcomes)").fetchall()}
    assert "hit_40" not in cols
    store.init_db(p)                                   # idempotent additive migration
    store.init_db(p)                                   # run twice — still fine
    cols2 = {r[1] for r in sqlite3.connect(p).execute("PRAGMA table_info(outcomes)").fetchall()}
    assert "hit_40" in cols2


def _seed_complete(db, cohort, rets, *, snap="2023-01-02", target="2024-01-02",
                   horizon=365, ranked=True):
    for i, r in enumerate(rets, 1):
        sid = store.insert_snapshot(db, snapshot_date=snap, symbol=f"{cohort[:3].upper()}{i}",
                                    cohort=cohort, rank=(i if ranked else None),
                                    market_cap_cr=8000, entry_price=100.0)
        store.upsert_outcome(db, snapshot_id=sid, horizon_days=horizon, status="complete",
                             target_date=target, return_pct=float(r),
                             **tr.classify_thresholds(float(r)))


def test_cohort_distribution_partitions_and_cumulative(db):
    _seed_complete(db, "radar_top10", [-10, 12, 25, 35, 45, 60, 80, 120, 150, 250])
    s = rep.cohort_stats(db, cohort="radar_top10", horizon_days=365)
    assert s["measured"] == 10
    # cumulative (>=) rates derived from raw returns
    assert s["cumulative"] == {30: 0.7, 40: 0.6, 50: 0.5, 100: 0.3, 200: 0.1, 300: 0.0}
    assert s["meaningful_win_rate"] == 0.7 and s["multibagger_rate"] == 0.3
    # distribution bands partition the cohort exactly
    counts = {k: v["n"] for k, v in s["distribution"].items()}
    assert counts["loss"] == 1 and counts["flat"] == 1 and counts["positive"] == 1
    assert counts["good_win"] == 1 and counts["strong_win"] == 1
    assert counts["major_winner"] == 2 and counts["multibagger"] == 2
    assert counts["three_x"] == 1 and counts["exceptional"] == 0
    assert sum(counts.values()) == s["measured"]


def test_hit_rate_edges_vs_control_and_benchmarks(db):
    _seed_complete(db, "radar_top10", [-10, 12, 25, 35, 45, 60, 80, 120, 150, 250])
    _seed_complete(db, "control", [-20, -5, 5, 8, 11, 15, 22, 28, 33, 40], ranked=False)
    # identical window for every row -> deterministic benchmark returns
    store.record_benchmark(db, index_name="NIFTY", price_date="2023-01-02", close=1000.0)
    store.record_benchmark(db, index_name="NIFTY", price_date="2024-01-02", close=1110.0)   # +11%
    store.record_benchmark(db, index_name="MIDCAP", price_date="2023-01-02", close=500.0)
    store.record_benchmark(db, index_name="MIDCAP", price_date="2024-01-02", close=590.0)   # +18%
    cmp = rep.compare(db, cohort="radar_top10", horizon_days=365)
    # Radar >=30 = 0.7, control >=30 = 0.2  ->  +50.0pp edge
    assert cmp["hit_edge_vs_control"][30] == 50.0
    assert cmp["hit_edge_vs_control"][100] == 30.0
    # benchmarks never clear +30 in this window -> full Radar edge
    assert cmp["hit_edge_vs_nifty"][30] == 70.0
    assert cmp["hit_edge_vs_midcap"][30] == 70.0
    # benchmark ladder exposes per-index cumulative + distribution
    bl = cmp["benchmark_ladder"]
    assert bl["NIFTY"]["cumulative"][30] == 0.0
    assert bl["MIDCAP"]["distribution"]["flat"]["n"] == bl["MIDCAP"]["n"]  # +18% = flat band
    # backward-compatible average alpha still present
    assert cmp["alpha_vs_control"] is not None and cmp["alpha_vs_nifty"] is not None


def test_format_ladder_report_runs(db):
    # empty DB: graceful placeholder
    txt0 = rep.format_ladder_report(db)
    assert "FORWARD-RETURN DISTRIBUTION LADDER" in txt0
    assert "no completed outcomes yet" in txt0
    # populated: renders bands + cumulative ladder
    _seed_complete(db, "radar_top10", [-10, 35, 45, 120, 250])
    _seed_complete(db, "control", [5, 8, 11, 15, 22], ranked=False)
    txt = rep.format_ladder_report(db, cohorts=("radar_top10",), horizons=(365,))
    assert "Meaningful win (>=30%)" in txt
    assert "Multibagger / 2×+" in txt
    assert "Cumulative" in txt and ">=100" in txt
