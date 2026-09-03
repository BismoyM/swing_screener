#!/usr/bin/env python3
"""options_backtest.py -- historical backtest for the S/R x OI confluence
options strategy (Analysis tier).

WHAT THIS TESTS
    The exact strategy implemented by options_oi_scanner + options_strategy:
    find a support/resistance level, check whether option Open Interest is
    concentrated at the same strike, and if so buy a defined-risk debit spread
    in the direction the wall implies.

WHY IT CAN BE TESTED AT ALL
    NSE's F&O bhavcopy archive publishes, for every contract and every trading
    day: OHLC, settlement price, Open Interest, OI change, traded volume, lot
    size and the underlying price. That is the whole input set the strategy
    needs, so this is a genuine replay -- not a Black-Scholes reconstruction
    with an assumed volatility.

HOW IT AVOIDS LYING TO ME
    A backtest's default failure mode is flattering the strategy. The specific
    defences here, each of which materially lowers the reported return:

    * No lookahead. Levels on day D are computed only from data up to D. The
      signal is generated on D and filled on D+1 (``entry_delay=1``), because
      a level confirmed by D's close cannot be traded at D's close.
    * Real charges. Uses options_paper_engine.calculate_option_charges -- the
      same F&O rates as the paper book (Rs 20 flat/order, STT 0.10% on sell
      premium). A flat round trip on a Rs 5,000 spread costs ~2.1%.
    * Explicit slippage. Bhavcopy gives close/settlement, never bid/ask. Filling
      at the close is fiction for options, where spreads are wide. Every fill is
      penalised by SLIPPAGE_PCT in the adverse direction, on both legs, both
      ways. This is the single biggest honesty lever in the file.
    * Liquidity gate. Contracts with no volume, or OI below a floor, are not
      tradable. Backtests that fill dead strikes produce beautiful nonsense.
    * Expiry settlement. A position carried to expiry settles at intrinsic
      value against the underlying, not at some last-seen premium.
    * Shared code path. Levels and walls come from options_oi_scanner's own
      functions, so this cannot drift into testing a different strategy than
      the one that actually runs.

    Even so: this is IN-SAMPLE. Per the evidence firewall, a backtest result can
    never rank above SUGGESTIVE. Earning REPEATED/ROBUST requires new forward
    data. See options_learning.py.

UNITS WARNING
    Verified empirically against the archive, NSE's UDiFF bhavcopy MIXES units:
    OpnIntrst is in SHARES (93-100% of values divide exactly by lot size) while
    TtlTradgVol is in CONTRACTS (~0% do). The live Angel feed also reports OI in
    shares. HistoryProvider.get_chain normalises OI to contracts at the adapter
    boundary, so everything below this line sees contracts only.

    Wall detection is ratio-based (a strike's OI vs the chain median) and a ratio
    is unaffected by a constant unit factor -- which is why the same threshold is
    valid on either feed. Absolute floors are NOT unit-invariant: MIN_OI_LOTS is
    in contracts and depends on that normalisation being applied.

CLI::

    python3 options_backtest.py --symbols NIFTY,BANKNIFTY --start 2025-01-01
    python3 options_backtest.py --sweep wall_ratio=1.5,2.0,2.5,3.0
    python3 options_backtest.py --report --json
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import random
import sys
from dataclasses import dataclass, field, asdict
from datetime import date, datetime, timedelta
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

logger = logging.getLogger(__name__)

BULLISH = "BULLISH"
BEARISH = "BEARISH"

# ── defaults (mirror production constants; overridable per-run for sweeps) ────
DEFAULT_CAPITAL = 200_000.0
DEFAULT_RISK_PCT = 3.0
MAX_CONCURRENT = 4

# Fills are penalised by this much on every leg, every direction. Options
# bid/ask spreads on anything but front-month index ATM are wide; assuming a
# close-price fill would overstate returns badly.
SLIPPAGE_PCT = 2.0

# Liquidity floors, in LOTS (bhavcopy OI units).
MIN_OI_LOTS = 100
MIN_VOLUME_LOTS = 20

MIN_DTE = 2
MAX_DTE = 45
TARGET_PCT = 50.0
STOP_PCT = 40.0
TIME_STOP_DTE = 1


@dataclass
class BacktestConfig:
    """Every knob the strategy exposes, so sweeps vary one thing at a time."""
    capital: float = DEFAULT_CAPITAL
    risk_pct: float = DEFAULT_RISK_PCT
    max_concurrent: int = MAX_CONCURRENT

    # signal
    wall_ratio: float = 1.5          # OI concentration needed to call it a wall
    confluence_tol_pct: float = 1.0  # how close level and strike must be
    min_touches: int = 1             # level tested at least this many times
    pivot_k: int = 3
    level_band_pct: float = 12.0
    lookback_days: int = 200

    # structure
    prefer_spread: bool = True
    min_dte: int = MIN_DTE
    max_dte: int = MAX_DTE

    # exits
    target_pct: float = TARGET_PCT
    stop_pct: float = STOP_PCT
    time_stop_dte: int = TIME_STOP_DTE
    max_hold_days: int = 30

    # frictions
    slippage_pct: float = SLIPPAGE_PCT
    min_oi_lots: int = MIN_OI_LOTS
    min_volume_lots: int = MIN_VOLUME_LOTS

    # tradeability floors -- see build_trade for why these exist
    min_premium: float = 1.0          # NSE tick is 0.05; below ~1.0 the
                                      # bid/ask swamps any modelled edge
    min_net_debit: float = 0.5        # a 0.002 spread debit is rounding noise
    max_oi_participation_pct: float = 5.0   # cannot be the whole strike

    # execution realism
    entry_delay: int = 1             # signal on D, fill on D+1

    def label(self) -> str:
        return (f"wall{self.wall_ratio}_tol{self.confluence_tol_pct}"
                f"_tgt{self.target_pct}_stop{self.stop_pct}"
                f"_slip{self.slippage_pct}")


# ── data provider protocol ───────────────────────────────────────────────────

class HistoryProvider(object):
    """Adapter over options_history.py (the NSE bhavcopy archive).

    Two jobs beyond plumbing:

    1. options_history returns pandas DataFrames; the engine works in plain
       dicts, so this converts once at the boundary.
    2. Bhavcopy's underlying series is a single settlement price per day -- no
       high/low. Production computes S/R from real OHLC candles, so using
       close-only here would silently backtest a DIFFERENT level model than the
       one that runs live. This therefore prefers real OHLC candles and falls
       back to the bhavcopy print only when candles are unavailable, flagging
       which was used.
    """

    def __init__(self, module: Any = None, use_real_ohlc: bool = True):
        if module is None:
            import options_history as module  # noqa: F811 (late import by design)
        self._m = module
        self._use_real_ohlc = use_real_ohlc
        self._ohlc_cache: Dict[str, Optional[List[Dict]]] = {}
        self.ohlc_source: Dict[str, str] = {}

    # -- helpers ------------------------------------------------------------
    @staticmethod
    def _records(df: Any) -> List[Dict]:
        """DataFrame (or list) -> list of plain dicts, NaN -> None."""
        if df is None:
            return []
        if isinstance(df, list):
            return df
        if hasattr(df, "empty"):
            if df.empty:
                return []
            out = []
            for rec in df.to_dict("records"):
                clean = {}
                for k, v in rec.items():
                    clean[k] = None if v is None or v != v else v
                out.append(clean)
            return out
        return list(df)

    # -- pass-through -------------------------------------------------------
    def available_dates(self, symbol: Optional[str] = None) -> List[date]:
        return [d for d in (_as_date(x) for x in
                            self._m.available_dates(symbol)) if d]

    def expiries_for(self, symbol: str, trade_date: date) -> List[date]:
        return [e for e in (_as_date(x) for x in
                            self._m.expiries_for(symbol, trade_date)) if e]

    def get_chain(self, symbol: str, trade_date: date,
                  expiry: Optional[date] = None) -> List[Dict]:
        exp = expiry.isoformat() if hasattr(expiry, "isoformat") else expiry
        rows = self._records(self._m.get_chain(symbol, trade_date, expiry=exp))
        # UNITS. NSE's UDiFF bhavcopy mixes them, verified empirically against
        # the archive: OpnIntrst is in SHARES (93-100% of values divide exactly
        # by lot size) while TtlTradgVol is in CONTRACTS (~0% divide by lot).
        # options_history surfaces OpnIntrst under the name "oi_lots", which is
        # a misnomer. Normalise here -- the adapter is the units boundary -- so
        # the engine only ever sees contracts and the absolute liquidity floor
        # means what it says. Wall detection is ratio-based and so is immune to
        # this, but MIN_OI_LOTS is not: unconverted, it was ~lot_size times too
        # loose and the gate was effectively off.
        for r in rows:
            if "volume_lots" not in r:
                r["volume_lots"] = r.get("volume")
            raw_oi = _num(r.get("oi_lots"))
            lot = _num(r.get("lot_size")) or 0.0
            r["oi_shares"] = raw_oi
            if raw_oi is not None and lot > 0:
                r["oi_lots"] = raw_oi / lot
        return rows

    def get_contract_series(self, symbol: str, expiry: date, strike: float,
                            option_type: str, start: date,
                            end: date) -> List[Dict]:
        exp = expiry.isoformat() if hasattr(expiry, "isoformat") else expiry
        return self._records(self._m.get_contract_series(
            symbol, exp, strike, option_type, start, end))

    # -- underlying ---------------------------------------------------------
    def _real_ohlc(self, symbol: str) -> Optional[List[Dict]]:
        if symbol in self._ohlc_cache:
            return self._ohlc_cache[symbol]
        bars = None
        try:
            import options_chain as oc
            df = oc.get_underlying_candles(symbol, days=1500)
            if df is not None and len(df):
                bars = []
                for ts, row in df.iterrows():
                    d = _as_date(getattr(ts, "date", lambda: ts)())
                    if d is None:
                        continue
                    bars.append({"date": d,
                                 "open": _num(row.get("Open")),
                                 "high": _num(row.get("High")),
                                 "low": _num(row.get("Low")),
                                 "close": _num(row.get("Close"))})
        except Exception as exc:
            logger.debug("real OHLC unavailable for %s: %s", symbol, exc)
            bars = None
        self._ohlc_cache[symbol] = bars
        return bars

    def get_underlying_series(self, symbol: str, start: date,
                              end: date) -> List[Dict]:
        rows = self._records(self._m.get_underlying_series(symbol, start, end))
        bhav = {}
        for r in rows:
            d = _as_date(r.get("trade_date") or r.get("date"))
            px = _num(r.get("underlying_price") or r.get("close"))
            if d and px is not None:
                bhav[d] = px
        if not bhav:
            return []

        if self._use_real_ohlc:
            bars = self._real_ohlc(symbol)
            if bars:
                by_date = {b["date"]: b for b in bars}
                merged = []
                for d in sorted(bhav):
                    b = by_date.get(d)
                    if b and b.get("high") is not None and b.get("low") is not None:
                        merged.append({"date": d, "open": b.get("open"),
                                       "high": b["high"], "low": b["low"],
                                       "close": b.get("close") or bhav[d]})
                # Only accept the candle path if it covers most of the window;
                # a thin overlap would quietly shorten the backtest.
                if len(merged) >= 0.8 * len(bhav):
                    self.ohlc_source[symbol] = "candles"
                    return merged

        self.ohlc_source[symbol] = "bhavcopy_close_only"
        return [{"date": d, "open": bhav[d], "high": bhav[d],
                 "low": bhav[d], "close": bhav[d]} for d in sorted(bhav)]


# ── helpers ──────────────────────────────────────────────────────────────────

def _as_date(v: Any) -> Optional[date]:
    if v is None:
        return None
    if isinstance(v, date) and not isinstance(v, datetime):
        return v
    if isinstance(v, datetime):
        return v.date()
    try:
        return datetime.strptime(str(v)[:10], "%Y-%m-%d").date()
    except Exception:
        return None


def _num(v: Any) -> Optional[float]:
    """Blank/absent stays None. A zero premium is NOT the same as unknown."""
    if v is None or v == "":
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    if f != f:  # NaN
        return None
    return f


def _median(vals: Sequence[float]) -> float:
    vals = sorted(v for v in vals if v is not None)
    if not vals:
        return 0.0
    mid = len(vals) // 2
    if len(vals) % 2:
        return float(vals[mid])
    return float((vals[mid - 1] + vals[mid]) / 2.0)


def _dte(trade_date: date, expiry: date) -> int:
    return (expiry - trade_date).days


# ── signal generation (delegates to the production scanner) ──────────────────

def find_levels_asof(closes: Sequence[float], highs: Sequence[float],
                     lows: Sequence[float], spot: float,
                     cfg: BacktestConfig) -> Dict[str, List[Dict]]:
    """Support/resistance from history up to and including today. No lookahead.

    Uses options_oi_scanner's own pivot + cluster functions so the backtest can
    never drift from the live implementation.
    """
    import options_oi_scanner as ois

    if len(closes) < (cfg.pivot_k * 2 + 2):
        return {"support": [], "resistance": []}

    swings = ois._swing_levels(list(highs), list(lows), k=cfg.pivot_k)
    sup = ois._cluster(swings["support"])
    res = ois._cluster(swings["resistance"])

    band = spot * cfg.level_band_pct / 100.0

    def _near(items: List[Dict], below: bool) -> List[Dict]:
        out = []
        for it in items:
            lvl = it["level"]
            if abs(lvl - spot) > band:
                continue
            if below and lvl > spot:
                continue
            if not below and lvl < spot:
                continue
            if it.get("touches", 1) < cfg.min_touches:
                continue
            it = dict(it)
            it["dist_pct"] = round((lvl - spot) / spot * 100.0, 2)
            out.append(it)
        return sorted(out, key=lambda d: abs(d["dist_pct"]))

    return {"support": _near(sup, True), "resistance": _near(res, False)}


def walls_from_chain(rows: Sequence[Dict], cfg: BacktestConfig) -> Dict:
    """Highest-OI call and put strike, with concentration ratio vs the median.

    ``rows`` are bhavcopy records for one symbol/expiry/date.
    """
    calls, puts = {}, {}
    for r in rows:
        strike = _num(r.get("strike"))
        oi = _num(r.get("oi_lots"))
        if strike is None or oi is None or oi <= 0:
            continue
        ot = (r.get("option_type") or "").upper()
        if ot == "CE":
            calls[strike] = oi
        elif ot == "PE":
            puts[strike] = oi

    def _wall(book: Dict[float, float]) -> Optional[Dict]:
        if not book:
            return None
        med = _median(list(book.values()))
        strike = max(book, key=lambda k: book[k])
        ratio = (book[strike] / med) if med else 0.0
        return {"strike": strike, "oi": book[strike], "ratio": round(ratio, 2),
                "is_wall": ratio >= cfg.wall_ratio}

    total_c, total_p = sum(calls.values()), sum(puts.values())
    return {
        "call_wall": _wall(calls), "put_wall": _wall(puts),
        "pcr": round(total_p / total_c, 3) if total_c else None,
        "total_call_oi": total_c, "total_put_oi": total_p,
    }


def confluence(levels: Dict[str, List[Dict]], walls: Dict, spot: float,
               cfg: BacktestConfig) -> Optional[Dict]:
    """Best support-x-put-wall or resistance-x-call-wall coincidence, if any."""
    matches: List[Dict] = []

    pw = walls.get("put_wall")
    if pw and pw.get("is_wall"):
        for lvl in levels.get("support", []):
            gap = abs(lvl["level"] - pw["strike"]) / spot * 100.0
            if gap <= cfg.confluence_tol_pct:
                matches.append({"kind": "SUPPORT_PUT_OI", "bias": BULLISH,
                                "level": lvl["level"], "strike": pw["strike"],
                                "oi_ratio": pw["ratio"], "gap_pct": round(gap, 3),
                                "touches": lvl.get("touches", 1)})

    cw = walls.get("call_wall")
    if cw and cw.get("is_wall"):
        for lvl in levels.get("resistance", []):
            gap = abs(lvl["level"] - cw["strike"]) / spot * 100.0
            if gap <= cfg.confluence_tol_pct:
                matches.append({"kind": "RESISTANCE_CALL_OI", "bias": BEARISH,
                                "level": lvl["level"], "strike": cw["strike"],
                                "oi_ratio": cw["ratio"], "gap_pct": round(gap, 3),
                                "touches": lvl.get("touches", 1)})

    if not matches:
        return None
    matches.sort(key=lambda m: (m["gap_pct"], -m["oi_ratio"]))
    return matches[0]


# ── trade construction ───────────────────────────────────────────────────────

def _chain_index(rows: Sequence[Dict]) -> Dict[Tuple[float, str], Dict]:
    out = {}
    for r in rows:
        strike = _num(r.get("strike"))
        ot = (r.get("option_type") or "").upper()
        if strike is None or ot not in ("CE", "PE"):
            continue
        out[(strike, ot)] = r
    return out


def _tradable(row: Optional[Dict], cfg: BacktestConfig) -> bool:
    """A contract we could plausibly have filled."""
    if not row:
        return False
    px = _num(row.get("close"))
    if px is None or px <= 0:
        return False
    oi = _num(row.get("oi_lots")) or 0.0
    vol = _num(row.get("volume_lots")) or 0.0
    return oi >= cfg.min_oi_lots and vol >= cfg.min_volume_lots


def _fill(premium: float, side: str, cfg: BacktestConfig) -> float:
    """Adverse-direction slippage: pay up to buy, receive less to sell."""
    adj = premium * cfg.slippage_pct / 100.0
    return premium + adj if side == "BUY" else max(premium - adj, 0.01)


def build_trade(symbol: str, signal: Dict, rows: Sequence[Dict], spot: float,
                trade_date: date, expiry: date, cfg: BacktestConfig,
                cash: float) -> Optional[Dict]:
    """Turn a confluence signal into a fillable debit spread (or naked long)."""
    idx = _chain_index(rows)
    strikes = sorted({k for (k, _) in idx})
    if not strikes:
        return None

    option_type = "CE" if signal["bias"] == BULLISH else "PE"
    atm = min(strikes, key=lambda k: abs(k - spot))

    long_row = idx.get((atm, option_type))
    if not _tradable(long_row, cfg):
        return None
    lot_size = int(_num(long_row.get("lot_size")) or 0)
    if lot_size <= 0:
        return None

    long_px = _fill(_num(long_row["close"]), "BUY", cfg)
    legs = [{"strike": atm, "option_type": option_type, "side": "BUY",
             "entry_premium": long_px, "lot_size": lot_size,
             "oi_lots": _num(long_row.get("oi_lots"))}]

    # Short leg: prefer the defended wall strike -- that is the whole thesis.
    if cfg.prefer_spread:
        wall = signal.get("strike")
        if option_type == "CE":
            cands = [k for k in strikes if k > atm]
        else:
            cands = [k for k in strikes if k < atm]
        short_strike = None
        if wall is not None and wall in cands:
            short_strike = wall
        elif cands:
            short_strike = (cands[min(1, len(cands) - 1)] if option_type == "CE"
                            else cands[max(len(cands) - 2, 0)])
        short_row = idx.get((short_strike, option_type)) if short_strike else None
        if _tradable(short_row, cfg):
            short_px = _fill(_num(short_row["close"]), "SELL", cfg)
            if short_px < long_px:
                legs.append({"strike": short_strike, "option_type": option_type,
                             "side": "SELL", "entry_premium": short_px,
                             "lot_size": lot_size,
                             "oi_lots": _num(short_row.get("oi_lots"))})

    net_debit_unit = sum((1 if l["side"] == "BUY" else -1) * l["entry_premium"]
                         for l in legs)
    if net_debit_unit <= 0:
        return None

    # Reject prices that are not really prices. NSE's option tick is Rs 0.05, so
    # a leg quoted at 0.05 has a one-tick bid/ask -- a 100% spread -- and a
    # spread whose legs are 0.051 and 0.049 nets to Rs 0.002, which is rounding
    # noise rather than something anyone can transact at. Sizing divides by that
    # debit, so without this gate the lot count explodes: one LT spread sized to
    # 17,142 lots (3 million shares) and "made" Rs 10.9 crore.
    #
    # The floor applies to the BUY leg only. A cheap short wing is normal and
    # desirable -- that is what makes a spread cheap -- but the leg you actually
    # pay for has to be a real, quotable price.
    long_prem = _num(legs[0].get("entry_premium"))
    if long_prem is None or long_prem < cfg.min_premium:
        return None
    if net_debit_unit < cfg.min_net_debit:
        return None

    debit_per_lot = net_debit_unit * lot_size

    risk_amount = cfg.capital * cfg.risk_pct / 100.0
    lots = int(min(risk_amount // debit_per_lot, cash // debit_per_lot))

    # You cannot be an unlimited share of a strike's open interest. Capping
    # participation is what stops the sizer from assuming infinite depth in a
    # contract that only has a few hundred lots outstanding.
    if cfg.max_oi_participation_pct > 0:
        leg_caps = []
        for l in legs:
            oi = _num(l.get("oi_lots"))
            if oi and oi > 0:
                leg_caps.append(int(oi * cfg.max_oi_participation_pct / 100.0))
        if leg_caps:
            lots = min(lots, max(0, min(leg_caps)))

    if lots < 1:
        return None

    for leg in legs:
        leg["lots"] = lots
        leg["qty"] = lots * lot_size

    strategy = ("BULL_CALL_SPREAD" if option_type == "CE" else "BEAR_PUT_SPREAD")
    if len(legs) == 1:
        strategy = "LONG_CALL" if option_type == "CE" else "LONG_PUT"

    return {
        "symbol": symbol, "strategy": strategy, "bias": signal["bias"],
        "option_type": option_type, "expiry": expiry, "entry_date": trade_date,
        "entry_spot": spot, "legs": legs, "lots": lots, "lot_size": lot_size,
        "net_debit_unit": round(net_debit_unit, 2),
        "total_debit": round(debit_per_lot * lots, 2),
        "target_unit": round(net_debit_unit * (1 + cfg.target_pct / 100.0), 2),
        "stop_unit": round(net_debit_unit * (1 - cfg.stop_pct / 100.0), 2),
        "signal": signal,
    }


# ── position valuation and exit ──────────────────────────────────────────────

def _intrinsic(strike: float, option_type: str, underlying: float) -> float:
    if option_type == "CE":
        return max(underlying - strike, 0.0)
    return max(strike - underlying, 0.0)


def value_position(trade: Dict, idx: Dict[Tuple[float, str], Dict],
                   underlying: Optional[float],
                   at_expiry: bool = False) -> Optional[float]:
    """Per-unit net value of the spread. None when any leg cannot be priced."""
    total = 0.0
    for leg in trade["legs"]:
        key = (leg["strike"], leg["option_type"])
        row = idx.get(key)
        px = _num(row.get("close")) if row else None
        if px is None and at_expiry and underlying is not None:
            px = _intrinsic(leg["strike"], leg["option_type"], underlying)
        if px is None:
            return None
        total += (1 if leg["side"] == "BUY" else -1) * px
    return total


def close_trade(trade: Dict, exit_date: date, exit_unit: float, reason: str,
                cfg: BacktestConfig, exit_spot: Optional[float] = None) -> Dict:
    """Settle a position, applying slippage and the real F&O charge schedule."""
    from options_paper_engine import calculate_option_charges

    charge_legs = []
    gross = 0.0
    for leg in trade["legs"]:
        # exit fill is the mirror of the entry: selling a long, buying a short
        raw = leg.get("_exit_premium")
        if raw is None:
            raw = 0.0
        exit_side = "SELL" if leg["side"] == "BUY" else "BUY"
        filled = _fill(raw, exit_side, cfg)
        leg["exit_premium"] = round(filled, 2)
        sign = 1 if leg["side"] == "BUY" else -1
        gross += sign * (filled - leg["entry_premium"]) * leg["qty"]
        charge_legs.append({"side": leg["side"], "qty": leg["qty"],
                            "entry_premium": leg["entry_premium"],
                            "exit_premium": filled})

    charges = calculate_option_charges(charge_legs)
    out = dict(trade)
    out.update({
        "exit_date": exit_date,
        "exit_reason": reason,
        "exit_unit": round(exit_unit, 2),
        "exit_spot": exit_spot,
        "gross_pnl": round(gross, 2),
        "charges_total": round(charges["total"], 2),
        "net_pnl": round(gross - charges["total"], 2),
        "days_held": (exit_date - trade["entry_date"]).days,
    })
    out["return_pct"] = (round(out["net_pnl"] / trade["total_debit"] * 100.0, 2)
                         if trade["total_debit"] else None)
    return out


# ── the replay loop ──────────────────────────────────────────────────────────

def backtest_symbol(provider: HistoryProvider, symbol: str,
                    start: date, end: date,
                    cfg: Optional[BacktestConfig] = None) -> Dict:
    """Replay one underlying day by day. Returns trades + diagnostics."""
    cfg = cfg or BacktestConfig()

    und = provider.get_underlying_series(symbol, start, end)
    und = [u for u in und if _num(u.get("close")) is not None]
    und.sort(key=lambda u: _as_date(u["date"]))
    if len(und) < cfg.pivot_k * 2 + 4:
        return {"symbol": symbol, "trades": [], "open_at_end": [],
                "error": "insufficient underlying history",
                "days": len(und), "signals": 0}

    closes: List[float] = []
    highs: List[float] = []
    lows: List[float] = []

    open_trades: List[Dict] = []
    closed: List[Dict] = []
    cash = cfg.capital
    signals = 0
    pending: List[Dict] = []          # signals awaiting their delayed fill
    skipped_no_fill = 0

    for bar in und:
        d = _as_date(bar["date"])
        spot = _num(bar["close"])
        highs.append(_num(bar.get("high")) or spot)
        lows.append(_num(bar.get("low")) or spot)
        closes.append(spot)

        # ---- 1. manage existing positions (before any new entry) ----------
        still_open: List[Dict] = []
        for tr in open_trades:
            exp = _as_date(tr["expiry"])
            rows = provider.get_chain(symbol, d, expiry=exp)
            idx = _chain_index(rows)
            at_exp = exp is not None and d >= exp
            val = value_position(tr, idx, spot, at_expiry=at_exp)

            for leg in tr["legs"]:
                row = idx.get((leg["strike"], leg["option_type"]))
                px = _num(row.get("close")) if row else None
                if px is None and at_exp:
                    px = _intrinsic(leg["strike"], leg["option_type"], spot)
                leg["_exit_premium"] = px if px is not None else leg.get(
                    "_exit_premium", leg["entry_premium"])

            if val is None:
                still_open.append(tr)
                continue

            dte_left = _dte(d, exp) if exp else 99
            held = (d - tr["entry_date"]).days
            reason = None
            if at_exp:
                reason = "EXPIRY"
            elif dte_left <= cfg.time_stop_dte:
                reason = "TIME_STOP"
            elif val <= tr["stop_unit"]:
                reason = "STOP"
            elif val >= tr["target_unit"]:
                reason = "TARGET"
            elif held >= cfg.max_hold_days:
                reason = "MAX_HOLD"

            if reason:
                done = close_trade(tr, d, val, reason, cfg, exit_spot=spot)
                cash += tr["total_debit"] + done["net_pnl"]
                closed.append(done)
            else:
                still_open.append(tr)
        open_trades = still_open

        # ---- 2. fill signals raised on an earlier day ---------------------
        ready, waiting = [], []
        for p in pending:
            if (d - p["signal_date"]).days >= cfg.entry_delay:
                ready.append(p)
            else:
                waiting.append(p)
        pending = waiting

        for p in ready:
            if len(open_trades) >= cfg.max_concurrent:
                continue
            exp = p["expiry"]
            rows = provider.get_chain(symbol, d, expiry=exp)
            if not rows:
                skipped_no_fill += 1
                continue
            tr = build_trade(symbol, p["signal"], rows, spot, d, exp, cfg, cash)
            if not tr:
                skipped_no_fill += 1
                continue
            cash -= tr["total_debit"]
            open_trades.append(tr)

        # ---- 3. look for a new signal on today's data ---------------------
        if len(open_trades) + len(pending) >= cfg.max_concurrent:
            continue
        if len(closes) < cfg.lookback_days // 4:
            continue

        lb = cfg.lookback_days
        levels = find_levels_asof(closes[-lb:], highs[-lb:], lows[-lb:],
                                  spot, cfg)
        if not levels["support"] and not levels["resistance"]:
            continue

        expiries = [e for e in (_as_date(x) for x in
                                provider.expiries_for(symbol, d)) if e]
        expiries = [e for e in expiries
                    if cfg.min_dte <= _dte(d, e) <= cfg.max_dte]
        if not expiries:
            continue
        expiry = min(expiries)

        rows = provider.get_chain(symbol, d, expiry=expiry)
        if not rows:
            continue
        walls = walls_from_chain(rows, cfg)
        sig = confluence(levels, walls, spot, cfg)
        if not sig:
            continue
        signals += 1
        sig = dict(sig)
        sig["pcr"] = walls.get("pcr")
        pending.append({"signal_date": d, "signal": sig, "expiry": expiry})

    return {
        "symbol": symbol,
        "config": cfg.label(),
        "trades": closed,
        "open_at_end": open_trades,
        "days": len(und),
        "signals": signals,
        "skipped_no_fill": skipped_no_fill,
        "start": und[0]["date"] if und else None,
        "end": und[-1]["date"] if und else None,
    }


# ── statistics ───────────────────────────────────────────────────────────────

def compute_stats(trades: Sequence[Dict], capital: float) -> Dict:
    """Headline performance. Net-of-charges everywhere -- gross is a vanity metric."""
    n = len(trades)
    base = {"trades": n, "wins": 0, "losses": 0, "win_rate": None,
            "gross_pnl": 0.0, "charges": 0.0, "net_pnl": 0.0,
            "profit_factor": None, "avg_win": None, "avg_loss": None,
            "expectancy": None, "max_drawdown": 0.0, "max_drawdown_pct": None,
            "return_pct": 0.0, "avg_days_held": None, "best": None, "worst": None,
            "charges_pct_of_gross": None}
    if not n:
        return base

    nets = [t["net_pnl"] for t in trades]
    wins = [x for x in nets if x > 0]
    losses = [x for x in nets if x <= 0]

    gross = sum(t.get("gross_pnl", 0.0) for t in trades)
    charges = sum(t.get("charges_total", 0.0) for t in trades)
    net = sum(nets)

    gp = sum(wins)
    gl = abs(sum(losses))

    # drawdown on the cumulative net equity curve
    peak, dd = 0.0, 0.0
    eq = 0.0
    for x in nets:
        eq += x
        peak = max(peak, eq)
        dd = min(dd, eq - peak)

    days = [t.get("days_held") for t in trades if t.get("days_held") is not None]

    base.update({
        "wins": len(wins), "losses": len(losses),
        "win_rate": round(len(wins) / n * 100.0, 1),
        "gross_pnl": round(gross, 2),
        "charges": round(charges, 2),
        "net_pnl": round(net, 2),
        "profit_factor": round(gp / gl, 2) if gl else None,
        "avg_win": round(sum(wins) / len(wins), 2) if wins else None,
        "avg_loss": round(sum(losses) / len(losses), 2) if losses else None,
        "expectancy": round(net / n, 2),
        "max_drawdown": round(dd, 2),
        "max_drawdown_pct": round(dd / capital * 100.0, 2) if capital else None,
        "return_pct": round(net / capital * 100.0, 2) if capital else 0.0,
        "avg_days_held": round(sum(days) / len(days), 1) if days else None,
        "best": round(max(nets), 2), "worst": round(min(nets), 2),
        "charges_pct_of_gross": (round(charges / abs(gross) * 100.0, 1)
                                 if gross else None),
    })
    return base


def breakdown(trades: Sequence[Dict], key: str) -> Dict[str, Dict]:
    """Group stats by any trade attribute (exit_reason, symbol, strategy...)."""
    groups: Dict[str, List[Dict]] = {}
    for t in trades:
        val = t.get(key)
        if isinstance(val, dict):
            val = val.get("kind")
        groups.setdefault(str(val), []).append(t)
    return {k: compute_stats(v, DEFAULT_CAPITAL) for k, v in
            sorted(groups.items(), key=lambda kv: -len(kv[1]))}


def apply_portfolio_limits(trades: Sequence[Dict],
                           cfg: BacktestConfig,
                           seed: Optional[int] = None) -> Dict:
    """Enforce ONE shared book across all symbols.

    backtest_symbol applies max_concurrent per underlying, which is correct in
    isolation and badly wrong in aggregate: replaying 201 symbols that way runs
    201 independent books and reports their combined P&L against a single
    capital base. That is how this engine briefly claimed Rs 27 crore of profit
    on Rs 3 lakh of capital -- the trades were individually real, but nobody
    could have taken all of them.

    So walk the candidates in entry order and admit one only if the portfolio
    could actually have funded and held it. Rejected trades are counted, not
    hidden, because a high rejection rate is itself the finding: it means the
    strategy generates far more signals than the account can act on, and the
    unconstrained numbers were fiction.

    SELECTION ORDER MATTERS. On a wide universe ~97% of signals are rejected,
    so the result is decided by which few got in. Ties on the same day are
    otherwise broken alphabetically by symbol, which is an arbitrary artifact
    that a reader could mistake for a strategy. Pass `seed` to randomise the
    tie-break instead; running many seeds shows whether the headline is an edge
    or an accident of ordering.
    """
    cands = [t for t in trades if t.get("entry_date")]
    if seed is None:
        cands.sort(key=lambda t: (_as_date(t.get("entry_date")) or date.min,
                                  str(t.get("symbol") or "")))
    else:
        rng = random.Random(seed)
        order = {id(t): rng.random() for t in cands}
        cands.sort(key=lambda t: (_as_date(t.get("entry_date")) or date.min,
                                  order[id(t)]))

    open_pos: List[Dict] = []
    taken: List[Dict] = []
    rejected = {"max_positions": 0, "insufficient_capital": 0}
    deployed = 0.0

    for t in cands:
        ent = _as_date(t.get("entry_date"))
        # Release anything that closed on or before this entry.
        still: List[Dict] = []
        for o in open_pos:
            ox = _as_date(o.get("exit_date"))
            if ox is not None and ent is not None and ox <= ent:
                deployed -= float(o.get("total_debit") or 0.0)
            else:
                still.append(o)
        open_pos = still
        deployed = max(0.0, deployed)

        debit = float(t.get("total_debit") or 0.0)
        if len(open_pos) >= cfg.max_concurrent:
            rejected["max_positions"] += 1
            continue
        if debit > 0 and deployed + debit > cfg.capital:
            rejected["insufficient_capital"] += 1
            continue

        open_pos.append(t)
        deployed += debit
        taken.append(t)

    taken.sort(key=lambda t: (_as_date(t.get("exit_date")) or date.min))
    return {"trades": taken, "rejected": rejected,
            "candidates": len(cands), "accepted": len(taken)}


def run_backtest(symbols: Sequence[str], start: date, end: date,
                 cfg: Optional[BacktestConfig] = None,
                 provider: Optional[HistoryProvider] = None) -> Dict:
    """Backtest a basket and aggregate."""
    cfg = cfg or BacktestConfig()
    provider = provider or HistoryProvider()

    per_symbol: Dict[str, Dict] = {}
    all_trades: List[Dict] = []
    total_signals = 0

    for sym in symbols:
        try:
            res = backtest_symbol(provider, sym, start, end, cfg)
        except Exception as exc:
            logger.warning("backtest failed for %s: %s", sym, exc)
            per_symbol[sym] = {"symbol": sym, "error": str(exc), "trades": []}
            continue
        per_symbol[sym] = res
        all_trades.extend(res.get("trades") or [])
        total_signals += res.get("signals", 0)

    gate = apply_portfolio_limits(all_trades, cfg)
    taken = gate["trades"]
    return {
        "config": asdict(cfg),
        "config_label": cfg.label(),
        "symbols": list(symbols),
        "start": start.isoformat() if start else None,
        "end": end.isoformat() if end else None,
        "signals": total_signals,
        "stats": compute_stats(taken, cfg.capital),
        "portfolio_gate": {k: v for k, v in gate.items() if k != "trades"},
        "unconstrained_stats": compute_stats(all_trades, cfg.capital),
        "by_exit_reason": breakdown(taken, "exit_reason"),
        "by_symbol": breakdown(taken, "symbol"),
        "by_strategy": breakdown(taken, "strategy"),
        "trades": taken,
        # Pre-gate candidates, kept so callers can re-run the portfolio gate
        # under different selection orders without replaying every symbol.
        "candidate_trades": all_trades,
        "per_symbol": {k: {kk: vv for kk, vv in v.items() if kk != "trades"}
                       for k, v in per_symbol.items()},
    }


def sweep(symbols: Sequence[str], start: date, end: date, param: str,
          values: Sequence[Any],
          base_cfg: Optional[BacktestConfig] = None,
          provider: Optional[HistoryProvider] = None) -> List[Dict]:
    """Vary ONE parameter, hold everything else fixed.

    Deliberately one-at-a-time: stacking changes is how a small sample gets
    overfitted into a story. If a parameter only works in combination, that is
    a finding about fragility, not a strategy improvement.
    """
    provider = provider or HistoryProvider()
    out = []
    for val in values:
        cfg = BacktestConfig(**asdict(base_cfg or BacktestConfig()))
        setattr(cfg, param, val)
        res = run_backtest(symbols, start, end, cfg, provider)
        out.append({"param": param, "value": val,
                    "stats": res["stats"], "signals": res["signals"],
                    "config_label": res["config_label"]})
    return out


# ── CLI ──────────────────────────────────────────────────────────────────────

def _fmt_stats(s: Dict) -> str:
    if not s.get("trades"):
        return "  no trades"
    return ("  trades {trades}  win% {win_rate}  net Rs {net_pnl:,.0f}  "
            "PF {profit_factor}  maxDD Rs {max_drawdown:,.0f}  "
            "charges Rs {charges:,.0f}").format(**s)


def main(argv: Optional[List[str]] = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    ap = argparse.ArgumentParser(description="Options strategy backtest")
    ap.add_argument("--symbols", default="NIFTY,BANKNIFTY")
    ap.add_argument("--start", default=None, help="YYYY-MM-DD")
    ap.add_argument("--end", default=None, help="YYYY-MM-DD")
    ap.add_argument("--sweep", default=None,
                    help="param=v1,v2,v3 (e.g. wall_ratio=1.5,2.0,2.5)")
    ap.add_argument("--slippage", type=float, default=None)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--save", default=None, help="write results JSON to path")
    args = ap.parse_args(argv)

    symbols = [s.strip().upper() for s in args.symbols.split(",") if s.strip()]
    start = _as_date(args.start) or (date.today() - timedelta(days=365))
    end = _as_date(args.end) or date.today()

    cfg = BacktestConfig()
    if args.slippage is not None:
        cfg.slippage_pct = args.slippage

    try:
        provider = HistoryProvider()
    except Exception as exc:
        print("history provider unavailable: %s" % exc)
        print("run: python3 options_history.py --download --index")
        return 2

    if args.sweep:
        param, _, raw = args.sweep.partition("=")
        vals: List[Any] = []
        for v in raw.split(","):
            v = v.strip()
            if not v:
                continue
            try:
                vals.append(float(v) if "." in v else int(v))
            except ValueError:
                vals.append(v)
        rows = sweep(symbols, start, end, param.strip(), vals, cfg, provider)
        if args.json:
            print(json.dumps(rows, indent=2, default=str))
            return 0
        print("\nSWEEP  %s  (%s -> %s)" % (param, start, end))
        for r in rows:
            print(" %s=%-8s%s" % (param, r["value"], _fmt_stats(r["stats"])))
        print("\nOne-at-a-time by design. In-sample only -- cannot rank above "
              "SUGGESTIVE.")
        return 0

    res = run_backtest(symbols, start, end, cfg, provider)
    if args.save:
        with open(args.save, "w") as fh:
            json.dump(res, fh, indent=2, default=str)
        print("saved -> %s" % args.save)
    if args.json:
        print(json.dumps({k: v for k, v in res.items() if k != "trades"},
                         indent=2, default=str))
        return 0

    print("\nOPTIONS BACKTEST  %s  %s -> %s" % (",".join(symbols), start, end))
    print("  slippage %.1f%%  risk %.1f%%  capital Rs %s"
          % (cfg.slippage_pct, cfg.risk_pct, format(int(cfg.capital), ",")))
    print("\nOVERALL");  print(_fmt_stats(res["stats"]))
    if res["by_exit_reason"]:
        print("\nBY EXIT REASON")
        for k, v in res["by_exit_reason"].items():
            print("  %-12s%s" % (k, _fmt_stats(v)))
    if res["by_symbol"]:
        print("\nBY SYMBOL")
        for k, v in res["by_symbol"].items():
            print("  %-12s%s" % (k, _fmt_stats(v)))
    print("\nsignals raised: %d" % res["signals"])
    print("In-sample backtest. Evidence tier capped at SUGGESTIVE by design.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
