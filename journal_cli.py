#!/usr/bin/env python3
"""
journal_cli.py — Phase 7: Trading Journal CLI

Usage:
    python3 journal_cli.py add AZAD 1838 --stop 1782 --shares 15
    python3 journal_cli.py add AZAD 1838 --stop 1782 --shares 15 --t1 1900 --t2 1980 --score 72 --notes "EMA crossover + volume spike"
    python3 journal_cli.py close 3 1920 --reason T1 --lesson "Should have held to T2"
    python3 journal_cli.py open
    python3 journal_cli.py history
    python3 journal_cli.py stats
    python3 journal_cli.py delete 5
"""

import argparse
import sys
from journal import add_trade, close_trade, get_open_trades, get_all_trades, get_stats, delete_trade


def cmd_add(args):
    setup_type = getattr(args, 'setup_type', None)
    tid = add_trade(
        symbol      = args.symbol,
        entry_price = args.entry,
        stop_loss   = args.stop,
        shares      = args.shares,
        target_1    = args.t1,
        target_2    = args.t2,
        target_3    = args.t3,
        sector      = args.sector,
        setup_notes = args.notes,
        score       = args.score,
        setup_type  = setup_type,
    )
    rps  = args.entry - args.stop
    rr1  = f"T1: ₹{args.t1:.2f}" if args.t1 else ""
    stype_str = ("  Setup: " + setup_type.upper()) if setup_type else ""
    print(f"\n  Trade #{tid} added: {args.symbol.upper()}")
    print(f"  Entry ₹{args.entry:.2f}  |  Stop ₹{args.stop:.2f}  |  Risk/share ₹{rps:.2f}")
    print(f"  Shares: {args.shares}  |  Max loss ₹{args.shares * rps:,.0f}  {rr1}{stype_str}")
    print(f"  Risk taken: ₹{args.shares * rps:,.0f}  (stored for R-multiple tracking)")
    print(f"  DB: ~/swing_screener_journal.db\n")


def cmd_close(args):
    result = close_trade(
        trade_id   = args.id,
        exit_price = args.exit_price,
        exit_reason = args.reason,
        lesson     = args.lesson,
    )
    color = "PROFIT" if result['pnl'] > 0 else "LOSS"
    sign  = "+" if result['pnl'] > 0 else ""
    print(f"\n  Trade #{args.id} closed: {result['symbol']}")
    print(f"  Entry ₹{result['entry']:.2f} → Exit ₹{result['exit']:.2f}  ({result['shares']} shares)")
    print(f"  P&L: {sign}₹{result['pnl']:,.2f}  ({sign}{result['pnl_pct']:.2f}%)  [{color}]")
    if result.get('r_multiple') is not None:
        print(f"  R-Multiple: {result['r_multiple']:+.2f}R  (your edge per unit of risk taken)")
    if args.reason:
        print(f"  Exit: {args.reason}")
    if args.lesson:
        print(f"  Lesson: {args.lesson}")
    print()


def cmd_open(args):
    trades = get_open_trades()
    if not trades:
        print("\n  No open trades.\n")
        return
    W = 72
    print(f"\n{'═'*W}")
    print(f"  OPEN TRADES  [{len(trades)} positions]")
    print(f"{'═'*W}")
    print(f"  {'ID':>3}  {'Symbol':<10}  {'Entry':>8}  {'Stop':>8}  {'Shares':>6}  {'Risk ₹':>9}  {'Date':<12}  Notes")
    print(f"  {'─'*3}  {'─'*10}  {'─'*8}  {'─'*8}  {'─'*6}  {'─'*9}  {'─'*12}  {'─'*20}")
    for t in trades:
        rps  = t['entry_price'] - t['stop_loss']
        risk = rps * t['shares']
        notes = (t['setup_notes'] or '')[:25]
        print(f"  {t['id']:>3}  {t['symbol']:<10}  ₹{t['entry_price']:>7.2f}  ₹{t['stop_loss']:>7.2f}"
              f"  {t['shares']:>6}  ₹{risk:>8,.0f}  {t['entry_date']:<12}  {notes}")
    print()


def cmd_history(args):
    trades = get_all_trades(limit=args.n)
    if not trades:
        print("\n  No trades recorded yet.\n")
        return
    closed = [t for t in trades if t['status'] == 'CLOSED']
    W = 80
    print(f"\n{'═'*W}")
    print(f"  TRADE HISTORY  [last {len(trades)} trades]")
    print(f"{'═'*W}")
    print(f"  {'ID':>3}  {'Symbol':<10}  {'Entry':>8}  {'Exit':>8}  {'Shares':>6}  {'P&L ₹':>10}  {'P&L%':>6}  {'R':>6}  Setup")
    print(f"  {'─'*3}  {'─'*10}  {'─'*8}  {'─'*8}  {'─'*6}  {'─'*10}  {'─'*6}  {'─'*6}  {'─'*10}")
    for t in trades:
        stype = (t.get('setup_type') or '')[:10]
        if t['status'] == 'CLOSED':
            pnl     = t['pnl'] or 0
            pnl_pct = t['pnl_pct'] or 0
            r_mul   = t.get('r_multiple')
            sign    = '+' if pnl >= 0 else ''
            exit_p  = f"₹{t['exit_price']:.2f}" if t['exit_price'] else '—'
            r_str   = f"{r_mul:+.1f}R" if r_mul is not None else "  —  "
            print(f"  {t['id']:>3}  {t['symbol']:<10}  ₹{t['entry_price']:.2f}  {exit_p:>8}"
                  f"  {t['shares']:>6}  {sign}₹{pnl:>9,.0f}  {sign}{pnl_pct:.1f}%  {r_str:>6}  {stype}")
        else:
            print(f"  {t['id']:>3}  {t['symbol']:<10}  ₹{t['entry_price']:.2f}  {'—':>8}"
                  f"  {t['shares']:>6}  {'—':>10}  {'—':>6}  {'—':>6}  {stype}")
    print()


def cmd_stats(args):
    s = get_stats()
    if s['total_trades'] == 0:
        print("\n  No closed trades yet. Record some first!\n")
        return
    W    = 60
    sign = '+' if s['total_pnl'] >= 0 else ''
    pf_str = f"{s['profit_factor']:.2f}" if s['profit_factor'] != float('inf') else "∞"

    print(f"\n{'═'*W}")
    print(f"  JOURNAL STATS  [{s['total_trades']} closed trades]")
    print(f"{'═'*W}")

    # ── Core P&L ──────────────────────────────────────────────
    print(f"  Win rate     : {s['win_rate']:.1f}%   ({s['winners']} wins / {s['losers']} losses)")
    print(f"  Total P&L    : {sign}₹{s['total_pnl']:,.2f}")
    print(f"  Avg win      : ₹{s['avg_win']:,.2f}")
    print(f"  Avg loss     : ₹{s['avg_loss']:,.2f}")
    print(f"  Profit factor: {pf_str}  (>1.5 good, >2 excellent)")
    if s['best_trade']:
        print(f"  Best trade   : {s['best_trade']['symbol']}  +₹{s['best_trade']['pnl']:,.2f}")
    if s['worst_trade']:
        print(f"  Worst trade  : {s['worst_trade']['symbol']}  ₹{s['worst_trade']['pnl']:,.2f}")

    # ── R-Multiple & Expectancy ────────────────────────────────
    if s.get('avg_r') is not None:
        print(f"\n  ── R-Multiple Edge ──")
        print(f"  Expectancy   : {s['avg_r']:+.2f}R  per trade  (target ≥ +0.5R)")
        if s.get('avg_win_r') is not None:
            print(f"  Avg Win      : {s['avg_win_r']:+.2f}R")
        if s.get('avg_loss_r') is not None:
            print(f"  Avg Loss     : {s['avg_loss_r']:+.2f}R")
    else:
        print(f"\n  R-Multiple: not yet available (add new trades with --setup-type to enable)")

    # ── Streaks & Drawdown ─────────────────────────────────────
    print(f"\n  ── Streaks & Drawdown ──")
    cur = s.get('current_streak', 0)
    cur_str = (str(cur) + " win streak") if cur > 0 else (str(abs(cur)) + " loss streak") if cur < 0 else "0"
    print(f"  Current streak  : {cur_str}")
    print(f"  Max win streak  : {s.get('max_win_streak', 0)} trades")
    print(f"  Max loss streak : {s.get('max_loss_streak', 0)} trades")
    print(f"  Max drawdown    : {s.get('max_drawdown_pct', 0):.2f}% of ₹3L capital")

    # ── Monthly P&L ───────────────────────────────────────────
    monthly = s.get('monthly_pnl', {})
    if monthly:
        print(f"\n  ── Monthly P&L ──")
        for month in sorted(monthly.keys())[-6:]:
            mp    = monthly[month]
            msign = '+' if mp >= 0 else ''
            bar   = '█' * min(12, int(abs(mp) / 1000))
            print(f"  {month}  {msign}₹{mp:>9,.0f}  {bar}")
        if s.get('best_month'):
            bm, bv = s['best_month']
            print(f"  Best month  : {bm}  +₹{bv:,.0f}")
        if s.get('worst_month'):
            wm, wv = s['worst_month']
            print(f"  Worst month : {wm}  ₹{wv:,.0f}")

    # ── Setup breakdown ────────────────────────────────────────
    breakdown = s.get('setup_breakdown', {})
    if breakdown and not (len(breakdown) == 1 and 'UNCLASSIFIED' in breakdown):
        print(f"\n  ── Setup Performance ──")
        print(f"  {'Setup':<16}  {'Trades':>6}  {'Win%':>6}  {'Exp R':>7}")
        print(f"  {'─'*16}  {'─'*6}  {'─'*6}  {'─'*7}")
        for stype in sorted(breakdown.keys(), key=lambda k: breakdown[k]['trades'], reverse=True):
            d   = breakdown[stype]
            exp = (f"{d['expectancy_r']:+.2f}R" if d['expectancy_r'] is not None else "  N/A ")
            print(f"  {stype:<16}  {d['trades']:>6}  {d['win_rate']:>5.1f}%  {exp:>7}")

    print()


def cmd_delete(args):
    trades = get_all_trades(limit=200)
    t = next((x for x in trades if x['id'] == args.id), None)
    if not t:
        print(f"\n  Trade #{args.id} not found.\n")
        return
    confirm = input(f"  Delete trade #{args.id} ({t['symbol']} — {t['status']})? [y/N] ").strip().lower()
    if confirm == 'y':
        delete_trade(args.id)
        print(f"  Trade #{args.id} deleted.\n")
    else:
        print("  Cancelled.\n")


def main():
    p = argparse.ArgumentParser(description="NSE AI Terminal Journal")
    sub = p.add_subparsers(dest='cmd')

    # add
    a = sub.add_parser('add', help='Record a new trade')
    a.add_argument('symbol',    type=str,   help='NSE ticker, e.g. AZAD')
    a.add_argument('entry',     type=float, help='Entry price')
    a.add_argument('--stop',    type=float, required=True, help='Stop loss price')
    a.add_argument('--shares',  type=int,   required=True, help='Number of shares')
    a.add_argument('--t1',      type=float, help='Target 1')
    a.add_argument('--t2',      type=float, help='Target 2')
    a.add_argument('--t3',      type=float, help='Target 3')
    a.add_argument('--sector',  type=str,   help='Sector name')
    a.add_argument('--score',   type=int,   help='Screener score at entry')
    a.add_argument('--notes',      type=str,   help='Setup notes (quoted string)')
    a.add_argument('--setup-type', type=str,
                   choices=['PULLBACK', 'BREAKOUT', 'MOMENTUM', 'REVERSAL', 'MEAN_REVERSION', 'OTHER'],
                   dest='setup_type',
                   help='Trade setup classification')

    # close
    c = sub.add_parser('close', help='Close an open trade')
    c.add_argument('id',         type=int,   help='Trade ID')
    c.add_argument('exit_price', type=float, help='Exit price')
    c.add_argument('--reason',   type=str,   choices=['T1', 'T2', 'T3', 'STOP', 'MANUAL'],
                   help='Exit reason')
    c.add_argument('--lesson',   type=str,   help='Lesson learned (quoted)')

    # open
    sub.add_parser('open', help='Show all open trades')

    # history
    h = sub.add_parser('history', help='Show trade history')
    h.add_argument('-n', type=int, default=20, help='Number of trades to show (default 20)')

    # stats
    sub.add_parser('stats', help='Show aggregate P&L statistics')

    # delete
    d = sub.add_parser('delete', help='Delete a trade by ID')
    d.add_argument('id', type=int, help='Trade ID to delete')

    args = p.parse_args()
    if not args.cmd:
        p.print_help()
        sys.exit(0)

    dispatch = {
        'add':     cmd_add,
        'close':   cmd_close,
        'open':    cmd_open,
        'history': cmd_history,
        'stats':   cmd_stats,
        'delete':  cmd_delete,
    }
    dispatch[args.cmd](args)


if __name__ == '__main__':
    main()
