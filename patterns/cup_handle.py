# ─────────────────────────────────────────────────────────────
# patterns/cup_handle.py — Cup & Handle (stub)
# Full implementation deferred to v5.1.
# ─────────────────────────────────────────────────────────────

from .base import BasePattern, PatternResult


class CupHandlePattern(BasePattern):
    NAME             = "Cup & Handle"
    CATEGORY         = "Continuation"
    TIMEFRAME        = "Position"
    ENTRY_TYPE       = "Breakout"
    SUPPORTED_STAGES = [2]

    def detect(self, df_daily, df_weekly, stage: int) -> PatternResult:
        return self._not_detected(stage)
