# research/radar_types.py
# Dataclasses for the Multibagger Radar research layer.
# RESEARCH ONLY — NOT A BUY RECOMMENDATION.
# No imports from paper_engine, broker, paper_scheduler, or any trading module.

from dataclasses import dataclass, field
from typing import List, Optional

# ── Transformation type registry ─────────────────────────────────────────────
# Detectable from yfinance financial data (evidence_quality: DERIVED)
FINANCIAL_TRANSFORMATION_TYPES = [
    "REVENUE_ACCELERATION",   # revenue_growth >= 20% or trend accelerating
    "EARNINGS_ACCELERATION",  # eps_growth >= 20% or PAT trend accelerating
    "MARGIN_EXPANSION",       # EBITDA margin improved >= 2pp
    "OPERATING_LEVERAGE",     # EBITDA growing faster than revenue
    "TURNAROUND",             # PAT moved negative → positive
    "DEBT_REDUCTION",         # D/E ratio improved YoY
    "ROCE_IMPROVEMENT",       # ROCE improved YoY
]

# Detectable from sector classification only (evidence_quality: SECTOR_CLASSIFIED)
SECTOR_THEME_TYPES = [
    "POWER_TRANSMISSION",
    "RENEWABLE_ENERGY",
    "DEFENCE_INDIGENISATION",
    "GOVERNMENT_CAPEX_TAILWIND",
    "SEMICONDUCTOR_EXPANSION",
    "AI_INFRASTRUCTURE",
    "DATA_CENTER_EXPANSION",
    "NETWORK_INFRASTRUCTURE",
    "TELECOM_CAPEX",
]

# Always DATA_UNAVAILABLE — yfinance does not carry these fields.
# NEVER infer these from sector, price, or generic news.
UNAVAILABLE_TRANSFORMATION_TYPES = [
    "ORDER_BOOK_EXPANSION",
    "CAPACITY_EXPANSION",
    "EXPORT_EXPANSION",
    "NEW_PRODUCT",
    "NEW_MARKET",
    "CUSTOMER_EXPANSION",
    "TECHNOLOGY_TRANSITION",
    "VERTICAL_INTEGRATION",
    "BUSINESS_MODEL_CHANGE",
]

TRANSFORMATION_TYPES = (
    FINANCIAL_TRANSFORMATION_TYPES
    + SECTOR_THEME_TYPES
    + UNAVAILABLE_TRANSFORMATION_TYPES
)

# Radar classifications (business score vs market attention)
RADAR_CLASSIFICATIONS = [
    "EARLY_TRANSFORMATION",   # Business high, Market Attention low
    "ACCELERATING",           # Business high, Attention medium, momentum up
    "SCALING",                # Business high, Attention medium-high
    "WATCH",                  # Business medium, signals emerging
    "HIGH_RISK",              # Risk score dominates
    "INSUFFICIENT_DATA",      # < 30% data completeness
]

EVIDENCE_QUALITY = ["REPORTED", "DERIVED", "SECTOR_CLASSIFIED", "UNAVAILABLE"]


# ── Sub-dataclasses ───────────────────────────────────────────────────────────

@dataclass
class TransformationSignal:
    """One detected (or unavailable) business transformation."""
    type: str               # from TRANSFORMATION_TYPES
    label: str              # human-readable: "Revenue Acceleration"
    metric: str             # exact value or explanation
    source: str             # e.g. "yfinance: SYMBOL.NS financials[Total Revenue]"
    evidence_quality: str   # from EVIDENCE_QUALITY
    confidence: str         # "HIGH" | "MEDIUM" | "LOW" | "NONE"
    direction: str          # "POSITIVE" | "CAUTION" | "RISK" | "UNAVAILABLE"


@dataclass
class FinancialTrend:
    """Multi-year trend for one metric (revenue, EBITDA, PAT, margin)."""
    metric_name: str
    years: List[str]                          # ["FY23", "FY24", "FY25"]
    values: List[Optional[float]]             # absolute values
    growth_rates: List[Optional[float]]       # YoY % changes
    is_accelerating: bool                     # growth_rate[-1] > growth_rate[-2]
    latest_value: Optional[float]
    evidence_quality: str


# ── Main profile dataclass ────────────────────────────────────────────────────

@dataclass
class CompanyRadarProfile:
    """Full research profile for one company. Read-only from trading layer."""

    # Identity
    symbol: str
    company_name: str
    sector: str           # from config.SECTOR_MAP
    yf_sector: str        # from yfinance info['sector']
    industry: str
    market_cap_cr: Optional[float]   # in Crores (market_cap / 1e7)

    # ── WHAT IS CHANGING? (business transformations only) ──────────────────
    active_transformations: List[TransformationSignal] = field(default_factory=list)
    transformation_count: int = 0       # financial + sector_theme only (not unavailable)
    primary_theme: Optional[str] = None
    secondary_themes: List[str] = field(default_factory=list)

    # Multi-year financial trends (from yfinance.financials)
    revenue_trend: Optional[FinancialTrend] = None
    ebitda_trend: Optional[FinancialTrend] = None
    pat_trend: Optional[FinancialTrend] = None
    ebitda_margin_trend: Optional[FinancialTrend] = None

    # Point-in-time fundamentals (from fetch.get_fundamentals)
    revenue_growth_pct: Optional[float] = None   # TTM YoY
    eps_growth_pct: Optional[float] = None

    # ── BUSINESS QUALITY (separate section from transformations) ───────────
    roe_pct: Optional[float] = None
    roce_pct: Optional[float] = None
    debt_to_equity: Optional[float] = None
    pe_trailing: Optional[float] = None
    fcf_cr: Optional[float] = None                 # Free cash flow in Crores (derived)
    ebitda_margin_latest_pct: Optional[float] = None

    # ── MARKET CONFIRMATION (separate section, read-only) ─────────────────
    # Technical — from opportunity_finder.score_single (READ-ONLY)
    our_score: Optional[int] = None
    our_setup_type: Optional[str] = None
    vol_ratio: Optional[float] = None
    rsi: Optional[float] = None
    adx: Optional[float] = None
    ema200: Optional[float] = None
    price_vs_200d_pct: Optional[float] = None
    ret_1m_pct: Optional[float] = None
    ret_3m_pct: Optional[float] = None

    # VIVEK — from vivek_equity_tool.get_vivek_state (READ-ONLY)
    vivek_signal: Optional[str] = None
    vivek_trend: Optional[str] = None
    vivek_golden_cross: Optional[bool] = None
    vivek_ema_alignment: Optional[str] = None

    # ── SIX PILLAR SCORES (0–100) ─────────────────────────────────────────
    # Business Transformation — derived from financial data + sector theme only
    score_business_transformation: int = 0   # 30% weight in composite

    # Earnings Inflection — revenue/EBITDA/PAT acceleration
    score_earnings_inflection: int = 0       # 20% weight

    # SIZE/THEME RUNWAY PROXY — market cap category + sector theme
    # Named "proxy" because actual runway data (order book, capacity) is unavailable
    score_runway_proxy: int = 0              # 15% weight

    # Valuation — sector-aware; 50 (neutral) if data unavailable
    score_valuation: int = 0                 # 10% weight
    valuation_data_available: bool = False   # if False, score is neutral 50

    # Market Attention — vol, RSI, ADX, OUR, price vs 200d
    # SEPARATE from business quality; never feeds business transformation score
    score_market_attention: int = 0          # 15% weight

    # Risk — D/E, FCF, margin compression, extreme valuation
    # Inverted in composite: high risk → lower final score
    score_risk: int = 0                      # contributes as (100 - score_risk) × 10%

    # ── Composite ─────────────────────────────────────────────────────────
    multibagger_radar_score: int = 0
    radar_classification: str = "INSUFFICIENT_DATA"

    # ── EVIDENCE GATE (label tier — NEVER affects the conviction score) ────
    # Separates "good company" from "transformation candidate" from
    # "high-potential transformation" using TS (transformation_count) as a
    # minimum-evidence gate, plus scale + completeness awareness. See
    # research/evidence_gate.py. TS itself is `transformation_count` above.
    multibagger_tier: str = "RESEARCH_CANDIDATE"
    multibagger_tier_label: str = "Research Candidate"
    multibagger_tier_rank: int = 1
    scale_band: str = "UNKNOWN"          # MEGA | LARGE | MID | SMALL | MICRO | UNKNOWN
    scale_constrained: bool = False      # large/mega-cap → not an asymmetric multibagger
    scale_asymmetry: str = "UNKNOWN"     # HIGH | MEDIUM | LOW | UNKNOWN (credible path to 2x)
    cyclicality: str = "UNKNOWN"         # STRUCTURAL | CYCLICAL | UNKNOWN (context only)
    multibagger_section: str = "DISCOVERY"  # SHORTLIST | WATCHLIST | DISCOVERY | REVIEW
    data_incomplete: bool = False        # gated out of the ranked shortlist → review
    evidence_gate_note: str = ""

    # ── Narrative ─────────────────────────────────────────────────────────
    why_on_radar: str = ""
    what_must_happen: List[str] = field(default_factory=list)
    top_risks: List[str] = field(default_factory=list)

    # ── Data quality ──────────────────────────────────────────────────────
    data_completeness_pct: int = 0     # 0–100 based on 10 key fields
    data_gaps: List[str] = field(default_factory=list)
    last_financial_update: str = ""
    data_timestamp: str = ""
