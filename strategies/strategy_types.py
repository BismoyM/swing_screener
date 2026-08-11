"""
strategies/strategy_types.py — Shared types for the two-strategy adapter layer.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional


@dataclass
class StrategySignal:
    """
    Normalized output from any strategy adapter.

    Fields shared by all strategies:
        symbol   — NSE symbol e.g. "RELIANCE"
        strategy — "OUR" or "VIVEK"
        version  — "OUR_V1" or "VIVEK_V1"
        signal   — "BUY" | "SELL" | "CLOSE" | "HOLD" | "NO_DATA"
        score    — composite score 0–100 for OUR; always None for VIVEK

    Fields populated by OUR adapter only (None for VIVEK):
        entry_low, entry_high, stop, target_1–3, rr_ratio, setup_type

    Fields populated by both adapters (different keys per strategy):
        indicators — raw numeric indicator values
        meta       — strategy-specific state; Confluence layer inspects this
    """

    symbol: str
    strategy: str
    version: str
    signal: str           # "BUY" | "SELL" | "CLOSE" | "HOLD" | "NO_DATA"
    score: Optional[float] = None   # OUR: int 0–100; VIVEK: always None

    # Entry / risk levels — OUR only
    entry_low: Optional[float] = None
    entry_high: Optional[float] = None
    stop: Optional[float] = None
    target_1: Optional[float] = None
    target_2: Optional[float] = None
    target_3: Optional[float] = None
    rr_ratio: Optional[float] = None
    setup_type: Optional[str] = None

    # Raw indicator values (keys differ by strategy)
    indicators: Optional[dict] = None

    # Strategy-specific state for the Confluence layer
    meta: Optional[dict] = None

    def is_actionable(self) -> bool:
        """True for BUY, SELL, CLOSE. False for HOLD and NO_DATA."""
        return self.signal in ("BUY", "SELL", "CLOSE")

    def __repr__(self) -> str:
        score_str = f" score={self.score}" if self.score is not None else ""
        return f"<StrategySignal {self.strategy} {self.symbol} {self.signal}{score_str}>"
