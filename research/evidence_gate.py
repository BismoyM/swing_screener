"""
research/evidence_gate.py — the Multibagger evidence gate.

WHY THIS EXISTS
---------------
The Conviction V2 score is a weighted composite in which business
transformation is only one pillar. So a company can post a high Conviction
purely on financial/valuation/attention strength while having ZERO structural-
transformation evidence (e.g. CHENNPETRO: Conviction 77, TS 0). For a generic
screener that is fine; for a *multibagger* finder it is not — it lets financial
strength overpower the absence of a transformation.

This module adds an explicit LABEL GATE on top of the frozen scoring. It uses
the count of structural transformation signals (``TS`` = transformation_count)
as a minimum-evidence gate, recognises market-cap SCALE constraints, and marks
DATA-INCOMPLETE candidates for review instead of ranking them.

    TS 0–1  ->  RESEARCH CANDIDATE          (good company; no transformation yet)
    TS 2–3  ->  MULTIBAGGER WATCH           (early structural evidence)
    TS 4+   ->  HIGH-POTENTIAL TRANSFORMATION

HARD RULE
---------
This is a pure, deterministic labelling/ordering layer. It computes NO score and
NEVER mutates the Conviction V2 score. It does not multiply Conviction × TS
(that would be another arbitrary hack) — it *gates and orders* by evidence.
RESEARCH ONLY — NOT A BUY RECOMMENDATION.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

# ── Evidence-gate thresholds (TS = number of structural transformation signals) ──
WATCH_MIN_TS = 2            # TS >= 2  -> at least MULTIBAGGER_WATCH
HIGH_POTENTIAL_MIN_TS = 4   # TS >= 4  -> HIGH_POTENTIAL_TRANSFORMATION

# ── Data-completeness gate ──────────────────────────────────────────────────────
# Below this, a candidate is DATA INCOMPLETE / REVIEW — shown, but never ranked
# inside the multibagger shortlist as if it were a complete, comparable profile.
MIN_DATA_COMPLETENESS_PCT = 40

# ── Market-cap scale bands (₹ Crore) ───────────────────────────────────────────
# A very large company needs an enormous ABSOLUTE increase in earnings / market
# value to multibag, so scale is recognised explicitly rather than treating a
# large-cap TS4 as equivalent to a ₹1,000–10,000 Cr TS4.
MEGA_CAP_CR = 100_000       # ₹1 lakh Cr+
LARGE_CAP_CR = 50_000
MID_CAP_CR = 20_000
SMALL_CAP_CR = 1_000        # ₹1,000–20,000 Cr — the multibagger sweet spot
# LARGE and MEGA are treated as "scale-constrained" for asymmetric-multibagger purposes.
SCALE_CONSTRAINED_MIN_CR = LARGE_CAP_CR

# ── Tier registry ──────────────────────────────────────────────────────────────
TIER_DATA_INCOMPLETE = "DATA_INCOMPLETE"
TIER_RESEARCH_CANDIDATE = "RESEARCH_CANDIDATE"
TIER_MULTIBAGGER_WATCH = "MULTIBAGGER_WATCH"
TIER_HIGH_POTENTIAL = "HIGH_POTENTIAL_TRANSFORMATION"

_TIER_LABEL = {
    TIER_DATA_INCOMPLETE: "Data Incomplete / Review",
    TIER_RESEARCH_CANDIDATE: "Research Candidate",
    TIER_MULTIBAGGER_WATCH: "Transformation Watch",
    TIER_HIGH_POTENTIAL: "High Transformation Potential",
}

# ── Scale asymmetry (deterministic HIGH/MEDIUM/LOW — NOT a numeric score) ────────
# "Good company" vs "credible path to 2x". A very large company needs a much larger
# absolute value creation to multibag, so smaller caps carry more asymmetry. This is
# context only; it never alters Conviction V2 (market cap already lives in Re-rating
# Room). Derived from the scale band, with a strong-transformation mid-cap allowed to
# read HIGH (small/mid-cap + strong transformation -> HIGH).
SCALE_ASYMMETRY_HIGH = "HIGH"
SCALE_ASYMMETRY_MEDIUM = "MEDIUM"
SCALE_ASYMMETRY_LOW = "LOW"
SCALE_ASYMMETRY_UNKNOWN = "UNKNOWN"

# ── Output sections (qualification, then ranking) ───────────────────────────────
SECTION_SHORTLIST = "MULTIBAGGER_SHORTLIST"     # TS>=4 with genuine structural evidence
SECTION_WATCHLIST = "TRANSFORMATION_WATCHLIST"  # TS 2-3, or a non-structural high-TS spike
SECTION_DISCOVERY = "DISCOVERY"                 # TS 0-1 — quant-interesting only
SECTION_REVIEW = "REVIEW"                       # data-incomplete — not ranked

_SECTION_LABEL = {
    SECTION_SHORTLIST: "Multibagger Shortlist",
    SECTION_WATCHLIST: "Transformation Watchlist",
    SECTION_DISCOVERY: "Discovery Candidates",
    SECTION_REVIEW: "Data Incomplete / Review",
}

# The Multibagger shortlist qualifies only names with strong transformation evidence.
MULTIBAGGER_SHORTLIST_MIN_TS = HIGH_POTENTIAL_MIN_TS   # TS >= 4

# Display ordering rank: higher = stronger structural evidence.
# DATA_INCOMPLETE is not rankable (kept out of the multibagger shortlist).
_TIER_RANK = {
    TIER_DATA_INCOMPLETE: -1,
    TIER_RESEARCH_CANDIDATE: 1,
    TIER_MULTIBAGGER_WATCH: 2,
    TIER_HIGH_POTENTIAL: 3,
}
_MIN_RANKABLE_RANK = 1


@dataclass
class EvidenceGate:
    """The evidence-gate verdict for one candidate. Pure label/ordering data."""
    tier: str                       # machine tier (see registry)
    label: str                      # human label, incl. any scale annotation
    base_label: str                 # human label WITHOUT scale annotation
    rank: int                       # display tier rank (higher = stronger evidence)
    ts: int                         # transformation score (structural signals) used
    is_multibagger_labelable: bool  # WATCH/HIGH_POTENTIAL, complete, meaningful evidence
    data_incomplete: bool
    scale_band: str                 # MEGA | LARGE | MID | SMALL | MICRO | UNKNOWN
    scale_constrained: bool         # large/mega-cap → not an asymmetric multibagger
    scale_asymmetry: str            # HIGH | MEDIUM | LOW | UNKNOWN (credible path to 2x)
    note: str                       # short human explanation of the verdict

    def section(self, *, structural: bool = True) -> str:
        """Output section for this verdict (qualification gate).

        Only HIGH_POTENTIAL (TS>=4) with genuine structural evidence enters the
        Multibagger shortlist; a non-structural high-TS name — an explicit
        cyclical business or a purely-financial spike (structural=False) — is
        demoted to the watchlist.
        """
        return section_for(self.tier, structural=structural)

    @property
    def order_rank(self) -> int:
        """Rank used for shortlist ordering.

        DATA_INCOMPLETE is excluded from the shortlist entirely (handled by the
        caller). A scale-constrained name is demoted ONE evidence band for
        ordering — a ₹50k Cr+ company with strong TS is still surfaced, but it
        should not sit above a genuine small/mid-cap transformation in the
        *multibagger* shortlist. The displayed tier/label stays TS-truthful.
        """
        if self.tier == TIER_DATA_INCOMPLETE:
            return _TIER_RANK[TIER_DATA_INCOMPLETE]
        if self.scale_constrained:
            return max(_MIN_RANKABLE_RANK, self.rank - 1)
        return self.rank


def scale_band(market_cap_cr: Optional[float]) -> str:
    """Bucket a market cap (₹ Cr) into a scale band."""
    if market_cap_cr is None or market_cap_cr <= 0:
        return "UNKNOWN"
    if market_cap_cr >= MEGA_CAP_CR:
        return "MEGA"
    if market_cap_cr >= LARGE_CAP_CR:
        return "LARGE"
    if market_cap_cr >= MID_CAP_CR:
        return "MID"
    if market_cap_cr >= SMALL_CAP_CR:
        return "SMALL"
    return "MICRO"


def is_scale_constrained(market_cap_cr: Optional[float]) -> bool:
    """True for large/mega-caps that need an enormous absolute move to multibag."""
    return market_cap_cr is not None and market_cap_cr >= SCALE_CONSTRAINED_MIN_CR


def scale_asymmetry(market_cap_cr: Optional[float], ts: Optional[int] = 0) -> str:
    """Deterministic HIGH/MEDIUM/LOW asymmetry (credible path to 2x). NOT a score.

    small/micro-cap                       -> HIGH
    mid-cap + strong transformation (TS4+) -> HIGH   (else MEDIUM)
    large/mega-cap                         -> LOW
    unknown market cap                     -> UNKNOWN
    """
    band = scale_band(market_cap_cr)
    if band == "UNKNOWN":
        return SCALE_ASYMMETRY_UNKNOWN
    if band in ("MEGA", "LARGE"):
        return SCALE_ASYMMETRY_LOW
    if band == "MID":
        return SCALE_ASYMMETRY_HIGH if int(ts or 0) >= MULTIBAGGER_SHORTLIST_MIN_TS \
            else SCALE_ASYMMETRY_MEDIUM
    return SCALE_ASYMMETRY_HIGH   # SMALL, MICRO


def section_for(tier: str, *, structural: bool = True) -> str:
    """Map an evidence tier to an output section (the qualification gate).

    DATA_INCOMPLETE  -> REVIEW
    HIGH_POTENTIAL   -> SHORTLIST (genuine structural) | WATCHLIST (non-structural:
                        cyclical or financial-only)
    MULTIBAGGER_WATCH-> WATCHLIST
    RESEARCH         -> DISCOVERY
    """
    if tier == TIER_DATA_INCOMPLETE:
        return SECTION_REVIEW
    if tier == TIER_HIGH_POTENTIAL:
        return SECTION_SHORTLIST if structural else SECTION_WATCHLIST
    if tier == TIER_MULTIBAGGER_WATCH:
        return SECTION_WATCHLIST
    return SECTION_DISCOVERY


def section_label(section: str) -> str:
    return _SECTION_LABEL.get(section, section)


def _base_tier_from_ts(ts: int) -> str:
    if ts >= HIGH_POTENTIAL_MIN_TS:
        return TIER_HIGH_POTENTIAL
    if ts >= WATCH_MIN_TS:
        return TIER_MULTIBAGGER_WATCH
    return TIER_RESEARCH_CANDIDATE


def _scale_note(band: str, market_cap_cr: Optional[float]) -> str:
    if band == "MEGA":
        return ("₹{:,.0f} Cr mega-cap — needs an enormous absolute re-rating to "
                "multibag; frame as a quality compounder, not an asymmetric "
                "multibagger.".format(market_cap_cr))
    if band == "LARGE":
        return ("₹{:,.0f} Cr large-cap — scale limits asymmetric upside; treat as a "
                "quality/compounder candidate.".format(market_cap_cr))
    return ""


def evaluate(
    ts: Optional[int],
    data_completeness_pct: Optional[int],
    market_cap_cr: Optional[float],
    *,
    has_conviction: bool = True,
) -> EvidenceGate:
    """Compute the evidence-gate verdict from raw facts.

    Args:
        ts:                    transformation score (count of structural signals).
        data_completeness_pct: 0–100 profile completeness (None = unknown).
        market_cap_cr:         market cap in ₹ Crore (None = unknown).
        has_conviction:        whether a usable conviction score exists.

    Ordering/label rules live here; no scoring is performed.
    """
    ts_val = int(ts or 0)
    band = scale_band(market_cap_cr)
    constrained = is_scale_constrained(market_cap_cr)
    asymmetry = scale_asymmetry(market_cap_cr, ts_val)

    # ── Completeness gate: incomplete → REVIEW, never ranked as a peer. ──────────
    # Unknown completeness (None) is NOT treated as incomplete on its own; we only
    # gate on a *known-low* completeness, a missing market cap, or a missing score.
    incomplete = (
        (data_completeness_pct is not None and data_completeness_pct < MIN_DATA_COMPLETENESS_PCT)
        or market_cap_cr is None
        or not has_conviction
    )
    if incomplete:
        reasons = []
        if data_completeness_pct is not None and data_completeness_pct < MIN_DATA_COMPLETENESS_PCT:
            reasons.append("data completeness {}% < {}%".format(
                data_completeness_pct, MIN_DATA_COMPLETENESS_PCT))
        if market_cap_cr is None:
            reasons.append("market cap unavailable")
        if not has_conviction:
            reasons.append("conviction unavailable")
        return EvidenceGate(
            tier=TIER_DATA_INCOMPLETE,
            label=_TIER_LABEL[TIER_DATA_INCOMPLETE],
            base_label=_TIER_LABEL[TIER_DATA_INCOMPLETE],
            rank=_TIER_RANK[TIER_DATA_INCOMPLETE],
            ts=ts_val,
            is_multibagger_labelable=False,
            data_incomplete=True,
            scale_band=band,
            scale_constrained=constrained,
            scale_asymmetry=asymmetry,
            note="Incomplete profile ({}) — review before ranking.".format(
                "; ".join(reasons)),
        )

    tier = _base_tier_from_ts(ts_val)
    label = _TIER_LABEL[tier]
    base_label = label
    labelable = tier in (TIER_MULTIBAGGER_WATCH, TIER_HIGH_POTENTIAL)

    # Base note explaining the TS gate.
    if tier == TIER_HIGH_POTENTIAL:
        note = "TS {} — {}+ structural transformation signals.".format(ts_val, HIGH_POTENTIAL_MIN_TS)
    elif tier == TIER_MULTIBAGGER_WATCH:
        note = "TS {} — early structural transformation evidence.".format(ts_val)
    else:
        note = ("TS {} — no structural transformation evidence yet; financial/"
                "quality strength only.".format(ts_val))

    # Scale annotation (recognise, don't hide).
    scale_txt = _scale_note(band, market_cap_cr)
    if scale_txt:
        label = "{} · scale-constrained".format(label)
        note = "{} {}".format(note, scale_txt)

    return EvidenceGate(
        tier=tier,
        label=label,
        base_label=base_label,
        rank=_TIER_RANK[tier],
        ts=ts_val,
        is_multibagger_labelable=labelable,
        data_incomplete=False,
        scale_band=band,
        scale_constrained=constrained,
        scale_asymmetry=asymmetry,
        note=note,
    )


def evaluate_profile(profile) -> EvidenceGate:
    """Convenience wrapper reading the fields off a CompanyRadarProfile-like object.

    Tolerant of partial objects (uses getattr defaults) so it is safe on test
    doubles and on profiles built before this layer existed.
    """
    ts = getattr(profile, "transformation_count", None)
    completeness = getattr(profile, "data_completeness_pct", None)
    mcap = getattr(profile, "market_cap_cr", None)
    score = getattr(profile, "multibagger_radar_score", None)
    has_conviction = score is not None and int(score or 0) > 0
    return evaluate(ts, completeness, mcap, has_conviction=has_conviction)
