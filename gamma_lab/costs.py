#!/usr/bin/env python3
"""
gamma_lab/costs.py — dated Indian equity-options transaction cost model.

RESEARCH TIER. Isolated from production.

WHY NOT REUSE THE PRODUCTION FUNCTION
-------------------------------------
``options_paper_engine.calculate_option_charges`` applies a single flat rate
set with ``_OPT_STT_PCT = 0.001`` (0.10%). That is not the statutory options
STT rate in any period covered by this backtest: STT on the SALE of an option
was 0.05% of premium until 2024-09-30 and 0.0625% from 2024-10-01. Using a
flat 0.10% would overstate cost in every year, and using a single rate across
2021-2026 would ignore two separate regime changes. Because this study spans
those changes, the schedule below is date-aware.

SCHEDULE (all on PREMIUM turnover unless stated)
------------------------------------------------
STT                 0.0500%  sell side   up to 2024-09-30
                    0.0625%  sell side   from 2024-10-01
NSE txn charge      0.0500%  both sides  up to 2024-09-30
                    0.0495%  both sides  from 2024-10-01   (SEBI uniform-fee reform)
SEBI turnover fee   0.0001%  both sides  (Rs 10 per crore)
Stamp duty          0.0030%  BUY side only  (uniform national rate from 2020-07-01)
GST                 18% on (brokerage + txn charge + SEBI fee)
Brokerage           Rs 20 per executed order (discount-broker standard)

Rates are held in ``SCHEDULE`` as (effective_from, dict) so the applicable set
is selected by trade date, and any future correction is a one-line edit with
the change visible in the report.

SLIPPAGE is deliberately NOT folded into these charges. Bhavcopy publishes no
bid/ask, so a fill at the printed OHLC is a fiction for options. Slippage is
applied separately and reported separately so its contribution is visible.
"""
from __future__ import annotations

from typing import Dict, List, Tuple

BROKERAGE_PER_ORDER = 20.0
GST_PCT = 0.18

# (effective_from_iso, rates)
#
# CORRECTED against the NSE/Finance-Act effective dates (independent audit
# finding 11). The previous two-tier table placed the STT rise on 2024-10-01
# at 0.0625%, which conflates two separate changes and omits the exchange
# transaction-charge steps entirely.
#
#   Option STT (sell side, on premium)
#     0.0500%  to 2023-03-31
#     0.0625%  from 2023-04-01   (Finance Act 2023)
#     0.1000%  from 2024-10-01   (Budget 2024)
#
#   NSE exchange transaction charge (on premium turnover, both legs)
#     0.0530%  to 2023-03-31
#     0.0500%  from 2023-04-01
#     0.0495%  from 2024-04-01
#     0.03503% from 2024-10-01   (Rs 3,503 per crore of premium)
#
# NOTE: the audit also reported a further option-STT rise to 0.15% effective
# 2026-04-01. That boundary could NOT be independently verified here, and this
# study runs to 2026-08. It is therefore NOT applied, which makes the 2026
# costs in this report a mild UNDER-estimate. Because every headline result is
# already a loss, omitting it is the conservative direction for the claim being
# tested, and it is declared rather than silently assumed.
SCHEDULE: List[Tuple[str, Dict[str, float]]] = [
    ("1900-01-01", {
        "stt_sell": 0.000500,      # 0.0500% of sell premium
        "exch": 0.000530,          # 0.0530% of premium turnover
        "sebi": 0.000001,          # Rs 10 / crore
        "stamp_buy": 0.000030,     # 0.0030% of buy premium
    }),
    ("2023-04-01", {
        "stt_sell": 0.000625,      # 0.0625% (Finance Act 2023)
        "exch": 0.000500,          # 0.0500%
        "sebi": 0.000001,
        "stamp_buy": 0.000030,
    }),
    ("2024-04-01", {
        "stt_sell": 0.000625,
        "exch": 0.000495,          # 0.0495%
        "sebi": 0.000001,
        "stamp_buy": 0.000030,
    }),
    ("2024-10-01", {
        "stt_sell": 0.001000,      # 0.1000% (Budget 2024)
        "exch": 0.0003503,         # Rs 3,503 per crore of premium
        "sebi": 0.000001,
        "stamp_buy": 0.000030,
    }),
]


def rates_for(trade_date: str) -> Dict[str, float]:
    """Statutory rate set applicable on a given ISO date."""
    chosen = SCHEDULE[0][1]
    for eff, r in SCHEDULE:
        if trade_date >= eff:
            chosen = r
    return chosen


def option_charges(entry_premium: float, exit_premium: float, qty: int,
                   entry_date: str, exit_date: str,
                   side: str = "BUY") -> Dict[str, float]:
    """Round-trip charges for a single long (or short) option position.

    ``qty`` is the number of UNITS (shares), i.e. lots x lot_size, because all
    Indian option charges are levied on premium turnover in rupees.
    """
    entry_val = float(entry_premium) * int(qty)
    exit_val = float(exit_premium) * int(qty)

    if side.upper() == "BUY":
        buy_val, sell_val, buy_date, sell_date = entry_val, exit_val, entry_date, exit_date
    else:
        buy_val, sell_val, buy_date, sell_date = exit_val, entry_val, exit_date, entry_date

    r_buy = rates_for(buy_date)
    r_sell = rates_for(sell_date)

    brokerage = BROKERAGE_PER_ORDER * 2.0
    stt = r_sell["stt_sell"] * sell_val
    exch = r_buy["exch"] * buy_val + r_sell["exch"] * sell_val
    sebi = r_buy["sebi"] * buy_val + r_sell["sebi"] * sell_val
    stamp = r_buy["stamp_buy"] * buy_val
    gst = GST_PCT * (brokerage + exch + sebi)

    total = brokerage + stt + exch + sebi + stamp + gst
    return {
        "brokerage": round(brokerage, 4),
        "stt": round(stt, 4),
        "exchange": round(exch, 4),
        "sebi": round(sebi, 4),
        "stamp_duty": round(stamp, 4),
        "gst": round(gst, 4),
        "total": round(total, 4),
    }


def apply_slippage(price: float, slippage_pct: float, side: str) -> float:
    """Move a fill adversely.

    BUY fills higher, SELL fills lower. Applied to BOTH the entry and the exit
    of every trade, so a round trip pays the penalty twice.
    """
    p = float(price)
    s = float(slippage_pct) / 100.0
    if side.upper() == "BUY":
        return p * (1.0 + s)
    return max(p * (1.0 - s), 0.0)


def cost_pct_of_premium(entry_premium: float, exit_premium: float, qty: int,
                        entry_date: str, exit_date: str) -> float:
    """Round-trip charges as a % of the premium outlay (diagnostic)."""
    outlay = float(entry_premium) * int(qty)
    if outlay <= 0:
        return 0.0
    c = option_charges(entry_premium, exit_premium, qty, entry_date, exit_date)
    return 100.0 * c["total"] / outlay
