"""
kronos_lab — RESEARCH-ONLY sandbox evaluating the Kronos price-path foundation model as
a *separate* forward-looking confirmation signal for the swing screener.

Nothing in this package is imported by any live module. It does not modify
decision_engine, config.CRITERIA, strategy weights, or the Multibagger Radar. Its sole
purpose is to backtest whether Kronos improves stock selection on unseen data before it
is ever considered for scoring.

Run in the Kronos virtualenv (torch + MPS). See kronos_lab/README.md.
"""

__all__ = [
    "kronos_forecast",
    "technical_arm",
    "metrics",
    "data_cache",
    "backtest",
    "report_writer",
    "perf_benchmark",
]
