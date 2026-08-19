# research/radar_scorer.py
# Computes the composite MULTIBAGGER_RADAR_SCORE from the six explicit pillars.
# RESEARCH ONLY — NOT A BUY RECOMMENDATION.
# No imports from paper_engine, broker, paper_scheduler, or any trading module.

from research.transformation_engine import (
    detect_transformations,
    count_active_transformations,
    classify_radar,
    build_why_on_radar,
    build_top_risks,
)
from research.earnings_engine import score_earnings_inflection, score_balance_sheet
from research.valuation_engine import (
    score_valuation,
    score_size_runway_proxy,
    score_market_attention,
)


def _score_business_transformation(profile) -> int:
    """
    Score business transformation 0–100.

    Uses ONLY DERIVED (financial) signals.
    SECTOR_CLASSIFIED signals do NOT contribute to this score.
    Market attention, technical signals, OUR score, VIVEK signal NOT used here.
    """
    financial_signals = [
        s for s in profile.active_transformations
        if s.evidence_quality == "DERIVED" and s.direction == "POSITIVE"
    ]
    n = len(financial_signals)
    if n == 0:
        return 0
    if n == 1:
        return 35
    if n == 2:
        return 55
    if n == 3:
        return 70
    if n == 4:
        return 82
    return min(95, 82 + (n - 4) * 8)


def compute_pillar_scores(profile) -> None:
    """
    Compute all six pillar scores and write them back to the profile in-place.

    Pillar weights (must sum to 1.0):
      Business Transformation:  30%
      Earnings Inflection:      20%
      Size/Theme Runway Proxy:  15%
      Valuation:                10%
      Market Attention:         15%
      Risk (inverted):          10%
    """
    profile.score_business_transformation = _score_business_transformation(profile)
    profile.score_earnings_inflection = score_earnings_inflection(profile)
    profile.score_runway_proxy = score_size_runway_proxy(profile)
    profile.score_valuation = score_valuation(profile)
    profile.valuation_data_available = (
        profile.pe_trailing is not None and profile.pe_trailing > 0
    )
    profile.score_market_attention = score_market_attention(profile)
    profile.score_risk = score_balance_sheet(profile)


def compute_radar_score(profile) -> int:
    """
    Compute the composite MULTIBAGGER_RADAR_SCORE (0–100).

    Business transformation score is independent of market attention.
    Risk is inverted: high risk reduces the final score.
    """
    raw = (
        profile.score_business_transformation * 0.30
        + profile.score_earnings_inflection * 0.20
        + profile.score_runway_proxy * 0.15
        + profile.score_valuation * 0.10
        + profile.score_market_attention * 0.15
        + max(0, 100 - profile.score_risk) * 0.10
    )
    return max(0, min(100, int(round(raw))))


def compute_data_completeness(profile) -> int:
    """
    Compute data_completeness_pct (0–100) based on 10 key fields.
    Each non-None field = 10 pts.
    """
    key_fields = [
        profile.revenue_growth_pct,
        profile.eps_growth_pct,
        profile.roe_pct,
        profile.roce_pct,
        profile.debt_to_equity,
        profile.pe_trailing if (profile.pe_trailing and profile.pe_trailing > 0) else None,
        profile.revenue_trend,
        profile.ebitda_trend,
        profile.pat_trend,
        profile.fcf_cr,
    ]
    populated = sum(1 for f in key_fields if f is not None)
    return populated * 10


def build_data_gaps(profile) -> list:
    """Return a list of field names that are None (data unavailable)."""
    gaps = []
    if profile.revenue_growth_pct is None:
        gaps.append("revenue_growth_pct (TTM) — not in yfinance for this symbol")
    if profile.eps_growth_pct is None:
        gaps.append("eps_growth_pct (TTM) — not in yfinance for this symbol")
    if profile.roe_pct is None:
        gaps.append("roe_pct — not in yfinance for this symbol")
    if profile.roce_pct is None:
        gaps.append("roce_pct — requires income + balance sheet data")
    if profile.debt_to_equity is None:
        gaps.append("debt_to_equity — not in yfinance for this symbol")
    if not profile.pe_trailing or profile.pe_trailing <= 0:
        gaps.append("pe_trailing — not in yfinance for this symbol")
    if profile.revenue_trend is None:
        gaps.append("revenue_trend (multi-year) — financials not available from yfinance")
    if profile.ebitda_trend is None:
        gaps.append("ebitda_trend (multi-year) — financials not available from yfinance")
    if profile.pat_trend is None:
        gaps.append("pat_trend (multi-year) — financials not available from yfinance")
    if profile.fcf_cr is None:
        gaps.append("fcf_cr — cashflow data not available from yfinance")
    # Always-unavailable transformations
    for t in ["ORDER_BOOK_EXPANSION", "CAPACITY_EXPANSION", "EXPORT_EXPANSION",
              "NEW_PRODUCT", "NEW_MARKET", "CUSTOMER_EXPANSION"]:
        gaps.append("{} — requires quarterly filing data (not in yfinance)".format(t))
    return gaps


def finalize_profile(profile) -> None:
    """
    Run all scoring and classification steps on a profile in-place.
    Call this after building_company_profile has populated all data fields.
    """
    # Detect transformations
    profile.active_transformations = detect_transformations(profile)
    profile.transformation_count = count_active_transformations(profile.active_transformations)

    # Set primary theme (first sector_theme or first financial)
    sector_signals = [s for s in profile.active_transformations
                      if s.evidence_quality == "SECTOR_CLASSIFIED"]
    financial_signals = [s for s in profile.active_transformations
                         if s.evidence_quality == "DERIVED" and s.direction == "POSITIVE"]
    if sector_signals:
        profile.primary_theme = sector_signals[0].label
        profile.secondary_themes = [s.label for s in sector_signals[1:]] + \
                                    [s.label for s in financial_signals]
    elif financial_signals:
        profile.primary_theme = financial_signals[0].label
        profile.secondary_themes = [s.label for s in financial_signals[1:]]

    # Pillar scores
    compute_pillar_scores(profile)

    # Composite
    profile.multibagger_radar_score = compute_radar_score(profile)

    # Data quality
    profile.data_completeness_pct = compute_data_completeness(profile)
    profile.data_gaps = build_data_gaps(profile)

    # Classification
    profile.radar_classification = classify_radar(
        profile.score_business_transformation,
        profile.score_market_attention,
        profile.score_risk,
        profile.data_completeness_pct,
    )

    # Evidence gate (label tier + scale + completeness — never touches the score)
    from research.evidence_gate import evaluate_profile, section_for
    from research.transformation_engine import (
        classify_cyclicality, CYCLICALITY_STRUCTURAL,
    )
    gate = evaluate_profile(profile)
    profile.multibagger_tier = gate.tier
    profile.multibagger_tier_label = gate.base_label
    profile.multibagger_tier_rank = gate.rank
    profile.scale_band = gate.scale_band
    profile.scale_constrained = gate.scale_constrained
    profile.scale_asymmetry = gate.scale_asymmetry
    profile.data_incomplete = gate.data_incomplete
    profile.evidence_gate_note = gate.note

    # Cyclical vs structural (context only — never changes TS). Only genuine
    # structural evidence qualifies for the Multibagger shortlist. A purely
    # financial high-TS spike (UNKNOWN) or an explicit cyclical business
    # (CYCLICAL) is demoted from the shortlist to the watchlist — a strong
    # financial year is not, by itself, a structural multibagger.
    profile.cyclicality = classify_cyclicality(profile)
    structural = profile.cyclicality == CYCLICALITY_STRUCTURAL
    profile.multibagger_section = section_for(gate.tier, structural=structural)

    # Narrative
    profile.why_on_radar = build_why_on_radar(profile)
    profile.top_risks = build_top_risks(profile)
    profile.what_must_happen = _build_what_must_happen(profile)


def _build_what_must_happen(profile) -> list:
    """Generate concrete milestones to watch (based on available data)."""
    milestones = []
    if profile.revenue_growth_pct is None or profile.revenue_growth_pct < 15:
        milestones.append("Revenue growth must sustain above 15% YoY to confirm acceleration")
    if profile.ebitda_margin_latest_pct is not None:
        milestones.append(
            "EBITDA margin must hold or expand from current {:.1f}%".format(
                profile.ebitda_margin_latest_pct))
    if profile.score_earnings_inflection < 40:
        milestones.append("Earnings inflection not yet visible — watch next quarterly result")
    if profile.radar_classification == "EARLY_TRANSFORMATION":
        milestones.append(
            "Market has not widely discovered this story — confirm transformation "
            "continues before market attention rises significantly")
    if not milestones:
        milestones.append("Continue monitoring quarterly results for evidence of stated transformation")
    return milestones[:4]
