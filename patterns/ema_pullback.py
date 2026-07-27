# ─────────────────────────────────────────────────────────────
# patterns/ema_pullback.py — EMA Pullback (21 EMA retest)
#
# Stock in Stage 2 uptrend pulls back to the 21 EMA with
# declining volume, then bounces.  Low-risk, high-probability
# entry pattern for trend-following traders.
# ─────────────────────────────────────────────────────────────

from .base import BasePattern, PatternResult


class EMAPullbackPattern(BasePattern):
    NAME             = "EMA Pullback"
    CATEGORY         = "Continuation"
    TIMEFRAME        = "Swing"
    ENTRY_TYPE       = "Pullback"
    SUPPORTED_STAGES = [2, 3]   # also triggers in early Stage 3 as re-entry signal

    _EMA_PERIOD       = 21
    _TOUCH_TOLERANCE  = 0.02    # within 2% of EMA counts as "at the EMA"
    _BOUNCE_LOOKBACK  = 5       # bars to detect bounce from EMA
    _VOL_LOOKBACK     = 20

    def detect(self, df_daily, df_weekly, stage: int) -> PatternResult:
        if stage not in self.SUPPORTED_STAGES:
            return self._not_detected(stage)

        if df_daily is None or len(df_daily) < 30:
            return self._not_detected(stage)

        try:
            result = self._analyse(df_daily, stage)
        except Exception:
            return self._not_detected(stage)

        return result

    def _analyse(self, df, stage: int) -> PatternResult:
        import numpy as np

        closes = df['Close']
        highs  = df['High']
        lows   = df['Low']
        vols   = df['Volume'] if 'Volume' in df.columns else None

        ema21_series = closes.ewm(span=self._EMA_PERIOD, adjust=False).mean()
        ema21_now    = float(ema21_series.iloc[-1])
        price_now    = float(closes.iloc[-1])

        # Pullback to EMA: recent low (last 5 bars) must have come within tolerance
        recent_low = float(lows.iloc[-self._BOUNCE_LOOKBACK:].min())
        touched    = (recent_low - ema21_now) / ema21_now <= self._TOUCH_TOLERANCE
        below_ema  = recent_low < ema21_now * (1 + self._TOUCH_TOLERANCE)

        if not (touched or below_ema):
            return self._not_detected(stage)

        # Price must currently be recovering above the EMA
        recovering = price_now > ema21_now

        # Pullback depth (from recent swing high)
        recent_high = float(highs.iloc[-20:].max())
        pullback_pct = round((recent_high - recent_low) / recent_high * 100, 1) if recent_high > 0 else 0.0

        # Healthy pullback: 5–20% is ideal; too deep means trend may be broken
        healthy_pullback = 5 <= pullback_pct <= 25

        # Volume on pullback days: lower than average = demand drying up = reversal setup
        vol_contracting = False
        if vols is not None and len(vols) >= self._VOL_LOOKBACK:
            avg_vol        = float(np.mean(vols.iloc[-(self._VOL_LOOKBACK + 5):-5]))
            pullback_vol   = float(np.mean(vols.iloc[-self._BOUNCE_LOOKBACK:]))
            vol_contracting = avg_vol > 0 and (pullback_vol / avg_vol) < 0.85

        # Bounce candle: today's close significantly above today's low (buying tail)
        today_range  = float(highs.iloc[-1]) - float(lows.iloc[-1])
        today_body   = abs(float(closes.iloc[-1]) - float(df['Open'].iloc[-1]))
        bounce_candle = today_range > 0 and (today_body / today_range) >= 0.4

        # RSI: not overbought (< 70)
        rsi_ok = True
        if 'RSI' in df.columns:
            rsi_ok = float(df['RSI'].iloc[-1]) < 70

        # Require at minimum: touched EMA and recovering
        if not (touched or below_ema):
            return self._not_detected(stage)

        quality = self._score(
            recovering, healthy_pullback, vol_contracting, bounce_candle, rsi_ok, pullback_pct
        )

        # Build signals
        signals = [f'✓ Stage {stage} {"uptrend" if stage == 2 else "early downtrend — retest"}']
        if touched and not below_ema:
            signals.append(f'✓ Price touched EMA21 (within {self._TOUCH_TOLERANCE*100:.0f}%)')
        elif below_ema:
            signals.append('✓ Price briefly undercut EMA21 (shakeout/stop-run)')
        if recovering:
            signals.append(f'✓ Recovering above EMA21 (₹{ema21_now:.2f})')
        else:
            signals.append(f'~ Still at EMA21 — watch for reclaim (₹{ema21_now:.2f})')
        if healthy_pullback:
            signals.append(f'✓ Pullback depth {pullback_pct:.1f}% — healthy retracement')
        else:
            signals.append(f'~ Deep pullback {pullback_pct:.1f}% — monitor trend integrity')
        if vol_contracting:
            signals.append('✓ Volume contracting on pullback (sellers leaving)')
        if bounce_candle:
            signals.append('✓ Bounce candle — buyers stepping in')

        return PatternResult(
            name=self.NAME, category=self.CATEGORY,
            timeframe=self.TIMEFRAME, entry_type=self.ENTRY_TYPE,
            detected=True, pattern_quality=quality,
            stage=stage, signals=signals,
        )

    @staticmethod
    def _score(recovering, healthy_pullback, vol_contracting, bounce_candle, rsi_ok, pullback_pct):
        score = 30  # base: EMA touch confirmed

        if recovering:       score += 20
        if healthy_pullback: score += 15
        if vol_contracting:  score += 15
        if bounce_candle:    score += 10
        if rsi_ok:           score += 5

        # Bonus for ideal pullback depth (8–15% is the sweet spot)
        if 8 <= pullback_pct <= 15:
            score += 5

        return min(100, score)
