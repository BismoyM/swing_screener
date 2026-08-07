#!/usr/bin/env python3
"""sector_rotation.py — sector momentum and rotation tracker for NSE."""

import datetime
import json
import os
import time
import io
from contextlib import redirect_stderr, redirect_stdout

import pandas as pd
import yfinance as yf

SECTOR_INDICES = {
    'IT':                  '^CNXIT',
    'Bank':                '^NSEBANK',
    'Financial Services':  '^CNXFIN',
    'FMCG':                '^CNXFMCG',
    'Pharma':              '^CNXPHARMA',
    'Healthcare':          '^CNXHEALTH',
    'Auto':                '^CNXAUTO',
    'Metal':               '^CNXMETAL',
    'Realty':              '^CNXREALTY',
    'PSU Bank':            '^CNXPSUBANK',
    'Energy':              '^CNXENERGY',
    'Oil & Gas':           'NIFTYOG.NS',
    'Media':               '^CNXMEDIA',
    'Consumer Durables':   '^CNXCONSDURABLES',
    'Capital Goods':       '^CNXCAP',
    'Infrastructure':      '^CNXINFRA',
    'Commodities':         '^CNXCOMMODITY',
    'Services':            '^CNXSERVICE',
    'PSE':                 '^CNXPSE',
    'CPSE':                'CPSE.NS',
}

SECTOR_BASKETS = {
    'Defence':             ['HAL', 'BEL', 'BEML', 'MTAR', 'DATAPATT', 'ASTRALMWV', 'COCHINSHIP', 'MAZDOCK'],
    'Railways':            ['IRFC', 'RVNL', 'TITAGARH', 'TEXRAIL', 'IRCTC', 'IRCON', 'RITES'],
    'Oil & Gas':           ['RELIANCE', 'ONGC', 'IOC', 'BPCL', 'HINDPETRO', 'GAIL'],
    'Capital Goods':       ['ABB', 'SIEMENS', 'BHEL', 'CUMMINSIND', 'THERMAX', 'VOLTAMP', 'KEC'],
    'Infrastructure':      ['LT', 'KEC', 'NBCC', 'KNRCON', 'IRB', 'PNCINFRA', 'GMRPOWER'],
    'Consumer Durables':   ['VOLTAS', 'WHIRLPOOL', 'HAVELLS', 'DIXON', 'BLUESTARCO', 'CROMPTON'],
    'Commodities':         ['ITC', 'RELIANCE', 'TATASTEEL', 'HINDALCO', 'ONGC', 'UPL'],
    'Services':            ['ADANIPORTS', 'INDIGO', 'ZOMATO', 'IRCTC', 'EIHOTEL', 'ECLERX'],
    'PSE':                 ['ONGC', 'NTPC', 'COALINDIA', 'POWERGRID', 'BEL', 'CONCOR'],
    'CPSE':                ['ONGC', 'NTPC', 'COALINDIA', 'OIL', 'NHPC', 'NBCC'],
}

SECTOR_STOCKS = {
    'Defence':             ['HAL', 'BEL', 'BEML', 'MTAR', 'DATAPATT', 'ASTRALMWV', 'APOLLOMICRO', 'COCHINSHIP', 'MAZDOCK', 'DPWHL'],
    'Railways':            ['IRFC', 'RVNL', 'TITAGARH', 'TEXRAIL', 'IRCTC', 'IRCON', 'RITES', 'WABCOINDIA'],
    'IT':                  ['TCS', 'INFY', 'WIPRO', 'HCLTECH', 'TECHM', 'LTIM', 'MPHASIS', 'COFORGE', 'PERSISTENT', 'KPITTECH'],
    'Auto':                ['MARUTI', 'TVSMOTOR', 'BAJAJ-AUTO', 'HEROMOTOCO', 'M&M', 'EICHERMOT', 'ASHOKLEY', 'BALKRISIND'],
    'Bank':                ['HDFCBANK', 'ICICIBANK', 'KOTAKBANK', 'SBIN', 'AXISBANK', 'INDUSINDBK', 'FEDERALBNK', 'AUBANK'],
    'Financial Services':  ['BAJFINANCE', 'BAJAJFINSV', 'CHOLAFIN', 'SHRIRAMFIN', 'LICHSGFIN', 'MUTHOOTFIN', 'JIOFIN', 'SBICARD'],
    'Pharma':              ['SUNPHARMA', 'DRREDDY', 'CIPLA', 'DIVISLAB', 'BIOCON', 'ALKEM', 'TORNTPHARM', 'AUROPHARMA'],
    'Healthcare':          ['MAXHEALTH', 'APOLLOHOSP', 'FORTIS', 'ASTERDM', 'NARAYANA', 'KIMS', 'MEDANTA'],
    'Metal':               ['TATASTEEL', 'JSWSTEEL', 'HINDALCO', 'VEDL', 'SAIL', 'HINDCOPPER', 'NATIONALUM', 'APLAPOLLO'],
    'FMCG':                ['HINDUNILVR', 'ITC', 'NESTLEIND', 'BRITANNIA', 'DABUR', 'MARICO', 'COLPAL', 'GODREJCP'],
    'Realty':              ['DLF', 'GODREJPROP', 'OBEROIRLTY', 'PRESTIGE', 'BRIGADE', 'PHOENIXLTD', 'MAHLIFE'],
    'Capital Goods':       ['ABB', 'SIEMENS', 'BHEL', 'CUMMINSIND', 'THERMAX', 'KEC', 'VOLTAS', 'HAVELLS'],
    'PSU Bank':            ['SBIN', 'BANKBARODA', 'PNB', 'CANBK', 'UNIONBANK', 'INDIANB', 'MAHABANK'],
    'Energy':              ['RELIANCE', 'ONGC', 'NTPC', 'POWERGRID', 'ADANIGREEN', 'TATAPOWER', 'CESC'],
    'Oil & Gas':           ['RELIANCE', 'ONGC', 'IOC', 'BPCL', 'HINDPETRO', 'GAIL', 'OIL'],
    'Infrastructure':      ['LT', 'KEC', 'NBCC', 'KNRCON', 'IRB', 'PNCINFRA', 'GMRPOWER'],
    'Media':               ['SUNTV', 'ZEEL', 'NETWORK18', 'PVRINOX', 'SAREGAMA'],
    'Consumer Durables':   ['VOLTAS', 'WHIRLPOOL', 'HAVELLS', 'DIXON', 'BLUESTARCO', 'CROMPTON'],
    'Commodities':         ['ITC', 'RELIANCE', 'TATASTEEL', 'HINDALCO', 'ONGC', 'UPL'],
    'Services':            ['ADANIPORTS', 'INDIGO', 'ZOMATO', 'IRCTC', 'EIHOTEL', 'ECLERX'],
    'PSE':                 ['ONGC', 'NTPC', 'COALINDIA', 'POWERGRID', 'BEL', 'CONCOR'],
    'CPSE':                ['ONGC', 'NTPC', 'COALINDIA', 'OIL', 'NHPC', 'NBCC'],
}

_HISTORY_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'sector_rotation_history.json')
_CACHE_TTL = 600
_CACHE = {
    'timestamp': 0.0,
    'scores': [],
    'flow': {'rising': [], 'falling': [], 'holding': [], 'history': {}},
}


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
                df.columns = df.columns.get_level_values(-1)
            return _normalize_index(df)
        df = raw[ticker].copy()
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(-1)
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
    close = close.dropna()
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


def _rrg_quadrant(rs_ratio, rs_momentum):
    if rs_ratio >= 100 and rs_momentum >= 100:
        return 'Leading'
    if rs_ratio >= 100 and rs_momentum < 100:
        return 'Weakening'
    if rs_ratio < 100 and rs_momentum < 100:
        return 'Lagging'
    return 'Improving'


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
                df.columns = df.columns.get_level_values(-1)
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

    try:
        from market_data import get_ohlcv_bulk
        days = int(period.rstrip('d')) if period.endswith('d') else 400
        result = get_ohlcv_bulk(symbols, days=days, interval='1d')
        if result:
            # Normalise index for any returned DataFrames
            return {s: _normalize_index(df.dropna(subset=['Close'])) for s, df in result.items() if df is not None and not df.empty}
    except Exception:
        pass

    # Fallback: yfinance batch
    tickers = [symbol + '.NS' for symbol in symbols]
    try:
        raw = _quiet_download(
            tickers,
            period=period,
            interval='1d',
            auto_adjust=True,
            progress=False,
            group_by='ticker',
            threads=True,
        )
    except Exception:
        return {}

    single = len(tickers) == 1
    data = {}
    for ticker, symbol in zip(tickers, symbols):
        df = _get_frame_from_raw(raw, ticker, single)
        if df is None or df.empty:
            continue
        try:
            df = df.dropna(subset=['Close'])
        except Exception:
            continue
        if df is not None and not df.empty:
            data[symbol] = df
    return data


def compute_rrg(prices, benchmark, period=14, tail=6):
    """Return RRG points for price columns vs benchmark close series."""
    results = []
    if prices is None or prices.empty or benchmark is None or benchmark.dropna().empty:
        return results

    benchmark = benchmark.dropna()
    benchmark = _normalize_index(benchmark)
    for symbol in prices.columns:
        try:
            px = _normalize_index(prices[symbol].dropna())
            if px.empty:
                continue

            bm = benchmark.reindex(px.index).dropna()
            px = px.reindex(bm.index).dropna()
            bm = bm.reindex(px.index).dropna()
            if px.empty or bm.empty:
                continue

            rs = px / bm
            rs_mean = rs.rolling(period).mean()
            rs_ratio = 100.0 * rs / rs_mean.replace(0, pd.NA)
            rs_momentum = 100.0 * rs_ratio / rs_ratio.shift(period).replace(0, pd.NA)

            frame = pd.DataFrame({
                'rs_ratio': rs_ratio,
                'rs_momentum': rs_momentum,
            }).dropna()
            if frame.empty:
                continue

            trail_points = []
            for _, row in frame.tail(max(2, int(tail))).iterrows():
                trail_points.append({
                    'rs_ratio': round(_safe_float(row['rs_ratio'], 100.0), 2),
                    'rs_momentum': round(_safe_float(row['rs_momentum'], 100.0), 2),
                })

            if not trail_points:
                continue

            latest = trail_points[-1]
            results.append({
                'symbol': symbol,
                'rs_ratio': latest['rs_ratio'],
                'rs_momentum': latest['rs_momentum'],
                'trail': trail_points,
                'quadrant': _rrg_quadrant(latest['rs_ratio'], latest['rs_momentum']),
            })
        except Exception:
            continue

    return results


def _get_nifty_returns():
    df = _download_single_series('^NSEI')
    close = df.get('Close') if not df.empty else None
    return {
        'return_1m': _series_return(close, 21) if close is not None else 0.0,
        'return_5d': _series_return(close, 5) if close is not None else 0.0,
        'return_1d': _series_return(close, 1) if close is not None else 0.0,
    }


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

    for symbol in symbols:
        df = data.get(symbol)
        if df is None or len(df) < 25:
            continue
        try:
            close = df['Close'].dropna()
            volume = df['Volume'].fillna(0) if 'Volume' in df else pd.Series(dtype='float64')
            if len(close) < 25:
                continue
            ema20 = close.ewm(span=20, adjust=False).mean().iloc[-1]
            above_ema20 = _safe_float(close.iloc[-1], 0.0) >= _safe_float(ema20, 0.0)
            breadth_hits += 1 if above_ema20 else 0

            avg_5 = _safe_float(volume.tail(5).mean(), 0.0)
            avg_20 = _safe_float(volume.tail(20).mean(), 0.0)
            vol_ratios.append(avg_5 / avg_20 if avg_20 > 0 else 1.0)

            high_52w = _safe_float(close.tail(252).max(), 0.0)
            breakout_hits += 1 if high_52w > 0 and _safe_float(close.iloc[-1], 0.0) >= high_52w * 0.95 else 0
            valid += 1
        except Exception:
            continue

    if valid == 0:
        return {
            'breadth_pct': 50.0,
            'vol_expansion': 1.0,
            'breakout_pct': 0.0,
            'valid_count': 0,
            'close_frames': data,
        }

    return {
        'breadth_pct': round((breadth_hits / float(valid)) * 100.0, 1),
        'vol_expansion': round(sum(vol_ratios) / float(len(vol_ratios or [1.0])), 2),
        'breakout_pct': round((breakout_hits / float(valid)) * 100.0, 1),
        'valid_count': valid,
        'close_frames': data,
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
    df = _download_single_series('^NSEI', period=period)
    if df.empty or 'Close' not in df:
        return pd.Series(dtype='float64')
    return df['Close'].dropna()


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
    nifty = _get_nifty_returns()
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
        rs_score = _clip(50.0 + (return_1m - nifty['return_1m']) * 5.0, 0.0, 100.0)

        sector_symbols = SECTOR_STOCKS.get(sector) or SECTOR_BASKETS.get(sector) or []
        constituent = _calc_constituent_metrics(sector_symbols) if sector_symbols else {
            'breadth_pct': 50.0,
            'vol_expansion': 1.0,
            'breakout_pct': 0.0,
            'valid_count': 0,
        }

        breadth_pct = constituent.get('breadth_pct', 50.0)
        vol_expansion = constituent.get('vol_expansion', 1.0)
        breakout_pct = constituent.get('breakout_pct', 0.0)
        trend_strength = _trend_proxy_score(close)

        score = (
            rs_score * 0.40 +
            breadth_pct * 0.20 +
            _vol_ratio_to_score(vol_expansion) * 0.15 +
            breakout_pct * 0.10 +
            trend_strength * 0.10 +
            50.0 * 0.05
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
        })

    rows.sort(key=lambda item: (item.get('score', 0.0), item.get('return_1m', 0.0)), reverse=True)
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
    scores = _compute_sector_rows()
    flow = _build_flow(scores)
    _CACHE['timestamp'] = time.time()
    _CACHE['scores'] = scores
    _CACHE['flow'] = flow
    return scores, flow


def _get_cached_state():
    fresh = time.time() - _CACHE.get('timestamp', 0.0) < _CACHE_TTL
    if fresh and _CACHE.get('scores'):
        return _CACHE['scores'], _CACHE['flow']
    return _refresh_cache()


def get_sector_scores():
    """Return ranked sector momentum scores."""
    scores, _flow = _get_cached_state()
    return list(scores)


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
    """Return RRG points for sectors vs Nifty."""
    benchmark = _get_benchmark_close(period='80d')
    if benchmark.empty:
        return []

    sector_names = []
    for sector in list(SECTOR_INDICES.keys()) + list(SECTOR_BASKETS.keys()):
        if sector not in sector_names:
            sector_names.append(sector)

    price_map = {}
    for sector in sector_names:
        close = _get_sector_price_context(sector, period='80d')
        if close is None or close.dropna().empty:
            continue
        aligned = close.reindex(benchmark.index).dropna()
        if aligned.empty:
            continue
        price_map[sector] = aligned

    if not price_map:
        return []

    prices = pd.DataFrame(price_map).sort_index()
    return compute_rrg(prices, benchmark, tail=tail)
