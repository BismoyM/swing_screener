"""
tests/test_multibagger_pipeline.py — pipeline orchestration + simple output.

Network-free: Stage 1 is injected via ``symbols=`` and Stage 2 (Conviction V2)
is monkeypatched so the test never calls yfinance / screener / Angel.
"""

import os
import sys
from types import SimpleNamespace as NS

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

import multibagger_pipeline as mp
from research.evidence_gate import evaluate, section_for


def _prof(sym, score, sector, mcap, theme=None, why="", risks=None,
          cls="ACCELERATING", ts=4, cyclicality="STRUCTURAL"):
    """A Stage-2-like profile double carrying the evidence-gate labels that
    conviction_stage (via finalize_profile) would have populated."""
    p = NS(
        symbol=sym, multibagger_radar_score=score, score_risk=25,
        sector=sector, market_cap_cr=mcap, company_name=sym + " Ltd",
        primary_theme=theme, secondary_themes=[], why_on_radar=why,
        top_risks=risks or [], radar_classification=cls,
        transformation_count=ts,
    )
    g = evaluate(ts, 80, mcap)
    p.multibagger_tier = g.tier
    p.multibagger_tier_label = g.base_label
    p.multibagger_tier_rank = g.rank
    p.scale_band = g.scale_band
    p.scale_constrained = g.scale_constrained
    p.scale_asymmetry = g.scale_asymmetry
    p.data_incomplete = g.data_incomplete
    p.cyclicality = cyclicality
    p.multibagger_section = section_for(g.tier, structural=(cyclicality == "STRUCTURAL"))
    return p


def test_simple_rows_mapping():
    from portfolio_filter import filter_portfolio
    profs = [
        _prof("AAA", 88, "Defence", 5000, theme="DEFENCE_INDIGENISATION",
              why="Order book   inflecting;\n margins expanding",
              risks=["Client concentration"]),
        _prof("BBB", 85, "Pharma", 4000, risks=["Regulatory"]),
        _prof("CCC", 84, "IT", 3000),
        _prof("DDD", 83, "Auto", 2500),
        _prof("EEE", 82, "Chemicals", 2000),
    ]
    res = filter_portfolio(profs, held_symbols=set())
    rows = mp.simple_rows(res)
    assert len(rows) == 5
    r0 = rows[0]
    assert r0["symbol"] == "AAA"
    assert r0["theme"] == "Defence Indigenisation"        # underscores -> title
    assert r0["thesis"] == "Order book inflecting; margins expanding"  # whitespace collapsed
    assert r0["conviction"] == "88/100 · Accelerating"
    assert r0["main_risk"] == "Client concentration"
    # a name with no risks / theme falls back gracefully
    assert rows[2]["main_risk"] == "—"
    assert rows[2]["theme"] == "It"                        # sector fallback, title-cased


def test_run_pipeline_orchestration(monkeypatch):
    fake = [
        _prof("AAA", 88, "Defence", 5000, risks=["r"]),
        _prof("BBB", 85, "Pharma", 4000, risks=["r"]),
        _prof("CCC", 84, "IT", 3000, risks=["r"]),
        _prof("DDD", 83, "Auto", 2500, risks=["r"]),
        _prof("EEE", 82, "Chemicals", 2000, risks=["r"]),
        _prof("FFF", 81, "Realty", 1500, risks=["r"]),
    ]

    def _fake_conviction(symbols, top_n=10, max_workers=3):
        return fake[:top_n]

    monkeypatch.setattr(mp, "conviction_stage", _fake_conviction)

    pr = mp.run_pipeline(symbols=["AAA", "BBB", "CCC", "DDD", "EEE", "FFF"],
                         conviction_top_n=10, shortlist_min=5, shortlist_max=7)
    assert pr.stage1_count == 6
    assert pr.stage2_count == 6
    assert 5 <= len(pr.shortlist_rows) <= 7
    txt = mp.format_shortlist(pr)
    assert "MULTIBAGGER SHORTLIST" in txt
    assert "AAA" in txt


def test_qualification_gate_routes_by_evidence(monkeypatch):
    # A high-conviction TS0 name must NOT enter the shortlist; a lower-conviction
    # TS5 structural name must; a TS2 name lands on the watchlist.
    fake = [
        _prof("HICONV_TS0", 92, "Energy", 20000, ts=0, cyclicality="UNKNOWN"),
        _prof("STRONG_TS5", 70, "Pharma", 5000, ts=5, theme="PHARMA"),
        _prof("WATCH_TS2",  75, "Auto", 4000, ts=2, theme="AUTO"),
    ]
    monkeypatch.setattr(mp, "conviction_stage", lambda s, top_n=10, max_workers=3: fake)
    pr = mp.run_pipeline(symbols=["A", "B", "C"], shortlist_min=1, shortlist_max=7)
    short = [r["symbol"] for r in pr.shortlist_rows]
    watch = [r["symbol"] for r in pr.watchlist_rows]
    disc = [r["symbol"] for r in pr.discovery_rows]
    assert "STRONG_TS5" in short
    assert "HICONV_TS0" not in short and "HICONV_TS0" in disc
    assert "WATCH_TS2" in watch


def test_run_pipeline_empty_discovery():
    pr = mp.run_pipeline(symbols=[])
    assert pr.shortlist_rows == []
    assert any("Discovery queue is empty" in n for n in pr.notes)
