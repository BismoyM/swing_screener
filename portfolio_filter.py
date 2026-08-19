"""
portfolio_filter.py — Stage 3 of the Multibagger pipeline.

    FULL LIQUID MARKET
         v
    DISCOVERY FUNNEL        (Stage 1 — discovery_funnel.py)
         v
    50–100 candidates
         v
    CONVICTION V2           (Stage 2 — services/multibagger_service.py, FROZEN)
         v
    TOP 10  (by conviction)
         v
    PORTFOLIO FILTER   <<<  (Stage 3 — THIS FILE)
         v
    TOP 5–7  (research / watchlist shortlist)

Purpose
-------
Turn the conviction-ranked TOP 10 into a *portfolio-sensible* TOP 5–7 research
shortlist. This stage is a deterministic re-ranker / pruner. It applies
portfolio-construction judgement:

    - conviction ranking      (primary order — taken AS-IS from Stage 2)
    - existing exposure        (drop names you already hold)
    - sector concentration     (cap names per sector in the shortlist)
    - liquidity                (floor on market cap)
    - position limits / capital (free slots + cash available — context)
    - risk                     (tie-breaker only)

HARD GUARANTEE
--------------
This stage NEVER alters the Conviction V2 score. It only reads
``profile.multibagger_radar_score`` (and ``profile.score_risk`` as a tie-break)
to decide ordering / admission. No profile field is mutated. It is pure and
does no network I/O (holdings are read from the existing local infrastructure).

Output is research / watchlist only — it is NOT wired to any order placement.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional, Sequence, Set, Dict

# ── Portfolio limits (reuse the existing swing-book config; safe fallbacks) ─────
try:
    from config import (
        CAPITAL as _CAPITAL,
        MAX_POSITIONS as _MAX_POSITIONS,
        MAX_STOCKS_PER_SECTOR as _MAX_STOCKS_PER_SECTOR,
    )
except Exception:                                        # pragma: no cover
    _CAPITAL = 300_000
    _MAX_POSITIONS = 10
    _MAX_STOCKS_PER_SECTOR = 2

# A multibagger research candidate must clear a basic liquidity floor. Stage 1's
# universe is already liquidity-filtered; this is a defensive backstop.
MIN_LIQUIDITY_CR = 300.0

# Target size of the final shortlist.
TARGET_MIN = 5
TARGET_MAX = 7


# ── Result types ───────────────────────────────────────────────────────────────
@dataclass
class FilteredCandidate:
    """One name that cleared (or was held back by) the portfolio filter."""
    symbol: str
    profile: object                       # CompanyRadarProfile (read-only)
    conviction_score: int                 # == profile.multibagger_radar_score (unchanged)
    sector: str
    market_cap_cr: Optional[float]
    notes: List[str] = field(default_factory=list)   # portfolio-context flags
    # Evidence-gate labelling (never affects the conviction score).
    tier: str = "RESEARCH_CANDIDATE"
    tier_label: str = "Research Candidate"
    tier_rank: int = 1
    ts: int = 0                           # transformation score (structural signals)
    scale_band: str = "UNKNOWN"
    scale_constrained: bool = False


@dataclass
class PortfolioContext:
    capital: float
    max_positions: int
    held_symbols: List[str]
    held_count: int
    free_slots: int
    deployed_capital: float
    cash_available: float
    portfolio_full: bool
    sector_cap: int


@dataclass
class PortfolioFilterResult:
    shortlist:    List[FilteredCandidate]                 # the TOP 5–7
    already_held: List[FilteredCandidate] = field(default_factory=list)
    waitlist:     List[FilteredCandidate] = field(default_factory=list)  # dropped, with reason
    review:       List[FilteredCandidate] = field(default_factory=list)  # data-incomplete → not ranked
    context:      Optional[PortfolioContext] = None


# ── Holdings / capital readers (existing infrastructure, defensive) ─────────────
def _held_symbols() -> Set[str]:
    """Current holdings from the existing holdings infrastructure.

    Reads ``notify.HOLDINGS`` (the canonical long-term holdings list). Import is
    guarded because ``notify`` pulls in ``credentials`` at module load, which may
    be absent in CI / fresh clones — in that case we simply treat the book as
    empty rather than crash the pipeline.
    """
    try:
        from notify import HOLDINGS
        return {str(s).upper().strip() for s in HOLDINGS}
    except Exception:
        return set()


def _deployed_capital() -> float:
    """Rupees currently deployed, from HOLDINGS_META ('allocated' per position)."""
    try:
        from notify import HOLDINGS_META
        return float(sum(float(v.get("allocated", 0) or 0)
                         for v in HOLDINGS_META.values()))
    except Exception:
        return 0.0


def _sector_of(profile) -> str:
    sec = getattr(profile, "sector", None)
    if sec and str(sec).strip() and str(sec) != "Unknown":
        return str(sec)
    return "Unknown"


def _candidate_from(profile, gate=None) -> "FilteredCandidate":
    """Build a FilteredCandidate carrying the evidence-gate label (read-only)."""
    sym = str(getattr(profile, "symbol", "")).upper().strip()
    score = int(getattr(profile, "multibagger_radar_score", 0) or 0)
    cand = FilteredCandidate(
        symbol=sym, profile=profile, conviction_score=score,
        sector=_sector_of(profile), market_cap_cr=getattr(profile, "market_cap_cr", None),
    )
    if gate is not None:
        cand.tier = gate.tier
        cand.tier_label = gate.base_label
        cand.tier_rank = gate.rank
        cand.ts = gate.ts
        cand.scale_band = gate.scale_band
        cand.scale_constrained = gate.scale_constrained
    return cand


# ── Core filter ────────────────────────────────────────────────────────────────
def filter_portfolio(
    profiles: Sequence[object],
    *,
    held_symbols: Optional[Set[str]] = None,
    capital: Optional[float] = None,
    max_positions: Optional[int] = None,
    sector_cap: Optional[int] = None,
    min_liquidity_cr: float = MIN_LIQUIDITY_CR,
    target_min: int = TARGET_MIN,
    target_max: int = TARGET_MAX,
) -> PortfolioFilterResult:
    """Reduce conviction-ranked profiles to a portfolio-sensible TOP 5–7.

    Args:
        profiles:      CompanyRadarProfile list from Stage 2 (any order — this
                       function re-ranks by conviction internally).
        held_symbols:  override current holdings (default: read from notify).
        capital:       total book capital (default: config.CAPITAL).
        max_positions: max concurrent positions (default: config.MAX_POSITIONS).
        sector_cap:    max names from one sector in the shortlist
                       (default: config.MAX_STOCKS_PER_SECTOR).
        min_liquidity_cr: market-cap floor for a research candidate.
        target_min/max:  desired shortlist size band.

    Returns:
        PortfolioFilterResult with shortlist / already_held / waitlist / context.

    The Conviction V2 score is never modified.
    """
    capital = float(capital if capital is not None else _CAPITAL)
    max_positions = int(max_positions if max_positions is not None else _MAX_POSITIONS)
    sector_cap = int(sector_cap if sector_cap is not None else _MAX_STOCKS_PER_SECTOR)
    held = {s.upper().strip() for s in (held_symbols
                                        if held_symbols is not None else _held_symbols())}

    # ── Evidence gate (pure; never mutates the conviction score) ──────────
    # Grade every profile: label tier from TS, scale awareness, completeness.
    from research.evidence_gate import evaluate_profile
    graded = [(p, evaluate_profile(p)) for p in profiles if p is not None]
    gate_of = {id(p): g for p, g in graded}

    # Data-incomplete names are pulled OUT of ranking entirely — they go to a
    # REVIEW bucket rather than competing as ranked peers (a candidate must be
    # complete enough to rank; incomplete → DATA INCOMPLETE / REVIEW).
    review: List[FilteredCandidate] = []
    rankable: List[object] = []
    for p, g in graded:
        if g.data_incomplete:
            c = _candidate_from(p, g)
            c.notes.append(g.note or "data incomplete — review before ranking")
            review.append(c)
        else:
            rankable.append(p)

    # Ranking: **evidence tier first**, then conviction (score desc), then lower
    # risk. `order_rank` encodes the minimum-evidence gate (TS 0–1 research, 2–3
    # watch, 4–5 high-potential) and demotes scale-constrained mega/large-caps
    # by one band. This stops a high-Conviction / TS-0 name topping the
    # multibagger shortlist — WITHOUT multiplying Conviction × TS or altering the
    # score. Stable + non-mutating (sorts a copy of the references).
    def _rank_key(p):
        g = gate_of.get(id(p))
        order = g.order_rank if g is not None else 1
        score = int(getattr(p, "multibagger_radar_score", 0) or 0)
        risk = int(getattr(p, "score_risk", 100) or 100)
        return (-order, -score, risk)

    ranked = sorted(rankable, key=_rank_key)

    # Sector exposure already in the book (steers diversification).
    held_sector_count: Dict[str, int] = {}
    for p in ranked:
        if str(getattr(p, "symbol", "")).upper().strip() in held:
            held_sector_count[_sector_of(p)] = held_sector_count.get(_sector_of(p), 0) + 1

    shortlist: List[FilteredCandidate] = []
    already_held: List[FilteredCandidate] = []
    waitlist: List[FilteredCandidate] = []
    shortlist_sector_count: Dict[str, int] = {}

    for p in ranked:
        sym = str(getattr(p, "symbol", "")).upper().strip()
        sector = _sector_of(p)
        mcap = getattr(p, "market_cap_cr", None)

        cand = _candidate_from(p, gate_of.get(id(p)))

        # 1. Existing exposure — you already own it; not a NEW research candidate.
        if sym in held:
            cand.notes.append("already held")
            already_held.append(cand)
            continue

        # 2. Liquidity floor (defensive; Stage 1 already filtered).
        if mcap is not None and mcap < min_liquidity_cr:
            cand.notes.append(
                "below liquidity floor (mcap ₹{:.0f} Cr < ₹{:.0f} Cr)".format(
                    mcap, min_liquidity_cr))
            waitlist.append(cand)
            continue

        # Stop admitting once the shortlist is full.
        if len(shortlist) >= target_max:
            cand.notes.append("beyond TOP {} (conviction rank)".format(target_max))
            waitlist.append(cand)
            continue

        # 3. Sector concentration — cap names per sector in the shortlist.
        in_short = shortlist_sector_count.get(sector, 0)
        if sector != "Unknown" and in_short >= sector_cap:
            cand.notes.append(
                "sector cap: already {} {} in shortlist".format(in_short, sector))
            waitlist.append(cand)
            continue

        # 4. Existing-exposure nudge (informational — does not block).
        already_in_sector = held_sector_count.get(sector, 0)
        if already_in_sector:
            cand.notes.append(
                "you already hold {} in {}".format(already_in_sector, sector))

        shortlist.append(cand)
        shortlist_sector_count[sector] = in_short + 1

    # If sector caps starved the shortlist below target_min, back-fill from the
    # waitlist entries that were *only* held back by the sector cap — but never
    # below-liquidity or already-held names. This keeps the shortlist at >= 5
    # when raw candidate supply allows, while still preferring diversification.
    if len(shortlist) < target_min:
        for cand in list(waitlist):
            if len(shortlist) >= target_min:
                break
            if any(n.startswith("sector cap") for n in cand.notes):
                cand.notes.append("back-filled to reach TOP {}".format(target_min))
                waitlist.remove(cand)
                shortlist.append(cand)

    # Portfolio context.
    deployed = _deployed_capital()
    free_slots = max(0, max_positions - len(held))
    ctx = PortfolioContext(
        capital=capital,
        max_positions=max_positions,
        held_symbols=sorted(held),
        held_count=len(held),
        free_slots=free_slots,
        deployed_capital=deployed,
        cash_available=max(0.0, capital - deployed),
        portfolio_full=free_slots <= 0,
        sector_cap=sector_cap,
    )

    # Annotate each shortlisted name with its evidence tier + a position-fit note.
    for cand in shortlist:
        tier_note = "{}: TS {} — {}".format(cand.tier_label, cand.ts, cand.tier)
        if cand.scale_constrained:
            tier_note += " · scale-constrained ({})".format(cand.scale_band)
        cand.notes.insert(0, tier_note)
        if ctx.portfolio_full:
            cand.notes.append("portfolio full ({}/{} slots) — research/watchlist only"
                              .format(ctx.held_count, max_positions))
        else:
            cand.notes.append("{} free slot(s), ₹{:,.0f} cash available"
                              .format(ctx.free_slots, ctx.cash_available))

    return PortfolioFilterResult(
        shortlist=shortlist,
        already_held=already_held,
        waitlist=waitlist,
        review=review,
        context=ctx,
    )
