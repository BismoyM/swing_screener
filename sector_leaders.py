#!/usr/bin/env python3
"""sector_leaders.py — sector leadership analytics for NSE market intelligence."""

import time
import io
from contextlib import redirect_stderr, redirect_stdout

import pandas as pd
import yfinance as yf

SECTOR_STOCKS = {
    'Defence':      ['HAL', 'BEL', 'BEML', 'MTAR', 'DATAPATT', 'ASTRALMWV', 'APOLLOMICRO', 'COCHINSHIP', 'MAZDOCK', 'DPWHL'],
    'Railways':     ['IRFC', 'RVNL', 'TITAGARH', 'TEXRAIL', 'IRCTC', 'IRCON', 'RITES', 'WABCOINDIA'],
    'IT':           ['TCS', 'INFY', 'WIPRO', 'HCLTECH', 'TECHM', 'LTIM', 'MPHASIS', 'COFORGE', 'PERSISTENT', 'KPITTECH'],
    'Auto':         ['MARUTI', 'TVSMOTOR', 'BAJAJ-AUTO', 'HEROMOTOCO', 'M&M', 'EICHERMOT', 'ASHOKLEY', 'BALKRISIND'],
    'Bank':         ['HDFCBANK', 'ICICIBANK', 'KOTAKBANK', 'SBIN', 'AXISBANK', 'INDUSINDBK', 'FEDERALBNK', 'AUBANK'],
    'Pharma':       ['SUNPHARMA', 'DRREDDY', 'CIPLA', 'DIVISLAB', 'BIOCON', 'ALKEM', 'TORNTPHARM', 'AUROPHARMA'],
    'Metal':        ['TATASTEEL', 'JSWSTEEL', 'HINDALCO', 'VEDL', 'SAIL', 'HINDCOPPER', 'NATIONALUM', 'APLAPOLLO'],
    'FMCG':         ['HINDUNILVR', 'ITC', 'NESTLEIND', 'BRITANNIA', 'DABUR', 'MARICO', 'COLPAL', 'GODREJCP'],
    'Realty':       ['DLF', 'GODREJPROP', 'OBEROIRLTY', 'PRESTIGE', 'BRIGADE', 'PHOENIXLTD', 'MAHLIFE'],
    'Capital Goods':['ABB', 'SIEMENS', 'BHEL', 'CUMMINSIND', 'THERMAX', 'KEC', 'VOLTAS', 'HAVELLS'],
    'PSU Bank':     ['SBIN', 'BANKBARODA', 'PNB', 'CANBK', 'UNIONBANK', 'INDIANB', 'MAHABANK'],
    'Energy':       ['RELIANCE', 'ONGC', 'NTPC', 'POWERGRID', 'ADANIGREEN', 'TATAPOWER', 'CESC'],
}

_CACHE_TTL = 600
_CACHE = {
    'timestamp': 0.0,
    'nifty_1m_return': 0.0,
    'leaders_by_sector': {},
}


# ── Helpers ──────────────────────────────────────────────────────────────────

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




def _quiet_download(*args, **kwargs):
    try:
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            return yf.download(*args, **kwargs)
    except Exception:
        return pd.DataFrame()

def _get_history_frame(raw, ticker, single):
    try:
        if single:
            df = raw.copy()
            if isinstance(df.columns, pd.MultiIndex):
                df.columns = df.columns.get_level_values(-1)
            return df
        df = raw[ticker].copy()
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(-1)
        return df
    except Exception:
        return pd.DataFrame()


def _series_return(series, lookback):
    if series is None:
        return 0.0
    series = series.dropna()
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


def _adx(df, period=14):
    try:
        high = df['High']
        low = df['Low']
        close = df['Close']
        prev_high = high.shift(1)
        prev_low = low.shift(1)
        prev_close = close.shift(1)

        plus_dm = (high - prev_high).where((high - prev_high) > (prev_low - low), 0.0)
        plus_dm = plus_dm.where(plus_dm > 0, 0.0)
        minus_dm = (prev_low - low).where((prev_low - low) > (high - prev_high), 0.0)
        minus_dm = minus_dm.where(minus_dm > 0, 0.0)

        tr = pd.concat([
            (high - low),
            (high - prev_close).abs(),
            (low - prev_close).abs(),
        ], axis=1).max(axis=1)

        atr = tr.ewm(alpha=1.0 / period, adjust=False, min_periods=period).mean()
        plus_di = 100 * plus_dm.ewm(alpha=1.0 / period, adjust=False, min_periods=period).mean() / atr.replace(0, pd.NA)
        minus_di = 100 * minus_dm.ewm(alpha=1.0 / period, adjust=False, min_periods=period).mean() / atr.replace(0, pd.NA)
        dx = ((plus_di - minus_di).abs() / (plus_di + minus_di).replace(0, pd.NA)) * 100
        adx = dx.ewm(alpha=1.0 / period, adjust=False, min_periods=period).mean()
        return _safe_float(adx.dropna().iloc[-1], None)
    except Exception:
        return None


def _calc_momentum_score(rsi_value, adx_value, ret_1m):
    rsi_score = _clip((_safe_float(rsi_value, 50.0) - 30.0) / 40.0 * 100.0, 0.0, 100.0)
    adx_score = _clip(_safe_float(adx_value, 20.0) / 40.0 * 100.0, 0.0, 100.0)
    ret_score = _clip(50.0 + ret_1m * 5.0, 0.0, 100.0)
    return round(rsi_score * 0.35 + adx_score * 0.30 + ret_score * 0.35, 1)


def _calc_momentum_score_for_slice(df):
    if df is None or len(df) < 25:
        return 50.0
    close = df['Close'].dropna()
    ret_1m = _series_return(close, min(21, max(len(close) - 2, 1)))
    return _calc_momentum_score(_rsi(close), _adx(df), ret_1m)


def _download_sector_data(symbols, period='380d'):
    """Download daily OHLCV for sector stocks. Angel One first, yfinance fallback."""
    if not symbols:
        return {}

    # 1. Try via market_data (Angel One → yfinance)
    try:
        from market_data import get_ohlcv_bulk
        days = int(period.rstrip('d')) if period.endswith('d') else 400
        result = get_ohlcv_bulk(symbols, days=days, interval='1d')
        if result:
            clean = {}
            for s, df in result.items():
                if df is None or df.empty:
                    continue
                try:
                    df = df.dropna(subset=['Close', 'High', 'Low'])
                except Exception:
                    pass
                if df is not None and not df.empty:
                    clean[s] = df
            if clean:
                return clean
    except Exception:
        pass

    # 2. Fallback: yfinance batch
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
        df = _get_history_frame(raw, ticker, single)
        if df is None or df.empty:
            continue
        try:
            df = df.dropna(subset=['Close', 'High', 'Low'])
        except Exception:
            continue
        if df is None or df.empty:
            continue
        data[symbol] = df
    return data


def _get_nifty_1m_return():
    """1-month Nifty return. Angel One → yfinance fallback."""
    try:
        from market_data import get_candles
        df = get_candles('^NSEI', interval='1d', days=130)
        if df is not None and not df.empty:
            return _series_return(df['Close'], 21)
    except Exception:
        pass
    try:
        df = _quiet_download('^NSEI', period='120d', interval='1d', auto_adjust=True, progress=False)
        close = df.get('Close')
        if close is None or close.dropna().empty:
            return 0.0
        return _series_return(close, 21)
    except Exception:
        return 0.0


def _build_sector_metrics(sector, symbols, nifty_1m_return):
    sector_data = _download_sector_data(symbols)
    if not sector_data:
        return []

    metrics = []
    for symbol in symbols:
        df = sector_data.get(symbol)
        if df is None or len(df) < 30:
            continue

        try:
            close = df['Close'].dropna()
            volume = df['Volume'].fillna(0)
            if len(close) < 25:
                continue

            ret_1m = _series_return(close, 21)
            rs_diff = ret_1m - nifty_1m_return
            rs_score = round(_clip(50.0 + rs_diff * 5.0, 0.0, 100.0), 1)

            rsi_value = _rsi(close)
            adx_value = _adx(df)
            momentum_score = _calc_momentum_score(rsi_value, adx_value, ret_1m)
            prev_momentum_score = _calc_momentum_score_for_slice(df.iloc[:-5]) if len(df) > 30 else momentum_score

            avg_5 = _safe_float(volume.tail(5).mean(), 0.0)
            avg_20 = _safe_float(volume.tail(20).mean(), 0.0)
            vol_ratio = round(avg_5 / avg_20, 2) if avg_20 > 0 else 1.0

            high_52w = _safe_float(close.tail(252).max(), 0.0)
            last_close = _safe_float(close.iloc[-1], 0.0)
            ema20 = _safe_float(_ema(close, 20).iloc[-1], 0.0)
            near_52w_high = bool(high_52w > 0 and last_close >= high_52w * 0.95)
            above_ema20 = bool(ema20 > 0 and last_close >= ema20)

            metrics.append({
                'symbol': symbol,
                'sector': sector,
                'rs_score': rs_score,
                'momentum_score': momentum_score,
                'prev_momentum_score': round(prev_momentum_score, 1),
                'vol_ratio': vol_ratio,
                'near_52w_high': near_52w_high,
                'above_ema20': above_ema20,
            })
        except Exception:
            continue

    if not metrics:
        return []

    metrics.sort(key=lambda row: (row['momentum_score'], row['rs_score']), reverse=True)
    total = len(metrics)
    leader_cutoff = max(1, int(round(total * 0.4)))

    for index, row in enumerate(metrics, start=1):
        percentile = float(index) / float(total)
        improved = row['momentum_score'] - row.get('prev_momentum_score', row['momentum_score'])
        row['sector_rank'] = index
        row['is_leader'] = index <= leader_cutoff
        row['is_emerging'] = (not row['is_leader']) and 0.40 < percentile <= 0.70 and improved > 15.0
        row.pop('prev_momentum_score', None)

    return metrics


def _build_cache():
    nifty_1m_return = _get_nifty_1m_return()
    leaders_by_sector = {}
    for sector, symbols in SECTOR_STOCKS.items():
        try:
            leaders_by_sector[sector] = _build_sector_metrics(sector, symbols, nifty_1m_return)
        except Exception:
            leaders_by_sector[sector] = []

    _CACHE['timestamp'] = time.time()
    _CACHE['nifty_1m_return'] = nifty_1m_return
    _CACHE['leaders_by_sector'] = leaders_by_sector
    return leaders_by_sector


def _get_cached_leaders():
    fresh = time.time() - _CACHE.get('timestamp', 0.0) < _CACHE_TTL
    leaders_by_sector = _CACHE.get('leaders_by_sector') or {}
    if fresh and leaders_by_sector:
        return leaders_by_sector
    return _build_cache()


# ── Public API ────────────────────────────────────────────────────────────────

def get_sector_leaders(sector, top_n=5):
    """Return top leaders + emerging names for a sector."""
    leaders_by_sector = _get_cached_leaders()
    rows = list(leaders_by_sector.get(sector) or [])
    if not rows:
        return []

    ranked = []
    leaders = [row for row in rows if row.get('is_leader')]
    emerging = [row for row in rows if row.get('is_emerging')]
    others = [row for row in rows if not row.get('is_leader') and not row.get('is_emerging')]

    for row in leaders + emerging + others:
        ranked.append({
            'symbol': row['symbol'],
            'sector_rank': row['sector_rank'],
            'rs_score': row['rs_score'],
            'momentum_score': row['momentum_score'],
            'vol_ratio': row['vol_ratio'],
            'near_52w_high': row['near_52w_high'],
            'above_ema20': row['above_ema20'],
            'is_leader': row['is_leader'],
            'is_emerging': row['is_emerging'],
        })

    return ranked[:max(0, int(top_n))]


def get_all_sector_leaders(top_n=5):
    """Return leaders for every sector."""
    result = {}
    leaders_by_sector = _get_cached_leaders()
    for sector in SECTOR_STOCKS:
        rows = leaders_by_sector.get(sector) or []
        if not rows:
            result[sector] = []
            continue
        result[sector] = get_sector_leaders(sector, top_n=top_n)
    return result


def get_stock_sector_context(symbol):
    """Return sector context for a single stock symbol."""
    if not symbol:
        return {}

    symbol = str(symbol).upper().replace('.NS', '')
    leaders_by_sector = _get_cached_leaders()

    for sector, rows in leaders_by_sector.items():
        for row in rows:
            if row.get('symbol') != symbol:
                continue
            sector_total = len(rows)
            sector_score = None
            try:
                from sector_rotation import get_sector_scores
                score_map = {item.get('name'): item.get('score') for item in get_sector_scores()}
                sector_score = score_map.get(sector)
            except Exception:
                sector_score = None

            return {
                'sector': sector,
                'sector_rank': row.get('sector_rank'),
                'sector_total': sector_total,
                'industry_rank': row.get('sector_rank'),
                'sector_momentum_score': sector_score,
                'leader_rank': row.get('sector_rank') if row.get('is_leader') else None,
                'rs_score': row.get('rs_score'),
                'is_leader': row.get('is_leader', False),
                'is_emerging': row.get('is_emerging', False),
            }

    return {}


def get_stock_rrg(sector, tail=6):
    """Return RRG points for stocks within a sector vs Nifty."""
    symbols = SECTOR_STOCKS.get(sector) or []
    if not symbols:
        return []

    try:
        from sector_rotation import _get_benchmark_close, compute_rrg
    except Exception:
        return []

    try:
        benchmark = _get_benchmark_close(period='80d')
        if benchmark is None or benchmark.dropna().empty:
            return []
    except Exception:
        return []

    data = _download_sector_data(symbols, period='80d')
    if not data:
        return []

    prices = {}
    for symbol in symbols:
        df = data.get(symbol)
        if df is None or df.empty or 'Close' not in df:
            continue
        close = df['Close'].dropna()
        if close.empty:
            continue
        prices[symbol] = close

    if not prices:
        return []

    frame = pd.DataFrame(prices).sort_index()
    return compute_rrg(frame, benchmark, tail=tail)
