#!/usr/bin/env python3
"""
gamma_lab/signals.py — support/resistance, OI walls and the Gamma setup.

RESEARCH TIER. Isolated from production.

NO-LOOK-AHEAD CONTRACT
----------------------
Every function here takes history *up to and including* a decision date D and
may use nothing later. Two specific traps are handled explicitly:

1. FRACTAL PIVOT CONFIRMATION LAG. A swing high at bar i is only recognisable
   once k bars to its RIGHT exist. Naively scanning a window and calling bar i
   a pivot on day i leaks k bars of the future. ``swing_levels`` therefore only
   emits pivots whose confirmation bar (i+k) is <= the decision bar. This is
   the single most common way S/R backtests cheat.

2. OI/VOLUME PUBLICATION LAG. Bhavcopy OI for day D is published after the
   close of D. It can never inform a trade executed during D. The backtester
   enforces entry on D+1; this module only ever reads rows dated <= D.
"""
from __future__ import annotations

from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

from config import GammaConfig


# ── support / resistance ───────────────────────────────────────────────────
def swing_levels(high: Sequence[float], low: Sequence[float], k: int
                 ) -> Tuple[List[int], List[int]]:
    """Indices of CONFIRMED fractal swing highs and lows.

    A bar i is a swing high when its high is the maximum of [i-k, i+k]. It is
    only *knowable* at bar i+k. Callers must treat index i as available no
    earlier than i+k; ``levels_asof`` enforces that.
    """
    h = np.asarray(high, dtype=float)
    l = np.asarray(low, dtype=float)
    n = len(h)
    highs: List[int] = []
    lows: List[int] = []
    if n < 2 * k + 1:
        return highs, lows
    for i in range(k, n - k):
        w_h = h[i - k:i + k + 1]
        w_l = l[i - k:i + k + 1]
        if np.isfinite(h[i]) and h[i] == np.nanmax(w_h):
            highs.append(i)
        if np.isfinite(l[i]) and l[i] == np.nanmin(w_l):
            lows.append(i)
    return highs, lows


def _cluster(values: Sequence[float], tol_pct: float) -> List[Dict]:
    """Merge nearby level candidates; 'touches' counts merged members."""
    vals = sorted(float(v) for v in values if np.isfinite(v) and v > 0)
    out: List[Dict] = []
    for v in vals:
        if out and abs(v - out[-1]["level"]) / out[-1]["level"] * 100.0 <= tol_pct:
            c = out[-1]
            c["_sum"] += v
            c["touches"] += 1
            c["level"] = c["_sum"] / c["touches"]
        else:
            out.append({"level": v, "touches": 1, "_sum": v})
    for c in out:
        c.pop("_sum", None)
    return out


def levels_asof(und: pd.DataFrame, idx: int, cfg: GammaConfig) -> Dict:
    """Support/resistance visible at bar ``idx`` of one symbol's OHLC frame.

    ``und`` must be sorted ascending by trade_date. Only bars <= idx are read,
    and only pivots confirmed at or before idx are used.
    """
    lo = max(0, idx - cfg.level_lookback + 1)
    win = und.iloc[lo:idx + 1]
    if len(win) < 2 * cfg.pivot_k + 3:
        return {"support": [], "resistance": [], "spot": None}

    k = cfg.pivot_k
    hi_i, lo_i = swing_levels(win["high"].values, win["low"].values, k)
    last = len(win) - 1
    # Confirmation lag: a pivot at j is only known at j+k.
    hi_i = [j for j in hi_i if j + k <= last]
    lo_i = [j for j in lo_i if j + k <= last]

    spot = float(win["close"].iloc[-1])
    if not np.isfinite(spot) or spot <= 0:
        return {"support": [], "resistance": [], "spot": None}

    res_c = _cluster([win["high"].values[j] for j in hi_i], cfg.level_cluster_pct)
    sup_c = _cluster([win["low"].values[j] for j in lo_i], cfg.level_cluster_pct)

    def _keep(cands, side):
        out = []
        for c in cands:
            lv = c["level"]
            dist = (lv - spot) / spot * 100.0
            if abs(dist) > cfg.level_band_pct:
                continue
            if c["touches"] < cfg.level_min_touches:
                continue
            if side == "resistance" and dist < 0:
                continue
            if side == "support" and dist > 0:
                continue
            out.append({"level": lv, "touches": c["touches"],
                        "dist_pct": dist})
        return sorted(out, key=lambda x: abs(x["dist_pct"]))

    return {"support": _keep(sup_c, "support"),
            "resistance": _keep(res_c, "resistance"),
            "spot": spot}


# ── OI walls ───────────────────────────────────────────────────────────────
def oi_walls(chain: pd.DataFrame, option_type: str, cfg: GammaConfig,
             around: Optional[float] = None,
             oi_col: str = "oi_prev") -> List[Dict]:
    """Strikes whose OI is a wall relative to the chain median.

    ``chain`` is one symbol/expiry/day slice with columns strike, option_type,
    oi_lots, oi_prev, volume_lots, close. ``around`` restricts the search to
    strikes within ``wall_search_pct`` of a price level, implementing the
    source's "the important OI can be around the level, not necessarily one
    strike".

    WHY ``oi_col`` DEFAULTS TO ``oi_prev``
    --------------------------------------
    The wall must be identified from the PREVIOUS session's OI, and the
    unwinding then observed on the current session. Ranking walls by the
    current day's OI is self-contradictory: a strike that has just shed 30% of
    its OI is, by construction, less likely to still be the largest strike, so
    the wall test and the unwind test fight each other and almost nothing
    passes. Identify the wall at D-1, observe it unwinding at D. Both readings
    use only past data; this one is simply the coherent one.
    """
    ch = chain[chain["option_type"] == option_type]
    col = oi_col if oi_col in ch.columns else "oi_lots"
    ch = ch[ch[col] > 0]
    if ch.empty:
        return []

    # REFERENCE POPULATION (audit finding 7).
    # The median must be taken over a comparable, ex-ante population. Taking it
    # over EVERY listed strike drags the denominator down with far-OTM strikes
    # that carry almost no OI, so an ordinary near-the-money strike looks like a
    # 6x wall. Restrict the reference set to the +/- ``chain_width`` strikes
    # nearest the money, which is the only part of the chain a wall could
    # plausibly be in. ``around`` (the price level) is used when supplied so the
    # comparison is local to the level the source cares about.
    ref = ch
    centre = around if (around is not None and around > 0) else None
    if centre is None:
        atm = ch["strike"].sub(ch["strike"].median()).abs().idxmin()
        centre = float(ch.loc[atm, "strike"])
    if cfg.chain_width and cfg.chain_width > 0:
        order = (ch["strike"] - centre).abs().sort_values().index
        ref = ch.loc[order[: int(cfg.chain_width) * 2 + 1]]
    if ref.empty:
        return []

    med = float(np.nanmedian(ref[col].values))
    if not np.isfinite(med) or med <= 0:
        return []
    out = []
    for _, r in ch.iterrows():
        strike = float(r["strike"])
        if around is not None and around > 0:
            if abs(strike - around) / around * 100.0 > cfg.wall_search_pct:
                continue
        base = float(r[col])
        ratio = base / med
        if ratio >= cfg.wall_ratio:
            out.append({
                "strike": strike,
                "oi_lots": float(r.get("oi_lots") or 0.0),
                "oi_ref": base,
                "ratio": ratio,
                "volume_lots": float(r.get("volume_lots") or 0.0),
                "close": float(r.get("close") or 0.0),
            })
    return sorted(out, key=lambda x: -x["oi_ref"])


# ── confirmation triad ─────────────────────────────────────────────────────
def confirm_oi_decline(oi_today: float, oi_prev: float,
                       cfg: GammaConfig) -> Tuple[bool, float]:
    """OI must be UNWINDING: today's OI below the previous day's by >= threshold."""
    if not (np.isfinite(oi_today) and np.isfinite(oi_prev)) or oi_prev <= 0:
        return False, 0.0
    change = (oi_today - oi_prev) / oi_prev * 100.0
    return (change <= -cfg.oi_decline_pct), change


def confirm_volume(vol_today: float, vol_hist: Sequence[float],
                   cfg: GammaConfig) -> Tuple[bool, float]:
    """Volume must be abnormal vs the contract's own recent mean.

    Takes the RAW prior-volume observations. At least 3 are required so a
    single quiet session cannot define "normal".
    """
    hist = [v for v in vol_hist if np.isfinite(v)]
    if not np.isfinite(vol_today) or len(hist) < 3:
        return False, 0.0
    return confirm_volume_vs_baseline(vol_today, float(np.mean(hist)), cfg)


def confirm_volume_vs_baseline(vol_today: float, baseline: float,
                               cfg: GammaConfig) -> Tuple[bool, float]:
    """Same test against an already-computed baseline mean.

    The backtester precomputes the baseline as a rolling mean of the
    contract's prior sessions (``min_periods=3``, shifted by one bar), so the
    "at least 3 observations" requirement is satisfied upstream and the raw
    history does not have to be carried around per candidate.
    """
    if not np.isfinite(vol_today) or not np.isfinite(baseline):
        return False, 0.0
    if baseline <= 0:
        return (vol_today > 0), (float("inf") if vol_today > 0 else 0.0)
    mult = vol_today / baseline
    return (mult >= cfg.volume_mult), mult


def confirm_price(spot_today: float, spot_prev: float, direction: str,
                  cfg: GammaConfig) -> Tuple[bool, float]:
    """Underlying must move in the direction implied by the setup.

    CALL setup (resistance): price pushing UP through the wall.
    PUT  setup (support):    price pushing DOWN through the wall.
    """
    if not (np.isfinite(spot_today) and np.isfinite(spot_prev)) or spot_prev <= 0:
        return False, 0.0
    move = (spot_today - spot_prev) / spot_prev * 100.0
    if direction == "CE":
        return (move >= cfg.price_move_pct), move
    return (move <= -cfg.price_move_pct), move


# ── option swing-low stop ──────────────────────────────────────────────────
def option_swing_low(series: pd.DataFrame, cfg: GammaConfig) -> Optional[float]:
    """Previous confirmed swing low on the OPTION's own chart.

    ``series`` is the contract's own history strictly BEFORE the entry bar,
    ascending. Returns the most recent confirmed fractal low, else the plain
    minimum low of the lookback window.
    """
    if series is None or series.empty:
        return None
    win = series.tail(cfg.stop_swing_lookback)
    if len(win) < 2 * cfg.stop_swing_k + 1:
        lows = win["low"].dropna()
        return float(lows.min()) if len(lows) else None
    _, lo_i = swing_levels(win["high"].values, win["low"].values, cfg.stop_swing_k)
    last = len(win) - 1
    lo_i = [j for j in lo_i if j + cfg.stop_swing_k <= last]
    if lo_i:
        return float(win["low"].values[lo_i[-1]])
    lows = win["low"].dropna()
    return float(lows.min()) if len(lows) else None
