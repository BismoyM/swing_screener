# ─────────────────────────────────────────────────────────────
# patterns/vcp.py — Volatility Contraction Pattern (VCP)
#
# Mark Minervini's VCP: a stock in a Stage 2 uptrend forms
# successively shallower pullbacks (contractions) before breaking
# out on dry-up volume.  Requires ≥3 contractions.
# ─────────────────────────────────────────────────────────────

from .base import BasePattern, PatternResult


class VCPPattern(BasePattern):
    NAME             = "VCP"
    CATEGORY         = "Continuation"
    TIMEFRAME        = "Swing"
    ENTRY_TYPE       = "Breakout"
    SUPPORTED_STAGES = [2]

    _SWING_WINDOW  = 5    # bars each side to qualify as swing high/low
    _LOOKBACK      = 100  # daily bars to scan for swings

    def detect(self, df_daily, df_weekly, stage: int) -> PatternResult:
        if stage not in self.SUPPORTED_STAGES:
            return self._not_detected(stage)

        if df_daily is None or len(df_daily) < 40:
            return self._not_detected(stage)

        try:
            result = self._analyse(df_daily, stage)
        except Exception:
            return self._not_detected(stage)

        return result

    # ── Internal helpers ──────────────────────────────────────

    def _analyse(self, df, stage: int) -> PatternResult:
        import numpy as np

        df = df.iloc[-self._LOOKBACK:].copy()
        highs  = df['High'].values
        lows   = df['Low'].values
        closes = df['Close'].values
        vols   = df['Volume'].values if 'Volume' in df.columns else None

        w = self._SWING_WINDOW

        # Find swing highs and lows
        swing_highs = []
        swing_lows  = []
        for i in range(w, len(highs) - w):
            if highs[i] == max(highs[i-w:i+w+1]):
                swing_highs.append((i, highs[i]))
            if lows[i] == min(lows[i-w:i+w+1]):
                swing_lows.append((i, lows[i]))

        # Pair each swing high with the next swing low after it
        contractions = []
        for sh_idx, sh_price in swing_highs:
            next_lows = [(si, sp) for si, sp in swing_lows if si > sh_idx]
            if not next_lows:
                continue
            sl_idx, sl_price = next_lows[0]
            depth_pct = (sh_price - sl_price) / sh_price * 100
            contractions.append({
                'high': round(sh_price, 2),
                'low':  round(sl_price, 2),
                'depth_pct': round(depth_pct, 2),
                'high_bar':  int(sh_idx),
                'low_bar':   int(sl_idx),
            })

        # Keep only decreasing depth sequence
        valid = self._prune_contractions(contractions)

        if len(valid) < 3:
            return self._not_detected(stage)

        latest_high = max(h for c in valid for h in [c['high']])
        latest_low  = valid[-1]['low']
        cur_price   = float(closes[-1])
        pct_to_pivot = round((latest_high - cur_price) / latest_high * 100, 1)

        # Volume dry-up: last 5 bars volume < 75% of 20-bar avg
        vol_dry_up = False
        if vols is not None and len(vols) >= 20:
            avg_vol   = float(np.mean(vols[-20:-5])) if len(vols) >= 25 else float(np.mean(vols[-20:]))
            recent_vol = float(np.mean(vols[-5:]))
            vol_dry_up = avg_vol > 0 and (recent_vol / avg_vol) < 0.75

        # Breakout ready: within 3% of pivot
        breakout_ready = pct_to_pivot <= 3.0

        # Quality score
        quality = self._score(valid, vol_dry_up, breakout_ready)

        # Signals list (self-explaining)
        signals = [f'✓ Stage {stage} uptrend']
        for i, c in enumerate(valid, 1):
            signals.append(f'✓ Contraction {i}: {c["depth_pct"]:.1f}% pullback')
        if vol_dry_up:
            signals.append('✓ Volume drying up (institutional accumulation)')
        if breakout_ready:
            signals.append(f'✓ Within {pct_to_pivot:.1f}% of pivot — breakout ready')
        else:
            signals.append(f'~ {pct_to_pivot:.1f}% below pivot')

        return PatternResult(
            name=self.NAME, category=self.CATEGORY,
            timeframe=self.TIMEFRAME, entry_type=self.ENTRY_TYPE,
            detected=True, pattern_quality=quality,
            stage=stage, signals=signals,
            contractions=valid, vol_dry_up=vol_dry_up,
            breakout_ready=breakout_ready, pct_to_pivot=pct_to_pivot,
        )

    @staticmethod
    def _prune_contractions(contractions: list) -> list:
        """Keep the longest subsequence where depth_pct is strictly decreasing."""
        if not contractions:
            return []
        valid = [contractions[0]]
        for c in contractions[1:]:
            if c['depth_pct'] < valid[-1]['depth_pct']:
                valid.append(c)
        return valid

    @staticmethod
    def _score(contractions: list, vol_dry_up: bool, breakout_ready: bool) -> int:
        score = 0
        n = len(contractions)

        # More contractions = tighter, more reliable setup
        if n >= 5:   score += 40
        elif n >= 4: score += 30
        else:        score += 20   # minimum 3

        # Depth of final contraction (tighter = better)
        final_depth = contractions[-1]['depth_pct']
        if final_depth <= 5:    score += 25
        elif final_depth <= 10: score += 20
        elif final_depth <= 15: score += 12
        else:                   score += 5

        # First contraction depth (establishes base amplitude)
        first_depth = contractions[0]['depth_pct']
        if 10 <= first_depth <= 30: score += 15
        elif first_depth <= 50:     score += 8
        else:                        score += 3

        if vol_dry_up:      score += 15
        if breakout_ready:  score += 5

        return min(100, score)
