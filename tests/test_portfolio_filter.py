"""
tests/test_portfolio_filter.py — Stage 3 (portfolio filter) unit tests.

Pure/deterministic — no network. Verifies the portfolio filter reduces a
conviction-ranked set to a portfolio-sensible TOP 5–7 while NEVER altering the
Conviction V2 score.
"""

import os
import sys
from types import SimpleNamespace as NS

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from portfolio_filter import filter_portfolio


def _prof(sym, score, sector, mcap, risk=30):
    return NS(
        symbol=sym, multibagger_radar_score=score, score_risk=risk,
        sector=sector, market_cap_cr=mcap, company_name=sym + " Ltd",
        primary_theme=None, secondary_themes=[], why_on_radar="",
        top_risks=[], radar_classification="ACCELERATING",
    )


def _profg(sym, score, sector, mcap, ts, completeness=80, risk=30):
    """A profile carrying evidence-gate inputs (TS + data completeness)."""
    p = _prof(sym, score, sector, mcap, risk=risk)
    p.transformation_count = ts
    p.data_completeness_pct = completeness
    return p


def _many(n=9):
    sectors = ["Defence", "Pharma", "IT", "Auto", "Chemicals",
               "Realty", "Energy", "Banks", "FMCG"]
    return [_prof("S%02d" % i, 90 - i, sectors[i % len(sectors)], 1000 + i * 100)
            for i in range(n)]


def test_excludes_already_held():
    profs = _many(9)
    res = filter_portfolio(profs, held_symbols={"S00"}, sector_cap=2)
    syms = [c.symbol for c in res.shortlist]
    assert "S00" not in syms
    assert "S00" in [c.symbol for c in res.already_held]


def test_liquidity_floor_waitlists_small_caps():
    profs = _many(6) + [_prof("TINY", 95, "IT", 50)]
    res = filter_portfolio(profs, held_symbols=set(), min_liquidity_cr=300)
    assert "TINY" not in [c.symbol for c in res.shortlist]
    assert "TINY" in [c.symbol for c in res.waitlist]


def test_sector_cap_enforced():
    profs = [
        _prof("D1", 90, "Defence", 5000),
        _prof("D2", 89, "Defence", 4000),
        _prof("D3", 88, "Defence", 3000),   # 3rd Defence -> capped
        _prof("P1", 87, "Pharma", 2500),
        _prof("A1", 86, "Auto", 2000),
        _prof("C1", 85, "Chemicals", 1800),
    ]
    res = filter_portfolio(profs, held_symbols=set(), sector_cap=2)
    defence = [c.symbol for c in res.shortlist if c.sector == "Defence"]
    assert len(defence) <= 2
    assert "D3" in [c.symbol for c in res.waitlist]


def test_size_band_5_to_7():
    res = filter_portfolio(_many(12), held_symbols=set(), sector_cap=2,
                           target_min=5, target_max=7)
    assert 5 <= len(res.shortlist) <= 7


def test_conviction_score_never_mutated():
    profs = _many(9)
    originals = {p.symbol: p.multibagger_radar_score for p in profs}
    res = filter_portfolio(profs, held_symbols=set())
    for c in res.shortlist + res.waitlist + res.already_held:
        assert c.conviction_score == c.profile.multibagger_radar_score
        assert c.profile.multibagger_radar_score == originals[c.symbol]


def test_empty_input_no_crash():
    res = filter_portfolio([], held_symbols=set())
    assert res.shortlist == []
    assert res.context is not None


# ── Evidence-gate integration (tier-first ordering + review bucket) ─────────────
def test_evidence_tier_outranks_higher_conviction_ts0():
    # High-conviction/TS-0 (CHENNPETRO-like) must NOT top a lower-conviction TS4.
    profs = [
        _profg("CHENNPETRO", 90, "Energy", 20_000, ts=0),
        _profg("THYRO",      75, "Pharma", 5_000,  ts=5),
    ]
    res = filter_portfolio(profs, held_symbols=set(), sector_cap=5,
                           target_min=1, target_max=7)
    syms = [c.symbol for c in res.shortlist]
    assert syms.index("THYRO") < syms.index("CHENNPETRO")


def test_data_incomplete_routed_to_review_not_shortlist():
    profs = _many(5) + [_profg("BADDATA", 95, "IT", 4000, ts=5, completeness=10)]
    res = filter_portfolio(profs, held_symbols=set(), sector_cap=5)
    assert "BADDATA" not in [c.symbol for c in res.shortlist]
    assert "BADDATA" in [c.symbol for c in res.review]


def test_scale_constrained_megacap_demoted_below_smallcap_peer():
    # Same TS, but the mega-cap is demoted one evidence band for ordering.
    profs = [
        _profg("MEGA4",  88, "Telecom",   1_240_000, ts=4),   # scale-constrained
        _profg("SMALL4", 60, "Chemicals", 3_000,     ts=4),   # genuine small-cap
    ]
    res = filter_portfolio(profs, held_symbols=set(), sector_cap=5,
                           target_min=1, target_max=7)
    syms = [c.symbol for c in res.shortlist]
    assert syms.index("SMALL4") < syms.index("MEGA4")


def test_shortlist_carries_tier_labels():
    profs = [_profg("A", 80, "IT", 4000, ts=4),
             _profg("B", 70, "Pharma", 3000, ts=2)]
    res = filter_portfolio(profs, held_symbols=set(), sector_cap=5,
                           target_min=1, target_max=7)
    tiers = {c.symbol: c.tier for c in res.shortlist}
    assert tiers["A"] == "HIGH_POTENTIAL_TRANSFORMATION"
    assert tiers["B"] == "MULTIBAGGER_WATCH"


def test_tier_ordering_does_not_mutate_score():
    profs = [_profg("A", 90, "IT", 4000, ts=0),
             _profg("B", 60, "Pharma", 3000, ts=5)]
    res = filter_portfolio(profs, held_symbols=set(), sector_cap=5,
                           target_min=1, target_max=7)
    for c in res.shortlist + res.review + res.waitlist:
        assert c.conviction_score == c.profile.multibagger_radar_score
