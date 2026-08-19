"""discovery_funnel.py — Stage 1 of the Multibagger Two-Stage Architecture.

Fully automated. No human judgment. Surfaces companies that deserve a closer
human look — outputs a RESEARCH QUEUE, not a buy list.

Pipeline (per MULTIBAGGER_TWO_STAGE_ARCHITECTURE.md):

    FULL UNIVERSE (universe.get_universe() — Gate 1 already applied:
                   EQ series, listing age >=12m, liquidity)
        |
        v  Gate 2  — size (market cap Rs 200Cr – Rs 75,000Cr)
        v  Gate 3  — >=1 financial signal fired
        v  Gate 4  — cyclical filter (CYCLICAL + no rev/earn signal -> drop)
        v  Gate 5  — valuation sanity (PE < 200)
        v  Gate 6  — red-flag exclusion (pledging, fast debt, promoter selling)
        |
        v  discovery_score -> rank
        |
    RESEARCH QUEUE (30–100 companies) -> feeds Stage 2 (Conviction V2)

Data layer: screener_in.py (primary fundamentals). yfinance is price/pre-filter
only — its fundamentals are unreliable for Indian mid-caps.

Fundamentals come from screener_in.get_multibagger_score(), which already
computes the 8 signals + red flags. This module orchestrates the gates and
ranking on top of that.

Usage:
    from discovery_funnel import run_discovery, load_queue
    queue = run_discovery(limit=50)          # scan (respects 6h screener cache)
    queue = load_queue()                      # read last persisted queue instantly

CLI:
    python3 discovery_funnel.py --limit 30    # quick test on 30 stocks
    python3 discovery_funnel.py --full        # full universe (~28 min first run)
"""

from __future__ import annotations

import json
import logging
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, asdict, field
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

logger = logging.getLogger(__name__)

_QUEUE_FILE = Path(__file__).parent / "discovery_queue.json"

# ── Gate 2: size bounds (Rs crore) ────────────────────────────────────────────
MIN_MARKET_CAP_CR = 200        # below: data coverage + liquidity risk
MAX_MARKET_CAP_CR = 75_000     # above: re-rating room compressed

# ── Gate 5: valuation ceiling ─────────────────────────────────────────────────
MAX_PE = 200

# ── Gate 6: red-flag thresholds ───────────────────────────────────────────────
MAX_PLEDGING_PCT       = 25.0
MAX_PROMOTER_DROP_4Q   = -6.0   # only egregious promoter EXIT excludes; moderate
                                # dilution (QIP/OFS funding capex) is common in
                                # structural-growth names and must NOT auto-reject

# ── financial signal labels (Gate 3) ──────────────────────────────────────────
GROWTH_SIGNALS = {"REVENUE_ACCELERATION", "EARNINGS_ACCELERATION"}

# ── cyclical classification (Gate 4) ──────────────────────────────────────────
# Sectors whose earnings are primarily commodity-cycle driven.
_CYCLICAL_SECTORS = {
    "Metals", "Oil-Gas", "Chemicals", "Infra-Cement", "Textiles", "Textile",
    "Power-Renewables",
}


def _business_type(symbol: str, sector: str) -> str:
    """Return CYCLICAL | STRUCTURAL | MIXED | UNKNOWN.

    Manual override table (walkforward_validation.BUSINESS_TYPE) wins;
    otherwise fall back to sector-based cyclical detection.
    """
    try:
        from walkforward_validation import BUSINESS_TYPE
        if symbol in BUSINESS_TYPE:
            return BUSINESS_TYPE[symbol]
    except Exception:
        pass
    if sector in _CYCLICAL_SECTORS:
        return "CYCLICAL"
    return "UNKNOWN"


_SECTOR_LOOKUP: Optional[Dict[str, str]] = None


def _sector_for(symbol: str) -> str:
    """Reverse-lookup a symbol's sector from SECTOR_MAP. 'Unknown' if absent."""
    global _SECTOR_LOOKUP
    if _SECTOR_LOOKUP is None:
        _SECTOR_LOOKUP = {}
        try:
            from config import SECTOR_MAP
            for sec, syms in SECTOR_MAP.items():
                for s in syms:
                    _SECTOR_LOOKUP[s] = sec
        except Exception:
            _SECTOR_LOOKUP = {}
    return _SECTOR_LOOKUP.get(symbol, "Unknown")


def _fmt(v, na="—") -> str:
    return f"{v:.1f}" if isinstance(v, (int, float)) else na


def _yf_market_cap_cr(symbol: str) -> Optional[float]:
    """Fallback market cap (Rs crore) from yfinance when screener HTML is blank.

    Per architecture: yfinance is the price/market-cap fallback layer.
    """
    try:
        import yfinance as yf
        for suffix in (".NS", ".BO"):
            try:
                fi = yf.Ticker(symbol + suffix).fast_info
                mc = fi.get("market_cap") if hasattr(fi, "get") else getattr(fi, "market_cap", None)
                if mc:
                    return round(mc / 1e7, 0)   # rupees -> crore
            except Exception:
                continue
    except Exception:
        pass
    return None


# ── result model ──────────────────────────────────────────────────────────────
@dataclass
class DiscoveryCandidate:
    symbol:            str
    sector:            str
    business_type:     str
    market_cap_cr:     Optional[float]
    discovery_score:   float
    signals:           List[str]           # which financial signals fired
    multibagger_score: int                 # screener_in 0-100 (informational)
    roce:              Optional[float] = None
    roe:               Optional[float] = None
    sales_growth_5y:   Optional[float] = None
    pat_growth_5y:     Optional[float] = None
    opm_pct:           Optional[float] = None
    debt_signal:       Optional[str]   = None
    promoter_pct:      Optional[float] = None
    promoter_change_4q: Optional[float] = None
    pledging_pct:      Optional[float] = None
    pe:                Optional[float] = None
    flags:             List[str] = field(default_factory=list)
    source:            str = "deep"          # "deep" (per-company) | "snapshot"
    qtr_sales_var:     Optional[float] = None
    qtr_profit_var:    Optional[float] = None
    # ── multi-path discovery provenance ──
    discovered_by:     List[str] = field(default_factory=list)   # archetype paths that surfaced it
    path_scores:       Dict[str, float] = field(default_factory=dict)  # per-path 0-100 score
    priority_score:    float = 0.0          # union ordering (best path + multi-path lift)


# ── Gate 3: signal detection ──────────────────────────────────────────────────
def _fired_signals(f: dict) -> List[str]:
    """Determine which Gate-3 financial signals fired from screener_in data."""
    fired = []
    sg5, sgy = f.get("sales_growth_5y"), f.get("sales_growth_yoy")
    pg5, pgy = f.get("pat_growth_5y"),   f.get("pat_growth_yoy")

    if (sg5 is not None and sg5 >= 15) or (sgy is not None and sgy >= 15):
        fired.append("REVENUE_ACCELERATION")
    if (pg5 is not None and pg5 >= 20) or (pgy is not None and pgy >= 20):
        fired.append("EARNINGS_ACCELERATION")

    opm5 = [x for x in (f.get("opm_5y") or []) if x is not None]
    if len(opm5) >= 2 and (opm5[-1] - opm5[0]) >= 2:
        fired.append("MARGIN_EXPANSION")

    sales5 = [x for x in (f.get("sales_5y") or []) if x is not None]
    pat5   = [x for x in (f.get("pat_5y") or []) if x is not None]
    if len(sales5) >= 2 and len(pat5) >= 2 and sales5[0] and pat5[0]:
        sg = sales5[-1] / sales5[0] - 1
        pg = pat5[-1] / pat5[0] - 1
        if pg > sg > 0:
            fired.append("OPERATING_LEVERAGE")

    if f.get("debt_signal") in ("REDUCING", "REDUCING_FAST"):
        fired.append("DEBT_REDUCTION")

    pc = f.get("promoter_change_4q")
    if pc is not None and pc > 0:
        fired.append("PROMOTER_ACCUMULATION")

    roce = f.get("roce")
    if roce is not None and roce >= 20:
        fired.append("HIGH_RETURNS")

    if (f.get("positive_fcf_streak_yrs") or 0) >= 3:
        fired.append("CASH_GENERATIVE")

    return fired


def _discovery_score(f: dict, fired: List[str], market_cap_cr: Optional[float]) -> float:
    """Cheap triage score (0-100) for ranking the research queue only.

    NOT conviction. Only orders research priority.

        rev_signal   x 0.35   growth magnitude + acceleration
        earn_signal  x 0.30   earnings momentum / turnaround
        size         x 0.20   smaller mcap = more room
        valuation    x 0.15   cheaper (lower PE) = higher
    """
    sg = f.get("sales_growth_5y")
    rev_pts = max(0.0, min(100.0, (sg / 30.0) * 100)) if sg is not None else 0.0
    if "REVENUE_ACCELERATION" in fired:
        rev_pts = min(100.0, rev_pts + 20)

    pg = f.get("pat_growth_5y")
    earn_pts = max(0.0, min(100.0, (pg / 35.0) * 100)) if pg is not None else 0.0
    if "EARNINGS_ACCELERATION" in fired:
        earn_pts = min(100.0, earn_pts + 20)

    size_pts = 0.0
    if market_cap_cr is not None and market_cap_cr > 0:
        if market_cap_cr <= MIN_MARKET_CAP_CR:
            size_pts = 100.0
        elif market_cap_cr >= MAX_MARKET_CAP_CR:
            size_pts = 0.0
        else:
            frac = (market_cap_cr - MIN_MARKET_CAP_CR) / (MAX_MARKET_CAP_CR - MIN_MARKET_CAP_CR)
            size_pts = (1 - frac) * 100

    pe = f.get("pe")
    val_pts = 50.0
    if pe is not None and pe > 0:
        if pe <= 15:
            val_pts = 100.0
        elif pe >= 80:
            val_pts = 0.0
        else:
            val_pts = (1 - (pe - 15) / (80 - 15)) * 100

    score = rev_pts * 0.35 + earn_pts * 0.30 + size_pts * 0.20 + val_pts * 0.15
    return round(score, 1)


# ── snapshot fast-path (bulk screen data, full universe, no scraping) ──────────
# Uses screener_bulk.load_snapshot() fields: market_cap_cr, pe, roce,
# qtr_sales_var, qtr_profit_var. Shallower than the deep per-company path
# (no 5y CAGR / promoter / debt-trend), but COMPLETE and UNBIASED across the
# whole universe. Gate 6 red-flags cannot be evaluated here (no promoter/debt/
# pledging in the screen) — those are checked later when the shortlist is
# deep-enriched. Quarterly YoY growth is used as the Gate-3 signal proxy.
def _snapshot_signals(row: dict) -> List[str]:
    fired: List[str] = []
    qsv = row.get("qtr_sales_var")
    qpv = row.get("qtr_profit_var")
    roce = row.get("roce")
    if qsv is not None and qsv >= 15:
        fired.append("REVENUE_ACCELERATION")
    if qpv is not None and qpv >= 20:
        fired.append("EARNINGS_ACCELERATION")
    if roce is not None and roce >= 20:
        fired.append("HIGH_RETURNS")
    return fired


def _discovery_score_snapshot(row: dict, fired: List[str]) -> float:
    """Triage score from snapshot fields only (0-100). Ordering, not conviction.

        rev (qtr sales var)  x 0.30
        earn (qtr profit var) x 0.25
        size (smaller = more room) x 0.20
        valuation (cheaper PE) x 0.15
        quality (ROCE)        x 0.10
    """
    def _clamp(v):
        return max(0.0, min(100.0, v))

    qsv = row.get("qtr_sales_var")
    rev_pts = _clamp((qsv / 40.0) * 100) if qsv is not None else 0.0
    if "REVENUE_ACCELERATION" in fired:
        rev_pts = min(100.0, rev_pts + 15)

    qpv = row.get("qtr_profit_var")
    earn_pts = _clamp((qpv / 50.0) * 100) if qpv is not None else 0.0
    if "EARNINGS_ACCELERATION" in fired:
        earn_pts = min(100.0, earn_pts + 15)

    mcap = row.get("market_cap_cr")
    size_pts = 0.0
    if mcap is not None and mcap > 0:
        if mcap <= MIN_MARKET_CAP_CR:
            size_pts = 100.0
        elif mcap >= MAX_MARKET_CAP_CR:
            size_pts = 0.0
        else:
            frac = (mcap - MIN_MARKET_CAP_CR) / (MAX_MARKET_CAP_CR - MIN_MARKET_CAP_CR)
            size_pts = (1 - frac) * 100

    pe = row.get("pe")
    val_pts = 50.0
    if pe is not None and pe > 0:
        if pe <= 15:
            val_pts = 100.0
        elif pe >= 80:
            val_pts = 0.0
        else:
            val_pts = (1 - (pe - 15) / (80 - 15)) * 100

    roce = row.get("roce")
    roce_pts = _clamp((roce / 30.0) * 100) if roce is not None else 0.0

    score = (rev_pts * 0.30 + earn_pts * 0.25 + size_pts * 0.20 +
             val_pts * 0.15 + roce_pts * 0.10)
    return round(score, 1)


def _evaluate_from_snapshot(symbol: str, row: dict) -> Optional[DiscoveryCandidate]:
    """Apply Gates 2-5 using bulk snapshot fields only. Gate 6 deferred."""
    sector = _sector_for(symbol)
    btype = _business_type(symbol, sector)

    # Gate 2: size
    mcap = row.get("market_cap_cr")
    if mcap is None or mcap < MIN_MARKET_CAP_CR or mcap > MAX_MARKET_CAP_CR:
        return None

    # Gate 3: >=1 financial signal (quarterly-growth proxy)
    fired = _snapshot_signals(row)
    if not fired:
        return None

    # Gate 4: cyclical filter (CYCLICAL + no growth signal -> drop)
    if btype == "CYCLICAL" and not (GROWTH_SIGNALS & set(fired)):
        return None

    # Gate 5: valuation sanity (negative PE = loss-making -> drop; PE > MAX -> drop)
    pe = row.get("pe")
    if pe is not None and (pe <= 0 or pe > MAX_PE):
        return None

    # Gate 6 (red flags) not evaluable from snapshot — deferred to deep-enrich.
    score = _discovery_score_snapshot(row, fired)
    return DiscoveryCandidate(
        symbol=symbol,
        sector=sector,
        business_type=btype,
        market_cap_cr=mcap,
        discovery_score=score,
        signals=fired,
        multibagger_score=0,
        roce=row.get("roce"),
        pe=pe,
        qtr_sales_var=row.get("qtr_sales_var"),
        qtr_profit_var=row.get("qtr_profit_var"),
        source="snapshot",
    )


# ── Multi-path candidate discovery (archetypes) ────────────────────────────────
# WHY: the single cheap-score triage (size + low-PE biased) systematically ranked
# high-growth structural mid-caps BELOW the deep-enrich cutoff, so Stage 2 never
# saw them (NETWEB/MTARTECH/SYRMA-type names). Multi-path discovery runs several
# complementary archetype scorers over the SAME gated universe and takes the UNION
# (deduped, with provenance), so a company can be surfaced by ANY path. This is a
# broader-but-manageable candidate POOL — NOT the final ranking (Conviction V2 +
# the evidence gate still decide the shortlist downstream).

PATH_VALUE = "VALUE"              # cheap / re-rating
PATH_GROWTH = "GROWTH"            # earnings inflection / acceleration
PATH_STRUCTURAL = "STRUCTURAL"    # structural transformation (theme + quality growth)
PATH_THEMATIC = "THEMATIC"        # thematic / capacity expansion
PATH_TURNAROUND = "TURNAROUND"    # profit inflection off a weak base
DISCOVERY_PATHS = (PATH_VALUE, PATH_GROWTH, PATH_STRUCTURAL, PATH_THEMATIC,
                   PATH_TURNAROUND)

# Sectors with genuine multi-year structural / capacity tailwinds (config
# taxonomy). Used by the STRUCTURAL and THEMATIC paths so premium (high-PE)
# growth names are not filtered out the way the single cheap score did.
STRUCTURAL_THEME_SECTORS = {
    "Defence", "Semiconductor", "EV", "Railways", "Capital-Goods", "IT",
    "New-Age", "Diagnostics", "Biotech", "Telecom-Infra", "Cables-Wires",
    "Aviation", "Exchange-Fintech", "Consumer-Durables", "Auto-Ancillary",
    "Pharma",
}


def _clamp100(v: float) -> float:
    return max(0.0, min(100.0, v))


def _size_pts_for(mcap: Optional[float]) -> float:
    """Smaller cap = more re-rating room (within the size gate)."""
    if mcap is None or mcap <= 0:
        return 0.0
    if mcap <= MIN_MARKET_CAP_CR:
        return 100.0
    if mcap >= MAX_MARKET_CAP_CR:
        return 0.0
    return (1 - (mcap - MIN_MARKET_CAP_CR) / (MAX_MARKET_CAP_CR - MIN_MARKET_CAP_CR)) * 100


def _cheap_pts_for(pe: Optional[float]) -> float:
    """Lower PE = cheaper. Neutral (50) when PE is unknown."""
    if pe is None or pe <= 0:
        return 50.0
    if pe <= 15:
        return 100.0
    if pe >= 80:
        return 0.0
    return (1 - (pe - 15) / (80 - 15)) * 100


def path_scores_for(row: dict, sector: str) -> Dict[str, float]:
    """Return {path: 0-100 score} for every archetype the row QUALIFIES for.

    Uses snapshot fields only (qtr growth, ROCE, PE, market cap, quarterly
    profit/sales). Guards keep each path meaningful; the score orders names
    WITHIN a path. GROWTH / STRUCTURAL / THEMATIC / TURNAROUND are deliberately
    PE- and size-tolerant (within the size gate), which is what lets premium
    structural mid-caps survive discovery. VALUE preserves the legacy cheap
    archetype so nothing that used to be found is lost.
    """
    qsv = row.get("qtr_sales_var")
    qpv = row.get("qtr_profit_var")
    roce = row.get("roce")
    pe = row.get("pe")
    mcap = row.get("market_cap_cr")
    np_qtr = row.get("np_qtr")
    sales_qtr = row.get("sales_qtr")

    rev = _clamp100((qsv / 40.0) * 100) if qsv is not None else 0.0
    earn = _clamp100((qpv / 50.0) * 100) if qpv is not None else 0.0
    quality = _clamp100((roce / 30.0) * 100) if roce is not None else 0.0
    size = _size_pts_for(mcap)
    cheap = _cheap_pts_for(pe)
    thematic = sector in STRUCTURAL_THEME_SECTORS
    theme_bonus = 100.0 if thematic else 0.0

    # A loss-making quarter (np<0) disqualifies the growth/turnaround archetypes;
    # unknown np is treated as neutral (not disqualifying).
    profitable = (np_qtr is None) or (np_qtr > 0)
    has_growth = (qsv is not None and qsv >= 10) or (qpv is not None and qpv >= 10)

    scores: Dict[str, float] = {}

    # VALUE / RE-RATING — cheap + quality, not shrinking (legacy archetype).
    if pe is not None and 0 < pe <= 40 and (roce is None or roce >= 12) \
            and not (qsv is not None and qsv < -5):
        scores[PATH_VALUE] = round(cheap * 0.45 + quality * 0.30 + rev * 0.15
                                   + size * 0.10, 1)

    # EARNINGS INFLECTION / GROWTH — strong acceleration; PE- and size-tolerant.
    if profitable and ((qpv is not None and qpv >= 20) or (qsv is not None and qsv >= 20)):
        scores[PATH_GROWTH] = round(earn * 0.45 + rev * 0.35 + quality * 0.20, 1)

    # STRUCTURAL TRANSFORMATION — quality growth in a structural theme; PE-tolerant.
    if has_growth and (thematic or (roce is not None and roce >= 20)):
        scores[PATH_STRUCTURAL] = round(quality * 0.30 + rev * 0.25 + earn * 0.20
                                        + theme_bonus * 0.25, 1)

    # THEMATIC / CAPACITY EXPANSION — thematic sector + revenue (capacity->sales).
    if thematic and (qsv is not None and qsv >= 10):
        scores[PATH_THEMATIC] = round(theme_bonus * 0.40 + rev * 0.35 + earn * 0.25, 1)

    # TURNAROUND — strong profit inflection, now profitable (base-effect guarded).
    if profitable and np_qtr is not None and np_qtr > 0 \
            and (sales_qtr is None or sales_qtr >= 20) \
            and (qpv is not None and qpv >= 50):
        scores[PATH_TURNAROUND] = round(earn * 0.55 + quality * 0.25 + rev * 0.20, 1)

    return scores


def _snapshot_reject_reason(symbol: str, row: dict) -> Optional[str]:
    """Return the Gate 2-5 rejection reason for telemetry, or None if it passes."""
    sector = _sector_for(symbol)
    btype = _business_type(symbol, sector)
    mcap = row.get("market_cap_cr")
    if mcap is None or mcap < MIN_MARKET_CAP_CR or mcap > MAX_MARKET_CAP_CR:
        return "size"
    fired = _snapshot_signals(row)
    if not fired:
        return "no_signal"
    if btype == "CYCLICAL" and not (GROWTH_SIGNALS & set(fired)):
        return "cyclical"
    pe = row.get("pe")
    if pe is not None and (pe <= 0 or pe > MAX_PE):
        return "valuation"
    return None


@dataclass
class MultiPathTelemetry:
    """Explainable funnel counters for the multi-path discovery run."""
    universe_size:      int
    in_snapshot:        int
    gated_pass:         int
    gate_losses:        Dict[str, int]        # size / no_signal / cyclical / valuation / no_path
    per_path_qualified: Dict[str, int]        # path -> #candidates that qualified
    per_path_selected:  Dict[str, int]        # path -> #selected (top-K)
    overlap_histogram:  Dict[str, int]        # "#paths" -> #names in the union
    union_size:         int
    elapsed_sec:        float


def run_discovery_multipath(
    universe: Optional[List[str]] = None,
    per_path_top_n: int = 80,
    max_total: int = 250,
    persist: bool = True,
) -> "tuple":
    """Full-universe multi-path Discovery Funnel (union of archetype paths).

    Applies Gates 2-5 from the bulk snapshot, scores each survivor on every
    archetype path, takes the TOP-``per_path_top_n`` per path, and returns the
    de-duplicated UNION (capped at ``max_total``) with per-name provenance
    (``discovered_by``) and per-path scores. Persists to discovery_queue.json in
    the same shape the pipeline already reads (so Stage 2 picks it up unchanged),
    plus a ``multipath`` telemetry block.

    Returns:
        (candidates, MultiPathTelemetry)
    """
    try:
        from screener_bulk import load_snapshot
        snap = load_snapshot()
    except Exception as exc:
        logger.error("discovery(multipath): snapshot load failed: %s", exc)
        return [], None
    if not snap:
        logger.error("discovery(multipath): snapshot empty — run screener_bulk.py first")
        return [], None

    if universe is None:
        try:
            import universe as _u
            universe = _u.get_universe()
        except Exception as exc:
            logger.error("discovery(multipath): universe load failed: %s", exc)
            return [], None

    t0 = time.time()
    gate_losses: Dict[str, int] = {k: 0 for k in
                                   ("size", "no_signal", "cyclical", "valuation", "no_path")}
    in_snapshot = 0
    candidates: List[DiscoveryCandidate] = []

    for sym in universe:
        row = snap.get(sym) or snap.get(sym.upper())
        if not row:
            continue
        in_snapshot += 1
        reason = _snapshot_reject_reason(sym, row)
        if reason:
            gate_losses[reason] += 1
            continue
        cand = _evaluate_from_snapshot(sym, row)
        if cand is None:
            continue
        cand.path_scores = path_scores_for(row, cand.sector)
        if not cand.path_scores:
            gate_losses["no_path"] += 1
            continue
        candidates.append(cand)

    gated_pass = len(candidates)

    # Per-path top-K selection (each path ranks by its OWN score — no single
    # cheap-score ranking is allowed to dominate).
    per_path_qualified: Dict[str, int] = {}
    per_path_selected: Dict[str, int] = {}
    for path in DISCOVERY_PATHS:
        ranked = sorted((c for c in candidates if path in c.path_scores),
                        key=lambda c: c.path_scores[path], reverse=True)
        per_path_qualified[path] = len(ranked)
        chosen = ranked[:per_path_top_n]
        for c in chosen:
            if path not in c.discovered_by:
                c.discovered_by.append(path)
        per_path_selected[path] = len(chosen)

    # UNION = every candidate surfaced by at least one path.
    union = [c for c in candidates if c.discovered_by]

    # Priority = strongest archetype fit + a small multi-path lift (a name found
    # by several archetypes is more robust). Ordering only — not a conviction.
    for c in union:
        best = max(c.path_scores[p] for p in c.discovered_by)
        c.priority_score = round(best + 4.0 * (len(c.discovered_by) - 1), 1)
        c.discovery_score = c.priority_score   # keep downstream sorts consistent
    union.sort(key=lambda c: c.priority_score, reverse=True)
    if len(union) > max_total:
        union = union[:max_total]

    overlap: Dict[str, int] = {}
    for c in union:
        k = str(len(c.discovered_by))
        overlap[k] = overlap.get(k, 0) + 1

    elapsed = time.time() - t0
    tele = MultiPathTelemetry(
        universe_size=len(universe),
        in_snapshot=in_snapshot,
        gated_pass=gated_pass,
        gate_losses=gate_losses,
        per_path_qualified=per_path_qualified,
        per_path_selected=per_path_selected,
        overlap_histogram=overlap,
        union_size=len(union),
        elapsed_sec=round(elapsed, 1),
    )
    logger.info("discovery(multipath): %d gated-pass, union=%d in %.1fs | %s",
                gated_pass, len(union), elapsed, per_path_selected)

    if persist:
        _save_queue(union, len(universe), elapsed,
                    extra={"mode": "multipath", "multipath": asdict(tele)})
    return union, tele


def run_discovery_snapshot(
    universe: Optional[List[str]] = None,
    persist: bool = True,
) -> List[DiscoveryCandidate]:
    """Full-universe Discovery Funnel using the bulk screen snapshot (no scraping).

    Requires data/imports/screener_universe.json (built by screener_bulk.py).
    Evaluates every universe symbol present in the snapshot instantly.
    """
    try:
        from screener_bulk import load_snapshot
        snap = load_snapshot()
    except Exception as exc:
        logger.error("discovery: snapshot load failed: %s", exc)
        return []
    if not snap:
        logger.error("discovery: snapshot empty — run screener_bulk.py first")
        return []

    if universe is None:
        try:
            import universe as _u
            universe = _u.get_universe()
        except Exception as exc:
            logger.error("discovery: universe load failed: %s", exc)
            return []

    logger.info("discovery(snapshot): evaluating %d universe symbols against "
                "%d-company snapshot", len(universe), len(snap))
    t0 = time.time()
    candidates: List[DiscoveryCandidate] = []
    matched = 0
    for sym in universe:
        row = snap.get(sym) or snap.get(sym.upper())
        if not row:
            continue
        matched += 1
        cand = _evaluate_from_snapshot(sym, row)
        if cand is not None:
            candidates.append(cand)

    candidates.sort(key=lambda c: c.discovery_score, reverse=True)
    elapsed = time.time() - t0
    logger.info("discovery(snapshot): %d/%d symbols in snapshot, %d passed gates "
                "in %.1fs", matched, len(universe), len(candidates), elapsed)

    if persist:
        _save_queue(candidates, len(universe), elapsed)
    return candidates


def enrich_shortlist(top_n: int = 150, max_workers: int = 4,
                     persist: bool = True) -> List[DiscoveryCandidate]:
    """Deep-enrich the top-N of the snapshot queue with per-company fundamentals.

    Replaces the noisy quarterly-growth signal with real 5y CAGR, and applies
    Gate 6 (red flags: pledging / fast-rising debt / promoter exit) which the
    snapshot path cannot evaluate. Requires an authenticated screener session
    (cookie) so the fetches don't get rate-limited. Re-ranks by the deep
    discovery_score and overwrites discovery_queue.json.
    """
    q = load_queue()
    cands = q.get("candidates", [])
    if not cands:
        logger.error("enrich: no snapshot queue — run --snapshot first")
        return []
    syms = [c["symbol"] for c in cands[:top_n]]
    logger.info("enrich: deep-fetching %d shortlist symbols (workers=%d)…",
                len(syms), max_workers)
    t0 = time.time()
    enriched: List[DiscoveryCandidate] = []
    done = 0
    with ThreadPoolExecutor(max_workers=max_workers) as ex:
        futures = {ex.submit(_evaluate, s): s for s in syms}
        for fut in as_completed(futures):
            done += 1
            try:
                cand = fut.result()
            except Exception:
                cand = None
            if cand is not None:
                enriched.append(cand)
            if done % 25 == 0:
                logger.info("enrich: %d/%d deep-fetched, %d passed full gates",
                            done, len(syms), len(enriched))

    enriched.sort(key=lambda c: c.discovery_score, reverse=True)
    elapsed = time.time() - t0
    logger.info("enrich: %d/%d passed full gates (incl Gate 6) in %.0fs",
                len(enriched), len(syms), elapsed)
    if persist:
        _save_queue(enriched, len(syms), elapsed)
    return enriched


def _evaluate(symbol: str) -> Optional[DiscoveryCandidate]:
    """Run all gates on one symbol. Returns a candidate or None (rejected)."""
    try:
        from screener_in import get_multibagger_score
        result = get_multibagger_score(symbol)
    except Exception as exc:
        logger.debug("discovery: score error %s: %s", symbol, exc)
        return None

    f = result.get("fundamentals", {})
    if f.get("error"):
        return None

    sector = _sector_for(symbol)
    btype  = _business_type(symbol, sector)

    # Gate 2: size
    mcap = f.get("market_cap_cr")
    if mcap is None:
        mcap = _yf_market_cap_cr(symbol)   # yfinance price/mcap fallback
    if mcap is None or mcap < MIN_MARKET_CAP_CR or mcap > MAX_MARKET_CAP_CR:
        return None

    # Gate 3: >=1 financial signal
    fired = _fired_signals(f)
    if not fired:
        return None

    # Gate 4: cyclical filter
    if btype == "CYCLICAL" and not (GROWTH_SIGNALS & set(fired)):
        return None

    # Gate 5: valuation sanity
    pe = f.get("pe")
    if pe is not None and pe > MAX_PE:
        return None

    # Gate 6: red-flag exclusion
    pledging = f.get("pledging_pct")
    if pledging is not None and pledging > MAX_PLEDGING_PCT:
        return None
    if f.get("debt_signal") == "INCREASING_FAST" and not (GROWTH_SIGNALS & set(fired)):
        return None
    pc = f.get("promoter_change_4q")
    if pc is not None and pc < MAX_PROMOTER_DROP_4Q:
        return None

    # passed -> build candidate
    score = _discovery_score(f, fired, mcap)
    return DiscoveryCandidate(
        symbol=symbol,
        sector=sector,
        business_type=btype,
        market_cap_cr=mcap,
        discovery_score=score,
        signals=fired,
        multibagger_score=result.get("score", 0),
        roce=f.get("roce"),
        roe=f.get("roe"),
        sales_growth_5y=f.get("sales_growth_5y"),
        pat_growth_5y=f.get("pat_growth_5y"),
        opm_pct=f.get("opm_pct"),
        debt_signal=f.get("debt_signal"),
        promoter_pct=f.get("promoter_pct"),
        promoter_change_4q=pc,
        pledging_pct=pledging,
        pe=pe,
        flags=result.get("flags", []),
    )


# ── public API ────────────────────────────────────────────────────────────────
def run_discovery(
    universe: Optional[List[str]] = None,
    limit: Optional[int] = None,
    max_workers: int = 3,
    persist: bool = True,
) -> List[DiscoveryCandidate]:
    """Run the Discovery Funnel over *universe*.

    Args:
        universe:    list of NSE symbols. Defaults to universe.get_universe()
                     (Gate 1 already applied: EQ, listing age, liquidity).
        limit:       cap the number of symbols scanned (for quick tests).
        max_workers: parallel screener_in fetches (keep low — polite scraping).
        persist:     write the ranked queue to discovery_queue.json.

    Returns:
        List[DiscoveryCandidate] ranked by discovery_score descending.
    """
    if universe is None:
        try:
            import universe as _u
            universe = _u.get_universe()
        except Exception as exc:
            logger.error("discovery: universe load failed: %s", exc)
            return []

    if limit:
        universe = universe[:limit]

    logger.info("discovery: scanning %d symbols (workers=%d)", len(universe), max_workers)
    t0 = time.time()

    candidates: List[DiscoveryCandidate] = []
    scanned = passed = 0

    with ThreadPoolExecutor(max_workers=max_workers) as ex:
        futures = {ex.submit(_evaluate, s): s for s in universe}
        for fut in as_completed(futures):
            scanned += 1
            try:
                cand = fut.result()
            except Exception:
                cand = None
            if cand is not None:
                candidates.append(cand)
                passed += 1
            if scanned % 50 == 0:
                logger.info("discovery: %d/%d scanned, %d passed",
                            scanned, len(universe), passed)

    candidates.sort(key=lambda c: c.discovery_score, reverse=True)

    elapsed = time.time() - t0
    logger.info("discovery: done — %d/%d passed all gates in %.0fs",
                len(candidates), len(universe), elapsed)

    if persist:
        _save_queue(candidates, len(universe), elapsed)

    return candidates


def _save_queue(candidates: List[DiscoveryCandidate], universe_size: int,
                elapsed: float, extra: Optional[dict] = None) -> None:
    try:
        payload = {
            "built_at":      datetime.now().isoformat(),
            "universe_size": universe_size,
            "passed":        len(candidates),
            "elapsed_sec":   round(elapsed, 1),
            "candidates":    [asdict(c) for c in candidates],
        }
        if extra:
            payload.update(extra)
        _QUEUE_FILE.write_text(json.dumps(payload, indent=2, default=str))
        logger.info("discovery: persisted %d candidates -> %s",
                    len(candidates), _QUEUE_FILE.name)
    except Exception as exc:
        logger.warning("discovery: persist failed: %s", exc)


def load_queue() -> dict:
    """Read the last persisted research queue instantly (no scraping).

    Returns:
        {built_at, universe_size, passed, elapsed_sec, candidates: [dict, ...]}
        or {} if no queue has been built yet.
    """
    try:
        if _QUEUE_FILE.exists():
            return json.loads(_QUEUE_FILE.read_text())
    except Exception:
        pass
    return {}


def get_research_queue_symbols(top_n: int = 100) -> List[str]:
    """Return just the ranked symbols from the last persisted queue.

    Intended to feed Stage 2:
        from services.multibagger_service import get_radar_candidates
        universe = get_research_queue_symbols(top_n=100)
        profiles = get_radar_candidates(universe=universe)
    """
    q = load_queue()
    syms = [c["symbol"] for c in q.get("candidates", [])]
    return syms[:top_n]


# ── CLI ───────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    import argparse
    logging.basicConfig(level=logging.INFO, format="%(message)s")

    ap = argparse.ArgumentParser(description="Multibagger Discovery Funnel (Stage 1)")
    ap.add_argument("--limit", type=int, default=None,
                    help="cap symbols scanned (quick test)")
    ap.add_argument("--full", action="store_true",
                    help="scan full universe (~28 min first run)")
    ap.add_argument("--snapshot", action="store_true",
                    help="full-universe fast path via bulk screen snapshot (no scraping)")
    ap.add_argument("--multipath", action="store_true",
                    help="full-universe MULTI-PATH discovery (value/growth/structural/"
                         "thematic/turnaround union with provenance)")
    ap.add_argument("--per-path", type=int, default=80,
                    help="top-N candidates per discovery path (multipath)")
    ap.add_argument("--enrich", type=int, default=None, metavar="N",
                    help="deep-enrich top-N of the snapshot queue (real 5y CAGR + Gate 6)")
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--show", type=int, default=30, help="rows to print")
    args = ap.parse_args()

    _tele = None
    if args.enrich:
        cands = enrich_shortlist(top_n=args.enrich, max_workers=args.workers)
    elif args.multipath:
        cands, _tele = run_discovery_multipath(per_path_top_n=args.per_path)
    elif args.snapshot:
        cands = run_discovery_snapshot()
    else:
        lim = None if args.full else (args.limit or 30)
        cands = run_discovery(limit=lim, max_workers=args.workers)

    print(f"\n{'='*80}")
    print(f"  DISCOVERY FUNNEL — {len(cands)} companies passed all gates")
    print(f"{'='*80}")
    if _tele is not None:
        print(f"  MULTI-PATH: gated-pass={_tele.gated_pass}  union={_tele.union_size}")
        print(f"  per-path selected : {_tele.per_path_selected}")
        print(f"  gate losses       : {_tele.gate_losses}")
        print(f"  overlap (#paths→n): {_tele.overlap_histogram}")
        print(f"  {'-'*76}")
        print(f"  {'#':>2}  {'SYMBOL':<12} {'PRIO':>6}  {'MCAP Cr':>9}  {'PE':>5} "
              f"{'ROCE':>5}  DISCOVERED_BY")
        print(f"  {'-'*76}")
        for i, c in enumerate(cands[:args.show], 1):
            print(f"  {i:>2}  {c.symbol:<12} {c.priority_score:>6.1f}  "
                  f"{(c.market_cap_cr or 0):>9,.0f}  {_fmt(c.pe):>5} "
                  f"{_fmt(c.roce):>5}  {','.join(c.discovered_by)}")
        print()
        print(f"  Research queue -> feed top-N to Stage 2 (Conviction V2).")
        print(f"  Persisted to: discovery_queue.json")
        raise SystemExit(0)
    print(f"  {'#':>2}  {'SYMBOL':<12} {'SCORE':>6}  {'MCAP Cr':>9}  {'ROCE':>5} "
          f"{'Sal5y':>6} {'PAT5y':>6}  {'TYPE':<10} SIGNALS")
    print(f"  {'-'*76}")
    for i, c in enumerate(cands[:args.show], 1):
        sig = ",".join(s.split("_")[0][:4] for s in c.signals[:4])
        print(f"  {i:>2}  {c.symbol:<12} {c.discovery_score:>6.1f}  "
              f"{(c.market_cap_cr or 0):>9,.0f}  "
              f"{_fmt(c.roce):>5} {_fmt(c.sales_growth_5y):>6} "
              f"{_fmt(c.pat_growth_5y):>6}  {c.business_type:<10} {sig}")
    print()
    print(f"  Research queue -> feed top-N to Stage 2 (Conviction V2).")
    print(f"  Persisted to: discovery_queue.json")
