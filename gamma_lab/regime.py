#!/usr/bin/env python3
"""
gamma_lab/regime.py — market-cycle filter for the Gamma backtest.

RESEARCH TIER. Isolated from production.

The source description names market-cycle alignment as the component it was
missing, and mentions Supertrend as one possible way to express it. It does
NOT give Supertrend settings, nor define what "aligned" means for an option
trade. Both are [OPERATIONAL] choices made here:

    aligned CALL trade  -> broad market NOT in a downtrend
    aligned PUT  trade  -> broad market NOT in an uptrend

The repository has no Supertrend implementation anywhere (verified), so one is
written here rather than imported. It is a standard ATR-band Supertrend.

NO-LOOK-AHEAD: the regime for date D is computed from bars <= D and is only
ever consumed by a trade entered at D+1.
"""
from __future__ import annotations

from typing import Dict, Optional

import numpy as np
import pandas as pd


def atr(df: pd.DataFrame, period: int = 10) -> pd.Series:
    """Wilder ATR on an OHLC frame."""
    h, l, c = df["high"], df["low"], df["close"]
    pc = c.shift(1)
    tr = pd.concat([(h - l).abs(), (h - pc).abs(), (l - pc).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1.0 / period, adjust=False, min_periods=period).mean()


def supertrend(df: pd.DataFrame, period: int = 10, mult: float = 3.0) -> pd.DataFrame:
    """Standard Supertrend.

    Returns a frame with ``st`` (line) and ``dir`` (+1 uptrend, -1 downtrend).
    Bands are computed causally: band_t depends only on bars <= t.
    """
    d = df.copy()
    a = atr(d, period)
    hl2 = (d["high"] + d["low"]) / 2.0
    upper = hl2 + mult * a
    lower = hl2 - mult * a

    n = len(d)
    fu = np.full(n, np.nan)
    fl = np.full(n, np.nan)
    dirn = np.zeros(n, dtype=int)
    close = d["close"].values

    for i in range(n):
        if i == 0 or not np.isfinite(upper.iloc[i]) or not np.isfinite(lower.iloc[i]):
            fu[i] = upper.iloc[i] if np.isfinite(upper.iloc[i]) else np.nan
            fl[i] = lower.iloc[i] if np.isfinite(lower.iloc[i]) else np.nan
            dirn[i] = 1
            continue
        prev_fu = fu[i - 1] if np.isfinite(fu[i - 1]) else upper.iloc[i]
        prev_fl = fl[i - 1] if np.isfinite(fl[i - 1]) else lower.iloc[i]
        fu[i] = (upper.iloc[i] if (upper.iloc[i] < prev_fu or close[i - 1] > prev_fu)
                 else prev_fu)
        fl[i] = (lower.iloc[i] if (lower.iloc[i] > prev_fl or close[i - 1] < prev_fl)
                 else prev_fl)
        if close[i] > fu[i]:
            dirn[i] = 1
        elif close[i] < fl[i]:
            dirn[i] = -1
        else:
            dirn[i] = dirn[i - 1]

    st = np.where(dirn == 1, fl, fu)
    out = pd.DataFrame({"st": st, "dir": dirn}, index=d.index)
    return out


def classify(df: pd.DataFrame, period: int = 10, mult: float = 3.0,
             ema_fast: int = 21, ema_slow: int = 50) -> pd.DataFrame:
    """Per-bar regime label for a broad-market OHLC frame.

    BULL     Supertrend up   and fast EMA above slow EMA
    BEAR     Supertrend down and fast EMA below slow EMA
    SIDEWAYS anything else (the two disagree)

    Combining Supertrend with an EMA stack keeps a single whipsawed Supertrend
    flip from relabelling a whole period; SIDEWAYS is the honest bucket for
    "the two measures disagree" rather than a third independent test.
    """
    d = df.copy().reset_index(drop=True)
    st = supertrend(d, period, mult)
    d["st_dir"] = st["dir"].values
    d["ema_f"] = d["close"].ewm(span=ema_fast, adjust=False).mean()
    d["ema_s"] = d["close"].ewm(span=ema_slow, adjust=False).mean()
    up = (d["st_dir"] == 1) & (d["ema_f"] > d["ema_s"])
    dn = (d["st_dir"] == -1) & (d["ema_f"] < d["ema_s"])
    d["regime"] = np.where(up, "BULL", np.where(dn, "BEAR", "SIDEWAYS"))
    return d[["trade_date", "close", "st_dir", "regime"]]


def build_regime_map(und_panel: pd.DataFrame, symbol: str = "NIFTY",
                     period: int = 10, mult: float = 3.0) -> Dict[str, str]:
    """date -> regime label, derived from one broad-market symbol."""
    d = und_panel[und_panel["symbol"] == symbol].sort_values("trade_date")
    if d.empty:
        return {}
    lab = classify(d, period, mult)
    return dict(zip(lab["trade_date"], lab["regime"]))


def aligned(regime: Optional[str], option_type: str) -> bool:
    """Is a directional option trade aligned with the broad market?

    [OPERATIONAL] Permissive by construction: a CALL is blocked only in an
    outright BEAR tape and a PUT only in an outright BULL tape. SIDEWAYS
    permits both, because forcing a third rule the source never described
    would be inventing strategy, not implementing it.
    """
    if not regime or regime == "UNKNOWN":
        return True
    if option_type == "CE":
        return regime != "BEAR"
    return regime != "BULL"
