# research/transformation_engine.py
# Detects business transformations from financial data and sector classification.
# RESEARCH ONLY — NOT A BUY RECOMMENDATION.
# Does NOT import from paper_engine, broker, paper_scheduler, or any trading module.

from typing import List, Optional, TYPE_CHECKING

if TYPE_CHECKING:
    from research.radar_types import CompanyRadarProfile

from research.radar_types import (
    TransformationSignal,
    FinancialTrend,
    FINANCIAL_TRANSFORMATION_TYPES,
    SECTOR_THEME_TYPES,
    UNAVAILABLE_TRANSFORMATION_TYPES,
    RADAR_CLASSIFICATIONS,
)

# ── Sector → theme mapping ────────────────────────────────────────────────────
# Maps config.SECTOR_MAP keys to applicable SECTOR_THEME_TYPES.
# A company may receive multiple sector-theme signals.
SECTOR_THEME_MAP = {
    "Power-Renewables":  ["RENEWABLE_ENERGY", "POWER_TRANSMISSION"],
    "Cables-Wires":      ["POWER_TRANSMISSION", "GOVERNMENT_CAPEX_TAILWIND"],
    "Capital-Goods":     ["GOVERNMENT_CAPEX_TAILWIND"],
    "Railways":          ["GOVERNMENT_CAPEX_TAILWIND"],
    "Defence":           ["DEFENCE_INDIGENISATION", "GOVERNMENT_CAPEX_TAILWIND"],
    "Semiconductor":     ["SEMICONDUCTOR_EXPANSION", "AI_INFRASTRUCTURE"],
    "IT":                ["AI_INFRASTRUCTURE", "DATA_CENTER_EXPANSION"],
    "Telecom":           ["TELECOM_CAPEX", "NETWORK_INFRASTRUCTURE"],
    "Telecom-Infra":     ["TELECOM_CAPEX", "NETWORK_INFRASTRUCTURE"],
}

# Human-readable labels for each transformation type
TRANSFORMATION_LABELS = {
    "REVENUE_ACCELERATION":     "Revenue Acceleration",
    "EARNINGS_ACCELERATION":    "Earnings Acceleration",
    "MARGIN_EXPANSION":         "Margin Expansion",
    "OPERATING_LEVERAGE":       "Operating Leverage",
    "TURNAROUND":               "Business Turnaround",
    "DEBT_REDUCTION":           "Debt Reduction",
    "ROCE_IMPROVEMENT":         "ROCE Improvement",
    "POWER_TRANSMISSION":       "Power Transmission Sector",
    "RENEWABLE_ENERGY":         "Renewable Energy Sector",
    "DEFENCE_INDIGENISATION":   "Defence Indigenisation Theme",
    "GOVERNMENT_CAPEX_TAILWIND": "Government Capex Tailwind",
    "SEMICONDUCTOR_EXPANSION":  "Semiconductor/Electronics Sector",
    "AI_INFRASTRUCTURE":        "AI/Data Infrastructure Sector",
    "DATA_CENTER_EXPANSION":    "Data Centre Infrastructure Sector",
    "NETWORK_INFRASTRUCTURE":   "Network Infrastructure Sector",
    "TELECOM_CAPEX":            "Telecom Capex Cycle",
    "ORDER_BOOK_EXPANSION":     "Order Book Expansion",
    "CAPACITY_EXPANSION":       "Capacity Expansion",
    "EXPORT_EXPANSION":         "Export Expansion",
    "NEW_PRODUCT":              "New Product Launch",
    "NEW_MARKET":               "New Market Entry",
    "CUSTOMER_EXPANSION":       "Customer Base Expansion",
    "TECHNOLOGY_TRANSITION":    "Technology Transition",
    "VERTICAL_INTEGRATION":     "Vertical Integration",
    "BUSINESS_MODEL_CHANGE":    "Business Model Change",
}


def _unavailable_signal(ttype: str) -> TransformationSignal:
    return TransformationSignal(
        type=ttype,
        label=TRANSFORMATION_LABELS.get(ttype, ttype),
        metric="Data unavailable — requires quarterly filing data not present in yfinance",
        source="N/A",
        evidence_quality="UNAVAILABLE",
        confidence="NONE",
        direction="UNAVAILABLE",
    )


def _detect_financial_transformations(profile) -> List[TransformationSignal]:
    """
    Detect transformations measurable from yfinance financial data.
    These use evidence_quality DERIVED (computed from reported figures).
    """
    signals = []

    # 1. REVENUE_ACCELERATION
    rev_accel = False
    metric_str = "Revenue growth data unavailable"
    if profile.revenue_growth_pct is not None and profile.revenue_growth_pct >= 20:
        rev_accel = True
        metric_str = "Revenue growth {:.1f}% YoY (TTM)".format(profile.revenue_growth_pct)
    elif (profile.revenue_trend is not None
          and profile.revenue_trend.is_accelerating
          and len(profile.revenue_trend.growth_rates) >= 2):
        rates = [r for r in profile.revenue_trend.growth_rates if r is not None]
        if len(rates) >= 2:
            rev_accel = True
            metric_str = "Revenue growth accelerating: {:.1f}% → {:.1f}%".format(
                rates[-2], rates[-1])
    if rev_accel:
        signals.append(TransformationSignal(
            type="REVENUE_ACCELERATION",
            label=TRANSFORMATION_LABELS["REVENUE_ACCELERATION"],
            metric=metric_str,
            source="yfinance: {}.NS info[revenueGrowth] / financials[Total Revenue]".format(
                profile.symbol),
            evidence_quality="DERIVED",
            confidence="MEDIUM",
            direction="POSITIVE",
        ))

    # 2. EARNINGS_ACCELERATION
    earn_accel = False
    earn_metric = "Earnings growth data unavailable"
    if profile.eps_growth_pct is not None and profile.eps_growth_pct >= 20:
        earn_accel = True
        earn_metric = "EPS growth {:.1f}% YoY (TTM)".format(profile.eps_growth_pct)
    elif (profile.pat_trend is not None
          and profile.pat_trend.is_accelerating
          and len(profile.pat_trend.growth_rates) >= 2):
        rates = [r for r in profile.pat_trend.growth_rates if r is not None]
        if len(rates) >= 2 and rates[-1] is not None and rates[-2] is not None:
            earn_accel = True
            earn_metric = "PAT growth accelerating: {:.1f}% → {:.1f}%".format(
                rates[-2], rates[-1])
    if earn_accel:
        signals.append(TransformationSignal(
            type="EARNINGS_ACCELERATION",
            label=TRANSFORMATION_LABELS["EARNINGS_ACCELERATION"],
            metric=earn_metric,
            source="yfinance: {}.NS info[earningsGrowth] / financials[Net Income]".format(
                profile.symbol),
            evidence_quality="DERIVED",
            confidence="MEDIUM",
            direction="POSITIVE",
        ))

    # 3. MARGIN_EXPANSION
    if (profile.ebitda_margin_trend is not None
            and len(profile.ebitda_margin_trend.values) >= 2):
        vals = [v for v in profile.ebitda_margin_trend.values if v is not None]
        if len(vals) >= 2 and vals[-1] is not None and vals[-2] is not None:
            improvement = vals[-1] - vals[-2]
            if improvement >= 2.0:
                signals.append(TransformationSignal(
                    type="MARGIN_EXPANSION",
                    label=TRANSFORMATION_LABELS["MARGIN_EXPANSION"],
                    metric="EBITDA margin expanded {:.1f}pp ({:.1f}% → {:.1f}%)".format(
                        improvement, vals[-2], vals[-1]),
                    source="yfinance: {}.NS financials derived".format(profile.symbol),
                    evidence_quality="DERIVED",
                    confidence="MEDIUM",
                    direction="POSITIVE",
                ))

    # 4. OPERATING_LEVERAGE
    if (profile.revenue_trend is not None and profile.ebitda_trend is not None):
        rev_rates = [r for r in profile.revenue_trend.growth_rates if r is not None]
        ebt_rates = [r for r in profile.ebitda_trend.growth_rates if r is not None]
        if rev_rates and ebt_rates:
            last_rev = rev_rates[-1]
            last_ebt = ebt_rates[-1]
            if (last_rev is not None and last_ebt is not None
                    and last_ebt > last_rev + 5 and last_rev > 0):
                signals.append(TransformationSignal(
                    type="OPERATING_LEVERAGE",
                    label=TRANSFORMATION_LABELS["OPERATING_LEVERAGE"],
                    metric="EBITDA grew {:.1f}% vs Revenue {:.1f}% (operating leverage)".format(
                        last_ebt, last_rev),
                    source="yfinance: {}.NS financials derived".format(profile.symbol),
                    evidence_quality="DERIVED",
                    confidence="MEDIUM",
                    direction="POSITIVE",
                ))

    # 5. TURNAROUND (PAT negative → positive)
    if (profile.pat_trend is not None and len(profile.pat_trend.values) >= 2):
        vals = [v for v in profile.pat_trend.values if v is not None]
        if len(vals) >= 2 and vals[-2] is not None and vals[-1] is not None:
            if vals[-2] < 0 and vals[-1] > 0:
                signals.append(TransformationSignal(
                    type="TURNAROUND",
                    label=TRANSFORMATION_LABELS["TURNAROUND"],
                    metric="PAT moved from loss ({:.0f}Cr) to profit ({:.0f}Cr)".format(
                        vals[-2] / 1e7, vals[-1] / 1e7),
                    source="yfinance: {}.NS financials[Net Income]".format(profile.symbol),
                    evidence_quality="DERIVED",
                    confidence="HIGH",
                    direction="POSITIVE",
                ))

    # 6. DEBT_REDUCTION (D/E improved — need YoY; proxy: D/E < 0.5 as low-debt signal)
    # Full YoY D/E trend requires balance_sheet comparison — stored in debt_to_equity (current only)
    # Conservative: only flag if we have a declining trend from ebitda_margin_trend years
    # We skip this unless the service provides a prior_debt_to_equity field (it doesn't yet)
    # So we mark it as a gap — do not invent
    pass

    # 7. ROCE_IMPROVEMENT — similar issue; we have current ROCE but not YoY
    # Skip for now — no prior year ROCE stored; mark as not detectable without historical balance sheet
    pass

    return signals


def _detect_sector_theme_signals(profile) -> List[TransformationSignal]:
    """
    Detect sector-theme signals based on sector classification.
    These use evidence_quality SECTOR_CLASSIFIED — not REPORTED or DERIVED.
    They describe industry positioning, not measured financial outcomes.
    """
    signals = []
    sector = profile.sector  # from config.SECTOR_MAP lookup
    applicable = SECTOR_THEME_MAP.get(sector, [])
    for ttype in applicable:
        signals.append(TransformationSignal(
            type=ttype,
            label=TRANSFORMATION_LABELS.get(ttype, ttype),
            metric="Sector classified as '{}' — structural theme, not measured outcome".format(
                sector),
            source="config.SECTOR_MAP sector classification",
            evidence_quality="SECTOR_CLASSIFIED",
            confidence="LOW",
            direction="POSITIVE",
        ))
    return signals


def detect_transformations(profile) -> List[TransformationSignal]:
    """
    Main entry point: detect all transformation signals for a company profile.

    Returns a list containing:
    - Detected financial signals (DERIVED)
    - Sector-theme signals (SECTOR_CLASSIFIED)
    - DATA_UNAVAILABLE signals for types that require data not in yfinance

    Business transformation score must only use DERIVED signals.
    SECTOR_CLASSIFIED signals inform theme classification only.
    VIVEK/OUR signals are never used here.
    """
    financial = _detect_financial_transformations(profile)
    sector_theme = _detect_sector_theme_signals(profile)
    unavailable = [_unavailable_signal(t) for t in UNAVAILABLE_TRANSFORMATION_TYPES]

    return financial + sector_theme + unavailable


def count_active_transformations(signals: List[TransformationSignal]) -> int:
    """Count only DERIVED and SECTOR_CLASSIFIED signals (not UNAVAILABLE)."""
    return sum(
        1 for s in signals
        if s.evidence_quality in ("DERIVED", "SECTOR_CLASSIFIED")
    )


# Cyclicality context (never changes TS). A strong financial year alone is not a
# structural transformation: DERIVED signals are measured financial acceleration
# (which can be a commodity / cyclical spike), whereas SECTOR_CLASSIFIED signals /
# a primary theme indicate a structural expansion (new segment, capacity, order
# pipeline, export, AI/HPC, defence, grid, semiconductors, ...).
CYCLICALITY_STRUCTURAL = "STRUCTURAL"
CYCLICALITY_CYCLICAL = "CYCLICAL"
CYCLICALITY_UNKNOWN = "UNKNOWN"

# Sectors whose earnings are primarily commodity-cycle driven (explicit cyclical
# evidence). Kept intentionally in sync with discovery_funnel._CYCLICAL_SECTORS.
# The company's ``sector`` uses the config taxonomy (e.g. "Oil-Gas", "Metals");
# ``industry`` is the finer yfinance label used as a keyword backstop.
_CYCLICAL_SECTORS = {
    "Metals", "Oil-Gas", "Chemicals", "Infra-Cement", "Textiles", "Textile",
    "Power-Renewables", "Cement", "Sugar", "Mining", "Steel", "Paper",
    "Commodities",
}
_CYCLICAL_INDUSTRY_KEYWORDS = (
    "refin", "metal", "mining", "steel", "alumin", "cement", "sugar",
    "paper", "commodit", "petrochem", "fertiliz", "fertil",
)


def _has_explicit_cyclical_evidence(profile) -> bool:
    """True when the base business is a known commodity-cycle sector/industry.

    This is *explicit* cyclical evidence (a metals / oil & gas / bulk-chemicals /
    cement business), distinct from a merely strong financial year. Financial
    acceleration on its own is NOT treated as cyclical here.
    """
    sector = str(getattr(profile, "sector", "") or "")
    if sector in _CYCLICAL_SECTORS:
        return True
    industry = str(getattr(profile, "industry", "") or "").lower()
    return any(kw in industry for kw in _CYCLICAL_INDUSTRY_KEYWORDS)


def classify_cyclicality(profile) -> str:
    """Classify a profile's transformation evidence: structural / cyclical / unknown.

    STRUCTURAL — genuine structural-theme evidence: at least one SECTOR_CLASSIFIED
                 signal (new segment, capacity, order pipeline, export, AI/HPC,
                 defence, grid, semiconductors, ...).
    CYCLICAL   — no structural theme, but explicit cyclical evidence: the base
                 business is a commodity-cycle sector (metals, oil & gas /
                 refining, bulk chemicals, cement, ...).
    UNKNOWN    — financial acceleration alone (DERIVED signals only) or no active
                 signals at all. A strong financial year is NOT proof of a
                 structural transformation, so STRUCTURAL is never inferred from it.

    Context flag only. It NEVER changes TS (transformation_count) or any score.

    NOTE: a truthy ``primary_theme`` is deliberately NOT sufficient for
    STRUCTURAL. ``finalize_profile`` falls back to a *financial* signal label
    (e.g. "Revenue Acceleration") for ``primary_theme`` when no sector theme
    exists; treating that as structural is the bug this fix removes — it let
    purely-financial TS4/5 spikes (e.g. CHENNPETRO) into the Multibagger shortlist.
    """
    signals = getattr(profile, "active_transformations", None) or []
    has_structural = any(
        getattr(s, "evidence_quality", "") == "SECTOR_CLASSIFIED" for s in signals
    )
    if has_structural:
        return CYCLICALITY_STRUCTURAL
    if _has_explicit_cyclical_evidence(profile):
        return CYCLICALITY_CYCLICAL
    return CYCLICALITY_UNKNOWN


def classify_radar(business_score: int, market_attention_score: int,
                   risk_score: int, data_completeness_pct: int) -> str:
    """Map pillar scores to a radar classification."""
    if data_completeness_pct < 30:
        return "INSUFFICIENT_DATA"
    if risk_score >= 70:
        return "HIGH_RISK"
    if business_score >= 60 and market_attention_score < 35:
        return "EARLY_TRANSFORMATION"
    if business_score >= 60 and market_attention_score >= 35 and market_attention_score < 65:
        return "ACCELERATING"
    if business_score >= 60 and market_attention_score >= 65:
        return "SCALING"
    if business_score >= 35:
        return "WATCH"
    return "INSUFFICIENT_DATA"


def build_why_on_radar(profile) -> str:
    """Generate a 1–3 sentence explanation of why the company is on the radar."""
    parts = []
    financial_signals = [
        s for s in profile.active_transformations
        if s.evidence_quality == "DERIVED" and s.direction == "POSITIVE"
    ]
    sector_signals = [
        s for s in profile.active_transformations
        if s.evidence_quality == "SECTOR_CLASSIFIED"
    ]

    if financial_signals:
        labels = [s.label for s in financial_signals[:3]]
        parts.append("Measurable business change: {}.".format(", ".join(labels)))
    if sector_signals:
        themes = [s.label for s in sector_signals[:2]]
        parts.append("Sector theme: {}.".format(", ".join(themes)))
    if not parts:
        return "No measurable transformation signal detected. Data may be incomplete."

    if profile.score_earnings_inflection >= 50:
        parts.append("Earnings inflection is visible in reported data.")
    return " ".join(parts)


def build_top_risks(profile) -> List[str]:
    """Build a list of top risks based on available data."""
    risks = []

    if profile.debt_to_equity is not None and profile.debt_to_equity > 1.5:
        risks.append("High leverage: D/E = {:.2f}".format(profile.debt_to_equity))

    if profile.fcf_cr is not None and profile.fcf_cr < 0:
        risks.append("Negative free cash flow: ₹{:.0f}Cr".format(profile.fcf_cr))

    if profile.pe_trailing is not None and profile.pe_trailing > 60:
        risks.append("High valuation: PE = {:.1f}×".format(profile.pe_trailing))

    if profile.data_completeness_pct < 50:
        risks.append(
            "Low data coverage ({:.0f}%): scores are less reliable".format(
                profile.data_completeness_pct))

    if profile.roe_pct is not None and profile.roe_pct < 8:
        risks.append("Low ROE: {:.1f}% — weak capital efficiency".format(profile.roe_pct))

    if not risks:
        risks.append("No major red flags detected in available data. "
                     "Order book, capacity, and promoter pledge data not available — "
                     "review company filings independently.")
    return risks[:5]
