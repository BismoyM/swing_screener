"""tests/test_options_learning.py

Offline tests for options_learning.py — the research-only evidence layer for
the options book.

The most important tests here are the FIREWALL tests: backtest-derived evidence
must never be able to reach REPEATED or ROBUST no matter how good it looks, and
re-ingesting the same backtest must not inflate the sample size.
"""
import json

import pytest

import learning_engine as le
import options_learning as ol


@pytest.fixture
def db(tmp_path, monkeypatch):
    path = str(tmp_path / "ol.db")
    monkeypatch.setattr(ol, "DB_PATH", path)
    monkeypatch.setattr(ol, "_DB_INITIALIZED", False)
    ol.ensure_db()
    return path


def _stats(net, trades=30, win_rate=55.0, charges=2000.0):
    return {"net_pnl": net, "trades": trades, "win_rate": win_rate,
            "profit_factor": 1.4, "max_drawdown": -1500.0, "charges": charges}


# ── hypotheses ─────────────────────────────────────────────────────────────

def test_hypotheses_are_well_formed():
    hs = ol.hypotheses()
    assert len(hs) >= 8
    keys = [h.key for h in hs]
    assert len(keys) == len(set(keys)), "hypothesis keys must be unique"
    for h in hs:
        assert h.title and h.question and h.param
        assert len(h.variants) >= 2, "a hypothesis needs something to compare"


def test_current_value_is_among_the_variants():
    """Every hypothesis must test the status quo, or deltas are meaningless."""
    for h in ol.hypotheses():
        if h.key == "index_vs_stock":      # 'both' is not a single variant
            continue
        assert str(h.current) in [str(v) for v in h.variants], h.key


def test_lookup_by_key():
    assert ol.hypothesis("wall_ratio").param == "options_oi_scanner.WALL_RATIO"
    assert ol.hypothesis("nonexistent") is None


def test_slippage_probe_is_marked_non_promotable():
    h = ol.hypothesis("slippage_sensitivity")
    assert "never promotable" in h.note.lower() or "diagnostic" in h.note.lower()


# ── recording ──────────────────────────────────────────────────────────────

def test_record_and_load(db):
    assert ol.record_observation("wall_ratio", 2.0, ol.SOURCE_BACKTEST,
                                 _stats(5000.0), window=("2025-01-01", "2025-06-30"),
                                 symbols=["NIFTY"], path=db)
    rows = ol.load_observations("wall_ratio", path=db)
    assert len(rows) == 1
    assert rows[0]["variant"] == "2.0"
    assert rows[0]["net_pnl"] == 5000.0


def test_duplicate_observation_is_refused(db):
    """Re-running a backtest must not inflate n — that is how this starts lying."""
    args = dict(window=("2025-01-01", "2025-06-30"), symbols=["NIFTY"], path=db)
    assert ol.record_observation("wall_ratio", 2.0, ol.SOURCE_BACKTEST,
                                 _stats(5000.0), **args) is True
    assert ol.record_observation("wall_ratio", 2.0, ol.SOURCE_BACKTEST,
                                 _stats(5000.0), **args) is False
    assert len(ol.load_observations("wall_ratio", path=db)) == 1


def test_different_window_is_a_new_observation(db):
    ol.record_observation("wall_ratio", 2.0, ol.SOURCE_BACKTEST, _stats(5000.0),
                          window=("2025-01-01", "2025-06-30"),
                          symbols=["NIFTY"], path=db)
    ol.record_observation("wall_ratio", 2.0, ol.SOURCE_BACKTEST, _stats(3000.0),
                          window=("2025-07-01", "2025-12-31"),
                          symbols=["NIFTY"], path=db)
    assert len(ol.load_observations("wall_ratio", path=db)) == 2


def test_delta_is_relative_to_baseline(db):
    ol.record_observation("wall_ratio", 2.5, ol.SOURCE_BACKTEST, _stats(7000.0),
                          baseline=_stats(5000.0), window=("a", "b"),
                          symbols=["NIFTY"], path=db)
    assert ol.load_observations("wall_ratio", path=db)[0]["delta"] == 2000.0


def test_delta_none_without_baseline(db):
    ol.record_observation("wall_ratio", 2.5, ol.SOURCE_BACKTEST, _stats(7000.0),
                          window=("a", "b"), symbols=["NIFTY"], path=db)
    assert ol.load_observations("wall_ratio", path=db)[0]["delta"] is None


def test_unknown_source_rejected(db):
    with pytest.raises(ValueError):
        ol.record_observation("wall_ratio", 2.0, "made_up", _stats(1.0), path=db)


def test_filter_by_source(db):
    ol.record_observation("k", 1, ol.SOURCE_BACKTEST, _stats(1.0),
                          window=("a", "b"), path=db)
    ol.record_observation("k", 1, ol.SOURCE_PAPER, _stats(1.0),
                          window=("c", "d"), path=db)
    assert len(ol.load_observations("k", source=ol.SOURCE_PAPER, path=db)) == 1


# ── THE FIREWALL ───────────────────────────────────────────────────────────

def test_backtest_evidence_cannot_exceed_suggestive(db):
    """Even a huge, perfectly consistent in-sample result stays SUGGESTIVE."""
    for i in range(12):
        ol.record_observation("wall_ratio", 2.0, ol.SOURCE_BACKTEST,
                              _stats(50000.0, trades=200),
                              baseline=_stats(1000.0, trades=200),
                              window=("2025-%02d-01" % (i + 1), "2025-%02d-28" % (i + 1)),
                              symbols=["NIFTY"], path=db)
    ev = ol.evidence("wall_ratio", path=db)
    assert ev["tier"] == le.TIER_SUGGESTIVE
    assert ev["capped_in_sample"] is True
    assert ol.tier_order(ev["tier"]) < ol.tier_order(le.TIER_ROBUST)


def test_robust_requires_forward_evidence(db):
    """Forward (paper) observations are the only route above SUGGESTIVE."""
    for i in range(8):
        ol.record_observation("confluence_tol", 0.5, ol.SOURCE_PAPER,
                              _stats(4000.0, trades=25),
                              baseline=_stats(1000.0, trades=25),
                              window=("2025-08-%02d" % (i + 1),
                                      "2025-08-%02d" % (i + 1)),
                              symbols=["NIFTY"], path=db)
    ev = ol.evidence("confluence_tol", path=db)
    assert ev["capped_in_sample"] is False
    assert ol.tier_order(ev["tier"]) >= ol.tier_order(le.TIER_REPEATED)


def test_forward_evidence_with_flipping_sign_is_not_repeated(db):
    """A sign that does not persist across halves is noise, not an edge."""
    nets = [9000.0, 9000.0, 9000.0, 9000.0, -9000.0, -9000.0, -9000.0, -9000.0]
    for i, n in enumerate(nets):
        ol.record_observation("target_pct", 75.0, ol.SOURCE_PAPER,
                              _stats(n, trades=25), baseline=_stats(0.0, trades=25),
                              window=("2025-08-%02d" % (i + 1),
                                      "2025-08-%02d" % (i + 1)),
                              symbols=["NIFTY"], path=db)
    ev = ol.evidence("target_pct", path=db)
    assert ev["repeated"] is False
    assert ol.tier_order(ev["tier"]) < ol.tier_order(le.TIER_REPEATED)


def test_tier_ladder_never_skips_on_thin_samples(db):
    ol.record_observation("stop_pct", 60.0, ol.SOURCE_BACKTEST,
                          _stats(9999.0, trades=2), baseline=_stats(0.0, trades=2),
                          window=("a", "b"), path=db)
    ev = ol.evidence("stop_pct", path=db)
    assert ev["tier"] == le.TIER_OBSERVED


def test_no_observations_is_observed_tier(db):
    ev = ol.evidence("wall_ratio", path=db)
    assert ev["tier"] == le.TIER_OBSERVED
    assert ev["observations"] == 0


# ── aggregation ────────────────────────────────────────────────────────────

def test_best_variant_is_the_largest_delta(db):
    for variant, net in ((1.5, 1000.0), (2.0, 4000.0), (3.0, -500.0)):
        ol.record_observation("wall_ratio", variant, ol.SOURCE_BACKTEST,
                              _stats(net), baseline=_stats(1000.0),
                              window=("a", "b"), symbols=["NIFTY"], path=db)
    ev = ol.evidence("wall_ratio", path=db)
    assert ev["best_variant"] == "2.0"
    assert ev["best_delta"] == pytest.approx(3000.0)


def test_variant_breakdown_present(db):
    for variant in (1.5, 2.0):
        ol.record_observation("wall_ratio", variant, ol.SOURCE_BACKTEST,
                              _stats(1000.0), window=("a", "b"), path=db)
    ev = ol.evidence("wall_ratio", path=db)
    assert set(ev["variants"]) == {"1.5", "2.0"}
    assert ev["variants"]["1.5"]["observations"] == 1


def test_counts_split_by_source(db):
    ol.record_observation("k", 1, ol.SOURCE_BACKTEST, _stats(1.0),
                          window=("a", "b"), path=db)
    ol.record_observation("k", 1, ol.SOURCE_PAPER, _stats(1.0),
                          window=("c", "d"), path=db)
    ev = ol.evidence("k", path=db)
    assert ev["backtest_obs"] == 1 and ev["forward_obs"] == 1


def test_bootstrap_ci_is_reproducible():
    vals = [100.0, -50.0, 200.0, -20.0, 60.0]
    assert ol._bootstrap_ci(vals) == ol._bootstrap_ci(vals)


def test_bootstrap_ci_needs_two_points():
    assert ol._bootstrap_ci([5.0]) == (0.0, 0.0)
    assert ol._bootstrap_ci([]) == (0.0, 0.0)


def test_ci_brackets_the_sum():
    vals = [100.0, 120.0, 90.0, 110.0, 105.0]
    lo, hi = ol._bootstrap_ci(vals)
    assert lo <= sum(vals) <= hi


# ── sweep ingestion ────────────────────────────────────────────────────────

def _sweep_rows():
    return [
        {"param": "wall_ratio", "value": 1.5, "signals": 40,
         "stats": _stats(1000.0), "config_label": "a"},
        {"param": "wall_ratio", "value": 2.0, "signals": 25,
         "stats": _stats(4000.0), "config_label": "b"},
        {"param": "wall_ratio", "value": 3.0, "signals": 8,
         "stats": _stats(-200.0), "config_label": "c"},
    ]


def test_ingest_sweep_uses_current_value_as_baseline(db):
    res = ol.observe_backtest_sweep("wall_ratio", _sweep_rows(), ["NIFTY"],
                                    ("2025-01-01", "2025-06-30"), path=db)
    assert res["written"] == 3
    assert res["baseline_found"] is True
    assert res["baseline_variant"] == "1.5"

    ev = ol.evidence("wall_ratio", path=db)
    assert ev["variants"]["2.0"]["total_delta"] == pytest.approx(3000.0)
    assert ev["variants"]["1.5"]["total_delta"] == pytest.approx(0.0)


def test_ingest_sweep_is_idempotent(db):
    args = (["NIFTY"], ("2025-01-01", "2025-06-30"))
    first = ol.observe_backtest_sweep("wall_ratio", _sweep_rows(), *args, path=db)
    second = ol.observe_backtest_sweep("wall_ratio", _sweep_rows(), *args, path=db)
    assert first["written"] == 3
    assert second["written"] == 0 and second["duplicates"] == 3


def test_ingest_missing_baseline_is_reported(db):
    rows = [{"value": 9.9, "stats": _stats(100.0)}]
    res = ol.observe_backtest_sweep("wall_ratio", rows, ["NIFTY"], ("a", "b"),
                                    path=db)
    assert res["baseline_found"] is False


# ── paper book accumulation ────────────────────────────────────────────────

class _FakeBook(object):
    def __init__(self, trades):
        self._t = trades

    def get_closed_trades(self):
        return self._t


def test_accumulate_from_empty_book(db):
    res = ol.accumulate_from_paper(path=db, book=_FakeBook([]))
    assert res["trades"] == 0 and res["written"] == 0


def test_accumulate_groups_by_day(db):
    trades = [
        {"closed_at": "2025-08-01T15:20:00", "net_pnl": 500.0,
         "charges_total": 107.0, "underlying": "NIFTY", "exit_reason": "TARGET"},
        {"closed_at": "2025-08-01T15:25:00", "net_pnl": -300.0,
         "charges_total": 107.0, "underlying": "NIFTY", "exit_reason": "STOP"},
        {"closed_at": "2025-08-04T15:20:00", "net_pnl": 200.0,
         "charges_total": 107.0, "underlying": "BANKNIFTY", "exit_reason": "TARGET"},
    ]
    res = ol.accumulate_from_paper(path=db, book=_FakeBook(trades))
    assert res["days"] == 2 and res["written"] == 2

    rows = ol.load_observations("live_config", path=db)
    day1 = [r for r in rows if r["window_start"] == "2025-08-01"][0]
    assert day1["n_trades"] == 2
    assert day1["net_pnl"] == pytest.approx(200.0)
    assert day1["win_rate"] == pytest.approx(50.0)


def test_accumulate_is_idempotent(db):
    trades = [{"closed_at": "2025-08-01T15:20:00", "net_pnl": 500.0,
               "charges_total": 107.0, "underlying": "NIFTY"}]
    ol.accumulate_from_paper(path=db, book=_FakeBook(trades))
    second = ol.accumulate_from_paper(path=db, book=_FakeBook(trades))
    assert second["written"] == 0


def test_accumulate_records_as_forward_source(db):
    trades = [{"closed_at": "2025-08-01T15:20:00", "net_pnl": 500.0,
               "charges_total": 107.0, "underlying": "NIFTY"}]
    ol.accumulate_from_paper(path=db, book=_FakeBook(trades))
    assert ol.load_observations("live_config", path=db)[0]["source"] == ol.SOURCE_PAPER


# ── reporting ──────────────────────────────────────────────────────────────

def test_report_shape_and_firewall_note(db):
    ol.observe_backtest_sweep("wall_ratio", _sweep_rows(), ["NIFTY"],
                              ("2025-01-01", "2025-06-30"), path=db)
    monkey = ol.report(path=db)
    assert monkey["hypotheses_tracked"] >= 1
    assert "research only" in monkey["firewall"]
    assert monkey["robust"] == []


def test_summary_sorted_by_tier(db):
    ol.observe_backtest_sweep("wall_ratio", _sweep_rows(), ["NIFTY"],
                              ("2025-01-01", "2025-06-30"), path=db)
    rows = ol.summary(path=db)
    orders = [ol.tier_order(r["tier"]) for r in rows]
    assert orders == sorted(orders, reverse=True)


def test_report_never_lists_robust_from_backtest_alone(db):
    for i in range(20):
        ol.record_observation("wall_ratio", 2.0, ol.SOURCE_BACKTEST,
                              _stats(99999.0, trades=500),
                              baseline=_stats(0.0, trades=500),
                              window=("2025-%02d-01" % ((i % 12) + 1),
                                      "2025-%02d-2%d" % ((i % 12) + 1, i % 10)),
                              symbols=["NIFTY"], path=db)
    assert ol.report(path=db)["robust"] == []


# ── MULTIPLE COMPARISONS ───────────────────────────────────────────────────
# The options register is scored against ONE paper book in one run, so the
# per-hypothesis 95% interval manufactures apparent winners. These pin the
# family correction and the minimum-track-record floor on ROBUST.

def _forward(db, deltas, key="wall_ratio"):
    for i, net in enumerate(deltas):
        ol.record_observation(key, 2.0, ol.SOURCE_PAPER,
                              _stats(net, trades=30),
                              baseline=_stats(0.0, trades=30),
                              window=("2025-06-%02d" % (i + 1),
                                      "2025-06-%02d" % (i + 1)),
                              symbols=["NIFTY"], path=db)
    return ol.evidence(key, path=db)


def test_evidence_reports_the_family_it_was_scanned_against(db):
    ev = _forward(db, [5000.0] * 10)
    assert ev["family_size"] == len(ol.hypotheses())
    assert ev["family_size"] > 1, "a register of one needs no correction"


def test_family_interval_is_wider_than_the_per_hypothesis_one(db):
    ev = _forward(db, [900.0, -200.0, 1400.0, 300.0, -500.0, 1100.0])
    assert ev["ci_family_low"] <= ev["ci_low"]
    assert ev["ci_family_high"] >= ev["ci_high"]


def test_min_track_record_scales_with_the_family(db):
    ev = _forward(db, [5000.0] * 10)
    assert ev["min_track_record_days"] > ol.MIN_OOS_DAYS


def test_short_record_cannot_be_robust_however_strong(db):
    """MinTRL: a huge effect over too few forward days is still too few days."""
    ev = _forward(db, [5000.0] * 5)
    assert ev["forward_obs"] < ev["min_track_record_days"]
    assert ev["repeated"] is True
    assert ol.tier_order(ev["tier"]) < ol.tier_order(le.TIER_ROBUST)


def test_robust_is_still_reachable_on_a_long_strong_record(db):
    """The gates must not make the top of the ladder unreachable."""
    ev = _forward(db, [5000.0] * 10)
    assert ev["tier"] == le.TIER_ROBUST


def test_noisy_forward_run_is_not_family_significant(db):
    """A sign that survives only the uncorrected interval must be capped."""
    ev = _forward(db, [900.0, -800.0, 1200.0, -1100.0, 1500.0, -400.0])
    assert ev["stat_caveats"], "a straddling interval must be flagged"
    assert ol.tier_order(ev["tier"]) <= ol.tier_order(le.TIER_SUGGESTIVE)


def test_statistical_caveats_never_raise_a_tier(db):
    ev = _forward(db, [5000.0] * 10)
    assert ev["tier_capped_by_stats"] is False
    assert ev["stat_caveats"] == []
