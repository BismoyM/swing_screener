"""
daily_engine.vivek_adapter — read-only VIVEK strategy state per symbol.

VIVEK is the PRIMARY strategy and must never be modified or have its behaviour
changed. This adapter evaluates VIVEK **read-only** using the exact same strategy
primitives the paper runner uses (``strategy.vivek_equity_tool.get_vivek_state``),
so the engine reproduces VIVEK's decision WITHOUT placing any paper/broker order.

State vocabulary (from ``vivek_equity_tool``):
    CONFIRMED_BUY  — two-junction entry (the only ENTRY-qualifying state)
    BUY            — Junction-1 only ⇒ watch, not action
    HOLD           — no actionable setup
    SELL / CLOSE / EXIT_CONSERVATIVE / EXIT_AGGRESSIVE — bearish / exit
    NO_DATA        — insufficient history
"""
from __future__ import annotations

import datetime as _dt
from typing import Optional

import pandas as pd

from strategy.vivek_equity_tool import (  # noqa: F401  (SIG_* re-exported for callers)
    SIG_BUY,
    SIG_CLOSE,
    SIG_CONFIRMED_BUY,
    SIG_EXIT_AGG,
    SIG_EXIT_CONS,
    SIG_HOLD,
    SIG_SELL,
    get_vivek_state,
)

NO_DATA = "NO_DATA"
_EXIT_STATES = (SIG_SELL, SIG_CLOSE, SIG_EXIT_CONS, SIG_EXIT_AGG)


def _resolve_state(state: dict) -> str:
    """
    Mirror of ``vivek_paper_runner._resolve_state`` — kept inline (identical logic)
    to avoid importing the paper-trading engine and to guarantee VIVEK behaviour is
    reproduced, never altered.
    """
    raw_signal = str((state or {}).get("signal") or SIG_HOLD).upper()
    if state.get("confirmed_buy"):
        return SIG_CONFIRMED_BUY
    if raw_signal in (SIG_SELL, SIG_CLOSE):
        return raw_signal
    if state.get("exit_conservative"):
        return SIG_EXIT_CONS
    if state.get("exit_aggressive"):
        return SIG_EXIT_AGG
    return raw_signal


def _drop_incomplete_today(df: pd.DataFrame) -> pd.DataFrame:
    """Evaluate closed bars only — strip today's in-progress candle (as the runner does)."""
    today = _dt.date.today().isoformat()
    try:
        if "date" in df.columns:
            return df[df["date"].astype(str) < today]
        if hasattr(df.index, "date"):
            return df[df.index.date.astype("str") < today]
    except Exception:
        return df
    return df


def vivek_state(df: Optional[pd.DataFrame]) -> str:
    """Return VIVEK's resolved state for one OHLCV frame (read-only)."""
    if df is None or len(df) < 40:
        return NO_DATA
    closed = _drop_incomplete_today(df)
    if closed is None or len(closed) < 40:
        return NO_DATA
    try:
        state = get_vivek_state(closed)
    except Exception:
        return NO_DATA
    if not state.get("has_data", False):
        return NO_DATA
    return _resolve_state(state)


def is_vivek_candidate(state: str) -> bool:
    """A VIVEK candidate = an actionable long setup (confirmed entry or Junction-1 watch)."""
    return state in (SIG_CONFIRMED_BUY, SIG_BUY)


def is_vivek_entry(state: str) -> bool:
    """Only CONFIRMED_BUY earns ENTRY consideration (matches ``_is_entry_signal``)."""
    return state == SIG_CONFIRMED_BUY
