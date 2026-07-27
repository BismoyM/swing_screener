# ─────────────────────────────────────────────────────────────
# regime.py — Nifty 50 market regime classifier
#
# Classifies the current market environment as BULL / SIDEWAYS / BEAR
# using 4 objective signals on Nifty price data.
#
# Effects on screening:
#   BULL     — no change to thresholds or position size (normal mode)
#   SIDEWAYS — raise MIN_SCORE by +8, reduce position size to 75%
#   BEAR     — raise MIN_SCORE by +20, reduce position size to 50%
# ─────────────────────────────────────────────────────────────

import pandas as pd
import numpy as np


# Config: what each regime does to the screener
_REGIME_CFG = {
    'BULL':     {'min_score_adj': 0,   'position_size_pct': 100,
                 'color': '#27ae60', 'emoji': 'o'},
    'SIDEWAYS': {'min_score_adj': 8,   'position_size_pct': 75,
                 'color': '#f39c12', 'emoji': '~'},
    'BEAR':     {'min_score_adj': 20,  'position_size_pct': 50,
                 'color': '#e74c3c', 'emoji': 'x'},
    'UNKNOWN':  {'min_score_adj': 5,   'position_size_pct': 75,
                 'color': '#7f8c8d', 'emoji': '?'},
}


def detect_regime(nifty_df) -> dict:
    """
    Multi-signal market regime classifier using Nifty 50 daily OHLCV.

    Scoring model:
      Signal 1 — EMA200 distance (structural position):
        price > EMA200 by ≥5%  → +3 (strong bull)
        price > EMA200          → +1
        price < EMA200 by ≤5%  → −2
        price < EMA200 by >5%  → −3 (structural bear)

      Signal 2 — EMA21/50 trend alignment:
        price > EMA21 > EMA50   → +2 (uptrend aligned)
        price < EMA21 < EMA50   → −2 (downtrend aligned)
        mixed                   →  0

      Signal 3 — Nifty RSI(14) momentum:
        RSI > 58                → +1 (bullish momentum)
        RSI < 42                → −1 (bearish momentum)
        42–58                   →  0 (neutral)

      Signal 4 — 52-week range position:
        top 60% of range        → +1 (leadership)
        bottom 35% of range     → −1 (weakness)

    Classification thresholds:
      score ≥ 3  → BULL     (normal screening, full size)
      score ≥ 0  → SIDEWAYS (raise bar +8, size 75%)
      score < 0  → BEAR     (raise bar +20, size 50%)

    Returns dict with: label, score, description, signals,
                       min_score_adj, position_size_pct, color, emoji,
                       nifty_price, nifty_ema200, nifty_rsi, nifty_range_pos
    """
    if nifty_df is None or len(nifty_df) < 50:
        return _unknown_regime("Insufficient Nifty data (<50 bars)")

    try:
        close = nifty_df['Close']
        price = float(close.iloc[-1])

        # EMA21, EMA50, EMA200 — recompute fresh so regime.py is self-contained
        e21  = float(close.ewm(span=21,  adjust=False).mean().iloc[-1])
        e50  = float(close.ewm(span=50,  adjust=False).mean().iloc[-1])
        e200 = float(close.ewm(span=200, adjust=False).mean().iloc[-1])

        # RSI(14) on Nifty
        delta     = close.diff()
        gain      = delta.clip(lower=0).rolling(14).mean()
        loss      = (-delta.clip(upper=0)).rolling(14).mean()
        rs_series = gain / loss.replace(0, np.nan)
        rsi_val   = (100 - 100 / (1 + rs_series)).iloc[-1]
        rsi       = float(rsi_val) if not pd.isna(rsi_val) else 50.0

        # 52-week range position — use available history if < 252 bars
        lookback = min(252, len(close))
        h52      = float(close.rolling(lookback).max().iloc[-1])
        l52      = float(close.rolling(lookback).min().iloc[-1])
        rng      = h52 - l52
        range_pos = (price - l52) / rng if rng > 0 else 0.5

        score   = 0
        signals = []

        # ── Signal 1: EMA200 structural position ─────────────
        ema200_pct = (price - e200) / e200 * 100
        if ema200_pct >= 5.0:
            score += 3
            signals.append(f"Nifty {ema200_pct:+.1f}% vs EMA200 — structural bull (+3)")
        elif ema200_pct >= 0:
            score += 1
            signals.append(f"Nifty {ema200_pct:+.1f}% vs EMA200 — above support (+1)")
        elif ema200_pct >= -5.0:
            score -= 2
            signals.append(f"Nifty {ema200_pct:+.1f}% vs EMA200 — below support (−2)")
        else:
            score -= 3
            signals.append(f"Nifty {ema200_pct:+.1f}% vs EMA200 — structural bear (−3)")

        # ── Signal 2: EMA21/50 trend alignment ───────────────
        if price > e21 and e21 > e50:
            score += 2
            signals.append(f"Price > EMA21 > EMA50 — uptrend aligned (+2)")
        elif price < e21 and e21 < e50:
            score -= 2
            signals.append(f"Price < EMA21 < EMA50 — downtrend aligned (−2)")
        else:
            signals.append(f"EMA21/EMA50 mixed — sideways / transition (0)")

        # ── Signal 3: RSI(14) momentum ────────────────────────
        if rsi > 58:
            score += 1
            signals.append(f"Nifty RSI {rsi:.0f} — above 58, momentum positive (+1)")
        elif rsi < 42:
            score -= 1
            signals.append(f"Nifty RSI {rsi:.0f} — below 42, momentum negative (−1)")
        else:
            signals.append(f"Nifty RSI {rsi:.0f} — neutral zone (0)")

        # ── Signal 4: 52W range position ─────────────────────
        if range_pos >= 0.60:
            score += 1
            signals.append(f"Nifty at {range_pos:.0%} of 52W range — near highs (+1)")
        elif range_pos < 0.35:
            score -= 1
            signals.append(f"Nifty at {range_pos:.0%} of 52W range — near lows (−1)")
        else:
            signals.append(f"Nifty at {range_pos:.0%} of 52W range — mid range (0)")

        # ── Classify ──────────────────────────────────────────
        if score >= 3:
            label = 'BULL'
            desc  = "All setups valid. Normal position sizing."
        elif score >= 0:
            label = 'SIDEWAYS'
            desc  = "Prefer high-RS stocks only. Raising bar +8pts. Size: 75%."
        else:
            label = 'BEAR'
            desc  = "Avoid new swing entries. Raising bar +20pts. Size: 50%."

        cfg = _REGIME_CFG[label]
        return {
            'label':             label,
            'score':             score,
            'description':       desc,
            'signals':           signals,
            'min_score_adj':     cfg['min_score_adj'],
            'position_size_pct': cfg['position_size_pct'],
            'color':             cfg['color'],
            'emoji':             cfg['emoji'],
            'nifty_price':       round(price, 1),
            'nifty_ema200':      round(e200, 1),
            'nifty_rsi':         round(rsi, 1),
            'nifty_range_pos':   round(range_pos, 2),
        }

    except Exception as exc:
        return _unknown_regime(str(exc))


def _unknown_regime(reason: str = "") -> dict:
    cfg = _REGIME_CFG['UNKNOWN']
    return {
        'label':             'UNKNOWN',
        'score':             0,
        'description':       f"Regime detection failed ({reason}) — treating as SIDEWAYS",
        'signals':           [],
        'min_score_adj':     cfg['min_score_adj'],
        'position_size_pct': cfg['position_size_pct'],
        'color':             cfg['color'],
        'emoji':             cfg['emoji'],
        'nifty_price':       None,
        'nifty_ema200':      None,
        'nifty_rsi':         None,
        'nifty_range_pos':   None,
    }
