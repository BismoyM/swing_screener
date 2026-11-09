"""
options_paper_runner.py — Orchestration CLI for the options paper book.

PRESENTATION TIER. Coordinates the pieces and owns no analysis of its own:

    options_oi_scanner  ->  where is the S/R x OI confluence?
    options_strategy    ->  what defined-risk trade expresses it?
    options_paper_engine->  record it in the isolated paper ledger

Nothing here touches live trading, the swing book, or the intraday book. It is
a paper track record for options, kept deliberately separate so its results can
be judged on their own evidence.

Commands
    scan       find confluence candidates (read-only)
    trade      scan and open paper positions for qualifying candidates
    manage     mark open positions to market and apply exit rules
    squareoff  close every open position (expiry / end-of-run)
    status     portfolio + open positions
    history    closed trades and realised P&L
    snapshot   persist option-chain OI for change monitoring
    monitor    report significant OI changes with confirmations
    reset      wipe the options paper book
"""
from __future__ import annotations

import argparse
import logging
import sys
from datetime import datetime, date
from typing import Dict, List, Optional, Sequence, Tuple

logger = logging.getLogger(__name__)

DEFAULT_UNDERLYINGS = ["NIFTY", "BANKNIFTY"]
MAX_CONCURRENT = 2   # halved from 4 on 2026-11-10: round-6 backtest of these rules lost money (ai_assisted: true)
# Safety stop (2026-11-10): no NEW entries once the book's booked profit falls below this; exits still run.
MIN_REALIZED_TO_TRADE = 20_000.0
DEFAULT_SCAN_LIMIT = 25


def _fmt_inr(val) -> str:
    if val is None:
        return "-"
    try:
        return f"Rs {float(val):,.2f}"
    except (TypeError, ValueError):
        return str(val)


def _price_map_for(positions: Sequence[Dict]) -> Dict[str, float]:
    """
    Live premium for every leg of every open position, keyed by token.

    Batched into a single quote call per run so a portfolio of positions costs
    one broker round-trip rather than one per leg.
    """
    import options_chain as oc

    contracts = []
    seen = set()
    for pos in positions:
        for leg in pos.get("legs", []):
            token = str(leg.get("token") or "")
            if token and token not in seen:
                seen.add(token)
                contracts.append({"token": token,
                                  "tradingsymbol": leg.get("tradingsymbol")})
    if not contracts:
        return {}

    quotes = oc.get_quotes(contracts)
    out: Dict[str, float] = {}
    for token, q in quotes.items():
        ltp = q.get("ltp")
        if ltp is not None:
            out[str(token)] = float(ltp)
    return out


SETTLE_AFTER = (15, 40)   # on expiry day, settle only after the official close (matches vrp_paper)


def _expiry_settlement_exits(pos: Dict, now: Optional[datetime] = None
                             ) -> Tuple[Optional[Dict[str, float]], Optional[float]]:
    """Settle an EXPIRED position at intrinsic value.

    Expired options drop off the live quote feed, so ``get_quotes`` returns no
    LTP and a normal close can never complete — the position would occupy a slot
    forever. After expiry an option is worth only its intrinsic value against
    the underlying's settlement level, so we can close it deterministically.

    2026-11-10 review fixes (ai_assisted: true):
      * on expiry day itself, only after SETTLE_AFTER (a quote gap during the live
        session must not throw away the remaining time value);
      * the settlement level is the expiry-day daily close (dates normalised to IST);
        the live spot is used only on expiry day itself, never for an older expiry.

    Returns (exits_by_token, settle_spot) when the position is expired and a
    settlement spot is available, else (None, None).
    """
    now = now or datetime.now()
    exp = pos.get("expiry")
    if not exp:
        return None, None
    try:
        exp_date = date.fromisoformat(str(exp)[:10])
    except (TypeError, ValueError):
        return None, None
    today = now.date()
    if exp_date > today or (exp_date == today and (now.hour, now.minute) < SETTLE_AFTER):
        return None, None  # still trading -- a live quote should exist (retry next run)

    import options_chain as oc

    settle_spot: Optional[float] = None
    candles = oc.get_underlying_candles(pos.get("underlying"), days=60, interval="1d")
    if candles is not None and not candles.empty:
        try:
            idx = candles.index
            if getattr(idx, "tz", None) is not None:   # some bars are stamped 18:30 UTC (AGENTS.md trap 13)
                idx = idx.tz_convert("Asia/Kolkata")
            days = list(idx.strftime("%Y-%m-%d"))
            key = exp_date.isoformat()
            if key in days:
                settle_spot = float(candles["Close"].iloc[len(days) - 1 - days[::-1].index(key)])
            elif days and max(days) > key:
                # the feed has bars after the expiry but none on it (holiday-shifted expiry):
                # the last close on/before it is the settlement level
                prior = [i for i, d in enumerate(days) if d <= key]
                if prior:
                    settle_spot = float(candles["Close"].iloc[prior[-1]])
        except Exception:
            settle_spot = None
    if settle_spot is None and exp_date == today:
        settle_spot = oc.get_spot(pos.get("underlying"))   # post-close spot, expiry day only
    if settle_spot is None:
        return None, None  # no reliable settlement level yet -- retry next run

    exits: Dict[str, float] = {}
    for leg in pos.get("legs", []):
        token = str(leg.get("token") or "")
        strike = float(leg.get("strike") or 0.0)
        otype = (leg.get("option_type") or "").upper()
        if not token or strike <= 0 or otype not in ("CE", "PE"):
            return None, None
        intrinsic = max(settle_spot - strike, 0.0) if otype == "CE" \
            else max(strike - settle_spot, 0.0)
        exits[token] = round(intrinsic, 2)
    return exits, round(settle_spot, 2)


# ── commands ───────────────────────────────────────────────────────────────

def cmd_scan(args) -> int:
    import options_oi_scanner as scanner

    symbols = args.symbols or None
    kind = None if args.kind == "both" else args.kind
    results = scanner.scan(symbols=symbols, limit=args.limit, kind=kind,
                           watchlist_only=not args.all,
                           snapshot=args.snapshot)
    if not results:
        print("no confluence candidates found")
        return 0

    print(f"{len(results)} candidate(s)\n")
    for r in results:
        if r.get("error"):
            print(f"  {r['symbol']:12} -- {r['error']}")
            continue
        tm = r.get("top_match") or {}
        print(f"  {r['symbol']:12} spot={r['spot']:>11,.2f}  pcr={r.get('pcr')}")
        if tm:
            print(f"      {tm.get('bias'):8} {tm.get('kind'):22} "
                  f"level={tm.get('level'):,.2f} strike={tm.get('strike'):,.1f} "
                  f"gap={tm.get('gap_pct')}%  oi={tm.get('oi_ratio')}x")
    return 0


def cmd_trade(args) -> int:
    import options_oi_scanner as scanner
    import options_strategy as strat
    import options_paper_engine as ope

    ope.ensure_db()
    state = ope.get_portfolio_state()
    open_positions = ope.get_open_positions()

    if len(open_positions) >= args.max_positions:
        print(f"at capacity: {len(open_positions)}/{args.max_positions} open")
        return 0
    realized = float(state.get("realized_pnl") or 0.0)
    if realized < MIN_REALIZED_TO_TRADE:
        print(f"SAFETY STOP: booked P&L {_fmt_inr(realized)} < {_fmt_inr(MIN_REALIZED_TO_TRADE)} -- no new entries")
        return 0

    held = {p.get("underlying") for p in open_positions}
    symbols = args.symbols or None
    kind = None if args.kind == "both" else args.kind
    candidates = scanner.scan(symbols=symbols, limit=args.limit,
                              kind=kind, watchlist_only=True)
    if not candidates:
        print("no confluence candidates")
        return 0

    risk_amount = state["initial_capital"] * args.risk_pct / 100.0
    opened = 0

    for obs in candidates:
        if len(open_positions) + opened >= args.max_positions:
            break
        sym = obs.get("symbol")
        if sym in held:
            print(f"  {sym:12} skip -- already holding a position")
            continue

        proposal = strat.build_from_observation(
            obs, risk_amount=risk_amount, cash=state["cash"],
            prefer_spread=not args.no_spread,
        )
        if not proposal:
            print(f"  {sym:12} skip -- no proposal")
            continue
        if not proposal.get("ok"):
            print(f"  {sym:12} skip -- {proposal.get('reason')}")
            continue

        legs_desc = " | ".join(
            f"{l['side']} {l['strike']:,.0f}{l['option_type']} @ {l['entry_premium']}"
            for l in proposal["legs"]
        )
        print(f"  {sym:12} {proposal['strategy']:18} {proposal['lots']} lot(s)")
        print(f"      {legs_desc}")
        print(f"      debit={_fmt_inr(proposal['total_debit'])} "
              f"max_loss={_fmt_inr(proposal['max_loss'])} "
              f"max_profit={_fmt_inr(proposal['max_profit'])} "
              f"dte={proposal['dte']}")

        if args.dry_run:
            print("      DRY RUN -- not recorded")
            continue

        pid = ope.open_strategy(
            strategy=proposal["strategy"],
            underlying=proposal["underlying"],
            expiry=proposal["expiry"],
            legs=proposal["legs"],
            lots=proposal["lots"],
            direction=proposal["direction"],
            entry_spot=proposal["spot"],
            entry_reason=proposal.get("reason"),
            signal_source=proposal.get("signal_source"),
            target_premium=proposal.get("target_premium"),
            stop_premium=proposal.get("stop_premium"),
        )
        if pid:
            opened += 1
            state = ope.get_portfolio_state()
            print(f"      OPENED position #{pid}")
        else:
            print("      REJECTED by ledger (cash or structure)")

    print(f"\nopened {opened} position(s)")
    return 0


def cmd_manage(args) -> int:
    import options_paper_engine as ope
    import options_strategy as strat

    ope.ensure_db()
    positions = ope.get_open_positions()
    if not positions:
        print("no open positions")
        return 0

    price_map = _price_map_for(positions)
    if not price_map:
        print("could not fetch option premiums -- broker throttled/expired")
        print("time stops still evaluated:")

    closed = 0
    for pos in positions:
        value = ope.position_value(pos, price_map)
        decision = strat.evaluate_exit(pos, value)
        tag = f"#{pos['id']} {pos['underlying']:10} {pos['strategy']:18}"

        if decision["action"] == "EXIT":
            if value is None and decision["reason"] != "TIME_STOP":
                print(f"  {tag} EXIT signalled but unpriced -- skipped")
                continue
            exits = {}
            ok = True
            for leg in pos.get("legs", []):
                px = price_map.get(str(leg.get("token")))
                if px is None:
                    ok = False
                    break
                exits[str(leg["token"])] = px
            settle_spot = None
            if not ok:
                # No live quote: if the position has EXPIRED, settle at intrinsic
                # instead of leaving it stuck in the book forever.
                exits, settle_spot = _expiry_settlement_exits(pos)
                if exits is None:
                    print(f"  {tag} EXIT ({decision['reason']}) but legs unpriced")
                    continue
                decision["reason"] = "EXPIRY_SETTLE"   # settled at intrinsic, not a market exit
            if args.dry_run:
                print(f"  {tag} would EXIT ({decision['reason']}) "
                      f"pnl={_fmt_inr(decision['unrealized_pnl'])}")
                continue
            res = ope.close_position(pos["id"], exits,
                                     reason=decision["reason"],
                                     exit_spot=settle_spot)
            if res:
                closed += 1
                note = "  (settled @intrinsic)" if settle_spot is not None else ""
                print(f"  {tag} EXITED ({decision['reason']}) "
                      f"net={_fmt_inr(res['net_pnl'])} ({res['pnl_pct']}%){note}")
        else:
            print(f"  {tag} HOLD  value={_fmt_inr(value)} "
                  f"pnl={_fmt_inr(decision['unrealized_pnl'])} "
                  f"({decision['unrealized_pct']}%)")

    print(f"\nclosed {closed} position(s)")
    return 0


def cmd_squareoff(args) -> int:
    import options_paper_engine as ope

    ope.ensure_db()
    positions = ope.get_open_positions()
    if not positions:
        print("no open positions")
        return 0

    price_map = _price_map_for(positions)
    closed = 0
    for pos in positions:
        exits = {}
        ok = True
        for leg in pos.get("legs", []):
            px = price_map.get(str(leg.get("token")))
            if px is None:
                ok = False
                break
            exits[str(leg["token"])] = px
        settle_spot = None
        reason = args.reason
        if not ok:
            exits, settle_spot = _expiry_settlement_exits(pos)
            if exits is None:
                print(f"  #{pos['id']} {pos['underlying']:10} unpriced -- kept open")
                continue
            reason = "EXPIRY_SETTLE"
        if args.dry_run:
            print(f"  #{pos['id']} {pos['underlying']:10} would square off")
            continue
        res = ope.close_position(pos["id"], exits, reason=reason,
                                 exit_spot=settle_spot)
        if res:
            closed += 1
            print(f"  #{pos['id']} {pos['underlying']:10} closed "
                  f"net={_fmt_inr(res['net_pnl'])} ({res['pnl_pct']}%)")
    print(f"\nsquared off {closed} position(s)")
    return 0


def cmd_status(args) -> int:
    import options_paper_engine as ope

    ope.ensure_db()
    positions = ope.get_open_positions()
    price_map = _price_map_for(positions) if positions else {}
    state = ope.get_portfolio_state(price_map or None)

    print("OPTIONS PAPER BOOK")
    print(f"  capital       {_fmt_inr(state['initial_capital'])}")
    print(f"  cash          {_fmt_inr(state['cash'])}")
    print(f"  open          {state['open_positions']}")
    print(f"  cost basis    {_fmt_inr(state['cost_basis'])}")
    print(f"  value         {_fmt_inr(state['positions_value'])}"
          f"{'' if state['marked_to_market'] else '  (at cost - unpriced)'}")
    print(f"  unrealized    {_fmt_inr(state['unrealized_pnl'])}")
    print(f"  realized      {_fmt_inr(state['realized_pnl'])}")
    print(f"  total value   {_fmt_inr(state['total_value'])} "
          f"({state['total_return_pct']:+.2f}%)")

    if positions:
        print("\nOPEN POSITIONS")
        for pos in positions:
            value = ope.position_value(pos, price_map)
            cost = float(pos.get("net_debit_total") or 0)
            pnl = round(value - cost, 2) if value is not None else None
            print(f"  #{pos['id']} {pos['underlying']:10} {pos['strategy']:18} "
                  f"{pos['lots']} lot  exp {pos['expiry']}")
            for leg in pos.get("legs", []):
                print(f"       {leg['side']:4} {leg['strike']:>10,.1f}"
                      f"{leg['option_type']} @ {leg['entry_premium']}")
            print(f"       cost={_fmt_inr(cost)} value={_fmt_inr(value)} "
                  f"pnl={_fmt_inr(pnl)}")
    return 0


def cmd_history(args) -> int:
    import options_paper_engine as ope

    ope.ensure_db()
    trades = ope.get_closed_trades(limit=args.limit)
    if not trades:
        print("no closed trades")
        return 0

    wins = [t for t in trades if (t.get("net_pnl") or 0) > 0]
    total = sum(float(t.get("net_pnl") or 0) for t in trades)
    charges = sum(float(t.get("charges_total") or 0) for t in trades)

    print(f"CLOSED OPTIONS TRADES ({len(trades)})")
    for t in trades:
        print(f"  #{t['id']} {t['exit_date']} {t['underlying']:10} "
              f"{t['strategy']:18} {t.get('exit_reason','') or '':10} "
              f"net={_fmt_inr(t.get('net_pnl'))} ({t.get('pnl_pct')}%)")
    print(f"\n  trades   {len(trades)}")
    print(f"  win rate {len(wins) / len(trades) * 100:.1f}%")
    print(f"  net P&L  {_fmt_inr(total)}")
    print(f"  charges  {_fmt_inr(charges)}")
    return 0


def cmd_snapshot(args) -> int:
    import options_oi_scanner as scanner

    symbols = args.symbols or DEFAULT_UNDERLYINGS
    total = 0
    for sym in symbols:
        try:
            n = scanner.snapshot_oi(sym)
        except Exception as exc:
            print(f"  {sym:12} failed: {exc}")
            continue
        total += n
        print(f"  {sym:12} {n} strike-rows")
    print(f"\nsnapshotted {total} row(s)")
    return 0


def cmd_monitor(args) -> int:
    import options_oi_scanner as scanner

    symbols = args.symbols or DEFAULT_UNDERLYINGS
    triggers = scanner.monitor(symbols, min_change_pct=args.min_change,
                               take_snapshot=not args.no_snapshot)
    if not triggers:
        print("no significant OI changes (need >=2 snapshots per underlying)")
        return 0
    for t in triggers:
        conf = t.get("confirmation") or {}
        print(f"  {t['underlying']:10} {t['strike']:>10,.1f}{t['option_type']} "
              f"OI {t['oi_change_pct']:+7.1f}%  {t['signal']:22} "
              f"{t['bias']:8} confirmed={conf.get('confirmed')} "
              f"({conf.get('agree')}/{conf.get('checks')})")
    return 0


def cmd_reset(args) -> int:
    import options_paper_engine as ope

    if not args.confirm:
        print("refusing to reset without --confirm")
        return 1
    ope.reset(confirm=True)
    print("options paper book reset")
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Options paper trading runner")
    sub = ap.add_subparsers(dest="cmd")

    def _common(p):
        p.add_argument("--symbols", nargs="*", help="explicit underlyings")
        p.add_argument("--limit", type=int, default=DEFAULT_SCAN_LIMIT)
        # "both" (the actual default) scans NIFTY/BANKNIFTY *and* the F&O stock
        # universe together (options_chain.get_underlyings(None)). Previously this
        # defaulted to "index" only, so the scheduled scan/trade runs never looked
        # at individual F&O stocks even though the scanner/strategy/liquidity-gate
        # code was written to treat index and stock options as first-class equals
        # (see fno_universe()'s own docstring: "'stock' (default, per the
        # strategy doc)"). --limit still bounds broker-call cost per run.
        p.add_argument("--kind", default="both", choices=["stock", "index", "both"])

    p_scan = sub.add_parser("scan", help="find S/R x OI confluence")
    _common(p_scan)
    p_scan.add_argument("--all", action="store_true", help="show non-matches")
    p_scan.add_argument("--snapshot", action="store_true")
    p_scan.set_defaults(func=cmd_scan)

    p_trade = sub.add_parser("trade", help="open paper positions")
    _common(p_trade)
    p_trade.add_argument("--risk-pct", type=float,
                         default=None, help="%% of capital risked per trade")
    p_trade.add_argument("--max-positions", type=int, default=MAX_CONCURRENT)
    p_trade.add_argument("--no-spread", action="store_true",
                         help="buy naked long options instead of debit spreads")
    p_trade.add_argument("--dry-run", action="store_true")
    p_trade.set_defaults(func=cmd_trade)

    p_manage = sub.add_parser("manage", help="apply exit rules")
    p_manage.add_argument("--dry-run", action="store_true")
    p_manage.set_defaults(func=cmd_manage)

    p_sq = sub.add_parser("squareoff", help="close all positions")
    p_sq.add_argument("--reason", default="squareoff")
    p_sq.add_argument("--dry-run", action="store_true")
    p_sq.set_defaults(func=cmd_squareoff)

    p_status = sub.add_parser("status", help="portfolio state")
    p_status.set_defaults(func=cmd_status)

    p_hist = sub.add_parser("history", help="closed trades")
    p_hist.add_argument("--limit", type=int, default=50)
    p_hist.set_defaults(func=cmd_history)

    p_snap = sub.add_parser("snapshot", help="persist chain OI")
    p_snap.add_argument("--symbols", nargs="*")
    p_snap.set_defaults(func=cmd_snapshot)

    p_mon = sub.add_parser("monitor", help="significant OI changes")
    p_mon.add_argument("--symbols", nargs="*")
    p_mon.add_argument("--min-change", type=float, default=20.0)
    p_mon.add_argument("--no-snapshot", action="store_true")
    p_mon.set_defaults(func=cmd_monitor)

    p_reset = sub.add_parser("reset", help="wipe the paper book")
    p_reset.add_argument("--confirm", action="store_true")
    p_reset.set_defaults(func=cmd_reset)

    args = ap.parse_args(argv)
    if not getattr(args, "func", None):
        ap.print_help()
        return 1

    # risk_pct default comes from the strategy module so there is one source.
    if getattr(args, "risk_pct", None) is None and args.cmd == "trade":
        import options_strategy as strat
        args.risk_pct = strat.DEFAULT_RISK_PCT

    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
