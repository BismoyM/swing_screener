"""
daily_engine.settings — read-only constants + engine thresholds.

Everything that touches money / scoring is READ from the global ``config`` module
(never redefined here) so the morning engine can never silently diverge from — or
mutate — live strategy parameters.
"""
from __future__ import annotations

import config as _cfg

# ── Capital / risk (READ-ONLY mirror of live config) ──────────────────────────
CAPITAL = float(getattr(_cfg, "CAPITAL", 300_000))
RISK_PER_TRADE_PCT = float(getattr(_cfg, "RISK_PER_TRADE_PCT", 1.0))

# ── OUR score bands (READ-ONLY mirror of live config) ─────────────────────────
MIN_SCORE = float(getattr(_cfg, "MIN_SCORE", 40))              # qualifying floor
STRONG_SCORE = float(getattr(_cfg, "ENTRY_REPORT_MIN_SCORE", 70))
MEDIUM_SCORE = 55.0

# ── Kronos (confirmation + discovery) ─────────────────────────────────────────
KRONOS_HORIZONS = (5, 10, 20)          # the horizons the backtest found useful
KRONOS_LOOKBACK = 400                  # bars of context the model was validated on
KRONOS_SAMPLES = 10                    # Monte-Carlo paths per symbol
KRONOS_PROB_UP_MIN = 0.5               # baseline up-probability threshold (backtest)
KRONOS_FAVORABLE_MIN = 0.6             # per-horizon prob_up to count a horizon "up"
KRONOS_UNFAVORABLE_MAX = 0.4           # per-horizon prob_up to count a horizon "down"
KRONOS_TIMEOUT_S = 1200                # subprocess hard timeout (~20 min ceiling)
KRONOS_DISCOVERY_INDEX = "100"         # nifty100 (~100 liquid names), configurable

# ── Data fetch / freshness ────────────────────────────────────────────────────
CANDLE_DAYS = 800          # enough calendar days for ~400 trading bars (Kronos ctx)
OUR_CANDLE_DAYS = 200      # OUR / VIVEK indicator history
FRESH_MAX_AGE_DAYS = 4     # last completed bar within N calendar days ⇒ FRESH
MIN_BARS = 30              # below this ⇒ PARTIAL / insufficient

# ── Entry / gap ───────────────────────────────────────────────────────────────
GAP_MAX_PCT = 3.0          # open gap beyond this ⇒ do not chase (WAIT)

# ── Output / telemetry ────────────────────────────────────────────────────────
TOP_N_WATCHLIST = 10
COHORT = "morning_engine"  # outcome_store cohort tag (new; zero schema change)
