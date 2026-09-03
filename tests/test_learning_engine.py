"""Offline tests for learning_engine.py (shadow-mode self-learning).

Everything runs against a synthetic temp intraday DB and a temp shadow ledger --
no real DB, no network. We assert that the analyzers turn known outcomes into
the right recommendations, that ranking puts CRIT first, and -- most important
for the firewall -- that a human's ACCEPTED/REJECTED status survives a
re-generation and that --no-store writes nothing.
"""
import sqlite3

import pytest

import learning_engine as le

GATES = {"ICS_ENTRY": 70, "TARGET_RR": 2.2, "MAX_TRADES_PER_DAY": 4}


@pytest.fixture(autouse=True)
def _small_min(monkeypatch):
    # keep the synthetic samples small but still "actionable"
    monkeypatch.setattr(le, "MIN_ACTIONABLE_N", 3)
    yield


def _make_db(path, trades):
    conn = sqlite3.connect(str(path))
    conn.execute("""CREATE TABLE id_positions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        symbol TEXT, sector TEXT, setup_type TEXT, ics INTEGER,
        entry_time TEXT, exit_time TEXT, exit_reason TEXT,
        net_pnl REAL, gross_pnl REAL, charges_total REAL, status TEXT,
        entry_price REAL, target REAL, stop_loss REAL, shares INTEGER)""")
    for t in trades:
        conn.execute(
            """INSERT INTO id_positions
               (symbol, sector, setup_type, ics, entry_time, exit_time,
                exit_reason, net_pnl, gross_pnl, charges_total, status,
                entry_price, target, stop_loss, shares)
               VALUES (:symbol,:sector,:setup_type,:ics,:entry_time,:exit_time,
                       :exit_reason,:net_pnl,:gross_pnl,:charges_total,:status,
                       :entry_price,:target,:stop_loss,:shares)""",
            {**{k: None for k in ("symbol", "sector", "setup_type", "ics",
                                  "entry_time", "exit_time", "exit_reason",
                                  "net_pnl", "gross_pnl", "charges_total",
                                  "entry_price", "target", "stop_loss",
                                  "shares")},
             "status": "CLOSED", **t})
    conn.commit()
    conn.close()
    return str(path)


def _trade(setup="X", ics=70, hour=10, net=100.0, gross=None, charges=10.0,
           status="CLOSED", entry_price=100.0, target=102.0, stop_loss=99.0,
           shares=10, day="17"):
    return {"setup_type": setup, "ics": ics,
            "entry_time": f"2026-08-{day}T{hour:02d}:30:00",
            "exit_time": f"2026-08-{day}T15:15:00", "exit_reason": "squareoff",
            "net_pnl": net, "gross_pnl": (net if gross is None else gross),
            "charges_total": charges, "status": status,
            "entry_price": entry_price, "target": target,
            "stop_loss": stop_loss, "shares": shares}


# --------------------------------------------------------------------------
def test_load_only_closed_with_pnl(tmp_path):
    db = _make_db(tmp_path / "id.db", [
        _trade(net=100.0),
        _trade(net=None),                 # no pnl -> excluded
        _trade(net=50.0, status="OPEN"),  # not closed -> excluded
    ])
    rows = le.load_closed_trades(db)
    assert len(rows) == 1 and rows[0]["net_pnl"] == 100.0


def test_setup_disable_and_prioritize(tmp_path):
    trades = ([_trade(setup="Loser", net=-200.0) for _ in range(5)]
              + [_trade(setup="Winner", net=+150.0) for _ in range(5)])
    rows = le.load_closed_trades(_make_db(tmp_path / "id.db", trades))
    recs = le.analyze_setups(rows, GATES)
    keys = {r.key: r for r in recs}
    assert "intraday.setup.disable.loser" in keys
    assert keys["intraday.setup.disable.loser"].severity == "WARN"
    assert "intraday.setup.prioritize.winner" in keys
    assert keys["intraday.setup.prioritize.winner"].severity == "INFO"


def test_setup_small_sample_ignored(tmp_path):
    trades = [_trade(setup="Tiny", net=-500.0) for _ in range(2)]  # < MIN(3)
    rows = le.load_closed_trades(_make_db(tmp_path / "id.db", trades))
    assert le.analyze_setups(rows, GATES) == []


def test_block_losing_hour(tmp_path):
    trades = [_trade(hour=11, net=-120.0) for _ in range(4)]
    rows = le.load_closed_trades(_make_db(tmp_path / "id.db", trades))
    recs = le.analyze_time_of_day(rows, GATES)
    assert any(r.key == "intraday.block_hour.11" for r in recs)


def test_ics_bucket_negative_flagged(tmp_path):
    trades = [_trade(ics=80, net=-300.0) for _ in range(4)]
    rows = le.load_closed_trades(_make_db(tmp_path / "id.db", trades))
    recs = le.analyze_ics_buckets(rows, GATES)
    assert any(r.key == "intraday.ics_bucket.75_84" for r in recs)


def test_cost_context_flagged(tmp_path):
    # gross small, charges large -> charges > 50% of |gross|. The old single
    # 'cost_drag' blob is now a non-actionable CONTEXT note; the real levers are
    # the split hypotheses H3/H4/H5 emitted by analyze_cost_levers.
    trades = [_trade(net=-90.0, gross=10.0, charges=100.0) for _ in range(4)]
    rows = le.load_closed_trades(_make_db(tmp_path / "id.db", trades))
    recs = le.analyze_costs(rows, GATES)
    assert len(recs) == 1 and recs[0].key == "intraday.cost_context"
    assert recs[0].severity == "INFO"          # observation, not an action
    # and the old blob key is gone entirely
    assert all(r.key != "intraday.cost_drag" for r in recs)


def test_cost_levers_split_into_h3_h4_h5(tmp_path):
    trades = [_trade(net=-50.0, gross=10.0, charges=60.0) for _ in range(6)]
    rows = le.load_closed_trades(_make_db(tmp_path / "id.db", trades))
    keys = {r.key for r in le.analyze_cost_levers(rows, GATES)}
    assert keys == {"intraday.hypo.min_reward_1_5",
                    "intraday.hypo.daily_cap",
                    "intraday.hypo.wider_target"}


def test_wider_target_is_not_simulable(tmp_path):
    trades = [_trade(net=-50.0) for _ in range(6)]
    rows = le.load_closed_trades(_make_db(tmp_path / "id.db", trades))
    h5 = [r for r in le.analyze_cost_levers(rows, GATES)
          if r.key == "intraday.hypo.wider_target"][0]
    assert h5.sample_size == 0                 # cannot be evaluated in-sample
    assert "simulable" in h5.evidence.lower()


def test_overall_negative_is_crit(tmp_path):
    trades = [_trade(net=-100.0) for _ in range(5)]
    rows = le.load_closed_trades(_make_db(tmp_path / "id.db", trades))
    recs = le.analyze_overall(rows, GATES)
    assert len(recs) == 1
    assert recs[0].key == "intraday.overall_ev" and recs[0].severity == "CRIT"


def test_generate_ranks_crit_first(tmp_path):
    trades = ([_trade(setup="Loser", hour=11, net=-200.0) for _ in range(6)]
              + [_trade(setup="Winner", hour=10, net=+150.0) for _ in range(4)])
    db = _make_db(tmp_path / "id.db", trades)
    recs = le.generate(db_path=db, store_path=str(tmp_path / "shadow.db"),
                       persist=False)
    assert recs and recs[0].severity == "CRIT"
    # severity is non-increasing
    order = [le.SEV_ORDER[r.severity] for r in recs]
    assert order == sorted(order, reverse=True)


def test_no_store_writes_nothing(tmp_path):
    db = _make_db(tmp_path / "id.db",
                  [_trade(setup="Loser", net=-200.0) for _ in range(5)])
    shadow = tmp_path / "shadow.db"
    le.generate(db_path=db, store_path=str(shadow), persist=False)
    assert not shadow.exists()


def test_store_upsert_preserves_human_status(tmp_path):
    shadow = str(tmp_path / "shadow.db")
    rec = le.Recommendation(
        key="intraday.setup.disable.loser", title="t", param="p",
        current="c", suggested="s", evidence="old evidence",
        expected_impact="-1000", confidence="MEDIUM", sample_size=5,
        severity="WARN")
    le.store_recommendations([rec], shadow)
    assert le.set_status("intraday.setup.disable.loser", "ACCEPTED", shadow)

    # re-store with refreshed evidence -> status must remain ACCEPTED
    rec.evidence = "new evidence"
    le.store_recommendations([rec], shadow)
    allrecs = {r["key"]: r for r in le.list_recommendations(None, shadow)}
    row = allrecs["intraday.setup.disable.loser"]
    assert row["status"] == "ACCEPTED"
    assert row["evidence"] == "new evidence"
    # excluded from the open list
    open_keys = [r["key"] for r in le.list_recommendations("PROPOSED", shadow)]
    assert "intraday.setup.disable.loser" not in open_keys


def test_list_orders_by_severity(tmp_path):
    shadow = str(tmp_path / "shadow.db")
    mk = lambda k, sev: le.Recommendation(
        key=k, title=k, param="", current="", suggested="", evidence="",
        expected_impact="0", confidence="LOW", sample_size=1, severity=sev)
    le.store_recommendations([mk("a", "INFO"), mk("b", "CRIT"),
                              mk("c", "WARN")], shadow)
    rows = le.list_recommendations(None, shadow)
    assert [r["severity"] for r in rows] == ["CRIT", "WARN", "INFO"]


def test_empty_db_no_recs(tmp_path):
    db = _make_db(tmp_path / "id.db", [])
    assert le.generate(db_path=db, store_path=str(tmp_path / "s.db"),
                       persist=False) == []


def test_confidence_thresholds(monkeypatch):
    monkeypatch.setattr(le, "MIN_ACTIONABLE_N", 8)
    assert le._confidence(25) == "HIGH"
    assert le._confidence(10) == "MEDIUM"
    assert le._confidence(3) == "LOW"


def test_slug():
    assert le._slug("Breakout Watch (near resistance)") == \
        "breakout_watch_near_resistance"


def test_cli_no_store_runs(capsys, tmp_path, monkeypatch):
    rows = le.load_closed_trades(_make_db(
        tmp_path / "id.db",
        [_trade(setup="Loser", net=-200.0) for _ in range(5)]))
    # generate() -> load_closed_trades(INTRADAY_DB); patch it to our rows
    monkeypatch.setattr(le, "load_closed_trades", lambda *a, **k: rows)
    rc = le.main(["--no-store", "--json"])
    assert rc == 0
    assert "intraday" in capsys.readouterr().out


# --------------------------------------------------------------------------
# evidence tier (auto lane) -- distinct from status (human lane)
# --------------------------------------------------------------------------
def test_insample_tier_never_above_suggestive(monkeypatch):
    monkeypatch.setattr(le, "MIN_ACTIONABLE_N", 8)
    assert le._insample_tier(2) == le.TIER_OBSERVED     # below actionable n
    assert le._insample_tier(8) == le.TIER_SUGGESTIVE   # enough n
    assert le._insample_tier(1000) == le.TIER_SUGGESTIVE  # never REPEATED/ROBUST
    # ordering is monotone so a dashboard can compare tiers
    assert (le.TIER_ORDER[le.TIER_OBSERVED] < le.TIER_ORDER[le.TIER_SUGGESTIVE]
            < le.TIER_ORDER[le.TIER_REPEATED] < le.TIER_ORDER[le.TIER_ROBUST])


def test_generate_sets_evidence_tier(tmp_path):
    trades = [_trade(setup="Loser", net=-200.0) for _ in range(6)]
    db = _make_db(tmp_path / "id.db", trades)
    recs = le.generate(db_path=db, store_path=str(tmp_path / "s.db"),
                       persist=False)
    # in-sample analysis can never self-declare REPEATED/ROBUST
    assert recs
    assert all(r.evidence_tier in (le.TIER_OBSERVED, le.TIER_SUGGESTIVE)
               for r in recs)


def test_set_status_rejects_unknown_status(tmp_path):
    shadow = str(tmp_path / "shadow.db")
    rec = le.Recommendation(
        key="k", title="t", param="p", current="c", suggested="s",
        evidence="e", expected_impact="0", confidence="LOW", sample_size=1,
        severity="INFO")
    le.store_recommendations([rec], shadow)
    with pytest.raises(ValueError):
        le.set_status("k", "TOTALLY_BOGUS", shadow)
    # every lifecycle value + legacy ACCEPTED/APPLIED is accepted
    for s in ("PROPOSED", "FORWARD_TEST", "REPEATED_SIGNAL",
              "ROBUST_CANDIDATE", "REJECTED", "ACCEPTED", "APPLIED"):
        assert le.set_status("k", s, shadow)


def test_promote_and_reject_aliases(tmp_path):
    shadow = str(tmp_path / "shadow.db")
    rec = le.Recommendation(
        key="k", title="t", param="p", current="c", suggested="s",
        evidence="e", expected_impact="0", confidence="LOW", sample_size=1,
        severity="INFO")
    le.store_recommendations([rec], shadow)
    assert le.promote("k", le.STATUS_FORWARD_TEST, shadow)
    row = {r["key"]: r for r in le.list_recommendations(None, shadow)}["k"]
    assert row["status"] == "FORWARD_TEST"
    assert le.reject("k", shadow)
    row = {r["key"]: r for r in le.list_recommendations(None, shadow)}["k"]
    assert row["status"] == "REJECTED"


def test_set_evidence_tier_and_upsert_preserves_it(tmp_path):
    shadow = str(tmp_path / "shadow.db")
    rec = le.Recommendation(
        key="k", title="t", param="p", current="c", suggested="s",
        evidence="old", expected_impact="0", confidence="LOW", sample_size=5,
        severity="WARN", evidence_tier=le.TIER_SUGGESTIVE)
    le.store_recommendations([rec], shadow)
    # forward_test.py upgrades the tier out-of-band
    assert le.set_evidence_tier("k", le.TIER_ROBUST, shadow)
    # a later learning_engine re-run (fresh SUGGESTIVE) must NOT clobber it
    rec.evidence = "new"
    rec.evidence_tier = le.TIER_SUGGESTIVE
    le.store_recommendations([rec], shadow)
    row = {r["key"]: r for r in le.list_recommendations(None, shadow)}["k"]
    assert row["evidence_tier"] == le.TIER_ROBUST   # preserved
    assert row["evidence"] == "new"                 # but evidence refreshed
    with pytest.raises(ValueError):
        le.set_evidence_tier("k", "NONSENSE", shadow)


# --------------------------------------------------------------------------
# hypothesis predicate registry (shared with forward_test.py)
# --------------------------------------------------------------------------
def test_hypotheses_registry_keys_and_flags():
    hs = {h.key: h for h in le.hypotheses()}
    # the five Request-B splits + the two guardrail/prioritise checks
    assert "intraday.setup.disable.momentum_swing" in hs
    assert "intraday.setup.disable.breakout_watch_near_resistance" in hs
    assert "intraday.hypo.min_reward_1_5" in hs
    assert "intraday.hypo.daily_cap" in hs
    assert "intraday.hypo.wider_target" in hs
    assert "intraday.setup.prioritize.intraday_alert" in hs
    assert "intraday.ics_bucket.75_84" in hs
    # wider-target is explicitly non-simulable
    assert hs["intraday.hypo.wider_target"].simulable is False
    # raising ICS is a guardrail: a *negative* delta supports keeping 70
    assert hs["intraday.ics_bucket.75_84"].favorable_if_positive is False


def test_predicate_min_reward_filters_small_targets():
    rows = [_trade(target=102.0),   # 2.0% reward -> keep
            _trade(target=101.0),   # 1.0% reward -> drop
            _trade(target=103.5)]   # 3.5% reward -> keep
    kept = le._keep_min_reward(rows, 1.5)
    assert len(kept) == 2


def test_predicate_daily_cap_takes_first_n_per_day():
    rows = [_trade(hour=9, day="20"), _trade(hour=10, day="20"),
            _trade(hour=11, day="20"), _trade(hour=12, day="20"),
            _trade(hour=9, day="21")]
    kept = le._keep_daily_cap(rows, 3)
    # 3 from day 20 (earliest), 1 from day 21
    assert len(kept) == 4
    day20 = [r for r in kept if r["entry_time"].startswith("2026-08-20")]
    assert len(day20) == 3


def test_predicate_setup_and_ics_filters():
    rows = [_trade(setup="Momentum Swing"), _trade(setup="INTRADAY_ALERT"),
            _trade(setup="INTRADAY_ALERT")]
    assert len(le._keep_not_setup(rows, "Momentum Swing")) == 2
    assert len(le._keep_only_setup(rows, "INTRADAY_ALERT")) == 2
    ics_rows = [_trade(ics=70), _trade(ics=76), _trade(ics=80)]
    assert len(le._keep_ics_ge(ics_rows, 75)) == 2


# --------------------------------------------------------------------------
# evidence-quality caveats on recommendations (evidence_quality.py)
# --------------------------------------------------------------------------
import evidence_quality as eq  # noqa: E402


def test_recommendations_flagged_when_effect_flips_across_the_break(tmp_path):
    """Momentum Swing losing before the 08-27/28 config change and winning after
    it means the pooled recommendation averages two contradictory findings."""
    trades = ([_trade(setup="Momentum Swing", net=-300.0, day="26")] * 12
              + [_trade(setup="Momentum Swing", net=400.0, day="28")] * 12)
    db = _make_db(tmp_path / "id.db", trades)
    recs = le.generate(db_path=db, store_path=str(tmp_path / "s.db"),
                       persist=False)
    flagged = [r for r in recs
               if eq.CAVEAT_EPOCH_INCONSISTENT in r.quality_caveats]
    assert flagged, [(r.key, r.quality_caveats) for r in recs]
    for r in flagged:
        assert r.evidence_tier == le.TIER_OBSERVED


def test_recommendations_not_penalised_when_effect_replicates(tmp_path):
    """Same sign either side of the break is replication, not confounding."""
    trades = ([_trade(setup="Momentum Swing", net=-300.0, day="26")] * 12
              + [_trade(setup="Momentum Swing", net=-300.0, day="28")] * 12)
    db = _make_db(tmp_path / "id.db", trades)
    recs = le.generate(db_path=db, store_path=str(tmp_path / "s.db"),
                       persist=False)
    hyp_keys = {h.key for h in le.hypotheses()}
    backed = [r for r in recs
              if r.key == "intraday.setup.disable.momentum_swing"]
    assert backed, [r.key for r in recs if r.key in hyp_keys]
    for r in backed:
        assert eq.CAVEAT_EPOCH_BREAK not in r.quality_caveats
        assert eq.CAVEAT_EPOCH_INCONSISTENT not in r.quality_caveats


def test_unregistered_recommendation_keeps_the_pooling_caveat(tmp_path):
    """A recommendation with no hypothesis behind it was pooled unchecked, so it
    must still carry the plain EPOCH_BREAK caveat."""
    trades = ([_trade(setup="Momentum Swing", net=-300.0, day="26")] * 12
              + [_trade(setup="Momentum Swing", net=-300.0, day="28")] * 12)
    db = _make_db(tmp_path / "id.db", trades)
    recs = le.generate(db_path=db, store_path=str(tmp_path / "s.db"),
                       persist=False)
    hyp_keys = {h.key for h in le.hypotheses()}
    others = [r for r in recs if r.key not in hyp_keys]
    assert others
    assert any(eq.CAVEAT_EPOCH_BREAK in r.quality_caveats for r in others)


def test_single_epoch_book_keeps_its_insample_tier(tmp_path):
    """The gate must not fire on a clean book -- otherwise it blocks everything."""
    trades = [_trade(setup="Momentum Swing", net=-300.0, day="26")] * 24
    db = _make_db(tmp_path / "id.db", trades)
    recs = le.generate(db_path=db, store_path=str(tmp_path / "s.db"),
                       persist=False)
    assert recs
    setup_recs = [r for r in recs if "setup" in r.key and "ics" not in r.key]
    assert setup_recs
    for r in setup_recs:
        assert eq.CAVEAT_EPOCH_BREAK not in r.quality_caveats
        assert r.evidence_tier == le.TIER_SUGGESTIVE


def test_ics_recommendation_flagged_when_ics_barely_varies(tmp_path):
    """Real shape: ICS is 70 for ~85% of trades, and 80/85 select the same set,
    so an ICS threshold recommendation cannot rise above OBSERVED."""
    trades = ([_trade(ics=70, net=50.0, day="26")] * 60
              + [_trade(ics=75, net=-300.0, day="26")] * 9
              + [_trade(ics=85, net=-80.0, day="26")] * 2)
    db = _make_db(tmp_path / "id.db", trades)
    recs = le.generate(db_path=db, store_path=str(tmp_path / "s.db"),
                       persist=False)
    ics_recs = [r for r in recs if "ics" in r.key.lower()]
    assert ics_recs, [r.key for r in recs]
    for r in ics_recs:
        assert eq.CAVEAT_DEGENERATE_SWEEP in r.quality_caveats
        assert eq.CAVEAT_IDENTICAL_THRESHOLDS in r.quality_caveats
        assert r.evidence_tier == le.TIER_OBSERVED


def _rec(key="k1", tier=le.TIER_OBSERVED, caveats=None):
    return le.Recommendation(
        key=key, title="t", param="p", current="c", suggested="s",
        evidence="e", expected_impact="i", confidence="LOW", sample_size=5,
        severity="INFO", evidence_tier=tier,
        quality_caveats=list(caveats or []))


def test_store_preserves_forward_test_upgrade_when_clean(tmp_path):
    """A REPEATED earned out-of-sample must survive a fresh in-sample pass."""
    db = str(tmp_path / "s.db")
    le.store_recommendations([_rec()], db)
    le.set_evidence_tier("k1", le.TIER_REPEATED, db)
    le.store_recommendations([_rec(tier=le.TIER_OBSERVED)], db)
    stored = {r["key"]: r for r in le.list_recommendations(path=db, status=None)}
    assert stored["k1"]["evidence_tier"] == le.TIER_REPEATED


def test_store_lowers_stale_tier_when_a_caveat_appears(tmp_path):
    """A ceiling must apply retroactively: a tier awarded before a flaw was
    detected cannot outlive the detection of that flaw."""
    db = str(tmp_path / "s.db")
    le.store_recommendations([_rec()], db)
    le.set_evidence_tier("k1", le.TIER_REPEATED, db)
    le.store_recommendations([_rec(caveats=[eq.CAVEAT_EPOCH_BREAK])], db)
    stored = {r["key"]: r for r in le.list_recommendations(path=db, status=None)}
    assert stored["k1"]["evidence_tier"] == le.TIER_OBSERVED


def test_store_never_raises_an_existing_tier(tmp_path):
    db = str(tmp_path / "s.db")
    le.store_recommendations([_rec(tier=le.TIER_OBSERVED)], db)
    le.store_recommendations([_rec(tier=le.TIER_SUGGESTIVE)], db)
    stored = {r["key"]: r for r in le.list_recommendations(path=db, status=None)}
    assert stored["k1"]["evidence_tier"] == le.TIER_OBSERVED
