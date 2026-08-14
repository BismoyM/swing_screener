# research/earnings_engine.py
# Scores earnings inflection from multi-year revenue/EBITDA/PAT trends.
# RESEARCH ONLY — NOT A BUY RECOMMENDATION.
# No imports from paper_engine, broker, paper_scheduler, or any trading module.

from typing import Optional, TYPE_CHECKING

if TYPE_CHECKING:
    from research.radar_types import CompanyRadarProfile, FinancialTrend


def _trend_is_accelerating(trend) -> bool:
    if trend is None:
        return False
    return trend.is_accelerating


def _trend_latest_growth(trend) -> Optional[float]:
    """Return the most recent YoY growth rate, or None if unavailable."""
    if trend is None:
        return None
    rates = [r for r in trend.growth_rates if r is not None]
    return rates[-1] if rates else None


def score_earnings_inflection(profile) -> int:
    """
    Score earnings inflection on a 0–100 scale.

    Four components, each worth 25 pts:
    1. Revenue accelerating
    2. EBITDA growing faster than revenue (operating leverage signal)
    3. PAT growing faster than EBITDA (positive earnings leverage)
    4. EBITDA margin expanding

    If fewer components have data, score is scaled to available components.
    Missing data degrades score proportionally — never filled with estimates.

    VIVEK, OUR score, volume, RSI, and technical signals are NOT used here.
    This score must reflect only reported/derived financial data.
    """
    max_pts = 0
    earned_pts = 0

    # Component 1: Revenue accelerating
    max_pts += 25
    rev_growth = _trend_latest_growth(profile.revenue_trend)
    rev_ttm = profile.revenue_growth_pct
    if rev_growth is not None or rev_ttm is not None:
        growth_val = rev_growth if rev_ttm is None else rev_ttm
        if growth_val is not None and growth_val >= 15:
            earned_pts += 25
        elif growth_val is not None and growth_val >= 8:
            earned_pts += 12

    # Component 2: EBITDA growing faster than revenue
    max_pts += 25
    ebt_growth = _trend_latest_growth(profile.ebitda_trend)
    if rev_growth is not None and ebt_growth is not None:
        if ebt_growth > rev_growth + 5:
            earned_pts += 25
        elif ebt_growth > rev_growth:
            earned_pts += 12

    # Component 3: PAT growing faster than EBITDA
    max_pts += 25
    pat_growth = _trend_latest_growth(profile.pat_trend)
    if ebt_growth is not None and pat_growth is not None:
        if pat_growth > ebt_growth + 5:
            earned_pts += 25
        elif pat_growth > ebt_growth:
            earned_pts += 12

    # Component 4: EBITDA margin expanding
    max_pts += 25
    if profile.ebitda_margin_trend is not None:
        vals = [v for v in profile.ebitda_margin_trend.values if v is not None]
        if len(vals) >= 2:
            improvement = vals[-1] - vals[-2]
            if improvement >= 2.0:
                earned_pts += 25
            elif improvement >= 0.5:
                earned_pts += 12

    if max_pts == 0:
        return 0

    # Scale to available components
    raw = int(round(earned_pts * 100 / max_pts))
    return max(0, min(100, raw))


def score_balance_sheet(profile) -> int:
    """
    Score balance sheet quality for the Risk pillar.
    Returns 0–100 where HIGHER = MORE RISK.

    Used in radar_scorer as: composite uses (100 - score_risk).
    This is a risk signal, not a quality score.
    """
    risk_pts = 0
    max_pts = 0

    # D/E risk
    max_pts += 30
    de = profile.debt_to_equity
    if de is not None:
        if de > 2.0:
            risk_pts += 30
        elif de > 1.0:
            risk_pts += 15
        elif de > 0.5:
            risk_pts += 5

    # FCF risk
    max_pts += 25
    fcf = profile.fcf_cr
    if fcf is not None:
        if fcf < 0:
            risk_pts += 25
        elif fcf < 10:
            risk_pts += 10

    # Low ROCE risk
    max_pts += 25
    roce = profile.roce_pct
    if roce is not None:
        if roce < 5:
            risk_pts += 25
        elif roce < 10:
            risk_pts += 10

    # Margin deterioration risk
    max_pts += 20
    if profile.ebitda_margin_trend is not None:
        vals = [v for v in profile.ebitda_margin_trend.values if v is not None]
        if len(vals) >= 2:
            decline = vals[-2] - vals[-1]
            if decline > 3:
                risk_pts += 20
            elif decline > 1:
                risk_pts += 10

    if max_pts == 0:
        return 30  # unknown risk = moderate penalty

    raw = int(round(risk_pts * 100 / max_pts))
    return max(0, min(100, raw))
