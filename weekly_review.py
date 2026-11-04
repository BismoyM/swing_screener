#!/usr/bin/env python3
"""
weekly_review.py — Weekend Performance Review

Runs only on Saturday and Sunday.
Pulls extended journal stats and surfaces:
    - Weekly performance (closed trades this week)
    - All-time win rate, avg R, streak
    - Average holding days across closed trades
    - Biggest mistake (most recent stop-loss exit)
    - Lessons recorded in journal
    - Plan for next week (rule-based, from regime + drawdown + slots)

Run standalone: python3 weekly_review.py
Imported by:    morning_brief.py
"""

from datetime import date, timedelta

try:
    import yfinance as yf
except Exception:
    yf = None  # optional: only needed by _nifty_return_since(); tax/journal stats work without it

from journal import get_stats, get_open_trades
from config import CAPITAL, MAX_POSITIONS

try:
    import sqlite3, os
    _DB_PATH = os.path.expanduser("~/swing_screener_journal.db")
    _HAS_DB  = True
except Exception:
    _HAS_DB  = False


# ─────────────────────────────────────────────────────────────
# WEEKEND GATE
# ─────────────────────────────────────────────────────────────

def is_weekend():
    """True if today is Saturday (5) or Sunday (6)."""
    return date.today().weekday() >= 5


# ─────────────────────────────────────────────────────────────
# DB HELPERS
# ─────────────────────────────────────────────────────────────

def _get_closed_trades(since_date=None):
    """
    Fetch closed trades from the journal DB.
    Optionally filtered by exit_date >= since_date (date object).
    Returns list of row dicts.
    """
    if not _HAS_DB:
        return []
    try:
        conn   = sqlite3.connect(_DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        if since_date:
            since_str = since_date.isoformat()
            cursor.execute(
                "SELECT * FROM trades WHERE status='CLOSED' AND exit_date >= ?",
                (since_str,)
            )
        else:
            cursor.execute("SELECT * FROM trades WHERE status='CLOSED'")

        rows = [dict(r) for r in cursor.fetchall()]
        conn.close()
        return rows
    except Exception:
        return []


def _compute_avg_holding_days(closed_trades):
    """Compute average holding days for trades that have both entry_date and exit_date."""
    durations = []
    for t in closed_trades:
        try:
            entry = date.fromisoformat(str(t['entry_date']))
            exitt = date.fromisoformat(str(t['exit_date']))
            days  = (exitt - entry).days
            if days >= 0:
                durations.append(days)
        except Exception:
            continue
    if not durations:
        return None
    return round(sum(durations) / len(durations), 1)


def _find_biggest_mistake(closed_trades):
    """
    Return the most recent trade that exited via stop loss (pnl < 0).
    Returns a dict or None.
    """
    losses = [t for t in closed_trades if (t.get('pnl') or 0) < 0]
    if not losses:
        return None
    losses_sorted = sorted(
        losses,
        key=lambda t: t.get('exit_date') or '0000-00-00',
        reverse=True
    )
    return losses_sorted[0]


def _get_lessons_from_journal(n=5):
    """Return last N non-empty lesson strings from closed trades."""
    if not _HAS_DB:
        return []
    try:
        conn   = sqlite3.connect(_DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        cursor.execute(
            "SELECT lesson, symbol, exit_date FROM trades WHERE status='CLOSED' AND lesson IS NOT NULL AND lesson != '' ORDER BY exit_date DESC LIMIT ?",
            (n,)
        )
        rows = [dict(r) for r in cursor.fetchall()]
        conn.close()
        return rows
    except Exception:
        return []


# ─────────────────────────────────────────────────────────────
# BENCHMARK & TAX HELPERS
# ─────────────────────────────────────────────────────────────

def _fy_start():
    """Return start of current Indian Financial Year (April 1)."""
    today = date.today()
    if today.month >= 4:
        return date(today.year, 4, 1)
    return date(today.year - 1, 4, 1)


def _nifty_return_since(close_series, since):
    """Return % change from first bar on/after `since` (date) to latest. None on failure."""
    try:
        latest = float(close_series.iloc[-1])
        filtered = []
        for ts, val in close_series.items():
            ts_date = ts.date() if hasattr(ts, 'date') else ts
            if ts_date >= since:
                filtered.append(float(val))
        if not filtered:
            return None
        return round((latest / filtered[0] - 1) * 100, 2)
    except Exception:
        return None


def _fetch_nifty_benchmark():
    """
    Fetch Nifty 50 returns: this week, this month (~21 trading days), YTD, FY.
    Returns dict or None on failure.
    Keys: week_pct, month_pct, ytd_pct, fy_pct, latest_close
    """
    try:
        try:
            from market_data import get_candles as _md_wk_candles
            df = _md_wk_candles('^NSEI', interval='1d', days=420)
            if df is None or df.empty:
                df = yf.Ticker('^NSEI').history(period='400d')
        except Exception:
            df = yf.Ticker('^NSEI').history(period='400d')
        if df.empty or len(df) < 5:
            return None
        close = df['Close'].dropna()
        if len(close) < 2:
            return None

        today  = date.today()
        latest = float(close.iloc[-1])

        # Week: Monday of this week
        week_start = today - timedelta(days=today.weekday())
        week_pct   = _nifty_return_since(close, week_start)

        # Month: ~21 trading days
        month_pct = round((latest / float(close.iloc[-21]) - 1) * 100, 2) if len(close) >= 21 else None

        # YTD: Jan 1 of current year
        ytd_pct = _nifty_return_since(close, date(today.year, 1, 1))

        # FY: April 1 (Indian FY)
        fy_pct = _nifty_return_since(close, _fy_start())

        return {
            'week_pct':    week_pct,
            'month_pct':   month_pct,
            'ytd_pct':     ytd_pct,
            'fy_pct':      fy_pct,
            'latest_close': round(latest, 0),
        }
    except Exception:
        return None


def _compute_stcg_tax():
    """
    Estimate Indian STCG tax (20% post Finance Act 2024) on net gains
    from closed trades in the current FY (April 1 → March 31).
    Returns dict with breakdown.
    """
    fy = _fy_start()
    all_closed = _get_closed_trades()
    fy_trades  = [
        t for t in all_closed
        if t.get('exit_date') and str(t['exit_date']) >= fy.isoformat()
    ]

    gross_profit = sum(t.get('pnl', 0) for t in fy_trades if (t.get('pnl') or 0) > 0)
    gross_loss   = sum(t.get('pnl', 0) for t in fy_trades if (t.get('pnl') or 0) < 0)
    net_stcg     = gross_profit + gross_loss  # loss is negative

    # STCG rate: 20% (Finance Act 2024, effective July 23 2024)
    estimated_tax = round(max(0.0, net_stcg * 0.20), 2) if net_stcg > 0 else 0.0
    net_after_tax = round(net_stcg - estimated_tax, 2)

    return {
        'fy_start':      fy.isoformat(),
        'fy_trades':     len(fy_trades),
        'gross_profit':  round(gross_profit, 2),
        'gross_loss':    round(gross_loss, 2),
        'net_stcg':      round(net_stcg, 2),
        'estimated_tax': estimated_tax,
        'net_after_tax': net_after_tax,
        'tax_rate_pct':  20.0,
    }


# Standard Indian advance-tax cumulative schedule (Sec 211): by each due date,
# this % of the FULL YEAR's estimated tax liability must be paid so far.
_ADVANCE_TAX_SCHEDULE = [
    ('Jun 15', 6, 15, 15.0),
    ('Sep 15', 9, 15, 45.0),
    ('Dec 15', 12, 15, 75.0),
    ('Mar 15', 3, 15, 100.0),
]


def _advance_tax_ladder(estimated_tax_ytd, fy_start):
    """
    Build the advance-tax due-date ladder for the current FY, using the
    STCG tax estimated *so far* as a stand-in for full-year liability.
    This is necessarily an approximation — it assumes the rest of the year
    looks like the trades already closed, and it does NOT know about any
    other income the user has. Always a floor estimate, not a filing figure.
    """
    today = date.today()
    rows = []
    for label, month, day, pct in _ADVANCE_TAX_SCHEDULE:
        year = fy_start.year if month >= 4 else fy_start.year + 1
        due_date = date(year, month, day)
        cumulative_due = round(estimated_tax_ytd * pct / 100.0, 2)
        rows.append({
            'label':          label,
            'due_date':       due_date.isoformat(),
            'cumulative_pct': pct,
            'cumulative_due': cumulative_due,
            'status':         'PAST' if due_date < today else ('NEXT' if due_date >= today else 'UPCOMING'),
        })
    # mark exactly one "NEXT" — the earliest not-yet-past deadline
    seen_next = False
    for r in rows:
        if r['status'] == 'PAST':
            continue
        if not seen_next:
            r['status'] = 'NEXT'
            seen_next = True
        else:
            r['status'] = 'UPCOMING'
    return rows


def get_tax_summary():
    """
    Public wrapper: equity STCG estimate + advance-tax ladder + an honest
    note that F&O (options) is separate business income, not STCG, and
    cannot be estimated here without knowing the user's income slab.

    IMPORTANT: this is a directional estimate only, for planning — not a
    filing figure. It only knows about trades in this platform's own
    journal; it has no visibility into other income, deductions or trades
    made outside this system.
    """
    stcg = _compute_stcg_tax()
    ladder = _advance_tax_ladder(stcg['estimated_tax'], _fy_start())
    return {
        'stcg':            stcg,
        'advance_tax_ladder': ladder,
        'fno_note': (
            "Options (F&O) P&L is taxed as non-speculative BUSINESS INCOME at your "
            "applicable income-tax slab rate, not the 20% STCG rate above. It is not "
            "estimated here because that depends on your total income from all sources. "
            "See the Options paper book's realized P&L for the turnover figure to hand "
            "to your CA."
        ),
        'disclaimer': (
            "Estimate only, for planning — not a filing figure. Based solely on trades "
            "recorded in this platform; consult a CA before making any tax payment."
        ),
    }


# ─────────────────────────────────────────────────────────────
# PUBLIC API
# ─────────────────────────────────────────────────────────────

def get_weekly_stats():
    """
    Returns an extended stats dict:
        all-time stats from get_stats() +
        week_trades     : list of trades closed this week
        week_pnl        : total P&L for the week
        week_wins       : wins this week
        week_losses     : losses this week
        avg_holding_days: float | None
        best_trade      : dict | None
        worst_trade     : dict | None
        biggest_mistake : dict | None (most recent stop-loss exit)
        lessons         : list of {symbol, lesson, exit_date}
        consecutive_losses: int
    """
    base_stats   = get_stats()
    week_start   = date.today() - timedelta(days=date.today().weekday())
    week_trades  = _get_closed_trades(since_date=week_start)
    all_closed   = _get_closed_trades()

    week_pnl    = sum((t.get('pnl') or 0) for t in week_trades)
    week_wins   = sum(1 for t in week_trades if (t.get('pnl') or 0) > 0)
    week_losses = sum(1 for t in week_trades if (t.get('pnl') or 0) < 0)

    # Best / worst trade this week
    best_trade  = None
    worst_trade = None
    if week_trades:
        best_trade  = max(week_trades, key=lambda t: t.get('pnl') or 0)
        worst_trade = min(week_trades, key=lambda t: t.get('pnl') or 0)

    # Average holding days across all closed trades
    avg_holding = _compute_avg_holding_days(all_closed)

    # Biggest mistake: most recent losing trade
    biggest_mistake = _find_biggest_mistake(all_closed)

    # Recent lessons
    lessons = _get_lessons_from_journal(n=5)

    # Consecutive losses at the tail of closed history
    consec = 0
    for t in reversed(all_closed):
        if (t.get('pnl') or 0) < 0:
            consec += 1
        else:
            break

    return {
        **base_stats,
        'week_trades':        week_trades,
        'week_pnl':           week_pnl,
        'week_wins':          week_wins,
        'week_losses':        week_losses,
        'avg_holding_days':   avg_holding,
        'best_trade':         best_trade,
        'worst_trade':        worst_trade,
        'biggest_mistake':    biggest_mistake,
        'lessons':            lessons,
        'consecutive_losses': consec,
        'nifty_benchmark':    _fetch_nifty_benchmark(),
        'stcg':               _compute_stcg_tax(),
    }


def _build_next_week_plan(stats, market_decision=None, drawdown_stats=None):
    """
    Rule-based plan for next week. Returns list of strings.
    """
    plan  = []
    open_ = len(get_open_trades())
    slots = max(0, 5 - open_)

    # Regime-based action
    if market_decision:
        regime = market_decision.get('regime', 'UNKNOWN')
        if regime == 'BULL':
            plan.append(f"Market is in BULL regime — target {min(slots, 2)} new setups with full 1% risk.")
        elif regime == 'BEAR':
            plan.append("Market in BEAR — no new swing entries. Focus on managing exits and protecting capital.")
        else:
            plan.append("Market SIDEWAYS — take only A-grade setups (score 80+). Max 1 new position.")
    else:
        plan.append("Run morning_brief.py Monday morning to confirm regime before any trades.")

    # Drawdown guidance
    if drawdown_stats:
        alert = drawdown_stats.get('alert_level', 'NORMAL')
        if alert in ('DANGER', 'STOP_TRADING'):
            plan.append("Drawdown is elevated — reduce risk per trade to 0.5% until account recovers.")
        elif alert == 'CAUTION':
            plan.append("Mild drawdown — stick to 1% risk but be extra selective about setup quality.")

    # Consecutive losses
    if stats.get('consecutive_losses', 0) >= 3:
        plan.append(
            f"{stats['consecutive_losses']} consecutive losses — take a day off before the next entry. "
            "Emotional decisions after a losing streak destroy accounts."
        )

    # Win rate guidance
    wr = stats.get('win_rate_pct', 0)
    if wr > 0 and wr < 40:
        plan.append(
            f"Win rate {wr:.0f}% is below 40% — review entry criteria. "
            "Only take setups where EMA, RSI, volume, and ADX all align."
        )

    # Slot guidance
    if slots == 0:
        plan.append("All 5 slots occupied — focus entirely on managing existing positions. No new entries.")
    elif slots >= 3:
        plan.append(f"{slots} position slots free — good capacity for new setups if market cooperates.")

    # Default
    if not plan:
        plan.append("Continue following the process: brief every morning, pretrade check every entry, journal every close.")

    return plan


# ─────────────────────────────────────────────────────────────
# PRINTER
# ─────────────────────────────────────────────────────────────

def print_weekly_review(market_decision=None, drawdown_stats=None):
    W = 72
    print(f"\n{'═' * W}")
    print(f"  SECTION 10 — WEEKLY REVIEW  [{date.today().strftime('%d %b %Y')}]")
    print(f"{'═' * W}")

    stats = get_weekly_stats()

    # ── THIS WEEK ──────────────────────────────────────────────
    print(f"\n  This Week")
    print(f"  {'─' * 40}")
    print(f"  Trades closed  : {len(stats['week_trades'])}")
    sign = '+' if stats['week_pnl'] >= 0 else ''
    week_pct = round(stats['week_pnl'] / CAPITAL * 100, 2)
    print(f"  Net P&L        : {sign}₹{stats['week_pnl']:,.0f}  ({'+' if week_pct >= 0 else ''}{week_pct:.2f}% of ₹3L)")
    print(f"  Wins / Losses  : {stats['week_wins']} / {stats['week_losses']}")

    if stats['best_trade']:
        bt    = stats['best_trade']
        bp    = bt.get('pnl', 0)
        bsign = '+' if bp >= 0 else ''
        print(f"  Best trade     : {bt['symbol']}  {bsign}₹{bp:,.0f}")
    if stats['worst_trade'] and stats['worst_trade'].get('pnl', 0) < 0:
        wt = stats['worst_trade']
        wp = wt.get('pnl', 0)
        print(f"  Worst trade    : {wt['symbol']}  ₹{wp:,.0f}")

    # ── NIFTY BENCHMARK ────────────────────────────────────────
    print(f"\n  Nifty 50 Benchmark")
    print(f"  {'─' * 40}")
    benchmark = _fetch_nifty_benchmark()
    total_pnl = stats.get('total_pnl', 0)
    fy_start  = _fy_start()

    if benchmark:
        # FY-to-date portfolio return vs Nifty
        fy_trades_result = _compute_stcg_tax()
        fy_pnl       = (fy_trades_result['gross_profit'] + fy_trades_result['gross_loss'])
        fy_port_pct  = round(fy_pnl / CAPITAL * 100, 2)
        nifty_latest = benchmark['latest_close']

        def _alpha_str(port, nifty):
            if port is None or nifty is None:
                return "N/A"
            a = round(port - nifty, 2)
            return ('+' if a >= 0 else '') + str(a) + '%'

        w_port = '+' + str(week_pct) + '%' if week_pct >= 0 else str(week_pct) + '%'
        w_nif  = ('+' + str(benchmark['week_pct']) + '%') if benchmark['week_pct'] and benchmark['week_pct'] >= 0 else str(benchmark.get('week_pct', 'N/A')) + '%'

        print(f"  Nifty close    : ₹{nifty_latest:,.0f}")
        if benchmark['week_pct'] is not None:
            alpha_w = _alpha_str(week_pct, benchmark['week_pct'])
            nw_sign = '+' if benchmark['week_pct'] >= 0 else ''
            print(f"  This week      : Portfolio {'+' if week_pct >= 0 else ''}{week_pct:.2f}%  vs  Nifty {nw_sign}{benchmark['week_pct']:.2f}%  →  Alpha {alpha_w}")
        if benchmark['month_pct'] is not None:
            nm_sign = '+' if benchmark['month_pct'] >= 0 else ''
            print(f"  Monthly Nifty  : {nm_sign}{benchmark['month_pct']:.2f}%  (21-day return)")
        if benchmark['fy_pct'] is not None:
            alpha_fy = _alpha_str(fy_port_pct, benchmark['fy_pct'])
            nf_sign  = '+' if benchmark['fy_pct'] >= 0 else ''
            fp_sign  = '+' if fy_port_pct >= 0 else ''
            print(f"  FY {fy_start.year}-{str(fy_start.year+1)[2:]}      : Portfolio {fp_sign}{fy_port_pct:.2f}%  vs  Nifty {nf_sign}{benchmark['fy_pct']:.2f}%  →  Alpha {alpha_fy}")
        if benchmark['ytd_pct'] is not None:
            ny_sign = '+' if benchmark['ytd_pct'] >= 0 else ''
            print(f"  YTD Nifty      : {ny_sign}{benchmark['ytd_pct']:.2f}%  (Jan 1 to today)")
    else:
        print(f"  Benchmark data unavailable — check internet connection")

    # ── ALL-TIME PERFORMANCE ───────────────────────────────────
    print(f"\n  All-Time Performance")
    print(f"  {'─' * 40}")
    print(f"  Total trades   : {stats.get('total_trades', 0)}")
    wr = stats.get('win_rate_pct', 0)
    print(f"  Win rate       : {wr:.0f}%  (target ≥ 50%)")
    tp_sign = '+' if total_pnl >= 0 else ''
    tp_pct  = round(total_pnl / CAPITAL * 100, 2)
    print(f"  Total P&L      : {tp_sign}₹{total_pnl:,.0f}  ({tp_sign}{tp_pct:.2f}% of ₹3L)")
    pf = stats.get('profit_factor', 0)
    pf_str = f"{pf:.2f}" if pf != float('inf') else "∞"
    print(f"  Profit factor  : {pf_str}")

    avg_r = stats.get('avg_r', None)
    if avg_r is not None:
        print(f"  Expectancy     : {avg_r:+.2f}R  per trade  (target ≥ +0.5R)")
        if stats.get('avg_win_r') is not None:
            print(f"  Avg win        : {stats['avg_win_r']:+.2f}R")
        if stats.get('avg_loss_r') is not None:
            print(f"  Avg loss       : {stats['avg_loss_r']:+.2f}R")
    else:
        print(f"  Expectancy     : N/A  (add trades with --setup-type to enable)")

    if stats['avg_holding_days'] is not None:
        print(f"  Avg holding    : {stats['avg_holding_days']} days per trade")

    # Streaks
    cur = stats.get('current_streak', 0)
    if cur > 0:
        print(f"  Current streak : {cur} consecutive win(s)")
    elif cur < 0:
        print(f"  Current streak : {abs(cur)} consecutive loss(es) ⚠")
    mw = stats.get('max_win_streak', 0)
    ml = stats.get('max_loss_streak', 0)
    if mw or ml:
        print(f"  Best streak    : {mw} wins  |  Worst: {ml} consecutive losses")

    max_dd = stats.get('max_drawdown_pct', 0)
    if max_dd > 0:
        print(f"  Max drawdown   : {max_dd:.2f}% of ₹3L  (system-level equity drawdown)")

    # Best / worst month
    if stats.get('best_month'):
        bm, bv = stats['best_month']
        wm_item = stats.get('worst_month')
        print(f"  Best month     : {bm}  +₹{bv:,.0f}")
        if wm_item:
            wm, wv = wm_item
            print(f"  Worst month    : {wm}  ₹{wv:,.0f}")

    # ── SETUP PERFORMANCE ─────────────────────────────────────
    breakdown = stats.get('setup_breakdown', {})
    real_setups = {k: v for k, v in breakdown.items() if k != 'UNCLASSIFIED'}
    if real_setups:
        print(f"\n  Setup Performance")
        print(f"  {'─' * 40}")
        print(f"  {'Setup':<16}  {'Trades':>6}  {'Win%':>6}  {'Exp R':>7}")
        print(f"  {'─'*16}  {'─'*6}  {'─'*6}  {'─'*7}")
        for stype in sorted(real_setups.keys(), key=lambda k: real_setups[k]['trades'], reverse=True):
            d   = real_setups[stype]
            exp = (f"{d['expectancy_r']:+.2f}R" if d['expectancy_r'] is not None else "  N/A ")
            print(f"  {stype:<16}  {d['trades']:>6}  {d['win_rate']:>5.1f}%  {exp:>7}")

        # Best and worst performing setup by expectancy
        with_exp = {k: v for k, v in real_setups.items() if v.get('expectancy_r') is not None}
        if with_exp:
            best_s  = max(with_exp.items(), key=lambda x: x[1]['expectancy_r'])
            worst_s = min(with_exp.items(), key=lambda x: x[1]['expectancy_r'])
            print(f"\n  Best setup     : {best_s[0]}  ({best_s[1]['expectancy_r']:+.2f}R expectancy)")
            print(f"  Worst setup    : {worst_s[0]}  ({worst_s[1]['expectancy_r']:+.2f}R expectancy)")

    # ── BIGGEST MISTAKE ────────────────────────────────────────
    if stats['biggest_mistake']:
        print(f"\n  Biggest Mistake This Cycle")
        print(f"  {'─' * 40}")
        m          = stats['biggest_mistake']
        mp         = m.get('pnl', 0)
        lesson_txt = m.get('lesson', 'No lesson recorded')
        print(f"  {m['symbol']}  ₹{mp:,.0f}  [{m.get('entry_date', '?')} → {m.get('exit_date', '?')}]")
        print(f"  Lesson: {lesson_txt}")

    # ── JOURNAL LESSONS ────────────────────────────────────────
    if stats['lessons']:
        print(f"\n  Recent Lessons From Journal")
        print(f"  {'─' * 40}")
        for row in stats['lessons']:
            sym  = row.get('symbol', '?')
            les  = row.get('lesson', '')
            exdt = row.get('exit_date', '')
            print(f"  [{exdt}] {sym}: {les}")

    # ── TAX ESTIMATE ───────────────────────────────────────────
    tax = _compute_stcg_tax()
    print(f"\n  Indian Tax Estimate — FY {_fy_start().year}-{str(_fy_start().year + 1)[2:]}")
    print(f"  {'─' * 40}")
    print(f"  Trades this FY : {tax['fy_trades']}  (from {tax['fy_start']})")
    print(f"  Gross profit   : +₹{tax['gross_profit']:,.0f}")
    if tax['gross_loss'] < 0:
        print(f"  Gross loss     : ₹{tax['gross_loss']:,.0f}  (offsets gains)")
    net_sign = '+' if tax['net_stcg'] >= 0 else ''
    print(f"  Net STCG       : {net_sign}₹{tax['net_stcg']:,.0f}")
    if tax['net_stcg'] > 0:
        print(f"  STCG tax @20%  : ₹{tax['estimated_tax']:,.0f}  (estimated)")
        print(f"  Net after tax  : +₹{tax['net_after_tax']:,.0f}")
    else:
        print(f"  No STCG due    : Net loss — ₹{abs(tax['net_stcg']):,.0f} loss can be carried forward 8 years")
    print(f"  Note: Consult a CA for accurate filing. These are estimates only.")

    # ── RECENT IPO LISTINGS ────────────────────────────────────
    try:
        from ipo import get_ipo_data as _get_ipo
        _ipo = _get_ipo()
        _recent = _ipo.get('recent', []) if _ipo and not _ipo.get('error') else []
    except Exception:
        _recent = []

    if _recent:
        print(f"\n  Recent IPO Listings Performance")
        print(f"  {'─' * 40}")
        print(f"  {'Company':<28} {'Issue':>7} {'List':>7} {'List%':>6} {'vs IPO':>7}  Verdict")
        print(f"  {'─'*28} {'─'*7} {'─'*7} {'─'*6} {'─'*7}  {'─'*20}")
        for ipo in _recent:
            lg   = ipo.get('listing_gain')
            li   = ipo.get('live_gain_from_ipo')
            lg_s = f"{lg:+.1f}%" if lg is not None else "—"
            li_s = f"{li:+.1f}%" if li is not None else "—"
            li_arrow = '↑' if (li or 0) > 0 else ('↓' if (li or 0) < 0 else '→')
            print(f"  {ipo['name']:<28} {ipo['ipo_price']:>7.0f} "
                  f"{ipo['listing_price']:>7.0f} {lg_s:>6} {li_s:>7}  "
                  f"{li_arrow} {ipo['verdict']}")

    # ── NEXT WEEK PLAN ─────────────────────────────────────────
    plan = _build_next_week_plan(stats, market_decision, drawdown_stats)
    print(f"\n  Plan For Next Week")
    print(f"  {'─' * 40}")
    for point in plan:
        print(f"  • {point}")

    print()


# ─────────────────────────────────────────────────────────────
# HTML FORMATTER
# ─────────────────────────────────────────────────────────────

def format_weekly_html(market_decision=None, drawdown_stats=None) -> str:
    """Card-based HTML layout for the weekly review."""
    import html as _h

    now_label = date.today().strftime('%A, %d %b %Y')
    stats     = get_weekly_stats()
    benchmark = _fetch_nifty_benchmark()
    tax       = _compute_stcg_tax()
    plan      = _build_next_week_plan(stats, market_decision, drawdown_stats)
    fy_start  = _fy_start()

    # ── This week ─────────────────────────────────────────────
    week_pnl  = stats.get('week_pnl', 0)
    week_pct  = round(week_pnl / CAPITAL * 100, 2)
    pnl_color = '#27ae60' if week_pnl >= 0 else '#e74c3c'
    pnl_s     = f"{'+'if week_pnl>=0 else ''}&#8377;{abs(week_pnl):,.0f}"
    pct_s     = f"{week_pct:+.2f}%"

    bt  = stats.get('best_trade')
    wt  = stats.get('worst_trade')
    best_s  = (f"{_h.escape(bt['symbol'])} &nbsp; {'+'if(bt.get('pnl',0))>=0 else ''}&#8377;{abs(bt.get('pnl',0)):,.0f}"
               if bt else '—')
    worst_s = (f"{_h.escape(wt['symbol'])} &nbsp; &#8377;{wt.get('pnl',0):,.0f}"
               if wt and wt.get('pnl', 0) < 0 else '—')

    week_row = (
        f'<div style="display:flex;gap:12px;flex-wrap:wrap;margin-bottom:2px">'
        + _stat_card('Closed Trades', str(len(stats.get('week_trades', []))), '#2c3e50')
        + _stat_card('Net P&amp;L', f'{pnl_s} ({pct_s})', pnl_color)
        + _stat_card('Wins / Losses', f'{stats.get("week_wins",0)} / {stats.get("week_losses",0)}', '#2c3e50')
        + _stat_card('Best Trade', best_s, '#27ae60')
        + _stat_card('Worst Trade', worst_s, '#e74c3c')
        + '</div>'
    )

    # ── Nifty benchmark ───────────────────────────────────────
    bench_rows = ''
    if benchmark:
        def _alpha(port, nif):
            if port is None or nif is None:
                return 'N/A'
            a = round(port - nif, 2)
            return f"{'+'if a>=0 else ''}{a}%"

        fy_pnl      = tax['gross_profit'] + tax['gross_loss']
        fy_port_pct = round(fy_pnl / CAPITAL * 100, 2)

        if benchmark.get('week_pct') is not None:
            alpha = _alpha(week_pct, benchmark['week_pct'])
            bench_rows += _bench_row('This Week', f"{week_pct:+.2f}%", f"{benchmark['week_pct']:+.2f}%", alpha)
        if benchmark.get('month_pct') is not None:
            bench_rows += _bench_row('Monthly Nifty (21d)', '—', f"{benchmark['month_pct']:+.2f}%", '—')
        if benchmark.get('fy_pct') is not None:
            alpha = _alpha(fy_port_pct, benchmark['fy_pct'])
            bench_rows += _bench_row(f"FY {fy_start.year}-{str(fy_start.year+1)[2:]}", f"{fy_port_pct:+.2f}%", f"{benchmark['fy_pct']:+.2f}%", alpha)
        if benchmark.get('ytd_pct') is not None:
            bench_rows += _bench_row('YTD Nifty', '—', f"{benchmark['ytd_pct']:+.2f}%", '—')

    bench_section = ''
    if bench_rows:
        bench_section = f"""
        <div style="background:white;padding:20px;margin-top:2px">
          <h3 style="margin:0 0 12px;color:#2c3e50">&#128200; Nifty 50 Benchmark</h3>
          <div style="font-size:13px;color:#7f8c8d;margin-bottom:10px">
            Nifty close: &#8377;{benchmark['latest_close']:,.0f}
          </div>
          <table style="width:100%;border-collapse:collapse;font-size:13px">
            <thead>
              <tr style="background:#2c3e50;color:white">
                <th style="padding:8px 12px;text-align:left">Period</th>
                <th style="padding:8px 12px">Portfolio</th>
                <th style="padding:8px 12px">Nifty</th>
                <th style="padding:8px 12px">Alpha</th>
              </tr>
            </thead>
            <tbody>{bench_rows}</tbody>
          </table>
        </div>"""

    # ── All-time performance ───────────────────────────────────
    total_pnl = stats.get('total_pnl', 0)
    total_col = '#27ae60' if total_pnl >= 0 else '#e74c3c'
    pf        = stats.get('profit_factor', 0)
    pf_s      = f"{pf:.2f}" if pf != float('inf') else '&#8734;'
    avg_r     = stats.get('avg_r')
    r_s       = f"{avg_r:+.2f}R" if avg_r is not None else '—'
    wr        = stats.get('win_rate_pct', 0)

    alltime_row = (
        '<div style="display:flex;gap:12px;flex-wrap:wrap">'
        + _stat_card('Total Trades', str(stats.get('total_trades', 0)), '#2c3e50')
        + _stat_card('Win Rate', f'{wr:.0f}%', '#27ae60' if wr >= 50 else '#e74c3c')
        + _stat_card('Total P&amp;L', f"{'+'if total_pnl>=0 else ''}&#8377;{abs(total_pnl):,.0f}", total_col)
        + _stat_card('Profit Factor', pf_s, '#2c3e50')
        + _stat_card('Expectancy', r_s, '#27ae60' if (avg_r or 0) >= 0 else '#e74c3c')
        + '</div>'
    )

    cur = stats.get('current_streak', 0)
    if cur > 0:
        streak_s = f'{cur} consecutive win(s) &#x1F7E2;'
        streak_col = '#27ae60'
    elif cur < 0:
        streak_s = f'{abs(cur)} consecutive loss(es) &#9888;'
        streak_col = '#e74c3c'
    else:
        streak_s = 'No streak'
        streak_col = '#7f8c8d'

    hold_s = f"{stats.get('avg_holding_days','—')} days" if stats.get('avg_holding_days') else '—'
    mdd    = stats.get('max_drawdown_pct', 0)

    # ── Setup breakdown table ─────────────────────────────────
    breakdown  = stats.get('setup_breakdown', {})
    real_setups = {k: v for k, v in breakdown.items() if k != 'UNCLASSIFIED'}
    setup_rows  = ''
    for stype, d in sorted(real_setups.items(), key=lambda x: x[1]['trades'], reverse=True):
        exp = f"{d['expectancy_r']:+.2f}R" if d.get('expectancy_r') is not None else '—'
        ec  = '#27ae60' if (d.get('expectancy_r') or 0) >= 0 else '#e74c3c'
        setup_rows += (
            f'<tr>'
            f'<td style="padding:7px 10px;font-weight:bold">{_h.escape(stype)}</td>'
            f'<td style="padding:7px 10px;text-align:center">{d["trades"]}</td>'
            f'<td style="padding:7px 10px;text-align:center">{d["win_rate"]:.1f}%</td>'
            f'<td style="padding:7px 10px;text-align:center;color:{ec};font-weight:bold">{exp}</td>'
            f'</tr>'
        )

    setup_section = ''
    if setup_rows:
        setup_section = f"""
        <div style="background:white;padding:20px;margin-top:2px">
          <h3 style="margin:0 0 12px;color:#2c3e50">&#128736; Setup Performance</h3>
          <table style="width:100%;border-collapse:collapse;font-size:13px">
            <thead>
              <tr style="background:#2c3e50;color:white">
                <th style="padding:8px 10px;text-align:left">Setup Type</th>
                <th style="padding:8px 10px">Trades</th>
                <th style="padding:8px 10px">Win %</th>
                <th style="padding:8px 10px">Expectancy</th>
              </tr>
            </thead>
            <tbody>{setup_rows}</tbody>
          </table>
        </div>"""

    # ── Tax estimate ───────────────────────────────────────────
    net_stcg = tax.get('net_stcg', 0)
    net_col  = '#27ae60' if net_stcg >= 0 else '#e74c3c'
    tax_html = f"""
    <div style="background:white;padding:20px;margin-top:2px">
      <h3 style="margin:0 0 10px;color:#2c3e50">&#128202; Indian Tax Estimate — FY {fy_start.year}-{str(fy_start.year+1)[2:]}</h3>
      <div style="font-size:12px;color:#7f8c8d;margin-bottom:10px">
        From {_h.escape(tax['fy_start'])} &nbsp;|&nbsp; {tax['fy_trades']} trades this FY
      </div>
      <div style="display:flex;gap:12px;flex-wrap:wrap">
        {_stat_card('Gross Profit', f"+&#8377;{tax['gross_profit']:,.0f}", '#27ae60')}
        {_stat_card('Gross Loss', f"&#8377;{tax['gross_loss']:,.0f}", '#e74c3c' if tax['gross_loss'] < 0 else '#7f8c8d')}
        {_stat_card('Net STCG', f"{'+'if net_stcg>=0 else ''}&#8377;{abs(net_stcg):,.0f}", net_col)}
        {_stat_card('Tax @20%', f"&#8377;{tax['estimated_tax']:,.0f}", '#e74c3c' if tax['estimated_tax'] > 0 else '#27ae60')}
        {_stat_card('Net After Tax', f"{'+'if tax['net_after_tax']>=0 else ''}&#8377;{abs(tax['net_after_tax']):,.0f}" if tax['net_after_tax']>=0 else f"&#8377;{tax['net_after_tax']:,.0f}", net_col)}
      </div>
      <p style="font-size:11px;color:#95a5a6;margin:10px 0 0">
        &#9888; Estimates only. Consult a CA for accurate STCG filing. Losses can be carried forward 8 years.
      </p>
    </div>"""

    # ── Recent IPO listings ────────────────────────────────────
    ipo_recent_html = ''
    try:
        from ipo import get_ipo_data as _get_ipo
        _ipo_data = _get_ipo()
        _recent   = _ipo_data.get('recent', []) if _ipo_data and not _ipo_data.get('error') else []
    except Exception:
        _recent = []

    def _gain_col(v):
        if v is None:
            return '#7f8c8d'
        return '#27ae60' if v > 0 else '#e74c3c'

    if _recent:
        rec_rows = ''
        for ipo in _recent:
            lg        = ipo.get('listing_gain')
            li        = ipo.get('live_gain_from_ipo')
            lg_s      = f"{lg:+.1f}%" if lg is not None else '—'
            li_s      = f"{li:+.1f}%" if li is not None else '—'
            li_arrow  = '&#8593;' if (li or 0) > 0 else ('&#8595;' if (li or 0) < 0 else '&#8594;')
            li_col    = _gain_col(li)
            lg_col    = _gain_col(lg)
            rec_rows += (
                f'<tr>'
                f'<td style="padding:7px 10px">{_h.escape(ipo["name"])}</td>'
                f'<td style="padding:7px 10px;text-align:center">&#8377;{ipo["ipo_price"]:.0f}</td>'
                f'<td style="padding:7px 10px;text-align:center">&#8377;{ipo["listing_price"]:.0f}</td>'
                f'<td style="padding:7px 10px;text-align:center;font-weight:bold;color:{lg_col}">{lg_s}</td>'
                f'<td style="padding:7px 10px;text-align:center;font-weight:bold;color:{li_col}">'
                f'{li_arrow} {li_s}</td>'
                f'<td style="padding:7px 10px;font-size:12px;color:#555">{_h.escape(ipo.get("verdict",""))}</td>'
                f'</tr>'
            )
        ipo_recent_html = f"""
    <div style="background:white;padding:20px;margin-top:2px">
      <h3 style="margin:0 0 5px;color:#16a085">&#128202; Recent IPO Listings Performance</h3>
      <p style="margin:0 0 12px;font-size:12px;color:#7f8c8d">
        How did recent IPOs list vs issue price, and where are they now?
      </p>
      <table style="width:100%;border-collapse:collapse;font-size:13px">
        <thead>
          <tr style="background:#16a085;color:white">
            <th style="padding:8px 10px;text-align:left">Company</th>
            <th style="padding:8px 10px">Issue Price</th>
            <th style="padding:8px 10px">Listing Price</th>
            <th style="padding:8px 10px">Listing Gain</th>
            <th style="padding:8px 10px">Since IPO</th>
            <th style="padding:8px 10px;text-align:left">Verdict</th>
          </tr>
        </thead>
        <tbody>{rec_rows}</tbody>
      </table>
    </div>"""

    # ── Next week plan ─────────────────────────────────────────
    plan_items = ''.join(
        f'<li style="margin-bottom:8px;color:#2c3e50;font-size:13px;line-height:1.5">{_h.escape(p)}</li>'
        for p in plan
    )

    # ── Lessons ───────────────────────────────────────────────
    lessons = stats.get('lessons', [])
    lessons_html = ''
    if lessons:
        lesson_rows = ''.join(
            f'<div style="padding:8px 12px;margin-bottom:6px;background:#f8f9fa;border-radius:4px;font-size:13px">'
            f'<span style="color:#7f8c8d;font-size:11px">[{_h.escape(str(r.get("exit_date","")))}] {_h.escape(str(r.get("symbol","")))}:</span> '
            f'{_h.escape(str(r.get("lesson","")))}</div>'
            for r in lessons
        )
        lessons_html = f"""
        <div style="background:white;padding:20px;margin-top:2px">
          <h3 style="margin:0 0 10px;color:#2c3e50">&#128221; Recent Journal Lessons</h3>
          {lesson_rows}
        </div>"""

    return f"""<html><body style="font-family:Arial,sans-serif;max-width:900px;margin:auto;padding:20px;background:#f5f6fa">

    <div style="background:#2c3e50;color:white;padding:20px;border-radius:8px 8px 0 0">
      <h2 style="margin:0">&#128197; Weekly Review</h2>
      <p style="margin:5px 0;opacity:0.8">Swing Screener &nbsp;|&nbsp; {_h.escape(now_label)}</p>
    </div>

    <div style="background:white;padding:20px;margin-top:2px">
      <h3 style="margin:0 0 12px;color:#2c3e50">&#128200; This Week</h3>
      {week_row}
    </div>

    {bench_section}

    <div style="background:white;padding:20px;margin-top:2px">
      <h3 style="margin:0 0 12px;color:#2c3e50">&#127941; All-Time Performance</h3>
      {alltime_row}
      <div style="margin-top:12px;display:flex;gap:24px;font-size:13px;color:#555;flex-wrap:wrap">
        <div>Current streak: <strong style="color:{streak_col}">{streak_s}</strong></div>
        <div>Avg holding: <strong>{hold_s}</strong></div>
        <div>Max drawdown: <strong style="color:#e74c3c">{mdd:.2f}%</strong></div>
      </div>
    </div>

    {setup_section}
    {lessons_html}
    {tax_html}
    {ipo_recent_html}

    <div style="background:white;padding:20px;margin-top:2px">
      <h3 style="margin:0 0 12px;color:#2c3e50">&#128336; Plan for Next Week</h3>
      <ul style="margin:0;padding-left:20px">{plan_items}</ul>
    </div>

    <div style="background:#fff3cd;padding:15px;margin-top:2px;border-radius:0 0 8px 8px;font-size:13px;color:#856404">
      &#9888; Review your journal entries before the week starts.<br>
      &#9888; Run morning_brief.py every Monday morning before placing any trades.
    </div>

    </body></html>"""


def _stat_card(label, value, color='#2c3e50'):
    return (
        f'<div style="border:1px solid #dee2e6;border-radius:6px;padding:12px 16px;min-width:120px;flex:1">'
        f'<div style="font-size:10px;text-transform:uppercase;color:#7f8c8d;letter-spacing:0.8px;margin-bottom:4px">{label}</div>'
        f'<div style="font-size:16px;font-weight:bold;color:{color}">{value}</div>'
        f'</div>'
    )


def _bench_row(period, portfolio, nifty, alpha):
    a_val = alpha.replace('%', '').replace('+', '').replace('N/A', '')
    try:
        a_col = '#27ae60' if float(a_val) >= 0 else '#e74c3c'
    except ValueError:
        a_col = '#7f8c8d'
    n_col = '#27ae60' if '+' in nifty else '#e74c3c'
    p_col = '#27ae60' if '+' in portfolio else ('#e74c3c' if '-' in portfolio else '#7f8c8d')
    return (
        f'<tr>'
        f'<td style="padding:7px 12px;font-weight:bold">{period}</td>'
        f'<td style="padding:7px 12px;text-align:center;font-weight:bold;color:{p_col}">{portfolio}</td>'
        f'<td style="padding:7px 12px;text-align:center;color:{n_col}">{nifty}</td>'
        f'<td style="padding:7px 12px;text-align:center;font-weight:bold;color:{a_col}">{alpha}</td>'
        f'</tr>'
    )


# ─────────────────────────────────────────────────────────────
# ENTRY POINT
# ─────────────────────────────────────────────────────────────

if __name__ == '__main__':
    if not is_weekend():
        print(f"  Weekly review is available on weekends only.")
        print(f"  Today is {date.today().strftime('%A, %d %b %Y')}.")
    else:
        print_weekly_review()
