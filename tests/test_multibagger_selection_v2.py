"""
tests/test_multibagger_selection_v2.py — Multibagger selection fix (v2).

The 10 required scenarios from the MASTER PROMPT plus an architecture-only
validation benchmark. Everything is deterministic / network-free.

Core rule under test:  a high Conviction score alone must NOT qualify a stock
as a Multibagger candidate — it must first pass the transformation-evidence
gate (TS + structural, not cyclical). The frozen Conviction V2 score is never
mutated, and UNKNOWN evidence is never converted to YES.
"""

import os
import sys
from types import SimpleNamespace as NS

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

import multibagger_pipeline as mp
from research.evidence_gate import (
    evaluate, evaluate_profile, scale_asymmetry, section_for, section_label,
    SECTION_SHORTLIST, SECTION_WATCHLIST, SECTION_DISCOVERY, SECTION_REVIEW,
    SCALE_ASYMMETRY_HIGH, SCALE_ASYMMETRY_MEDIUM, SCALE_ASYMMETRY_LOW,
    SCALE_ASYMMETRY_UNKNOWN,
    TIER_HIGH_POTENTIAL, TIER_MULTIBAGGER_WATCH, TIER_RESEARCH_CANDIDATE,
    TIER_DATA_INCOMPLETE,
)
from research.transformation_engine import (
    classify_cyclicality,
    CYCLICALITY_STRUCTURAL, CYCLICALITY_CYCLICAL, CYCLICALITY_UNKNOWN,
)
from research.research_profile import ResearchProfile, TSAnswer


# ── helpers ─────────────────────────────────────────────────────────────────
def _sig(quality, direction="POSITIVE", label="SIG"):
    return NS(evidence_quality=quality, direction=direction, label=label)


def _prof(sym, score, sector, mcap, *, ts=4, theme=None, cyclicality="STRUCTURAL",
          signals=None, why="Order book inflecting; new capacity added",
          risks=None, completeness=80):
    """A Stage-2-like profile double carrying the evidence-gate labels that
    finalize_profile would have populated (section derived from tier+cyclicality)."""
    p = NS(
        symbol=sym, multibagger_radar_score=score, score_risk=25,
        sector=sector, market_cap_cr=mcap, company_name=sym + " Ltd",
        primary_theme=theme, secondary_themes=[], why_on_radar=why,
        top_risks=risks or ["valuation"], radar_classification="ACCELERATING",
        transformation_count=ts, active_transformations=signals or [],
    )
    g = evaluate(ts, completeness, mcap)
    p.multibagger_tier = g.tier
    p.multibagger_tier_label = g.base_label
    p.multibagger_tier_rank = g.rank
    p.scale_band = g.scale_band
    p.scale_constrained = g.scale_constrained
    p.scale_asymmetry = g.scale_asymmetry
    p.data_incomplete = g.data_incomplete
    p.cyclicality = cyclicality
    p.multibagger_section = section_for(g.tier, structural=(cyclicality == CYCLICALITY_STRUCTURAL))
    return p


def _run(profiles, **kw):
    mp_conv = mp.conviction_stage
    try:
        mp.conviction_stage = lambda s, top_n=10, max_workers=3: profiles
        return mp.run_pipeline(symbols=["x"] * len(profiles),
                               shortlist_min=kw.get("shortlist_min", 1),
                               shortlist_max=kw.get("shortlist_max", 7),
                               use_ai=False)
    finally:
        mp.conviction_stage = mp_conv


# ── 1. High conviction + TS0 → Discovery, NOT the Multibagger shortlist ──────
def test_high_conviction_ts0_stays_discovery():
    # CHENNPETRO-like: Conviction 90, zero structural transformation.
    g = evaluate(0, 80, 20_000)
    assert g.tier == TIER_RESEARCH_CANDIDATE
    assert section_for(g.tier) == SECTION_DISCOVERY

    pr = _run([
        _prof("HICONV_TS0", 90, "Energy", 20_000, ts=0, cyclicality=CYCLICALITY_UNKNOWN),
        _prof("STRONG_TS5", 70, "Pharma", 5_000, ts=5, theme="PHARMA"),
    ])
    short = {r["symbol"] for r in pr.shortlist_rows}
    disc = {r["symbol"] for r in pr.discovery_rows}
    assert "HICONV_TS0" not in short
    assert "HICONV_TS0" in disc


# ── 2. Lower conviction + TS5 (structural) → qualifies for the shortlist ─────
def test_lower_conviction_ts5_qualifies():
    pr = _run([
        _prof("HICONV_TS0", 92, "Energy", 20_000, ts=0, cyclicality=CYCLICALITY_UNKNOWN),
        _prof("STRONG_TS5", 68, "Pharma", 5_000, ts=5, theme="PHARMA"),
    ])
    short = {r["symbol"] for r in pr.shortlist_rows}
    assert "STRONG_TS5" in short          # evidence, not conviction, gates entry
    assert "HICONV_TS0" not in short


# ── 3. TS UNKNOWN is never converted to YES ─────────────────────────────────
def test_unknown_evidence_stays_unknown():
    answers = [
        TSAnswer(question_id="TS1", question="q", answer="UNKNOWN"),
        TSAnswer(question_id="TS2", question="q", answer="NO"),
        TSAnswer(question_id="TS3", question="q", answer="YES",
                 evidence="new fab", source="BSE concall", page="12", confidence="high"),
        TSAnswer(question_id="TS4", question="q", answer="UNKNOWN"),
        TSAnswer(question_id="TS5", question="q", answer="UNKNOWN"),
    ]
    prof = ResearchProfile(symbol="X", ts_answers=answers,
                           ts_score=ResearchProfile.compute_ts_score(answers))
    back = {a.question_id: a.answer for a in prof.ts_answers}
    assert back["TS1"] == "UNKNOWN" and back["TS4"] == "UNKNOWN" and back["TS5"] == "UNKNOWN"
    assert back["TS2"] == "NO" and back["TS3"] == "YES"
    # Deterministic scoring: YES=20, UNKNOWN=10, NO=0.
    # 1 YES (20) + 1 NO (0) + 3 UNKNOWN (30) = 50; UNKNOWN counts as 10, never 20.
    assert prof.ts_score == 50

    # classify_cyclicality never fabricates STRUCTURAL from an absence of signals.
    empty = NS(active_transformations=[], primary_theme=None)
    assert classify_cyclicality(empty) == CYCLICALITY_UNKNOWN


# ── 4. DATA_INCOMPLETE is never promoted ────────────────────────────────────
def test_data_incomplete_not_promoted():
    g = evaluate(5, 20, 3_000)                       # strong TS but 20% complete
    assert g.tier == TIER_DATA_INCOMPLETE
    assert section_for(g.tier) == SECTION_REVIEW

    pr = _run([
        _prof("INCOMPLETE", 88, "IT", 3_000, ts=5, completeness=20),
        _prof("STRONG_TS5", 70, "Pharma", 5_000, ts=5, theme="PHARMA"),
    ])
    short = {r["symbol"] for r in pr.shortlist_rows}
    review = {r["symbol"] for r in pr.review_rows}
    assert "INCOMPLETE" not in short
    assert "INCOMPLETE" in review


# ── 5. A cyclical financial spike does NOT become structural ────────────────
def test_cyclical_spike_not_structural():
    # TS5 built purely from financial acceleration (DERIVED), no structural theme.
    cyc_signals = [_sig("DERIVED", "POSITIVE", "REVENUE_ACCELERATION"),
                   _sig("DERIVED", "POSITIVE", "EARNINGS_ACCELERATION"),
                   _sig("DERIVED", "POSITIVE", "MARGIN_EXPANSION"),
                   _sig("DERIVED", "POSITIVE", "OPERATING_LEVERAGE"),
                   _sig("DERIVED", "POSITIVE", "TURNAROUND")]
    cyclical = NS(active_transformations=cyc_signals, primary_theme=None)
    # Financial acceleration ALONE (no structural theme, no cyclical sector) is
    # UNKNOWN — not structural — so it is still kept out of the shortlist.
    assert classify_cyclicality(cyclical) == CYCLICALITY_UNKNOWN
    # TS5 + non-structural  →  demoted to the watchlist, NOT the shortlist.
    assert section_for(TIER_HIGH_POTENTIAL, structural=False) == SECTION_WATCHLIST

    # A structural TS5 (has a SECTOR_CLASSIFIED theme) stays STRUCTURAL → shortlist.
    struct_signals = cyc_signals[:4] + [_sig("SECTOR_CLASSIFIED", "POSITIVE", "DEFENCE")]
    structural = NS(active_transformations=struct_signals, primary_theme="DEFENCE")
    assert classify_cyclicality(structural) == CYCLICALITY_STRUCTURAL
    assert section_for(TIER_HIGH_POTENTIAL, structural=True) == SECTION_SHORTLIST

    pr = _run([
        _prof("CYC5", 80, "Metals", 6_000, ts=5, cyclicality=CYCLICALITY_CYCLICAL),
        _prof("STRUCT5", 72, "Defence", 6_000, ts=5, theme="DEFENCE"),
    ])
    short = {r["symbol"] for r in pr.shortlist_rows}
    watch = {r["symbol"] for r in pr.watchlist_rows}
    assert "CYC5" in watch and "CYC5" not in short
    assert "STRUCT5" in short


# ── 5b. classify_cyclicality trichotomy (the fixed production bug) ───────────
# A financial primary_theme must NOT be read as structural: genuine structural
# evidence -> STRUCTURAL; explicit cyclical sector -> CYCLICAL; financial
# acceleration alone -> UNKNOWN; missing/unknown theme -> UNKNOWN.

def test_cyclicality_financial_only_spike_is_not_structural():
    """CHENNPETRO-style: TS4/5 from DERIVED financials only, with a *financial*
    primary_theme — must be UNKNOWN (not STRUCTURAL) and never enter the shortlist."""
    fin_signals = [_sig("DERIVED", "POSITIVE", "REVENUE_ACCELERATION"),
                   _sig("DERIVED", "POSITIVE", "EARNINGS_ACCELERATION"),
                   _sig("DERIVED", "POSITIVE", "MARGIN_EXPANSION"),
                   _sig("DERIVED", "POSITIVE", "OPERATING_LEVERAGE")]
    # primary_theme is a FINANCIAL label (the finalize_profile fallback that
    # caused the original bug) and there is no cyclical sector on the double.
    prof = NS(active_transformations=fin_signals,
              primary_theme="Revenue Acceleration", sector="Diversified")
    assert classify_cyclicality(prof) == CYCLICALITY_UNKNOWN
    # Not structural -> not shortlist-eligible.
    assert section_for(TIER_HIGH_POTENTIAL,
                       structural=(classify_cyclicality(prof) == CYCLICALITY_STRUCTURAL)) \
        == SECTION_WATCHLIST


def test_cyclicality_genuine_structural_candidate():
    """A SECTOR_CLASSIFIED theme (defence/AI/EMS/…) -> STRUCTURAL -> shortlist."""
    sigs = [_sig("DERIVED", "POSITIVE", "REVENUE_ACCELERATION"),
            _sig("SECTOR_CLASSIFIED", "POSITIVE", "DEFENCE_INDIGENISATION")]
    prof = NS(active_transformations=sigs, primary_theme="DEFENCE_INDIGENISATION",
              sector="Defence")
    assert classify_cyclicality(prof) == CYCLICALITY_STRUCTURAL
    assert section_for(TIER_HIGH_POTENTIAL,
                       structural=(classify_cyclicality(prof) == CYCLICALITY_STRUCTURAL)) \
        == SECTION_SHORTLIST


def test_cyclicality_genuine_cyclical_candidate():
    """No structural theme but an explicit commodity-cycle sector -> CYCLICAL."""
    fin_signals = [_sig("DERIVED", "POSITIVE", "REVENUE_ACCELERATION"),
                   _sig("DERIVED", "POSITIVE", "EARNINGS_ACCELERATION")]
    # Sector-based cyclical evidence (config taxonomy).
    metals = NS(active_transformations=fin_signals, primary_theme=None, sector="Metals")
    assert classify_cyclicality(metals) == CYCLICALITY_CYCLICAL
    # Industry-keyword backstop (yfinance industry) also reads cyclical.
    refiner = NS(active_transformations=fin_signals, primary_theme="Revenue Acceleration",
                 sector="Diversified", industry="Oil & Gas Refining & Marketing")
    assert classify_cyclicality(refiner) == CYCLICALITY_CYCLICAL
    # Cyclical is not structural -> demoted.
    assert section_for(TIER_HIGH_POTENTIAL, structural=False) == SECTION_WATCHLIST


def test_cyclicality_missing_or_unknown_theme():
    """No active signals and no sector -> UNKNOWN (never fabricated STRUCTURAL)."""
    empty = NS(active_transformations=[], primary_theme=None)
    assert classify_cyclicality(empty) == CYCLICALITY_UNKNOWN
    # A truthy but purely-financial primary_theme with no signals is still UNKNOWN.
    themed = NS(active_transformations=[], primary_theme="Revenue Acceleration",
                sector="IT")
    assert classify_cyclicality(themed) == CYCLICALITY_UNKNOWN


# ── 6. Large-cap → scale asymmetry LOW/MEDIUM ───────────────────────────────
def test_large_cap_scale_asymmetry_low():
    assert scale_asymmetry(1_240_000, 4) == SCALE_ASYMMETRY_LOW    # Bharti-like mega
    assert scale_asymmetry(60_000, 5) == SCALE_ASYMMETRY_LOW       # large-cap
    # A mid-cap with weak transformation is MEDIUM, not HIGH.
    assert scale_asymmetry(25_000, 2) == SCALE_ASYMMETRY_MEDIUM
    # Missing market cap → UNKNOWN (never silently HIGH).
    assert scale_asymmetry(None, 5) == SCALE_ASYMMETRY_UNKNOWN


# ── 7. Strong transformation small/mid-cap → scale asymmetry HIGH ───────────
def test_small_midcap_strong_transformation_high_asymmetry():
    assert scale_asymmetry(3_000, 5) == SCALE_ASYMMETRY_HIGH       # small-cap
    assert scale_asymmetry(500, 4) == SCALE_ASYMMETRY_HIGH         # micro-cap
    assert scale_asymmetry(25_000, 4) == SCALE_ASYMMETRY_HIGH      # mid-cap + strong TS


# ── 8. BSE evidence page provenance survives the profile round-trip ─────────
def test_bse_evidence_page_provenance_preserved():
    d = {
        "symbol": "ACME",
        "ts_answers": [
            {"question_id": "TS3", "question": "capacity?", "answer": "YES",
             "evidence": "commissioning a new 10-GW cell line",
             "source": "BSE Q1FY27 concall transcript", "page": "14-16",
             "confidence": "high"},
        ],
        "ts_score": 20,
    }
    prof = ResearchProfile.from_json_dict(d)
    a = prof.ts_answers[0]
    assert a.page == "14-16"
    assert a.source == "BSE Q1FY27 concall transcript"
    assert a.answer == "YES" and a.confidence == "high"
    # Round-trips back out with provenance intact.
    assert prof.model_dump()["ts_answers"][0]["page"] == "14-16"


# ── 9. ResearchProfile is preserved verbatim in the outcome snapshot ────────
def test_research_profile_preserved_in_snapshot(tmp_path):
    import json, sqlite3
    import outcome_tracker as ot, outcome_store as store

    db = str(tmp_path / "outcomes.db")
    store.init_db(db)
    profile_dict = {
        "symbol": "NETWEB", "company": "Netweb",
        "ts_answers": [{"question_id": "TS1", "question": "new segment?",
                        "answer": "YES", "evidence": "AI/HPC 62% of revenue",
                        "source": "BSE concall", "page": "8", "confidence": "high"}],
        "ts_score": 20, "unknown_count": 0,
    }
    radar = NS(symbol="NETWEB", multibagger_radar_score=78,
               radar_classification="ACCELERATING", market_cap_cr=9000, sector="IT",
               our_score=60, primary_theme="AI_HPC", scale_asymmetry="HIGH",
               cyclicality="STRUCTURAL", multibagger_tier=TIER_HIGH_POTENTIAL,
               multibagger_section=SECTION_SHORTLIST, transformation_count=5)
    ot.snapshot_today(db, radar_provider=lambda n: [radar],
                      price_provider=lambda s, d: (None, "none"),
                      research_provider=lambda s: profile_dict,
                      kronos_provider=lambda s, df: {"state": "unavailable"})
    row = sqlite3.connect(db).execute(
        "SELECT research_profile_json, meta_json FROM snapshots WHERE symbol='NETWEB'"
    ).fetchone()
    stored = json.loads(row[0])
    assert stored["ts_answers"][0]["page"] == "8"
    assert stored["symbol"] == "NETWEB"
    meta = json.loads(row[1])
    assert meta["scale_asymmetry"] == "HIGH"
    assert meta["multibagger_section"] == SECTION_SHORTLIST


# ── 10. The evidence gate never mutates the Conviction V2 score ─────────────
def test_conviction_v2_score_unchanged_by_gate():
    prof = NS(transformation_count=5, data_completeness_pct=80, market_cap_cr=3000,
              multibagger_radar_score=71.5, active_transformations=[], primary_theme="AI")
    before = prof.multibagger_radar_score
    g = evaluate_profile(prof)                 # gate reads, never writes score
    _ = classify_cyclicality(prof)
    _ = scale_asymmetry(prof.market_cap_cr, prof.transformation_count)
    _ = section_for(g.tier)
    assert prof.multibagger_radar_score == before
    # The EvidenceGate result carries a tier/scale, never a conviction score.
    assert not hasattr(g, "conviction_score")
    assert not hasattr(g, "multibagger_radar_score")


# ── empty shortlist is allowed and messaged ─────────────────────────────────
def test_all_ts0_universe_yields_empty_shortlist():
    pr = _run([
        _prof("A", 90, "Energy", 20_000, ts=0, cyclicality=CYCLICALITY_UNKNOWN),
        _prof("B", 88, "Metals", 15_000, ts=1, cyclicality=CYCLICALITY_UNKNOWN),
        _prof("C", 86, "Auto", 8_000, ts=0, cyclicality=CYCLICALITY_UNKNOWN),
    ])
    assert pr.shortlist_rows == []
    txt = mp.format_shortlist(pr)
    assert "No strong multibagger candidates today" in txt
    assert len(pr.discovery_rows) == 3


# ── architecture-only validation benchmark (NOT tuned to any name list) ─────
def test_validation_benchmark_partitions_by_evidence_not_conviction():
    """A representative themed benchmark across sectors. We assert the pipeline
    routes each candidate by its transformation EVIDENCE — never by conviction —
    without tuning the model to reproduce any specific ticker list."""
    benchmark = [
        # (sym, conviction, sector, mcap, ts, theme, cyclicality)
        ("AI_HPC_CO",      74, "IT",          9_000,  5, "AI_HPC",   "STRUCTURAL"),
        ("DEFENCE_CO",     72, "Defence",     8_000,  4, "DEFENCE",  "STRUCTURAL"),
        ("EMS_CO",         70, "Electronics", 12_000, 4, "EMS",      "STRUCTURAL"),
        ("GRID_CO",        69, "Power",       30_000, 4, "GRID",     "STRUCTURAL"),
        ("SOLAR_CO",       68, "Solar",       40_000, 3, "SOLAR",    "STRUCTURAL"),
        ("AEROSPACE_CO",   67, "Aerospace",   6_000,  3, "AEROSPACE","STRUCTURAL"),
        ("DIAG_CO",        66, "Pharma",      5_000,  5, "PHARMA",   "STRUCTURAL"),
        ("INDUSTRIAL_CO",  65, "Industrial",  7_000,  2, "CAPEX",    "STRUCTURAL"),
        # High conviction, but only a cyclical commodity spike → must NOT lead.
        ("CHEM_CYCLICAL",  91, "Chemicals",   20_000, 5, None,       "CYCLICAL"),
        # High conviction, zero transformation evidence → Discovery only.
        ("AUTO_QUALITY",   90, "Auto",        320_000,0, None,       "UNKNOWN"),
    ]
    profs = [_prof(s, c, sec, mc, ts=ts, theme=th, cyclicality=cy)
             for (s, c, sec, mc, ts, th, cy) in benchmark]
    pr = _run(profs, shortlist_min=1, shortlist_max=7)

    short = {r["symbol"] for r in pr.shortlist_rows}
    watch = {r["symbol"] for r in pr.watchlist_rows}
    disc = {r["symbol"] for r in pr.discovery_rows}

    # Structural TS>=4 names qualify regardless of their (lower) conviction.
    for sym in ("AI_HPC_CO", "DEFENCE_CO", "EMS_CO", "GRID_CO", "DIAG_CO"):
        assert sym in short, sym
    # TS 2-3 structural → watchlist (early evidence).
    for sym in ("SOLAR_CO", "AEROSPACE_CO", "INDUSTRIAL_CO"):
        assert sym in watch, sym
    # The two HIGHEST-conviction names are NOT in the shortlist:
    #   - a cyclical TS5 spike is demoted to the watchlist
    #   - a TS0 quality large-cap stays in discovery
    assert "CHEM_CYCLICAL" in watch and "CHEM_CYCLICAL" not in short
    assert "AUTO_QUALITY" in disc and "AUTO_QUALITY" not in short
    # Evidence — not conviction — decides membership.
    top_conv_syms = {"CHEM_CYCLICAL", "AUTO_QUALITY"}
    assert not (short & top_conv_syms)
