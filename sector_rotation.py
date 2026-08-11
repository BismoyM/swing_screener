#!/usr/bin/env python3
"""sector_rotation.py — sector momentum and rotation tracker for NSE."""

import datetime
import json
import os
import time
import io
import threading
from contextlib import redirect_stderr, redirect_stdout

import pandas as pd
import yfinance as yf

SECTOR_INDICES = {
    'IT':                  '^CNXIT',
    'Bank':                '^NSEBANK',
    'Financial Services':  '^CNXFIN',
    'FMCG':                '^CNXFMCG',
    'Pharma':              '^CNXPHARMA',
    # ^CNXHEALTH not on Yahoo Finance — Healthcare basket used
    'Auto':                '^CNXAUTO',
    'Metal':               '^CNXMETAL',
    'Realty':              '^CNXREALTY',
    'PSU Bank':            '^CNXPSUBANK',
    'Energy':              '^CNXENERGY',
    # NIFTYOG.NS ETF delisted — Oil & Gas basket used
    'Media':               '^CNXMEDIA',
    # ^CNXCONSDURABLES not on Yahoo Finance — Consumer Durables basket used
    # ^CNXCAP not on Yahoo Finance — Capital Goods basket used
    'Infrastructure':      '^CNXINFRA',
    # ^CNXCOMMODITY not on Yahoo Finance — Commodities basket used
    'Services':            '^CNXSERVICE',
    'PSE':                 '^CNXPSE',
    # CPSE.NS ETF delisted — CPSE basket used
}

SECTOR_BASKETS = {
    'Defence':             ['HAL', 'BEL', 'BEML', 'MTAR', 'PARAS', 'COCHINSHIP', 'MAZDOCK'],
    'Railways':            ['IRFC', 'RVNL', 'TITAGARH', 'TEXRAIL', 'IRCTC', 'IRCON', 'RITES'],
    'Oil & Gas':           ['RELIANCE', 'ONGC', 'IOC', 'BPCL', 'HINDPETRO', 'GAIL'],
    'Capital Goods':       ['ABB', 'SIEMENS', 'BHEL', 'CUMMINSIND', 'THERMAX', 'VOLTAMP', 'KEC'],
    'Infrastructure':      ['LT', 'KEC', 'NBCC', 'KNRCON', 'IRB', 'PNCINFRA', 'ASHOKA'],
    'Consumer Durables':   ['VOLTAS', 'WHIRLPOOL', 'HAVELLS', 'DIXON', 'BLUESTARCO', 'CROMPTON'],
    'Commodities':         ['ITC', 'RELIANCE', 'TATASTEEL', 'HINDALCO', 'ONGC', 'UPL'],
    'Services':            ['ADANIPORTS', 'INDIGO', 'IRCTC', 'EIHOTEL', 'ECLERX'],
    'PSE':                 ['ONGC', 'NTPC', 'COALINDIA', 'POWERGRID', 'BEL', 'CONCOR'],
    'CPSE':                ['ONGC', 'NTPC', 'COALINDIA', 'OIL', 'NHPC', 'NBCC'],
}

# NSE symbol -> Yahoo Finance ticker when they differ (no .NS suffix here)
_YFINANCE_TICKER_MAP = {
    # MTAR.NS is the correct Yahoo Finance ticker for MTAR Technologies
    'APOLLO':      'APOLLO',     # NSE: APOLLO, Yahoo: APOLLO (Apollo Micro Systems)
    'BAJAJ-AUTO':  'BAJAJAUTO',  # hyphen breaks some yfinance batch calls
    'M&M':         'M%26M',      # ampersand in URL; try encoded form
}

SECTOR_STOCKS = {
    # ASTRALMWV (delisted) → PARAS (Paras Defence); DPWHL (invalid) → BDL (Bharat Dynamics)
    # DATAPATT not on Yahoo — replaced with GRSE (Garden Reach Shipbuilders)
    'Defence':             ['HAL', 'BEL', 'BEML', 'MTAR', 'GRSE', 'PARAS', 'APOLLO', 'COCHINSHIP', 'MAZDOCK', 'BDL'],
    # WABCOINDIA (delisted) → RAILTEL
    'Railways':            ['IRFC', 'RVNL', 'TITAGARH', 'TEXRAIL', 'IRCTC', 'IRCON', 'RITES', 'RAILTEL'],
    'IT':                  ['TCS', 'INFY', 'WIPRO', 'HCLTECH', 'TECHM', 'LTIM', 'MPHASIS', 'COFORGE', 'PERSISTENT', 'KPITTECH'],
    'Auto':                ['MARUTI', 'TVSMOTOR', 'BAJAJ-AUTO', 'HEROMOTOCO', 'M&M', 'EICHERMOT', 'ASHOKLEY', 'BALKRISIND'],
    'Bank':                ['HDFCBANK', 'ICICIBANK', 'KOTAKBANK', 'SBIN', 'AXISBANK', 'INDUSINDBK', 'FEDERALBNK', 'AUBANK'],
    'Financial Services':  ['BAJFINANCE', 'BAJAJFINSV', 'CHOLAFIN', 'SHRIRAMFIN', 'LICHSGFIN', 'MUTHOOTFIN', 'JIOFIN', 'SBICARD'],
    'Pharma':              ['SUNPHARMA', 'DRREDDY', 'CIPLA', 'DIVISLAB', 'BIOCON', 'ALKEM', 'TORNTPHARM', 'AUROPHARMA'],
    # NARAYANA (wrong) → NH (Narayana Hrudayalaya correct NSE code)
    'Healthcare':          ['MAXHEALTH', 'APOLLOHOSP', 'FORTIS', 'ASTERDM', 'NH', 'KIMS', 'MEDANTA'],
    'Metal':               ['TATASTEEL', 'JSWSTEEL', 'HINDALCO', 'VEDL', 'SAIL', 'HINDCOPPER', 'NATIONALUM', 'APLAPOLLO'],
    'FMCG':                ['HINDUNILVR', 'ITC', 'NESTLEIND', 'BRITANNIA', 'DABUR', 'MARICO', 'COLPAL', 'GODREJCP'],
    'Realty':              ['DLF', 'GODREJPROP', 'OBEROIRLTY', 'PRESTIGE', 'BRIGADE', 'PHOENIXLTD', 'MAHLIFE'],
    'Capital Goods':       ['ABB', 'SIEMENS', 'BHEL', 'CUMMINSIND', 'THERMAX', 'KEC', 'VOLTAS', 'HAVELLS'],
    'PSU Bank':            ['SBIN', 'BANKBARODA', 'PNB', 'CANBK', 'UNIONBANK', 'INDIANB', 'MAHABANK'],
    'Energy':              ['RELIANCE', 'ONGC', 'NTPC', 'POWERGRID', 'ADANIGREEN', 'TATAPOWER', 'CESC'],
    'Oil & Gas':           ['RELIANCE', 'ONGC', 'IOC', 'BPCL', 'HINDPETRO', 'GAIL', 'OIL'],
    # GMRPOWER (invalid, & in NSE code) → ASHOKA (Ashoka Buildcon)
    'Infrastructure':      ['LT', 'KEC', 'NBCC', 'KNRCON', 'IRB', 'PNCINFRA', 'ASHOKA'],
    'Media':               ['SUNTV', 'ZEEL', 'NETWORK18', 'PVRINOX', 'SAREGAMA'],
    'Consumer Durables':   ['VOLTAS', 'WHIRLPOOL', 'HAVELLS', 'DIXON', 'BLUESTARCO', 'CROMPTON'],
    'Commodities':         ['ITC', 'RELIANCE', 'TATASTEEL', 'HINDALCO', 'ONGC', 'UPL'],
    'Services':            ['ADANIPORTS', 'INDIGO', 'ETERNAL', 'IRCTC', 'EIHOTEL', 'ECLERX'],
    'PSE':                 ['ONGC', 'NTPC', 'COALINDIA', 'POWERGRID', 'BEL', 'CONCOR'],
    'CPSE':                ['ONGC', 'NTPC', 'COALINDIA', 'OIL', 'NHPC', 'NBCC'],
}

_HISTORY_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'sector_rotation_history.json')
_CACHE_TTL = 600

# Short-lived benchmark cache so concurrent sector computations share one ^NSEI download
_NSEI_CACHE: dict = {'close_120d': None, 'close_80d': None, 'returns': None, 'ts': 0.0}
_NSEI_CACHE_TTL = 60  # seconds
_NSEI_LOCK = threading.Lock()
_CACHE = {
    'timestamp': 0.0,
    'scores': [],
    'flow': {'rising': [], 'falling': [], 'holding': [], 'history': {}},
    'refreshing': False,
}
_CACHE_LOCK = threading.Lock()

def _clip(value, low, high):
    if value < low:
        return low
    if value > high:
        return high
    return value


def _safe_float(value, default=0.0):
    try:
        if pd.isna(value):
            return default
        return float(value)
    except Exception:
        return default


def _normalize_index(obj):
    try:
        if getattr(obj.index, 'tz', None) is not None:
            obj = obj.copy()
            obj.index = obj.index.tz_localize(None)
    except Exception:
        pass
    try:
        if obj.index.duplicated().any():
            obj = obj[~obj.index.duplicated(keep='last')]
    except Exception:
        pass
    return obj




def _quiet_download(*args, **kwargs):
    try:
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            return yf.download(*args, **kwargs)
    except Exception:
        return pd.DataFrame()

def _get_frame_from_raw(raw, ticker, single):
    try:
        if single:
            df = raw.copy()
            if isinstance(df.columns, pd.MultiIndex):
                # level 0 = field names (Close/Open/…), level 1 = ticker — always pick field names
                field_level = 0 if df.columns.get_level_values(0)[0] in ('Close', 'Open', 'High', 'Low', 'Volume') else -1
                df.columns = df.columns.get_level_values(field_level)
            return _normalize_index(df)
        df = raw[ticker].copy()
        if isinstance(df.columns, pd.MultiIndex):
            field_level = 0 if df.columns.get_level_values(0)[0] in ('Close', 'Open', 'High', 'Low', 'Volume') else -1
            df.columns = df.columns.get_level_values(field_level)
        return _normalize_index(df)
    except Exception:
        return pd.DataFrame()


def _series_return(series, lookback):
    series = series.dropna() if series is not None else pd.Series(dtype='float64')
    if len(series) <= lookback:
        return 0.0
    base = _safe_float(series.iloc[-lookback - 1], 0.0)
    last = _safe_float(series.iloc[-1], 0.0)
    if base <= 0:
        return 0.0
    return (last / base - 1.0) * 100.0


def _trend_proxy_score(close):
    if isinstance(close, pd.DataFrame):
        close = close.iloc[:, 0] if not close.empty else pd.Series(dtype='float64')
    close = close.dropna()
    if close.index.duplicated().any():
        close = close[~close.index.duplicated(keep='last')]
    if len(close) < 20:
        return 50.0
    window = close.tail(20).reset_index(drop=True)
    x = pd.Series(range(len(window)), dtype='float64')
    x_mean = _safe_float(x.mean(), 0.0)
    y_mean = _safe_float(window.mean(), 0.0)
    numerator = _safe_float(((x - x_mean) * (window - y_mean)).sum(), 0.0)
    denominator = _safe_float(((x - x_mean) ** 2).sum(), 0.0)
    slope = numerator / denominator if denominator else 0.0
    volatility = _safe_float(window.std(), 0.0)
    proxy = slope / volatility if volatility > 0 else 0.0
    return _clip(50.0 + proxy * 100.0, 0.0, 100.0)


def _vol_ratio_to_score(vol_ratio):
    if vol_ratio <= 0:
        return 50.0
    return _clip((vol_ratio - 0.5) * 100.0, 0.0, 100.0)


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


def _download_single_series(ticker, period='120d'):
    """Download daily OHLCV for one ticker. Angel One first, yfinance fallback."""
    # Convert period string to days integer for market_data API
    try:
        from market_data import get_candles
        # period like '120d' -> 120, '380d' -> 380
        days = int(period.rstrip('d')) if period.endswith('d') else 200
        # NSE equities need .NS stripped; index tickers stay as-is
        symbol = ticker.replace('.NS', '') if ticker.endswith('.NS') else ticker
        df = get_candles(symbol, interval='1d', days=days)
        if df is not None and not df.empty:
            return _normalize_index(df.dropna(subset=['Close']))
    except Exception:
        pass

    # Fallback: yfinance
    try:
        df = _quiet_download(ticker, period=period, interval='1d', auto_adjust=True, progress=False)
        if df is not None and not df.empty:
            if isinstance(df.columns, pd.MultiIndex):
                field_level = 0 if df.columns.get_level_values(0)[0] in ('Close', 'Open', 'High', 'Low', 'Volume') else -1
                df.columns = df.columns.get_level_values(field_level)
            return _normalize_index(df.dropna(subset=['Close']))
    except Exception:
        pass

    try:
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            df = yf.Ticker(ticker).history(period=period, auto_adjust=True)
        if df is None or df.empty:
            return pd.DataFrame()
        return _normalize_index(df.dropna(subset=['Close']))
    except Exception:
        return pd.DataFrame()


def _download_batch_symbols(symbols, period='380d'):
    """Download daily OHLCV for multiple NSE symbols. Angel One first, yfinance fallback."""
    if not symbols:
        return {}

    data = {}
    symbols_to_fetch = list(symbols)

    try:
        from market_data import get_ohlcv_bulk
        days = int(period.rstrip('d')) if period.endswith('d') else 400
        result = get_ohlcv_bulk(symbols_to_fetch, days=days, interval='1d')
        if result:
            for s, df in result.items():
                if df is not None and not df.empty:
                    data[s] = _normalize_index(df.dropna(subset=['Close']))
            # Only use yfinance for symbols Angel One didn't return
            symbols_to_fetch = [s for s in symbols if s not in data]
    except Exception:
        pass

    if not symbols_to_fetch:
        return data

    # Fallback 1: yfinance batch — apply ticker overrides for symbols where NSE ≠ Yahoo ticker
    yf_tickers = [_YFINANCE_TICKER_MAP.get(symbol, symbol) + '.NS' for symbol in symbols_to_fetch]
    try:
        raw = _quiet_download(
            yf_tickers,
            period=period,
            interval='1d',
            auto_adjust=True,
            progress=False,
            group_by='ticker',
            threads=True,
        )
    except Exception:
        raw = None

    if raw is not None and not (hasattr(raw, 'empty') and raw.empty):
        single = len(yf_tickers) == 1
        for yf_ticker, symbol in zip(yf_tickers, symbols_to_fetch):
            df = _get_frame_from_raw(raw, yf_ticker, single)
            if df is None or df.empty:
                continue
            try:
                df = df.dropna(subset=['Close'])
            except Exception:
                continue
            if df is not None and not df.empty:
                data[symbol] = df

    # Fallback 2: individual Ticker.history() for any symbol not retrieved by batch
    missing = [s for s in symbols_to_fetch if s not in data]
    for symbol in missing:
        yf_ticker = _YFINANCE_TICKER_MAP.get(symbol, symbol) + '.NS'
        try:
            with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                df = yf.Ticker(yf_ticker).history(period=period, auto_adjust=True)
            if df is None or df.empty:
                continue
            df = _normalize_index(df)
            df = df.dropna(subset=['Close']) if 'Close' in df.columns else df
            if not df.empty:
                data[symbol] = df
        except Exception:
            continue

    return data


def compute_rrg(prices, benchmark, period=14, tail=6):
    """Stub — RRG chart removed. Returns []."""
    return []


def _get_nifty_returns():
    now = time.time()
    with _NSEI_LOCK:
        if _NSEI_CACHE['returns'] is not None and now - _NSEI_CACHE['ts'] < _NSEI_CACHE_TTL:
            return dict(_NSEI_CACHE['returns'])
    df = _download_single_series('^NSEI')
    close = df.get('Close') if not df.empty else None
    result = {
        'return_1m': _series_return(close, 21) if close is not None else 0.0,
        'return_5d': _series_return(close, 5) if close is not None else 0.0,
        'return_1d': _series_return(close, 1) if close is not None else 0.0,
    }
    with _NSEI_LOCK:
        _NSEI_CACHE['returns'] = dict(result)
        _NSEI_CACHE['ts'] = now
    return result


def _calc_constituent_metrics(symbols):
    data = _download_batch_symbols(symbols)
    if not data:
        return {
            'breadth_pct': 50.0,
            'vol_expansion': 1.0,
            'breakout_pct': 0.0,
            'valid_count': 0,
            'close_frames': {},
        }

    breadth_hits = 0
    vol_ratios = []
    breakout_hits = 0
    valid = 0
    stock_details = []

    for symbol in symbols:
        df = data.get(symbol)
        if df is None or len(df) < 25:
            stock_details.append({'symbol': symbol, 'status': 'no_data'})
            continue
        try:
            close = df['Close'].dropna()
            volume = df['Volume'].fillna(0) if 'Volume' in df else pd.Series(dtype='float64')
            if len(close) < 25:
                stock_details.append({'symbol': symbol, 'status': 'insufficient'})
                continue
            last_close = _safe_float(close.iloc[-1], 0.0)
            ema20 = _safe_float(close.ewm(span=20, adjust=False).mean().iloc[-1], 0.0)
            above_ema20 = last_close >= ema20
            breadth_hits += 1 if above_ema20 else 0

            avg_5 = _safe_float(volume.tail(5).mean(), 0.0)
            avg_20 = _safe_float(volume.tail(20).mean(), 0.0)
            vr = avg_5 / avg_20 if avg_20 > 0 else 1.0
            vol_ratios.append(vr)

            high_52w = _safe_float(close.tail(252).max(), 0.0)
            near_52w = high_52w > 0 and last_close >= high_52w * 0.95
            breakout_hits += 1 if near_52w else 0
            valid += 1

            stock_details.append({
                'symbol': symbol,
                'status': 'ok',
                'close': round(last_close, 2),
                'ema20': round(ema20, 2),
                'above_ema20': above_ema20,
                'vol_ratio': round(vr, 2),
                'near_52w_high': near_52w,
                'high_52w': round(high_52w, 2),
            })
        except Exception:
            stock_details.append({'symbol': symbol, 'status': 'error'})
            continue

    if valid == 0:
        return {
            'breadth_pct': 50.0,
            'vol_expansion': 1.0,
            'breakout_pct': 0.0,
            'valid_count': 0,
            'close_frames': data,
            'stock_details': stock_details,
        }

    total_symbols = len(symbols)
    # coverage_ok: ≥50% downloaded — use real breadth (below this use neutral values)
    coverage_ok = valid >= max(3, int(total_symbols * 0.5))
    # coverage_reliable: ≥90% downloaded — data is trustworthy for ranking
    coverage_reliable = valid >= max(1, int(round(total_symbols * 0.9)))
    coverage_pct = round(valid / float(total_symbols) * 100) if total_symbols else 0
    return {
        'breadth_pct': round((breadth_hits / float(valid)) * 100.0, 1) if coverage_ok else 50.0,
        'vol_expansion': round(sum(vol_ratios) / float(len(vol_ratios or [1.0])), 2),
        'breakout_pct': round((breakout_hits / float(valid)) * 100.0, 1) if coverage_ok else 0.0,
        'valid_count': valid,
        'total_count': total_symbols,
        'coverage_pct': coverage_pct,
        'coverage_ok': coverage_ok,
        'coverage_reliable': coverage_reliable,
        'close_frames': data,
        'stock_details': stock_details,
    }


def _build_basket_close(symbols, period='120d'):
    data = _download_batch_symbols(symbols, period=period)
    rebased = []
    for symbol in symbols:
        df = data.get(symbol)
        if df is None or df.empty:
            continue
        close = df['Close'].dropna()
        if len(close) < 25:
            continue
        base = _safe_float(close.iloc[0], 0.0)
        if base <= 0:
            continue
        rebased.append((close / base) * 100.0)

    if not rebased:
        return pd.Series(dtype='float64')
    basket = pd.concat(rebased, axis=1).mean(axis=1).dropna()
    basket.name = 'Close'
    return basket


def _get_sector_price_context(sector, period='120d'):
    ticker = SECTOR_INDICES.get(sector)
    if ticker:
        df = _download_single_series(ticker, period=period)
        if not df.empty and 'Close' in df:
            return df['Close'].dropna()

    basket_symbols = SECTOR_BASKETS.get(sector) or []
    if basket_symbols:
        basket_close = _build_basket_close(basket_symbols, period=period)
        if not basket_close.empty:
            return basket_close

    fallback_symbols = SECTOR_STOCKS.get(sector) or []
    if fallback_symbols:
        fallback_close = _build_basket_close(fallback_symbols, period=period)
        if not fallback_close.empty:
            return fallback_close
    return pd.Series(dtype='float64')


def _get_benchmark_close(period='80d'):
    now = time.time()
    cache_key = f'close_{period}'
    with _NSEI_LOCK:
        cached = _NSEI_CACHE.get(cache_key)
        if cached is not None and not cached.empty and now - _NSEI_CACHE['ts'] < _NSEI_CACHE_TTL:
            return cached.copy()
    df = _download_single_series('^NSEI', period=period)
    if df.empty or 'Close' not in df:
        return pd.Series(dtype='float64')
    close = df['Close'].dropna()
    with _NSEI_LOCK:
        _NSEI_CACHE[cache_key] = close.copy()
        _NSEI_CACHE['ts'] = now
    return close


def _load_history():
    if not os.path.exists(_HISTORY_FILE):
        return {}
    try:
        with open(_HISTORY_FILE, 'r') as handle:
            history = json.load(handle)
            return history if isinstance(history, dict) else {}
    except Exception:
        return {}


def _save_history(history):
    try:
        ordered = {}
        for key in sorted(history.keys())[-30:]:
            ordered[key] = history[key]
        with open(_HISTORY_FILE, 'w') as handle:
            json.dump(ordered, handle, indent=2, sort_keys=True)
    except Exception:
        pass


def _compute_sector_rows():
    sector_names = list(SECTOR_INDICES.keys())
    for basket_sector in SECTOR_BASKETS:
        if basket_sector not in sector_names:
            sector_names.append(basket_sector)

    rows = []
    for sector in sector_names:
        close = _get_sector_price_context(sector)
        if close is None or close.dropna().empty:
            continue

        return_1m = _series_return(close, 21)
        return_5d = _series_return(close, 5)
        return_1d = _series_return(close, 1)

        # Return-based momentum score — weighted average of 1d/5d/1m returns
        return_score = (
            _clip(50.0 + return_1d * 10.0, 0.0, 100.0) * 0.2 +
            _clip(50.0 + return_5d * 5.0,  0.0, 100.0) * 0.3 +
            _clip(50.0 + return_1m * 3.0,  0.0, 100.0) * 0.5
        )

        sector_symbols = SECTOR_STOCKS.get(sector) or SECTOR_BASKETS.get(sector) or []
        constituent = _calc_constituent_metrics(sector_symbols) if sector_symbols else {
            'breadth_pct': 50.0,
            'vol_expansion': 1.0,
            'breakout_pct': 0.0,
            'valid_count': 0,
            'total_count': 0,
            'coverage_pct': 0,
            'coverage_ok': False,
            'coverage_reliable': False,
        }

        breadth_pct = constituent.get('breadth_pct', 50.0)
        vol_expansion = constituent.get('vol_expansion', 1.0)
        breakout_pct = constituent.get('breakout_pct', 0.0)
        coverage_ok = constituent.get('coverage_ok', True)
        coverage_reliable = constituent.get('coverage_reliable', True)
        coverage_pct = constituent.get('coverage_pct', 0)
        valid_count = constituent.get('valid_count', 0)
        total_count = constituent.get('total_count', len(sector_symbols))
        trend_strength = _trend_proxy_score(close)

        # Score: momentum 40% + breadth 30% + vol 15% + breakout 10% + trend 5%
        vol_ratio_score = _vol_ratio_to_score(vol_expansion)
        score = (
            return_score    * 0.40 +
            breadth_pct     * 0.30 +
            vol_ratio_score * 0.15 +
            breakout_pct    * 0.10 +
            trend_strength  * 0.05
        )
        score = round(_clip(score, 0.0, 100.0), 1)
        trend_label, trend_icon = _score_to_trend(score)

        rows.append({
            'name': sector,
            'score': score,
            'return_1m': round(return_1m, 2),
            'return_5d': round(return_5d, 2),
            'return_1d': round(return_1d, 2),
            'trend_label': trend_label,
            'trend_icon': trend_icon,
            'breadth_pct': round(breadth_pct, 1),
            'vol_expansion': round(vol_expansion, 2),
            'coverage_ok': coverage_ok,
            'coverage_reliable': coverage_reliable,
            'coverage_pct': coverage_pct,
            'valid_count': valid_count,
            'total_count': total_count,
            'return_score': round(return_score, 1),
            'vol_ratio_score': round(vol_ratio_score, 1),
            'trend_strength': round(trend_strength, 1),
            'breakout_pct': round(breakout_pct, 1),
            'stock_details': constituent.get('stock_details', []),
        })

    rows.sort(key=lambda item: item.get('score', 0.0), reverse=True)
    for index, row in enumerate(rows, start=1):
        row['rank'] = index
    return rows


def _build_flow(scores):
    today = datetime.date.today().isoformat()
    history = _load_history()
    ranked_scores = {row['name']: row['score'] for row in scores}
    history[today] = ranked_scores

    ordered_dates = sorted(history.keys())[-30:]
    trimmed_history = {date_key: history[date_key] for date_key in ordered_dates}
    _save_history(trimmed_history)

    today_top = [row['name'] for row in scores[:3]]
    previous_top = []
    if len(ordered_dates) >= 2:
        yesterday = ordered_dates[-2]
        previous_scores = trimmed_history.get(yesterday) or {}
        previous_top = [name for name, _ in sorted(previous_scores.items(), key=lambda item: item[1], reverse=True)[:3]]

    rising = [name for name in today_top if name not in previous_top]
    holding = [name for name in today_top if name in previous_top]
    falling = [name for name in previous_top if name not in today_top]

    return {
        'rising': rising,
        'falling': falling,
        'holding': holding,
        'history': trimmed_history,
    }


def _refresh_cache():
    import socket as _socket
    _socket.setdefaulttimeout(15)
    scores = _compute_sector_rows()
    flow = _build_flow(scores)
    with _CACHE_LOCK:
        if scores:
            _CACHE['timestamp'] = time.time()
            _CACHE['scores'] = scores
            _CACHE['flow'] = flow
        _CACHE['refreshing'] = False
    return scores, flow


def _background_refresh_rotation():
    try:
        _refresh_cache()
    except Exception:
        with _CACHE_LOCK:
            _CACHE['refreshing'] = False


def _get_cached_state():
    now = time.time()
    with _CACHE_LOCK:
        scores = list(_CACHE.get('scores') or [])
        flow   = _CACHE.get('flow') or {'rising': [], 'falling': [], 'holding': [], 'history': {}}
        fresh  = bool(scores) and now - _CACHE.get('timestamp', 0.0) < _CACHE_TTL
        refreshing = _CACHE.get('refreshing', False)
        if fresh:
            return scores, flow       # fast path
        if not refreshing:
            _CACHE['refreshing'] = True
            t = threading.Thread(target=_background_refresh_rotation, daemon=True)
            t.start()
    return scores, flow               # [] on cold start; stale while refreshing


def get_sector_scores():
    """Return ranked sector momentum scores."""
    scores, _flow = _get_cached_state()
    return list(scores)


# Backward-compatibility alias — notify.py and other callers use this name
get_sector_strength = get_sector_scores


def get_rotation_flow():
    """Return top-3 rotation changes and score history."""
    _scores, flow = _get_cached_state()
    return dict(flow)


def get_money_flow_summary():
    """Return strong/weak sector clusters and rotation changes."""
    scores, flow = _get_cached_state()
    strong = [row['name'] for row in scores[:3]]
    weak = list(reversed([row['name'] for row in scores[-3:]])) if scores else []
    return {
        'strong': strong,
        'weak': weak,
        'rotating_in': list(flow.get('rising') or []),
        'rotating_out': list(flow.get('falling') or []),
    }


def get_sector_rrg(tail=6):
    """Removed — RRG chart disabled. Returns []."""
    return []
