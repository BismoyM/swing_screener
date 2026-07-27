# ─────────────────────────────────────────────────────────────
# patterns/registry.py — Pattern registry and top-level runner.
#
# detect_all_patterns(df_daily) → list[PatternResult]
#
# Architecture rules:
#  - This is the ONLY function external code calls.
#  - No renderer or journal inspects detector internals.
#  - Pattern quality is NEVER added to screener confidence score.
# ─────────────────────────────────────────────────────────────

from typing import List

import pandas as pd

from .base import PatternResult
from .stage import StageAnalyzer
from .vcp import VCPPattern
from .ema_pullback import EMAPullbackPattern
from .cup_handle import CupHandlePattern
from .darvas import DarvasPattern


# All registered detectors — order determines "Primary" precedence in display
PATTERN_REGISTRY = [
    VCPPattern(),
    EMAPullbackPattern(),
    CupHandlePattern(),
    DarvasPattern(),
]


def _resample_weekly(df_daily: pd.DataFrame) -> pd.DataFrame:
    """Resample daily OHLCV to weekly (Monday-anchored ISO weeks)."""
    if df_daily.index.tz is not None:
        df_daily = df_daily.copy()
        df_daily.index = df_daily.index.tz_localize(None)

    agg = {
        'Open':  'first',
        'High':  'max',
        'Low':   'min',
        'Close': 'last',
    }
    if 'Volume' in df_daily.columns:
        agg['Volume'] = 'sum'

    weekly = df_daily.resample('W-MON', label='left', closed='left').agg(agg)
    return weekly.dropna(subset=['Close'])


def _enrich_reliability(results: List[PatternResult]) -> List[PatternResult]:
    """Attach journal reliability stats to each detected PatternResult."""
    try:
        from journal import get_stats_by_setup
    except ImportError:
        return results

    for r in results:
        if r.detected:
            try:
                r.reliability = get_stats_by_setup(r.name)
            except Exception:
                r.reliability = {}
    return results


def detect_all_patterns(df_daily: pd.DataFrame) -> List[PatternResult]:
    """
    Run all registered pattern detectors against a daily OHLCV DataFrame.

    Returns a list of PatternResult objects (one per registered pattern).
    A PatternResult with detected=False means the pattern was not found.
    Results are ordered by PATTERN_REGISTRY order (first detected wins 'Primary').

    Parameters
    ----------
    df_daily : DataFrame with DatetimeIndex and columns Open/High/Low/Close/Volume.
               Should contain ≥ 250 rows for reliable weekly resampling.
    """
    if df_daily is None or len(df_daily) < 20:
        return []

    try:
        df_weekly = _resample_weekly(df_daily)
    except Exception:
        df_weekly = None

    stage_info = StageAnalyzer.analyse(df_weekly) if df_weekly is not None else {'stage': 0, 'signals': []}
    stage = stage_info.get('stage', 0)

    results = []
    for detector in PATTERN_REGISTRY:
        try:
            result = detector.detect(df_daily, df_weekly, stage)
            results.append(result)
        except Exception:
            results.append(detector._not_detected(stage))

    results = _enrich_reliability(results)
    return results
