"""
daily_engine.confluence — Phase 6-7: categorical confluence + tier ranking.

NO weighted black-box score. Each union name is placed in exactly one explicit
category based on which engines surfaced it, and categories map to a fixed tier order.
Within a tier, names are ordered by existing signal quality (VIVEK entry first, then
OUR score, then Kronos up-confidence) — never a blended number.
"""
from __future__ import annotations

from typing import Dict, List

from daily_engine import vivek_adapter

# Category labels
CAT_KVO = "KRONOS + VIVEK + OUR"
CAT_KV = "KRONOS + VIVEK"
CAT_KO = "KRONOS + OUR"
CAT_VO = "VIVEK + OUR"
CAT_V = "VIVEK ONLY"
CAT_O = "OUR ONLY"
CAT_K = "KRONOS ONLY"

# Fixed tier order (1 = highest conviction)
_TIER = {
    CAT_KVO: 1,
    CAT_KV: 2,
    CAT_KO: 3,
    CAT_VO: 4,
    CAT_V: 5,
    CAT_O: 6,
    CAT_K: 7,
}

CATEGORY_ORDER = [CAT_KVO, CAT_KV, CAT_KO, CAT_VO, CAT_V, CAT_O, CAT_K]


def categorize(rec: Dict) -> str:
    """Assign the explicit confluence category from the engine membership flags."""
    v, o, k = rec.get("in_vivek"), rec.get("in_our"), rec.get("in_kronos")
    if v and o and k:
        return CAT_KVO
    if v and k:
        return CAT_KV
    if o and k:
        return CAT_KO
    if v and o:
        return CAT_VO
    if v:
        return CAT_V
    if o:
        return CAT_O
    if k:
        return CAT_K
    return ""


def tier_of(category: str) -> int:
    return _TIER.get(category, 99)


def _quality_key(rec: Dict):
    """
    Secondary, WITHIN-tier ordering (not a score): confirmed VIVEK entry first, then
    higher OUR score, then higher Kronos up-confidence. Returned as a sort key.
    """
    vivek_entry = 1 if vivek_adapter.is_vivek_entry(rec.get("vivek", "")) else 0
    our = rec.get("our") or {}
    our_score = float(our.get("score", 0.0)) if our else 0.0
    kro = rec.get("kronos") or {}
    kro_score = float(kro.get("score") or 0.0)
    return (-vivek_entry, -our_score, -kro_score)


def annotate(records: List[Dict]) -> List[Dict]:
    """Attach ``category`` and ``tier`` to every record (in place) and return it."""
    for rec in records:
        cat = categorize(rec)
        rec["category"] = cat
        rec["tier"] = tier_of(cat)
    return records


def rank(union_records: List[Dict]) -> List[Dict]:
    """Rank union names by tier (asc), then within-tier signal quality."""
    annotate(union_records)
    ranked = sorted(union_records, key=lambda r: (r["tier"],) + _quality_key(r))
    for i, rec in enumerate(ranked, start=1):
        rec["rank"] = i
    return ranked


def summary(union_records: List[Dict]) -> Dict[str, int]:
    """Count of union names per category (for the concise confluence summary)."""
    counts = dict((c, 0) for c in CATEGORY_ORDER)
    for rec in union_records:
        cat = rec.get("category") or categorize(rec)
        if cat in counts:
            counts[cat] += 1
    return counts
