"""
technical_arm.py — Arm A (existing technical screener), research-only replica.

This faithfully reproduces the technical scoring engine from ``main.score_technical``
(and its snapshot construction) so the backtest can compare the *existing* signal
against Kronos WITHOUT importing main.py (which pulls broker/network deps) and WITHOUT
touching any live module. Indicators come from the real ``technical.add_all`` and
thresholds from the real ``config.CRITERIA`` — so Arm A is the genuine screener logic.

Kept deliberately verbatim to the live logic; do not "improve" it here — its only job is
to be a fair, unchanged baseline.
"""

from typing import Dict, Optional, Tuple

import numpy as np
import pandas as pd

import technical  # Data-tier, pure pandas/numpy
from technical import crossover_detected
from config import CRITERIA

# A-priori selection threshold for the tech-only arm. NOT tuned on the validation set.
# ~ price>EMA21 (8) + EMA21>EMA50 (7) + RSI-in-zone (15) + a little ADX/MACD ≈ a real
# momentum setup. Fixed before looking at any results.
TECH_MIN_SCORE = 35.0


def build_snapshot(df_ind: pd.DataFrame, symbol: str = "") -> Optional[Dict]:
    """Build the indicator snapshot dict `s` from an add_all()-enriched frame.

    Mirrors main.analyze()'s `s = {...}` construction (last row). Returns None if the
    latest row lacks a usable close.
    """
    if df_ind is None or df_ind.empty:
        return None
    r = df_ind.iloc[-1]

    def safe(col):
        try:
            v = float(r[col])
            return None if pd.isna(v) else v
        except (KeyError, TypeError, ValueError):
            return None

    price = safe("Close")
    if price is None:
        return None

    return {
        "symbol": symbol,
        "price": round(price, 2),
        "ema21": safe("EMA21"),
        "ema50": safe("EMA50"),
        "ema200": safe("EMA200"),
        "rsi": safe("RSI") or 50,
        "adx": safe("ADX") or 0,
        "macd": safe("MACD") or 0,
        "macd_signal": safe("MACD_Signal") or 0,
        "macd_hist": safe("MACD_Hist") or 0,
        "vol_ratio": safe("Vol_Ratio") or 0,
        "bb_pct": safe("BB_Pct") or 0.5,
        "range52_pos": safe("Range52_Pos") or 0,
        "ema20_x_sma40": crossover_detected(df_ind, "EMA20", "SMA40", lookback=5),
    }


def score_technical(s: Dict, cfg: Dict = CRITERIA) -> Tuple[float, list, list]:
    """Verbatim replica of main.score_technical (0–~65 pts). Kept 1:1 with live logic."""
    score = 0
    reasons = []
    warnings = []

    price = s["price"]
    ema21 = s.get("ema21", 0) or 0
    ema50 = s.get("ema50", 0) or 0
    ema200 = s.get("ema200", 0) or 0
    rsi = s.get("rsi", 50)
    adx = s.get("adx", 0)
    macd = s.get("macd", 0)
    mhist = s.get("macd_hist", 0)
    msig = s.get("macd_signal", 0)
    vol_r = s.get("vol_ratio", 0)
    bb_p = s.get("bb_pct", 0.5)
    r52 = s.get("range52_pos", 0)

    # ── Moving Average Trend Alignment (max 20 pts) ──
    if price > ema21:
        score += 8
        reasons.append("Price above EMA21")
    else:
        warnings.append("Price below EMA21")
    if ema21 > ema50:
        score += 7
        reasons.append("EMA21 > EMA50")
    if price > ema200:
        score += 5
        reasons.append("Price above EMA200")
    else:
        warnings.append("Price below EMA200")

    # ── RSI Momentum Zone (max 15 pts) ──
    rsi_min = cfg["rsi_min"]
    rsi_max = cfg["rsi_max"]
    if rsi_min <= rsi <= rsi_max:
        score += 15
        reasons.append("RSI in momentum zone")
    elif rsi > rsi_max:
        warnings.append("RSI overbought")
    elif 35 <= rsi < rsi_min:
        score += 5
        warnings.append("RSI below momentum zone")
    else:
        warnings.append("RSI very weak/oversold")

    # ── ADX Trend Strength (max 10 pts) ──
    if adx >= cfg["adx_min"]:
        if adx >= 30:
            score += 10
            reasons.append("ADX strong trend")
        else:
            score += 7
            reasons.append("ADX trend forming")
    else:
        warnings.append("ADX sideways/choppy")

    # ── MACD Signal (max 8 pts) ──
    if macd > msig and mhist > 0:
        score += 8
        reasons.append("MACD bullish")
    elif macd > msig:
        score += 4
        reasons.append("MACD above signal")
    elif mhist > 0:
        score += 2
        warnings.append("MACD hist positive, MACD below signal")
    else:
        warnings.append("MACD below signal")

    # ── Volume Breakout (max 7 pts) ──
    vol_mult = cfg["volume_multiplier"]
    if vol_r >= vol_mult * 1.5:
        score += 7
        reasons.append("Very strong volume")
    elif vol_r >= vol_mult:
        score += 5
        reasons.append("Breakout volume")
    elif vol_r >= 1.0:
        score += 2
    else:
        warnings.append("Below-average volume")

    # ── EMA20 x SMA40 fresh signal bonus (max 5 pts) ──
    if s.get("ema20_x_sma40"):
        score += 5
        reasons.append("EMA20 crossed above SMA40")

    # ── Bollinger / 52W context (no score) ──
    if bb_p > 0.8:
        warnings.append("Near upper BB")
    elif bb_p < 0.3:
        warnings.append("Near lower BB")
    if r52 >= 0.70:
        reasons.append("Leadership 52W position")
    elif r52 < 0.40:
        warnings.append("Near 52W low")

    return float(score), reasons, warnings


def technical_score_for_window(win: pd.DataFrame, symbol: str = "") -> Optional[float]:
    """Point-in-time technical score for a lookback window (uses only bars in `win`).

    `win` must have OHLCV columns Open/High/Low/Close/Volume. Returns the 0–~65 score, or
    None if indicators can't be computed.
    """
    if win is None or len(win) < 60:
        return None
    df = win.copy()
    # add_all needs title-case OHLCV columns.
    ren = {}
    for c in df.columns:
        lc = str(c).lower()
        if lc in ("open", "high", "low", "close", "volume"):
            ren[c] = lc.capitalize()
    df = df.rename(columns=ren)
    try:
        df_ind = technical.add_all(df, CRITERIA)
    except Exception:
        return None
    snap = build_snapshot(df_ind, symbol)
    if snap is None:
        return None
    score, _, _ = score_technical(snap, CRITERIA)
    return score
