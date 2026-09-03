"""Offline tests for forward_test.py -- the out-of-sample evidence accumulator.

Everything runs against a synthetic temp intraday DB and a temp forward-test
ledger. No real DB, no network. We assert:
    * per-day evaluation deltas (simulable and non-simulable)
    * idempotent accumulation + one-time baseline stamping
    * the OBSERVED -> SUGGESTIVE -> REPEATED -> ROBUST tier ladder, and crucially
      that ROBUST cannot be earned from the seed window alone (firewall)
    * favourable-direction handling for the ICS guardrail (delta<0 supports it)
    * sync_tiers writes evidence_tier but never a human status
"""
import sqlite3

import pytest

import forward_test as ft
import learning_engine as le


def _make_intraday(path, trades):
    conn = sqlite3.connect(str(path))
    conn.execute("""CREATE TABLE id_positions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        symbol TEXT, sector TEXT, setup_type TEXT, ics INTEGER,
        entry_time TEXT, exit_time TEXT, exit_reason TEXT,
        net_pnl REAL, gross_pnl REAL, charges_total REAL, status TEXT,
        entry_price REAL, target REAL, stop_loss REAL, shares INTEGER)""")
    _insert(conn, trades)
    conn.close()
    return str(path)


def _insert(conn, trades):
    for t in trades:
        row = {"symbol": None, "sector": None, "setup_type": "X", "ics": 70,
               "entry_time": None, "exit_time": None, "exit_reason": "sq",
               "net_pnl": 0.0, "gross_pnl": None, "charges_total": 10.0,
               "status": "CLOSED", "entry_price": 100.0, "target": 102.0,
               "stop_loss": 99.0, "shares": 10, **t}
        if row["gross_pnl"] is None:
            row["gross_pnl"] = row["net_pnl"]
        conn.execute(
            """INSERT INTO id_positions
               (symbol,sector,setup_type,ics,entry_time,exit_time,exit_reason,
                net_pnl,gross_pnl,charges_total,status,entry_price,target,
                stop_loss,shares)
               VALUES (:symbol,:sector,:setup_type,:ics,:entry_time,:exit_time,
                       :exit_reason,:net_pnl,:gross_pnl,:charges_total,:status,
                       :entry_price,:target,:stop_loss,:shares)""", row)
    conn.commit()


def _t(day, setup="X", net=100.0, ics=70, hour=10):
    return {"setup_type": setup, "ics": ics, "net_pnl": net,
            "entry_time": f"2026-08-{day}T{hour:02d}:30:00",
            "exit_time": f"2026-08-{day}T15:15:00"}


def _mk_hyp(key="intraday.setup.disable.momentum_swing"):
    return {h.key: h for h in le.hypotheses()}[key]


# --------------------------------------------------------------------------
# per-day evaluation
# --------------------------------------------------------------------------
def test_evaluate_day_simulable_delta():
    # removing 'Momentum Swing' (a -200 loser) should raise the day's net
    rows = [{"setup_type": "Momentum Swing", "net_pnl": -200.0,
             "entry_time": "2026-08-20T10:00:00"},
            {"setup_type": "INTRADAY_ALERT", "net_pnl": 150.0,
             "entry_time": "2026-08-20T11:00:00"}]
    ev = ft.evaluate_day(rows, _mk_hyp())
    assert ev["n_actual"] == 2 and ev["n_hypo"] == 1
    assert ev["actual_net"] == -50.0 and ev["hypo_net"] == 150.0
    assert ev["delta"] == 200.0 and ev["simulable"] == 1


def test_evaluate_day_non_simulable_is_null():
    rows = [{"setup_type": "X", "net_pnl": 10.0,
             "entry_time": "2026-08-20T10:00:00"}]
    ev = ft.evaluate_day(rows, _mk_hyp("intraday.hypo.wider_target"))
    assert ev["simulable"] == 0 and ev["delta"] is None and ev["n_hypo"] is None


# --------------------------------------------------------------------------
# accumulation + baseline
# --------------------------------------------------------------------------
def test_accumulate_idempotent_and_baseline(tmp_path):
    idb = _make_intraday(tmp_path / "id.db", [
        _t("20", setup="Momentum Swing", net=-200.0),
        _t("20", setup="INTRADAY_ALERT", net=150.0),
        _t("21", setup="INTRADAY_ALERT", net=80.0)])
    fdb = str(tmp_path / "ft.db")
    n1 = ft.accumulate(db_path=idb, store_path=fdb)
    n2 = ft.accumulate(db_path=idb, store_path=fdb)  # re-run: no new rows
    assert n1 == n2                                  # same (day,key) upserted
    # one row per (day, hypothesis): 2 days * 7 hypotheses
    obs = ft._load_observations(None, fdb)
    assert len(obs) == 2 * len(le.hypotheses())
    bl = ft._baseline(fdb)
    assert bl["day"] == "2026-08-21" and bl["trades"] == 3


def test_baseline_stamped_once(tmp_path):
    idb = tmp_path / "id.db"
    conn = sqlite3.connect(str(idb))
    conn.execute("""CREATE TABLE id_positions (
        id INTEGER PRIMARY KEY AUTOINCREMENT, symbol TEXT, sector TEXT,
        setup_type TEXT, ics INTEGER, entry_time TEXT, exit_time TEXT,
        exit_reason TEXT, net_pnl REAL, gross_pnl REAL, charges_total REAL,
        status TEXT, entry_price REAL, target REAL, stop_loss REAL,
        shares INTEGER)""")
    _insert(conn, [_t("20", net=100.0)])
    conn.close()
    fdb = str(tmp_path / "ft.db")
    ft.accumulate(db_path=str(idb), store_path=fdb)
    assert ft._baseline(fdb)["day"] == "2026-08-20"
    # add a later day and re-accumulate -> baseline must NOT move
    conn = sqlite3.connect(str(idb))
    _insert(conn, [_t("25", net=50.0)])
    conn.close()
    ft.accumulate(db_path=str(idb), store_path=fdb)
    assert ft._baseline(fdb)["day"] == "2026-08-20"     # unchanged


# --------------------------------------------------------------------------
# tier ladder
# --------------------------------------------------------------------------
def test_tier_observed_when_too_few_days(tmp_path):
    idb = _make_intraday(tmp_path / "id.db", [
        _t("20", setup="Momentum Swing", net=-100.0)])
    fdb = str(tmp_path / "ft.db")
    ft.accumulate(db_path=idb, store_path=fdb)
    e = ft.evidence("intraday.setup.disable.momentum_swing", fdb)
    # only 1 usable day -> cannot be SUGGESTIVE
    assert e["tier"] == le.TIER_OBSERVED


def test_tier_repeated_but_not_robust_from_seed(tmp_path, monkeypatch):
    monkeypatch.setattr(ft, "MIN_OOS_DAYS", 2)
    # 4 seed days, each favouring 'remove Momentum Swing'; all within baseline
    trades = []
    for d in ("20", "21", "22", "23"):
        trades += [_t(d, setup="Momentum Swing", net=-200.0),
                   _t(d, setup="INTRADAY_ALERT", net=150.0)]
    idb = _make_intraday(tmp_path / "id.db", trades)
    fdb = str(tmp_path / "ft.db")
    ft.accumulate(db_path=idb, store_path=fdb)
    e = ft.evidence("intraday.setup.disable.momentum_swing", fdb)
    assert e["repeated"] is True
    assert e["new_days"] == 0                 # nothing beyond the baseline
    assert e["tier"] == le.TIER_REPEATED      # NOT ROBUST from seed alone


def test_tier_robust_needs_new_days(tmp_path, monkeypatch):
    monkeypatch.setattr(ft, "MIN_OOS_DAYS", 2)
    idb = tmp_path / "id.db"
    conn = sqlite3.connect(str(idb))
    conn.execute("""CREATE TABLE id_positions (
        id INTEGER PRIMARY KEY AUTOINCREMENT, symbol TEXT, sector TEXT,
        setup_type TEXT, ics INTEGER, entry_time TEXT, exit_time TEXT,
        exit_reason TEXT, net_pnl REAL, gross_pnl REAL, charges_total REAL,
        status TEXT, entry_price REAL, target REAL, stop_loss REAL,
        shares INTEGER)""")
    # baseline window: 2 days
    for d in ("20", "21"):
        _insert(conn, [_t(d, setup="Momentum Swing", net=-200.0),
                       _t(d, setup="INTRADAY_ALERT", net=150.0)])
    conn.close()
    fdb = str(tmp_path / "ft.db")
    ft.accumulate(db_path=str(idb), store_path=fdb)   # stamps baseline @ 21
    # now 2 GENUINELY NEW days beyond the baseline
    conn = sqlite3.connect(str(idb))
    for d in ("25", "26"):
        _insert(conn, [_t(d, setup="Momentum Swing", net=-200.0),
                       _t(d, setup="INTRADAY_ALERT", net=150.0)])
    conn.close()
    ft.accumulate(db_path=str(idb), store_path=fdb)
    e = ft.evidence("intraday.setup.disable.momentum_swing", fdb)
    assert e["new_days"] == 2 and e["repeated"] is True
    assert e["ci_low"] > 0                    # every day favourable
    assert e["tier"] == le.TIER_ROBUST


def test_non_simulable_stays_observed(tmp_path):
    trades = []
    for d in ("20", "21", "22", "23"):
        trades.append(_t(d, net=100.0))
    idb = _make_intraday(tmp_path / "id.db", trades)
    fdb = str(tmp_path / "ft.db")
    ft.accumulate(db_path=idb, store_path=fdb)
    e = ft.evidence("intraday.hypo.wider_target", fdb)
    assert e["simulable"] is False and e["tier"] == le.TIER_OBSERVED


# --------------------------------------------------------------------------
# favourable direction for the ICS guardrail (delta<0 SUPPORTS keeping 70)
# --------------------------------------------------------------------------
def test_ics_guardrail_negative_delta_is_favorable(tmp_path, monkeypatch):
    monkeypatch.setattr(ft, "MIN_OOS_DAYS", 2)
    # each day: a high-ICS loser and a low-ICS winner. Raising the gate to 75
    # keeps only the loser -> raised book is worse -> delta<0 -> supports 70.
    trades = []
    for d in ("20", "21", "22", "23"):
        trades += [_t(d, ics=80, net=-100.0), _t(d, ics=70, net=200.0)]
    idb = _make_intraday(tmp_path / "id.db", trades)
    fdb = str(tmp_path / "ft.db")
    ft.accumulate(db_path=idb, store_path=fdb)
    e = ft.evidence("intraday.ics_bucket.75_84", fdb)
    assert e["favorable_if_positive"] is False
    # favourable total is positive even though the raw delta was negative
    assert e["total_delta_favorable"] > 0
    assert e["repeated"] is True


# --------------------------------------------------------------------------
# summary / sync_tiers / audit
# --------------------------------------------------------------------------
def test_summary_orders_by_tier(tmp_path, monkeypatch):
    monkeypatch.setattr(ft, "MIN_OOS_DAYS", 2)
    trades = []
    for d in ("20", "21", "22", "23"):
        trades += [_t(d, setup="Momentum Swing", net=-200.0),
                   _t(d, setup="INTRADAY_ALERT", net=150.0)]
    idb = _make_intraday(tmp_path / "id.db", trades)
    fdb = str(tmp_path / "ft.db")
    ft.accumulate(db_path=idb, store_path=fdb)
    rows = ft.summary(fdb)
    tiers = [le.TIER_ORDER[r["tier"]] for r in rows]
    assert tiers == sorted(tiers, reverse=True)


def test_sync_tiers_writes_tier_not_status(tmp_path, monkeypatch):
    monkeypatch.setattr(ft, "MIN_OOS_DAYS", 2)
    trades = []
    for d in ("20", "21", "22", "23"):
        trades += [_t(d, setup="Momentum Swing", net=-200.0),
                   _t(d, setup="INTRADAY_ALERT", net=150.0)]
    idb = _make_intraday(tmp_path / "id.db", trades)
    fdb = str(tmp_path / "ft.db")
    shadow = str(tmp_path / "shadow.db")
    ft.accumulate(db_path=idb, store_path=fdb)
    # seed the shadow ledger with the matching proposal at PROPOSED
    rec = le.Recommendation(
        key="intraday.setup.disable.momentum_swing", title="t", param="p",
        current="c", suggested="s", evidence="e", expected_impact="0",
        confidence="MEDIUM", sample_size=5, severity="WARN")
    le.store_recommendations([rec], shadow)
    n = ft.sync_tiers(store_path=fdb, shadow_path=shadow)
    assert n >= 1
    row = {r["key"]: r for r in le.list_recommendations(None, shadow)}[
        "intraday.setup.disable.momentum_swing"]
    assert row["evidence_tier"] == le.TIER_REPEATED   # tier updated
    assert row["status"] == "PROPOSED"                # human lane untouched


def test_audit_report_counts_new_trades(tmp_path):
    idb = tmp_path / "id.db"
    conn = sqlite3.connect(str(idb))
    conn.execute("""CREATE TABLE id_positions (
        id INTEGER PRIMARY KEY AUTOINCREMENT, symbol TEXT, sector TEXT,
        setup_type TEXT, ics INTEGER, entry_time TEXT, exit_time TEXT,
        exit_reason TEXT, net_pnl REAL, gross_pnl REAL, charges_total REAL,
        status TEXT, entry_price REAL, target REAL, stop_loss REAL,
        shares INTEGER)""")
    _insert(conn, [_t("20", net=100.0), _t("20", net=-50.0)])
    conn.close()
    fdb = str(tmp_path / "ft.db")
    ft.accumulate(db_path=str(idb), store_path=fdb)   # baseline = 2 trades
    rep = ft.audit_report(fdb)
    assert rep["baseline_trades"] == 2
    assert rep["new_comparable_trades"] == 0
    assert rep["reaudit_ready"] is False
    # add a new day -> new trades should be counted
    conn = sqlite3.connect(str(idb))
    _insert(conn, [_t("25", net=10.0)])
    conn.close()
    ft.accumulate(db_path=str(idb), store_path=fdb)
    rep2 = ft.audit_report(fdb)
    assert rep2["new_comparable_trades"] == 1


def test_bootstrap_ci_sign(tmp_path):
    lo, hi = ft._bootstrap_ci([100.0, 120.0, 90.0, 110.0])
    assert lo > 0 and hi > 0                          # all-positive -> CI > 0
    lo2, hi2 = ft._bootstrap_ci([100.0, -100.0, 100.0, -100.0])
    assert lo2 < 0 < hi2                               # straddles zero


def test_cli_accumulate_then_summary(tmp_path, capsys, monkeypatch):
    idb = _make_intraday(tmp_path / "id.db", [
        _t("20", setup="Momentum Swing", net=-200.0),
        _t("20", setup="INTRADAY_ALERT", net=150.0)])
    fdb = str(tmp_path / "ft.db")
    monkeypatch.setattr(le, "INTRADAY_DB", idb)
    monkeypatch.setattr(ft, "FORWARD_DB", fdb)
    assert ft.main(["--accumulate"]) == 0
    assert "observation" in capsys.readouterr().out
    assert ft.main(["--summary"]) == 0
    assert "intraday" in capsys.readouterr().out


# --------------------------------------------------------------------------
# evidence-quality gate (evidence_quality.py)
#
# The gate exists because on the real paper book EVERY simulable hypothesis
# reached REPEATED, and 'disable momentum swing' had a bootstrap CI excluding
# zero -- one new-day check away from ROBUST -- on a sample that straddles the
# 2026-08-27/28 production-config change (daily cap 4 + ICS gate 78->72).
# --------------------------------------------------------------------------
import evidence_quality as eq  # noqa: E402


def test_quality_gate_demotes_evidence_that_flips_across_the_break(tmp_path,
                                                                   monkeypatch):
    """Sign flips between epochs -> the pooled number averages two
    contradictory findings, so it cannot rise above OBSERVED."""
    monkeypatch.setattr(ft, "MIN_OOS_DAYS", 2)
    trades = []
    # before the break: Momentum Swing loses, so removing it HELPS
    for day in ("25", "26"):
        trades += [_t(day, setup="Momentum Swing", net=-300.0),
                   _t(day, setup="INTRADAY_ALERT", net=200.0)]
    # after the break: Momentum Swing wins, so removing it HURTS
    for day in ("28", "29"):
        trades += [_t(day, setup="Momentum Swing", net=400.0),
                   _t(day, setup="INTRADAY_ALERT", net=-100.0)]
    idb = _make_intraday(tmp_path / "id.db", trades)
    fdb = str(tmp_path / "ft.db")
    ft.accumulate(db_path=idb, store_path=fdb)

    ev = ft.evidence("intraday.setup.disable.momentum_swing", fdb)
    assert eq.CAVEAT_EPOCH_INCONSISTENT in ev["quality_caveats"]
    assert ev["tier"] == le.TIER_OBSERVED
    assert ev["epoch_replicated"] is False


def test_replication_across_the_break_is_not_penalised(tmp_path, monkeypatch):
    """Same sign in both epochs is replication across independently configured
    regimes -- evidence FOR the effect, so the break must not cap it."""
    monkeypatch.setattr(ft, "MIN_OOS_DAYS", 2)
    trades = []
    for day in ("25", "26", "28", "29"):
        trades += [_t(day, setup="Momentum Swing", net=-300.0),
                   _t(day, setup="INTRADAY_ALERT", net=200.0)]
    idb = _make_intraday(tmp_path / "id.db", trades)
    fdb = str(tmp_path / "ft.db")
    ft.accumulate(db_path=idb, store_path=fdb)

    ev = ft.evidence("intraday.setup.disable.momentum_swing", fdb)
    assert ev["epoch_replicated"] is True
    assert eq.CAVEAT_EPOCH_BREAK not in ev["quality_caveats"]
    assert eq.CAVEAT_EPOCH_INCONSISTENT not in ev["quality_caveats"]


def test_quality_gate_leaves_single_epoch_evidence_alone(tmp_path, monkeypatch):
    """The gate must not fire on a clean sample, or it would block everything."""
    monkeypatch.setattr(ft, "MIN_OOS_DAYS", 2)
    trades = []
    for day in ("24", "25", "26", "27"):        # all pre-break, all uncapped
        trades += [_t(day, setup="Momentum Swing", net=-300.0),
                   _t(day, setup="INTRADAY_ALERT", net=200.0)]
    idb = _make_intraday(tmp_path / "id.db", trades)
    fdb = str(tmp_path / "ft.db")
    ft.accumulate(db_path=idb, store_path=fdb)

    ev = ft.evidence("intraday.setup.disable.momentum_swing", fdb)
    assert ev["quality_caveats"] == []
    assert ev["tier_capped_by_quality"] is False
    assert ev["tier"] == ev["tier_uncapped"]


def test_quality_gate_flags_removal_on_a_capacity_bound_day(tmp_path,
                                                            monkeypatch):
    """When the permitted trades are volatile, the refill that would have taken
    the freed slot could plausibly have wiped out the apparent gain."""
    monkeypatch.setattr(ft, "MIN_OOS_DAYS", 2)
    # post-break days sitting exactly at the enforced cap of 4
    trades = []
    for day in ("28", "31"):
        trades += [_t(day, setup="Momentum Swing", net=-300.0)]
        for net in (900.0, -800.0, 60.0):
            trades += [_t(day, setup="INTRADAY_ALERT", net=net)]
    idb = _make_intraday(tmp_path / "id.db", trades)
    fdb = str(tmp_path / "ft.db")
    ft.accumulate(db_path=idb, store_path=fdb)

    ev = ft.evidence("intraday.setup.disable.momentum_swing", fdb)
    assert eq.CAVEAT_CAPACITY_BOUND in ev["quality_caveats"]
    assert ev["tier"] in (le.TIER_OBSERVED, le.TIER_SUGGESTIVE)


def test_certain_refill_does_not_trigger_the_capacity_cap(tmp_path,
                                                          monkeypatch):
    """The mirror case: if every permitted trade returns the same amount there
    is no refill uncertainty, so the objection does not apply."""
    monkeypatch.setattr(ft, "MIN_OOS_DAYS", 2)
    trades = []
    for day in ("28", "31"):
        trades += [_t(day, setup="Momentum Swing", net=-300.0)]
        trades += [_t(day, setup="INTRADAY_ALERT", net=100.0) for _ in range(3)]
    idb = _make_intraday(tmp_path / "id.db", trades)
    fdb = str(tmp_path / "ft.db")
    ft.accumulate(db_path=idb, store_path=fdb)
    ev = ft.evidence("intraday.setup.disable.momentum_swing", fdb)
    assert eq.CAVEAT_CAPACITY_BOUND not in ev["quality_caveats"]


def test_quality_gate_never_promotes(tmp_path, monkeypatch):
    """A caveat is a ceiling. Evidence already at OBSERVED stays there."""
    monkeypatch.setattr(ft, "MIN_OOS_DAYS", 2)
    trades = [_t("26", setup="Momentum Swing", net=-300.0),
              _t("28", setup="INTRADAY_ALERT", net=200.0)]
    idb = _make_intraday(tmp_path / "id.db", trades)
    fdb = str(tmp_path / "ft.db")
    ft.accumulate(db_path=idb, store_path=fdb)
    ev = ft.evidence("intraday.setup.disable.momentum_swing", fdb)
    assert ev["tier"] == le.TIER_OBSERVED


# --------------------------------------------------------------------------
# statistical power / multiple comparisons
#
# The structural gates (epoch, capacity) can all be satisfied by an effect that
# is still indistinguishable from noise. These pin the fourth objection: a
# consistent SIGN is not the same as a detectable EFFECT, and a register of
# hypotheses scanned at once produces apparent winners by construction.
# --------------------------------------------------------------------------
def test_bootstrap_alpha_widens_the_interval():
    vals = [120.0, -40.0, 260.0, 15.0, -90.0, 300.0]
    lo95, hi95 = ft._bootstrap_ci(vals, alpha=0.05)
    lo01, hi01 = ft._bootstrap_ci(vals, alpha=0.01)
    assert lo01 <= lo95
    assert hi01 >= hi95


def test_bootstrap_alpha_cannot_exceed_bootstrap_resolution():
    """A family correction can demand a percentile finer than the resampling
    supports; it must clamp rather than index off the end of the array."""
    vals = [10.0, -5.0, 20.0]
    lo, hi = ft._bootstrap_ci(vals, iters=200, alpha=1e-9)
    assert lo <= hi          # did not invert or raise


def test_effect_indistinguishable_from_zero_cannot_be_repeated(tmp_path,
                                                               monkeypatch):
    """Both halves positive, but the interval spans zero -- SUGGESTIVE at most."""
    monkeypatch.setattr(ft, "MIN_OOS_DAYS", 2)
    trades = []
    # alternating large win / large loss days: sign of the sum is positive but
    # the day-to-day spread is far too wide to separate from zero
    for i, day in enumerate(("28", "31", "01", "02")):
        net = 4000.0 if i % 2 == 0 else -3800.0
        trades.append(_t(day, setup="Momentum Swing", net=net))
        trades.append(_t(day, setup="INTRADAY_ALERT", net=10.0))
    idb = _make_intraday(tmp_path / "id.db", trades)
    fdb = str(tmp_path / "ft.db")
    ft.accumulate(db_path=idb, store_path=fdb)
    ev = ft.evidence("intraday.setup.disable.momentum_swing", fdb)
    if ev["ci_low"] <= 0 <= ev["ci_high"]:
        assert eq.CAVEAT_CI_CROSSES_ZERO in ev["quality_caveats"]
        assert ev["tier"] in (le.TIER_OBSERVED, le.TIER_SUGGESTIVE)


def test_family_corrected_interval_is_reported_and_is_wider(tmp_path):
    trades = []
    for day in ("28", "31", "01"):
        trades.append(_t(day, setup="Momentum Swing", net=-300.0))
        trades.append(_t(day, setup="INTRADAY_ALERT", net=120.0))
    idb = _make_intraday(tmp_path / "id.db", trades)
    fdb = str(tmp_path / "ft.db")
    ft.accumulate(db_path=idb, store_path=fdb)
    ev = ft.evidence("intraday.setup.disable.momentum_swing", fdb)
    assert ev["family_size"] > 1
    assert ev["ci_family_low"] <= ev["ci_low"]
    assert ev["ci_family_high"] >= ev["ci_high"]


def test_statistical_caveats_only_ever_lower_the_tier(tmp_path):
    """The gate is one-directional: it may never raise a tier."""
    trades = []
    for day in ("28", "31", "01"):
        trades.append(_t(day, setup="Momentum Swing", net=-300.0))
        trades.append(_t(day, setup="INTRADAY_ALERT", net=120.0))
    idb = _make_intraday(tmp_path / "id.db", trades)
    fdb = str(tmp_path / "ft.db")
    ft.accumulate(db_path=idb, store_path=fdb)
    for ev in ft.summary(fdb):
        assert (le.TIER_ORDER[ev["tier"]]
                <= le.TIER_ORDER[ev["tier_uncapped"]])


def test_non_simulable_hypothesis_still_carries_every_key(tmp_path):
    """The early return must not hand back a dict missing the new fields --
    a KeyError in a report is a crash, not a caveat."""
    trades = [_t("28", setup="Momentum Swing", net=-300.0)]
    idb = _make_intraday(tmp_path / "id.db", trades)
    fdb = str(tmp_path / "ft.db")
    ft.accumulate(db_path=idb, store_path=fdb)
    required = ("tier_uncapped", "quality_caveats", "ci_family_low",
                "ci_family_high", "family_size", "capacity_tested",
                "epoch_replicated", "tier_capped_by_quality")
    for ev in ft.summary(fdb):
        for k in required:
            assert k in ev, "%s missing %s" % (ev["key"], k)
