"""
eod_report.py — End-of-Day Review & Next-Day Watchlist

Run after 3:40 PM (market close) to see:
  - MTM P&L for every open position vs today's closing price
  - Alerts: positions within 5% of stop or 3% of T1
  - Nifty close and day change
  - Top 3 gainers / losers from WATCHLIST
  - Next-day action plan derived from alerts

Public API
----------
    get_eod_data()            -> dict
    format_eod_report(data)   -> str
    print_eod_report()        -> None

Run standalone: python3 eod_report.py
"""

import yfinance as yf
from datetime import datetime

from journal import get_open_trades, get_stats
from config import WATCHLIST, CAPITAL


# ─────────────────────────────────────────────────────────────
# DATA LAYER
# ─────────────────────────────────────────────────────────────

def _fetch_close(symbol):
    """Return (close, day_chg_pct) for a .NS ticker. Returns (None, None) on failure."""
    import math
    try:
        try:
            from market_data import get_candles as _md_candles
            df = _md_candles(symbol, interval='1d', days=7)
            if df is None or df.empty:
                df = yf.Ticker(f"{symbol}.NS").history(period="5d")
        except Exception:
            df = yf.Ticker(f"{symbol}.NS").history(period="5d")
        if df is None or df.empty:
            return None, None
        close_ser = df['Close'].dropna()
        if len(close_ser) < 2:
            return None, None
        close_today = float(close_ser.iloc[-1])
        close_prev  = float(close_ser.iloc[-2])
        if math.isnan(close_today) or math.isnan(close_prev) or close_prev == 0:
            return None, None
        day_chg = (close_today / close_prev - 1) * 100
        return close_today, day_chg
    except Exception:
        return None, None


def _fetch_nifty_eod():
    """Return (close, day_chg_pct, vix) for Nifty."""
    try:
        try:
            from market_data import get_candles as _md_candles2
            nifty_df = _md_candles2('^NSEI', interval='1d', days=5)
            if nifty_df is None or nifty_df.empty:
                nifty_df = yf.Ticker('^NSEI').history(period='2d')
        except Exception:
            nifty_df = yf.Ticker('^NSEI').history(period='2d')
        if len(nifty_df) < 2:
            return None, None, None
        close  = float(nifty_df['Close'].iloc[-1])
        prev   = float(nifty_df['Close'].iloc[-2])
        chg    = (close / prev - 1) * 100
    except Exception:
        close = chg = None

    try:
        try:
            from market_data import get_vix as _md_vix
            import pandas as _eod_pd
            _vix_val = _md_vix()
            vix_df = _eod_pd.DataFrame({'Close': [_vix_val]}) if _vix_val else yf.Ticker('^INDIAVIX').history(period='1d')
        except Exception:
            vix_df = yf.Ticker('^INDIAVIX').history(period='1d')
        vix    = float(vix_df['Close'].iloc[-1]) if not vix_df.empty else None
    except Exception:
        vix = None

    return close, chg, vix


def get_eod_data() -> dict:
    """
    Fetch all EOD data and return a structured dict.

    Keys:
        date        str          — today YYYY-MM-DD
        nifty       dict         — {close, day_chg} (None if fetch failed)
        vix         float|None
        positions   list[dict]   — one per open trade with MTM fields
        total_mtm   float        — sum of all position MTM P&L
        top_gainers list[dict]   — top 3 watchlist movers (positive)
        top_losers  list[dict]   — worst 3 watchlist movers
        all_time    dict         — get_stats() result
    """
    today = datetime.now().strftime("%Y-%m-%d")

    # Nifty
    nifty_close, nifty_chg, vix = _fetch_nifty_eod()
    nifty = {'close': nifty_close, 'day_chg': nifty_chg} if nifty_close else None

    # Open positions
    open_trades = get_open_trades()
    positions   = []
    total_mtm     = 0.0
    total_day_mtm = 0.0

    for t in open_trades:
        sym    = t['symbol']
        entry  = float(t['entry_price'])
        stop   = float(t['stop_loss'])
        shares = int(t['shares'])
        t1     = float(t['target_1']) if t['target_1'] else None
        close, day_chg = _fetch_close(sym)

        if close is None:
            continue

        mtm_pnl      = (close - entry) * shares
        mtm_pct      = (close / entry - 1) * 100
        risk_per_unit = entry - stop

        pct_to_stop   = ((close - stop) / stop * 100) if stop > 0 else None
        pct_to_t1     = ((t1 - close) / close * 100) if t1 else None

        near_stop   = pct_to_stop is not None and 0 <= pct_to_stop <= 5
        near_target = pct_to_t1 is not None and 0 <= pct_to_t1 <= 3

        total_mtm += mtm_pnl

        # True day's mark-to-market ("Today MTM", broker M2M convention): close vs
        # previous close for positions held into today; close vs entry for those
        # opened today (no prior close to reference). This is the headline figure —
        # distinct from mtm_pnl, which is lifetime unrealised P&L since entry.
        prev_close    = (close / (1 + day_chg / 100)) if day_chg is not None else None
        opened_today  = str(t.get('entry_date') or '')[:10] == today
        day_mtm       = ((close - entry) * shares if (opened_today or prev_close is None)
                         else (close - prev_close) * shares)
        total_day_mtm += day_mtm

        positions.append({
            'id':          t['id'],
            'symbol':      sym,
            'entry':       entry,
            'stop':        stop,
            'target_1':    t1,
            'shares':      shares,
            'close':       close,
            'day_chg':     day_chg,
            'mtm_pnl':     mtm_pnl,
            'mtm_pct':     mtm_pct,
            'day_mtm':     round(day_mtm, 2),
            'prev_close':  round(prev_close, 2) if prev_close else None,
            'opened_today': opened_today,
            'pct_to_stop': pct_to_stop,
            'pct_to_t1':   pct_to_t1,
            'near_stop':   near_stop,
            'near_target': near_target,
            'setup_type':  t.get('setup_type') or 'UNCLASSIFIED',
        })

    # Watchlist movers — sample up to 30 stocks for speed
    watch_sample = (WATCHLIST or [])[:30]
    watchlist_moves = []
    for sym in watch_sample:
        close, day_chg = _fetch_close(sym)
        if close is not None and day_chg is not None:
            watchlist_moves.append({'symbol': sym, 'close': close, 'day_chg': day_chg})

    watchlist_moves.sort(key=lambda x: x['day_chg'], reverse=True)
    top_gainers = watchlist_moves[:3]
    top_losers  = list(reversed(watchlist_moves[-3:])) if len(watchlist_moves) >= 3 else []

    return {
        'date':        today,
        'nifty':       nifty,
        'vix':         vix,
        'positions':   positions,
        'total_mtm':   total_mtm,
        'total_day_mtm': total_day_mtm,
        'top_gainers': top_gainers,
        'top_losers':  top_losers,
        'all_time':    get_stats(),
    }


def open_positions_mtm() -> dict:
    """Lightweight open-position MTM only (no Nifty/watchlist fetch).

    Returns both the cumulative unrealised P&L (`total_mtm`, close vs entry) and
    the true day's mark-to-market (`total_day_mtm`, close vs previous close, or
    close vs entry for positions opened today). Shared by the dashboard hero and
    the JS live-bridge so both surfaces show an identical "Today MTM".
    """
    today = datetime.now().strftime("%Y-%m-%d")
    total_mtm = 0.0
    total_day_mtm = 0.0
    positions = []
    for t in get_open_trades():
        try:
            sym    = t['symbol']
            entry  = float(t['entry_price'])
            shares = int(t['shares'])
        except (TypeError, ValueError, KeyError):
            continue
        close, day_chg = _fetch_close(sym)
        if close is None:
            continue
        prev_close   = (close / (1 + day_chg / 100)) if day_chg is not None else None
        opened_today = str(t.get('entry_date') or '')[:10] == today
        cum = (close - entry) * shares
        day = cum if (opened_today or prev_close is None) else (close - prev_close) * shares
        total_mtm     += cum
        total_day_mtm += day
        positions.append({
            'symbol':       sym,
            'shares':       shares,
            'entry':        entry,
            'close':        close,
            'prev_close':   round(prev_close, 2) if prev_close else None,
            'day_chg':      day_chg,
            'mtm_pnl':      round(cum, 2),
            'day_mtm':      round(day, 2),
            'opened_today': opened_today,
        })
    return {
        'total_mtm':     round(total_mtm, 2),
        'total_day_mtm': round(total_day_mtm, 2),
        'positions':     positions,
    }


# ─────────────────────────────────────────────────────────────
# FORMATTER
# ─────────────────────────────────────────────────────────────

def format_eod_report(data: dict) -> str:
    W     = 72
    lines = []
    add   = lines.append

    def _sep():
        add('─' * W)

    def _sign(val):
        return '+' if val >= 0 else ''

    add('')
    add('═' * W)
    add('  END-OF-DAY REVIEW  —  Swing Screener')
    add(f"  {datetime.now().strftime('%A, %d %b %Y  %I:%M %p')}")
    add('═' * W)

    # Nifty
    add('')
    add('  MARKET CLOSE')
    _sep()
    nifty = data.get('nifty')
    if nifty and nifty['close']:
        chg = nifty['day_chg']
        chg_str = f"{_sign(chg)}{chg:.2f}%"
        icon = 'UP' if chg >= 0 else 'DN'
        add(f"  Nifty 50   : {nifty['close']:,.2f}  ({chg_str})  [{icon}]")
    else:
        add('  Nifty 50   : data unavailable')

    vix = data.get('vix')
    if vix:
        add(f"  India VIX  : {vix:.2f}")

    # Open positions MTM
    add('')
    add('  OPEN POSITIONS — MTM AT CLOSE')
    _sep()
    positions = data.get('positions', [])
    if not positions:
        add('  No open positions.')
    else:
        header = f"  {'Symbol':<10}  {'Entry':>8}  {'Close':>8}  {'MTM P&L':>10}  {'MTM%':>7}  {'To Stop':>8}  {'To T1':>7}  Alert"
        add(header)
        add('  ' + '─' * (W - 2))
        for p in positions:
            pnl_str  = f"{_sign(p['mtm_pnl'])}₹{abs(p['mtm_pnl']):,.0f}"
            mtm_str  = f"{_sign(p['mtm_pct'])}{p['mtm_pct']:.1f}%"
            stop_str = f"{p['pct_to_stop']:.1f}%" if p['pct_to_stop'] is not None else '—'
            t1_str   = f"{p['pct_to_t1']:.1f}%" if p['pct_to_t1'] is not None else '—'

            alerts = []
            if p['near_stop']:
                alerts.append('NEAR STOP')
            if p['near_target']:
                alerts.append('NEAR T1')
            alert_str = ', '.join(alerts) if alerts else ''

            add(
                f"  {p['symbol']:<10}  {p['entry']:>8.2f}  {p['close']:>8.2f}"
                f"  {pnl_str:>10}  {mtm_str:>7}  {stop_str:>8}  {t1_str:>7}  {alert_str}"
            )

        total  = data['total_mtm']
        add('  ' + '─' * (W - 2))
        add(f"  {'Total MTM':>10}  {_sign(total)}₹{abs(total):,.0f}")

    # Next-day action plan
    add('')
    add('  TOMORROW — WATCH LIST')
    _sep()
    alerts_found = False
    for p in positions:
        if p['near_stop']:
            add(f"  STOP WATCH  {p['symbol']}  —  within {p['pct_to_stop']:.1f}% of stop ₹{p['stop']:.2f}. "
                f"Review if it gaps down at open.")
            alerts_found = True
        if p['near_target']:
            add(f"  T1 WATCH    {p['symbol']}  —  within {p['pct_to_t1']:.1f}% of T1 ₹{p['target_1']:.2f}. "
                f"Consider partial exit (40%) at T1.")
            alerts_found = True
    if not alerts_found:
        add('  No urgent alerts. All positions are within normal range.')

    # Watchlist movers
    gainers = data.get('top_gainers', [])
    losers  = data.get('top_losers', [])

    if gainers or losers:
        add('')
        add('  WATCHLIST MOVERS TODAY')
        _sep()
    if gainers:
        add('  Top gainers:')
        for g in gainers:
            add(f"    {g['symbol']:<12}  ₹{g['close']:,.2f}  ({_sign(g['day_chg'])}{g['day_chg']:.2f}%)")
    if losers:
        add('  Top losers:')
        for g in losers:
            add(f"    {g['symbol']:<12}  ₹{g['close']:,.2f}  ({g['day_chg']:+.2f}%)")

    # All-time stats compact line
    stats = data.get('all_time', {})
    if stats and stats.get('total_trades', 0) > 0:
        add('')
        _sep()
        wr  = stats.get('win_rate', 0)
        pnl = stats.get('total_pnl', 0)
        pf  = stats.get('profit_factor', 0)
        pf_str = f"{pf:.2f}" if pf != float('inf') else '∞'
        r   = stats.get('avg_r')
        r_str = f"  Expectancy: {_sign(r)}{r:.2f}R" if r is not None else ''
        add(f"  All-time: {stats['total_trades']} trades  |  Win rate {wr:.0f}%  |  "
            f"Total P&L {_sign(pnl)}₹{abs(pnl):,.0f}  |  PF {pf_str}{r_str}")

    add('')
    return '\n'.join(lines)


# ─────────────────────────────────────────────────────────────
# HTML FORMATTER
# ─────────────────────────────────────────────────────────────

def format_eod_html(data: dict) -> str:
    """Card-based HTML layout for the end-of-day report."""
    import html as _h

    date_str = data.get('date', datetime.now().strftime('%Y-%m-%d'))
    now_label = datetime.now().strftime('%A, %d %b %Y  %I:%M %p')

    nifty  = data.get('nifty') or {}
    n_close = nifty.get('close')
    n_chg   = nifty.get('day_chg') or 0
    vix     = data.get('vix')

    n_s     = f"&#8377;{n_close:,.2f}" if n_close else '—'
    n_chg_s = f"{n_chg:+.2f}%" if n_close else '—'
    n_col   = '#27ae60' if n_chg >= 0 else '#e74c3c'
    vix_s   = f"{vix:.2f}" if vix else '—'

    total_mtm  = data.get('total_mtm', 0)
    mtm_color  = '#27ae60' if total_mtm >= 0 else '#e74c3c'
    mtm_sign   = '+' if total_mtm >= 0 else ''
    mtm_s      = f"{mtm_sign}&#8377;{abs(total_mtm):,.0f}"

    # Open positions table
    pos_rows = ''
    for p in data.get('positions', []):
        pnl_col = '#27ae60' if p['mtm_pnl'] >= 0 else '#e74c3c'
        pnl_s   = f"{'+'if p['mtm_pnl']>=0 else ''}&#8377;{abs(p['mtm_pnl']):,.0f}"
        mtmp_s  = f"{p['mtm_pct']:+.1f}%"
        stop_s  = f"{p['pct_to_stop']:.1f}%" if p['pct_to_stop'] is not None else '—'
        t1_s    = f"{p['pct_to_t1']:.1f}%" if p['pct_to_t1'] is not None else '—'
        row_bg  = '#fff8e1' if (p['near_stop'] or p['near_target']) else ('#f9f9f9' if p == data.get('positions', [])[0] else '#ffffff')

        alerts = []
        if p['near_stop']:   alerts.append('<span style="color:#e74c3c;font-weight:bold">NEAR STOP</span>')
        if p['near_target']: alerts.append('<span style="color:#2980b9;font-weight:bold">NEAR T1</span>')
        alert_cell = ' '.join(alerts) if alerts else ''

        pos_rows += (
            f'<tr style="background:{row_bg}">'
            f'<td style="padding:8px 10px;font-weight:bold">{_h.escape(p["symbol"])}</td>'
            f'<td style="padding:8px 10px;text-align:center">&#8377;{p["entry"]:.2f}</td>'
            f'<td style="padding:8px 10px;text-align:center">&#8377;{p["close"]:.2f}</td>'
            f'<td style="padding:8px 10px;text-align:center;color:{pnl_col};font-weight:bold">{pnl_s}</td>'
            f'<td style="padding:8px 10px;text-align:center;color:{pnl_col}">{mtmp_s}</td>'
            f'<td style="padding:8px 10px;text-align:center">{stop_s}</td>'
            f'<td style="padding:8px 10px;text-align:center">{t1_s}</td>'
            f'<td style="padding:8px 10px">{alert_cell}</td>'
            f'</tr>'
        )

    if pos_rows:
        positions_html = f"""
        <table style="width:100%;border-collapse:collapse;font-size:13px">
          <thead>
            <tr style="background:#2c3e50;color:white">
              <th style="padding:9px 10px;text-align:left">Symbol</th>
              <th style="padding:9px 10px">Entry</th>
              <th style="padding:9px 10px">Close</th>
              <th style="padding:9px 10px">MTM P&amp;L</th>
              <th style="padding:9px 10px">MTM %</th>
              <th style="padding:9px 10px">To Stop</th>
              <th style="padding:9px 10px">To T1</th>
              <th style="padding:9px 10px;text-align:left">Alerts</th>
            </tr>
          </thead>
          <tbody>{pos_rows}</tbody>
          <tfoot>
            <tr style="background:#f0f0f0;font-weight:bold">
              <td colspan="3" style="padding:8px 10px">Total MTM</td>
              <td style="padding:8px 10px;text-align:center;color:{mtm_color}">{mtm_s}</td>
              <td colspan="4"></td>
            </tr>
          </tfoot>
        </table>"""
    else:
        positions_html = '<p style="color:#7f8c8d;font-style:italic">No open positions.</p>'

    # Tomorrow's action plan
    plan_items = ''
    for p in data.get('positions', []):
        if p['near_stop']:
            plan_items += (f'<div style="padding:8px 12px;margin-bottom:6px;background:#f8d7da;'
                           f'border-left:3px solid #e74c3c;border-radius:4px;font-size:13px">'
                           f'&#128683; <strong>{_h.escape(p["symbol"])}</strong> — '
                           f'within {p["pct_to_stop"]:.1f}% of stop &#8377;{p["stop"]:.2f}. '
                           f'Review if it gaps down at open.</div>')
        if p['near_target']:
            plan_items += (f'<div style="padding:8px 12px;margin-bottom:6px;background:#cce5ff;'
                           f'border-left:3px solid #2980b9;border-radius:4px;font-size:13px">'
                           f'&#127919; <strong>{_h.escape(p["symbol"])}</strong> — '
                           f'within {p["pct_to_t1"]:.1f}% of T1 &#8377;{p["target_1"]:.2f}. '
                           f'Consider partial exit (40%) at T1.</div>')
    if not plan_items:
        plan_items = '<p style="color:#27ae60;font-size:13px">&#10003; All positions within normal range. No urgent actions needed.</p>'

    # Watchlist movers
    gainers = data.get('top_gainers', [])
    losers  = data.get('top_losers', [])
    mover_rows = ''
    for g in gainers:
        mover_rows += (f'<tr><td style="padding:6px 10px;font-weight:bold">{_h.escape(g["symbol"])}</td>'
                       f'<td style="padding:6px 10px;text-align:center">&#8377;{g["close"]:,.2f}</td>'
                       f'<td style="padding:6px 10px;text-align:center;color:#27ae60;font-weight:bold">{g["day_chg"]:+.2f}%</td>'
                       f'<td style="padding:6px 10px;color:#27ae60">&#9650; Gainer</td></tr>')
    for g in losers:
        mover_rows += (f'<tr style="background:#fafafa"><td style="padding:6px 10px;font-weight:bold">{_h.escape(g["symbol"])}</td>'
                       f'<td style="padding:6px 10px;text-align:center">&#8377;{g["close"]:,.2f}</td>'
                       f'<td style="padding:6px 10px;text-align:center;color:#e74c3c;font-weight:bold">{g["day_chg"]:+.2f}%</td>'
                       f'<td style="padding:6px 10px;color:#e74c3c">&#9660; Loser</td></tr>')

    movers_section = ''
    if mover_rows:
        movers_section = f"""
        <div style="background:white;padding:20px;margin-top:2px">
          <h3 style="margin:0 0 12px;color:#2c3e50">&#128202; Watchlist Movers Today</h3>
          <table style="width:100%;border-collapse:collapse;font-size:13px">
            <thead>
              <tr style="background:#2c3e50;color:white">
                <th style="padding:8px 10px;text-align:left">Symbol</th>
                <th style="padding:8px 10px">Close</th>
                <th style="padding:8px 10px">Day %</th>
                <th style="padding:8px 10px;text-align:left">Direction</th>
              </tr>
            </thead>
            <tbody>{mover_rows}</tbody>
          </table>
        </div>"""

    # All-time compact
    stats    = data.get('all_time', {})
    stats_html = ''
    if stats and stats.get('total_trades', 0) > 0:
        wr  = stats.get('win_rate', 0)
        pnl = stats.get('total_pnl', 0)
        pf  = stats.get('profit_factor', 0)
        pf_s = f"{pf:.2f}" if pf != float('inf') else '&#8734;'
        r    = stats.get('avg_r')
        r_s  = f"{r:+.2f}R" if r is not None else '—'
        pnl_col = '#27ae60' if pnl >= 0 else '#e74c3c'
        pnl_s  = f"{'+'if pnl>=0 else ''}&#8377;{abs(pnl):,.0f}"
        stats_html = f"""
        <div style="background:white;padding:16px 20px;margin-top:2px">
          <div style="font-size:11px;text-transform:uppercase;color:#7f8c8d;letter-spacing:0.8px;margin-bottom:8px">All-Time Journal Summary</div>
          <table style="width:100%;border-spacing:0">
            <tr>
              <td style="text-align:center;padding:0 12px">
                <div style="font-size:20px;font-weight:bold;color:#2c3e50">{stats['total_trades']}</div>
                <div style="font-size:11px;color:#7f8c8d">Closed Trades</div>
              </td>
              <td style="text-align:center;padding:0 12px">
                <div style="font-size:20px;font-weight:bold;color:#2c3e50">{wr:.0f}%</div>
                <div style="font-size:11px;color:#7f8c8d">Win Rate</div>
              </td>
              <td style="text-align:center;padding:0 12px">
                <div style="font-size:20px;font-weight:bold;color:{pnl_col}">{pnl_s}</div>
                <div style="font-size:11px;color:#7f8c8d">Total P&amp;L</div>
              </td>
              <td style="text-align:center;padding:0 12px">
                <div style="font-size:20px;font-weight:bold;color:#2c3e50">{pf_s}</div>
                <div style="font-size:11px;color:#7f8c8d">Profit Factor</div>
              </td>
              <td style="text-align:center;padding:0 12px">
                <div style="font-size:20px;font-weight:bold;color:#2c3e50">{r_s}</div>
                <div style="font-size:11px;color:#7f8c8d">Expectancy</div>
              </td>
            </tr>
          </table>
        </div>"""

    return f"""<html><body style="font-family:Arial,sans-serif;max-width:900px;margin:auto;padding:20px;background:#f5f6fa">

    <div style="background:#2c3e50;color:white;padding:20px;border-radius:8px 8px 0 0">
      <h2 style="margin:0">&#128200; End-of-Day Review</h2>
      <p style="margin:5px 0;opacity:0.8">Swing Screener &nbsp;|&nbsp; {_h.escape(now_label)}</p>
    </div>

    <div style="background:white;padding:20px;margin-top:2px">
      <h3 style="margin:0 0 14px;color:#2c3e50">&#127759; Market Close</h3>
      <table style="width:100%;border-spacing:8px">
        <tr>
          <td style="border:1px solid #dee2e6;border-radius:6px;padding:14px;text-align:center;width:40%">
            <div style="font-size:10px;text-transform:uppercase;color:#7f8c8d;letter-spacing:0.8px;margin-bottom:6px">Nifty 50 Close</div>
            <div style="font-size:28px;font-weight:bold;color:#2c3e50">{n_s}</div>
            <div style="font-size:14px;color:{n_col};font-weight:bold">{n_chg_s}</div>
          </td>
          <td style="border:1px solid #dee2e6;border-radius:6px;padding:14px;text-align:center;width:30%">
            <div style="font-size:10px;text-transform:uppercase;color:#7f8c8d;letter-spacing:0.8px;margin-bottom:6px">India VIX</div>
            <div style="font-size:28px;font-weight:bold;color:#2c3e50">{vix_s}</div>
            <div style="font-size:12px;color:#7f8c8d">Market volatility index</div>
          </td>
          <td style="border:1px solid #dee2e6;border-radius:6px;padding:14px;text-align:center;width:30%;border-color:{mtm_color}">
            <div style="font-size:10px;text-transform:uppercase;color:#7f8c8d;letter-spacing:0.8px;margin-bottom:6px">Portfolio MTM</div>
            <div style="font-size:28px;font-weight:bold;color:{mtm_color}">{mtm_s}</div>
            <div style="font-size:12px;color:#7f8c8d">Open positions combined</div>
          </td>
        </tr>
      </table>
    </div>

    <div style="background:white;padding:20px;margin-top:2px">
      <h3 style="margin:0 0 12px;color:#2c3e50">&#128203; Open Positions — MTM at Close</h3>
      {positions_html}
    </div>

    <div style="background:white;padding:20px;margin-top:2px">
      <h3 style="margin:0 0 12px;color:#2c3e50">&#128197; Tomorrow's Action Plan</h3>
      {plan_items}
    </div>

    {movers_section}
    {stats_html}

    <div style="background:#fff3cd;padding:15px;margin-top:2px;border-radius:0 0 8px 8px;font-size:13px;color:#856404">
      &#9888; Never average down on a loser. Respect your stop-loss.<br>
      &#9888; If a position hits stop overnight, exit at market open without hesitation.
    </div>

    </body></html>"""


# ─────────────────────────────────────────────────────────────
# ENTRY POINT
# ─────────────────────────────────────────────────────────────

def print_eod_report() -> None:
    print(format_eod_report(get_eod_data()))


if __name__ == '__main__':
    print_eod_report()
