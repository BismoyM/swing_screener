"""
daily_engine.our_adapter — OUR secondary signal + entry levels (read-only).

OUR is ``opportunity_finder.score_single`` (the shadow research signal) plus its
technical entry-zone engine ``_compute_levels``. We NEVER change OUR scoring or
MIN_SCORE — we only read it and classify the score into a display band.
"""
from __future__ import annotations

from typing import Dict, Optional

import pandas as pd

from opportunity_finder import score_single
from daily_engine import settings

STRONG = "STRONG"
MEDIUM = "MEDIUM"
WEAK = "WEAK"
NONE = "NONE"


def _band(score: float) -> str:
    if score >= settings.STRONG_SCORE:
        return STRONG
    if score >= settings.MEDIUM_SCORE:
        return MEDIUM
    if score >= settings.MIN_SCORE:
        return WEAK
    return NONE


def our_eval(df: Optional[pd.DataFrame], nifty_ret_1m: float = 0.0) -> Optional[Dict]:
    """
    Evaluate OUR on one OHLCV frame.

    Returns ``None`` if OUR cannot score the frame (insufficient data), else:
        {
          "score":      float,          # OUR score (unchanged)
          "state":      STRONG|MEDIUM|WEAK|NONE,
          "levels":     dict,           # entry_low/high, stop, targets, risk_per_unit …
          "setup_type": str,
          "ind":        dict,           # raw indicators
        }
    """
    if df is None or len(df) < settings.MIN_BARS:
        return None
    try:
        result = score_single(df, nifty_ret_1m)
    except Exception:
        return None
    if not result:
        return None
    score, ind, levels, setup_type = result
    score = round(float(score), 1)
    return {
        "score": score,
        "state": _band(score),
        "levels": levels,
        "setup_type": setup_type,
        "ind": ind,
    }


def is_our_candidate(ev: Optional[Dict]) -> bool:
    """OUR candidate = a qualifying score at or above the live MIN_SCORE floor."""
    return ev is not None and ev["score"] >= settings.MIN_SCORE
