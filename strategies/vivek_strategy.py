"""
strategies/vivek_strategy.py — VIVEK strategy adapter.

Thin wrapper around vivek_equity_tool.get_vivek_state(). Does not modify
strategy/vivek_equity_tool.py.

Signal mapping (per VIVEK_STRATEGY_SPEC.md — LB/LS section):
    confirmed_buy == True           → BUY   (Junction 2 + Junction 1 satisfied)
    state['signal'] == "SELL"       → SELL  (long-only: treat as exit signal)
    state['signal'] == "CLOSE"      → CLOSE (EMA crossover against current trend)
    everything else                 → HOLD  (incl. plain BUY = Junction 1 watch)
    has_data == False               → NO_DATA

score is always None. Vivek has no numeric scoring system. Do not fabricate one.

The full Vivek state dict is stored in meta so the Confluence layer can inspect:
    meta['plain_buy']    — True when a plain BUY (not confirmed) fired on the last bar
    meta['condition']    — current state machine integer: -1 / 0 / 1
    meta['trend']        — "BULLISH" / "BEARISH" / "NEUTRAL"
    meta['confirmed_buy']— bool: True if this is a Junction-2 entry
    (plus all other keys from get_vivek_state())
"""
from __future__ import annotations

from typing import Optional

import pandas as pd

from strategy.vivek_equity_tool import get_vivek_state
from strategies.strategy_types import StrategySignal

VERSION = "VIVEK_V1"
_DAYS = 220  # calendar days — needs 60+ trading days (SMA40 seeds at bar 39)


def get_vivek_signal(
    symbol: str,
    df: Optional[pd.DataFrame] = None,
) -> StrategySignal:
    """
    Compute the current VIVEK strategy signal for one symbol.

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
            strategy="VIVEK",
            version=VERSION,
            signal="NO_DATA",
        )

    state = get_vivek_state(df)

    if not state.get("has_data", False):
        return StrategySignal(
            symbol=symbol,
            strategy="VIVEK",
            version=VERSION,
            signal="NO_DATA",
        )

    raw_signal = state["signal"]

    # confirmed_buy is primary LB entry (Junction 2 + Junction 1 already done)
    if state.get("confirmed_buy"):
        signal = "BUY"
    elif raw_signal == "SELL":
        signal = "SELL"
    elif raw_signal == "CLOSE":
        signal = "CLOSE"
    else:
        # Includes plain BUY (Junction 1 only = watch) and all HOLD states
        signal = "HOLD"

    return StrategySignal(
        symbol=symbol,
        strategy="VIVEK",
        version=VERSION,
        signal=signal,
        score=None,  # never fabricated — Vivek has no numeric score
        indicators={
            "ema10": state["ema10"],
            "ema20": state["ema20"],
            "sma40": state["sma40"],
            "atr40": state["atr40"],
            "channel_upper": state["channel_upper"],
            "channel_lower": state["channel_lower"],
        },
        meta={
            "trend": state["trend"],
            "ema_alignment": state["ema_alignment"],
            "condition": state["condition"],
            "raw_signal": raw_signal,
            "plain_buy": raw_signal == "BUY" and not state.get("confirmed_buy"),
            "golden_cross": state["golden_cross"],
            "death_cross": state["death_cross"],
            "close_signal": state["close_signal"],
            "junction1": state["junction1"],
            "confirmed_buy": state["confirmed_buy"],
            "exit_conservative": state["exit_conservative"],
            "exit_aggressive": state["exit_aggressive"],
        },
    )
