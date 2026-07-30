# ─────────────────────────────────────────────────────────────
# patterns.py — Phase 5: Candlestick and breakout pattern detection
# Returns a list of detected pattern names for display and filtering.
# ─────────────────────────────────────────────────────────────

import pandas as pd


# Human-readable labels for each pattern key
PATTERN_LABELS = {
    'hammer':               'Hammer',
    'bullish_engulfing':    'Bullish Engulfing',
    'inside_bar':           'Inside Bar',
    'nr7':                  'NR7 (tightest range)',
    'breakout_52w':         '52W High Breakout',
    'breakout_20d':         '20D Resistance Break',
    'shooting_star':        'Shooting Star ⚠',
    'doji':                 'Doji',
    'dragonfly_doji':       'Dragonfly Doji',
    'morning_star':         'Morning Star',
    'three_white_soldiers': 'Three White Soldiers',
    'bullish_harami':       'Bullish Harami',
    'piercing_line':        'Piercing Line',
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
      shooting_star     — red candle, long upper wick (≥2× body), tiny lower wick (bearish warning)
      doji              — body ≤ 5% of range (indecision)
      dragonfly_doji    — doji with long lower wick, no upper wick (bullish at support)
      morning_star      — 3-bar bullish reversal (bear, small body, strong bull)
      three_white_soldiers — 3 rising bullish bars, each opening inside prior body
      bullish_harami    — small green bar contained inside a prior large red bar
      piercing_line     — bull bar opens below prior low, closes above prior body midpoint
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
        lower_wick = min(o, c) - l
        upper_wick = h - max(o, c)

        # ── Hammer ────────────────────────────────────────────
        # Green candle, small body, long lower wick (≥2×), tiny upper wick (≤30% of body)
        if full_range > 0 and body > 0 and c > o:
            if lower_wick >= 2 * body and upper_wick <= 0.3 * body:
                patterns.append('hammer')

        # ── Shooting Star ─────────────────────────────────────
        # Red candle, long upper wick (≥2× body), tiny lower wick (≤20% of body) — bearish warning
        if full_range > 0 and body > 0 and c < o:
            if upper_wick >= 2 * body and lower_wick <= 0.2 * body:
                patterns.append('shooting_star')

        # ── Doji — indecision (body ≤ 5% of range) ────────────
        is_doji = full_range > 0 and (body / full_range) <= 0.05
        if is_doji:
            # ── Dragonfly Doji — bullish at support (long lower wick, no upper wick)
            if lower_wick >= 0.80 * full_range and upper_wick <= 0.05 * full_range:
                patterns.append('dragonfly_doji')
            else:
                patterns.append('doji')

        # ── Bullish Engulfing ─────────────────────────────────
        # Yesterday bearish, today bullish, today's body engulfs yesterday's body
        if prev_c < prev_o and c > o:
            if o <= prev_c and c >= prev_o:
                patterns.append('bullish_engulfing')

        # ── Bullish Harami — small green bar inside a prior large red bar ──
        # Prior bar bearish (large body), today bullish with body contained inside prior body
        prev_body = abs(prev_c - prev_o)
        if prev_c < prev_o and c > o and prev_body > 0:
            if o >= prev_c and c <= prev_o and body < prev_body:
                patterns.append('bullish_harami')

        # ── Piercing Line — strong bullish reversal ───────────
        # Prior bar bearish, today opens below prior low, closes above midpoint of prior body
        if prev_c < prev_o and c > o:
            prev_mid = (prev_o + prev_c) / 2
            if o < prev_l and c > prev_mid and c < prev_o:
                patterns.append('piercing_line')

        # ── Morning Star — 3-bar bullish reversal ─────────────
        if len(df) >= 3:
            p2_o = float(df['Open'].iloc[-3])
            p2_c = float(df['Close'].iloc[-3])
            p2_body = abs(p2_c - p2_o)
            prev_body_2 = abs(prev_c - prev_o)
            # bar[-3] bearish, bar[-2] small body, bar[-1] bullish closing above bar[-3] body midpoint
            if p2_c < p2_o and p2_body > 0 and c > o:
                small_middle = prev_body_2 <= 0.30 * p2_body
                p2_mid = (p2_o + p2_c) / 2
                if small_middle and c > p2_mid:
                    patterns.append('morning_star')

        # ── Three White Soldiers — 3 rising bullish bars ──────
        if len(df) >= 3:
            b3_o = float(df['Open'].iloc[-3]); b3_c = float(df['Close'].iloc[-3])
            b2_o = prev_o;                     b2_c = prev_c
            b1_o = o;                          b1_c = c
            all_bull = b3_c > b3_o and b2_c > b2_o and b1_c > b1_o
            rising   = b2_c > b3_c and b1_c > b2_c
            # each bar opens within the prior bar's (bullish) body
            open_in_body = (b3_o <= b2_o <= b3_c) and (b2_o <= b1_o <= b2_c)
            if all_bull and rising and open_in_body:
                patterns.append('three_white_soldiers')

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
        'hammer':               '🔨',
        'bullish_engulfing':    '🕯',
        'inside_bar':           '📦',
        'nr7':                  '📊',
        'breakout_52w':         '🚀',
        'breakout_20d':         '⚡',
        'shooting_star':        '⭐',
        'doji':                 '〰',
        'dragonfly_doji':       '🐉',
        'morning_star':         '🌅',
        'three_white_soldiers': '🪖',
        'bullish_harami':       '🤰',
        'piercing_line':        '🗡',
    }
    return '  '.join(
        f"{icons.get(p, '•')} {PATTERN_LABELS.get(p, p)}"
        for p in patterns
    )
