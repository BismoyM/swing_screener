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
