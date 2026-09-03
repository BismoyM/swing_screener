"""tests/test_options_oi_scanner.py

Offline tests for options_oi_scanner.py — the S/R x option-OI confluence
engine (the Vivek Singh setup). Candles and chains are synthetic; the OI
history DB is redirected to tmp_path. No network.
"""
from datetime import date, timedelta

import pandas as pd
import pytest

import options_oi_scanner as ois


LOT = 65


# ── fixtures ───────────────────────────────────────────────────────────────

@pytest.fixture
def oi_db(tmp_path, monkeypatch):
    monkeypatch.setattr(ois, "OI_DB_PATH", str(tmp_path / "oi.db"))
    monkeypatch.setattr(ois, "_DB_INITIALIZED", False)
    ois.ensure_db()
    return ois


def _candles(closes, highs=None, lows=None, volumes=None):
    n = len(closes)
    highs = highs if highs is not None else [c * 1.005 for c in closes]
    lows = lows if lows is not None else [c * 0.995 for c in closes]
    volumes = volumes if volumes is not None else [1_000_000.0] * n
    return pd.DataFrame({"Open": closes, "High": highs, "Low": lows,
                         "Close": closes, "Volume": volumes})


def _chain(call_oi, put_oi, spot=23873.45, atm=23850.0, dte_days=9):
    """Build a chain from {strike: oi} maps."""
    exp = (date.today() + timedelta(days=dte_days)).isoformat()
    rows = []
    for k in sorted(set(list(call_oi) + list(put_oi))):
        rows.append({
            "strike": float(k),
            "CE": {"tradingsymbol": "NIFTY%dCE" % k, "token": "c%d" % k,
                   "strike": float(k), "option_type": "CE", "lot_size": LOT,
                   "quote": {"ltp": 100.0, "oi": float(call_oi.get(k, 0)),
                             "volume": 50000.0}},
            "PE": {"tradingsymbol": "NIFTY%dPE" % k, "token": "p%d" % k,
                   "strike": float(k), "option_type": "PE", "lot_size": LOT,
                   "quote": {"ltp": 90.0, "oi": float(put_oi.get(k, 0)),
                             "volume": 50000.0}},
        })
    return {"underlying": "NIFTY", "expiry": exp, "spot": spot, "atm": atm,
            "rows": rows, "quotes_available": True}


# ── swing levels ───────────────────────────────────────────────────────────

def test_swing_levels_find_the_obvious_pivot():
    highs = [10, 11, 12, 20, 12, 11, 10]
    lows = [9, 8, 7, 1, 7, 8, 9]
    got = ois._swing_levels(highs, lows, k=3)
    assert got["resistance"] == [20.0]
    assert got["support"] == [1.0]


def test_swing_levels_ignore_edges():
    """A pivot needs k bars either side — edge bars cannot qualify."""
    highs = [50, 10, 11, 12, 11, 10, 49]
    lows = [1, 8, 7, 6, 7, 8, 2]
    got = ois._swing_levels(highs, lows, k=3)
    assert 50.0 not in got["resistance"] and 49.0 not in got["resistance"]


def test_swing_levels_empty_series():
    assert ois._swing_levels([], [], k=3) == {"resistance": [], "support": []}


# ── clustering ─────────────────────────────────────────────────────────────

def test_cluster_merges_nearby_levels_and_counts_touches():
    got = ois._cluster([100.0, 100.3, 100.5], tol_pct=0.75)
    assert len(got) == 1
    assert got[0]["touches"] == 3
    assert got[0]["level"] == pytest.approx(100.27, abs=0.05)


def test_cluster_keeps_distant_levels_separate():
    got = ois._cluster([100.0, 120.0, 140.0], tol_pct=0.75)
    assert len(got) == 3
    assert all(g["touches"] == 1 for g in got)


def test_cluster_drops_internal_accumulator():
    for grp in ois._cluster([100.0, 100.2]):
        assert "_sum" not in grp


def test_cluster_empty():
    assert ois._cluster([]) == []


# ── find_levels ────────────────────────────────────────────────────────────

def test_find_levels_splits_support_and_resistance():
    closes = ([100, 102, 104, 110, 106, 103, 101, 98, 95, 90,
               94, 97, 100, 103, 106, 108, 105, 102, 100, 101] * 3)
    res = ois.find_levels("TEST", df=_candles(closes), spot=101.0)
    assert all(s["level"] <= 101.0 for s in res["support"])
    assert all(r["level"] >= 101.0 for r in res["resistance"])


def test_find_levels_reports_distance_from_spot():
    closes = ([100, 102, 104, 110, 106, 103, 101, 98, 95, 90,
               94, 97, 100, 103, 106, 108, 105, 102, 100, 101] * 3)
    res = ois.find_levels("TEST", df=_candles(closes), spot=101.0)
    for lvl in res["support"]:
        assert lvl["dist_pct"] <= 0
    for lvl in res["resistance"]:
        assert lvl["dist_pct"] >= 0


def test_find_levels_excludes_far_levels():
    """Levels beyond LEVEL_BAND_PCT of spot are noise for a short-dated trade."""
    closes = [10, 200, 10, 200, 10, 200, 10, 200, 10, 200, 100, 100, 100, 100]
    res = ois.find_levels("TEST", df=_candles(closes), spot=100.0)
    band = 100.0 * ois.LEVEL_BAND_PCT / 100.0
    for lvl in res["support"] + res["resistance"]:
        assert abs(lvl["level"] - 100.0) <= band


def test_find_levels_insufficient_history():
    res = ois.find_levels("TEST", df=_candles([100, 101, 102]), spot=102.0)
    assert res["error"] == "insufficient history"
    assert res["support"] == [] and res["resistance"] == []


# ── OI walls ───────────────────────────────────────────────────────────────

def test_oi_walls_identify_top_strikes():
    ch = _chain(call_oi={23800: 100_000, 23900: 120_000, 24000: 900_000},
                put_oi={23700: 800_000, 23800: 110_000, 23900: 90_000})
    w = ois.oi_walls("NIFTY", chain=ch)
    assert w["call_wall"]["strike"] == 24000.0
    assert w["put_wall"]["strike"] == 23700.0


def test_wall_flag_requires_concentration():
    """A tall bar is only a wall if it towers over the chain median."""
    tall = ois.oi_walls("NIFTY", chain=_chain(
        call_oi={23800: 100_000, 23900: 120_000, 24000: 900_000},
        put_oi={23800: 100_000}))
    assert tall["call_wall"]["is_wall"] is True
    assert tall["call_wall"]["ratio"] >= ois.WALL_RATIO

    flat = ois.oi_walls("NIFTY", chain=_chain(
        call_oi={23800: 100_000, 23900: 105_000, 24000: 110_000},
        put_oi={23800: 100_000}))
    assert flat["call_wall"]["is_wall"] is False


def test_pcr_is_put_over_call_oi():
    w = ois.oi_walls("NIFTY", chain=_chain(call_oi={23900: 100_000},
                                           put_oi={23900: 150_000}))
    assert w["pcr"] == pytest.approx(1.5)


def test_oi_walls_empty_chain():
    w = ois.oi_walls("NIFTY", chain={"rows": []})
    assert w["error"] == "empty chain"
    assert w["call_wall"] is None and w["put_wall"] is None


def test_oi_walls_all_zero_oi_yields_no_wall():
    w = ois.oi_walls("NIFTY", chain=_chain(call_oi={23900: 0},
                                           put_oi={23900: 0}))
    assert w["call_wall"] is None and w["put_wall"] is None


def test_median_helper():
    assert ois._median([1, 2, 3]) == 2.0
    assert ois._median([1, 2, 3, 4]) == 2.5
    assert ois._median([]) == 0.0


# ── confluence matching ────────────────────────────────────────────────────

def test_match_within_tolerance():
    # NIFTY live case: resistance 23,999.55 vs the 24,000 call wall
    assert ois._match(23999.55, 24000.0, 23873.45, tol_pct=1.0) == pytest.approx(
        0.002, abs=0.001)


def test_match_outside_tolerance_is_none():
    assert ois._match(23000.0, 24000.0, 23873.45, tol_pct=1.0) is None


def test_match_guards_zero_spot():
    assert ois._match(100.0, 100.0, 0, tol_pct=1.0) is None


# ── scan_symbol ────────────────────────────────────────────────────────────

def _patch_scan(monkeypatch, chain, closes, spot=100.0):
    import options_chain as oc
    exp = chain.get("expiry")
    monkeypatch.setattr(oc, "nearest_expiry", lambda s, min_days=1: exp)
    monkeypatch.setattr(oc, "get_spot", lambda s: spot)
    monkeypatch.setattr(oc, "build_chain",
                        lambda *a, **k: chain)
    monkeypatch.setattr(oc, "get_underlying_candles",
                        lambda s, days=200: _candles(closes))


def test_scan_symbol_finds_resistance_call_oi_confluence(monkeypatch):
    """The core Vivek signal: resistance level sitting on a call OI wall."""
    closes = ([90, 95, 100, 105, 100, 96, 92, 88, 92, 96,
               100, 104, 100, 96, 92, 90, 94, 98, 99, 98] * 3)
    ch = _chain(call_oi={100: 900_000, 102: 100_000, 104: 90_000},
                put_oi={96: 100_000, 98: 95_000, 100: 90_000},
                spot=98.0, atm=98.0)
    _patch_scan(monkeypatch, ch, closes, spot=98.0)

    obs = ois.scan_symbol("TEST")
    assert obs["watchlist"] is True
    assert obs["top_match"]["kind"] == "RESISTANCE_CALL_OI"
    assert obs["top_match"]["bias"] == ois.BEARISH
    assert obs["bias"] == ois.BEARISH


def test_scan_symbol_reports_no_confluence_when_walls_are_far(monkeypatch):
    closes = ([90, 95, 100, 105, 100, 96, 92, 88, 92, 96,
               100, 104, 100, 96, 92, 90, 94, 98, 99, 98] * 3)
    ch = _chain(call_oi={150: 900_000}, put_oi={50: 800_000},
                spot=98.0, atm=98.0)
    _patch_scan(monkeypatch, ch, closes, spot=98.0)
    obs = ois.scan_symbol("TEST")
    assert obs["watchlist"] is False
    assert obs["top_match"] is None
    assert "error" not in obs


def test_scan_symbol_degrades_explicitly_when_quotes_missing(monkeypatch):
    """Throttled broker must produce an error, never a false 'no signal'."""
    ch = _chain(call_oi={100: 1}, put_oi={100: 1}, spot=98.0)
    ch["quotes_available"] = False
    _patch_scan(monkeypatch, ch, [100] * 60, spot=98.0)
    obs = ois.scan_symbol("TEST")
    assert obs["watchlist"] is False
    assert "unavailable" in obs["error"]


def test_scan_symbol_handles_missing_spot(monkeypatch):
    import options_chain as oc
    monkeypatch.setattr(oc, "nearest_expiry", lambda s, min_days=1: "2026-09-08")
    monkeypatch.setattr(oc, "get_spot", lambda s: None)
    obs = ois.scan_symbol("TEST")
    assert obs["error"] == "no spot price"


def test_scan_symbol_handles_missing_expiry(monkeypatch):
    import options_chain as oc
    monkeypatch.setattr(oc, "nearest_expiry", lambda s, min_days=1: None)
    assert ois.scan_symbol("TEST")["error"] == "no expiry"


# ── OI snapshots and change detection ──────────────────────────────────────

def test_snapshot_writes_one_row_per_leg(oi_db):
    ch = _chain(call_oi={100: 1000, 102: 2000}, put_oi={100: 1500, 102: 900})
    assert oi_db.snapshot_oi("TEST", chain=ch) == 4


def test_snapshot_ignores_unquoted_chain(oi_db):
    ch = {"expiry": "2026-09-08", "spot": 100.0,
          "rows": [{"strike": 100.0, "CE": {}, "PE": {}}]}
    assert oi_db.snapshot_oi("TEST", chain=ch) == 0


def test_oi_changes_needs_two_snapshots(oi_db):
    ch = _chain(call_oi={100: 1000}, put_oi={100: 1000})
    oi_db.snapshot_oi("TEST", chain=ch)
    assert oi_db.oi_changes("TEST") == []


def _two_snapshots(oi_db, first, second):
    """Write two snapshots with distinct timestamps."""
    import options_oi_scanner as m
    real_dt = m.datetime

    class _T1(real_dt):
        @classmethod
        def now(cls, tz=None):
            return real_dt(2026, 9, 1, 10, 0, 0)

    class _T2(real_dt):
        @classmethod
        def now(cls, tz=None):
            return real_dt(2026, 9, 1, 14, 0, 0)

    m.datetime = _T1
    try:
        oi_db.snapshot_oi("TEST", chain=first)
        m.datetime = _T2
        oi_db.snapshot_oi("TEST", chain=second)
    finally:
        m.datetime = real_dt


def test_rising_call_oi_is_resistance_building(oi_db):
    exp = (date.today() + timedelta(days=9)).isoformat()
    a = _chain(call_oi={100: 1000}, put_oi={100: 1000}, dte_days=9)
    b = _chain(call_oi={100: 2000}, put_oi={100: 1000}, dte_days=9)
    _two_snapshots(oi_db, a, b)

    changes = oi_db.oi_changes("TEST", expiry=exp)
    ce = [c for c in changes if c["option_type"] == "CE"]
    assert len(ce) == 1
    assert ce[0]["signal"] == "RESISTANCE_BUILDING"
    assert ce[0]["bias"] == ois.BEARISH
    assert ce[0]["oi_change_pct"] == pytest.approx(100.0)


def test_rising_put_oi_is_support_building(oi_db):
    exp = (date.today() + timedelta(days=9)).isoformat()
    a = _chain(call_oi={100: 1000}, put_oi={100: 1000}, dte_days=9)
    b = _chain(call_oi={100: 1000}, put_oi={100: 1800}, dte_days=9)
    _two_snapshots(oi_db, a, b)

    pe = [c for c in oi_db.oi_changes("TEST", expiry=exp)
          if c["option_type"] == "PE"]
    assert pe[0]["signal"] == "SUPPORT_BUILDING"
    assert pe[0]["bias"] == ois.BULLISH


def test_falling_call_oi_is_short_covering(oi_db):
    exp = (date.today() + timedelta(days=9)).isoformat()
    a = _chain(call_oi={100: 2000}, put_oi={100: 1000}, dte_days=9)
    b = _chain(call_oi={100: 1000}, put_oi={100: 1000}, dte_days=9)
    _two_snapshots(oi_db, a, b)

    ce = [c for c in oi_db.oi_changes("TEST", expiry=exp)
          if c["option_type"] == "CE"]
    assert ce[0]["signal"] == "RESISTANCE_UNWINDING"
    assert ce[0]["bias"] == ois.BULLISH


def test_small_oi_moves_are_filtered_out(oi_db):
    exp = (date.today() + timedelta(days=9)).isoformat()
    a = _chain(call_oi={100: 1000}, put_oi={100: 1000}, dte_days=9)
    b = _chain(call_oi={100: 1050}, put_oi={100: 1010}, dte_days=9)
    _two_snapshots(oi_db, a, b)
    assert oi_db.oi_changes("TEST", expiry=exp) == []


def test_changes_sorted_by_magnitude(oi_db):
    exp = (date.today() + timedelta(days=9)).isoformat()
    a = _chain(call_oi={100: 1000, 102: 1000}, put_oi={100: 1000}, dte_days=9)
    b = _chain(call_oi={100: 1300, 102: 5000}, put_oi={100: 1000}, dte_days=9)
    _two_snapshots(oi_db, a, b)
    changes = oi_db.oi_changes("TEST", expiry=exp)
    pcts = [abs(c["oi_change_pct"]) for c in changes]
    assert pcts == sorted(pcts, reverse=True)


# ── confirmations ──────────────────────────────────────────────────────────

def test_confirmations_agree_on_bullish_up_day_with_volume():
    closes = [100.0] * 24 + [105.0]
    vols = [1_000_000.0] * 24 + [3_000_000.0]
    df = _candles(closes, volumes=vols)
    res = ois.confirmations("TEST", {"bias": ois.BULLISH}, df=df)
    assert res["price_action"]["agrees"] is True
    assert res["volume"]["agrees"] is True
    assert res["confirmed"] is True


def test_confirmations_reject_when_price_disagrees():
    closes = [100.0] * 24 + [95.0]
    vols = [1_000_000.0] * 24 + [3_000_000.0]
    res = ois.confirmations("TEST", {"bias": ois.BULLISH},
                            df=_candles(closes, volumes=vols))
    assert res["price_action"]["agrees"] is False
    assert res["confirmed"] is False


def test_confirmations_reject_thin_volume():
    """OI shifts without participation are noise."""
    closes = [100.0] * 24 + [105.0]
    vols = [1_000_000.0] * 24 + [200_000.0]
    res = ois.confirmations("TEST", {"bias": ois.BULLISH},
                            df=_candles(closes, volumes=vols))
    assert res["volume"]["agrees"] is False
    assert res["confirmed"] is False


def test_confirmations_add_delta_check():
    closes = [100.0] * 24 + [105.0]
    change = {"bias": ois.BULLISH, "strike": 105.0, "option_type": "CE",
              "spot": 105.0, "expiry": (date.today() + timedelta(days=20)).isoformat(),
              "ltp": 3.0}
    res = ois.confirmations("TEST", change, df=_candles(closes))
    assert res["delta"] is not None
    assert res["checks"] == 3


def test_confirmations_without_data_is_unconfirmed():
    res = ois.confirmations("TEST", {"bias": ois.BULLISH}, df=_candles([100] * 5))
    assert res["checks"] == 0
    assert res["confirmed"] is False
