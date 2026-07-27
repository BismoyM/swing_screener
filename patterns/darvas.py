# ─────────────────────────────────────────────────────────────
# patterns/darvas.py — Darvas Box (stub)
# Full implementation deferred to v5.1.
# ─────────────────────────────────────────────────────────────

from .base import BasePattern, PatternResult


class DarvasPattern(BasePattern):
    NAME             = "Darvas Box"
    CATEGORY         = "Continuation"
    TIMEFRAME        = "Swing"
    ENTRY_TYPE       = "Breakout"
    SUPPORTED_STAGES = [2]

    def detect(self, df_daily, df_weekly, stage: int) -> PatternResult:
        return self._not_detected(stage)
