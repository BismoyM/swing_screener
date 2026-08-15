"""
ai_insights.py — AI narration layer for the multibagger research pipeline.

Architecture tier: SERVICE.  This module generates natural-language TEXT only.
It NEVER computes, ranks, or alters any score, signal, conviction, or trading
decision — those stay in their frozen engines. Everything here is:

  * fact-grounded  — all model calls go through ``langchain_nim.grounded_text``
    which enforces the repo-standard GROUNDING_SYSTEM prompt: the model is only
    allowed to rephrase facts already computed; it is explicitly told not to
    invent numbers or catalysts, and not to give buy/sell advice or price
    targets, and
  * fail-safe      — every function returns ``None`` (or the untouched input)
    on any error, so callers transparently fall back to existing templated text.
    If ``credentials.NVIDIA_NIM_KEY`` is missing or the API is down, the
    product behaves exactly as before.

All model access goes through ``langchain_nim`` (the repo's single LangChain
adapter). Direct ``nvidia_nim`` calls are NOT used here — this module is the
grounded-narration layer, not a low-level API client.
"""

from __future__ import annotations

import json
import logging
import re
from typing import Dict, List, Optional

import langchain_nim

logger = logging.getLogger(__name__)


def available(force: bool = False) -> bool:
    """True if the LangChain/NIM stack is configured and usable. Cached after first check."""
    return langchain_nim.available(force=force)


def _first_json(text: str):
    """Extract the first JSON object/array from a model reply, or None."""
    if not text:
        return None
    fenced = re.search(r"```(?:json)?\s*(.*?)```", text, re.DOTALL)
    if fenced:
        text = fenced.group(1).strip()
    for opener, closer in (("[", "]"), ("{", "}")):
        i, j = text.find(opener), text.rfind(closer)
        if i != -1 and j != -1 and j > i:
            try:
                return json.loads(text[i:j + 1])
            except Exception:
                continue
    return None


# ── 1. Multibagger shortlist narration ─────────────────────────────────────────
def narrate_candidates(cards: List[Dict], *, fast: bool = False) -> Dict[str, Dict[str, str]]:
    """Turn structured candidate facts into a plain-English thesis + main risk.

    Args:
        cards: list of dicts, each with at least ``symbol`` plus any grounding
               facts (theme, conviction, pillar highlights, financial notes,
               template_thesis, template_risk, ...). Only these facts may be used.

    Returns:
        ``{symbol: {"thesis": str, "main_risk": str}}`` for every card the model
        answered for. Missing/failed symbols are simply absent so the caller
        keeps its existing templated text. Empty dict if NIM is unavailable.
    """
    if not cards or not available():
        return {}

    payload = json.dumps(cards, ensure_ascii=False, default=str)
    instruction = (
        "Below is a JSON array of shortlisted stocks with the facts our screener "
        "already computed for each. For EACH stock, write:\n"
        "  - \"thesis\": ONE sentence (<=28 words) on why it is on the radar, using "
        "only the given facts (theme, growth, margins, transformation signals).\n"
        "  - \"main_risk\": ONE short clause naming the single biggest risk from the "
        "given facts (or a neutral 'valuation/execution risk' if none provided).\n"
        "Do not mention the numeric score. Do not add stocks. Do not invent facts.\n"
        "Return ONLY a JSON array of objects: "
        "[{\"symbol\":..., \"thesis\":..., \"main_risk\":...}, ...]."
    )
    reply = langchain_nim.grounded_text(
        facts=payload,
        instruction=instruction,
        fast=fast,
        max_tokens=90 * max(len(cards), 1) + 120,
    )
    data = _first_json(reply or "")
    if not isinstance(data, list):
        return {}

    out: Dict[str, Dict[str, str]] = {}
    for item in data:
        if not isinstance(item, dict):
            continue
        sym = str(item.get("symbol", "")).strip().upper()
        thesis = str(item.get("thesis", "")).strip()
        risk = str(item.get("main_risk", "")).strip()
        if sym and (thesis or risk):
            out[sym] = {"thesis": thesis, "main_risk": risk}
    return out


# ── 2. Morning-brief executive summary polish ───────────────────────────────────
def executive_summary(rule_based_text: str) -> Optional[str]:
    """Rewrite the rule-based morning summary into a crisp natural exec summary.

    The rule-based text already contains all real numbers/decisions; the model
    only makes it read naturally. Returns None on failure (caller keeps the
    original rule-based text unchanged).
    """
    if not rule_based_text or not rule_based_text.strip() or not available():
        return None
    instruction = (
        "Rewrite the following pre-market briefing into a tight executive summary "
        "of 3-5 sentences. Preserve every number, regime, and instruction exactly; "
        "do not add any new number, ticker, or recommendation. Keep it factual and calm."
    )
    return langchain_nim.grounded_text(
        facts=rule_based_text.strip(),
        instruction=instruction,
        fast=True,
        max_tokens=320,
    )


# ── 3. Per-stock research Q&A / interpretation ──────────────────────────────────
def explain_stock(symbol: str, metrics: Dict, question: Optional[str] = None) -> Optional[str]:
    """Interpret one stock's already-fetched metrics (optionally answer a question).

    ``metrics`` is a dict of facts (fundamentals, technicals, profile fields).
    Only those facts may be used. Returns None on failure.
    """
    if not symbol or not metrics or not available():
        return None
    facts = json.dumps(metrics, ensure_ascii=False, default=str)
    ask = (question or
           "Give a neutral 4-6 sentence research read: what the numbers suggest "
           "about growth, profitability, balance-sheet health, and the key risk.")
    instruction = (
        "Stock: {sym}\n"
        "Task: {ask}\n"
        "Do not give buy/sell advice or price targets. If a needed fact is absent, "
        "say it is not available."
    ).format(sym=symbol.upper(), ask=ask)
    return langchain_nim.grounded_text(
        facts=facts,
        instruction=instruction,
        fast=False,
        max_tokens=420,
    )


# ── 4. Generic helper for ad-hoc grounded summarisation elsewhere ─────────────
def summarize(facts_text: str, instruction: str, *, fast: bool = True,
              max_tokens: int = 300) -> Optional[str]:
    """Grounded free-form helper: summarise ``facts_text`` per ``instruction``.

    For any other place in the app that wants a short natural-language gloss over
    facts it already has. Fact-grounded and fail-safe like the rest of the module.
    """
    if not facts_text or not facts_text.strip() or not available():
        return None
    return langchain_nim.grounded_text(
        facts=facts_text.strip(),
        instruction=instruction.strip(),
        fast=fast,
        max_tokens=max_tokens,
    )
