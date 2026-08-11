"""
strategies/our_strategy.py — OUR strategy adapter.

Thin wrapper around opportunity_finder.score_single(). Does not call
get_top_opportunities() and does not modify opportunity_finder.py.

Signal mapping:
    score >= MIN_SCORE (40) → BUY
    score < MIN_SCORE       → HOLD
    score_single() is None  → NO_DATA

nifty_ret_1m is always 0.0 in Phase 1. RS contributes 15/100 points to
the score; passing 0.0 slightly underestimates relative strength but
avoids a second Nifty fetch per call. Revisit in Phase 2 if RS accuracy
becomes a Confluence differentiator.
"""
from __future__ import annotations

from typing import Optional

import pandas as pd

from opportunity_finder import score_single, MIN_SCORE
from strategies.strategy_types import StrategySignal

VERSION = "OUR_V1"
_DAYS = 220  # calendar days — enough history for EMA200 + buffer


def get_our_signal(
    symbol: str,
    df: Optional[pd.DataFrame] = None,
) -> StrategySignal:
    """
    Compute the current OUR strategy signal for one symbol.

    Pass a pre-fetched df to skip the network call. When df is None,
    fetches _DAYS of daily OHLCV via market_data.get_candles() (lazy
    import so tests that pass a df never touch the network).
    """
    if df is None:
        from market_data import get_candles  # lazy — avoids Angel One init in tests
        df = get_candles(symbol, interval="1d", days=_DAYS)

    if df is None or df.empty:
        return StrategySignal(
            symbol=symbol,
            strategy="OUR",
            version=VERSION,
            signal="NO_DATA",
        )

    result = score_single(df, nifty_ret_1m=0.0)

    if result is None:
        return StrategySignal(
            symbol=symbol,
            strategy="OUR",
            version=VERSION,
            signal="NO_DATA",
        )

    score, ind, levels, setup_type = result
    signal = "BUY" if score >= MIN_SCORE else "HOLD"

    return StrategySignal(
        symbol=symbol,
        strategy="OUR",
        version=VERSION,
        signal=signal,
        score=float(score),
        entry_low=levels.get("entry_low"),
        entry_high=levels.get("entry_high"),
        stop=levels.get("stop"),
        target_1=levels.get("target_1"),
        target_2=levels.get("target_2"),
        target_3=levels.get("target_3"),
        rr_ratio=levels.get("rr_ratio"),
        setup_type=setup_type,
        indicators=dict(ind),
        meta={
            "nifty_ret_1m": 0.0,
            "expected_holding": levels.get("expected_holding"),
            "risk_per_unit": levels.get("risk_per_unit"),
            "rr_t1": levels.get("rr_t1"),
            "rr_t2": levels.get("rr_t2"),
            "rr_t3": levels.get("rr_t3"),
        },
    )
