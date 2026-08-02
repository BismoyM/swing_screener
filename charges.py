# ─────────────────────────────────────────────────────────────
# charges.py — Complete NSE Equity Delivery Charges Calculator
#
# Computes the true cost of a trade including all statutory and
# broker charges. Paper engine uses this to simulate realistic
# trading costs so paper results match live trading more closely.
#
# Architecture tier: DATA (pure calculation, no I/O)
# Imported by: paper_engine.py, broker.py
#
# Charges breakdown (NSE Cash Equity Delivery, 2026):
#   Brokerage        ₹20 flat per order (Zerodha/Angel One style)
#   STT              0% on buy · 0.1% on sell (delivery)
#   Exchange charge  0.00325% on turnover (NSE equity)
#   IPFT             0.0001% (Investor Protection Fund)
#   GST              18% on (brokerage + exchange + IPFT)
#   SEBI fee         ₹10 per crore turnover (0.000001)
#   Stamp duty       0.015% on buy side (delivery)
#   Slippage         configurable (default 0.1%)
#
# Reference: https://zerodha.com/charges/
# ─────────────────────────────────────────────────────────────

from __future__ import annotations

from typing import Dict

__all__ = [
    "compute_charges",
    "BROKERAGE_FLAT",
    "STT_SELL_PCT",
    "SLIPPAGE_PCT",
    "ChargesBreakdown",
]

# ── Charge Constants ───────────────────────────────────────────────────────────

BROKERAGE_FLAT: float    = 20.0          # ₹20 flat per order (both sides)
STT_BUY_PCT: float       = 0.0           # STT on buy for delivery (0% — removed in 2023 budget)
STT_SELL_PCT: float      = 0.001         # 0.1% STT on sell (delivery), levied on sell side
EXCHANGE_CHG_PCT: float  = 0.0000325     # 0.00325% exchange transaction charge (NSE equity)
IPFT_PCT: float          = 0.000001      # 0.0001% Investor Protection Fund (NSE)
GST_PCT: float           = 0.18          # 18% GST on (brokerage + exchange + IPFT)
SEBI_FEE_PCT: float      = 0.000001      # ₹10/crore = 0.000001% SEBI turnover fee
STAMP_DUTY_BUY_PCT: float = 0.00015      # 0.015% stamp duty on buy side only (delivery)
SLIPPAGE_PCT: float      = 0.001         # 0.1% assumed market slippage (conservative)

# Clearance/settlement fee — DP charges for sell (₹13.5 + GST per scrip per day)
DP_CHARGE_PER_SCRIP: float = 15.93       # ₹13.5 + 18% GST = ₹15.93 per debit


# ── Charges Breakdown Dataclass ────────────────────────────────────────────────

class ChargesBreakdown:
    """Detailed charges breakdown for a single order leg."""

    def __init__(
        self,
        gross_value: float,  # trade_value before charges (price × shares)
        side: str,           # 'buy' or 'sell'
        slippage_pct: float = SLIPPAGE_PCT,
        brokerage: float = BROKERAGE_FLAT,
    ):
        self.side        = side.lower()
        self.gross_value = round(gross_value, 2)

        # Slippage first (adjusts the effective execution price)
        if self.side == "buy":
            self.slippage = round(gross_value * slippage_pct, 4)
        else:
            # Sell: slippage works against us (we get less)
            self.slippage = round(gross_value * slippage_pct, 4)

        self.exec_value  = round(
            gross_value + self.slippage if self.side == "buy"
            else gross_value - self.slippage,
            2,
        )

        # Statutory charges on execution value
        self.brokerage       = round(brokerage, 4)
        self.stt             = round(self.exec_value * (STT_SELL_PCT if self.side == "sell" else STT_BUY_PCT), 4)
        self.exchange_charge = round(self.exec_value * EXCHANGE_CHG_PCT, 4)
        self.ipft            = round(self.exec_value * IPFT_PCT, 4)
        self.sebi_fee        = round(self.exec_value * SEBI_FEE_PCT, 4)
        self.stamp_duty      = round(self.exec_value * STAMP_DUTY_BUY_PCT, 4) if self.side == "buy" else 0.0
        self.dp_charge       = round(DP_CHARGE_PER_SCRIP, 4) if self.side == "sell" else 0.0

        # GST on (brokerage + exchange charge + IPFT)
        self.gst = round((self.brokerage + self.exchange_charge + self.ipft) * GST_PCT, 4)

        self.total = round(
            self.brokerage + self.stt + self.exchange_charge + self.ipft
            + self.gst + self.sebi_fee + self.stamp_duty + self.dp_charge
            + self.slippage,
            4,
        )

    def to_dict(self) -> Dict:
        return {
            "side":            self.side,
            "gross_value":     self.gross_value,
            "exec_value":      self.exec_value,
            "slippage":        self.slippage,
            "brokerage":       self.brokerage,
            "stt":             self.stt,
            "exchange_charge": self.exchange_charge,
            "ipft":            self.ipft,
            "gst":             self.gst,
            "sebi_fee":        self.sebi_fee,
            "stamp_duty":      self.stamp_duty,
            "dp_charge":       self.dp_charge,
            "total":           self.total,
        }

    def __repr__(self) -> str:
        return (
            f"ChargesBreakdown(side={self.side}, exec=₹{self.exec_value:,.2f}, "
            f"total_cost=₹{self.total:,.2f})"
        )


def compute_charges(gross_value: float, side: str, slippage_pct: float = SLIPPAGE_PCT) -> Dict:
    """
    Compute complete NSE equity delivery charges for one order leg.

    Args:
        gross_value:  price × shares (before slippage)
        side:         'buy' or 'sell'
        slippage_pct: assumed slippage (default 0.1%)

    Returns:
        Dict with all charge components and total

    Example:
        >>> compute_charges(100_000, 'buy')
        {'side': 'buy', 'gross_value': 100000, 'exec_value': 100100,
         'slippage': 100.0, 'brokerage': 20.0, 'stt': 0.0,
         'exchange_charge': 3.25, 'ipft': 0.1, 'gst': 4.21,
         'sebi_fee': 0.1, 'stamp_duty': 15.0, 'dp_charge': 0.0,
         'total': 142.66}
    """
    return ChargesBreakdown(gross_value, side, slippage_pct).to_dict()


def round_trip_cost(gross_value: float) -> float:
    """
    Total cost for a complete round trip (buy + sell) on the same value.
    Useful for minimum required gain to break even.
    """
    buy  = ChargesBreakdown(gross_value, "buy").total
    sell = ChargesBreakdown(gross_value, "sell").total
    return round(buy + sell, 2)


def breakeven_pct(gross_value: float) -> float:
    """
    Minimum % gain required to cover all charges on a round trip.
    """
    total_cost = round_trip_cost(gross_value)
    return round(total_cost / gross_value * 100, 3)
