#!/usr/bin/env python3
"""pead_screener.py — earnings drift + momentum screener for NSE swings."""

import concurrent.futures
import time
from datetime import datetime

import yfinance as yf

from opportunity_finder import get_top_opportunities_from_snapshot, score_single
from screener_in import fetch_company

_CACHE_TTL = 1800
_cache = {'data': None, 'ts': 0, 'key': None}


def _safe_float(value, default=None):
    try:
        if value is None:
            return default
        return float(value)
    except Exception:
        return default


def _growth_pct(current, previous):
    current = _safe_float(current)
    previous = _safe_float(previous)
    if current is None or previous is None:
        return None
    if abs(previous) < 1e-9:
        if current > 0:
            return 100.0
        if current < 0:
            return -100.0
        return 0.0
    return ((current - previous) / abs(previous)) * 100.0


def _profit_growths(quarterly):
    quarterly = quarterly or []
    latest = quarterly[0] if len(quarterly) > 0 else {}
    prev = quarterly[1] if len(quarterly) > 1 else {}
    prev2 = quarterly[2] if len(quarterly) > 2 else {}
    yoy = quarterly[3] if len(quarterly) > 3 else {}
    return {
        'profit_qoq_pct': _growth_pct(latest.get('profit'), prev.get('profit')),
        'profit_prev_qoq_pct': _growth_pct(prev.get('profit'), prev2.get('profit')),
        'profit_yoy_pct': _growth_pct(latest.get('profit'), yoy.get('profit')),
        'sales_qoq_pct': _growth_pct(latest.get('sales'), prev.get('sales')),
        'sales_yoy_pct': _growth_pct(latest.get('sales'), yoy.get('sales')),
        'opm_qoq_pct': _growth_pct(latest.get('opm_pct'), prev.get('opm_pct')),
        'opm_yoy_pct': _growth_pct(latest.get('opm_pct'), yoy.get('opm_pct')),
    }


def classify_pead(quarterly):
    """
    Returns one of:
    - 'Strong Growth'    : profit growing 3+ consecutive quarters, latest >20% YoY
    - 'Good'             : profit growing QoQ and YoY, stable
    - 'Accelerating'     : profit growth rate increasing (latest QoQ > prev QoQ)
    - 'QoQ Turnaround'   : latest quarter profit > 0, previous quarter profit <= 0
    - 'YoY Turnaround'   : latest YoY profit growth > 20% after flat/down period
    - 'Steady'           : consistent but slow growth
    - 'Mixed'            : some improvement, some decline
    - 'Deteriorating'    : profit declining QoQ or YoY
    - 'Loss Making'      : latest profit <= 0
    - 'Unknown'          : insufficient data
    """
    quarterly = quarterly or []
    if len(quarterly) < 2:
        return 'Unknown'

    profits = [_safe_float((row or {}).get('profit')) for row in quarterly[:4]]
    latest = profits[0]
    prev = profits[1] if len(profits) > 1 else None
    prev2 = profits[2] if len(profits) > 2 else None
    latest_yoy = _growth_pct(profits[0], profits[3]) if len(profits) > 3 else None
    latest_qoq = _growth_pct(profits[0], profits[1]) if len(profits) > 1 else None
    prev_qoq = _growth_pct(profits[1], profits[2]) if len(profits) > 2 else None

    if latest is None:
        return 'Unknown'
    if latest <= 0:
        return 'Loss Making'
    if prev is not None and prev <= 0 and latest > 0:
        return 'QoQ Turnaround'

    seq_growth = (
        len(profits) >= 4 and
        all(p is not None for p in profits[:4]) and
        profits[0] > profits[1] > profits[2] > profits[3]
    )
    if seq_growth and latest_yoy is not None and latest_yoy > 20:
        return 'Strong Growth'

    if latest_yoy is not None and latest_yoy > 20:
        down_before = False
        if prev is not None and prev2 is not None:
            down_before = prev <= prev2 or (_growth_pct(prev, prev2) or 0) <= 0
        if down_before:
            return 'YoY Turnaround'

    if latest_qoq is not None and prev_qoq is not None and latest_qoq > 0 and latest_qoq > prev_qoq:
        return 'Accelerating'

    if latest_qoq is not None and latest_yoy is not None:
        if latest_qoq > 0 and latest_yoy > 0:
            if latest_yoy >= 20:
                return 'Good'
            return 'Steady'
        if latest_qoq < 0 and latest_yoy < 0:
            return 'Deteriorating'
        return 'Mixed'

    if latest_qoq is not None:
        return 'Steady' if latest_qoq >= 0 else 'Deteriorating'
    if latest_yoy is not None:
        return 'Steady' if latest_yoy >= 0 else 'Deteriorating'
    return 'Unknown'


def _score_growth(growth, max_points):
    growth = _safe_float(growth)
    if growth is None:
        return 0
    if growth >= 30:
        return max_points
    if growth >= 20:
        return int(round(max_points * 0.85))
    if growth >= 10:
        return int(round(max_points * 0.65))
    if growth > 0:
        return int(round(max_points * 0.45))
    if growth > -10:
        return int(round(max_points * 0.20))
    return 0


def earnings_quality_score(data):
    """
    Composite score from screener_in data:
    - 30 pts: Profit growth (QoQ + YoY combined)
    - 20 pts: Sales growth consistency
    - 20 pts: ROCE (>20% = full, >15% = partial, <10% = 0)
    - 15 pts: OPM (operating margin) trend
    - 10 pts: FII/DII buying (fii_pct > 5% = good)
    - 5 pts:  Low debt proxy (P/B < 3 and ROCE > 15)
    Returns 0-100
    """
    quarterly = (data or {}).get('quarterly') or []
    growths = _profit_growths(quarterly)

    profit_points = _score_growth(growths.get('profit_qoq_pct'), 15) + _score_growth(growths.get('profit_yoy_pct'), 15)
    if len(quarterly) >= 4:
        profits = [_safe_float((row or {}).get('profit')) for row in quarterly[:4]]
        if all(p is not None for p in profits) and profits[0] > profits[1] > profits[2] > profits[3]:
            profit_points = min(30, profit_points + 3)

    sales_points = _score_growth(growths.get('sales_qoq_pct'), 8) + _score_growth(growths.get('sales_yoy_pct'), 8)
    sales_values = [_safe_float((row or {}).get('sales')) for row in quarterly[:4]]
    if len(sales_values) >= 4 and all(v is not None for v in sales_values[:4]) and sales_values[0] >= sales_values[1] >= sales_values[2]:
        sales_points = min(20, sales_points + 4)

    roce = _safe_float((data or {}).get('roce'))
    if roce is None or roce < 10:
        roce_points = 0
    elif roce > 20:
        roce_points = 20
    elif roce > 15:
        roce_points = 15
    else:
        roce_points = 8

    latest_opm = _safe_float(((quarterly[0] if quarterly else {}) or {}).get('opm_pct'))
    prev_opm = _safe_float(((quarterly[1] if len(quarterly) > 1 else {}) or {}).get('opm_pct'))
    yoy_opm = _safe_float(((quarterly[3] if len(quarterly) > 3 else {}) or {}).get('opm_pct'))
    opm_points = 0
    if latest_opm is not None:
        if latest_opm >= 20:
            opm_points += 8
        elif latest_opm >= 15:
            opm_points += 6
        elif latest_opm >= 10:
            opm_points += 4
        elif latest_opm > 0:
            opm_points += 2
    if latest_opm is not None and prev_opm is not None:
        if latest_opm > prev_opm:
            opm_points += 4
        elif latest_opm >= prev_opm - 1:
            opm_points += 2
    if latest_opm is not None and yoy_opm is not None:
        if latest_opm > yoy_opm:
            opm_points += 3
        elif latest_opm >= yoy_opm - 1:
            opm_points += 1
    opm_points = min(15, opm_points)

    fii_pct = _safe_float((data or {}).get('fii_pct'))
    dii_pct = _safe_float((data or {}).get('dii_pct'))
    inst_points = 0
    if fii_pct is not None:
        if fii_pct > 10:
            inst_points += 7
        elif fii_pct > 5:
            inst_points += 6
        elif fii_pct > 0:
            inst_points += 3
    if dii_pct is not None:
        if dii_pct > 10:
            inst_points += 4
        elif dii_pct > 5:
            inst_points += 3
        elif dii_pct > 0:
            inst_points += 2
    inst_points = min(10, inst_points)

    pb = _safe_float((data or {}).get('pb'))
    debt_proxy_points = 5 if pb is not None and pb < 3 and roce is not None and roce > 15 else 0

    total = profit_points + sales_points + roce_points + opm_points + inst_points + debt_proxy_points
    return int(max(0, min(100, round(total))))


def _fetch_live_technical(symbol):
    try:
        df = yf.download(
            '{0}.NS'.format(symbol),
            period='260d',
            interval='1d',
            auto_adjust=True,
            progress=False,
            threads=False,
        )
        if df is None or df.empty:
            return None
        result = score_single(df)
        if not result:
            return None
        score, ind, levels, setup_type = result
        return {
            'symbol': symbol,
            'score': score,
            'setup_type': setup_type,
            'entry_zone_low': levels.get('entry_low'),
            'entry_zone_high': levels.get('entry_high'),
            'stop': levels.get('stop'),
            'target_1': levels.get('target_1'),
            'rr_ratio': levels.get('rr_ratio'),
            'rsi': round(_safe_float(ind.get('rsi'), 0.0), 1),
            'adx': round(_safe_float(ind.get('adx'), 0.0), 1),
            'vol_ratio': round(_safe_float(ind.get('vol_ratio'), 0.0), 2),
            'ret_1m': round(_safe_float(ind.get('ret_1m'), 0.0), 2),
            'sector': None,
        }
    except Exception:
        return None


def _load_technical_map(symbols):
    snapshot_rows = get_top_opportunities_from_snapshot(n=200) or []
    tech_map = {}
    for row in snapshot_rows:
        symbol = (row.get('symbol') or '').upper()
        if symbol:
            tech_map[symbol] = row

    resolved = {}
    for symbol in symbols:
        upper = str(symbol).upper()
        row = tech_map.get(upper)
        if row is None:
            row = _fetch_live_technical(upper)
        if row is None:
            row = {
                'symbol': upper,
                'score': 0,
                'setup_type': 'Unavailable',
                'entry_zone_low': None,
                'entry_zone_high': None,
                'stop': None,
                'target_1': None,
                'rr_ratio': None,
                'rsi': None,
                'adx': None,
                'vol_ratio': None,
                'ret_1m': None,
                'sector': None,
            }
        resolved[upper] = row
    return resolved


def _fetch_fundamentals_batch(symbols, batch_size=3):
    results = {}
    symbols = list(symbols or [])
    for start in range(0, len(symbols), batch_size):
        batch = symbols[start:start + batch_size]
        with concurrent.futures.ThreadPoolExecutor(max_workers=len(batch)) as executor:
            future_map = {executor.submit(fetch_company, symbol): symbol for symbol in batch}
            for future in concurrent.futures.as_completed(future_map):
                symbol = future_map[future]
                try:
                    results[symbol] = future.result()
                except Exception:
                    results[symbol] = None
        if start + batch_size < len(symbols):
            time.sleep(0.5)
    return results


def _signal_from_scores(combined_score, pead_class):
    if combined_score >= 70 and pead_class in ('Strong Growth', 'Good', 'Accelerating', 'QoQ Turnaround', 'YoY Turnaround'):
        return 'BUY'
    if combined_score >= 55 or pead_class in ('Steady', 'Good'):
        return 'WATCH'
    return 'SKIP'


def _build_reason(pead_class, growths, tech_row, signal):
    parts = [pead_class]
    qoq = growths.get('profit_qoq_pct')
    yoy = growths.get('profit_yoy_pct')
    if qoq is not None or yoy is not None:
        bits = []
        if qoq is not None:
            bits.append('profit {0:+.1f}% QoQ'.format(qoq))
        if yoy is not None:
            bits.append('{0:+.1f}% YoY'.format(yoy))
        parts.append(', '.join(bits))
    setup = tech_row.get('setup_type')
    if setup:
        parts.append(setup)
    rsi = _safe_float(tech_row.get('rsi'))
    adx = _safe_float(tech_row.get('adx'))
    vol_ratio = _safe_float(tech_row.get('vol_ratio'))
    market_bits = []
    if rsi is not None:
        market_bits.append('RSI {0:.1f}'.format(rsi))
    if adx is not None:
        market_bits.append('ADX {0:.1f}'.format(adx))
    if vol_ratio is not None:
        market_bits.append('Vol {0:.2f}x'.format(vol_ratio))
    if market_bits:
        parts.append(' · '.join(market_bits))
    if signal == 'SKIP':
        parts.append('Needs better earnings/technical alignment')
    return ' | '.join(parts)


def _build_result(symbol, tech_row, fundamentals):
    if fundamentals is None:
        fundamentals = {}
    try:
        quarterly = fundamentals.get('quarterly') or []
        fetch_failed = (
            not quarterly and
            fundamentals.get('roce') is None and
            fundamentals.get('fii_pct') is None and
            fundamentals.get('dii_pct') is None and
            fundamentals.get('pb') is None
        )
        growths = _profit_growths(quarterly)
        earnings_score = 50 if fetch_failed else earnings_quality_score(fundamentals)
        pead_class = 'Unknown' if fetch_failed else classify_pead(quarterly)
    except Exception:
        growths = {}
        earnings_score = 50
        pead_class = 'Unknown'

    tech_score = int(round(_safe_float(tech_row.get('score'), 0.0) or 0.0))
    combined_score = round((tech_score * 0.55) + (earnings_score * 0.45), 1)
    signal = _signal_from_scores(combined_score, pead_class)

    return {
        'symbol': symbol,
        'sector': tech_row.get('sector'),
        'pead_class': pead_class,
        'earnings_score': earnings_score,
        'tech_score': tech_score,
        'combined_score': combined_score,
        'entry_price': tech_row.get('entry_zone_low'),
        'stop': tech_row.get('stop'),
        'target_1': tech_row.get('target_1'),
        'rsi': tech_row.get('rsi'),
        'adx': tech_row.get('adx'),
        'vol_ratio': tech_row.get('vol_ratio'),
        'ret_1m': tech_row.get('ret_1m'),
        'roce': fundamentals.get('roce'),
        'profit_qoq_pct': growths.get('profit_qoq_pct'),
        'profit_yoy_pct': growths.get('profit_yoy_pct'),
        'fii_pct': fundamentals.get('fii_pct'),
        'setup_type': tech_row.get('setup_type'),
        'signal': signal,
        'reason': _build_reason(pead_class, growths, tech_row, signal),
        'r_r': tech_row.get('rr_ratio'),
    }


def _resolve_symbols(symbols):
    if symbols:
        return [str(symbol).upper() for symbol in symbols]
    opps = get_top_opportunities_from_snapshot(n=50) or []
    return [str(row.get('symbol')).upper() for row in opps if row.get('symbol')]


def run_pead_screener(symbols=None, top_n=20):
    """
    For each symbol:
    1. Fetch technical data (from opportunity_finder score_single or snapshot)
    2. Fetch fundamental data (from screener_in.fetch_company)
    3. Combine into PEAD signal
    """
    resolved_symbols = _resolve_symbols(symbols)
    cache_key = (tuple(resolved_symbols), 'ALL')
    fresh = time.time() - _cache.get('ts', 0) < _CACHE_TTL
    if fresh and _cache.get('data') is not None and _cache.get('key') == cache_key:
        return list((_cache.get('data') or [])[:top_n])

    if not resolved_symbols:
        _cache.update({'data': [], 'ts': time.time(), 'key': cache_key})
        return []

    tech_map = _load_technical_map(resolved_symbols)
    fundamentals_map = _fetch_fundamentals_batch(resolved_symbols)

    rows = []
    for symbol in resolved_symbols:
        fundamentals = fundamentals_map.get(symbol)
        if fundamentals is None:
            fundamentals = {'quarterly': [], 'roce': None, 'fii_pct': None, 'dii_pct': None, 'pb': None}
            try:
                raise RuntimeError('fundamental fetch failed')
            except Exception:
                pass
        try:
            row = _build_result(symbol, tech_map.get(symbol, {}), fundamentals)
        except Exception:
            row = _build_result(symbol, tech_map.get(symbol, {}), {'quarterly': []})
            row['earnings_score'] = 50
            row['pead_class'] = 'Unknown'
            row['combined_score'] = round((row['tech_score'] * 0.55) + (50 * 0.45), 1)
            row['signal'] = _signal_from_scores(row['combined_score'], row['pead_class'])
            row['reason'] = 'Unknown | screener.in unavailable | {0}'.format(row.get('setup_type') or 'No setup')
        rows.append(row)

    rows.sort(key=lambda item: (item.get('combined_score') or 0, item.get('earnings_score') or 0, item.get('tech_score') or 0), reverse=True)
    _cache.update({'data': rows, 'ts': time.time(), 'key': cache_key})
    return list(rows[:top_n])


def get_pead_summary():
    rows = run_pead_screener(symbols=None, top_n=50)
    signal_rows = [row for row in rows if row.get('signal') in ('BUY', 'WATCH')]
    buy_rows = [row for row in signal_rows if row.get('signal') == 'BUY']
    watch_rows = [row for row in signal_rows if row.get('signal') == 'WATCH']

    sector_scores = {}
    for row in signal_rows:
        sector = row.get('sector')
        if not sector:
            continue
        sector_scores.setdefault(sector, []).append(_safe_float(row.get('combined_score'), 0.0) or 0.0)
    top_sector = '—'
    if sector_scores:
        top_sector = max(sector_scores.items(), key=lambda item: sum(item[1]) / max(len(item[1]), 1))[0]

    generated_at = datetime.fromtimestamp(_cache.get('ts') or time.time()).strftime('%Y-%m-%d %H:%M:%S')
    return {
        'buy_count': len(buy_rows),
        'watch_count': len(watch_rows),
        'top_sector': top_sector,
        'top_buys': buy_rows[:5],
        'rows': signal_rows[:20],
        'generated_at': generated_at,
    }
