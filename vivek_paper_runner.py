from __future__ import annotations

import argparse
import json
import logging
import os
from datetime import datetime, time
from typing import Any, Dict, List, Optional, Sequence

import pandas as pd

from config import CAPITAL, WATCHLIST
from market_data import get_candles, get_ltp
from strategy.vivek_equity_tool import (
    SIG_BUY,
    SIG_CLOSE,
    SIG_CONFIRMED_BUY,
    SIG_EXIT_AGG,
    SIG_EXIT_CONS,
    SIG_HOLD,
    SIG_SELL,
    generate_vivek_signals,
    get_vivek_state,
)

logger = logging.getLogger(__name__)

VIVEK_STRATEGY_VERSION = "vivek_v1"
VIVEK_RISK_PCT = 0.01           # 1% risk per trade (matches portfolio mandate)
VIVEK_CANDLE_DAYS = 220         # calendar days — needs 60+ trading days for SMA40/ATR40 warmup
VIVEK_MIN_CANDLES = 60          # minimum closed bars required before signals are trusted
VIVEK_MAX_CONCURRENT = 3        # max simultaneous Vivek paper positions
VIVEK_ENTRIES_ENABLED = False   # 2026-10-28: swing strategy DISCARDED (PF 0.69 paper). Exits/stops still run.
VIVEK_T1_PARTIAL_PCT = 0.5      # fraction of the position booked when target_1 (T1) is hit
DEFAULT_SCAN_LIMIT = 100
ENTRY_START = time(9, 15)
ENTRY_END = time(15, 30)
EXIT_SIGNALS = (SIG_CLOSE, SIG_SELL, SIG_EXIT_CONS, SIG_EXIT_AGG)
CRONTAB_LINE = (
    "30 9 * * 1-5 cd "
    + os.path.dirname(os.path.abspath(__file__)) +
    " && python3 vivek_paper_runner.py >> vivek_paper_runner.log 2>&1"
)


def _get_paper_engine():
    import paper_engine

    return paper_engine


def _is_market_open(now: Optional[datetime] = None) -> bool:
    now = now or datetime.now()
    if now.weekday() >= 5:
        return False
    current_time = now.time()
    return ENTRY_START <= current_time <= ENTRY_END


def _get_symbols(symbols: Optional[Sequence[str]] = None) -> List[str]:
    if symbols:
        return [str(symbol).upper() for symbol in symbols]
    return list(WATCHLIST)[:DEFAULT_SCAN_LIMIT]


def _resolve_state(state: Dict[str, Any]) -> str:
    raw_signal = str((state or {}).get("signal") or SIG_HOLD).upper()
    if state.get("confirmed_buy"):
        return SIG_CONFIRMED_BUY
    if raw_signal in (SIG_SELL, SIG_CLOSE):
        return raw_signal
    if state.get("exit_conservative"):
        return SIG_EXIT_CONS
    if state.get("exit_aggressive"):
        return SIG_EXIT_AGG
    return raw_signal


def _is_entry_signal(state: Dict[str, Any], resolved_state: str) -> bool:
    # CONFIRMED_BUY only — plain BUY (Junction 1 only) is watch, not action
    return resolved_state == SIG_CONFIRMED_BUY


def _is_exit_signal(resolved_state: str) -> bool:
    return resolved_state in EXIT_SIGNALS


def _build_entry_plan(entry_price: float, stop_loss: float) -> Optional[Dict[str, float]]:
    risk_per_share = round(entry_price - stop_loss, 2)
    if risk_per_share <= 0:
        return None

    shares = int((CAPITAL * VIVEK_RISK_PCT) / risk_per_share)
    if shares < 1:
        return None

    return {
        "stop_loss": round(stop_loss, 2),
        "risk_per_share": risk_per_share,
        "shares": shares,
        "target_1": round(entry_price + 2 * risk_per_share, 2),
        "target_2": round(entry_price + 3 * risk_per_share, 2),
    }


def _record_entry_signal(engine, symbol: str, entry_price: float, plan: Dict[str, float], state: Dict[str, Any], state_name: str) -> Optional[int]:
    return engine.record_signal(
        symbol=symbol,
        score=None,
        confidence=None,
        grade=None,
        entry_low=entry_price,
        entry_high=entry_price,
        stop_loss=plan["stop_loss"],
        target_1=plan["target_1"],
        target_2=plan["target_2"],
        atr=state.get("atr40"),
        sector=None,
        market_regime=state.get("trend"),
        setup_type="VIVEK",
        patterns=[state_name],
        action="BUY",
    )


def _open_vivek_position(
    engine,
    symbol: str,
    entry_price: float,
    plan: Dict[str, float],
    signal_id: Optional[int],
    state_name: str,
    state: Dict[str, Any],
):
    return engine.open_position(
        symbol=symbol,
        entry_price=entry_price,
        stop_loss=plan["stop_loss"],
        target_1=plan["target_1"],
        target_2=plan["target_2"],
        shares=plan["shares"],
        market_regime=state.get("trend"),
        setup_type="VIVEK",
        entry_reason="Vivek %s" % state_name,
        signal_id=signal_id,
        strategy_version=VIVEK_STRATEGY_VERSION,
    )


def _is_vivek_position(pos: Dict[str, Any]) -> bool:
    """A paper position belongs to the Vivek strategy."""
    return (pos.get("setup_type") == "VIVEK" or
            str(pos.get("strategy_version") or "").startswith("vivek"))


def _manage_open_vivek_positions(engine, dry_run: bool, summary: Dict[str, Any]) -> None:
    """
    Protect open Vivek positions on every scan, independent of the Vivek signal
    (a stop or target can trigger on any day, not only when a fresh exit signal
    prints):

      * HARD STOP  — if LTP <= stop_loss, close the WHOLE position immediately.
      * T1 PARTIAL — if LTP >= target_1 and T1 not already booked, sell
                     VIVEK_T1_PARTIAL_PCT of the position and move the stop to
                     breakeven so the remainder rides risk-free.

    Hard stop is checked first (price cannot be below the stop and above T1 at the
    same time). Failures are isolated per-position so one bad symbol never aborts
    the scan.
    """
    try:
        open_positions = engine.get_open_positions()
    except Exception as exc:
        summary["errors"].append({"symbol": "*", "error": "get_open_positions: %s" % exc})
        logger.exception("Could not fetch open positions for management")
        return

    for pos in open_positions:
        if not _is_vivek_position(pos):
            continue
        symbol = pos.get("symbol")
        try:
            ltp = get_ltp(symbol)
            if ltp is None:
                summary["skipped"].append({"symbol": symbol, "reason": "manage_ltp_unavailable",
                                           "position_id": pos.get("id")})
                logger.info("MANAGE %s: LTP unavailable, cannot check stop/target", symbol)
                continue
            ltp = float(ltp)
            stop_loss = pos.get("stop_loss")
            target_1 = pos.get("target_1")
            shares_open = int(pos.get("shares_open") or 0)

            # 1) HARD STOP — full exit at/through the stop.
            if stop_loss is not None and ltp <= float(stop_loss):
                if not dry_run:
                    engine.close_position(pos["id"], ltp, "vivek_hard_stop")
                summary["stopped"].append({
                    "symbol": symbol,
                    "position_id": pos.get("id"),
                    "stop_loss": round(float(stop_loss), 2),
                    "exit_price": round(ltp, 2),
                    "shares": shares_open,
                    "dry_run": dry_run,
                })
                logger.info("HARD STOP %s @ %.2f (stop %.2f), %d shares",
                            symbol, ltp, float(stop_loss), shares_open)
                continue

            # 2) T1 PARTIAL — book part of the position, move stop to breakeven.
            if not bool(pos.get("t1_hit")) and target_1 is not None and ltp >= float(target_1):
                shares_to_exit = int(shares_open * VIVEK_T1_PARTIAL_PCT)
                if shares_to_exit < 1:
                    # Too small to halve — let it ride to T2 or an exit signal.
                    summary["skipped"].append({"symbol": symbol, "reason": "t1_too_small_to_halve",
                                               "position_id": pos.get("id")})
                    logger.info("MANAGE %s: T1 hit but only %d share(s) — cannot partial",
                                symbol, shares_open)
                    continue
                breakeven = round(float(pos.get("entry_price")), 2)
                if not dry_run:
                    engine.partial_close_position(
                        pos["id"], ltp, shares_to_exit, "VIVEK_T1", update_stop=breakeven,
                    )
                summary["partial"].append({
                    "symbol": symbol,
                    "position_id": pos.get("id"),
                    "target_1": round(float(target_1), 2),
                    "exit_price": round(ltp, 2),
                    "shares_exited": shares_to_exit,
                    "shares_remaining": shares_open - shares_to_exit,
                    "new_stop": breakeven,
                    "dry_run": dry_run,
                })
                logger.info("T1 PARTIAL %s @ %.2f: sold %d/%d, stop -> %.2f (breakeven)",
                            symbol, ltp, shares_to_exit, shares_open, breakeven)
                continue
        except Exception as exc:
            summary["errors"].append({"symbol": symbol, "error": "manage: %s" % exc})
            logger.exception("Error managing Vivek position %s", symbol)


def run_vivek_paper_scan(symbols: Optional[Sequence[str]] = None, dry_run: bool = False) -> Dict[str, Any]:
    engine = _get_paper_engine()
    scan_symbols = _get_symbols(symbols)
    summary = {
        "entered": [],
        "exited": [],
        "stopped": [],
        "partial": [],
        "skipped": [],
        "errors": [],
        "symbols_scanned": len(scan_symbols),
    }

    logger.info("Starting Vivek paper scan for %d symbols (dry_run=%s)", len(scan_symbols), dry_run)

    # Protect existing positions (hard stops + T1 partials) before scanning for entries.
    _manage_open_vivek_positions(engine, dry_run, summary)

    for symbol in scan_symbols:
        try:
            # Guard: max concurrent Vivek positions
            open_positions = engine.get_open_positions()
            vivek_open = [p for p in open_positions if _is_vivek_position(p)]
            if len(vivek_open) >= VIVEK_MAX_CONCURRENT:
                logger.info("SKIP %s: max concurrent Vivek positions (%d) reached", symbol, VIVEK_MAX_CONCURRENT)
                summary["skipped"].append({"symbol": symbol, "reason": "max_concurrent"})
                break  # no point scanning more

            logger.info("Scanning %s", symbol)
            candles = get_candles(symbol, days=VIVEK_CANDLE_DAYS)
            if candles is None or candles.empty:
                summary["skipped"].append({"symbol": symbol, "reason": "no_candles"})
                logger.info("SKIP %s: no candles", symbol)
                continue

            # Strip today's incomplete daily candle — evaluate closed bars only
            from datetime import date as _date
            today_str = _date.today().isoformat()
            if "date" in candles.columns:
                candles = candles[candles["date"].astype(str) < today_str]
            elif hasattr(candles.index, "date"):
                candles = candles[candles.index.date.astype(str) < today_str]

            if len(candles) < VIVEK_MIN_CANDLES:
                summary["skipped"].append({"symbol": symbol, "reason": "insufficient_history",
                                           "bars": len(candles)})
                logger.info("SKIP %s: only %d closed bars (need %d)", symbol, len(candles), VIVEK_MIN_CANDLES)
                continue

            signal_df = generate_vivek_signals(candles)
            if signal_df is None or signal_df.empty:
                summary["skipped"].append({"symbol": symbol, "reason": "no_signal_data"})
                logger.info("SKIP %s: no signal data", symbol)
                continue

            state = get_vivek_state(candles)
            if not state.get("has_data", False):
                summary["skipped"].append({"symbol": symbol, "reason": "insufficient_data"})
                logger.info("SKIP %s: insufficient data", symbol)
                continue

            state_name = _resolve_state(state)
            position = engine.get_position_by_symbol(symbol)

            if _is_exit_signal(state_name):
                if not position:
                    summary["skipped"].append({"symbol": symbol, "reason": "no_open_position", "state": state_name})
                    logger.info("SKIP %s: exit %s but no open position", symbol, state_name)
                    continue

                ltp = get_ltp(symbol)
                if ltp is None:
                    summary["skipped"].append({"symbol": symbol, "reason": "ltp_unavailable", "state": state_name})
                    logger.info("SKIP %s: exit %s but LTP unavailable", symbol, state_name)
                    continue

                if not dry_run:
                    engine.close_position(position["id"], ltp, "vivek_%s" % state_name)

                summary["exited"].append({
                    "symbol": symbol,
                    "position_id": position["id"],
                    "state": state_name,
                    "exit_price": round(float(ltp), 2),
                    "dry_run": dry_run,
                })
                logger.info("EXIT %s via %s @ %.2f", symbol, state_name, ltp)
                continue

            if _is_entry_signal(state, state_name):
                if not VIVEK_ENTRIES_ENABLED:
                    summary["skipped"].append({"symbol": symbol, "reason": "entries_disabled", "state": state_name})
                    continue
                if not _is_market_open():
                    summary["skipped"].append({"symbol": symbol, "reason": "market_closed", "state": state_name})
                    logger.info("SKIP %s: entry %s but market closed", symbol, state_name)
                    continue

                if position:
                    summary["skipped"].append({"symbol": symbol, "reason": "position_already_open", "state": state_name})
                    logger.info("SKIP %s: position already open", symbol)
                    continue

                ltp = get_ltp(symbol)
                if ltp is None:
                    summary["skipped"].append({"symbol": symbol, "reason": "ltp_unavailable", "state": state_name})
                    logger.info("SKIP %s: entry %s but LTP unavailable", symbol, state_name)
                    continue

                stop_loss = signal_df["VEQ_SMA40"].iloc[-1]
                if pd.isna(stop_loss):
                    summary["skipped"].append({"symbol": symbol, "reason": "invalid_stop_loss", "state": state_name})
                    logger.info("SKIP %s: SMA40 stop unavailable", symbol)
                    continue

                plan = _build_entry_plan(float(ltp), float(stop_loss))
                if not plan:
                    summary["skipped"].append({"symbol": symbol, "reason": "invalid_risk_profile", "state": state_name})
                    logger.info("SKIP %s: invalid risk profile", symbol)
                    continue

                if not dry_run:
                    signal_id = _record_entry_signal(engine, symbol, float(ltp), plan, state, state_name)
                    _open_vivek_position(engine, symbol, float(ltp), plan, signal_id, state_name, state)

                summary["entered"].append({
                    "symbol": symbol,
                    "state": state_name,
                    "entry_price": round(float(ltp), 2),
                    "stop_loss": plan["stop_loss"],
                    "target_1": plan["target_1"],
                    "target_2": plan["target_2"],
                    "shares": plan["shares"],
                    "dry_run": dry_run,
                })
                logger.info(
                    "ENTER %s via %s @ %.2f | stop %.2f | T1 %.2f | T2 %.2f | shares %d",
                    symbol,
                    state_name,
                    ltp,
                    plan["stop_loss"],
                    plan["target_1"],
                    plan["target_2"],
                    plan["shares"],
                )
                continue

            summary["skipped"].append({"symbol": symbol, "reason": "no_action", "state": state_name})
            logger.info("SKIP %s: no action (%s)", symbol, state_name)
        except Exception as exc:
            summary["errors"].append({"symbol": symbol, "error": str(exc)})
            logger.exception("Error scanning %s", symbol)

    logger.info(
        "Vivek paper scan complete: %d entered, %d exited, %d stopped, %d partial, %d skipped, %d errors",
        len(summary["entered"]),
        len(summary["exited"]),
        len(summary["stopped"]),
        len(summary["partial"]),
        len(summary["skipped"]),
        len(summary["errors"]),
    )
    return summary


def schedule_vivek_paper_scan() -> Dict[str, Any]:
    result = run_vivek_paper_scan()
    print(json.dumps(result, indent=2, default=str))
    print("Crontab line to add:")
    print(CRONTAB_LINE)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description="Run Vivek signals into the paper trading engine.")
    parser.add_argument("symbols", nargs="*", help="Optional list of NSE symbols to scan")
    parser.add_argument("--dry-run", action="store_true", help="Evaluate signals without creating paper trades")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [VIVEK_PAPER] %(levelname)s %(message)s",
    )

    result = run_vivek_paper_scan(symbols=args.symbols or None, dry_run=args.dry_run)
    print(json.dumps(result, indent=2, default=str))
    print("Crontab line to add:")
    print(CRONTAB_LINE)
    return 0 if not result["errors"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
