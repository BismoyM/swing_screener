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


def simple_rows(result: PortfolioFilterResult) -> List[Dict]:
    """Map the Stage-3 shortlist to the deliberately-simple user-facing rows.

    Columns: SYMBOL · THEME · ONE-LINE THESIS · CONVICTION · MAIN RISK.
    The heavy scoring / evidence stays behind the scenes on the profile object.
    """
    rows: List[Dict] = []
    for cand in result.shortlist:
        p = cand.profile
        rows.append({
            "symbol":     cand.symbol,
            "theme":      _theme_label(p),
            "thesis":     _one_line(getattr(p, "why_on_radar", None)),
            "conviction": _conviction_label(p),
            "main_risk":  _main_risk(p),
            "score":      int(getattr(p, "multibagger_radar_score", 0) or 0),
            "company":    getattr(p, "company_name", "") or "",
            "market_cap_cr": getattr(p, "market_cap_cr", None),
            "notes":      list(cand.notes),
        })
    return rows


# ── Orchestrator ────────────────────────────────────────────────────────────────
def run_pipeline(
    discovery_top_n: int = 100,
    conviction_top_n: int = 10,
    shortlist_min: int = 5,
    shortlist_max: int = 7,
    max_workers: int = 3,
    symbols: Optional[List[str]] = None,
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

    # Stage 3 (portfolio filter)
    result = portfolio_stage(profiles, shortlist_min=shortlist_min,
                             shortlist_max=shortlist_max)
    rows = simple_rows(result)
    if len(rows) < shortlist_min:
        notes.append("Only {} candidate(s) cleared the portfolio filter "
                     "(target was {}).".format(len(rows), shortlist_min))

    return PipelineResult(
        built_at=built_at,
        stage1_symbols=stage1, stage1_count=len(stage1),
        stage2_profiles=profiles, stage2_count=len(profiles),
        result=result, shortlist_rows=rows, notes=notes,
    )


# ── Rendering ───────────────────────────────────────────────────────────────────
def format_shortlist(pr: PipelineResult) -> str:
    """Plain-text TOP 5–7 — the only thing the user needs to read."""
    lines: List[str] = []
    lines.append("=" * 74)
    lines.append("  TODAY'S MULTIBAGGER CANDIDATES TO RESEARCH")
    lines.append("  {}".format(pr.built_at))
    lines.append("=" * 74)

    if not pr.shortlist_rows:
        lines.append("")
        lines.append("  No candidates.")
        for n in pr.notes:
            lines.append("  • {}".format(n))
        lines.append("=" * 74)
        return "\n".join(lines)

    ctx = pr.result.context if pr.result else None
    if ctx:
        lines.append("  Book: {}/{} positions held · {} free slot(s) · "
                     "₹{:,.0f} cash of ₹{:,.0f}".format(
                         ctx.held_count, ctx.max_positions, ctx.free_slots,
                         ctx.cash_available, ctx.capital))
        lines.append("  (Research / watchlist only — not connected to any broker order.)")
    lines.append("")

    for i, r in enumerate(pr.shortlist_rows, 1):
        lines.append("  {}. {}  —  {}".format(i, r["symbol"], r["theme"]))
        lines.append("      Thesis    : {}".format(r["thesis"]))
        lines.append("      Conviction: {}".format(r["conviction"]))
        lines.append("      Main risk : {}".format(r["main_risk"]))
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
    ap.add_argument("--json", action="store_true", help="emit JSON instead of text")
    args = ap.parse_args()

    pr = run_pipeline(
        discovery_top_n=args.discovery_n,
        conviction_top_n=args.top,
        shortlist_min=args.min,
        shortlist_max=args.max,
        max_workers=args.workers,
    )

    if args.json:
        print(json.dumps(_result_to_dict(pr), indent=2, default=str))
    else:
        print(format_shortlist(pr))
