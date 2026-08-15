"""
daily_engine.regime_adapter — Phase 1 market regime (BULL / SIDEWAYS / BEAR).

Reuses the existing ``regime.detect_regime`` classifier on Nifty 50. Never invents
new regime logic.
"""
from __future__ import annotations

from typing import Dict

from market_data import get_candles
from regime import detect_regime

_BENCHMARK = "^NSEI"


def get_regime() -> Dict:
    """
    Classify today's market regime from Nifty 50 daily OHLCV.

    Returns the dict produced by ``regime.detect_regime`` (keys include
    ``label`` ∈ {BULL, SIDEWAYS, BEAR, UNKNOWN}, ``score``, ``description``,
    ``min_score_adj``, ``position_size_pct``, ``nifty_price`` …). On any data
    failure the classifier itself returns a safe UNKNOWN regime.
    """
    try:
        nifty = get_candles(_BENCHMARK, interval="1d", days=400)
    except Exception:
        nifty = None
    return detect_regime(nifty)
