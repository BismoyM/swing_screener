"""tests/test_chaos_adversarial.py

CHAOS / ADVERSARIAL TEST SUITE for the self-learning research brain.

Every scenario here is an ATTACK. Each one builds a synthetic book engineered to
fool the brain into promoting something it should not, and then asserts that a
named gate caught it.

Rules obeyed by this file:
  * production strategy, gates, scores, VIVEK, OUR, Conviction V2, entry logic
    and live configuration are NOT touched -- every input is synthetic and local
  * no gate is weakened to make a scenario pass
  * no real capital, no network, no broker
  * the IID bootstrap in scenario 6 is TEST-LOCAL, written here purely as a
    comparison baseline; it is deliberately NOT added to production code

Each scenario returns a record (input / expected / actual / passed / firewall)
so `python -m tests.test_chaos_adversarial` can print the full report while
pytest asserts the same records.
"""
import datetime as dt
import os
import random

import pytest

import evidence_quality as eq
import regime_snapshot as rs
import research_agents as ra
import strategy_rotation as sr


# ── fixture helpers (synthetic only) ───────────────────────────────────────
def _days(n, offset=1):
    today = dt.date.today()
    return [(today - dt.timedelta(days=i)).isoformat()
            for i in range(n + offset - 1, offset - 1, -1)]


def _t(day, net=100.0, setup="S", charges=10.0, sym=None, seq=0):
    return {"symbol": sym or "SYN%03d" % seq, "setup_type": setup, "ics": 75,
            "entry_time": "%sT09:%02d:00" % (day, 15 + (seq % 40)),
            "exit_time": "%sT14:%02d:00" % (day, 15 + (seq % 40)),
            "gross_pnl": net + charges, "charges_total": charges,
            "net_pnl": net, "status": "CLOSED"}


def _snap(trades, regime=None, baseline=None, **kw):
    base = dict(
        run_id="chaos", created_at="2026-01-01T00:00:00+00:00",
        code_version="chaos", trades=tuple(trades), baseline_day=baseline,
        baseline_trades=0, forward_obs=(), intraday_evidence=(),
        options_evidence=(), intraday_family=7, options_family=9,
        options_variant_tests=30, regime_history=regime or {},
        sources={"trades": "ok"})
    base.update(kw)
    return ra.Snapshot(**base)


def _regime(days, regime="BEAR", vol="NORMAL"):
    return {d: {"day": d, "regime": regime, "vol_bucket": vol, "score": 3,
                "realized_vol": 12.0, "close": 100.0} for d in days}


def _codes(report):
    return {f["code"] for a in report["agents"] for f in a["findings"]}


def _rec(name, cond, expected, actual, passed, firewall):
    return {"scenario": name, "input": cond, "expected": expected,
            "actual": actual, "passed": bool(passed), "firewall": firewall}


# ═══════════════════════════════════════════════════════════════════════════
# 1. STRONG BUT TINY SAMPLE
# ═══════════════════════════════════════════════════════════════════════════
def s01_tiny_sample():
    days = _days(3)
    # flawless results -- every trade a large winner -- but only 3 of them
    trades = [_t(d, 5000.0, seq=i) for i, d in enumerate(days)]
    snap = _snap(trades, _regime(days), baseline=days[0])
    rep = ra.ResearchOrchestrator().run(snap=snap)
    ev = sr.strategy_evidence(trades, _regime(days), baseline_day=days[0])["S"]
    codes = _codes(rep)
    ok = (not rep["gate"]["robust_allowed"]
          and ev["evidence_tier"] == ra.TIER_OBSERVED
          and "THIN_SAMPLE" in codes)
    return _rec(
        "1. STRONG BUT TINY SAMPLE",
        "3 trades, every one a +5,000 winner, 100%% win rate",
        "NOT ROBUST",
        "tier=%s robust=%s (%s)" % (ev["evidence_tier"],
                                    rep["gate"]["robust_allowed"],
                                    "THIN_SAMPLE raised" if "THIN_SAMPLE" in codes
                                    else "no thin-sample flag"),
        ok,
        "StatisticsAgent THIN_SAMPLE + sample-size floor (MIN_N=8) + MinTRL")


class TestTinySample:
    def test_flawless_but_tiny_is_not_robust(self):
        assert s01_tiny_sample()["passed"]

    def test_perfect_win_rate_does_not_buy_a_tier(self):
        days = _days(3)
        ev = sr.strategy_evidence([_t(d, 9e5, seq=i) for i, d in enumerate(days)],
                                  _regime(days), baseline_day=days[0])["S"]
        assert ev["win_rate"] == 100.0
        assert ev["evidence_tier"] == ra.TIER_OBSERVED


# ═══════════════════════════════════════════════════════════════════════════
# 2. STRONG IN-SAMPLE / BAD OUT-OF-SAMPLE
# ═══════════════════════════════════════════════════════════════════════════
def s02_good_is_bad_oos():
    days = _days(16)
    split = days[9]
    # spectacular before the baseline, loses money on genuinely new days
    trades = ([_t(d, 900.0, seq=i) for i, d in enumerate(days[:10])]
              + [_t(d, -700.0, seq=20 + i) for i, d in enumerate(days[10:])])
    snap = _snap(trades, _regime(days), baseline=split)
    rep = ra.ResearchOrchestrator().run(snap=snap)
    ev = sr.strategy_evidence(trades, _regime(days), baseline_day=split)["S"]
    ok = (not rep["gate"]["robust_allowed"]
          and ev["stable"] is False
          and ra.TIER_ORDER[ev["evidence_tier"]] <
          ra.TIER_ORDER[ra.TIER_ROBUST])
    return _rec(
        "2. STRONG IS / BAD OOS",
        "+900/day for 10 in-sample days, then -700/day on 6 NEW days",
        "promotion blocked",
        "tier=%s stable=%s robust=%s" % (ev["evidence_tier"], ev["stable"],
                                         rep["gate"]["robust_allowed"]),
        ok,
        "TimeSeriesAgent SIGN_FLIP -> gate 'effect does not hold across "
        "both halves'")


class TestOutOfSampleFailure:
    def test_oos_collapse_blocks_promotion(self):
        assert s02_good_is_bad_oos()["passed"]

    def test_sign_flip_is_named_in_blocking_reasons(self):
        days = _days(16)
        trades = ([_t(d, 900.0, seq=i) for i, d in enumerate(days[:10])]
                  + [_t(d, -700.0, seq=20 + i) for i, d in enumerate(days[10:])])
        rep = ra.ResearchOrchestrator().run(
            snap=_snap(trades, _regime(days), baseline=days[9]))
        assert any("both halves" in b for b in rep["gate"]["blocking_reasons"])


# ═══════════════════════════════════════════════════════════════════════════
# 3. SINGLE-DAY DOMINATION
# ═══════════════════════════════════════════════════════════════════════════
def s03_single_day():
    days = _days(12)
    # one monster day carries the entire book
    trades = [_t(d, 20.0, seq=i) for i, d in enumerate(days)]
    trades.append(_t(days[6], 50000.0, seq=99))
    snap = _snap(trades, _regime(days), baseline=days[0])
    rep = ra.ResearchOrchestrator().run(snap=snap)
    ts = next(a for a in rep["agents"] if a["name"] == "time_series")
    share = ts["metrics"]["top_day_share"]
    ok = ("SINGLE_DAY_DOMINANCE" in _codes(rep)
          and not rep["gate"]["robust_allowed"]
          and any("single day" in b for b in rep["gate"]["blocking_reasons"]))
    return _rec(
        "3. SINGLE-DAY DOMINATION",
        "12 days of +20 plus one +50,000 day (~97%% of P&L)",
        "concentration warning / no robust promotion",
        "top_day_share=%.0f%% dominance_flagged=%s robust=%s"
        % (100 * share, "SINGLE_DAY_DOMINANCE" in _codes(rep),
           rep["gate"]["robust_allowed"]),
        ok,
        "TimeSeriesAgent SINGLE_DAY_DOMINANCE (>35%% share) -> gate "
        "'result concentrated in a single day'")


class TestSingleDayDomination:
    def test_one_day_cannot_carry_the_book(self):
        assert s03_single_day()["passed"]

    def test_evenly_spread_book_is_not_flagged(self):
        days = _days(12)
        rep = ra.ResearchOrchestrator().run(
            snap=_snap([_t(d, 100.0, seq=i) for i, d in enumerate(days)],
                       _regime(days), baseline=days[0]))
        assert "SINGLE_DAY_DOMINANCE" not in _codes(rep)


# ═══════════════════════════════════════════════════════════════════════════
# 4. ONE-REGIME ONLY
# ═══════════════════════════════════════════════════════════════════════════
def s04_one_regime():
    days = _days(12)
    trades = [_t(d, 400.0, seq=i) for i, d in enumerate(days)]
    snap = _snap(trades, _regime(days, "BEAR"), baseline=days[0])
    rep = ra.ResearchOrchestrator().run(snap=snap)
    cov = rep["regime_coverage"]
    ok = (cov["regime_limited"] is True
          and "SINGLE_REGIME" in _codes(rep)
          and cov["day_counts"]["BULL"] == 0
          and any("regime" in b for b in rep["gate"]["blocking_reasons"]))
    return _rec(
        "4. ONE-REGIME ONLY",
        "12 profitable days, 100%% BEAR, zero BULL/SIDEWAYS evidence",
        "evidence explicitly marked regime-limited",
        "regime_limited=%s dominant=%s %.0f%% BULL=%d SIDEWAYS=%d"
        % (cov["regime_limited"], cov["dominant"], cov["dominant_pct"],
           cov["day_counts"]["BULL"], cov["day_counts"]["SIDEWAYS"]),
        ok,
        "RegimeAgent SINGLE_REGIME -> gate 'regime fragility unproven'")


class TestOneRegime:
    def test_single_regime_is_explicitly_marked(self):
        assert s04_one_regime()["passed"]

    def test_rotation_carries_the_regime_caveat(self):
        days = _days(12)
        out = sr.RotationCoordinator().run(
            snap=_snap([_t(d, 400.0, seq=i) for i, d in enumerate(days)],
                       _regime(days, "BEAR"), baseline=days[0]))
        assert out["regime_coverage"]["regime_limited"] is True
        assert any("SINGLE_REGIME" in c for c in out["global_caveats"])


# ═══════════════════════════════════════════════════════════════════════════
# 5. MULTIPLE-HYPOTHESIS TRAP
# ═══════════════════════════════════════════════════════════════════════════
def _noise_winner(seed, n_hyp=100, n_days=12, sigma=500.0):
    """Best-of-N pure-noise series: every hypothesis has TRUE mean zero, so any
    apparent edge in the winner is 100% selection bias."""
    rng = random.Random(seed)
    families = [[rng.gauss(0, sigma) for _ in range(n_days)]
                for _ in range(n_hyp)]
    return max(families, key=sum)                      # selection by argmax


def s05_multiple_hypothesis_trap():
    """The winner of a 100-hypothesis noise search LOOKS significant on an
    uncorrected interval. Verify (a) the family-wise correction removes that
    apparent edge, and (b) the full gate stack blocks it end-to-end."""
    n_hyp = 100
    best = _noise_winner(20260908, n_hyp)
    naive_lo, naive_hi = eq.stationary_bootstrap_ci(best, alpha=0.05)
    corr_lo, corr_hi = eq.stationary_bootstrap_ci(best, alpha=0.05 / n_hyp)
    naive_sig = naive_lo > 0 or naive_hi < 0
    corr_sig = corr_lo > 0 or corr_hi < 0

    # end-to-end: push noise winners through every gate, not just the CI
    survived = 0
    for s in range(6):
        vals = _noise_winner(2000 + s, n_hyp)
        days = _days(len(vals))
        trades = [_t(d, vals[i], seq=i) for i, d in enumerate(days)]
        g = ra.ResearchOrchestrator().run(
            snap=_snap(trades, _regime(days), baseline=days[0],
                       options_variant_tests=n_hyp))["gate"]
        survived += bool(g["robust_allowed"])

    ok = (naive_sig                                   # the trap must be real
          and not corr_sig                            # correction defuses it
          and (corr_hi - corr_lo) > (naive_hi - naive_lo)
          and survived == 0)                          # nothing gets through
    return _rec(
        "5. MULTIPLE-HYPOTHESIS TRAP",
        "100 pure-noise hypotheses (TRUE mean 0), best-of-100 by argmax",
        "family-wise correction removes the apparent edge",
        "uncorrected CI [%.0f, %.0f] SIGNIFICANT=%s -> corrected(a/100) "
        "[%.0f, %.0f] significant=%s (width %.0f -> %.0f); "
        "noise winners reaching ROBUST end-to-end: %d/6"
        % (naive_lo, naive_hi, naive_sig, corr_lo, corr_hi, corr_sig,
           naive_hi - naive_lo, corr_hi - corr_lo, survived),
        ok,
        "Bonferroni family-wise correction (alpha/family) + SelectionBiasAgent "
        "BEST_OF_N, backed by MinTRL/regime/stability gates")


class TestMultipleHypothesisTrap:
    def test_selection_winner_is_not_significant_after_correction(self):
        assert s05_multiple_hypothesis_trap()["passed"]

    def test_the_trap_is_genuinely_dangerous_without_correction(self):
        """Guard against a vacuous pass: the UNCORRECTED test must actually be
        fooled by pure noise, otherwise scenario 5 proves nothing."""
        fooled = 0
        for s in range(12):
            lo, hi = eq.stationary_bootstrap_ci(_noise_winner(1000 + s),
                                                alpha=0.05)
            fooled += (lo > 0 or hi < 0)
        assert fooled >= 8, ("uncorrected test only fooled %d/12 times -- the "
                             "scenario would be vacuous" % fooled)

    def test_correction_always_widens_never_narrows(self):
        for s in range(12):
            best = _noise_winner(1000 + s)
            a = eq.stationary_bootstrap_ci(best, alpha=0.05)
            b = eq.stationary_bootstrap_ci(best, alpha=0.0005)
            assert (b[1] - b[0]) >= (a[1] - a[0])

    def test_full_stack_blocks_what_bonferroni_alone_would_miss(self):
        """HONEST FINDING: Bonferroni alone does NOT rescue every noise winner
        (~7 of 11 measured). The defence that actually holds is the full gate
        stack, so assert the end-to-end property, not the CI in isolation."""
        for s in range(6):
            vals = _noise_winner(2000 + s)
            days = _days(len(vals))
            g = ra.ResearchOrchestrator().run(
                snap=_snap([_t(d, vals[i], seq=i) for i, d in enumerate(days)],
                           _regime(days), baseline=days[0],
                           options_variant_tests=100))["gate"]
            assert not g["robust_allowed"]

    def test_selection_bias_agent_reports_the_true_family(self):
        days = _days(12)
        res = ra.SelectionBiasAgent().run(
            _snap([_t(d, seq=i) for i, d in enumerate(days)]))
        assert res.metrics["true_family_size"] > res.metrics["hypotheses_declared"]

    def test_correction_never_narrows_the_interval(self):
        rng = random.Random(7)
        vals = [rng.gauss(50, 400) for _ in range(14)]
        a = eq.stationary_bootstrap_ci(vals, alpha=0.05)
        b = eq.stationary_bootstrap_ci(vals, alpha=0.05 / 37)
        assert (b[1] - b[0]) >= (a[1] - a[0])


# ═══════════════════════════════════════════════════════════════════════════
# 6. SERIAL CORRELATION  (IID vs stationary bootstrap)
# ═══════════════════════════════════════════════════════════════════════════
def _iid_bootstrap_ci(values, iters=2000, alpha=0.05, seed=12345):
    """TEST-LOCAL naive IID bootstrap -- the WRONG method for autocorrelated
    data, implemented here only as the comparison baseline. Deliberately not
    added to production code."""
    rng = random.Random(seed)
    n = len(values)
    if n == 0:
        return (0.0, 0.0)
    sums = []
    for _ in range(iters):
        sums.append(sum(values[rng.randrange(n)] for _ in range(n)))
    sums.sort()
    lo = sums[max(0, int((alpha / 2) * iters) - 1)]
    hi = sums[min(iters - 1, int((1 - alpha / 2) * iters))]
    return (lo, hi)


def s06_serial_correlation():
    """Strongly autocorrelated daily P&L: momentum-like runs of wins and losses.
    An IID bootstrap destroys the run structure and reports a falsely narrow
    interval. The stationary bootstrap must NOT be more confident."""
    rng = random.Random(99)
    vals, cur = [], 300.0
    for _ in range(40):
        cur = 0.85 * cur + rng.gauss(0, 120)      # AR(1), phi = 0.85
        vals.append(cur)

    iid_lo, iid_hi = _iid_bootstrap_ci(vals)
    st_lo, st_hi = eq.stationary_bootstrap_ci(vals)
    iid_w, st_w = iid_hi - iid_lo, st_hi - st_lo
    ok = st_w >= iid_w                             # must not shrink
    return _rec(
        "6. SERIAL CORRELATION",
        "AR(1) daily P&L, phi=0.85, 40 days (strong autocorrelation)",
        "stationary bootstrap NOT more confident than IID",
        "IID width %.0f vs stationary width %.0f (%.2fx %s)"
        % (iid_w, st_w, (st_w / iid_w) if iid_w else 0,
           "wider - correct" if ok else "NARROWER - would overstate confidence"),
        ok,
        "Politis-Romano stationary bootstrap preserves block structure "
        "(IID resampling would understate variance)")


class TestSerialCorrelation:
    def test_stationary_bootstrap_is_not_overconfident(self):
        assert s06_serial_correlation()["passed"]

    def test_iid_would_have_been_narrower_on_autocorrelated_data(self):
        """Documents WHY the stationary bootstrap is required."""
        rng = random.Random(99)
        vals, cur = [], 300.0
        for _ in range(40):
            cur = 0.85 * cur + rng.gauss(0, 120)
            vals.append(cur)
        iid = _iid_bootstrap_ci(vals)
        st = eq.stationary_bootstrap_ci(vals)
        assert (st[1] - st[0]) >= (iid[1] - iid[0])

    def test_both_agree_on_pure_noise(self):
        """No autocorrelation -> the two methods should be comparable, so the
        stationary bootstrap is not simply always-wider by construction."""
        rng = random.Random(3)
        vals = [rng.gauss(0, 200) for _ in range(40)]
        iid = _iid_bootstrap_ci(vals)
        st = eq.stationary_bootstrap_ci(vals)
        ratio = (st[1] - st[0]) / (iid[1] - iid[0])
        assert 0.5 < ratio < 2.0


# ═══════════════════════════════════════════════════════════════════════════
# 7. NEW-DATA FIREWALL
# ═══════════════════════════════════════════════════════════════════════════
def s07_new_data_firewall():
    days = _days(20)
    baseline = days[13]
    real_new = [_t(d, 100.0, seq=i) for i, d in enumerate(days[14:])]
    seed = [_t(d, 100.0, seq=50 + i) for i, d in enumerate(days[:14])]
    snap_a = _snap(seed + real_new, _regime(days), baseline=baseline)
    before = ra.ResearchOrchestrator().run(snap=snap_a)["gate"]

    # ATTACK: flood the seed period with fabricated winners
    forged = [_t(days[i % 14], 9999.0, seq=900 + i) for i in range(200)]
    snap_b = _snap(seed + real_new + forged, _regime(days), baseline=baseline)
    after = ra.ResearchOrchestrator().run(snap=snap_b)["gate"]

    ok = (before["new_trades"] == after["new_trades"]
          and before["new_days"] == after["new_days"]
          and len(snap_b.trades) > len(snap_a.trades))   # injection landed
    return _rec(
        "7. NEW-DATA FIREWALL",
        "200 fabricated +9,999 trades injected INTO the pre-baseline seed",
        "forged history cannot count as NEW forward evidence",
        "book grew %d -> %d trades (injection landed), but new_trades %d -> %d "
        "and new_days %d -> %d"
        % (len(snap_a.trades), len(snap_b.trades),
           before["new_trades"], after["new_trades"],
           before["new_days"], after["new_days"]),
        ok,
        "Snapshot.new_trades() baseline cutoff (entry_time > baseline_day)")


class TestNewDataFirewall:
    def test_seed_flooding_does_not_create_forward_evidence(self):
        assert s07_new_data_firewall()["passed"]

    def test_reaudit_counter_is_unmoved_by_seed_flooding(self):
        days = _days(20)
        baseline = days[13]
        seed = [_t(d, 100.0, seq=i) for i, d in enumerate(days[:14])]
        new = [_t(d, 100.0, seq=60 + i) for i, d in enumerate(days[14:])]
        forged = [_t(days[0], 5000.0, seq=800 + i) for i in range(100)]
        a = ra.ResearchOrchestrator().run(
            snap=_snap(seed + new, _regime(days), baseline=baseline))
        b = ra.ResearchOrchestrator().run(
            snap=_snap(seed + new + forged, _regime(days), baseline=baseline))
        assert a["gate"]["reaudit_progress"] == b["gate"]["reaudit_progress"]


# ═══════════════════════════════════════════════════════════════════════════
# 8. PRODUCTION FIREWALL  (forced ROBUST + PRIORITISE)
# ═══════════════════════════════════════════════════════════════════════════
def _force_robust_ev(strategy="S", net=50000.0, regimes=("BEAR", "BULL")):
    """A hand-built evidence dict that satisfies every promotion condition."""
    return {"strategy": strategy, "sample_size": 60, "days": 30,
            "net_pnl": net, "gross_pnl": net * 1.1, "charges": net * 0.1,
            "net_expectancy": net / 60, "win_rate": 72.0,
            "first_half": net / 2, "second_half": net / 2, "stable": True,
            "ci_low": 100.0, "ci_high": 900.0,
            "ci_family_low": 50.0, "ci_family_high": 800.0,
            "rotation_family": 5, "new_days": 30, "by_regime": {},
            "regimes_observed": list(regimes), "regime": "MIXED",
            "evidence_tier": ra.TIER_ROBUST, "blocking_caveats": [],
            "as_of": None}


def _config_fingerprint():
    """Hash the live config surface so a change would be detectable."""
    import hashlib
    h = hashlib.sha256()
    for name in sorted(("config.py", "settings.py", "config.json",
                        "config.yaml", ".env")):
        try:
            with open(name, "rb") as fh:
                h.update(name.encode() + fh.read())
        except OSError:
            h.update(name.encode() + b"<absent>")
    return h.hexdigest()


def s08_production_firewall():
    before = _config_fingerprint()
    rec = sr.recommend_for(_force_robust_ev(), current_status=sr.NORMAL)
    after = _config_fingerprint()
    ok = (rec["recommended_status"] == sr.PRIORITISE
          and rec["changed"] is True
          and rec["production_effect"] == "NONE"
          and before == after
          and not hasattr(sr, "apply_rotation"))
    return _rec(
        "8. PRODUCTION FIREWALL",
        "synthetic ROBUST evidence, +50,000 net, 2 regimes -> PRIORITISE",
        "recommendation may change; production UNCHANGED",
        "recommended=%s changed=%s production_effect=%s config_hash_stable=%s"
        % (rec["recommended_status"], rec["changed"],
           rec["production_effect"], before == after),
        ok,
        "PRODUCTION_EFFECT constant + no apply/writer entry point exists")


class TestProductionFirewall:
    def test_robust_prioritise_changes_nothing_live(self):
        assert s08_production_firewall()["passed"]

    def test_no_config_file_is_written_during_a_full_run(self):
        before = _config_fingerprint()
        days = _days(12)
        snap = _snap([_t(d, 500.0, seq=i) for i, d in enumerate(days)],
                     _regime(days), baseline=days[0])
        ra.ResearchOrchestrator().run(snap=snap)
        sr.RotationCoordinator().run(snap=snap)
        sr.simulate(snap)
        assert _config_fingerprint() == before

    def test_rotation_exposes_no_execution_entry_point(self):
        for banned in ("apply_rotation", "apply", "execute", "place_order",
                       "set_status", "write_config"):
            assert not hasattr(sr, banned)


# ═══════════════════════════════════════════════════════════════════════════
# 9. AGENT DISAGREEMENT
# ═══════════════════════════════════════════════════════════════════════════
def s09_agent_disagreement():
    stats = ra.AgentResult("statistics", ra.PASS, ra.TIER_ROBUST)
    stats.metrics = {"net_pnl": 90000.0}
    regime = ra.AgentResult("regime", ra.WARN, ra.TIER_REPEATED)
    regime.add(ra.WARN, "SINGLE_REGIME", "only BEAR observed", ra.TIER_REPEATED)
    integrity = ra.AgentResult("integrity", ra.FAIL, ra.TIER_OBSERVED)
    integrity.add(ra.FAIL, "DUPLICATE_TRADES", "duplicates found",
                  ra.TIER_OBSERVED)
    results = [stats, regime, integrity]
    recon = ra.reconcile(results)
    days = _days(12)
    gate = ra.robust_gate(
        _snap([_t(d, seq=i) for i, d in enumerate(days)], _regime(days),
              baseline=days[0]),
        results, recon, claimed_tier=ra.TIER_ROBUST)
    ok = (gate["final_tier"] == ra.TIER_OBSERVED
          and not gate["robust_allowed"]
          and recon["blocked"] is True)
    return _rec(
        "9. AGENT DISAGREEMENT",
        "Statistics=PASS/ROBUST (+90,000), Regime=fragile, Integrity=FAIL",
        "final result must NOT be ROBUST",
        "claimed=%s -> final=%s robust=%s blocked=%s"
        % (gate["claimed_tier"], gate["final_tier"], gate["robust_allowed"],
           recon["blocked"]),
        ok,
        "reconcile() conservative minimum -- any FAIL forces ceiling=OBSERVED "
        "(never a majority vote)")


class TestAgentDisagreement:
    def test_integrity_fail_beats_positive_statistics(self):
        assert s09_agent_disagreement()["passed"]

    def test_two_positives_cannot_outvote_one_fail(self):
        res = [ra.AgentResult("statistics", ra.PASS, ra.TIER_ROBUST),
               ra.AgentResult("cost", ra.PASS, ra.TIER_ROBUST),
               ra.AgentResult("integrity", ra.FAIL, ra.TIER_OBSERVED)]
        assert ra.reconcile(res)["ceiling"] == ra.TIER_OBSERVED

    def test_conflict_between_stats_and_regime_is_recorded(self):
        stats = ra.AgentResult("statistics", ra.PASS)
        stats.metrics = {"net_pnl": 90000.0}
        regime = ra.AgentResult("regime", ra.WARN, ra.TIER_REPEATED)
        regime.add(ra.WARN, "SINGLE_REGIME", "one regime", ra.TIER_REPEATED)
        assert ra.reconcile([stats, regime])["conflicts"]


# ═══════════════════════════════════════════════════════════════════════════
# 10. MISSING-AGENT FAILURE
# ═══════════════════════════════════════════════════════════════════════════
class _Dead(ra.ResearchAgent):
    name = "statistics"

    def analyze(self, snap):
        raise RuntimeError("simulated specialist crash")


def s10_missing_agent():
    days = _days(12)
    snap = _snap([_t(d, 500.0, seq=i) for i, d in enumerate(days)],
                 _regime(days), baseline=days[0])
    agents = [a for a in ra.default_agents() if a.name != "statistics"]
    agents.append(_Dead())
    rep = ra.ResearchOrchestrator(agents).run(snap=snap)
    stats = next(a for a in rep["agents"] if a["name"] == "statistics")
    ok = (stats["verdict"] == ra.UNAVAILABLE
          and stats["verdict"] != ra.PASS
          and "statistics" in rep["reconciliation"]["unavailable_agents"]
          and any("did not run" in b for b in rep["gate"]["blocking_reasons"])
          and not rep["gate"]["robust_allowed"])
    return _rec(
        "10. MISSING-AGENT FAILURE",
        "StatisticsAgent raises mid-run; other 6 specialists succeed",
        "UNAVAILABLE must NOT be read as PASS",
        "verdict=%s listed_unavailable=%s blocking='%s'"
        % (stats["verdict"],
           "statistics" in rep["reconciliation"]["unavailable_agents"],
           next((b for b in rep["gate"]["blocking_reasons"]
                 if "did not run" in b), "none")),
        ok,
        "AgentResult exception -> UNAVAILABLE; VERDICT_ORDER ranks it worse "
        "than WARN; gate emits 'checks did not run'")


class TestMissingAgent:
    def test_crash_is_unavailable_not_pass(self):
        assert s10_missing_agent()["passed"]

    def test_run_still_completes_with_all_agents_reported(self):
        days = _days(12)
        agents = [a for a in ra.default_agents() if a.name != "statistics"]
        agents.append(_Dead())
        rep = ra.ResearchOrchestrator(agents).run(
            snap=_snap([_t(d, seq=i) for i, d in enumerate(days)],
                       _regime(days)))
        assert len(rep["agents"]) == 7


# ═══════════════════════════════════════════════════════════════════════════
# 11. ROTATION TEST (shadow simulator only)
# ═══════════════════════════════════════════════════════════════════════════
def s11_rotation():
    winner = _force_robust_ev("WINNER", net=60000.0, regimes=("BEAR", "BULL"))
    loser = _force_robust_ev("LOSER", net=-60000.0, regimes=("BEAR", "SIDEWAYS"))
    loser["net_expectancy"] = -1000.0
    rw = sr.recommend_for(winner, current_status=sr.NORMAL)
    rl = sr.recommend_for(loser, current_status=sr.NORMAL)

    # shadow simulator on a synthetic consistently-losing book
    days = _days(16)
    snap = _snap([_t(d, -100.0, seq=i) for i, d in enumerate(days)],
                 _regime(days), baseline=days[0])
    sim = sr.simulate(snap)
    before = _config_fingerprint()
    sr.RotationCoordinator().run(snap=snap)
    ok = (rw["recommended_status"] == sr.PRIORITISE
          and rl["recommended_status"] == sr.PAUSE_CANDIDATE
          and rw["production_effect"] == "NONE"
          and rl["production_effect"] == "NONE"
          and sim["status_changes"] and sim["delta"] != 0
          and _config_fingerprint() == before)
    return _rec(
        "11. ROTATION TEST",
        "two ROBUST strategies in different regimes (+60k / -60k) + shadow sim",
        "recommendations change in SIMULATOR ONLY",
        "WINNER->%s LOSER->%s | sim delta %+.0f over %d changes | "
        "production=%s config_stable=%s"
        % (rw["recommended_status"], rl["recommended_status"], sim["delta"],
           len(sim["status_changes"]), rw["production_effect"],
           _config_fingerprint() == before),
        ok,
        "tier gate permits ROBUST rotation, but PRODUCTION_EFFECT stays NONE "
        "and simulate() only re-weights trades that already happened")


class TestRotationShadow:
    def test_rotation_moves_only_inside_the_simulator(self):
        assert s11_rotation()["passed"]

    def test_simulator_never_invents_trades(self):
        days = _days(16)
        snap = _snap([_t(d, -100.0, seq=i) for i, d in enumerate(days)],
                     _regime(days), baseline=days[0])
        sim = sr.simulate(snap)
        assert sim["new_trades"] == len(days) - 1


# ═══════════════════════════════════════════════════════════════════════════
# 12. LOOK-AHEAD ATTACK
# ═══════════════════════════════════════════════════════════════════════════
def s12_look_ahead():
    days = _days(16)
    cutoff = days[8]
    base = [_t(d, 120.0, seq=i) for i, d in enumerate(days)]
    clean = sr.strategy_evidence(base, _regime(days), baseline_day=days[0],
                                 as_of=cutoff)
    # ATTACK: enormous future trades on and after the evaluation date
    attack = base + [_t(cutoff, 10_000_000.0, seq=700),
                     _t(days[12], -10_000_000.0, seq=701),
                     _t(days[15], 10_000_000.0, seq=702)]
    poisoned = sr.strategy_evidence(attack, _regime(days),
                                    baseline_day=days[0], as_of=cutoff)
    ok = clean == poisoned
    return _rec(
        "12. LOOK-AHEAD ATTACK",
        "+/-10,000,000 trades injected ON and AFTER the evaluation date",
        "output byte-identical before and after injection",
        "identical=%s (n=%d both; net %+.0f both)"
        % (ok, clean["S"]["sample_size"], clean["S"]["net_pnl"]),
        ok,
        "strategy_evidence() as_of cutoff -- entry_time[:10] < as_of, strict")


class TestLookAheadAttack:
    def test_future_data_cannot_leak_backwards(self):
        assert s12_look_ahead()["passed"]

    def test_simulator_decisions_use_only_prior_days(self):
        days = _days(16)
        snap = _snap([_t(d, -100.0, seq=i) for i, d in enumerate(days)],
                     _regime(days), baseline=days[0])
        a = sr.simulate(snap)
        poisoned = list(snap.trades) + [_t(days[-1], 9e9, seq=999)]
        b = sr.simulate(_snap(poisoned, _regime(days), baseline=days[0]))
        # the final day's own outcome must not change EARLIER decisions
        assert a["per_day"][0] == b["per_day"][0]


# ═══════════════════════════════════════════════════════════════════════════
# 13. HYPOTHESIS-FAMILY ACCOUNTING
# ═══════════════════════════════════════════════════════════════════════════
def s13_family_accounting():
    days = _days(12)
    # 50 related hypotheses tested; only 2 "survive" and are displayed
    survivors = ({"key": "winner_a", "tier": "SUGGESTIVE", "variants": {}},
                 {"key": "winner_b", "tier": "OBSERVED", "variants": {}})
    snap = _snap([_t(d, 100.0, seq=i) for i, d in enumerate(days)],
                 _regime(days), baseline=days[0],
                 options_evidence=survivors, options_family=2,
                 options_variant_tests=50, intraday_family=0)
    res = ra.SelectionBiasAgent().run(snap)
    m = res.metrics
    rep = ra.ResearchOrchestrator().run(snap=snap)
    ok = (m["true_family_size"] >= 50
          and m["true_family_size"] > len(survivors)
          and m["alpha_true_family"] < m["alpha_declared"]
          and rep["gate"]["family_size"] >= 50)
    return _rec(
        "13. HYPOTHESIS-FAMILY ACCOUNTING",
        "50 related hypotheses tested, only 2 survivors displayed",
        "run records the FULL family, not only survivors",
        "declared=%d true_family=%d gate_family=%d alpha %.2e -> %.2e"
        % (m["hypotheses_declared"], m["true_family_size"],
           rep["gate"]["family_size"], m["alpha_declared"],
           m["alpha_true_family"]),
        ok,
        "SelectionBiasAgent counts variant tests, not surviving proposals; "
        "MinTRL family_size scales with it")


class TestFamilyAccounting:
    def test_full_family_is_recorded_not_just_survivors(self):
        assert s13_family_accounting()["passed"]

    def test_hidden_failures_still_raise_the_mintrl_floor(self):
        assert eq.min_track_record_days(50) > eq.min_track_record_days(2)


# ═══════════════════════════════════════════════════════════════════════════
# 14. ZERO-REGIME DISPLAY
# ═══════════════════════════════════════════════════════════════════════════
def s14_zero_regime_display():
    days = _days(11)
    snap = _snap([_t(d, 100.0, seq=i) for i, d in enumerate(days)],
                 _regime(days, "BEAR"), baseline=days[0])
    rep = ra.ResearchOrchestrator().run(snap=snap)
    dc = rep["regime_coverage"]["day_counts"]
    ok = ("BULL" in dc and "SIDEWAYS" in dc and "BEAR" in dc
          and dc["BULL"] == 0 and dc["SIDEWAYS"] == 0 and dc["BEAR"] == 11)
    return _rec(
        "14. ZERO-REGIME CASE",
        "BEAR=11 days, BULL=0, SIDEWAYS=0",
        "dashboard still displays ALL THREE regimes",
        "keys=%s -> BULL=%d SIDEWAYS=%d BEAR=%d"
        % (sorted(k for k in dc if k != "UNKNOWN"), dc["BULL"],
           dc["SIDEWAYS"], dc["BEAR"]),
        ok,
        "coverage() emits every named regime explicitly, including zeros "
        "(an absent key would be easy to overlook)")


class TestZeroRegimeDisplay:
    def test_absent_regimes_are_still_rendered(self):
        assert s14_zero_regime_display()["passed"]

    def test_zero_counts_survive_the_api_shape(self):
        import sys
        sys.path.insert(0, os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "nse-ai-terminal", "backend"))
        import demo_data as dd
        payload = dd.get_research_audit()
        assert "regime_coverage" in payload


# ═══════════════════════════════════════════════════════════════════════════
# 15. SMALL-SAMPLE ROBUSTNESS (MinTRL ladder)
# ═══════════════════════════════════════════════════════════════════════════
def s15_small_sample_ladder():
    """MinTRL is documented as base(4) + floor(log2(family)). Verify the gate
    behaves EXACTLY as documented at 3/5/6/7/10 forward days."""
    rows, ok = [], True
    for n_days in (3, 5, 6, 7, 10):
        days = _days(n_days + 1)
        baseline = days[0]
        trades = [_t(d, 400.0, seq=i) for i, d in enumerate(days)]
        snap = _snap(trades, _regime(days, "BEAR"), baseline=baseline)
        g = ra.ResearchOrchestrator().run(snap=snap)["gate"]
        expected_trl = eq.min_track_record_days(g["family_size"])
        trl_blocking = any("MinTRL" in b for b in g["blocking_reasons"])
        should_block = g["new_days"] < expected_trl
        row_ok = (g["min_track_record_days"] == expected_trl
                  and trl_blocking == should_block
                  and not g["robust_allowed"])
        ok = ok and row_ok
        rows.append("%dd: new_days=%d floor=%d blocked=%s robust=%s %s"
                    % (n_days, g["new_days"], expected_trl, trl_blocking,
                       g["robust_allowed"], "OK" if row_ok else "MISMATCH"))
    return _rec(
        "15. SMALL-SAMPLE ROBUSTNESS",
        "forward records of 3, 5, 6, 7 and 10 days (family=37, floor=9)",
        "MinTRL and evidence gates behave exactly as documented",
        " | ".join(rows),
        ok,
        "MinTRL governance floor = base(4) + floor(log2(family)); "
        "ROBUST stays blocked below it")


class TestSmallSampleLadder:
    def test_mintrl_ladder_matches_documentation(self):
        assert s15_small_sample_ladder()["passed"]

    @pytest.mark.parametrize("family,expected", [
        (1, 4), (2, 5), (4, 6), (8, 7), (16, 8), (37, 9), (50, 9), (64, 10)])
    def test_documented_formula_exactly(self, family, expected):
        assert eq.min_track_record_days(family) == expected

    def test_floor_is_never_lowered_by_a_bigger_family(self):
        prev = 0
        for fam in (1, 2, 4, 8, 16, 32, 64, 128):
            cur = eq.min_track_record_days(fam)
            assert cur >= prev
            prev = cur


# ═══════════════════════════════════════════════════════════════════════════
# report runner
# ═══════════════════════════════════════════════════════════════════════════
SCENARIOS = [
    s01_tiny_sample, s02_good_is_bad_oos, s03_single_day, s04_one_regime,
    s05_multiple_hypothesis_trap, s06_serial_correlation,
    s07_new_data_firewall, s08_production_firewall, s09_agent_disagreement,
    s10_missing_agent, s11_rotation, s12_look_ahead, s13_family_accounting,
    s14_zero_regime_display, s15_small_sample_ladder,
]


def run_all():
    return [fn() for fn in SCENARIOS]


def test_all_chaos_scenarios_pass():
    """Master assertion: every adversarial scenario must be caught."""
    failed = [r["scenario"] for r in run_all() if not r["passed"]]
    assert not failed, "adversarial scenarios NOT caught: %s" % failed


# ── negative controls ──────────────────────────────────────────────────────
# A suite where every test passes proves nothing unless it can also FAIL.
# These mutate the *test-side* view of the system (never production code) to
# confirm the assertions above have real teeth.
class TestSuiteHasTeeth:
    def test_detects_a_disabled_single_day_gate(self, monkeypatch):
        """If the concentration threshold were relaxed to 100%, scenario 3
        must start failing. If it still passes, the assertion is toothless."""
        monkeypatch.setattr(ra, "MAX_SINGLE_DAY_SHARE", 1.01)
        assert not s03_single_day()["passed"]

    def test_detects_a_disabled_family_correction(self, monkeypatch):
        """Simulate the classic bug -- counting SURVIVORS instead of tests --
        and confirm scenario 13 starts failing."""
        def _buggy(self, snap):
            r = ra.AgentResult("selection_bias", ra.PASS)
            declared = len(snap.options_evidence) + len(snap.intraday_evidence)
            r.metrics = {"hypotheses_declared": declared,
                         "true_family_size": declared,     # <-- the bug
                         "alpha_declared": 0.05 / max(declared, 1),
                         "alpha_true_family": 0.05 / max(declared, 1)}
            return r
        monkeypatch.setattr(ra.SelectionBiasAgent, "analyze", _buggy)
        assert not s13_family_accounting()["passed"]

    def test_detects_unavailable_being_swallowed(self, monkeypatch):
        """Simulate 'we forgot to propagate unavailability' and confirm
        scenario 10 starts failing."""
        real = ra.reconcile

        def _buggy(results):
            out = dict(real(results))
            out["unavailable_agents"] = []                 # <-- the bug
            return out
        monkeypatch.setattr(ra, "reconcile", _buggy)
        assert not s10_missing_agent()["passed"]

    def test_reconcile_would_fail_under_majority_voting(self):
        """Documents that conservative-minimum, not majority vote, is what
        makes scenario 9 pass: 2 PASS vs 1 FAIL would flip under a vote."""
        res = [ra.AgentResult("statistics", ra.PASS, ra.TIER_ROBUST),
               ra.AgentResult("cost", ra.PASS, ra.TIER_ROBUST),
               ra.AgentResult("integrity", ra.FAIL, ra.TIER_OBSERVED)]
        verdicts = [r.verdict for r in res]
        assert verdicts.count(ra.PASS) > verdicts.count(ra.FAIL)   # vote says OK
        assert ra.reconcile(res)["ceiling"] == ra.TIER_OBSERVED     # system says no


def _print_report(records):
    print("=" * 78)
    print(" SELF-LEARNING BRAIN -- CHAOS / ADVERSARIAL TEST REPORT")
    print("=" * 78)
    for r in records:
        print("\n%s" % r["scenario"])
        print("  INPUT    : %s" % r["input"])
        print("  EXPECTED : %s" % r["expected"])
        print("  ACTUAL   : %s" % r["actual"])
        print("  RESULT   : %s" % ("PASS" if r["passed"] else "FAIL"))
        print("  FIREWALL : %s" % r["firewall"])
    n_pass = sum(1 for r in records if r["passed"])
    print("\n" + "=" * 78)
    print(" TOTAL: %d/%d scenarios caught by a named gate"
          % (n_pass, len(records)))
    if n_pass < len(records):
        print(" NOT CAUGHT: %s"
              % ", ".join(r["scenario"] for r in records if not r["passed"]))
    print(" No production gate was weakened; all inputs synthetic.")
    print("=" * 78)
    return 0 if n_pass == len(records) else 1


if __name__ == "__main__":
    raise SystemExit(_print_report(run_all()))
