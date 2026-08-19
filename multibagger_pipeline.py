"""
multibagger_pipeline.py — the end-to-end Multibagger candidate pipeline.

    1,500+ liquid stocks
         v
    DISCOVERY FUNNEL          Stage 1  (discovery_funnel.py)          -> 50–100
         v
    CONVICTION V2             Stage 2  (services.multibagger_service) -> TOP 10
         v                             (FROZEN — scoring untouched)
    PORTFOLIO FILTER          Stage 3  (portfolio_filter.py)          -> TOP 5–7
         v
    "These are today's strongest multibagger candidates to research."

This module only ORCHESTRATES the three stages and renders a deliberately
simple final output. It does not re-implement or modify any scoring:

    * Stage 1 comes straight from the persisted discovery queue.
    * Stage 2 is Conviction V2 — called as-is via
      services.multibagger_service.get_radar_candidates(). No pillar, weight,
      threshold, or classification is changed here.
    * Stage 3 is the portfolio filter — it re-orders / prunes but never edits
      the conviction score.

Output is research / watchlist only. It is NOT connected to any broker order
placement or automated buying.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field, asdict
from datetime import datetime
from typing import List, Optional, Dict

from portfolio_filter import (
    filter_portfolio,
    PortfolioFilterResult,
    FilteredCandidate,
)


# ── Result container ────────────────────────────────────────────────────────────
@dataclass
class PipelineResult:
    built_at: str
    stage1_symbols: List[str]                 # discovery queue feed
    stage1_count: int
    stage2_profiles: List[object]             # Conviction V2 TOP-N profiles
    stage2_count: int
    result: Optional[PortfolioFilterResult]   # Stage 3 output
    shortlist_rows: List[Dict]                # the simple TOP 5–7 rows
    # Three-level output (qualification then ranking).
    watchlist_rows: List[Dict] = field(default_factory=list)   # TS 2-3
    discovery_rows: List[Dict] = field(default_factory=list)   # TS 0-1
    review_rows:    List[Dict] = field(default_factory=list)   # data-incomplete
    notes: List[str] = field(default_factory=list)


# ── Stage 1: Discovery Funnel (read the persisted queue) ────────────────────────
def discovery_stage(top_n: int = 100) -> List[str]:
    """Return the ranked discovery-queue symbols (Stage 1 output).

    Reads the last persisted queue (built by ``discovery_funnel.py --snapshot``
    / ``--enrich``). We deliberately do NOT trigger a full-universe scrape here —
    the pipeline consumes the pre-built queue so it runs in seconds.
    """
    from discovery_funnel import get_research_queue_symbols
    return get_research_queue_symbols(top_n=top_n)


# ── Stage 2: Conviction V2 (FROZEN) ─────────────────────────────────────────────
def conviction_stage(symbols: List[str], top_n: int = 10,
                     max_workers: int = 3) -> List[object]:
    """Run Conviction V2 over the discovery symbols and return the TOP-N profiles.

    Calls services.multibagger_service.get_radar_candidates() unchanged — this is
    the frozen Stage-2 scorer (six pillars, weights, classification). Returns
    profiles already sorted by multibagger_radar_score descending.
    """
    from services.multibagger_service import get_radar_candidates
    return get_radar_candidates(universe=list(symbols), n=top_n,
                                max_workers=max_workers)


# ── Stage 3: Portfolio Filter ───────────────────────────────────────────────────
def portfolio_stage(profiles: List[object], shortlist_min: int = 5,
                    shortlist_max: int = 7) -> PortfolioFilterResult:
    return filter_portfolio(profiles, target_min=shortlist_min,
                            target_max=shortlist_max)


# ── Simple final output ─────────────────────────────────────────────────────────
def _one_line(text: Optional[str], limit: int = 160) -> str:
    if not text:
        return "—"
    flat = re.sub(r"\s+", " ", str(text)).strip()
    if len(flat) > limit:
        flat = flat[: limit - 1].rstrip() + "…"
    return flat or "—"


def _theme_label(profile) -> str:
    theme = getattr(profile, "primary_theme", None)
    if not theme:
        secs = getattr(profile, "secondary_themes", None) or []
        theme = secs[0] if secs else None
    if not theme:
        theme = getattr(profile, "sector", None) or "—"
    return str(theme).replace("_", " ").strip().title()


def _conviction_label(profile) -> str:
    score = int(getattr(profile, "multibagger_radar_score", 0) or 0)
    cls = str(getattr(profile, "radar_classification", "") or "").replace("_", " ").title()
    return "{}/100 · {}".format(score, cls) if cls else "{}/100".format(score)


def _main_risk(profile) -> str:
    risks = getattr(profile, "top_risks", None) or []
    return _one_line(risks[0]) if risks else "—"


def _row_from_profile(p, cand=None) -> Dict:
    """Build one user-facing row from a profile (and optional FilteredCandidate).

    Carries the evidence-gate labels (tier, TS, scale asymmetry, cyclicality,
    section) so every surface can present the qualification transparently.
    """
    return {
        "symbol":       str(getattr(p, "symbol", "") or (cand.symbol if cand else "")),
        "theme":        _theme_label(p),
        "thesis":       _one_line(getattr(p, "why_on_radar", None)),
        "thesis_source": "template",
        "conviction":   _conviction_label(p),
        "main_risk":    _main_risk(p),
        "score":        int(getattr(p, "multibagger_radar_score", 0) or 0),
        "company":      getattr(p, "company_name", "") or "",
        "market_cap_cr": getattr(p, "market_cap_cr", None),
        "tier":         getattr(p, "multibagger_tier", "RESEARCH_CANDIDATE"),
        "tier_label":   getattr(p, "multibagger_tier_label", "Research Candidate"),
        "ts":           int(getattr(p, "transformation_count", 0) or 0),
        "scale_band":   getattr(p, "scale_band", "UNKNOWN"),
        "scale_constrained": bool(getattr(p, "scale_constrained", False)),
        "scale_asymmetry": getattr(p, "scale_asymmetry", "UNKNOWN"),
        "cyclicality":  getattr(p, "cyclicality", "UNKNOWN"),
        "section":      getattr(p, "multibagger_section", "DISCOVERY"),
        "notes":        list(cand.notes) if cand is not None else [],
    }


def simple_rows(result: PortfolioFilterResult) -> List[Dict]:
    """Map the Stage-3 shortlist to the deliberately-simple user-facing rows.

    Columns: SYMBOL · THEME · ONE-LINE THESIS · CONVICTION · MAIN RISK plus the
    evidence-gate labels. The heavy scoring stays behind the scenes on the profile.
    """
    return [_row_from_profile(cand.profile, cand) for cand in result.shortlist]


def _rows_from_profiles(profiles: List[object]) -> List[Dict]:
    """Context rows (watchlist / discovery / review), ranked by conviction desc."""
    ordered = sorted(
        [p for p in profiles if p is not None],
        key=lambda p: -int(getattr(p, "multibagger_radar_score", 0) or 0),
    )
    return [_row_from_profile(p) for p in ordered]


def _candidate_facts(profile) -> Dict:
    """Collect ONLY already-computed facts about a candidate, for AI grounding.

    No score value is included (the narrator must not quote it); we pass the
    templated evidence and risks so the model can only rephrase real findings.
    """
    def g(attr, default=None):
        return getattr(profile, attr, default)

    trans: List[str] = []
    for t in (g("active_transformations", None) or []):
        if str(getattr(t, "direction", "") or "").upper() != "POSITIVE":
            continue
        text = getattr(t, "narrative", None) or getattr(t, "label", None) or getattr(t, "kind", None)
        if text:
            trans.append(_one_line(text, 120))

    sector = g("sector") or ""
    return {
        "theme":           _theme_label(profile),
        "sector":          str(sector).replace("_", " ").title() if sector else "",
        "company":         g("company_name", "") or "",
        "classification":  str(g("radar_classification", "") or "").replace("_", " ").title(),
        "evidence":        _one_line(g("why_on_radar", None), 240),
        "transformations": trans[:4],
        "risks":           [_one_line(r, 120) for r in (g("top_risks", None) or [])[:3]],
        "market_cap_cr":   g("market_cap_cr", None),
    }


def apply_ai_narration(result: PortfolioFilterResult, rows: List[Dict],
                       notes: List[str]) -> int:
    """Optionally rewrite each row's thesis + main_risk with NVIDIA NIM.

    Grounded in ``_candidate_facts`` (no invented data) and fail-safe: on any
    error, or if NIM is unavailable, rows keep their templated text. NEVER
    touches the conviction score, ranking, or shortlist membership. Returns the
    number of rows narrated by AI.
    """
    if not rows:
        return 0
    try:
        import ai_insights
    except Exception:
        return 0
    if not ai_insights.available():
        return 0

    cards: List[Dict] = []
    for cand in result.shortlist:
        facts = _candidate_facts(cand.profile)
        facts["symbol"] = cand.symbol
        cards.append(facts)

    try:
        narrated = ai_insights.narrate_candidates(cards, fast=True)
    except Exception as e:
        notes.append("AI narration skipped ({}).".format(e))
        return 0

    n_ai = 0
    for r in rows:
        got = narrated.get(str(r["symbol"]).upper())
        if not got:
            continue
        if got.get("thesis"):
            r["thesis"] = _one_line(got["thesis"])
        if got.get("main_risk"):
            r["main_risk"] = _one_line(got["main_risk"])
        r["thesis_source"] = "ai"
        n_ai += 1
    if n_ai:
        notes.append(
            "Thesis/risk for {} candidate(s) phrased by NVIDIA NIM — grounded in "
            "computed facts; conviction scoring unchanged.".format(n_ai))
    return n_ai


# ── Orchestrator ────────────────────────────────────────────────────────────────
def run_pipeline(
    discovery_top_n: int = 100,
    conviction_top_n: int = 10,
    shortlist_min: int = 5,
    shortlist_max: int = 7,
    max_workers: int = 3,
    symbols: Optional[List[str]] = None,
    use_ai: Optional[bool] = None,
) -> PipelineResult:
    """Run Stage 1 -> Stage 2 -> Stage 3 and assemble the simple shortlist.

    Args:
        discovery_top_n:  how many discovery-queue names feed Conviction V2.
        conviction_top_n: TOP-N by conviction to pass to the portfolio filter.
        shortlist_min/max: final shortlist size band (5–7).
        symbols:          optional override of the Stage-1 feed (testing / ad-hoc).
    """
    built_at = datetime.now().isoformat(timespec="seconds")
    notes: List[str] = []

    # Stage 1
    stage1 = list(symbols) if symbols is not None else discovery_stage(discovery_top_n)
    if not stage1:
        notes.append("Discovery queue is empty — build it first: "
                     "`python discovery_funnel.py --snapshot` then `--enrich N`.")
        return PipelineResult(
            built_at=built_at, stage1_symbols=[], stage1_count=0,
            stage2_profiles=[], stage2_count=0, result=None,
            shortlist_rows=[], notes=notes,
        )

    # Stage 2 (Conviction V2 — frozen)
    profiles = conviction_stage(stage1, top_n=conviction_top_n, max_workers=max_workers)
    if not profiles:
        notes.append("Conviction V2 returned no usable profiles for the discovery feed.")
        return PipelineResult(
            built_at=built_at, stage1_symbols=stage1, stage1_count=len(stage1),
            stage2_profiles=[], stage2_count=0, result=None,
            shortlist_rows=[], notes=notes,
        )

    # Stage 3 — QUALIFICATION then RANKING.
    # Partition the Conviction V2 profiles by evidence section, then feed ONLY the
    # Multibagger-shortlist-eligible names (TS>=4 with structural evidence) to the
    # frozen portfolio filter. TS 2-3 -> watchlist, TS 0-1 -> discovery,
    # data-incomplete -> review. The Conviction V2 score is never changed.
    from research.evidence_gate import (
        SECTION_SHORTLIST, SECTION_WATCHLIST, SECTION_DISCOVERY, SECTION_REVIEW,
    )

    def _sec(p):
        return getattr(p, "multibagger_section", SECTION_DISCOVERY)

    eligible   = [p for p in profiles if _sec(p) == SECTION_SHORTLIST]
    watch      = [p for p in profiles if _sec(p) == SECTION_WATCHLIST]
    discovery  = [p for p in profiles if _sec(p) == SECTION_DISCOVERY]
    review     = [p for p in profiles if _sec(p) == SECTION_REVIEW]

    result = portfolio_stage(eligible, shortlist_min=shortlist_min,
                             shortlist_max=shortlist_max)
    rows = simple_rows(result)

    # Optional AI narration of thesis/main-risk (behind the scenes; never alters
    # score/rank). None or True => use NIM if reachable; False => stay templated.
    if use_ai is not False:
        apply_ai_narration(result, rows, notes)

    if not rows:
        notes.append("No strong multibagger candidates today "
                     "({} transformation-watch, {} discovery). Preferable to "
                     "filling the shortlist with ordinary quality companies."
                     .format(len(watch), len(discovery)))
    elif len(rows) < shortlist_min:
        notes.append("Only {} name(s) passed the transformation gate "
                     "(target was {}).".format(len(rows), shortlist_min))

    return PipelineResult(
        built_at=built_at,
        stage1_symbols=stage1, stage1_count=len(stage1),
        stage2_profiles=profiles, stage2_count=len(profiles),
        result=result, shortlist_rows=rows,
        watchlist_rows=_rows_from_profiles(watch),
        discovery_rows=_rows_from_profiles(discovery),
        review_rows=_rows_from_profiles(review),
        notes=notes,
    )


# ── Rendering ───────────────────────────────────────────────────────────────────
def _fmt_shortlist_card(i: int, r: Dict) -> List[str]:
    tier_txt = r.get("tier_label", "")
    if r.get("scale_constrained"):
        tier_txt += " · scale-constrained"
    out = ["  {}. {}  —  {}".format(i, r["symbol"], r["theme"])]
    out.append("      Conviction     : {}".format(r["conviction"]))
    out.append("      Transformation : TS {}/5  ({})".format(r.get("ts", 0), tier_txt))
    out.append("      Scale asymmetry: {}".format(r.get("scale_asymmetry", "UNKNOWN")))
    out.append("      Why now        : {}".format(r["thesis"]))
    out.append("      Main risk      : {}".format(r["main_risk"]))
    out.append("")
    return out


def _fmt_compact(r: Dict) -> str:
    return ("  • {:<12} TS {}/5 · {} · asym {} · conviction {}"
            .format(r["symbol"], r.get("ts", 0), r.get("cyclicality", "UNKNOWN"),
                    r.get("scale_asymmetry", "UNKNOWN"), r.get("score", 0)))


def format_shortlist(pr: PipelineResult) -> str:
    """Plain-text three-level output: shortlist / watchlist / discovery / review."""
    lines: List[str] = []
    lines.append("=" * 74)
    lines.append("  TODAY'S MULTIBAGGER RADAR — QUALIFIED BY TRANSFORMATION EVIDENCE")
    lines.append("  {}".format(pr.built_at))
    lines.append("=" * 74)

    ctx = pr.result.context if pr.result else None
    if ctx:
        lines.append("  Book: {}/{} positions held · {} free slot(s) · "
                     "₹{:,.0f} cash of ₹{:,.0f}".format(
                         ctx.held_count, ctx.max_positions, ctx.free_slots,
                         ctx.cash_available, ctx.capital))
        lines.append("  (Research / watchlist only — not connected to any broker order.)")

    # 🔥 MULTIBAGGER SHORTLIST
    lines.append("")
    lines.append("  MULTIBAGGER SHORTLIST (TS 4-5, structural evidence)")
    lines.append("  " + "-" * 70)
    if pr.shortlist_rows:
        for i, r in enumerate(pr.shortlist_rows, 1):
            lines.extend(_fmt_shortlist_card(i, r))
    else:
        lines.append("  No strong multibagger candidates today.")
        lines.append("")

    # 📋 TRANSFORMATION WATCHLIST
    if pr.watchlist_rows:
        lines.append("  TRANSFORMATION WATCHLIST (TS 2-3 — early structural evidence)")
        lines.append("  " + "-" * 70)
        for r in pr.watchlist_rows:
            lines.append(_fmt_compact(r))
        lines.append("")

    # 🔎 DISCOVERY CANDIDATES
    if pr.discovery_rows:
        lines.append("  DISCOVERY CANDIDATES (TS 0-1 — quant-interesting, no "
                     "transformation evidence yet)")
        lines.append("  " + "-" * 70)
        for r in pr.discovery_rows:
            lines.append(_fmt_compact(r))
        lines.append("")

    # DATA INCOMPLETE / REVIEW
    if pr.review_rows:
        lines.append("  DATA INCOMPLETE / REVIEW (not ranked)")
        lines.append("  " + "-" * 70)
        for r in pr.review_rows:
            lines.append("  • {:<12} {}".format(r["symbol"], (r.get("notes") or [""])[0]))
        lines.append("")

    if pr.result and pr.result.already_held:
        held = ", ".join(c.symbol for c in pr.result.already_held)
        lines.append("  Already held (skipped): {}".format(held))
    for n in pr.notes:
        lines.append("  • {}".format(n))
    lines.append("=" * 74)
    return "\n".join(lines)


def _result_to_dict(pr: PipelineResult) -> Dict:
    ctx = pr.result.context if pr.result else None
    return {
        "built_at":      pr.built_at,
        "stage1_count":  pr.stage1_count,
        "stage2_count":  pr.stage2_count,
        "shortlist":     pr.shortlist_rows,
        "watchlist":     pr.watchlist_rows,
        "discovery":     pr.discovery_rows,
        "review":        pr.review_rows,
        "already_held":  [c.symbol for c in (pr.result.already_held if pr.result else [])],
        "context":       asdict(ctx) if ctx else None,
        "notes":         pr.notes,
    }


# ── CLI ─────────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser(
        description="Multibagger pipeline — Discovery -> Conviction V2 -> Portfolio Filter")
    ap.add_argument("--discovery-n", type=int, default=100,
                    help="discovery-queue names fed to Conviction V2 (default 100)")
    ap.add_argument("--top", type=int, default=10,
                    help="TOP-N by conviction passed to the portfolio filter (default 10)")
    ap.add_argument("--min", type=int, default=5, help="min shortlist size (default 5)")
    ap.add_argument("--max", type=int, default=7, help="max shortlist size (default 7)")
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--no-ai", dest="use_ai", action="store_false", default=None,
                    help="disable NVIDIA NIM narration; use templated thesis/risk")
    ap.add_argument("--json", action="store_true", help="emit JSON instead of text")
    args = ap.parse_args()

    pr = run_pipeline(
        discovery_top_n=args.discovery_n,
        conviction_top_n=args.top,
        shortlist_min=args.min,
        shortlist_max=args.max,
        max_workers=args.workers,
        use_ai=args.use_ai,
    )

    if args.json:
        print(json.dumps(_result_to_dict(pr), indent=2, default=str))
    else:
        print(format_shortlist(pr))
