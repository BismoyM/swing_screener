# ─────────────────────────────────────────────────────────────
# patterns/stage.py — Weekly-timeframe stage analysis.
# Stage 2 (uptrend / buy zone) is the primary signal for all
# continuation patterns.  Uses weekly EMAs to avoid false signals.
# ─────────────────────────────────────────────────────────────

import pandas as pd


class StageAnalyzer:
    """
    Compute Weinstein-style stage (1–4) from weekly OHLCV data.

    Stage definitions (weekly data):
      2 = EMA13w > EMA26w  AND  EMA26w > SMA40w  AND  SMA40w rising  AND  price > SMA40w
      4 = EMA13w < EMA26w  AND  SMA40w declining
      3 = EMA13w < EMA26w  AND  price < SMA40w   (not stage 4 → early downtrend)
      1 = Everything else  (consolidation / base building)
    """

    @staticmethod
    def analyse(df_weekly: pd.DataFrame) -> dict:
        """
        Parameters
        ----------
        df_weekly : DataFrame with at least 42 weekly bars and a 'Close' column.

        Returns
        -------
        dict with keys: stage (int), signals (list[str])
        """
        if df_weekly is None or len(df_weekly) < 42:
            return {'stage': 0, 'signals': ['Insufficient weekly data']}

        close = df_weekly['Close']

        try:
            ema13 = float(close.ewm(span=13, adjust=False).mean().iloc[-1])
            ema26 = float(close.ewm(span=26, adjust=False).mean().iloc[-1])

            sma40_series = close.rolling(40).mean()
            sma40_now    = float(sma40_series.iloc[-1])
            sma40_10w    = float(sma40_series.iloc[-10]) if len(sma40_series) >= 10 else sma40_now
            price_now    = float(close.iloc[-1])
        except Exception:
            return {'stage': 0, 'signals': ['Error computing weekly EMAs']}

        sma40_rising   = sma40_now > sma40_10w
        sma40_falling  = sma40_now < sma40_10w
        ema_bullish    = ema13 > ema26
        ema_bearish    = ema13 < ema26
        price_above    = price_now > sma40_now

        # Stage 2: all 4 conditions
        if ema_bullish and ema26 > sma40_now and sma40_rising and price_above:
            signals = [
                '✓ EMA13w > EMA26w (short above long)',
                '✓ EMA26w > SMA40w (trend stack aligned)',
                '✓ SMA40w rising (sustained uptrend)',
                '✓ Price above SMA40w (structural support)',
            ]
            return {'stage': 2, 'signals': signals}

        # Stage 4: EMA bearish + 40w declining
        if ema_bearish and sma40_falling:
            signals = ['✗ EMA13w < EMA26w', '✗ SMA40w declining (downtrend)']
            return {'stage': 4, 'signals': signals}

        # Stage 3: early downtrend — EMA bearish but 40w not yet declining
        if ema_bearish and not price_above:
            signals = ['✗ EMA13w < EMA26w', '✗ Price below SMA40w']
            return {'stage': 3, 'signals': signals}

        # Stage 1: base-building / consolidation
        signals = []
        if ema_bullish:
            signals.append('~ EMA13w > EMA26w but SMA40w not rising yet')
        else:
            signals.append('~ Mixed EMAs — consolidation')
        return {'stage': 1, 'signals': signals}
