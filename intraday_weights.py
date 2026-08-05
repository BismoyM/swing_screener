"""
intraday_weights.py — Configurable signal weights for the Intraday Entry Assistant.

Edit these values to tune the ICS scoring without touching engine code.
Total should sum to 100 for ICS to stay on the 0-100 scale.

Thresholds and decisions are also here so they're not scattered across files.
"""

# ── Signal weights (must sum to 100) ──────────────────────────────────────────
WEIGHTS = {
    "vwap":       25,   # Price above VWAP — primary trend filter
    "orb":        20,   # Opening Range Breakout — momentum confirmation
    "ema_cross":  15,   # EMA9 > EMA20 on 5m — trend alignment
    "macd_cross": 15,   # MACD crosses signal line — momentum trigger
    "vol_spike":  15,   # Volume > 1.5× 20-bar avg — participation
    "rsi_zone":   10,   # RSI 55–70 on 5m — not overbought momentum zone
}

# ── Decision thresholds ────────────────────────────────────────────────────────
ICS_BUY_THRESHOLD  = 70   # ICS >= this → BUY NOW
ICS_WAIT_THRESHOLD = 45   # ICS >= this → WAIT  (else SKIP)

# ── Signal parameters ─────────────────────────────────────────────────────────
ORB_MINUTES    = 30    # How many minutes define the "opening range"
RSI_LOW        = 55    # RSI zone lower bound
RSI_HIGH       = 70    # RSI zone upper bound
RSI_PERIOD     = 14    # RSI lookback period
EMA_FAST       = 9     # Fast EMA period
EMA_SLOW       = 20    # Slow EMA period
VOL_LOOKBACK   = 20    # Bars to average for volume baseline
VOL_MULT       = 1.5   # Current bar must exceed avg × this multiple

# ── Scan settings ─────────────────────────────────────────────────────────────
DEFAULT_TOP_N  = 20    # Max candidates to fetch from snapshot DB
