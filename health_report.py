#!/usr/bin/env python3
"""
health_report.py — Weekly system health check for NSE Swing Screener

Reads universe cache stats and the delivery log, then produces a health
summary. Intended to run Sunday mornings after the weekly review.

Usage:
    python3 health_report.py          # print to console
    python3 automate.py health        # send via email + Telegram
"""

import os
import re
import datetime

_DIR     = os.path.dirname(os.path.abspath(__file__))
LOG_PATH = os.path.expanduser('~/swing_screener_cron.log')
LOG_DAYS = 7


# ── Universe stats ─────────────────────────────────────────────────────────────

def _universe_health():
    try:
        from universe import cache_stats
        return cache_stats() or {}
    except Exception:
        return {}


# ── Delivery log parsing ───────────────────────────────────────────────────────

_LOG_RE = re.compile(
    r'\[(\d{4}-\d{2}-\d{2}) \d{2}:\d{2}:\d{2}\]\s+(\w+)\s+email=(\w+)\s+telegram=(\w+)'
)

def _delivery_health():
    cutoff = datetime.date.today() - datetime.timedelta(days=LOG_DAYS)
    sent = email_ok = email_fail = tg_ok = tg_fail = tg_disabled = 0

    if not os.path.exists(LOG_PATH):
        return {'sent': 0, 'email_ok': 0, 'email_fail': 0,
                'tg_ok': 0, 'tg_fail': 0, 'tg_disabled': 0, 'log_found': False}

    with open(LOG_PATH) as f:
        for line in f:
            m = _LOG_RE.search(line)
            if not m:
                continue
            date_str, _rtype, email_status, tg_status = m.groups()
            try:
                log_date = datetime.date.fromisoformat(date_str)
            except ValueError:
                continue
            if log_date < cutoff:
                continue
            sent += 1
            if email_status == 'OK':
                email_ok += 1
            else:
                email_fail += 1
            if tg_status == 'OK':
                tg_ok += 1
            elif tg_status == 'DISABLED':
                tg_disabled += 1
            else:
                tg_fail += 1

    return {
        'sent':        sent,
        'email_ok':    email_ok,
        'email_fail':  email_fail,
        'tg_ok':       tg_ok,
        'tg_fail':     tg_fail,
        'tg_disabled': tg_disabled,
        'log_found':   True,
    }


# ── Overall signal ─────────────────────────────────────────────────────────────

def _overall_signal(universe, delivery):
    issues = []

    bs = universe.get('build_summary') or {}
    sr = bs.get('success_rate', 100.0)
    if sr < 95.0:
        issues.append(f'download success {sr}% is critically low (< 95%)')
    elif sr < 99.0:
        issues.append(f'download success {sr}% is below target (< 99%)')

    age = universe.get('age_days', 0)
    if age >= 7:
        issues.append(f'cache is {age} days old — refresh overdue')

    email_fail = delivery.get('email_fail', 0)
    if email_fail > 0:
        issues.append(f'{email_fail} email delivery failure(s) in the last {LOG_DAYS} days')

    tg_fail     = delivery.get('tg_fail', 0)
    tg_disabled = delivery.get('tg_disabled', 0)
    tg_ok       = delivery.get('tg_ok', 0)
    # Only surface Telegram failures if Telegram is not intentionally disabled
    tg_intentionally_off = tg_disabled > 0 and tg_ok == 0
    if tg_fail > 0 and not tg_intentionally_off:
        issues.append(f'{tg_fail} Telegram delivery failure(s) in the last {LOG_DAYS} days')

    if not issues:
        return 'HEALTHY', []

    hard = any('critically' in i or 'email' in i or 'overdue' in i for i in issues)
    return ('WARNING' if hard else 'DEGRADED'), issues


# ── Public API ─────────────────────────────────────────────────────────────────

def get_health_data():
    universe = _universe_health()
    delivery = _delivery_health()
    signal, issues = _overall_signal(universe, delivery)
    return {
        'generated_at': datetime.datetime.now().isoformat(timespec='seconds'),
        'universe':     universe,
        'delivery':     delivery,
        'signal':       signal,
        'issues':       issues,
    }


def format_health_report(data):
    now    = datetime.datetime.fromisoformat(data['generated_at'])
    u      = data['universe']
    d      = data['delivery']
    sig    = data['signal']
    issues = data['issues']

    bs      = u.get('build_summary') or {}
    prev_bs = u.get('previous_build_summary')

    built_at   = u.get('built_at', '—')
    age        = u.get('age_days', '—')
    stocks     = u.get('symbol_count', '—')
    bsecs      = u.get('build_seconds')

    candidates  = bs.get('candidates', '—')
    downloaded  = bs.get('downloaded', '—')
    qualified   = bs.get('qualified',  '—')
    excl_liq    = bs.get('excluded_liquidity',
                         (candidates - qualified)
                         if isinstance(candidates, int) and isinstance(qualified, int)
                         else '—')
    failed      = bs.get('failed', '—')
    sr          = bs.get('success_rate', '—')
    fail_syms   = bs.get('failure_symbols') or []

    sent        = d.get('sent', 0)
    email_ok    = d.get('email_ok', 0)
    email_fail  = d.get('email_fail', 0)
    tg_ok       = d.get('tg_ok', 0)
    tg_fail     = d.get('tg_fail', 0)
    tg_disabled = d.get('tg_disabled', 0)
    email_rate  = f'{email_ok / sent * 100:.1f}%' if sent else '—'
    tg_active   = sent - tg_disabled
    tg_rate     = f'{tg_ok / tg_active * 100:.1f}%' if tg_active else '—'

    next_refresh = '—'
    if isinstance(built_at, str) and len(built_at) >= 10:
        try:
            next_dt = (
                datetime.datetime.fromisoformat(built_at)
                + datetime.timedelta(days=7)
            )
            next_refresh = next_dt.strftime('%Y-%m-%d')
        except ValueError:
            pass

    sig_icon = {'HEALTHY': '✔', 'DEGRADED': '⚠', 'WARNING': '✖'}.get(sig, '?')

    lines = [
        '═' * 62,
        f'  SYSTEM HEALTH REPORT  —  {now.strftime("%a %d %b %Y")}',
        '═' * 62,
        '',
        '  UNIVERSE',
        '  ' + '─' * 40,
        f'  Stocks             : {stocks}',
        f'  Cache built        : {built_at[:10] if isinstance(built_at, str) else built_at}',
        f'  Age                : {age} day(s)',
        f'  Next refresh       : {next_refresh}',
        '',
        '  LAST BUILD',
        '  ' + '─' * 40,
        f'  Candidates         : {candidates}',
        f'  Downloaded         : {downloaded}',
        f'  Qualified          : {qualified}',
        f'  Excluded (illiquid): {excl_liq}',
        f'  Download failures  : {failed}  ({sr}% success)',
    ]
    if bsecs:
        lines.append(f'  Build time         : {bsecs}s')
    if fail_syms:
        lines.append(f'  Failed tickers     : {", ".join(fail_syms)}')

    # Previous build comparison
    if prev_bs:
        prev_q   = prev_bs.get('qualified', '—')
        prev_f   = prev_bs.get('failed', '—')
        prev_sr  = prev_bs.get('success_rate', '—')

        def _delta(cur, prev, invert=False):
            if not isinstance(cur, (int, float)) or not isinstance(prev, (int, float)):
                return ''
            diff = cur - prev
            if diff == 0:
                return '  (no change)'
            sign = '+' if diff > 0 else ''
            flag = ' ⚠' if (diff > 0 and invert) or (diff < 0 and not invert) else ''
            return f'  ({sign}{diff}{flag})'

        def _delta_pct(cur, prev):
            if not isinstance(cur, float) or not isinstance(prev, float):
                return ''
            diff = round(cur - prev, 2)
            if diff == 0:
                return '  (no change)'
            sign = '+' if diff > 0 else ''
            return f'  ({sign}{diff}%)'

        q_delta  = _delta(qualified, prev_q, invert=False)
        f_delta  = _delta(failed, prev_f, invert=True)
        sr_delta = _delta_pct(sr if isinstance(sr, float) else 0.0,
                              prev_sr if isinstance(prev_sr, float) else 0.0)

        lines += [
            '',
            '  vs PREVIOUS BUILD',
            '  ' + '─' * 40,
            f'  Qualified          : {prev_q} → {qualified}{q_delta}',
            f'  Download failures  : {prev_f} → {failed}{f_delta}',
            f'  Success rate       : {prev_sr}% → {sr}%{sr_delta}',
        ]

    if tg_active == 0 and tg_disabled > 0:
        tg_line = 'Disabled by configuration'
    elif tg_disabled > 0:
        tg_line = f'{tg_ok}  (fail: {tg_fail}, disabled: {tg_disabled})  {tg_rate}'
    else:
        tg_line = f'{tg_ok}  (fail: {tg_fail})  {tg_rate}'

    lines += [
        '',
        f'  EMAIL & TELEGRAM  (last {LOG_DAYS} days)',
        '  ' + '─' * 40,
        f'  Reports sent       : {sent}',
        f'  Email delivered    : {email_ok}  (fail: {email_fail})  {email_rate}',
        f'  Telegram           : {tg_line}',
        '',
        '  RECOMMENDATION',
        '  ' + '─' * 40,
        f'  {sig_icon}  {sig}',
    ]
    for issue in issues:
        lines.append(f'     — {issue}')

    lines.append('═' * 62)
    return '\n'.join(lines)


def print_health_report():
    print(format_health_report(get_health_data()))


if __name__ == '__main__':
    print_health_report()
