# ─────────────────────────────────────────────────────────────
# patterns.py — Phase 5: Candlestick and breakout pattern detection
# Returns a list of detected pattern names for display and filtering.
# ─────────────────────────────────────────────────────────────

import pandas as pd


# Human-readable labels for each pattern key
PATTERN_LABELS = {
    'hammer':            'Hammer',
    'bullish_engulfing': 'Bullish Engulfing',
    'inside_bar':        'Inside Bar',
    'nr7':               'NR7 (tightest range)',
    'breakout_52w':      '52W High Breakout',
    'breakout_20d':      '20D Resistance Break',
}


def detect_patterns(df: pd.DataFrame) -> list:
    """
    Detect candlestick and breakout patterns from daily OHLCV data.

    Checks the most recent bar against prior bars.
    Returns a list of pattern key strings (e.g. ['hammer', 'nr7']).
    Empty list if none found or insufficient data.

    Patterns:
      hammer            — small body, long lower wick (≥2× body), tiny upper wick
      bullish_engulfing — today's green body fully engulfs yesterday's red body
      inside_bar        — today's H/L range is inside yesterday's range (compression)
      nr7               — today is the narrowest-range bar of the last 7 (coiling)
      breakout_52w      — price within 1% of its 52-week high
      breakout_20d      — price within 1% of its 20-day high (resistance zone)
    """
    if df is None or len(df) < 20:
        return []

    patterns = []

    try:
        o     = float(df['Open'].iloc[-1])
        h     = float(df['High'].iloc[-1])
        l     = float(df['Low'].iloc[-1])
        c     = float(df['Close'].iloc[-1])

        prev_o = float(df['Open'].iloc[-2])
        prev_h = float(df['High'].iloc[-2])
        prev_l = float(df['Low'].iloc[-2])
        prev_c = float(df['Close'].iloc[-2])

        body       = abs(c - o)
        full_range = h - l

        # ── Hammer ────────────────────────────────────────────
        # Green candle, small body, long lower wick (≥2×), tiny upper wick (≤30% of body)
        if full_range > 0 and body > 0 and c > o:
            lower_wick = min(o, c) - l
            upper_wick = h - max(o, c)
            if lower_wick >= 2 * body and upper_wick <= 0.3 * body:
                patterns.append('hammer')

        # ── Bullish Engulfing ─────────────────────────────────
        # Yesterday bearish, today bullish, today's body engulfs yesterday's body
        if prev_c < prev_o and c > o:
            if o <= prev_c and c >= prev_o:
                patterns.append('bullish_engulfing')

        # ── Inside Bar ───────────────────────────────────────
        # Today's H < yesterday's H AND today's L > yesterday's L (price coiling)
        if h < prev_h and l > prev_l:
            patterns.append('inside_bar')

        # ── NR7 — Narrowest Range in 7 bars ──────────────────
        if len(df) >= 7:
            ranges = (df['High'].iloc[-7:] - df['Low'].iloc[-7:]).values
            if full_range > 0 and full_range == ranges.min():
                patterns.append('nr7')

        # ── 52W High Breakout ─────────────────────────────────
        lookback = min(252, len(df))
        high_52w = float(df['High'].rolling(lookback).max().iloc[-1])
        if high_52w > 0 and (high_52w - c) / high_52w <= 0.01:
            patterns.append('breakout_52w')

        # ── 20D Resistance Breakout ───────────────────────────
        if len(df) >= 20:
            high_20d = float(df['High'].iloc[-20:].max())
            # Only flag as breakout if today's close is near the high but not 52W
            if high_20d > 0 and (high_20d - c) / high_20d <= 0.01 and 'breakout_52w' not in patterns:
                patterns.append('breakout_20d')

    except Exception:
        pass

    return patterns


def pattern_display(patterns: list) -> str:
    """Returns a short display string for the report, e.g. '🔨 Hammer  📊 NR7'"""
    if not patterns:
        return ''
    icons = {
        'hammer':            '🔨',
        'bullish_engulfing': '🕯',
        'inside_bar':        '📦',
        'nr7':               '📊',
        'breakout_52w':      '🚀',
        'breakout_20d':      '⚡',
    }
    return '  '.join(
        f"{icons.get(p, '•')} {PATTERN_LABELS.get(p, p)}"
        for p in patterns
    )
