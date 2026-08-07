#!/usr/bin/env python3
"""reentry_signals.py — find fresh pullback setups in recent winners."""

from datetime import datetime, timedelta

import pandas as pd
import yfinance as yf

from journal import get_all_trades
from opportunity_finder import score_single
from technical import add_adx, add_ema, add_rsi, add_volume


def _safe_float(value, default=None):
    try:
        if value is None:
            return default
        return float(value)
    except Exception:
        return default


def _parse_date(value):
    if not value:
        return None
    text = str(value).strip()
    for parser in (datetime.fromisoformat,):
        try:
            return parser(text)
        except Exception:
            pass
    for fmt in ('%Y-%m-%d', '%Y-%m-%d %H:%M:%S'):
        try:
            return datetime.strptime(text, fmt)
        except Exception:
            continue
    return None


def _is_target_exit(reason):
    if not reason:
        return False
    reason = str(reason).upper()
    return 'TARGET' in reason or reason.startswith('T1') or reason.startswith('T2') or reason.startswith('T3')


def _get_trade_exit_price(trade):
    for key in ('exit_price', 'exit', 'sell_price'):
        value = _safe_float(trade.get(key))
        if value is not None:
            return value
    return None


def _fetch_frame(symbol):
    """Fetch 260-day daily OHLCV. Angel One first, yfinance fallback."""
    try:
        from market_data import get_candles
        df = get_candles(symbol, interval='1d', days=280)
        if df is not None and not df.empty:
            return df
    except Exception:
        pass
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
        return df
    except Exception:
        return None


def _volume_reexpansion(df):
    try:
        avg_prev = _safe_float(df['Volume'].iloc[-6:-1].mean(), 0.0)
        avg_contract = _safe_float(df['Volume'].iloc[-4:-1].mean(), 0.0)
        avg_20 = _safe_float(df['Volume'].iloc[-20:].mean(), 0.0)
        last_vol = _safe_float(df['Volume'].iloc[-1], 0.0)
        contracting = avg_contract < avg_20 * 0.95
        expanding = last_vol > max(avg_contract * 1.10, avg_prev * 0.95)
        return contracting and expanding
    except Exception:
        return False


def _build_candidate(trade):
    symbol = (trade.get('symbol') or '').upper()
    df = _fetch_frame(symbol)
    if df is None or len(df) < 40:
        return None

    try:
        df = add_ema(df.copy(), periods=[21])
        df = add_rsi(df)
        df = add_adx(df)
        df = add_volume(df)
        row = df.iloc[-1]
        current_price = _safe_float(row.get('Close'))
        ema21 = _safe_float(row.get('EMA21'))
        rsi = _safe_float(row.get('RSI'))
        adx = _safe_float(row.get('ADX'))
        vol_ratio = _safe_float(row.get('Vol_Ratio'))
        if current_price is None or ema21 in (None, 0):
            return None

        near_ema21 = abs((current_price / ema21) - 1.0) <= 0.03
        recent_rsi_peak = _safe_float(df['RSI'].tail(20).max(), 0.0)
        rsi_reset = rsi is not None and 45 <= rsi <= 60 and recent_rsi_peak >= 65
        adx_ok = adx is not None and adx > 20
        vol_pattern = _volume_reexpansion(df)
        reentry_signal = bool(near_ema21 and rsi_reset and vol_pattern and adx_ok)

        score_result = score_single(df)
        stop = None
        target_1 = None
        entry_zone_low = round(ema21 * 0.985, 2)
        entry_zone_high = round(ema21 * 1.015, 2)
        if score_result:
            _score, _ind, levels, _setup = score_result
            stop = levels.get('stop')
            target_1 = levels.get('target_1')
            entry_zone_low = levels.get('entry_low', entry_zone_low)
            entry_zone_high = levels.get('entry_high', entry_zone_high)

        confidence = 0
        confidence += 30 if near_ema21 else 0
        confidence += 25 if rsi_reset else 0
        confidence += 20 if adx_ok else 0
        confidence += 15 if vol_pattern else 0
        if vol_ratio is not None:
            confidence += min(10, max(0, int(round((vol_ratio - 0.8) * 20))))
        confidence = max(0, min(100, confidence))

        reason_bits = []
        if near_ema21:
            reason_bits.append('price back near EMA21')
        if rsi_reset:
            reason_bits.append('RSI reset in 45-60 zone')
        if vol_pattern:
            reason_bits.append('volume re-expanding')
        if adx_ok:
            reason_bits.append('ADX trend intact')
        if not reason_bits:
            reason_bits.append('setup not fully reset yet')

        exit_date = _parse_date(trade.get('exit_date'))
        days_since = (datetime.now() - exit_date).days if exit_date else None

        return {
            'symbol': symbol,
            'original_exit_price': _get_trade_exit_price(trade),
            'original_exit_date': trade.get('exit_date'),
            'original_reason': trade.get('exit_reason') or '—',
            'days_since_exit': days_since,
            'current_price': round(current_price, 2),
            'rsi': round(rsi, 1) if rsi is not None else None,
            'adx': round(adx, 1) if adx is not None else None,
            'vol_ratio': round(vol_ratio, 2) if vol_ratio is not None else None,
            'near_ema21': near_ema21,
            'reentry_signal': reentry_signal,
            'entry_zone_low': round(entry_zone_low, 2) if entry_zone_low is not None else None,
            'entry_zone_high': round(entry_zone_high, 2) if entry_zone_high is not None else None,
            'stop': round(stop, 2) if stop is not None else round(ema21 * 0.965, 2),
            'target_1': round(target_1, 2) if target_1 is not None else round(current_price * 1.08, 2),
            'confidence': confidence,
            'reason': ', '.join(reason_bits),
        }
    except Exception:
        return None


def get_reentry_candidates(lookback_days=30):
    """Return recent profitable/target exits with fresh pullback re-entry setups."""
    candidates = []
    cutoff = datetime.now() - timedelta(days=max(1, int(lookback_days or 30)))
    seen = set()

    try:
        trades = get_all_trades(limit=200) or []
    except Exception:
        return []

    for trade in trades:
        try:
            if str(trade.get('status', '')).upper() != 'CLOSED':
                continue
            exit_date = _parse_date(trade.get('exit_date'))
            if exit_date is None or exit_date < cutoff:
                continue
            symbol = (trade.get('symbol') or '').upper()
            if not symbol or symbol in seen:
                continue
            pnl = _safe_float(trade.get('pnl'), 0.0) or 0.0
            if pnl <= 0 and not _is_target_exit(trade.get('exit_reason')):
                continue
            candidate = _build_candidate(trade)
            seen.add(symbol)
            if candidate is not None:
                candidates.append(candidate)
        except Exception:
            continue

    candidates.sort(key=lambda row: (row.get('reentry_signal', False), row.get('confidence', 0)), reverse=True)
    return candidates
