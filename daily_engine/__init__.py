"""
daily_engine — Daily NSE Morning Stock + Entry Prediction Engine.

A thin ORCHESTRATION layer over existing, proven modules:

    VIVEK   (strategy.vivek_equity_tool)     — PRIMARY strategy setup
    OUR     (opportunity_finder)             — SECONDARY quality / entry levels
    Kronos  (kronos_lab.kronos_forecast)     — SHORT-HORIZON confirmation + discovery
    Regime  (regime.detect_regime)           — market context
    Entry   (pretrade_check + OUR levels)    — read-only entry / risk validation
    Outcome (outcome_store)                  — immutable telemetry

Design contract (non-negotiable):
    * Reuse, never modify VIVEK / OUR / MIN_SCORE / risk / pretrade / broker / paper.
    * No new weighted black-box score — confluence is CATEGORICAL (tiers), not blended.
    * Kronos never creates a BUY, never creates ENTRY READY on its own, never alters
      VIVEK / OUR scores or stops / targets / sizing.
    * Kronos failure must NOT break the pipeline (graceful "unavailable").
    * Stale / critical-missing data can never produce ENTRY READY.
    * The engine is decision-support only — it places NO paper or broker orders.

Python 3.9 compatible (no PEP 604 unions, no match/case).
"""

__all__ = ["settings"]
__version__ = "0.1.0"
