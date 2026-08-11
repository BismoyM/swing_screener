#!/usr/bin/env python3
"""sector_engine.py — unified sector computation pipeline for market intelligence."""

from __future__ import annotations

import json
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass, field
from typing import Dict, List, Optional

import pandas as pd

from market_data import get_candles, get_ohlcv_bulk
from sector_rotation import (
    SECTOR_INDICES,
    SECTOR_STOCKS,
    _clip,
    _get_nifty_returns,
    _get_sector_price_context,
)

_CACHE_TTL = 1200
_DISK_CACHE_PATH = os.path.join(os.path.dirname(__file__), 'sector_cache.json')
_CACHE = {
    'timestamp': 0.0,
    'results': [],
    'refreshing': False,
}
_CACHE_LOCK = threading.Lock()


def _read_disk_cache():
    """Read disk cache file. Returns (results, timestamp) or ([], 0.0) on failure."""
    try:
        if not os.path.exists(_DISK_CACHE_PATH):
            return [], 0.0
        with open(_DISK_CACHE_PATH, 'r') as f:
            data = json.load(f)
        results = data.get('results') or []
        ts = data.get('timestamp', 0.0)
        return results, ts
    except Exception:
        return [], 0.0


def _load_disk_cache():
    """Load persisted sector results from disk into the in-memory cache."""
    results, ts = _read_disk_cache()
    if results:
        with _CACHE_LOCK:
            _CACHE['results'] = results
            _CACHE['timestamp'] = ts


_load_disk_cache()


def _has_results(results):
    return bool(results)


@dataclass
class StockLeader:
    symbol: str
    rs_score: float
    momentum_score: float
    vol_ratio: float
    near_52w_high: bool
    above_ema20: bool
    rsi: float
    sector_rank: int
    is_leader: bool
    is_emerging: bool
    status: str


@dataclass
class SectorResult:
    name: str
    score: Optional[float]
    return_score: float
    return_1d: float
    return_5d: float
    return_1m: float
    breadth_pct: float
    breadth_above: int
    breadth_total: int
    vol_expansion: float
    breakout_pct: float
    trend_label: str
    trend_icon: str
    rank: Optional[int]
    leaders: List[StockLeader]
    emerging: List[StockLeader]
    failed_symbols: List[str]
    total_symbols: int
    downloaded_symbols: int
    coverage_pct: float
    coverage_ok: bool
    coverage_flag: str
    unreliable: bool
    score_breakdown: Dict[str, float] = field(default_factory=dict)


def _safe_float(value, default=0.0):
    try:
        if pd.isna(value):
            return default
        return float(value)
    except Exception:
        return default


def _series_return(series, lookback):
    series = series.dropna() if series is not None else pd.Series(dtype='float64')
    if len(series) <= lookback:
        return 0.0
    base = _safe_float(series.iloc[-lookback - 1], 0.0)
    last = _safe_float(series.iloc[-1], 0.0)
    if base <= 0:
        return 0.0
    return (last / base - 1.0) * 100.0


def _ema(series, span):
    if series is None or series.dropna().empty:
        return pd.Series(dtype='float64')
    return series.ewm(span=span, adjust=False).mean()


def _rsi(series, period=14):
    if series is None or len(series.dropna()) < period + 2:
        return None
    delta = series.diff()
    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)
    avg_gain = gain.ewm(alpha=1.0 / period, adjust=False, min_periods=period).mean()
    avg_loss = loss.ewm(alpha=1.0 / period, adjust=False, min_periods=period).mean()
    rs = avg_gain / avg_loss.replace(0, pd.NA)
    rsi = 100 - (100 / (1 + rs))
    try:
        return _safe_float(rsi.dropna().iloc[-1], None)
    except Exception:
        return None


def _vol_ratio_to_score(vol_ratio):
    if vol_ratio <= 0:
        return 50.0
    return _clip((vol_ratio - 0.5) * 100.0, 0.0, 100.0)


def _trend_proxy_score(close):
    close = close.dropna()
    if len(close) < 20:
        return 50.0
    window = pd.Series(close.tail(20).to_numpy(dtype='float64', na_value=float('nan')))
    x = pd.Series(range(len(window)), dtype='float64')
    x_mean = _safe_float(x.mean(), 0.0)
    y_mean = _safe_float(window.mean(), 0.0)
    numerator = _safe_float(((x - x_mean) * (window - y_mean)).sum(), 0.0)
    denominator = _safe_float(((x - x_mean) ** 2).sum(), 0.0)
    slope = numerator / denominator if denominator else 0.0
    volatility = _safe_float(window.std(), 0.0)
    proxy = slope / volatility if volatility > 0 else 0.0
    return _clip(50.0 + proxy * 100.0, 0.0, 100.0)


def _score_to_trend(score):
    if score >= 80:
        return 'Leading', '🚀'
    if score >= 70:
        return 'Strong', '🔥'
    if score >= 60:
        return 'Improving', '↑'
    if score >= 50:
        return 'Neutral', '→'
    return 'Weak', '↓'


def _normalize_symbol(symbol):
    clean = str(symbol or '').upper().strip()
    for suffix in ('.NS', '.BO'):
        if clean.endswith(suffix):
            clean = clean[:-len(suffix)]
    return clean


def _coverage_flag(coverage_pct):
    if coverage_pct >= 90.0:
        return '✅'
    if coverage_pct >= 70.0:
        return '⚠ Low Confidence'
    return '❌ Unreliable'


def _all_sector_names():
    names = []
    for sector in SECTOR_STOCKS:
        if sector not in names:
            names.append(sector)
    for sector in SECTOR_INDICES:
        if sector not in names:
            names.append(sector)
    return names


def _sector_symbols(sector_name):
    return [_normalize_symbol(s) for s in (SECTOR_STOCKS.get(sector_name) or []) if _normalize_symbol(s)]


def _download_symbol_frames(symbols):
    clean_symbols = [_normalize_symbol(sym) for sym in symbols if _normalize_symbol(sym)]
    batch = get_ohlcv_bulk(clean_symbols, days=90, interval='1d') or {}
    downloaded = {}
    failed = []
    for symbol in clean_symbols:
        df = batch.get(symbol)
        if df is not None and not df.empty:
            downloaded[symbol] = df
            continue
        try:
            df = get_candles(symbol, '1d', 90)
        except Exception:
            df = None
        if df is None or df.empty:
            failed.append(symbol)
        else:
            downloaded[symbol] = df
    return downloaded, failed


def _build_stock_leaders(sector_name, frames, nifty_1m_return):
    rows = []
    breadth_hits = 0
    breakout_hits = 0
    vol_ratios = []
    for symbol in _sector_symbols(sector_name):
        df = frames.get(symbol)
        if df is None or df.empty or len(df) < 25:
            continue
        try:
            close = df['Close'].dropna()
            volume = df['Volume'].fillna(0) if 'Volume' in df else pd.Series(dtype='float64')
            if len(close) < 25:
                continue
            ema20 = _ema(close, 20)
            ema20_value = _safe_float(ema20.iloc[-1], 0.0) if not ema20.empty else 0.0
            last_close = _safe_float(close.iloc[-1], 0.0)
            rsi_value = _rsi(close)
            ret_1m = _series_return(close, 21)
            rs_diff = ret_1m - nifty_1m_return
            rs_score = round(_clip(50.0 + rs_diff * 5.0, 0.0, 100.0), 1)
            momentum_score = round(_clip((_safe_float(rsi_value, 50.0) - 30.0) / 40.0 * 100.0, 0.0, 100.0), 1)
            avg_5 = _safe_float(volume.tail(5).mean(), 0.0)
            avg_20 = _safe_float(volume.tail(20).mean(), 0.0)
            vol_ratio = round(avg_5 / avg_20, 2) if avg_20 > 0 else 1.0
            high_52w = _safe_float(close.tail(252).max(), 0.0)
            near_52w_high = bool(high_52w > 0 and last_close >= high_52w * 0.95)
            above_ema20 = bool(ema20_value > 0 and last_close >= ema20_value)
            breadth_hits += 1 if above_ema20 else 0
            breakout_hits += 1 if near_52w_high else 0
            vol_ratios.append(vol_ratio)
            rows.append({
                'symbol': symbol,
                'rs_score': rs_score,
                'momentum_score': momentum_score,
                'vol_ratio': vol_ratio,
                'near_52w_high': near_52w_high,
                'above_ema20': above_ema20,
                'rsi': round(_safe_float(rsi_value, 0.0), 1),
            })
        except Exception:
            continue

    rows.sort(key=lambda row: (row['rs_score'], row['momentum_score'], row['vol_ratio']), reverse=True)
    leaders = []
    emerging = []
    stock_rows = []
    for index, row in enumerate(rows, start=1):
        is_leader = row['rs_score'] > 60 and row['momentum_score'] > 55 and row['above_ema20']
        is_emerging = (not is_leader) and row['rs_score'] > 50 and row['momentum_score'] > 50 and row['vol_ratio'] > 1.2
        status = 'Leader' if is_leader else ('Emerging' if is_emerging else 'Watch')
        stock = StockLeader(
            symbol=row['symbol'],
            rs_score=row['rs_score'],
            momentum_score=row['momentum_score'],
            vol_ratio=row['vol_ratio'],
            near_52w_high=row['near_52w_high'],
            above_ema20=row['above_ema20'],
            rsi=row['rsi'],
            sector_rank=index,
            is_leader=is_leader,
            is_emerging=is_emerging,
            status=status,
        )
        stock_rows.append(stock)
        if is_leader:
            leaders.append(stock)
        elif is_emerging:
            emerging.append(stock)

    total_valid = len(rows)
    breadth_pct = round((breadth_hits / float(total_valid)) * 100.0, 1) if total_valid else 0.0
    breakout_pct = round((breakout_hits / float(total_valid)) * 100.0, 1) if total_valid else 0.0
    vol_expansion = round(sum(vol_ratios) / float(len(vol_ratios or [1.0])), 2) if total_valid else 0.0
    return stock_rows, leaders, emerging, breadth_pct, breadth_hits, total_valid, breakout_pct, vol_expansion


def compute_sector(sector_name):
    symbols = _sector_symbols(sector_name)
    total_symbols = len(symbols)
    frames, failed_symbols = _download_symbol_frames(symbols)
    downloaded_symbols = len(frames)
    coverage_ratio = (downloaded_symbols / float(total_symbols)) if total_symbols else 0.0
    coverage_pct = round(coverage_ratio * 100.0, 1) if total_symbols else 0.0
    coverage_ok = total_symbols > 0 and coverage_ratio >= 0.90
    coverage_flag = _coverage_flag(coverage_pct)
    unreliable = total_symbols > 0 and coverage_ratio < 0.50

    nifty_returns = _get_nifty_returns()
    nifty_1m_return = _safe_float(nifty_returns.get('return_1m'), 0.0)
    close = _get_sector_price_context(sector_name, period='120d')

    return_1d = _series_return(close, 1) if close is not None else 0.0
    return_5d = _series_return(close, 5) if close is not None else 0.0
    return_1m = _series_return(close, 21) if close is not None else 0.0

    # Return-based momentum score — weighted average of 1d/5d/1m returns
    return_score = (
        _clip(50.0 + return_1d * 10.0, 0.0, 100.0) * 0.2 +
        _clip(50.0 + return_5d * 5.0,  0.0, 100.0) * 0.3 +
        _clip(50.0 + return_1m * 3.0,  0.0, 100.0) * 0.5
    )

    stock_rows, leaders, emerging, breadth_pct, breadth_above, breadth_total, breakout_pct, vol_expansion = _build_stock_leaders(
        sector_name, frames, nifty_1m_return
    )

    vol_score = _vol_ratio_to_score(vol_expansion)
    trend_score = _trend_proxy_score(close) if close is not None and not close.empty else 50.0
    score_breakdown = {
        'momentum': round(return_score * 0.40, 1),
        'breadth':  round(breadth_pct  * 0.30, 1),
        'vol':      round(vol_score    * 0.15, 1),
        'breakout': round(breakout_pct * 0.10, 1),
        'trend':    round(trend_score  * 0.05, 1),
    }
    score = round(_clip(sum(score_breakdown.values()), 0.0, 100.0), 1)
    trend_label, trend_icon = _score_to_trend(score)
    if unreliable:
        score = None
        trend_label, trend_icon = 'Unreliable', '⚠️'
        leaders = []

    return SectorResult(
        name=sector_name,
        score=score,
        return_score=round(return_score, 1),
        return_1d=round(_safe_float(return_1d, 0.0), 2),
        return_5d=round(_safe_float(return_5d, 0.0), 2),
        return_1m=round(_safe_float(return_1m, 0.0), 2),
        breadth_pct=round(_safe_float(breadth_pct, 0.0), 1),
        breadth_above=int(breadth_above),
        breadth_total=int(breadth_total),
        vol_expansion=round(_safe_float(vol_expansion, 0.0), 2),
        breakout_pct=round(_safe_float(breakout_pct, 0.0), 1),
        trend_label=trend_label,
        trend_icon=trend_icon,
        rank=None,
        leaders=leaders,
        emerging=emerging,
        failed_symbols=failed_symbols,
        total_symbols=total_symbols,
        downloaded_symbols=downloaded_symbols,
        coverage_pct=coverage_pct,
        coverage_ok=coverage_ok,
        coverage_flag=coverage_flag,
        unreliable=unreliable,
        score_breakdown=score_breakdown,
    )


def compute_all_sectors(max_workers=4):
    names = _all_sector_names()
    results = []
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        future_map = {executor.submit(compute_sector, name): name for name in names}
        for future in as_completed(future_map):
            results.append(future.result())
    reliable = [r for r in results if r.score is not None]
    unreliable = [r for r in results if r.score is None]
    reliable.sort(key=lambda item: (item.score, item.return_score), reverse=True)
    for index, row in enumerate(reliable, start=1):
        row.rank = index
    for row in unreliable:
        row.rank = None
    return reliable + sorted(unreliable, key=lambda item: item.name)


def _refresh_cache(max_workers=1):
    # NOTE: do NOT call socket.setdefaulttimeout() here — it is a process-wide side effect
    # that disrupts Streamlit's WebSocket and all other concurrent network operations.
    # max_workers=1: concurrent yfinance calls from multiple workers cause 401 crumb errors
    results = compute_all_sectors(max_workers=max_workers)
    serializable = [asdict(item) for item in results]
    with _CACHE_LOCK:
        if _has_results(serializable):
            ts = time.time()
            _CACHE['timestamp'] = ts
            _CACHE['results'] = serializable
            try:
                with open(_DISK_CACHE_PATH, 'w') as f:
                    json.dump({'timestamp': ts, 'results': serializable}, f)
            except Exception:
                pass
        elif not _has_results(_CACHE.get('results') or []):
            _CACHE['timestamp'] = 0.0
            _CACHE['results'] = []
        _CACHE['refreshing'] = False
        return list(_CACHE.get('results') or [])


def _background_refresh():
    try:
        _refresh_cache()
    finally:
        with _CACHE_LOCK:
            _CACHE['refreshing'] = False


def is_sector_refreshing():
    with _CACHE_LOCK:
        return bool(_CACHE.get('refreshing', False))


def get_cached_results():
    now = time.time()
    with _CACHE_LOCK:
        results = list(_CACHE.get('results') or [])
        has_results = _has_results(results)

        # If in-memory cache is empty, try re-reading disk cache.
        # This covers: (a) first render after process start if disk was stale at import,
        # (b) disk cache written by another process (e.g. morning cron) after startup.
        if not has_results:
            disk_results, disk_ts = _read_disk_cache()
            if _has_results(disk_results):
                _CACHE['results'] = disk_results
                _CACHE['timestamp'] = disk_ts
                results = disk_results
                has_results = True

        age_ok = has_results and now - _CACHE.get('timestamp', 0.0) < _CACHE_TTL
        refreshing = _CACHE.get('refreshing', False)
        if has_results and age_ok:
            return results           # fast path — fresh cache
        if not refreshing:
            # stale or empty: kick off background refresh, never block the caller
            _CACHE['refreshing'] = True
            thread = threading.Thread(target=_background_refresh)
            thread.daemon = True
            thread.start()
        return results               # [] on cold start; stale data while refreshing
