# ─────────────────────────────────────────────────────────────
# trading_mandate.py — Platform Trading Philosophy
#
# Hard-coded rules that NEVER change regardless of market conditions.
# This file is the source of truth for what this platform trades.
#
# Architecture tier: CONFIG (no logic, no imports from this project)
# Imported by: broker_safety.py, broker.py, dashboard.py
#
# TRADING MANDATE
# ════════════════════════════════════════════════════════════════
#
# This platform ONLY trades:
#   ✓ NSE Cash Market (Equity)
#   ✓ CNC Delivery Orders (not MIS/intraday)
#   ✓ Swing Trades — holding 2 to 60 trading days
#
# This platform MUST NOT trade:
#   ✗ Options (CE/PE)
#   ✗ Futures (FUT)
#   ✗ Intraday / MIS
#   ✗ Leveraged ETFs
#   ✗ Currency pairs
#   ✗ Commodities
#   ✗ Cryptocurrency
#   ✗ Margin products
#
# Holding philosophy:
#   Do NOT sell simply because a position is profitable.
#   Hold as long as the original thesis remains valid.
#   Exit is triggered by deteriorating conditions —
#   not by an arbitrary time target.
# ─────────────────────────────────────────────────────────────

from __future__ import annotations

__all__ = [
    "INSTRUMENT",
    "EXCHANGE",
    "ORDER_PRODUCT",
    "TRADE_STYLE",
    "MIN_HOLD_DAYS",
    "TYPICAL_HOLD_DAYS_MIN",
    "TYPICAL_HOLD_DAYS_MAX",
    "MAX_HOLD_DAYS",
    "PROHIBITED_INSTRUMENTS",
    "PROHIBITED_PRODUCTS",
    "validate_order_mandate",
    "MANDATE_SUMMARY",
]

# ── Allowed ────────────────────────────────────────────────────────────────────

INSTRUMENT    = "NSE_EQUITY"   # NSE cash market equities only
EXCHANGE      = "NSE"          # National Stock Exchange of India
ORDER_PRODUCT = "CNC"          # Delivery — not MIS (intraday) or NRML (F&O)
TRADE_STYLE   = "SWING"        # swing trading (multi-day holds)

# Holding period (trading days)
MIN_HOLD_DAYS           = 2    # never hold less than 2 days (exit for intraday gains)
TYPICAL_HOLD_DAYS_MIN   = 5    # typical lower bound for swing
TYPICAL_HOLD_DAYS_MAX   = 20   # typical upper bound for swing
MAX_HOLD_DAYS           = 60   # hard cap — force exit review at 60 days

# ── Prohibited ─────────────────────────────────────────────────────────────────

PROHIBITED_INSTRUMENTS = {
    "OPTIONS",     # CE, PE
    "FUTURES",     # FUT, NRML contracts
    "CURRENCY",    # USD/INR, EUR/INR etc
    "COMMODITY",   # NCDEX, MCX
    "CRYPTO",      # not available on NSE but hard guard anyway
    "ETF_LEVERAGED",
}

PROHIBITED_PRODUCTS = {
    "MIS",         # intraday — not allowed
    "NRML",        # F&O normal margin — not allowed
    "CO",          # cover order — not allowed
    "BO",          # bracket order — not allowed
}

# Symbol suffixes that indicate non-equity instruments
_PROHIBITED_SUFFIXES = {
    "CE", "PE",    # options
    "FUT",         # futures
    "BEES",        # ETF — allow regular ETFs, block leveraged manually
}


import re as _re

# Derivative symbols follow NSE naming conventions:
# Options:  SYMBOL + DDMMMYY + STRIKE + CE/PE  → e.g. RELIANCE24JAN251800CE
# Futures:  SYMBOL + DDMMMYY + FUT             → e.g. RELIANCE24JANFUT
_OPTION_PATTERN  = _re.compile(r'[A-Z0-9]+\d{2}[A-Z]{3}\d{2,6}\d+(?:\.\d+)?(?:CE|PE)$')
_FUTURES_PATTERN = _re.compile(r'[A-Z0-9]+\d{2}[A-Z]{3}(?:\d{2})?FUT$')

def validate_order_mandate(symbol: str, product: str = "CNC") -> tuple:
    """
    Check if an order complies with the trading mandate.

    Returns:
        (compliant: bool, reason: str)
    """
    # Check product type
    if product.upper() in PROHIBITED_PRODUCTS:
        return False, (
            f"Product '{product}' is prohibited. "
            f"This platform only uses CNC delivery. "
            f"No intraday (MIS), F&O (NRML), or bracket/cover orders."
        )

    # Check symbol suffix for options/futures
    sym_upper = symbol.upper().strip()

    # Check for options (SYMBOL + DATE + STRIKE + CE/PE)
    if _OPTION_PATTERN.match(sym_upper):
        suffix = "CE" if sym_upper.endswith("CE") else "PE"
        return False, (
            f"Symbol '{symbol}' appears to be an option ({suffix}). "
            f"This platform only trades NSE cash equity."
        )
    # Check for futures (SYMBOL + DATE + FUT)
    if _FUTURES_PATTERN.match(sym_upper):
        return False, (
            f"Symbol '{symbol}' appears to be a futures contract. "
            f"This platform only trades NSE cash equity."
        )

    if not _re.match(r'^[A-Z0-9&.\-]{1,20}$', sym_upper):
        return False, f"Symbol '{symbol}' does not look like a valid NSE equity symbol."

    return True, "Compliant"


# ── Human-readable mandate summary ────────────────────────────────────────────

MANDATE_SUMMARY = """
TRADING MANDATE
═══════════════════════════════════════════════════════
Platform:    NSE Swing Trading (Equity Cash Market)
Exchange:    NSE only (National Stock Exchange of India)
Product:     CNC Delivery — no intraday, no F&O, no margin

ALLOWED:     NSE listed equities (CNC delivery)
PROHIBITED:  Options · Futures · Intraday (MIS) · Currency
             Commodities · Crypto · Leveraged ETFs

Holding:     Minimum 2 days | Typical 5–20 days | Max 60 days
Exit basis:  Deteriorating thesis, stop hit, trailing stop,
             or profit-taking — NOT arbitrary time exits.

Philosophy:  Hold as long as the setup is valid.
             Let winners run. Cut losers fast.
═══════════════════════════════════════════════════════
"""
