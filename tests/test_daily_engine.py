"""
Tests for the daily_engine morning pipeline.

Covers the required scenarios from the master prompt and the safety assertions:
    * Kronos discovers V / O / V+O / Kronos-only
    * Kronos unavailable / OUR unavailable / VIVEK unavailable
    * stale data, gap-up, risk violation, duplicate dedup
    * BEAR / SIDEWAYS / BULL regimes
    * VIVEK & OUR are never mutated by Kronos
    * Kronos alone can never create ENTRY READY
    * stale data can never be ENTRY READY
    * outcome snapshot is created (and is immutable, Kronos = metadata only)
    * the engine places NO paper/broker orders

Everything runs offline: the Kronos torch subprocess and market data are not touched.
"""
import json
import os
import re
import tempfile

import pytest

from daily_engine import (
    confluence,
    entry as entry_mod,
    kronos_confirm,
    our_adapter,
    candidates,
    pipeline,
    report as report_mod,
    telemetry,
)
from daily_engine.vivek_adapter import SIG_CONFIRMED_BUY, SIG_BUY, SIG_HOLD, SIG_SELL


# ── builders ──────────────────────────────────────────────────────────────────
def _levels(entry_low=100.0, entry_high=102.0, stop=95.0):
    return {
        "entry_low": entry_low, "entry_high": entry_high, "stop": stop,
        "risk_per_unit": round(entry_low - stop, 2),
        "target_1": 110.0, "target_2": 120.0, "target_3": None,
        "rr_ratio": 2.0, "rr_t1": 1.5, "rr_t2": 2.0, "rr_t3": None,
        "expected_holding": "1-3 weeks",
    }


def _kronos(state="FAVORABLE", contradictory=False, probs=(0.7, 0.6, 0.8)):
    if state == kronos_confirm.UNAVAILABLE:
        return kronos_confirm.unavailable_state()
    by_h = {}
    for h, p in zip((5, 10, 20), probs):
        by_h[h] = {"prob_up": p, "exp_move_pct": (p - 0.5) * 10, "pred_high": None,
                   "pred_low": None, "move_std_pct": 2.0}
    return {"state": state, "score": round(sum(probs) / 3, 3), "by_h": by_h,
            "favorable_horizons": sum(1 for p in probs if p >= 0.6),
            "contradictory": contradictory, "reason": None}


def _rec(symbol="TCS", vivek=SIG_CONFIRMED_BUY, our_score=76.0, our_state="STRONG",
         with_levels=True, kronos_state="FAVORABLE", contradictory=False,
         freshness="FRESH", last_close=101.0, in_vivek=None, in_our=None, in_kronos=None):
    our = None
    if our_score is not None:
        our = {"score": our_score, "state": our_state,
               "levels": _levels() if with_levels else None,
               "setup_type": "pullback", "ind": {}}
    kro = _kronos(kronos_state, contradictory)
    iv = (vivek in (SIG_CONFIRMED_BUY, SIG_BUY)) if in_vivek is None else in_vivek
    io = (our is not None and our_score >= our_adapter.settings.MIN_SCORE) if in_our is None else in_our
    ik = (kro.get("state") == kronos_confirm.FAVORABLE) if in_kronos is None else in_kronos
    src = []
    if iv:
        src.append("VIVEK")
    if io:
        src.append("OUR")
    if ik:
        src.append("KRONOS")
    return {"symbol": symbol, "freshness": freshness, "source": "test", "last_close": last_close,
            "vivek": vivek, "our": our, "kronos": kro,
            "in_vivek": iv, "in_our": io, "in_kronos": ik, "discovery_source": src}


@pytest.fixture
def in_zone_price(monkeypatch):
    """Live price inside the entry zone; no pretrade subprocess."""
    monkeypatch.setattr("daily_engine.entry.data.live_price", lambda s: 101.0)
    monkeypatch.setattr("daily_engine.entry._run_pretrade", lambda *a, **k: {"verdict": "GO"})


# ── confluence categories / tiers (scenarios 1-4 + "all sets visible") ─────────
def test_confluence_all_seven_categories_and_tiers():
    cases = [
        ((True, True, True), confluence.CAT_KVO, 1),
        ((True, False, True), confluence.CAT_KV, 2),
        ((False, True, True), confluence.CAT_KO, 3),
        ((True, True, False), confluence.CAT_VO, 4),
        ((True, False, False), confluence.CAT_V, 5),
        ((False, True, False), confluence.CAT_O, 6),
        ((False, False, True), confluence.CAT_K, 7),
    ]
    for (v, o, k), cat, tier in cases:
        rec = {"in_vivek": v, "in_our": o, "in_kronos": k}
        assert confluence.categorize(rec) == cat
        assert confluence.tier_of(cat) == tier


def test_ranking_orders_by_tier_then_quality():
    recs = [
        _rec("K_ONLY", vivek=SIG_HOLD, our_score=None, kronos_state="FAVORABLE"),
        _rec("KVO", vivek=SIG_CONFIRMED_BUY, our_score=80, kronos_state="FAVORABLE"),
        _rec("O_ONLY", vivek=SIG_HOLD, our_score=60, kronos_state="NEUTRAL"),
    ]
    ranked = confluence.rank(candidates.union_records(recs))
    assert [r["symbol"] for r in ranked][0] == "KVO"          # tier 1 first
    assert ranked[0]["tier"] == 1 and ranked[-1]["tier"] == 7  # K-only last


# ── Kronos → state mapping ─────────────────────────────────────────────────────
def test_kronos_state_mapping():
    fav = kronos_confirm.to_state({"by_h": {"5": {"prob_up": 0.7}, "10": {"prob_up": 0.7}, "20": {"prob_up": 0.6}}})
    assert fav["state"] == kronos_confirm.FAVORABLE
    unf = kronos_confirm.to_state({"by_h": {"5": {"prob_up": 0.2}, "10": {"prob_up": 0.3}, "20": {"prob_up": 0.35}}})
    assert unf["state"] == kronos_confirm.UNFAVORABLE and unf["contradictory"] is True
    neu = kronos_confirm.to_state({"by_h": {"5": {"prob_up": 0.55}, "10": {"prob_up": 0.5}, "20": {"prob_up": 0.45}}})
    assert neu["state"] == kronos_confirm.NEUTRAL
    assert kronos_confirm.to_state(None)["state"] == kronos_confirm.UNAVAILABLE


# ── entry-readiness ─────────────────────────────────────────────────────────────
def test_entry_ready_happy_path(in_zone_price):
    rec = _rec()  # K+V+O, fresh, confirmed
    out = entry_mod.assess_entry(rec, run_pretrade=True)
    assert out["entry_status"] == entry_mod.READY
    assert out["risk"]["shares"] >= 1 and out["risk"]["total_risk"] > 0


def test_kronos_only_is_watch_never_ready(in_zone_price):
    # scenario 4 + "Kronos alone can never create a trade"
    rec = _rec("XYZ", vivek=SIG_HOLD, our_score=None, kronos_state="FAVORABLE")
    out = entry_mod.assess_entry(rec, run_pretrade=True)
    assert out["entry_status"] == entry_mod.WATCH
    assert out["entry_status"] != entry_mod.READY


def test_stale_data_never_ready(in_zone_price):
    # scenario 8
    rec = _rec(freshness="STALE")
    out = entry_mod.assess_entry(rec, run_pretrade=True)
    assert out["entry_status"] == entry_mod.WAIT
    assert any("STALE" in r.upper() for r in out["entry_reasons"])


def test_gap_up_beyond_zone_waits(monkeypatch):
    # scenario 10 — price gapped far above the entry zone
    monkeypatch.setattr("daily_engine.entry.data.live_price", lambda s: 130.0)
    monkeypatch.setattr("daily_engine.entry._run_pretrade", lambda *a, **k: {"verdict": "GO"})
    rec = _rec(last_close=101.0)
    out = entry_mod.assess_entry(rec, run_pretrade=True)
    assert out["entry_status"] == entry_mod.WAIT
    assert any("entry zone" in r or "gap" in r.lower() for r in out["entry_reasons"])


def test_risk_violation_not_ready(monkeypatch):
    # scenario 11 — risk-per-share so large that <1 share fits the budget ⇒ AVOID
    monkeypatch.setattr("daily_engine.entry.data.live_price", lambda s: 90000.0)
    monkeypatch.setattr("daily_engine.entry._run_pretrade", lambda *a, **k: {"verdict": "GO"})
    rec = _rec(last_close=90000.0)
    rec["our"]["levels"] = _levels(entry_low=90000.0, entry_high=90500.0, stop=50000.0)
    out = entry_mod.assess_entry(rec, run_pretrade=True)
    assert out["entry_status"] != entry_mod.READY


def test_pretrade_nogo_not_ready(monkeypatch):
    monkeypatch.setattr("daily_engine.entry.data.live_price", lambda s: 101.0)
    monkeypatch.setattr("daily_engine.entry._run_pretrade", lambda *a, **k: {"verdict": "NO-GO"})
    out = entry_mod.assess_entry(_rec(), run_pretrade=True)
    assert out["entry_status"] == entry_mod.WAIT
    assert any("NO-GO" in r for r in out["entry_reasons"])


def test_kronos_unavailable_is_non_fatal_and_allows_ready(in_zone_price):
    # scenario 5 at entry level — missing Kronos must NOT block a valid VIVEK entry
    rec = _rec(kronos_state=kronos_confirm.UNAVAILABLE)
    rec["in_kronos"] = False
    out = entry_mod.assess_entry(rec, run_pretrade=True)
    assert out["entry_status"] == entry_mod.READY


def test_kronos_contradictory_waits(in_zone_price):
    rec = _rec(kronos_state="UNFAVORABLE", contradictory=True)
    out = entry_mod.assess_entry(rec, run_pretrade=True)
    assert out["entry_status"] == entry_mod.WAIT
    assert any("contradictory" in r.lower() for r in out["entry_reasons"])


def test_vivek_exit_is_avoid(in_zone_price):
    rec = _rec(vivek=SIG_SELL, in_vivek=False)
    out = entry_mod.assess_entry(rec, run_pretrade=True)
    assert out["entry_status"] == entry_mod.AVOID


def test_vivek_buy_watch_only_not_ready(in_zone_price):
    # plain BUY (Junction-1) is watch, not an entry
    rec = _rec(vivek=SIG_BUY)
    out = entry_mod.assess_entry(rec, run_pretrade=True)
    assert out["entry_status"] == entry_mod.WATCH


# ── OUR band mapping ────────────────────────────────────────────────────────────
def test_our_band_mapping():
    assert our_adapter._band(85) == our_adapter.STRONG
    assert our_adapter._band(60) == our_adapter.MEDIUM
    assert our_adapter._band(45) == our_adapter.WEAK
    assert our_adapter._band(10) == our_adapter.NONE


# ── isolation: Kronos never mutates VIVEK / OUR ─────────────────────────────────
def test_kronos_does_not_mutate_vivek_or_our(in_zone_price):
    rec = _rec(our_score=76.0, our_state="STRONG", vivek=SIG_CONFIRMED_BUY)
    before_vivek = rec["vivek"]
    before_our_score = rec["our"]["score"]
    confluence.rank([rec])
    entry_mod.assess_entry(rec, run_pretrade=True)
    assert rec["vivek"] == before_vivek
    assert rec["our"]["score"] == before_our_score  # OUR score untouched by Kronos/confluence/entry


# ── duplicate dedup (scenario 9) ────────────────────────────────────────────────
def test_working_universe_dedups(monkeypatch):
    monkeypatch.setattr(candidates, "_discovery_universe", lambda idx: ["AAA", "BBB", "AAA"])
    uni = candidates.build_working_universe(index="100", extra_symbols=["BBB", "ccc"])
    assert uni.count("AAA") == 1 and uni.count("BBB") == 1
    assert "CCC" in uni  # upper-cased


# ── pipeline integration across regimes (scenarios 5,6,7,9,12,13,14) ────────────
@pytest.mark.parametrize("regime_label", ["BEAR", "SIDEWAYS", "BULL"])
def test_pipeline_integration(monkeypatch, regime_label):
    db = tempfile.mktemp(suffix=".db")

    crafted = [
        _rec("KVO", vivek=SIG_CONFIRMED_BUY, our_score=80, kronos_state="FAVORABLE"),      # READY
        _rec("KONLY", vivek=SIG_HOLD, our_score=None, kronos_state="FAVORABLE"),           # WATCH (Kronos-only)
        _rec("OONLY", vivek=SIG_HOLD, our_score=62, kronos_state="NEUTRAL"),               # WATCH (OUR only)
        _rec("VIVEK_NA", vivek="NO_DATA", our_score=70, kronos_state=kronos_confirm.UNAVAILABLE),  # VIVEK unavailable
        _rec("STALE", vivek=SIG_CONFIRMED_BUY, our_score=75, kronos_state=kronos_confirm.UNAVAILABLE, freshness="STALE"),  # stale
    ]

    monkeypatch.setattr(pipeline, "_regime_and_nifty_ret",
                        lambda: ({"label": regime_label, "score": 0, "emoji": ""}, 0.0))
    monkeypatch.setattr(pipeline.candidates, "build_working_universe",
                        lambda **k: [r["symbol"] for r in crafted])
    monkeypatch.setattr(pipeline.candidates, "evaluate_universe",
                        lambda syms, nifty_ret_1m=0.0, run_kronos=True: [dict(r) for r in crafted])
    monkeypatch.setattr("daily_engine.entry.data.live_price", lambda s: 101.0)

    ctx = pipeline.run(run_pretrade=False, persist=True, db_path=db, top_n=10)

    statuses = {r["symbol"]: r["entry_status"] for r in ctx["ranked"]}
    assert statuses["KVO"] == entry_mod.READY
    assert statuses["KONLY"] == entry_mod.WATCH        # Kronos-only never READY
    assert statuses["STALE"] != entry_mod.READY        # stale never READY
    assert ctx["regime"]["label"] == regime_label
    # all candidate sets visible in the union
    cats = {r["category"] for r in ctx["ranked"]}
    assert confluence.CAT_KVO in cats and confluence.CAT_K in cats and confluence.CAT_O in cats
    # outcome snapshot created
    import outcome_store as ost
    rows = ost.get_snapshots(db_path=db, cohort=telemetry.settings.COHORT)
    assert len(rows) == len(ctx["ranked"]) >= 4
    os.remove(db)


# ── telemetry: snapshot created, immutable, Kronos = metadata only ──────────────
def test_snapshot_immutable_and_kronos_metadata_only():
    db = tempfile.mktemp(suffix=".db")
    rec = _rec("KVO", vivek=SIG_CONFIRMED_BUY, our_score=88, kronos_state="FAVORABLE")
    rec.update({"rank": 1, "category": confluence.CAT_KVO, "tier": 1,
                "entry_status": "READY", "risk": {"entry": 101.0, "stop": 95.0}, "live_price": 101.0})
    n1 = telemetry.snapshot_records([rec], "BULL", db_path=db)
    n2 = telemetry.snapshot_records([rec], "BULL", db_path=db)
    import outcome_store as ost
    rows = ost.get_snapshots(db_path=db, cohort=telemetry.settings.COHORT)
    assert n1 == 1 and len(rows) == 1  # immutable — re-insert does not duplicate
    r = rows[0]
    assert r["kronos_state"] == "FAVORABLE"        # Kronos stored as native metadata
    assert r["conviction_score"] is None           # NO blended/black-box score is created
    meta = json.loads(r["meta_json"])
    assert meta["discovery_source"] == ["VIVEK", "OUR", "KRONOS"]
    assert meta["our_score"] == 88                 # OUR score preserved verbatim
    os.remove(db)


# ── the engine places NO paper/broker orders ────────────────────────────────────
def test_no_order_placement_in_package():
    import daily_engine
    pkg_dir = os.path.dirname(daily_engine.__file__)
    forbidden = re.compile(r"\b(place_order|record_signal|record_entry|open_position|"
                           r"close_position|execute_trade|broker\.)")
    offenders = []
    for fn in os.listdir(pkg_dir):
        if fn.endswith(".py"):
            with open(os.path.join(pkg_dir, fn)) as fh:
                if forbidden.search(fh.read()):
                    offenders.append(fn)
    assert offenders == [], "order-placing calls found in: %s" % offenders


def test_report_renders_all_sections():
    recs = [
        _rec("KVO", vivek=SIG_CONFIRMED_BUY, our_score=80, kronos_state="FAVORABLE"),
        _rec("KONLY", vivek=SIG_HOLD, our_score=None, kronos_state="FAVORABLE"),
    ]
    ranked = confluence.rank(candidates.union_records(recs))
    entry_mod.apply(ranked, run_pretrade=False)
    ctx = {"date": "2026-01-01", "regime": {"label": "BULL", "emoji": "", "score": 5},
           "ranked": ranked, "summary": confluence.summary(ranked), "top_n": 10,
           "kronos_available": True}
    text = report_mod.render_text(ctx)
    for marker in ["DAILY STOCK SHORTLIST", "MARKET", "KRONOS DISCOVERIES",
                   "ENTRY READY", "WAIT", "WATCH", "AVOID", "CONFLUENCE SUMMARY"]:
        assert marker in text
