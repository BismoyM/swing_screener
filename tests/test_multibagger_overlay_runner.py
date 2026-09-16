"""Tests for the multibagger overlay ARM COLLECTION runner.

These use injected fake providers throughout: the runner must be verifiable
without touching the network, the live screener, or the live outcome database.
"""
import ast
import os

import pandas as pd
import pytest

import multibagger_overlay_experiment as ox
import multibagger_overlay_runner as run_mod
import outcome_store as store

LIVE_COHORTS = {"control", "morning_engine", "radar_top10", "radar_selection_v2"}
HERE = os.path.dirname(os.path.abspath(__file__))
RUNNER = os.path.join(HERE, "..", "multibagger_overlay_runner.py")


def _frame(n=420, start=100.0, slope=0.5, high_late=True):
    """Daily OHLCV with a clean uptrend (satisfies the trend template)."""
    idx = pd.date_range("2024-01-01", periods=n, freq="D")
    close = [start + slope * i for i in range(n)]
    if not high_late:
        close = close[::-1]
    return pd.DataFrame(
        {"Open": close, "High": [c * 1.01 for c in close],
         "Low": [c * 0.99 for c in close], "Close": close,
         "Volume": [1_000_000] * n},
        index=idx)


def _flat_frame(n=420, price=100.0):
    """No trend: fails the template, so arm C/D must exclude it."""
    idx = pd.date_range("2024-01-01", periods=n, freq="D")
    close = [price + (1 if i % 2 else -1) for i in range(n)]
    return pd.DataFrame(
        {"Open": close, "High": [c * 1.01 for c in close],
         "Low": [c * 0.99 for c in close], "Close": close,
         "Volume": [1_000_000] * n},
        index=idx)


def _good_fundamentals(symbol=None):
    """Passes all five arm B gates. Keyed off nothing, so every symbol in a
    test fixture resolves to a genuine PASS unless a test overrides it."""
    return {"roe_effective": 22.0, "roce": 18.0, "debt_to_equity_ratio": 0.3,
            "revenue_cagr_3y": 24.0, "profit_cagr_3y": 19.0}


def _providers(frames, baseline=None, fundamentals=None):
    baseline = baseline or [{"symbol": s, "price": 100.0} for s in frames]
    return {
        "baseline_provider": lambda top_n: baseline[:top_n],
        "price_provider": lambda sym, days: frames.get(sym),
        "benchmark_provider": lambda days: _frame(n=420, slope=0.1),
        # Injected so the suite never reaches the network for fundamentals.
        "fundamentals_provider": fundamentals or _good_fundamentals,
    }


class TestGuardrails:
    def test_arms_never_collide_with_live_cohorts(self):
        assert not (set(run_mod.RUNNABLE_ARMS) & LIVE_COHORTS)
        run_mod.assert_arms_are_isolated()

    def test_collision_is_refused_loudly(self):
        with pytest.raises(RuntimeError, match="REFUSING TO RUN"):
            run_mod.assert_arms_are_isolated(["control"])

    def test_dry_run_is_the_default(self, tmp_path):
        db = str(tmp_path / "d.db")
        store.init_db(db)
        res = run_mod.run(db, **_providers({"AAA": _frame()}))
        assert res["write"]["dry_run"] is True
        with store.connect(db) as c:
            assert c.execute("SELECT COUNT(*) FROM snapshots").fetchone()[0] == 0

    def test_governance_flags_are_advisory(self):
        assert run_mod.ADVISORY_ONLY is True
        assert run_mod.PRODUCTION_EFFECT == "NONE"

    def test_runner_does_not_import_broker_or_order_modules(self):
        """Parse the AST -- substring matching gives false positives."""
        with open(RUNNER) as f:
            tree = ast.parse(f.read())
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.update(a.name.split(".")[0] for a in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module.split(".")[0])
        forbidden = {"broker", "broker_auth", "broker_safety", "paper_engine",
                     "intraday_paper_engine", "options_paper_engine", "automate",
                     "install_schedule"}
        assert not (imported & forbidden), imported & forbidden

    def test_runner_is_not_wired_into_the_scheduler(self):
        """Scheduling it would itself be a production change."""
        for name in ("automate.py", "install_schedule.py"):
            path = os.path.join(HERE, "..", name)
            if os.path.exists(path):
                with open(path) as f:
                    assert "multibagger_overlay_runner" not in f.read(), name


class TestBlockedArm:
    def test_arm_b_is_no_longer_blocked(self):
        """Arm B was blocked until real 3-year CAGRs existed. They do now, so
        it must be runnable and the blocked list must be empty rather than
        carrying a stale reason."""
        assert ox.ARM_B in run_mod.RUNNABLE_ARMS
        assert ox.ARM_B not in run_mod.BLOCKED_ARMS
        assert run_mod.BLOCKED_ARMS == {}

    def test_arm_b_rows_are_written_when_fundamentals_resolve(self, tmp_path):
        db = str(tmp_path / "d.db")
        store.init_db(db)
        res = run_mod.run(db, dry_run=False, **_providers({"AAA": _frame()}))
        with store.connect(db) as c:
            cohorts = {r[0] for r in c.execute("SELECT DISTINCT cohort FROM snapshots")}
        assert ox.ARM_B in cohorts
        assert res["write"]["dry_run"] is False

    def test_arm_b_does_not_record_when_fundamentals_are_missing(self, tmp_path):
        """A dead fundamentals feed must produce no arm B rows at all, rather
        than a cohort of whatever happened to resolve."""
        db = str(tmp_path / "d.db")
        store.init_db(db)
        res = run_mod.run(db, dry_run=False,
                          **_providers({"AAA": _frame()},
                                       fundamentals=lambda s: {}))
        with store.connect(db) as c:
            cohorts = {r[0] for r in c.execute("SELECT DISTINCT cohort FROM snapshots")}
        assert ox.ARM_B not in cohorts
        assert res["fundamentals_available"] is False

    def test_partial_fundamentals_feed_blocks_arm_b(self):
        """Below the coverage floor the cohort would be selected by fetch order
        rather than by fundamentals, so arm B must stand down."""
        frames = {s: _frame() for s in ("A1", "A2", "A3", "A4", "A5")}
        answered = {"A1"}
        res = run_mod.collect(**_providers(
            frames,
            fundamentals=lambda s: _good_fundamentals() if s in answered else {}))
        assert res["fundamentals_coverage"] == 0.2
        assert res["fundamentals_available"] is False
        assert ox.ARM_B not in res["recordable_arms"]

    def test_full_fundamentals_feed_enables_arm_b(self):
        frames = {s: _frame() for s in ("A1", "A2", "A3", "A4", "A5")}
        res = run_mod.collect(**_providers(frames))
        assert res["fundamentals_coverage"] == 1.0
        assert res["fundamentals_available"] is True
        assert ox.ARM_B in res["recordable_arms"]

    def test_fundamentals_failure_is_recorded_not_swallowed(self):
        def boom(symbol):
            raise RuntimeError("rate limited")
        res = run_mod.collect(**_providers({"AAA": _frame()}, fundamentals=boom))
        assert any("fundamentals failed" in s["reason"] for s in res["skipped"])
        assert res["fundamentals_available"] is False

    def test_ttm_yoy_is_not_substituted_for_cagr(self):
        """Still the governing rule: the arm is unblocked because real
        multi-year CAGRs exist, not because a proxy was accepted."""
        with open(RUNNER) as f:
            src = f.read()
        assert "yoy" not in src.lower() or "not a substitute" in src.lower()
        assert "revenue_growth" not in src
        assert "eps_growth" not in src


class TestCollection:
    def test_baseline_symbol_always_lands_in_arm_a(self):
        res = run_mod.collect(**_providers({"AAA": _flat_frame()}))
        assert res["verdicts"]["AAA"][ox.ARM_A].included is True

    def test_flat_stock_is_excluded_from_c_and_d(self):
        res = run_mod.collect(**_providers({"AAA": _flat_frame()}))
        assert res["verdicts"]["AAA"][ox.ARM_C].included is False
        assert res["verdicts"]["AAA"][ox.ARM_D].included is False

    def test_arm_c_can_actually_admit_a_leader(self):
        """NON-VACUITY GUARD.

        A single-symbol run always yields RS percentile 0 (there is nothing to
        outrank), so every arm-C test would pass for the wrong reason. This
        builds a universe where one name is a genuine RS leader and asserts it
        is INCLUDED -- without this, the exclusion tests above prove nothing.
        """
        frames = {"LEADER": _frame(n=420, slope=1.2)}
        for i in range(9):
            frames["LAG%d" % i] = _frame(n=420, slope=0.05)
        res = run_mod.collect(**_providers(frames))
        assert res["verdicts"]["LEADER"][ox.ARM_C].included is True, \
            res["verdicts"]["LEADER"][ox.ARM_C].reason
        # and the laggards are genuinely rejected, not passed wholesale
        assert res["verdicts"]["LAG0"][ox.ARM_C].included is False

    def test_arm_d_is_a_subset_of_arm_c(self):
        frames = {"LEADER": _frame(n=420, slope=1.2)}
        for i in range(9):
            frames["LAG%d" % i] = _frame(n=420, slope=0.05)
        res = run_mod.collect(**_providers(frames))
        for sym, v in res["verdicts"].items():
            if v[ox.ARM_D].included:
                assert v[ox.ARM_C].included, sym

    def test_short_history_is_skipped_not_silently_passed(self):
        res = run_mod.collect(**_providers({"AAA": _frame(n=50)}))
        assert res["evaluated"] == 0
        assert res["skipped"][0]["symbol"] == "AAA"
        assert "insufficient history" in res["skipped"][0]["reason"]

    def test_price_fetch_failure_is_recorded_not_raised(self):
        def boom(sym, days):
            raise RuntimeError("network down")
        res = run_mod.collect(baseline_provider=lambda n: [{"symbol": "AAA"}],
                              price_provider=boom,
                              benchmark_provider=lambda d: _frame())
        assert res["evaluated"] == 0
        assert "price fetch failed" in res["skipped"][0]["reason"]

    def test_limit_truncates_the_baseline(self):
        frames = {"A": _frame(), "B": _frame(), "C": _frame()}
        res = run_mod.collect(limit=2, **_providers(frames))
        assert res["baseline_count"] == 2

    def test_entry_prices_are_captured(self):
        res = run_mod.collect(**_providers({"AAA": _frame()}))
        assert res["entry_prices"]["AAA"] > 0

    def test_missing_benchmark_degrades_to_unknown_rs_not_a_crash(self):
        def boom(days):
            raise RuntimeError("no benchmark")
        res = run_mod.collect(baseline_provider=lambda n: [{"symbol": "AAA"}],
                              price_provider=lambda s, d: _frame(),
                              benchmark_provider=boom)
        assert res["evaluated"] == 1


class TestCliSafety:
    @staticmethod
    def _offline(monkeypatch):
        """The CLI must be testable without invoking the real screener."""
        monkeypatch.setattr(run_mod, "_default_baseline", lambda n: [])
        monkeypatch.setattr(run_mod, "_default_benchmark", lambda d: _frame())
        monkeypatch.setattr(run_mod, "_default_prices", lambda s, d: _frame())

    def test_update_outcomes_is_ignored_during_a_dry_run(self, capsys, tmp_path,
                                                         monkeypatch):
        """A dry run must not trigger a write path of any kind."""
        self._offline(monkeypatch)
        db = str(tmp_path / "d.db")
        store.init_db(db)
        run_mod.main(["--db", db, "--rs-reference-size", "0", "--update-outcomes"])
        out = capsys.readouterr().out
        assert "ignored during a dry run" in out
        assert "DRY RUN" in out

    def test_default_invocation_is_a_dry_run(self, capsys, tmp_path, monkeypatch):
        self._offline(monkeypatch)
        db = str(tmp_path / "d.db")
        store.init_db(db)
        run_mod.main(["--db", db, "--rs-reference-size", "0"])
        assert "DRY RUN" in capsys.readouterr().out


class TestBenchmarkUnavailable:
    """A silently-missing benchmark is the most dangerous failure this runner
    has: RS becomes unknown for every symbol, arms C/D come back empty, and the
    day looks like a legitimate 'nothing qualified' observation. It must be
    detected and must block recording of C/D."""

    def test_none_benchmark_is_detected_not_silently_absorbed(self):
        res = run_mod.collect(baseline_provider=lambda n: [{"symbol": "AAA"}],
                              price_provider=lambda s, d: _frame(),
                              benchmark_provider=lambda d: None)
        assert res["rs_available"] is False
        assert res["benchmark_error"]

    def test_short_benchmark_is_treated_as_unavailable(self):
        res = run_mod.collect(baseline_provider=lambda n: [{"symbol": "AAA"}],
                              price_provider=lambda s, d: _frame(),
                              benchmark_provider=lambda d: _frame(n=10))
        assert res["rs_available"] is False

    def test_arms_c_and_d_are_not_recordable_without_a_benchmark(self):
        res = run_mod.collect(baseline_provider=lambda n: [{"symbol": "AAA"}],
                              price_provider=lambda s, d: _frame(),
                              benchmark_provider=lambda d: None)
        assert res["recordable_arms"] == [ox.ARM_A]

    def test_no_c_or_d_rows_are_written_without_a_benchmark(self, tmp_path):
        db = str(tmp_path / "d.db")
        store.init_db(db)
        run_mod.run(db, dry_run=False,
                    baseline_provider=lambda n: [{"symbol": "AAA"}],
                    price_provider=lambda s, d: _frame(),
                    benchmark_provider=lambda d: None)
        with store.connect(db) as c:
            cohorts = {r[0] for r in c.execute("SELECT DISTINCT cohort FROM snapshots")}
        assert cohorts == {ox.ARM_A}

    def test_healthy_benchmark_keeps_all_arms_recordable(self):
        frames = {"LEADER": _frame(n=420, slope=1.2)}
        for i in range(9):
            frames["LAG%d" % i] = _frame(n=420, slope=0.05)
        res = run_mod.collect(**_providers(frames))
        assert res["rs_available"] is True
        assert set(res["recordable_arms"]) == set(run_mod.RUNNABLE_ARMS)

    def test_report_shows_the_failure_loudly(self):
        res = run_mod.collect(baseline_provider=lambda n: [{"symbol": "AAA"}],
                              price_provider=lambda s, d: _frame(),
                              benchmark_provider=lambda d: None)
        out = run_mod.format_run(dict(res, write={"dry_run": True,
                                                  "would_insert": 0}))
        assert "BENCHMARK UNAVAILABLE" in out
        assert "NO (not evaluable)" in out


class TestRelativeStrengthReference:
    """The `rs_rank` hypothesis says 'top 30% of the UNIVERSE'. Ranking the
    screener's own picks against themselves is a weaker, different claim."""

    def test_baseline_only_ranking_is_labelled_and_caveated(self):
        res = run_mod.collect(**_providers({"AAA": _frame(), "BBB": _frame()}))
        assert res["rs_reference"] == run_mod.RS_REFERENCE_BASELINE_ONLY
        assert res["rs_caveat"] and "not a test of" in res["rs_caveat"].lower()

    def test_caveat_is_visible_in_the_report(self):
        res = run_mod.collect(**_providers({"AAA": _frame()}))
        out = run_mod.format_run(dict(res, write={"dry_run": True,
                                                  "would_insert": 0}))
        assert "CAVEAT" in out
        assert "RELATIVE STRENGTH REFERENCE" in out

    def test_external_reference_changes_the_ranking(self):
        """A name that leads its baseline can still be mid-pack market-wide."""
        frames = {"AAA": _frame(n=420, slope=0.5)}
        weak = run_mod.collect(**_providers(frames))
        strong_ref = {"REF%d" % i: 5.0 for i in range(50)}
        strong = run_mod.collect(rs_reference_provider=lambda: strong_ref,
                                 **_providers(frames))
        assert strong["rs_reference"] == run_mod.RS_REFERENCE_EXTERNAL
        assert strong["rs_reference_size"] == 50
        assert strong["rs_caveat"] is None
        # outranked by 50 stronger reference names -> excluded from arm C
        assert strong["verdicts"]["AAA"][ox.ARM_C].included is False
        assert weak["rs_reference"] == run_mod.RS_REFERENCE_BASELINE_ONLY

    def test_reference_symbols_never_become_arm_members(self):
        frames = {"AAA": _frame()}
        res = run_mod.collect(rs_reference_provider=lambda: {"REF": 0.1},
                              **_providers(frames))
        assert set(res["verdicts"]) == {"AAA"}

    def test_broken_reference_provider_degrades_to_baseline(self):
        def boom():
            raise RuntimeError("reference down")
        res = run_mod.collect(rs_reference_provider=boom,
                              **_providers({"AAA": _frame()}))
        assert res["rs_reference"] == run_mod.RS_REFERENCE_BASELINE_ONLY


class TestRelativeStrength:
    def test_short_series_returns_none_not_the_neutral_fallback(self):
        """`technical.relative_strength` returns 1.0 on short input; ranking
        that value would invent a percentile for a symbol with no measurable RS."""
        assert run_mod._relative_strength(_frame(n=10), _frame(n=10)) is None

    def test_missing_frames_return_none(self):
        assert run_mod._relative_strength(None, _frame()) is None
        assert run_mod._relative_strength(_frame(), None) is None

    def test_long_series_produces_a_number(self):
        rs = run_mod._relative_strength(_frame(n=300), _frame(n=300, slope=0.1))
        assert rs is not None and rs > 0


class TestWriting:
    def test_live_write_records_only_runnable_arms(self, tmp_path):
        db = str(tmp_path / "d.db")
        store.init_db(db)
        run_mod.run(db, dry_run=False, **_providers({"AAA": _frame()}))
        with store.connect(db) as c:
            cohorts = {r[0] for r in c.execute("SELECT DISTINCT cohort FROM snapshots")}
        assert cohorts <= set(run_mod.RUNNABLE_ARMS)
        assert ox.ARM_A in cohorts

    def test_live_cohorts_are_untouched_by_a_live_write(self, tmp_path):
        db = str(tmp_path / "d.db")
        store.init_db(db)
        sid = store.insert_snapshot(db, snapshot_date="2026-01-01", symbol="ZZZ",
                                    cohort="control", entry_price=10.0)
        run_mod.run(db, dry_run=False, **_providers({"AAA": _frame()}))
        with store.connect(db) as c:
            n = c.execute("SELECT COUNT(*) FROM snapshots WHERE cohort='control'"
                          ).fetchone()[0]
        assert n == 1 and sid

    def test_report_renders_and_flags_dry_run(self, tmp_path):
        db = str(tmp_path / "d.db")
        store.init_db(db)
        res = run_mod.run(db, **_providers({"AAA": _frame()}))
        out = run_mod.format_run(res)
        assert "DRY RUN" in out
        assert "PRODUCTION : NONE" in out
        assert "BLOCKED ARMS" in out

    def test_report_states_no_arms_are_blocked(self, tmp_path):
        db = str(tmp_path / "d2.db")
        store.init_db(db)
        res = run_mod.run(db, **_providers({"AAA": _frame()}))
        out = run_mod.format_run(res)
        assert "none — all four arms are collectable" in out
        assert "FUNDAMENTALS FEED" in out
        assert "resolved to PASS/FAIL   100%" in out
        assert "arm B recordable        yes" in out

    def test_report_explains_a_degraded_fundamentals_feed(self, tmp_path):
        db = str(tmp_path / "d3.db")
        store.init_db(db)
        res = run_mod.run(db, **_providers({"AAA": _frame()},
                                           fundamentals=lambda s: {}))
        out = run_mod.format_run(res)
        assert "arm B recordable        NO" in out
        assert "coverage floor" in out
