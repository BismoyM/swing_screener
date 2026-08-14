"""
tests/test_multibagger_radar.py

Unit tests for the Multibagger Radar research layer.
No real network calls — all tests use synthetic CompanyRadarProfile objects.

Tests verify:
- Transformation detection logic (financial, sector, unavailable)
- Pillar scoring isolation (market attention never touches business score)
- Data completeness and data gap reporting
- Classification logic (EARLY_TRANSFORMATION, INSUFFICIENT_DATA, etc.)
- Edge cases: momentum-only, high-ROE-only, multiple simultaneous signals
"""

from __future__ import annotations

import importlib
import sys
import types
from pathlib import Path
from unittest.mock import patch

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# ── Helpers ───────────────────────────────────────────────────────────────────

def _make_profile(**kwargs):
    """Build a minimal CompanyRadarProfile with all required fields."""
    from research.radar_types import CompanyRadarProfile

    defaults = dict(
        symbol="TEST",
        company_name="Test Corp",
        sector="Unknown",
        yf_sector="Unknown",
        industry="Unknown",
        market_cap_cr=1000.0,
        revenue_growth_pct=None,
        eps_growth_pct=None,
        roe_pct=None,
        roce_pct=None,
        debt_to_equity=None,
        pe_trailing=None,
        fcf_cr=None,
        ebitda_margin_latest_pct=None,
        revenue_trend=None,
        ebitda_trend=None,
        pat_trend=None,
        ebitda_margin_trend=None,
        our_score=None,
        our_setup_type=None,
        vol_ratio=None,
        rsi=None,
        adx=None,
        ema200=None,
        price_vs_200d_pct=None,
        ret_1m_pct=None,
        ret_3m_pct=None,
        vivek_signal=None,
        vivek_trend=None,
        vivek_golden_cross=None,
        vivek_ema_alignment=None,
        data_timestamp="2026-08-14 10:00",
    )
    defaults.update(kwargs)
    return CompanyRadarProfile(**defaults)


def _make_trend(years, values, growth_rates=None, is_accelerating=False):
    from research.radar_types import FinancialTrend
    if growth_rates is None:
        growth_rates = [None] + [None] * (len(values) - 1)
    return FinancialTrend(
        metric_name="Test Metric",
        years=years,
        values=values,
        growth_rates=growth_rates,
        is_accelerating=is_accelerating,
        latest_value=values[-1] if values else None,
        evidence_quality="DERIVED",
    )


def _finalize(profile):
    from research.radar_scorer import finalize_profile
    finalize_profile(profile)
    return profile


# ── Transformation detection ──────────────────────────────────────────────────

class TestRevenueAcceleration:
    def test_revenue_acceleration_detected_via_ttm(self):
        p = _make_profile(revenue_growth_pct=35.0)
        _finalize(p)
        types_ = [s.type for s in p.active_transformations]
        assert "REVENUE_ACCELERATION" in types_

    def test_revenue_acceleration_detected_via_trend(self):
        trend = _make_trend(
            ["FY23", "FY24", "FY25"],
            [100, 115, 145],
            growth_rates=[None, 15.0, 26.1],
            is_accelerating=True,
        )
        p = _make_profile(revenue_trend=trend)
        _finalize(p)
        types_ = [s.type for s in p.active_transformations]
        assert "REVENUE_ACCELERATION" in types_

    def test_revenue_below_threshold_not_detected(self):
        p = _make_profile(revenue_growth_pct=5.0)
        _finalize(p)
        types_ = [s.type for s in p.active_transformations if s.evidence_quality == "DERIVED"]
        assert "REVENUE_ACCELERATION" not in types_


class TestMarginExpansion:
    def test_margin_expansion_detected(self):
        trend = _make_trend(
            ["FY23", "FY24", "FY25"],
            [12.0, 13.5, 15.8],
            growth_rates=[None, 1.5, 2.3],
        )
        trend.metric_name = "EBITDA Margin (%)"
        trend.is_accelerating = True
        p = _make_profile(ebitda_margin_trend=trend)
        _finalize(p)
        types_ = [s.type for s in p.active_transformations]
        assert "MARGIN_EXPANSION" in types_

    def test_margin_below_2pp_not_detected(self):
        trend = _make_trend(
            ["FY23", "FY24", "FY25"],
            [12.0, 12.5, 13.0],
        )
        p = _make_profile(ebitda_margin_trend=trend)
        _finalize(p)
        types_ = [s.type for s in p.active_transformations if s.evidence_quality == "DERIVED"]
        assert "MARGIN_EXPANSION" not in types_


class TestOperatingLeverage:
    def test_operating_leverage_detected(self):
        rev_trend = _make_trend(
            ["FY23", "FY24", "FY25"], [100, 120, 150],
            growth_rates=[None, 20.0, 25.0],
        )
        ebt_trend = _make_trend(
            ["FY23", "FY24", "FY25"], [15, 20, 32],
            growth_rates=[None, 33.3, 60.0],
        )
        p = _make_profile(revenue_trend=rev_trend, ebitda_trend=ebt_trend)
        _finalize(p)
        types_ = [s.type for s in p.active_transformations]
        assert "OPERATING_LEVERAGE" in types_

    def test_no_leverage_when_ebitda_matches_revenue(self):
        rev_trend = _make_trend(
            ["FY23", "FY24", "FY25"], [100, 120, 150],
            growth_rates=[None, 20.0, 25.0],
        )
        ebt_trend = _make_trend(
            ["FY23", "FY24", "FY25"], [15, 18, 22.5],
            growth_rates=[None, 20.0, 25.0],   # same rate
        )
        p = _make_profile(revenue_trend=rev_trend, ebitda_trend=ebt_trend)
        _finalize(p)
        types_ = [s.type for s in p.active_transformations if s.evidence_quality == "DERIVED"]
        assert "OPERATING_LEVERAGE" not in types_


class TestTurnaround:
    def test_turnaround_detected(self):
        pat_trend = _make_trend(
            ["FY23", "FY24", "FY25"],
            [-25e7, -5e7, 18e7],
        )
        p = _make_profile(pat_trend=pat_trend)
        _finalize(p)
        types_ = [s.type for s in p.active_transformations]
        assert "TURNAROUND" in types_

    def test_no_turnaround_when_always_positive(self):
        pat_trend = _make_trend(
            ["FY23", "FY24", "FY25"],
            [5e7, 12e7, 18e7],
        )
        p = _make_profile(pat_trend=pat_trend)
        _finalize(p)
        types_ = [s.type for s in p.active_transformations if s.evidence_quality == "DERIVED"]
        assert "TURNAROUND" not in types_


class TestMultipleTransformations:
    def test_multiple_genuine_signals_coexist(self):
        """Revenue acceleration, margin expansion, and turnaround can all fire simultaneously.
        PAT must be negative in second-to-last year so turnaround triggers."""
        # vals[-2] = -2e7 (loss), vals[-1] = 15e7 (profit) → TURNAROUND
        pat_trend = _make_trend(["FY23", "FY24", "FY25"], [-5e7, -2e7, 15e7])
        margin_trend = _make_trend(["FY23", "FY24", "FY25"], [10.0, 12.0, 15.5])
        p = _make_profile(
            revenue_growth_pct=28.0,
            pat_trend=pat_trend,
            ebitda_margin_trend=margin_trend,
        )
        _finalize(p)
        derived = [s for s in p.active_transformations if s.evidence_quality == "DERIVED"]
        assert len(derived) >= 3


# ── Sector theme signals ──────────────────────────────────────────────────────

class TestSectorThemeSignals:
    def test_sector_theme_defence(self):
        p = _make_profile(sector="Defence")
        _finalize(p)
        sector_sigs = [s for s in p.active_transformations if s.evidence_quality == "SECTOR_CLASSIFIED"]
        sector_types = [s.type for s in sector_sigs]
        assert "DEFENCE_INDIGENISATION" in sector_types

    def test_sector_theme_not_financial(self):
        """Defence sector signal is SECTOR_CLASSIFIED, never DERIVED."""
        p = _make_profile(sector="Defence")
        _finalize(p)
        defence_sig = next(
            (s for s in p.active_transformations if s.type == "DEFENCE_INDIGENISATION"),
            None,
        )
        assert defence_sig is not None
        assert defence_sig.evidence_quality == "SECTOR_CLASSIFIED"

    def test_sector_theme_does_not_raise_earnings_inflection(self):
        """A sector theme alone must not raise score_earnings_inflection."""
        p = _make_profile(sector="Defence")
        _finalize(p)
        assert p.score_earnings_inflection == 0


# ── Always-unavailable transformation types ───────────────────────────────────

class TestUnavailableTypes:
    def test_order_book_always_unavailable(self):
        p = _make_profile()
        _finalize(p)
        ob_sig = next(
            (s for s in p.active_transformations if s.type == "ORDER_BOOK_EXPANSION"),
            None,
        )
        assert ob_sig is not None
        assert ob_sig.evidence_quality == "UNAVAILABLE"

    def test_capacity_always_unavailable(self):
        p = _make_profile()
        _finalize(p)
        cap_sig = next(
            (s for s in p.active_transformations if s.type == "CAPACITY_EXPANSION"),
            None,
        )
        assert cap_sig is not None
        assert cap_sig.evidence_quality == "UNAVAILABLE"

    def test_export_always_unavailable(self):
        p = _make_profile()
        _finalize(p)
        exp_sig = next(
            (s for s in p.active_transformations if s.type == "EXPORT_EXPANSION"),
            None,
        )
        assert exp_sig is not None
        assert exp_sig.evidence_quality == "UNAVAILABLE"

    def test_unavailable_count_matches_registry(self):
        from research.radar_types import UNAVAILABLE_TRANSFORMATION_TYPES
        p = _make_profile()
        _finalize(p)
        unavail = [s for s in p.active_transformations if s.evidence_quality == "UNAVAILABLE"]
        assert len(unavail) == len(UNAVAILABLE_TRANSFORMATION_TYPES)


# ── Market attention isolation ────────────────────────────────────────────────

class TestMarketAttentionIsolation:
    def test_market_attention_not_business_score(self):
        """Changing vol_ratio/RSI/OUR score must NOT change score_business_transformation."""
        p_no_mkt = _make_profile()
        _finalize(p_no_mkt)
        bt_no_mkt = p_no_mkt.score_business_transformation

        p_high_mkt = _make_profile(
            our_score=85, rsi=65.0, vol_ratio=3.5, adx=30.0,
            price_vs_200d_pct=15.0, ret_1m_pct=12.0,
        )
        _finalize(p_high_mkt)
        bt_high_mkt = p_high_mkt.score_business_transformation

        assert bt_no_mkt == bt_high_mkt, (
            "score_business_transformation must be independent of market signals"
        )

    def test_our_score_only_feeds_market_attention(self):
        """our_score must only affect score_market_attention, not business or earnings."""
        p_low = _make_profile(our_score=20)
        _finalize(p_low)
        p_high = _make_profile(our_score=90)
        _finalize(p_high)

        # Business and earnings must be identical (both have no financial data)
        assert p_low.score_business_transformation == p_high.score_business_transformation
        assert p_low.score_earnings_inflection == p_high.score_earnings_inflection
        # Market attention should differ
        assert p_high.score_market_attention > p_low.score_market_attention

    def test_vivek_signal_read_only(self):
        """vivek_signal in profile must not affect business_transformation or earnings score."""
        p_bull = _make_profile(vivek_signal="BULLISH", vivek_trend="UPTREND")
        _finalize(p_bull)
        p_bear = _make_profile(vivek_signal="BEARISH", vivek_trend="DOWNTREND")
        _finalize(p_bear)

        assert p_bull.score_business_transformation == p_bear.score_business_transformation
        assert p_bull.score_earnings_inflection == p_bear.score_earnings_inflection


# ── Edge case: momentum-only stock ───────────────────────────────────────────

class TestMomentumOnly:
    def test_momentum_only_stock_has_no_financial_transformation(self):
        """High OUR score, strong RSI, high vol — but zero revenue/earnings data.
        Business transformation score must be 0."""
        p = _make_profile(
            our_score=85, rsi=68.0, vol_ratio=4.0, ret_1m_pct=18.0,
            price_vs_200d_pct=20.0, adx=32.0,
        )
        _finalize(p)
        assert p.score_business_transformation == 0, (
            "Momentum-only stock must have score_business_transformation == 0"
        )

    def test_momentum_only_stock_does_not_classify_as_early_transformation(self):
        """A stock with market attention only should not get EARLY_TRANSFORMATION."""
        p = _make_profile(
            our_score=90, rsi=72.0, vol_ratio=5.0, ret_1m_pct=25.0,
        )
        _finalize(p)
        assert p.radar_classification != "EARLY_TRANSFORMATION"


# ── Edge case: high ROE alone ─────────────────────────────────────────────────

class TestHighROEAlone:
    def test_high_roe_alone_not_transformation(self):
        """High ROE and low debt alone must not create a DERIVED transformation signal."""
        p = _make_profile(
            roe_pct=28.0, roce_pct=22.0, debt_to_equity=0.2,
        )
        _finalize(p)
        derived = [s for s in p.active_transformations if s.evidence_quality == "DERIVED"]
        assert len(derived) == 0, (
            "High ROE + low D/E without financial trend data must not produce "
            "any DERIVED transformation signals"
        )


# ── Classification logic ──────────────────────────────────────────────────────

class TestClassification:
    def test_early_transformation_classification(self):
        """High business score, low market attention → EARLY_TRANSFORMATION."""
        from research.transformation_engine import classify_radar
        result = classify_radar(
            business_score=80,
            market_attention_score=25,
            risk_score=20,
            data_completeness_pct=60,
        )
        assert result == "EARLY_TRANSFORMATION"

    def test_insufficient_data_classification(self):
        """Data completeness below 30% → INSUFFICIENT_DATA."""
        from research.transformation_engine import classify_radar
        result = classify_radar(
            business_score=80,
            market_attention_score=70,
            risk_score=10,
            data_completeness_pct=20,
        )
        assert result == "INSUFFICIENT_DATA"

    def test_high_risk_classification(self):
        from research.transformation_engine import classify_radar
        result = classify_radar(
            business_score=60,
            market_attention_score=50,
            risk_score=75,
            data_completeness_pct=60,
        )
        assert result == "HIGH_RISK"


# ── Data quality ──────────────────────────────────────────────────────────────

class TestDataQuality:
    def test_missing_data_in_data_gaps(self):
        """revenue_growth_pct = None → should appear in data_gaps."""
        p = _make_profile()  # all None
        _finalize(p)
        combined = " ".join(p.data_gaps)
        assert "revenue_growth_pct" in combined or "revenue" in combined.lower()

    def test_data_completeness_pct_calculated(self):
        """5 of 10 key fields populated → data_completeness_pct == 50."""
        rev_trend = _make_trend(["FY23", "FY24"], [100, 120])
        ebt_trend = _make_trend(["FY23", "FY24"], [15, 20])
        pat_trend = _make_trend(["FY23", "FY24"], [8, 14])
        p = _make_profile(
            revenue_growth_pct=20.0,   # 1
            roe_pct=18.0,              # 2
            revenue_trend=rev_trend,   # 3 (via completeness count)
            ebitda_trend=ebt_trend,    # 4
            pat_trend=pat_trend,       # 5
        )
        _finalize(p)
        # 5 of 10 key fields → 50%
        assert p.data_completeness_pct == 50

    def test_all_fields_present_gives_100_completeness(self):
        rev_trend = _make_trend(["FY23", "FY24"], [100, 120])
        ebt_trend = _make_trend(["FY23", "FY24"], [15, 20])
        pat_trend = _make_trend(["FY23", "FY24"], [8, 14])
        p = _make_profile(
            revenue_growth_pct=22.0,
            eps_growth_pct=18.0,
            roe_pct=20.0,
            roce_pct=15.0,
            debt_to_equity=0.5,
            pe_trailing=35.0,
            fcf_cr=120.0,
            revenue_trend=rev_trend,
            ebitda_trend=ebt_trend,
            pat_trend=pat_trend,
        )
        _finalize(p)
        assert p.data_completeness_pct == 100


# ── Pillar score range validation ─────────────────────────────────────────────

class TestPillarScoreRanges:
    def test_all_pillar_scores_in_range(self):
        """All 6 pillar scores must be 0–100."""
        margin_t = _make_trend(["FY23", "FY24", "FY25"], [10.0, 12.0, 15.0])
        p = _make_profile(
            sector="Defence",
            revenue_growth_pct=30.0,
            eps_growth_pct=25.0,
            roe_pct=20.0,
            debt_to_equity=0.8,
            pe_trailing=40.0,
            our_score=70,
            rsi=60.0,
            vol_ratio=2.5,
            ebitda_margin_trend=margin_t,
        )
        _finalize(p)
        for score_attr in [
            "score_business_transformation",
            "score_earnings_inflection",
            "score_runway_proxy",
            "score_valuation",
            "score_market_attention",
            "score_risk",
        ]:
            val = getattr(p, score_attr)
            assert 0 <= val <= 100, f"{score_attr} = {val} out of range"

    def test_radar_score_in_range(self):
        p = _make_profile(revenue_growth_pct=5.0)
        _finalize(p)
        assert 0 <= p.multibagger_radar_score <= 100


# ── Safety: no trading imports in research/ ───────────────────────────────────

class TestNoTradingImports:
    def test_no_trading_imports_in_research_modules(self):
        """Check that research/ files do not IMPORT from trading modules.
        Comments may say 'No imports from paper_engine' — that is intentional
        documentation and must not be flagged."""
        import re
        forbidden = ["paper_engine", "broker", "paper_scheduler", "paper_runner",
                     "SmartConnect", "place_order"]
        research_dir = ROOT / "research"
        for py_file in research_dir.glob("*.py"):
            source = py_file.read_text()
            for token in forbidden:
                if re.search(r"^(?:import|from)\s+" + re.escape(token), source, re.MULTILINE):
                    pytest.fail(f"{py_file.name} imports forbidden module '{token}'")

    def test_no_trading_imports_in_services_module(self):
        """Check that multibagger_service.py does not IMPORT from trading modules."""
        import re
        forbidden = ["paper_engine", "broker", "paper_scheduler", "place_order"]
        svc_file = ROOT / "services" / "multibagger_service.py"
        if svc_file.exists():
            source = svc_file.read_text()
            for token in forbidden:
                if re.search(r"^(?:import|from)\s+" + re.escape(token), source, re.MULTILINE):
                    pytest.fail(
                        f"multibagger_service.py imports forbidden module '{token}'"
                    )
