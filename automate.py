"""
automate.py — Scheduled Report Delivery

Orchestrator for all 4 scheduled reports. Calls the appropriate module,
wraps output in HTML, and delivers via email and Telegram.

Usage
-----
    python3 automate.py morning   # 8:45 AM  Mon-Fri
    python3 automate.py entry     # 9:50 AM  Mon-Fri
    python3 automate.py eod       # 3:40 PM  Mon-Fri
    python3 automate.py weekly    # 9:00 AM  Saturday

This module contains NO business logic. Each report's data and formatting
lives in its own module (morning_brief, entry_report, eod_report, weekly_review).
See ADR-011.
"""

import os
import sys
import html as _html_mod
import logging
import logging.handlers
from datetime import datetime
from io import StringIO

from notify import send_email, send_telegram, send_telegram_long
import morning_brief

# ── Rotating log handler (caps ~/swing_screener_cron.log at 5 MB × 3 backups) ──
_LOG_PATH = os.path.expanduser('~/swing_screener_cron.log')
_rot_handler = logging.handlers.RotatingFileHandler(
    _LOG_PATH, maxBytes=5_000_000, backupCount=3
)
_rot_handler.setFormatter(logging.Formatter('%(message)s'))
_logger = logging.getLogger('automate')
_logger.addHandler(_rot_handler)
_logger.setLevel(logging.INFO)
import weekly_review
import entry_report
import eod_report
import health_report
import ipo


# ─────────────────────────────────────────────────────────────
# UTILITIES
# ─────────────────────────────────────────────────────────────

def _to_html(text: str) -> str:
    """Wrap plain-text console output in a dark-background <pre> block."""
    safe = _html_mod.escape(text)
    return (
        '<html><body style="background:#0d1117;margin:0;padding:0">'
        '<pre style="font-family:\'Courier New\',Courier,monospace;'
        'font-size:13px;line-height:1.45;color:#e6edf3;'
        'padding:20px 24px;margin:0;white-space:pre-wrap">'
        f'{safe}'
        '</pre></body></html>'
    )


def _capture_stdout(fn) -> str:
    """Call fn(), capture everything it prints, return as a string."""
    buf = StringIO()
    old = sys.stdout
    sys.stdout = buf
    try:
        fn()
    finally:
        sys.stdout = old
    return buf.getvalue()


def _now_label() -> str:
    return datetime.now().strftime('%a %d %b %Y')


# ─────────────────────────────────────────────────────────────
# REPORT RUNNERS
# ─────────────────────────────────────────────────────────────

def run_morning() -> None:
    """Deliver the 8:45 AM morning brief."""
    label   = _now_label()
    subject = f'Morning Brief — {label}'

    # Sync any newly listed IPOs into the watchlist before building the brief
    try:
        added = ipo.sync_ipo_watchlist()
        if added:
            print(f'[ipo-sync] Added to watchlist: {", ".join(added)}')
    except Exception as e:
        print(f'[ipo-sync] skipped: {e}')

    html_body = morning_brief.format_morning_html()

    ok_email = send_email(subject, html_body)
    # Mirror the full brief to Telegram (same data as the email), chunked to fit
    # Telegram's 4096-char cap. Runs after the email so a Telegram hiccup can
    # never block email delivery.
    try:
        brief_text = _capture_stdout(morning_brief.run_full_brief)
        ok_tg = send_telegram_long('\U0001F4C8 Morning Brief \u2014 ' + label + '\n\n' + brief_text)
    except Exception as e:
        print(f'[morning] Telegram brief failed: {e}')
        ok_tg = 'failed'

    _log('morning', ok_email, ok_tg)


def run_entry() -> None:
    """Deliver the 9:50 AM entry confirmation report."""
    label   = _now_label()
    data    = entry_report.get_entry_confirmation()
    signal  = data.get('overall_signal', '—')
    subject = f'Entry Report — {label} — {signal}'
    html_body = entry_report.format_entry_html(data)

    groups   = data.get('groups', {})
    stats    = data.get('stats', {})
    ready    = groups.get('entry_ready', [])
    wait     = groups.get('wait', [])

    tg_parts = [f'<b>Entry Confirmation — {label}</b>']
    for o in ready:
        tg_parts.append(f"&#x1F7E2; <b>{o['symbol']}</b> — ENTRY READY ({o['score']}/100)")
    for o in wait[:3]:
        tg_parts.append(f"&#x1F7E1; <b>{o['symbol']}</b> — WAIT ({o['score']}/100)")

    n_ready = stats.get('entry_ready', len(ready))
    n_wait  = stats.get('wait', len(wait))
    n_scan  = stats.get('universe_scanned', '?')
    tg_parts.append(f'\nScanned {n_scan} | Ready: {n_ready} | Wait: {n_wait}')
    tg_parts.append(f'Verdict: <b>{signal}</b>')

    ok_email = send_email(subject, html_body)
    ok_tg    = send_telegram('\n'.join(tg_parts))

    _log('entry', ok_email, ok_tg)


def run_eod() -> None:
    """Deliver the 3:40 PM end-of-day review."""
    label   = _now_label()
    data    = eod_report.get_eod_data()

    nifty    = data.get('nifty') or {}
    n_close  = nifty.get('close')
    n_chg    = nifty.get('day_chg')
    total    = data.get('total_mtm', 0)
    alerts   = [p for p in data.get('positions', []) if p['near_stop'] or p['near_target']]

    n_str    = f"Nifty {n_close:,.0f} ({n_chg:+.2f}%)" if n_close else 'Nifty — data N/A'
    mtm_sign = '+' if total >= 0 else ''
    mtm_str  = f"MTM {mtm_sign}₹{abs(total):,.0f}"
    alt_str  = '  |  '.join(f"⚠ {a['symbol']} {'near stop' if a['near_stop'] else 'near T1'}" for a in alerts)
    tg_msg   = f'<b>EOD Review — {label}</b>\n{n_str}  |  {mtm_str}' + (f'\n{alt_str}' if alt_str else '')

    subject   = f'EOD Review — {label}'
    html_body = eod_report.format_eod_html(data)

    ok_email = send_email(subject, html_body)
    ok_tg    = send_telegram(tg_msg)

    _log('eod', ok_email, ok_tg)


def run_screener() -> None:
    """Deliver the 9:00 AM NSE screener email (runs notify.py main())."""
    import notify as _notify
    _notify.main()


def run_weekly() -> None:
    """Deliver the Saturday weekly review."""
    label   = _now_label()
    subject = f'Weekly Review — {label}'

    html_body = weekly_review.format_weekly_html()

    ok_email = send_email(subject, html_body)
    # Mirror the full weekly review to Telegram (same data as the email).
    try:
        review_text = _capture_stdout(weekly_review.print_weekly_review)
        ok_tg = send_telegram_long('\U0001F5D3 Weekly Review \u2014 ' + label + '\n\n' + review_text)
    except Exception as e:
        print(f'[weekly] Telegram review failed: {e}')
        ok_tg = 'failed'

    _log('weekly', ok_email, ok_tg)


def run_universe() -> None:
    """Rebuild the NSE stock universe cache (runs ~15 min, scheduled Saturday 7 AM)."""
    import time
    from universe import build_universe
    ts = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    print(f'[{ts}] universe  Starting universe rebuild...')
    t0 = time.monotonic()
    try:
        symbols = build_universe()
        elapsed = round(time.monotonic() - t0)
        ts2 = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        print(f'[{ts2}] universe  Done — {len(symbols)} stocks in {elapsed}s')

        _univ_msg = f'[{ts2}] universe  {len(symbols)} stocks  {elapsed}s'
        try:
            _logger.info(_univ_msg)
        except Exception:
            pass
    except Exception as e:
        print(f'[universe] FAILED: {e}')


def run_radar() -> None:
    """Rebuild the Multibagger Radar cache (research only; ~2-4 min).

    Nothing else refreshes the radar's disk cache headlessly — the Streamlit tab
    only rebuilds it on open and the React terminal merely re-reads it — so
    without this scheduled job the dashboard silently goes stale (the "I see no
    change" symptom). Scheduled post-close on trading days and once at weekend.
    """
    import time
    ts = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    print(f'[{ts}] radar     Starting radar cache rebuild...')
    t0 = time.monotonic()
    try:
        from radar_cache import rebuild_radar_cache

        def _log_progress(msg):
            stamp = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            try:
                _logger.info(f'[{stamp}] {msg}')
            except Exception:
                pass

        rows = rebuild_radar_cache(progress=_log_progress)
        elapsed = round(time.monotonic() - t0)
        ts2 = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        print(f'[{ts2}] radar     Done — {len(rows)} candidates in {elapsed}s')
        try:
            _logger.info(f'[{ts2}] radar     {len(rows)} candidates  {elapsed}s')
        except Exception:
            pass

        # Push the same shortlist/watchlist the dashboard shows to Telegram, so
        # the radar is never silently stale on mobile ("I see no change").
        try:
            from tab_multibagger_radar import format_radar_telegram
            ok_tg = send_telegram_long(format_radar_telegram(rows), parse_mode='HTML')
        except Exception as _tg_err:
            print(f'[radar] Telegram digest failed: {_tg_err}')
            ok_tg = 'failed'
        _log('radar', None, ok_tg)
    except Exception as e:
        print(f'[radar] FAILED: {e}')


def run_angel_auth() -> None:
    """Proactively verify/refresh the Angel One session before market scans.

    Angel's TOTP auto-login is headless, but the token was only ever re-minted
    *reactively* — after a call had already failed with AG8001 — so the first
    scans of the day (radar, paper) ran on an expired token and degraded to
    PARTIAL. A pre-open health probe self-heals a stale token via fresh TOTP so
    scans start on live Angel data. No-ops cleanly when Angel isn't configured;
    data_health() never raises.
    """
    ts = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    try:
        import market_data as md
        info = md.data_health(probe=True)
        status = info.get('angel', '?')
        source = info.get('price_source', '?')
        msg = f'[{ts}] angel     token {status}  price_source={source}'
    except Exception as e:
        msg = f'[{ts}] angel     refresh FAILED: {e}'
    print(msg)
    try:
        _logger.info(msg)
    except Exception:
        pass


# 2026-10-28: swing strategy DISCARDED (PF 0.69, -Rs16k paper). Monitor/EOD still run.
SWING_ENTRIES_ENABLED = False


def run_paper_scan() -> None:
    """Paper trading signal scan — Mon-Fri 10:00 AM."""
    # Open positions are still managed by run_paper_monitor / run_paper_eod even
    # while SWING_ENTRIES_ENABLED is False.
    from datetime import date as _date
    snap_date = None
    # Get the most recent snapshot date from the DB or cache
    try:
        from snapshot import get_all_latest
        snaps = get_all_latest()
        if snaps:
            snap_date = snaps[0].get('scan_date') or snaps[0].get('snapshot_date')
    except Exception:
        pass
    if snap_date and str(snap_date) != str(_date.today()):
        print(f"[paper_scan] WARNING: snapshot is from {snap_date}, not today. Skipping scan.")
        return
    if not SWING_ENTRIES_ENABLED:
        print("[paper_scan] swing entries disabled (strategy discarded 2026-10-28) -- skipping")
        return
    import paper_scheduler
    label = _now_label()
    results = paper_scheduler.run_signal_scan()
    buys = [r for r in results if r.get("action") == "BUY"]
    skips = [r for r in results if r.get("action") == "SKIP"]
    _log('paper_scan', True, 'disabled')
    print(f"[PAPER SCAN] {label}: {len(buys)} BUY, {len(skips)} SKIP")


def run_paper_monitor() -> None:
    """Paper trading position monitor — every 5 min during market hours."""
    import paper_scheduler
    if not paper_scheduler._market_open():
        return
    results = paper_scheduler.run_position_monitor()
    exits   = [r for r in results if "EXIT" in r.get("action", "")]
    if exits:
        _log('paper_mon', True, 'disabled')


def run_paper_eod() -> None:
    """Paper trading EOD snapshot — Mon-Fri 3:30 PM."""
    import paper_scheduler
    data  = paper_scheduler.run_eod(send_notification=False)
    snap  = data.get("snapshot", {})
    label = _now_label()
    daily_pnl = snap.get("daily_pnl", 0)
    total_pnl = snap.get("total_pnl", 0)
    sign  = "+" if daily_pnl >= 0 else ""
    print(f"[PAPER EOD] {label}: Daily P&L {sign}₹{daily_pnl:,.0f} | Total ₹{total_pnl:+,.0f}")

    # If TEST MODE is active, print a QA report to the log
    try:
        from paper_risk import is_test_mode
        if is_test_mode():
            from paper_qa_report import generate_qa_report, print_qa_report
            report = generate_qa_report()
            print_qa_report(report)
    except Exception as _qa_err:
        print(f"[PAPER EOD] QA report error: {_qa_err}")

    _log('paper_eod', True, 'disabled')


def run_mf_refresh() -> None:
    """Refresh MF NAV data and send a brief summary email (daily 9:30 PM)."""
    from mf_tracker import get_mf_portfolio
    label   = _now_label()
    subject = f'MF Portfolio NAV — {label}'

    data     = get_mf_portfolio()
    funds    = data.get('funds') or []
    t_invest = data.get('total_invested', 0)
    t_curr   = data.get('total_current', 0)
    t_pnl    = data.get('total_pnl', 0)
    t_pct    = data.get('total_pnl_pct', 0)

    lines = [f'MF Portfolio NAV Update — {label}', '=' * 44, '']
    for f in funds:
        nav_str  = f"NAV ₹{f['latest_nav']:.2f} ({f['nav_date']})" if f.get('latest_nav') else 'NAV —'
        pnl_str  = f"{'+' if (f.get('pnl') or 0) >= 0 else ''}₹{f.get('pnl',0):,.0f} ({f.get('pnl_pct',0):+.1f}%)"
        lines.append(f"  {f.get('name','—')[:35]:<35}  {nav_str}  {pnl_str}")

    lines += [
        '',
        f"  Total Invested : ₹{t_invest:,.0f}",
        f"  Current Value  : ₹{t_curr:,.0f}",
        f"  Total P&L      : {'+' if t_pnl >= 0 else ''}₹{t_pnl:,.0f} ({t_pct:+.1f}%)",
    ]

    text_body = '\n'.join(lines)
    html_body = _to_html(text_body)
    ok_email  = send_email(subject, html_body)
    ok_tg     = send_telegram_long(text_body)
    _log('mf_nav', ok_email, ok_tg)


def run_health() -> None:
    """Deliver the Sunday system health report."""
    label   = _now_label()
    subject = f'System Health — {label}'

    data      = health_report.get_health_data()
    text      = health_report.format_health_report(data)
    html_body = _to_html(text)

    sig      = data.get('signal', '—')
    sig_icon = {'HEALTHY': '✔', 'DEGRADED': '⚠', 'WARNING': '✖'}.get(sig, '?')
    bs       = (data.get('universe') or {}).get('build_summary') or {}
    stocks   = bs.get('qualified', '—')
    sr       = bs.get('success_rate', '—')
    tg_msg   = f'<b>System Health — {label}</b>\n{sig_icon} {sig}  |  {stocks} stocks  |  {sr}% download success'

    ok_email = send_email(subject, html_body)
    ok_tg    = send_telegram(tg_msg)

    _log('health', ok_email, ok_tg)


# ─────────────────────────────────────────────────────────────
# INTERNAL
# ─────────────────────────────────────────────────────────────

def _log(report_type: str, ok_email, ok_tg) -> None:
    ts  = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    em  = 'N/A' if ok_email is None else ('OK' if ok_email else 'FAIL')
    _tg_map = {'sent': 'OK', 'disabled': 'DISABLED', 'failed': 'FAIL'}
    tg  = _tg_map.get(ok_tg, 'OK' if ok_tg else 'FAIL') if isinstance(ok_tg, str) else ('OK' if ok_tg else 'FAIL')
    msg = f'[{ts}] {report_type:<8}  email={em}  telegram={tg}'
    print(msg)
    try:
        _logger.info(msg)
    except Exception:
        pass


# ─────────────────────────────────────────────────────────────
# CLI
# ─────────────────────────────────────────────────────────────

def run_news() -> None:
    """Sweep the market for news and resolve headlines to NSE symbols.

    This is what lets news *surface* a stock. Every other news path in the
    project can only confirm a symbol you already named, so a catalyst in a
    company you weren't watching was previously invisible.

    Scheduled before the morning brief so the brief has fresh news to read.
    """
    ts = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    print(f'[{ts}] news      Starting news sweep...')
    try:
        from news_feed import sweep
        out = sweep()
        if out.get('error'):
            # A silent zero looks exactly like a quiet news day, which is how a
            # dead feed goes unnoticed for weeks.
            print(f'[{ts}] news      FAILED: {out["error"]}')
            return
        print(f'[{ts}] news      fetched={out["fetched"]} stored={out["stored"]} '
              f'resolved={out["resolved"]} stale_dropped={out["stale_dropped"]}')
    except Exception as exc:
        print(f'[{ts}] news      FAILED: {type(exc).__name__}: {exc}')


# ─────────────────────────────────────────────────────────────

_COMMANDS = {
    'screener':      run_screener,
    'morning':       run_morning,
    'entry':         run_entry,
    'eod':           run_eod,
    'weekly':        run_weekly,
    'health':        run_health,
    'universe':      run_universe,
    'radar':         run_radar,
    'angel_auth':    run_angel_auth,
    'mf_nav':        run_mf_refresh,
    'paper_scan':    run_paper_scan,
    'paper_monitor': run_paper_monitor,
    'paper_eod':     run_paper_eod,
    'news':          run_news,
}

if __name__ == '__main__':
    if len(sys.argv) < 2 or sys.argv[1] not in _COMMANDS:
        print('Usage: python3 automate.py {morning|entry|eod|weekly}')
        sys.exit(1)

    _COMMANDS[sys.argv[1]]()
