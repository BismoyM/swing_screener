"""tests/test_regime_snapshot.py

Tests for the persisted regime store.

The single most important property here is that a day with no stored regime
resolves to UNKNOWN -- never to a guess, never forward-filled from the
previous day, and never fetched from the network at analysis time. Regime
attribution that silently invents context would quietly corrupt every
downstream conclusion.
"""
import os

import pytest

import regime_snapshot as rs


@pytest.fixture
def db(tmp_path):
    p = str(tmp_path / "regime.db")
    rs.ensure_db(p)
    return p


def _rows(days, regime="BULL", vol="NORMAL"):
    return [{"day": d, "regime": regime, "vol_bucket": vol, "score": 3,
             "realized_vol": 12.5, "close": 100.0 + i}
            for i, d in enumerate(days)]


DAYS = ["2026-03-%02d" % d for d in range(2, 10)]


class TestStore:
    def test_round_trip(self, db):
        rs.record_days(_rows(DAYS), path=db)
        hist = rs.load_history(path=db)
        assert set(hist) == set(DAYS)
        assert hist[DAYS[0]]["regime"] == "BULL"

    def test_record_is_idempotent(self, db):
        rs.record_days(_rows(DAYS), path=db)
        rs.record_days(_rows(DAYS), path=db)
        assert len(rs.load_history(path=db)) == len(DAYS)

    def test_rewriting_a_day_updates_it(self, db):
        rs.record_days(_rows(DAYS), path=db)
        rs.record_days(_rows(DAYS[:1], regime="BEAR"), path=db)
        assert rs.load_history(path=db)[DAYS[0]]["regime"] == "BEAR"

    def test_empty_db_is_empty_not_an_error(self, db):
        assert rs.load_history(path=db) == {}

    def test_ensure_db_is_safe_to_call_twice(self, db):
        assert rs.ensure_db(db) == rs.ensure_db(db)


class TestUnknownIsNeverGuessed:
    def test_missing_day_is_unknown(self, db):
        rs.record_days(_rows(DAYS), path=db)
        rec = rs.regime_for("2026-03-20", rs.load_history(path=db))
        assert rec["regime"] == rs.REGIME_UNKNOWN
        assert rec["vol_bucket"] == rs.VOL_UNKNOWN

    def test_gap_is_not_forward_filled(self, db):
        rs.record_days(_rows(["2026-03-02"], regime="BULL"), path=db)
        rs.record_days(_rows(["2026-03-06"], regime="BEAR"), path=db)
        hist = rs.load_history(path=db)
        assert rs.regime_for("2026-03-04", hist)["regime"] == rs.REGIME_UNKNOWN

    def test_lookup_never_hits_the_network(self, db, monkeypatch):
        """regime_for must be pure -- a broken network cannot change it."""
        import regime_exit_impact as rei
        if hasattr(rei, "compute_regime_history"):
            monkeypatch.setattr(rei, "compute_regime_history",
                                lambda *a, **k: (_ for _ in ()).throw(
                                    AssertionError("network at analysis time")))
        rs.record_days(_rows(DAYS), path=db)
        hist = rs.load_history(path=db)
        assert rs.regime_for(DAYS[0], hist)["regime"] == "BULL"

    def test_empty_history_yields_unknown_not_a_crash(self):
        assert rs.regime_for("2026-03-02", {})["regime"] == rs.REGIME_UNKNOWN


class TestCoverage:
    def test_full_coverage(self, db):
        rs.record_days(_rows(DAYS), path=db)
        cov = rs.coverage(DAYS, rs.load_history(path=db))
        assert cov["known"] == len(DAYS)
        assert cov["coverage"] == 1.0
        assert cov["sufficient"] is True

    def test_partial_coverage_is_reported_as_insufficient(self, db):
        rs.record_days(_rows(DAYS[:2]), path=db)
        cov = rs.coverage(DAYS, rs.load_history(path=db))
        assert len(cov["missing"]) == len(DAYS) - 2
        assert cov["sufficient"] is False

    def test_coverage_lists_the_regimes_actually_seen(self, db):
        rs.record_days(_rows(DAYS[:4], regime="BULL"), path=db)
        rs.record_days(_rows(DAYS[4:], regime="BEAR"), path=db)
        cov = rs.coverage(DAYS, rs.load_history(path=db))
        assert sorted(cov["regimes"]) == ["BEAR", "BULL"]

    def test_single_regime_coverage_is_visible(self, db):
        rs.record_days(_rows(DAYS, regime="BEAR"), path=db)
        cov = rs.coverage(DAYS, rs.load_history(path=db))
        assert cov["regimes"] == ["BEAR"]
        assert cov["single_regime"] is True

    def test_no_days_is_not_a_division_by_zero(self, db):
        assert rs.coverage([], rs.load_history(path=db))["coverage"] == 0.0


class TestVolBuckets:
    def test_terciles_split_the_range(self):
        buckets = rs._vol_buckets([float(i) for i in range(30)])
        assert set(buckets) == {rs.VOL_LOW, rs.VOL_NORMAL, rs.VOL_HIGH}

    def test_low_sample_is_unknown_rather_than_fitted(self):
        assert set(rs._vol_buckets([1.0, 2.0])) == {rs.VOL_UNKNOWN}

    def test_bucketing_is_deterministic(self):
        vals = [3.0, 9.0, 1.0, 7.0, 5.0, 2.0, 8.0, 4.0, 6.0, 10.0, 11.0, 12.0]
        assert rs._vol_buckets(vals) == rs._vol_buckets(list(vals))

    def test_constant_volatility_does_not_crash(self):
        assert len(rs._vol_buckets([5.0] * 12)) == 12


class TestRegimeLimitedWarning:
    """The dashboard banner is driven entirely by these fields, so a missing
    or silently-absent regime must still be reported as an explicit zero."""

    def test_absent_regimes_are_reported_as_explicit_zero(self, db):
        rs.record_days(_rows(DAYS, regime="BEAR"), path=db)
        cov = rs.coverage(DAYS, rs.load_history(path=db))
        assert cov["day_counts"]["BULL"] == 0
        assert cov["day_counts"]["SIDEWAYS"] == 0
        assert cov["day_counts"]["BEAR"] == len(DAYS)

    def test_single_regime_sets_regime_limited(self, db):
        rs.record_days(_rows(DAYS, regime="BEAR"), path=db)
        cov = rs.coverage(DAYS, rs.load_history(path=db))
        assert cov["regime_limited"] is True
        assert cov["dominant"] == "BEAR"
        assert cov["dominant_pct"] == 100.0

    def test_two_regimes_clear_regime_limited(self, db):
        rs.record_days(_rows(DAYS[:4], regime="BULL"), path=db)
        rs.record_days(_rows(DAYS[4:], regime="BEAR"), path=db)
        cov = rs.coverage(DAYS, rs.load_history(path=db))
        assert cov["regime_limited"] is False
        assert cov["day_counts"]["BULL"] == 4

    def test_dominant_pct_is_share_of_all_days_not_known_days(self, db):
        rs.record_days(_rows(DAYS[:4], regime="BEAR"), path=db)
        cov = rs.coverage(DAYS, rs.load_history(path=db))
        assert cov["day_counts"]["UNKNOWN"] == len(DAYS) - 4
        assert cov["dominant_pct"] == round(100.0 * 4 / len(DAYS), 1)

    def test_no_days_yields_no_dominant(self, db):
        cov = rs.coverage([], rs.load_history(path=db))
        assert cov["dominant"] is None
        assert cov["dominant_pct"] == 0.0
