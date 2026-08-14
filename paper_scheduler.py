# ─────────────────────────────────────────────────────────────
# paper_scheduler.py — Presentation Tier: Paper Trading Runner
#
# Orchestrates the automated paper trading lifecycle:
#
#   run_signal_scan()      — 10:00 AM: scan + decide entries
#   run_position_monitor() — Every 5 min: check exit conditions
#   run_eod()              — 3:30 PM: snapshot + generate report
#   run_morning_setup()    — 9:15 AM: market regime check
#
# Architecture tier: PRESENTATION (coordinator only — no business logic)
# Imports: Decision + Analysis tiers
#
# CLI usage:
#   python3 paper_scheduler.py scan      # run signal scan
#   python3 paper_scheduler.py monitor   # check exit conditions
#   python3 paper_scheduler.py eod       # end of day snapshot
#   python3 paper_scheduler.py morning   # morning setup
#   python3 paper_scheduler.py status    # print portfolio status
# ─────────────────────────────────────────────────────────────

from __future__ import annotations

import json
import logging
import os
import sys
from datetime import date, datetime
from typing import Dict, List, Optional

from broker import BrokerFactory, OrderRequest, STRATEGY_VERSION

# ── Intraday Entry Gate (Phase D) ──────────────────────────────────────────────
# Set USE_INTRADAY_GATE=True to require ICS >= MIN_ICS_TO_BUY before a paper entry.
# Default is False — no change to existing paper trading behaviour unless enabled.
USE_INTRADAY_GATE = False
MIN_ICS_TO_BUY    = 70

# ── Logging ────────────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [PAPER] %(levelname)s %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout),
    ]
)
log = logging.getLogger("paper_scheduler")
# Suppress noisy SmartApi DNS-lookup error (harmless — falls back to 127.0.0.1)
logging.getLogger("smartConnect").setLevel(logging.CRITICAL)

# ── Market Calendar Helpers ────────────────────────────────────────────────────

NSE_HOLIDAYS = [
    "2026-01-26", "2026-02-19", "2026-03-01", "2026-03-25", "2026-04-02",
    "2026-04-10", "2026-04-14", "2026-05-01", "2026-06-19", "2026-08-15",
    "2026-09-05", "2026-10-02", "2026-10-27", "2026-10-28", "2026-11-05",
    "2026-12-25",

    # 2027 — PROVISIONAL. Replace with NSE official list when published (Oct/Nov 2026).
    # Source: estimated from fixed-date holidays + approximate lunar calendar.
    "2027-01-26",  # Republic Day
    "2027-03-22",  # Holi
    "2027-04-02",  # Good Friday
    "2027-04-14",  # Dr. Ambedkar Jayanti
    "2027-05-01",  # Maharashtra Day / Labour Day
    "2027-06-29",  # Bakr-Id (Eid-ul-Adha) — approximate
    "2027-08-25",  # Ganesh Chaturthi
    "2027-10-22",  # Dussehra / Vijayadashami
    "2027-11-05",  # Guru Nanak Jayanti
    "2027-11-11",  # Diwali — Lakshmi Puja
    "2027-11-12",  # Diwali — Balipratipada
    "2027-12-25",  # Christmas
]

_HOLIDAY_LIST_YEAR = 2027
if date.today().year > _HOLIDAY_LIST_YEAR:
    import warnings
    warnings.warn(
        f"NSE holiday list only covers {_HOLIDAY_LIST_YEAR}. "
        f"Update NSE_HOLIDAYS in paper_scheduler.py for {date.today().year}.",
        UserWarning, stacklevel=2
    )


def _is_market_day(d: date = None) -> bool:
    d = d or date.today()
    if d.weekday() >= 5:  # Saturday/Sunday
        return False
    return d.isoformat() not in NSE_HOLIDAYS


def _market_open() -> bool:
    now = datetime.now()
    if not _is_market_day(now.date()):
        return False
    t = now.hour * 60 + now.minute
    return 555 <= t <= 930  # 9:15 AM to 15:30 PM


# ── Regime Cache (avoids re-downloading 300d Nifty on every 5-min monitor run) ─

_regime_cache = {"ts": None, "decision": None}
_REGIME_TTL = 900  # 15 minutes


def _get_cached_regime():
    import time
    now = time.time()
    if _regime_cache["ts"] and (now - _regime_cache["ts"]) < _REGIME_TTL:
        return _regime_cache["decision"]
    from decision_engine import get_market_decision
    decision = get_market_decision()  # real fetch
    _regime_cache["ts"] = now
    _regime_cache["decision"] = decision
    return decision


# ── Signal Scan (10:00 AM entry) ───────────────────────────────────────────────

def run_signal_scan(dry_run: bool = False, max_entries: int = 3) -> List[dict]:
    """
    1. Get market regime
    2. Run opportunity finder (reuse existing engine)
    3. For each opportunity: validate_entry → compute_position_size → open_position
    4. Record every signal (BUY or SKIP)

    Args:
        dry_run:     If True, log decisions without executing
        max_entries: Max new positions to open in one scan (default 3)

    Returns list of action dicts {symbol, action, reason, shares, entry}
    """
    log.info("=== Paper Signal Scan ===")
    results = []

    # ── Market Regime ──────────────────────────────────────────
    try:
        from decision_engine import get_market_decision
        from drawdown import get_drawdown_stats
        dd = get_drawdown_stats()
        md = get_market_decision(drawdown_stats=dd)
        regime = md.get("regime", "SIDEWAYS")
        log.info("Market regime: %s", regime)
    except Exception as e:
        log.warning("Could not get market regime: %s — defaulting to SIDEWAYS", e)
        regime = "SIDEWAYS"

    # Check drawdown guard
    if dd.get("alert_level") in ("DANGER", "STOP_TRADING"):
        log.warning("Drawdown guard ACTIVE (%s) — no new paper entries", dd.get("alert_level"))
        return []

    # ── Opportunity Scan ───────────────────────────────────────
    try:
        from opportunity_finder import get_top_opportunities
        opportunities = get_top_opportunities(n=20)
        log.info("Found %d opportunities", len(opportunities))
    except Exception as e:
        log.error("Opportunity scan failed: %s", e)
        return []

    # ── Validate and Enter ─────────────────────────────────────
    from paper_engine import record_signal, open_position, get_portfolio_state
    from paper_risk import validate_entry, compute_position_size

    entries_made = 0
    state = get_portfolio_state()
    log.info("Portfolio: ₹%s cash, %d open positions",
             f"{state.get('cash', 0):,.0f}", state.get("n_positions", 0))

    for opp in opportunities:
        if entries_made >= max_entries:
            log.info("Max entries (%d) reached for this scan", max_entries)
            break

        sym = opp.get("symbol", "?")
        score = opp.get("score", 0)
        confidence = opp.get("confidence_pct") or opp.get("confidence") or 0

        ok, reason = validate_entry(opp, market_regime=regime)

        # Build opportunity fields for record_signal
        entry_low  = opp.get("entry_low")  or opp.get("entry_zone_low")  or opp.get("entry", 0)
        entry_high = opp.get("entry_high") or opp.get("entry_zone_high") or opp.get("entry", 0)
        stop = opp.get("stop", 0)
        t1 = opp.get("target_1", 0)
        t2 = opp.get("target_2", 0)
        atr = opp.get("atr", 0)
        sector = opp.get("sector") or ""
        setup_type = opp.get("setup_type") or ""
        grade = opp.get("grade") or ""
        patterns = opp.get("patterns") or []

        if not ok:
            sig_id = record_signal(
                symbol=sym, score=score, confidence=confidence, grade=grade,
                entry_low=entry_low, entry_high=entry_high, stop_loss=stop,
                target_1=t1, target_2=t2, atr=atr, sector=sector,
                market_regime=regime, setup_type=setup_type,
                patterns=patterns, action="SKIP", skip_reason=reason,
            )
            log.info("SKIP %s (score=%d, conf=%d%%): %s", sym, score, confidence, reason)
            results.append({"symbol": sym, "action": "SKIP", "reason": reason})
            continue

        # Intraday Confidence Score gate (optional, requires Phase D engine)
        if USE_INTRADAY_GATE:
            try:
                sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
                from intraday_entry import get_confidence
                ics_data = get_confidence(sym)
                ics_val  = ics_data["ics"] if ics_data else 0
                if ics_val < MIN_ICS_TO_BUY:
                    ics_reason = f"ICS gate: {ics_val} < {MIN_ICS_TO_BUY} (intraday confirmation not met)"
                    record_signal(
                        symbol=sym, score=score, confidence=confidence, grade=grade,
                        entry_low=entry_low, entry_high=entry_high, stop_loss=stop,
                        target_1=t1, target_2=t2, atr=atr, sector=sector,
                        market_regime=regime, setup_type=setup_type,
                        patterns=patterns, action="SKIP", skip_reason=ics_reason,
                    )
                    log.info("SKIP %s: %s", sym, ics_reason)
                    results.append({"symbol": sym, "action": "SKIP", "reason": ics_reason})
                    continue
            except Exception as _ics_err:
                log.warning("ICS gate check failed for %s: %s — proceeding without gate", sym, _ics_err)

        # Compute position size
        sizing = compute_position_size(opp, market_regime=regime)
        if not sizing or sizing.get("shares", 0) < 1:
            reason = "Position size too small (insufficient cash or price too high)"
            record_signal(
                symbol=sym, score=score, confidence=confidence, grade=grade,
                entry_low=entry_low, entry_high=entry_high, stop_loss=stop,
                target_1=t1, target_2=t2, atr=atr, sector=sector,
                market_regime=regime, setup_type=setup_type,
                patterns=patterns, action="SKIP", skip_reason=reason,
            )
            log.info("SKIP %s: %s", sym, reason)
            results.append({"symbol": sym, "action": "SKIP", "reason": reason})
            continue

        shares = sizing["shares"]
        entry_price = sizing["entry_price"]

        entry_reason = (
            f"Score {score} | Conf {confidence}% | {setup_type} | "
            f"R:R {round((t2 - entry_price) / (entry_price - stop), 1) if (entry_price - stop) > 0 else '?'}:1 | "
            f"Regime: {regime}"
        )

        if dry_run:
            log.info("DRY RUN BUY %s — %d shares @ ₹%.2f (stop ₹%.2f)",
                     sym, shares, entry_price, stop)
            sig_id = record_signal(
                symbol=sym, score=score, confidence=confidence, grade=grade,
                entry_low=entry_low, entry_high=entry_high, stop_loss=stop,
                target_1=t1, target_2=t2, atr=atr, sector=sector,
                market_regime=regime, setup_type=setup_type,
                patterns=patterns, action="BUY", skip_reason="DRY RUN",
            )
            results.append({
                "symbol": sym, "action": "DRY_BUY",
                "shares": shares, "entry": entry_price, "stop": stop,
                "target_1": t1, "target_2": t2, "reason": entry_reason,
            })
            entries_made += 1
            continue

        # Execute paper buy
        try:
            sig_id = record_signal(
                symbol=sym, score=score, confidence=confidence, grade=grade,
                entry_low=entry_low, entry_high=entry_high, stop_loss=stop,
                target_1=t1, target_2=t2, atr=atr, sector=sector,
                market_regime=regime, setup_type=setup_type,
                patterns=patterns, action="BUY",
            )
            pos = open_position(
                symbol=sym, entry_price=entry_price, stop_loss=stop,
                target_1=t1, target_2=t2, shares=shares, sector=sector,
                score=score, confidence=confidence, atr=atr,
                market_regime=regime, setup_type=setup_type,
                entry_reason=entry_reason, signal_id=sig_id,
            )
            log.info("BUY %s — %d shares @ ₹%.2f | stop ₹%.2f | T1 ₹%.2f | T2 ₹%.2f",
                     sym, shares, entry_price, stop, t1, t2)
            results.append({
                "symbol": sym, "action": "BUY",
                "shares": shares, "entry": entry_price, "stop": stop,
                "target_1": t1, "target_2": t2, "reason": entry_reason,
            })
            entries_made += 1
        except Exception as e:
            log.error("Failed to open position in %s: %s", sym, e)

    log.info("Scan complete: %d BUY, %d SKIP, %d DRY",
             sum(1 for r in results if r["action"] == "BUY"),
             sum(1 for r in results if r["action"] == "SKIP"),
             sum(1 for r in results if r["action"] == "DRY_BUY"))
    return results


def run_scan_from_opportunities(
    opportunities: List[dict],
    regime: str = "SIDEWAYS",
    dry_run: bool = False,
    max_entries: int = 3,
) -> List[dict]:
    """
    Fast scan using pre-loaded opportunities (no re-scrape needed).
    Called from the dashboard "Run Scan" button using cached opportunities.

    Returns list of action dicts.
    """
    log.info("=== Fast Scan (%d opportunities) ===", len(opportunities))
    from paper_engine import record_signal
    from paper_risk import validate_entry, compute_position_size

    broker = BrokerFactory.create()
    results = []
    entries_made = 0

    for opp in opportunities:
        if entries_made >= max_entries:
            break

        sym          = opp.get("symbol", "?")
        score        = opp.get("score", 0)
        confidence   = opp.get("confidence_pct") or opp.get("confidence") or 0
        entry_low    = opp.get("entry_low")  or opp.get("entry_zone_low")  or opp.get("entry", 0)
        entry_high   = opp.get("entry_high") or opp.get("entry_zone_high") or opp.get("entry", 0)
        stop         = opp.get("stop", 0)
        t1           = opp.get("target_1", 0)
        t2           = opp.get("target_2", 0)
        t3           = opp.get("target_3")
        atr          = opp.get("atr", 0)
        sector       = opp.get("sector") or ""
        setup_type   = opp.get("setup_type") or ""
        grade        = opp.get("grade") or ""
        patterns     = opp.get("patterns") or []
        candle_pats  = opp.get("candlestick_patterns") or []
        sc           = {k: opp.get(k, 0) for k in ("score_ema","score_rsi","score_vol","score_adx","score_rs")}

        ok, reason = validate_entry(opp, market_regime=regime)

        if not ok:
            record_signal(
                symbol=sym, score=score, confidence=confidence, grade=grade,
                entry_low=entry_low, entry_high=entry_high, stop_loss=stop,
                target_1=t1, target_2=t2, atr=atr, sector=sector,
                market_regime=regime, setup_type=setup_type,
                patterns=patterns + candle_pats, action="SKIP", skip_reason=reason,
            )
            results.append({"symbol": sym, "action": "SKIP", "reason": reason,
                             "score": score, "confidence": confidence})
            continue

        sizing = compute_position_size(opp, market_regime=regime)
        if not sizing or sizing.get("shares", 0) < 1:
            reason = "Position size too small"
            record_signal(
                symbol=sym, score=score, confidence=confidence, grade=grade,
                entry_low=entry_low, entry_high=entry_high, stop_loss=stop,
                target_1=t1, target_2=t2, atr=atr, sector=sector,
                market_regime=regime, setup_type=setup_type,
                patterns=patterns + candle_pats, action="SKIP", skip_reason=reason,
            )
            results.append({"symbol": sym, "action": "SKIP", "reason": reason,
                             "score": score, "confidence": confidence})
            continue

        shares      = sizing["shares"]
        entry_price = sizing["entry_price"]
        rr_label    = round((t2 - entry_price) / (entry_price - stop), 1) if (entry_price - stop) > 0 else "?"

        entry_reason = (
            f"Score {score} | Conf {confidence}% | {setup_type} | R:R {rr_label}:1 | "
            f"Regime {regime} | Strategy {STRATEGY_VERSION}"
        )

        if dry_run:
            sig_id = record_signal(
                symbol=sym, score=score, confidence=confidence, grade=grade,
                entry_low=entry_low, entry_high=entry_high, stop_loss=stop,
                target_1=t1, target_2=t2, atr=atr, sector=sector,
                market_regime=regime, setup_type=setup_type,
                patterns=patterns + candle_pats, action="BUY", skip_reason="DRY RUN",
            )
            results.append({
                "symbol": sym, "action": "DRY_BUY", "shares": shares,
                "entry": entry_price, "stop": stop, "target_1": t1, "target_2": t2,
                "reason": entry_reason, "score": score, "confidence": confidence,
            })
            entries_made += 1
            log.info("DRY BUY %s — %d @ ₹%.2f", sym, shares, entry_price)
            continue

        # Build OrderRequest (broker-agnostic)
        sig_id = record_signal(
            symbol=sym, score=score, confidence=confidence, grade=grade,
            entry_low=entry_low, entry_high=entry_high, stop_loss=stop,
            target_1=t1, target_2=t2, atr=atr, sector=sector,
            market_regime=regime, setup_type=setup_type,
            patterns=patterns + candle_pats, action="BUY",
        )
        req = OrderRequest(
            symbol=sym, action="BUY",
            shares=shares, entry_price=entry_price,
            stop_loss=stop, target_1=t1, target_2=t2, target_3=t3,
            sector=sector, score=score, confidence=confidence,
            atr=atr, market_regime=regime, setup_type=setup_type,
            entry_reason=entry_reason, signal_id=sig_id,
            score_components=sc,
            patterns=patterns, candlestick_pats=candle_pats,
        )
        result = broker.submit_buy(req)
        if result.success:
            log.info("BUY %s — %d @ ₹%.2f | stop ₹%.2f [%s]",
                     sym, shares, result.filled_price, stop, broker.mode)
            results.append({
                "symbol": sym, "action": "BUY",
                "shares": shares, "entry": result.filled_price,
                "stop": stop, "target_1": t1, "target_2": t2,
                "reason": entry_reason, "score": score, "confidence": confidence,
                "broker": broker.mode,
            })
            entries_made += 1
        else:
            log.error("BUY failed for %s: %s", sym, result.message)
            results.append({"symbol": sym, "action": "FAILED",
                             "reason": result.message, "score": score})

    n_buy  = sum(1 for r in results if r["action"] in ("BUY", "DRY_BUY"))
    n_skip = sum(1 for r in results if r["action"] == "SKIP")
    log.info("Fast scan done: %d BUY, %d SKIP", n_buy, n_skip)
    return results


# ── Portfolio Timeline ─────────────────────────────────────────────────────────

def get_portfolio_timeline(limit: int = 50) -> List[Dict]:
    """
    Returns a chronological list of all portfolio events:
    entries (BUY), partial exits (T1/T2), full exits (STOP/T3/TIME), signals.

    Each event dict:
        time, event_type, symbol, price, shares, pnl, r_multiple, reason, notes
    """
    import sqlite3
    from paper_engine import DB_PATH

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    events = []

    try:
        # Entry events from orders
        buys = conn.execute(
            """SELECT o.timestamp, o.symbol, o.price, o.shares,
                      p.entry_reason, p.score, p.confidence, p.setup_type,
                      p.market_regime, p.sector
               FROM orders o
               JOIN positions p ON o.position_id = p.id
               WHERE o.order_type = 'BUY'
               ORDER BY o.timestamp DESC LIMIT ?""", (limit,)
        ).fetchall()
        for r in buys:
            events.append({
                "time":       r["timestamp"],
                "event_type": "ENTRY",
                "symbol":     r["symbol"],
                "price":      r["price"],
                "shares":     r["shares"],
                "pnl":        None,
                "r_multiple": None,
                "reason":     r["entry_reason"] or "",
                "score":      r["score"],
                "confidence": r["confidence"],
                "setup_type": r["setup_type"],
                "sector":     r["sector"],
                "regime":     r["market_regime"],
                "icon":       "🟢",
            })

        # Exit events
        exits = conn.execute(
            """SELECT e.created_at, e.symbol, e.exit_price, e.shares_exited,
                      e.net_pnl, e.pnl_pct, e.r_multiple, e.exit_reason, e.hold_days
               FROM exits e
               ORDER BY e.created_at DESC LIMIT ?""", (limit,)
        ).fetchall()
        for r in exits:
            reason = (r["exit_reason"] or "").upper()
            icon = "🔴" if "STOP" in reason else (
                   "🎯" if "T1" in reason or "T2" in reason or "T3" in reason else
                   "⏱" if "TIME" in reason else "🚪")
            events.append({
                "time":       r["created_at"],
                "event_type": "EXIT",
                "symbol":     r["symbol"],
                "price":      r["exit_price"],
                "shares":     r["shares_exited"],
                "pnl":        r["net_pnl"],
                "pnl_pct":    r["pnl_pct"],
                "r_multiple": r["r_multiple"],
                "reason":     r["exit_reason"],
                "hold_days":  r["hold_days"],
                "icon":       icon,
            })

    finally:
        conn.close()

    # Sort by time descending
    events.sort(key=lambda x: x.get("time") or "", reverse=True)
    return events[:limit]


# ── Position Monitor ───────────────────────────────────────────────────────────

def run_position_monitor(dry_run: bool = False) -> List[dict]:
    """
    Check all open positions for exit conditions.
    Fetches live prices. Executes exits automatically (stop/T1/T2/T3).
    Returns list of actions taken.

    Should run every 5 minutes during market hours.
    """
    log.info("=== Position Monitor ===")

    from paper_engine import (
        get_open_positions, close_position, partial_close_position,
        update_position_price, get_live_price,
    )
    from paper_risk import check_exit_conditions

    positions = get_open_positions()
    if not positions:
        log.info("No open positions to monitor")
        return []

    # Get current regime (cached — avoids re-downloading 300d Nifty every 5 min)
    try:
        regime = _get_cached_regime().get("regime", "SIDEWAYS")
    except Exception:
        regime = "SIDEWAYS"

    actions = []
    for pos in positions:
        sym = pos["symbol"]
        pos_id = pos["id"]

        # Fetch live price
        price = get_live_price(sym)
        if not price:
            log.warning("Could not fetch price for %s — skipping", sym)
            continue

        # Update unrealised P&L
        update_position_price(pos_id, price)

        # Check exit conditions
        exits = check_exit_conditions(pos, price, regime)

        for exit_cond in exits:
            etype = exit_cond["type"]
            reason = exit_cond["reason"]
            shares = exit_cond.get("shares", 0)
            new_stop = exit_cond.get("new_stop")

            if etype == "WATCH":
                log.warning("WATCH %s: %s", sym, reason)
                actions.append({"symbol": sym, "action": "WATCH", "reason": reason})
                continue

            if dry_run:
                log.info("DRY EXIT %s [%s]: %s", sym, etype, reason)
                actions.append({"symbol": sym, "action": f"DRY_{etype}", "reason": reason})
                continue

            # Execute exit
            if etype in ("STOP", "T3", "TIME", "REGIME") or shares >= pos["shares_open"]:
                exit_rec = close_position(pos_id, price, etype, regime)
                pnl = exit_rec.get("net_pnl", 0)
                from paper_engine import update_trade_status
                update_trade_status(pos_id, "CLOSED", f"Exited via {etype}")
                log.info("EXIT %s [%s] @ ₹%.2f | P&L: ₹%+.0f", sym, etype, price, pnl)
                actions.append({
                    "symbol": sym, "action": f"EXIT_{etype}",
                    "price": price, "pnl": pnl, "reason": reason,
                })
            elif etype in ("T1", "T2"):
                exit_rec = partial_close_position(
                    pos_id, price, shares, etype,
                    update_stop=new_stop, market_regime=regime
                )
                pnl = exit_rec.get("net_pnl", 0)
                from paper_engine import update_trade_status
                # After T1: PARTIAL_EXIT → position has trailing stop at breakeven
                # After T2: TRAILING → position trails freely
                new_ts = "TRAILING" if etype == "T2" else "PARTIAL_EXIT"
                update_trade_status(pos_id, new_ts, reason)
                log.info("PARTIAL EXIT %s [%s] %d shares @ ₹%.2f | P&L: ₹%+.0f",
                         sym, etype, shares, price, pnl)
                actions.append({
                    "symbol": sym, "action": f"PARTIAL_{etype}",
                    "shares": shares, "price": price, "pnl": pnl, "reason": reason,
                })

            break  # Only one exit action per position per cycle

    # ── Holding Thesis Evaluation (EOD-style, no action) ──────────────────────
    # Run for any position with no exit triggered this cycle
    acted_symbols = {a["symbol"] for a in actions if "EXIT" in a.get("action", "")}
    from paper_risk import evaluate_holding_thesis
    from paper_engine import update_trade_status
    for pos in positions:
        sym = pos["symbol"]
        if sym in acted_symbols:
            continue
        price = pos.get("last_price") or pos.get("entry_price", 0)
        if not price:
            continue
        thesis = evaluate_holding_thesis(pos, price, regime)
        # Persist thesis verdict to DB so dashboard can display it
        update_trade_status(
            pos["id"],
            pos.get("trade_status") or "ACTIVE",
            f"Thesis: {thesis['verdict']} ({thesis['score']}/10) — {thesis['action']}"
        )
        # Update status to HOLDING if held > 2 days and no partial exits yet
        if thesis.get("hold_days", 0) > 2 and pos.get("trade_status") == "ACTIVE":
            update_trade_status(pos["id"], "HOLDING", f"Thesis: {thesis['verdict']} ({thesis['score']}/10)")
        log.info("THESIS %s → %s | %s", sym, thesis["verdict"], thesis["action"])

    log.info("Monitor complete: %d positions checked, %d actions", len(positions), len(actions))
    return actions


# ── Morning Setup ──────────────────────────────────────────────────────────────

def run_morning_setup() -> dict:
    """
    9:15 AM: Check market regime + weekend/holiday guard + portfolio status.
    Returns summary dict. Exits early with SKIP if not a trading day.
    """
    log.info("=== Paper Morning Setup ===")

    # ── Weekend / NSE holiday protection ──────────────────────────────────────
    today = date.today()
    if not _is_market_day(today):
        day_name = today.strftime("%A")
        reason = (
            f"Today is {day_name} — NSE closed. No morning setup."
            if today.weekday() >= 5
            else f"{today.isoformat()} is an NSE holiday. No morning setup."
        )
        log.warning(reason)
        return {"skipped": True, "reason": reason, "date": today.isoformat()}

    from paper_engine import get_portfolio_state, get_open_positions
    from paper_risk import get_portfolio_risk_summary

    state = get_portfolio_state()
    risk = get_portfolio_risk_summary()
    positions = get_open_positions()

    log.info("Virtual Portfolio: ₹%s total | ₹%s cash | %d positions",
             f"{state['total_value']:,.0f}",
             f"{state['cash']:,.0f}",
             state["n_positions"])
    log.info("P&L: ₹%+.0f (%+.2f%%)", state["total_pnl"], state["total_pnl_pct"])
    log.info("Portfolio Heat: %s | Risk: ₹%s (%.1f%%)",
             risk["portfolio_heat"],
             f"{risk['total_risk']:,.0f}",
             risk["risk_pct"])

    for pos in positions:
        last = pos.get("last_price") or pos["entry_price"]
        upnl = pos.get("unrealised_pnl", 0) or 0
        upct = pos.get("unrealised_pct", 0) or 0
        log.info("  %s: %d shares @ ₹%.2f | Now ₹%.2f | P&L ₹%+.0f (%+.1f%%)",
                 pos["symbol"], pos["shares_open"], pos["entry_price"], last, upnl, upct)

    return {"state": state, "risk": risk, "n_positions": len(positions)}


# ── EOD Snapshot ───────────────────────────────────────────────────────────────

def run_eod(send_notification: bool = False) -> dict:
    """
    3:30 PM: Take daily portfolio snapshot and generate EOD summary.
    """
    log.info("=== Paper EOD Snapshot ===")
    from paper_engine import take_daily_snapshot, get_portfolio_state, get_open_positions
    from paper_analytics import get_performance_stats

    snapshot = take_daily_snapshot()
    state = get_portfolio_state()
    stats = get_performance_stats()
    positions = get_open_positions()

    log.info("EOD Summary:")
    log.info("  Portfolio Value:  ₹%s", f"{state['total_value']:,.0f}")
    log.info("  Daily P&L:        ₹%+.0f (%+.2f%%)", snapshot["daily_pnl"], snapshot["daily_pnl_pct"])
    log.info("  Total P&L:        ₹%+.0f (%+.2f%%)", snapshot["total_pnl"], snapshot["total_pnl_pct"])
    log.info("  Open Positions:   %d", len(positions))
    if stats["total_trades"] > 0:
        log.info("  Win Rate:         %.1f%%", stats["win_rate"])
        log.info("  Profit Factor:    %.2f", stats["profit_factor"])
        log.info("  Avg R-Multiple:   %.2fR", stats["avg_r"])

    result = {
        "snapshot": snapshot,
        "state": state,
        "stats": stats,
        "n_positions": len(positions),
    }

    if send_notification:
        _send_telegram_notification(result)

    return result


def _send_telegram_notification(data: dict) -> None:
    """Send EOD summary via Telegram if configured."""
    try:
        from notify import send_telegram
        snap = data.get("snapshot", {})
        state = data.get("state", {})
        stats = data.get("stats", {})

        sign = "🟢" if snap.get("daily_pnl", 0) >= 0 else "🔴"
        msg = (
            f"📊 *Paper Trading EOD*\n"
            f"{sign} Daily P&L: ₹{snap.get('daily_pnl', 0):+,.0f} ({snap.get('daily_pnl_pct', 0):+.2f}%)\n"
            f"💼 Portfolio: ₹{state.get('total_value', 0):,.0f}\n"
            f"📈 Total P&L: ₹{snap.get('total_pnl', 0):+,.0f} ({snap.get('total_pnl_pct', 0):+.2f}%)\n"
            f"🎯 Win Rate: {stats.get('win_rate', 0):.0f}% | "
            f"Profit Factor: {stats.get('profit_factor', 0):.2f}"
        )
        send_telegram(msg)
        log.info("Telegram notification sent")
    except Exception as e:
        log.warning("Telegram notification failed: %s", e)


# ── Status Report ──────────────────────────────────────────────────────────────

def print_status() -> None:
    """Print a concise paper trading status to stdout."""
    from paper_engine import get_portfolio_state, get_open_positions
    from paper_analytics import get_performance_stats
    from paper_risk import get_portfolio_risk_summary

    state = get_portfolio_state()
    stats = get_performance_stats()
    risk = get_portfolio_risk_summary()
    positions = get_open_positions()

    print("\n╔══════════════════════════════════════════════════════╗")
    print("║          PAPER TRADING PORTFOLIO STATUS              ║")
    print("╠══════════════════════════════════════════════════════╣")
    print(f"║  Virtual Capital:  ₹{10_00_000:>12,.0f}                   ║")
    print(f"║  Portfolio Value:  ₹{state['total_value']:>12,.0f}                   ║")
    print(f"║  Cash:             ₹{state['cash']:>12,.0f}                   ║")
    print(f"║  Equity:           ₹{state['equity_value']:>12,.0f}                   ║")
    pnl_sign = "+" if state["total_pnl"] >= 0 else ""
    print(f"║  Total P&L:        ₹{pnl_sign}{state['total_pnl']:>11,.0f} ({pnl_sign}{state['total_pnl_pct']:.2f}%)  ║")
    print("╠══════════════════════════════════════════════════════╣")
    print(f"║  Open Positions:   {state['n_positions']:>2}/{risk['max_positions']}                              ║")
    print(f"║  Portfolio Heat:   {risk['portfolio_heat']:<6}                            ║")
    print(f"║  Total Risk:       ₹{risk['total_risk']:>11,.0f} ({risk['risk_pct']:.1f}%)       ║")
    print("╠══════════════════════════════════════════════════════╣")
    if stats["total_trades"] > 0:
        print(f"║  Total Trades:     {stats['total_trades']:>3}                                ║")
        print(f"║  Win Rate:         {stats['win_rate']:>5.1f}%                             ║")
        print(f"║  Profit Factor:    {stats['profit_factor']:>5.2f}                             ║")
        print(f"║  Avg R-Multiple:   {stats['avg_r']:>5.2f}R                            ║")
        print(f"║  Sharpe Ratio:     {stats['sharpe']:>5.2f}                             ║")
    else:
        print("║  No completed trades yet                             ║")
    print("╠══════════════════════════════════════════════════════╣")
    if positions:
        print("║  OPEN POSITIONS:                                     ║")
        for p in positions:
            upct = p.get("unrealised_pct") or 0
            sign = "+" if upct >= 0 else ""
            print(f"║  {p['symbol']:<12} {p['shares_open']:>4}sh  {sign}{upct:.1f}%  stop ₹{p['stop_loss']:.0f}   ║")
    print("╚══════════════════════════════════════════════════════╝\n")


# ── CLI Entry Point ────────────────────────────────────────────────────────────

if __name__ == "__main__":
    command = sys.argv[1].lower() if len(sys.argv) > 1 else "status"
    dry = "--dry" in sys.argv

    commands = {
        "scan":    lambda: run_signal_scan(dry_run=dry),
        "monitor": lambda: run_position_monitor(dry_run=dry),
        "eod":     lambda: run_eod(),
        "morning": lambda: run_morning_setup(),
        "status":  lambda: print_status() or {},
    }

    if command not in commands:
        print(f"Usage: python3 paper_scheduler.py [{'/'.join(commands)}] [--dry]")
        sys.exit(1)

    if not _is_market_day() and command not in ("status", "eod"):
        log.info("Today is not a market day. Use --force to override or run 'status'.")
        # Still allow in non-market hours for testing

    result = commands[command]()
    if isinstance(result, list) and result:
        print(json.dumps(result, indent=2, default=str))
