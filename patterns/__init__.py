# ─────────────────────────────────────────────────────────────
# patterns/__init__.py — Backward-compatible re-exports.
#
# Existing imports across main.py, report.py, notify.py:
#   from patterns import detect_patterns, pattern_display, PATTERN_LABELS
# All continue to work unchanged after this module replaces patterns.py.
#
# New public API:
#   from patterns import detect_all_patterns, PatternResult, PATTERN_REGISTRY
# ─────────────────────────────────────────────────────────────

# ── Legacy candlestick symbols (backward compatibility) ───────
from ._legacy_patterns import detect_patterns, pattern_display, PATTERN_LABELS

# ── New chart-pattern API ─────────────────────────────────────
from .base     import PatternResult, BasePattern
from .registry import detect_all_patterns, PATTERN_REGISTRY
from .stage    import StageAnalyzer

__all__ = [
    # legacy
    'detect_patterns',
    'pattern_display',
    'PATTERN_LABELS',
    # new
    'PatternResult',
    'BasePattern',
    'detect_all_patterns',
    'PATTERN_REGISTRY',
    'StageAnalyzer',
]
