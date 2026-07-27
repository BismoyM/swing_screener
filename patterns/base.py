# ─────────────────────────────────────────────────────────────
# patterns/base.py — Public contract for all chart-pattern detectors.
# Every pattern must return a PatternResult — renderers and journal
# consume ONLY this object.
# ─────────────────────────────────────────────────────────────

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class PatternResult:
    name:            str
    category:        str           # "Continuation" | "Reversal" | "Volatility"
    timeframe:       str           # "Swing" | "Position"
    entry_type:      str           # "Breakout" | "Pullback" | "Reversal"
    detected:        bool
    pattern_quality: int           # 0–100, independent from screener score
    stage:           int           # 1, 2, 3, 4
    signals:         List[str]     # e.g. ["✓ Stage 2 uptrend", "✓ 3 contractions"]

    # VCP-specific extras (default empty / False so other patterns can use the same object)
    contractions:    List[Dict[str, Any]] = field(default_factory=list)
    vol_dry_up:      bool = False
    breakout_ready:  bool = False
    pct_to_pivot:    Optional[float] = None

    # Populated by registry from journal
    reliability:     Dict[str, Any] = field(default_factory=dict)

    def to_snapshot(self) -> Dict[str, Any]:
        """Minimal JSON-serialisable dict stored in journal.pattern_snapshot."""
        return {
            'name':            self.name,
            'category':        self.category,
            'timeframe':       self.timeframe,
            'entry_type':      self.entry_type,
            'detected':        self.detected,
            'pattern_quality': self.pattern_quality,
            'stage':           self.stage,
            'signals':         self.signals,
        }


class BasePattern:
    """Abstract base for all chart-pattern detectors."""

    NAME             = ""
    CATEGORY         = ""        # "Continuation" | "Reversal" | "Volatility"
    TIMEFRAME        = "Swing"   # "Swing" | "Position"
    ENTRY_TYPE       = ""        # "Breakout" | "Pullback" | "Reversal"
    SUPPORTED_STAGES = [2]       # Subclasses override as needed

    def _not_detected(self, stage: int = 0) -> PatternResult:
        return PatternResult(
            name=self.NAME, category=self.CATEGORY,
            timeframe=self.TIMEFRAME, entry_type=self.ENTRY_TYPE,
            detected=False, pattern_quality=0, stage=stage, signals=[],
        )

    def detect(self, df_daily, df_weekly, stage: int) -> PatternResult:
        raise NotImplementedError(f"{self.__class__.__name__}.detect() not implemented")
