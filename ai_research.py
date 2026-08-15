#!/usr/bin/env python3
"""
ai_research.py — on-demand AI research read for ONE stock (NVIDIA NIM).

Usage:
    python3 ai_research.py TATAMOTORS
    python3 ai_research.py TATAMOTORS "Is the balance sheet improving?"
    python3 ai_research.py TATAMOTORS --json      # dump the gathered facts too

It gathers the metrics our screener already computes for the symbol and asks
NVIDIA NIM to interpret them. Research assistance ONLY: the answer is grounded
strictly in the fetched facts, gives no buy/sell advice or price targets, and
never places any order. If NIM or a data source is unavailable it degrades to
printing the raw metrics.
"""

from __future__ import annotations

import json
import sys
from typing import Dict


_PROFILE_ATTRS = (
    "company_name", "sector", "primary_theme", "radar_classification",
    "revenue_growth_pct", "eps_growth_pct", "ebitda_margin_pct", "opm_pct",
    "roce_pct", "roe_pct", "debt_to_equity", "fcf_cr", "pe_trailing",
    "market_cap_cr", "our_score", "rsi", "price_vs_200d_pct", "ret_1m_pct",
)


def gather_metrics(symbol: str) -> Dict:
    """Best-effort dict of already-computed facts for ``symbol`` (no invention)."""
    symbol = symbol.upper().strip()
    metrics: Dict = {"symbol": symbol}

    # 1) Rich Conviction-V2 profile (reuses the screener's own computed inputs).
    try:
        from services.multibagger_service import build_company_profile
        p = build_company_profile(symbol)
        if p is not None:
            for attr in _PROFILE_ATTRS:
                v = getattr(p, attr, None)
                if v is not None:
                    metrics[attr] = v
            wor = getattr(p, "why_on_radar", None)
            if wor:
                metrics["evidence"] = wor
            risks = getattr(p, "top_risks", None)
            if risks:
                metrics["risks"] = list(risks)[:4]
    except Exception:
        pass

    # 2) Fundamentals fallback if the profile gave us almost nothing.
    if len(metrics) <= 2:
        try:
            from fetch import get_fundamentals
            f = get_fundamentals(symbol)
            if isinstance(f, dict):
                metrics.update({k: v for k, v in f.items() if v is not None})
        except Exception:
            pass

    return metrics


def _print_raw(metrics: Dict) -> None:
    print("\n(NVIDIA NIM unavailable — showing raw gathered facts)")
    for k, v in metrics.items():
        print("  {:<20}: {}".format(k, v))


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    show_json = False
    if "--json" in argv:
        show_json = True
        argv.remove("--json")
    if not argv:
        print(__doc__)
        return 2

    symbol = argv[0]
    question = " ".join(argv[1:]).strip() or None

    print("Gathering facts for {} …".format(symbol.upper()))
    metrics = gather_metrics(symbol)
    if show_json:
        print(json.dumps(metrics, indent=2, default=str))

    if len(metrics) <= 1:
        print("No metrics could be fetched for {}.".format(symbol.upper()))
        return 1

    try:
        import ai_insights
        read = ai_insights.explain_stock(symbol.upper(), metrics, question)
    except Exception:
        read = None

    print("\n" + "=" * 70)
    print("  AI RESEARCH READ — {}   (research only, not advice)".format(symbol.upper()))
    print("=" * 70)
    if read:
        print(read)
    else:
        _print_raw(metrics)
    print("=" * 70)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
