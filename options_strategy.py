"""
options_strategy.py — Turn a directional view into a concrete options trade.

DECISION TIER. Consumes contracts/quotes from options_chain and (optionally)
a confluence observation from options_oi_scanner, and produces a fully
specified, risk-sized, defined-risk trade proposal. It does NOT place trades:
options_paper_runner decides whether to submit the proposal to the paper book.

Design choices, and why:

  * DEBIT ONLY. Every proposal costs money to put on, so max loss is known and
    bounded at entry. Naked short options need SPAN+exposure margin and carry
    unbounded risk — deliberately out of scope for a paper engine that does
    not model margin.

  * SPREADS USE THE OI WALL AS THE SHORT STRIKE. If the scanner says a big
    call-OI wall sits at 24000, then writers are defending that level, so
    upside beyond it is unlikely to be paid for. Selling exactly that strike
    converts the wall into premium financing instead of pretending it isn't
    there.

  * LIQUIDITY IS A GATE, NOT A SCORE. An illiquid option cannot be exited at a
    fair price, which silently invalidates any backtested edge. Liquidity is
    measured in LOTS so index and stock options are comparable.

Public API
    propose_trade(underlying, bias, ...)   -> dict | None
    build_from_observation(obs, ...)       -> dict | None
    evaluate_exit(position, current_value) -> dict
"""
from __future__ import annotations

import logging
from typing import Dict, List, Optional

logger = logging.getLogger(__name__)

BULLISH, BEARISH = "BULLISH", "BEARISH"

LONG_CALL = "LONG_CALL"
LONG_PUT = "LONG_PUT"
BULL_CALL_SPREAD = "BULL_CALL_SPREAD"
BEAR_PUT_SPREAD = "BEAR_PUT_SPREAD"

# Risk budget per trade as a % of the options paper capital pool.
#
# Higher than the 1% equity mandate on purpose: an option debit is a KNOWN,
# capped max loss that cannot gap through a stop, whereas an equity stop can.
# 3% of a Rs 2L pool = Rs 6,000, which covers exactly one NIFTY debit spread
# (~Rs 5,000) — the smallest tradeable unit. With MAX_CONCURRENT = 4 the pool
# never has more than ~12% at risk simultaneously.
DEFAULT_RISK_PCT = 3.0

# Liquidity gates, expressed in LOTS so index and stock options compare fairly.
MIN_OI_LOTS = 100
MIN_VOLUME_LOTS = 20
# Widest acceptable bid-ask as a % of mid. Options routinely quote 5-10% wide;
# beyond ~12% the round-trip slippage swamps a typical target.
MAX_SPREAD_PCT = 12.0

# Days to expiry we are willing to trade.
MIN_DTE = 2          # below this, gamma/theta dominate direction
MAX_DTE = 45
PREFERRED_MIN_DTE = 5

# Premium-based exits (percent of entry cost).
TARGET_PCT = 50.0
STOP_PCT = 40.0
# Exit this many days before expiry regardless of P&L — the last sessions are
# where long premium bleeds fastest.
TIME_STOP_DTE = 1


def _lot_liquidity(quote: Optional[Dict], lot_size: int) -> Dict:
    """Normalise OI/volume into lots and measure the quoted spread."""
    quote = quote or {}
    lot_size = max(int(lot_size or 1), 1)
    oi = float(quote.get("oi") or 0.0)
    vol = float(quote.get("volume") or 0.0)
    bid, ask = quote.get("bid"), quote.get("ask")

    spread_pct = None
    if bid and ask and bid > 0 and ask > 0:
        mid = (bid + ask) / 2.0
        if mid > 0:
            spread_pct = round((ask - bid) / mid * 100.0, 2)

    return {
        "oi_lots": round(oi / lot_size, 1),
        "volume_lots": round(vol / lot_size, 1),
        "spread_pct": spread_pct,
        "bid": bid,
        "ask": ask,
    }


def _liquid_enough(liq: Dict, min_oi_lots: int = MIN_OI_LOTS,
                   min_vol_lots: int = MIN_VOLUME_LOTS,
                   max_spread_pct: float = MAX_SPREAD_PCT) -> bool:
    if liq["oi_lots"] < min_oi_lots:
        return False
    if liq["volume_lots"] < min_vol_lots:
        return False
    # A missing spread means depth was unavailable, not that it is tight —
    # allow it through on OI/volume evidence but never on spread alone.
    if liq["spread_pct"] is not None and liq["spread_pct"] > max_spread_pct:
        return False
    return True


def _row_for(chain: Dict, strike: float) -> Optional[Dict]:
    for row in chain.get("rows") or []:
        if abs(row.get("strike", 0) - strike) < 1e-6:
            return row
    return None


def _leg_from_chain(chain: Dict, strike: float, option_type: str,
                    side: str) -> Optional[Dict]:
    """Build a leg dict (contract + premium + liquidity) from a chain row."""
    row = _row_for(chain, strike)
    if not row:
        return None
    contract = row.get(option_type)
    if not contract:
        return None
    quote = contract.get("quote") or {}
    ltp = quote.get("ltp")
    if ltp is None or float(ltp) <= 0:
        return None

    liq = _lot_liquidity(quote, contract.get("lot_size", 1))
    return {
        "contract": contract,
        "tradingsymbol": contract.get("tradingsymbol"),
        "token": contract.get("token"),
        "underlying": contract.get("underlying"),
        "expiry": contract.get("expiry"),
        "strike": contract.get("strike"),
        "option_type": option_type,
        "lot_size": contract.get("lot_size"),
        "is_index": contract.get("is_index"),
        "side": side,
        "entry_premium": float(ltp),
        "liquidity": liq,
    }


def _pick_long_strike(chain: Dict, option_type: str,
                      spot: float) -> Optional[float]:
    """
    Long leg = the ATM strike. ATM maximises delta-per-rupee without paying the
    intrinsic premium of deep ITM or buying the near-zero delta of far OTM.
    """
    atm = chain.get("atm")
    if atm is not None:
        return atm
    strikes = [r["strike"] for r in (chain.get("rows") or [])]
    if not strikes:
        return None
    return min(strikes, key=lambda k: abs(k - spot))


def _pick_short_strike(chain: Dict, option_type: str, long_strike: float,
                       wall_strike: Optional[float]) -> Optional[float]:
    """
    Short leg for a debit spread.

    Prefer the OI wall when it sits the right side of the long strike — that is
    the level the market is already defending. Otherwise fall back to the next
    strike ~2 steps out, which keeps the spread wide enough to be worth the
    extra brokerage.
    """
    strikes = sorted(r["strike"] for r in (chain.get("rows") or []))
    if not strikes:
        return None

    if option_type == "CE":
        candidates = [k for k in strikes if k > long_strike]
    else:
        candidates = [k for k in strikes if k < long_strike]
    if not candidates:
        return None

    if wall_strike is not None:
        for k in candidates:
            if abs(k - wall_strike) < 1e-6:
                return k

    if option_type == "CE":
        return candidates[min(1, len(candidates) - 1)]
    return candidates[max(len(candidates) - 2, 0)]


def _size_lots(net_debit_per_lot: float, risk_amount: float,
               cash: float) -> int:
    """
    Lots such that the debit (the max loss) stays inside the risk budget and
    the cash pool. Returns 0 when even one lot is unaffordable — the caller
    must not "round up to 1" and quietly breach the risk mandate.
    """
    if net_debit_per_lot <= 0:
        return 0
    by_risk = int(risk_amount // net_debit_per_lot)
    by_cash = int(cash // net_debit_per_lot)
    return max(min(by_risk, by_cash), 0)


def propose_trade(underlying: str, bias: str, spot: Optional[float] = None,
                  expiry: Optional[str] = None, chain: Optional[Dict] = None,
                  risk_amount: Optional[float] = None,
                  cash: Optional[float] = None,
                  prefer_spread: bool = True,
                  wall_strike: Optional[float] = None,
                  min_oi_lots: int = MIN_OI_LOTS,
                  min_vol_lots: int = MIN_VOLUME_LOTS,
                  reason: Optional[str] = None,
                  signal_source: Optional[str] = None) -> Optional[Dict]:
    """
    Build a defined-risk options trade for a directional view.

    Returns a proposal dict ready for options_paper_engine.open_strategy(),
    or None with the reason recorded in the log when no valid trade exists.
    """
    import options_chain as oc
    import options_paper_engine as ope

    bias = (bias or "").upper()
    if bias not in (BULLISH, BEARISH):
        return None

    if chain is None:
        if expiry is None:
            expiry = oc.nearest_expiry(underlying, min_days=MIN_DTE)
        if not expiry:
            return None
        chain = oc.build_chain(underlying, expiry=expiry, width=8,
                               with_quotes=True, spot=spot)
    expiry = chain.get("expiry") or expiry
    spot = spot or chain.get("spot")
    if not spot or not expiry:
        return None
    if not chain.get("quotes_available"):
        return {"ok": False, "reason": "option quotes unavailable",
                "underlying": underlying, "bias": bias}

    dte = oc.years_to_expiry(expiry) * 365.0
    if dte < MIN_DTE:
        return {"ok": False, "reason": f"expiry too close ({dte:.1f} DTE)",
                "underlying": underlying, "bias": bias}
    if dte > MAX_DTE:
        return {"ok": False, "reason": f"expiry too far ({dte:.1f} DTE)",
                "underlying": underlying, "bias": bias}

    option_type = "CE" if bias == BULLISH else "PE"

    long_strike = _pick_long_strike(chain, option_type, spot)
    if long_strike is None:
        return {"ok": False, "reason": "no strikes available",
                "underlying": underlying, "bias": bias}

    long_leg = _leg_from_chain(chain, long_strike, option_type, ope.BUY)
    if long_leg is None:
        return {"ok": False, "reason": "long leg unpriced",
                "underlying": underlying, "bias": bias}
    if not _liquid_enough(long_leg["liquidity"], min_oi_lots, min_vol_lots):
        return {"ok": False,
                "reason": "long leg illiquid: " + str(long_leg["liquidity"]),
                "underlying": underlying, "bias": bias}

    legs: List[Dict] = [long_leg]
    strategy = LONG_CALL if option_type == "CE" else LONG_PUT

    if prefer_spread:
        short_strike = _pick_short_strike(chain, option_type, long_strike,
                                          wall_strike)
        if short_strike is not None:
            short_leg = _leg_from_chain(chain, short_strike, option_type,
                                        ope.SELL)
            # Only take the spread if the short leg is liquid AND actually
            # reduces cost; otherwise the extra leg is pure friction.
            if (short_leg is not None
                    and _liquid_enough(short_leg["liquidity"], min_oi_lots,
                                       min_vol_lots)
                    and short_leg["entry_premium"] < long_leg["entry_premium"]):
                legs.append(short_leg)
                strategy = (BULL_CALL_SPREAD if option_type == "CE"
                            else BEAR_PUT_SPREAD)

    lot_size = int(long_leg["lot_size"] or 1)
    net_debit_per_unit = sum(
        (1.0 if leg["side"] == ope.BUY else -1.0) * leg["entry_premium"]
        for leg in legs
    )
    if net_debit_per_unit <= 0:
        return {"ok": False, "reason": "net credit structure rejected",
                "underlying": underlying, "bias": bias}
    net_debit_per_lot = net_debit_per_unit * lot_size

    if cash is None or risk_amount is None:
        state = ope.get_portfolio_state()
        if cash is None:
            cash = state["cash"]
        if risk_amount is None:
            risk_amount = state["initial_capital"] * DEFAULT_RISK_PCT / 100.0

    lots = _size_lots(net_debit_per_lot, risk_amount, cash)
    if lots < 1:
        return {"ok": False,
                "reason": (f"one lot costs {net_debit_per_lot:,.0f} which "
                           f"exceeds risk budget {risk_amount:,.0f} "
                           f"or cash {cash:,.0f}"),
                "underlying": underlying, "bias": bias,
                "net_debit_per_lot": round(net_debit_per_lot, 2)}

    for leg in legs:
        leg["lots"] = lots

    total_debit = net_debit_per_lot * lots
    target_premium = round(net_debit_per_unit * (1 + TARGET_PCT / 100.0), 2)
    stop_premium = round(net_debit_per_unit * (1 - STOP_PCT / 100.0), 2)

    max_profit = None
    if len(legs) == 2:
        width = abs(legs[0]["strike"] - legs[1]["strike"])
        max_profit = round((width - net_debit_per_unit) * lot_size * lots, 2)

    greeks = {}
    try:
        greeks = oc.enrich_greeks(long_leg["contract"],
                                 long_leg["entry_premium"], spot)
    except Exception:
        pass

    return {
        "ok": True,
        "strategy": strategy,
        "underlying": (underlying or "").upper(),
        "expiry": expiry,
        "bias": bias,
        "direction": bias,
        "spot": round(spot, 2),
        "dte": round(dte, 2),
        "legs": legs,
        "lots": lots,
        "lot_size": lot_size,
        "net_debit_per_unit": round(net_debit_per_unit, 2),
        "net_debit_per_lot": round(net_debit_per_lot, 2),
        "total_debit": round(total_debit, 2),
        "max_loss": round(total_debit, 2),
        "max_profit": max_profit,
        "target_premium": target_premium,
        "stop_premium": stop_premium,
        "risk_amount": round(risk_amount, 2),
        "greeks": greeks,
        "reason": reason,
        "signal_source": signal_source,
    }


def build_from_observation(obs: Dict, risk_amount: Optional[float] = None,
                           cash: Optional[float] = None,
                           prefer_spread: bool = True) -> Optional[Dict]:
    """
    Convert an options_oi_scanner observation into a trade proposal.

    The scanner's bias already encodes the confluence direction:
      SUPPORT_PUT_OI      -> BULLISH  (writers defending support)
      RESISTANCE_CALL_OI  -> BEARISH  (writers capping upside)

    The matched wall strike is passed through so the spread's short leg can be
    placed exactly at the level the market is defending.
    """
    if not obs or obs.get("error") or not obs.get("watchlist"):
        return None
    top = obs.get("top_match") or {}
    bias = top.get("bias") or obs.get("bias")
    if not bias:
        return None

    # For a bullish view the ceiling is the call wall; for bearish, the floor
    # is the put wall. That is the strike worth selling against.
    if bias == BULLISH:
        wall = (obs.get("call_wall") or {}).get("strike")
    else:
        wall = (obs.get("put_wall") or {}).get("strike")

    reason = (f"{top.get('kind')} level={top.get('level')} "
              f"strike={top.get('strike')} oi_ratio={top.get('oi_ratio')}x "
              f"gap={top.get('gap_pct')}%")

    return propose_trade(
        obs.get("symbol"), bias, spot=obs.get("spot"),
        expiry=obs.get("expiry"), risk_amount=risk_amount, cash=cash,
        prefer_spread=prefer_spread, wall_strike=wall,
        reason=reason, signal_source="oi_confluence",
    )


def evaluate_exit(position: Dict, current_value: Optional[float],
                  dte: Optional[float] = None) -> Dict:
    """
    Decide whether an open options position should be closed.

    Rules, in priority order:
      1. TIME_STOP  — expiry is imminent; long premium decays fastest here.
      2. STOP       — value fell to/below the stop level.
      3. TARGET     — value reached/exceeded the target level.
    Returns {'action': 'HOLD'|'EXIT', 'reason': str, ...}.
    """
    cost = float(position.get("net_debit_total") or 0)
    result = {"action": "HOLD", "reason": None, "position_id": position.get("id"),
              "current_value": current_value, "cost_basis": round(cost, 2),
              "unrealized_pnl": None, "unrealized_pct": None}

    if dte is None:
        try:
            import options_chain as oc
            dte = oc.years_to_expiry(position.get("expiry")) * 365.0
        except Exception:
            dte = None

    if dte is not None and dte <= TIME_STOP_DTE:
        result["action"] = "EXIT"
        result["reason"] = "TIME_STOP"

    if current_value is None:
        # Cannot value the position: never invent a P&L-based exit, but a
        # time stop is still valid because it depends only on the calendar.
        return result

    unreal = round(current_value - cost, 2)
    result["unrealized_pnl"] = unreal
    result["unrealized_pct"] = round((unreal / cost) * 100.0, 2) if cost else None
    if result["action"] == "EXIT":
        return result

    lots = int(position.get("lots") or 1)
    lot_size = int(position.get("lot_size") or 1)
    units = max(lots * lot_size, 1)
    per_unit_value = current_value / units

    stop = position.get("stop_premium")
    target = position.get("target_premium")

    if stop is not None and per_unit_value <= float(stop):
        result["action"] = "EXIT"
        result["reason"] = "STOP"
    elif target is not None and per_unit_value >= float(target):
        result["action"] = "EXIT"
        result["reason"] = "TARGET"

    return result
