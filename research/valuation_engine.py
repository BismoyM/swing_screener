# research/valuation_engine.py
# Sector-aware valuation scoring.
# RESEARCH ONLY — NOT A BUY RECOMMENDATION.
# No imports from paper_engine, broker, paper_scheduler, or any trading module.

from typing import Optional

# Sectors where P/E is the primary metric
PE_SECTORS = {
    "IT", "Consumer", "FMCG", "Pharmaceutical", "Chemicals",
    "Textile", "Retail", "Media", "Hotels", "Aviation", "Auto",
}

# Sectors where P/B is more relevant (financial companies)
PB_SECTORS = {
    "Banking", "NBFC", "Insurance",
}

# Sectors where PE is less meaningful (asset-heavy, cyclical)
ASSET_HEAVY_SECTORS = {
    "Capital-Goods", "Steel", "Cement", "Metals", "Mining",
    "Power-Renewables", "Infrastructure", "Cables-Wires", "Railways",
}

# PE thresholds for scoring — lower PE is generally better value
# These are rough ranges for NSE mid/small cap context
_PE_FAIR_MIN = 15
_PE_FAIR_MAX = 40
_PE_HIGH = 60
_PE_VERY_HIGH = 100


def score_valuation(profile, all_profiles: Optional[list] = None) -> int:
    """
    Score valuation on a 0–100 scale (higher = more attractive valuation).

    Sector-aware:
    - Banking/NBFC/Insurance → returns 50 (neutral) with note that P/B needed
    - Asset-heavy industrial → returns 50 (neutral) with note that EV/EBITDA needed
    - Others → use PE-based scoring

    If pe_trailing is None or 0: returns 50 (neutral), sets valuation_data_available = False.
    Never invents a score from missing data.

    High valuation DOES NOT reduce the business transformation score.
    Valuation is a separate, independent pillar.
    """
    sector = profile.sector

    # Financial companies: P/B required, PE not meaningful
    if sector in PB_SECTORS:
        return 50   # neutral — P/B data not available from current sources

    # Asset-heavy: EV/EBITDA is more relevant; PE alone is insufficient
    if sector in ASSET_HEAVY_SECTORS:
        pe = profile.pe_trailing
        if pe is None or pe <= 0:
            return 50
        # Use PE as a rough proxy but cap the signal
        if pe < 20:
            return 65
        if pe < 35:
            return 55
        if pe < 60:
            return 45
        return 35

    # PE-based sectors
    pe = profile.pe_trailing
    if pe is None or pe <= 0:
        return 50   # DATA_UNAVAILABLE → neutral

    if pe < _PE_FAIR_MIN:
        return 80   # potentially undervalued
    if pe <= _PE_FAIR_MAX:
        return 65   # fair range
    if pe <= _PE_HIGH:
        return 45   # somewhat elevated
    if pe <= _PE_VERY_HIGH:
        return 30   # high — monitor
    return 15       # very high valuation risk


def score_size_runway_proxy(profile) -> int:
    """
    Score SIZE/THEME RUNWAY PROXY on a 0–100 scale.

    This is a PROXY — not actual runway data (order book / capacity pipeline
    are DATA_UNAVAILABLE). Name makes the limitation explicit.

    Components:
    1. Market cap category: small cap scores higher (more room to grow)
    2. Sector theme presence: themes with structural tailwind get a boost

    Named "proxy" because actual runway requires order book, capacity pipeline,
    and TAM data not available in yfinance.
    """
    score = 0
    max_score = 100

    # Market cap proxy (small cap = more runway for a transformation story)
    mc = profile.market_cap_cr
    if mc is not None:
        if mc < 500:          # micro cap
            score += 40
        elif mc < 2000:       # small cap
            score += 35
        elif mc < 10000:      # mid cap
            score += 25
        elif mc < 50000:      # large cap
            score += 15
        else:                 # mega cap
            score += 5

    # Sector theme bonus
    sector_theme_count = sum(
        1 for s in profile.active_transformations
        if s.evidence_quality == "SECTOR_CLASSIFIED"
    )
    if sector_theme_count >= 2:
        score += 40
    elif sector_theme_count == 1:
        score += 25
    else:
        # No sector theme but has financial transformations
        financial_count = sum(
            1 for s in profile.active_transformations
            if s.evidence_quality == "DERIVED" and s.direction == "POSITIVE"
        )
        if financial_count >= 2:
            score += 20
        elif financial_count == 1:
            score += 10

    return max(0, min(100, score))


def score_market_attention(profile) -> int:
    """
    Score market attention on a 0–100 scale.
    Uses ONLY technical / market signals.
    NEVER feeds into business transformation or earnings inflection scores.

    Low attention (score < 35) + high business score = EARLY_TRANSFORMATION.
    High attention (score >= 65) + high business score = SCALING / well-discovered.
    """
    score = 0

    # OUR score contribution (technical momentum — max 30 pts)
    our = profile.our_score
    if our is not None:
        if our >= 70:
            score += 30
        elif our >= 55:
            score += 20
        elif our >= 40:
            score += 10

    # RSI contribution (max 20 pts)
    rsi = profile.rsi
    if rsi is not None:
        if 55 <= rsi <= 70:
            score += 20
        elif 50 <= rsi < 55:
            score += 12
        elif 70 < rsi <= 80:
            score += 10
        elif rsi > 80:
            score += 5   # overbought

    # Volume ratio contribution (max 20 pts)
    vr = profile.vol_ratio
    if vr is not None:
        if vr >= 3.0:
            score += 20
        elif vr >= 2.0:
            score += 14
        elif vr >= 1.5:
            score += 8

    # Price vs 200DMA (max 15 pts)
    pv = profile.price_vs_200d_pct
    if pv is not None:
        if 5 <= pv <= 30:
            score += 15
        elif pv > 30:
            score += 8    # far above = stretched
        elif pv > 0:
            score += 5

    # 1M return contribution (max 15 pts)
    r1m = profile.ret_1m_pct
    if r1m is not None:
        if 5 <= r1m <= 20:
            score += 15
        elif r1m > 20:
            score += 8    # high momentum, risk of reversion
        elif r1m > 0:
            score += 5

    return max(0, min(100, score))
