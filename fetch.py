# ─────────────────────────────────────────────────────────────
# fetch.py — all data collection (price, fundamentals, market)
#
# OHLCV priority: Angel One SmartAPI → yfinance (via market_data layer).
# All callers should use get_ohlcv() / get_fundamentals() — never yfinance directly.
# ─────────────────────────────────────────────────────────────

import yfinance as yf
import pandas as pd
import requests
import time
from datetime import datetime, timedelta
from concurrent.futures import ThreadPoolExecutor, as_completed


# ─────────────────────────────────────────────────────────────
# PRICE DATA
# ─────────────────────────────────────────────────────────────

def _fetch_single_price(symbol: str, start: datetime, end: datetime):
    """
    Fetch OHLCV for one symbol via Angel One first, yfinance as fallback.
    Returns (symbol, df_or_None).
    """
    try:
        from market_data import get_candles
        days = max(1, (end - start).days + 1)
        df = get_candles(symbol, interval="1d", days=days)
        if df is not None and not df.empty and len(df) >= 20:
            df = df[['Open', 'High', 'Low', 'Close', 'Volume']].dropna()
            return symbol, df
    except Exception:
        pass

    # Hard fallback: yfinance direct (index symbols, etc.)
    ticker_sym = symbol if symbol.startswith('^') else f"{symbol}.NS"
    try:
        df = yf.Ticker(ticker_sym).history(start=start, end=end, interval='1d')
        df = df[['Open', 'High', 'Low', 'Close', 'Volume']].dropna()
        if not df.empty and len(df) >= 20:
            return symbol, df
    except Exception:
        pass
    return symbol, None


def get_ohlcv(symbols: list, days: int = 450) -> dict:
    """
    Fetch OHLCV for all symbols.

    Routes through market_data.get_ohlcv_bulk() which uses:
      1. Angel One SmartAPI (real-time, accurate)
      2. yfinance batch download (fallback)

    Returns {symbol: DataFrame}. Symbols with <20 bars are excluded.
    """
    try:
        from market_data import get_ohlcv_bulk
        result = get_ohlcv_bulk(symbols, days=days, interval="1d")
        # Filter out symbols with too few bars
        return {s: df for s, df in result.items() if len(df) >= 20}
    except Exception:
        pass

    # Hard fallback: direct parallel yfinance (legacy path)
    end   = datetime.today()
    start = end - timedelta(days=days)
    results = {}
    with ThreadPoolExecutor(max_workers=5) as ex:
        futures = {ex.submit(_fetch_single_price, s, start, end): s for s in symbols}
        for future in as_completed(futures):
            sym, df = future.result()
            if df is not None:
                results[sym] = df
    return results


# ─────────────────────────────────────────────────────────────
# FUNDAMENTAL DATA
# ─────────────────────────────────────────────────────────────

def _compute_roce(ticker_obj):
    """
    ROCE = EBIT / Capital Employed × 100
    Capital Employed = Total Assets − Current Liabilities

    yfinance provides annual financial statements — we take the most recent year.
    """
    try:
        inc = ticker_obj.financials       # Income statement (annual)
        bal = ticker_obj.balance_sheet    # Balance sheet (annual)

        # Try different label variations yfinance uses
        ebit_labels = ['Operating Income', 'EBIT']
        ebit = None
        for label in ebit_labels:
            if label in inc.index:
                ebit = inc.loc[label].iloc[0]
                break

        asset_labels = ['Total Assets']
        liab_labels  = ['Current Liabilities', 'Total Current Liabilities']
        total_assets = None
        cur_liab     = None

        for label in asset_labels:
            if label in bal.index:
                total_assets = bal.loc[label].iloc[0]
                break
        for label in liab_labels:
            if label in bal.index:
                cur_liab = bal.loc[label].iloc[0]
                break

        if ebit is not None and total_assets is not None and cur_liab is not None:
            cap_employed = total_assets - cur_liab
            if cap_employed > 0:
                return round(float(ebit) / float(cap_employed) * 100, 1)
    except Exception:
        pass
    return None


def _compute_roe(ticker_obj):
    """
    ROE = Net Income / Shareholders' Equity x 100, from the annual statements.

    A fallback for the ~1/3 of NSE symbols where yfinance's `info` omits
    `returnOnEquity`. Those omissions are not random -- they cluster in
    smaller, faster-growing names, so leaving them as None would make the
    fundamental arm silently discard exactly the high-growth candidates it
    exists to evaluate.

    Returns None when equity is missing or non-positive: ROE against negative
    net worth is not a meaningful quality signal.
    """
    try:
        inc = ticker_obj.financials
        bal = ticker_obj.balance_sheet
        if inc is None or bal is None or inc.empty or bal.empty:
            return None
    except Exception:
        return None

    def _latest(frame, labels):
        for label in labels:
            if label in frame.index:
                series = frame.loc[label].dropna()
                if not series.empty:
                    return float(series.iloc[0])
        return None

    net_income = _latest(inc, ['Net Income',
                               'Net Income Common Stockholders',
                               'Net Income From Continuing Operation '
                               'Net Minority Interest'])
    equity = _latest(bal, ['Stockholders Equity',
                           'Total Equity Gross Minority Interest',
                           'Common Stock Equity'])

    if net_income is None or equity is None or equity <= 0:
        return None
    return round(net_income / equity * 100, 1)


def _annual_cagr(series, years: int = 3):
    """
    Compound annual growth rate over `years` full years, as a percentage.

    Returns None -- never a number -- whenever a CAGR is mathematically
    undefined or the reported span is wrong:

      * fewer than `years` + 1 reported annual periods
      * first-to-last span is not `years` years (irregular/stub reporting)
      * non-positive starting value: a company that was loss-making at the
        base year has no meaningful compound growth rate, because
        (end / start) ** (1 / n) is not a real number for start < 0
      * non-positive ending value

    A None becomes UNKNOWN -> insufficient_data downstream, which EXCLUDES the
    symbol from the fundamental arm. It is never silently treated as a pass,
    and never counted as a genuine fundamental rejection.
    """
    try:
        s = series.dropna().sort_index()
    except Exception:
        return None

    if len(s) < years + 1:
        return None

    window = s.iloc[-(years + 1):]
    start = float(window.iloc[0])
    end   = float(window.iloc[-1])

    # Reporting dates must actually be `years` apart, so a company with a
    # stub year cannot have a 2-year figure relabelled as a 3-year CAGR.
    try:
        span_days = (window.index[-1] - window.index[0]).days
        if abs(span_days / 365.25 - years) > 0.35:
            return None
    except Exception:
        return None

    if start <= 0 or end <= 0:
        return None

    return round(((end / start) ** (1.0 / years) - 1.0) * 100, 1)


def _compute_growth_cagr(ticker_obj, years: int = 3) -> dict:
    """
    Genuine multi-year revenue and profit CAGR from the annual income
    statement. This is NOT the TTM year-on-year figure that `info` exposes --
    it is compounded across `years` separate audited annual periods.

    Reuses the ticker object already held by the caller, so yfinance serves the
    statement from its per-ticker cache rather than issuing another request.
    """
    out = {'revenue_cagr_%dy' % years: None, 'profit_cagr_%dy' % years: None}
    try:
        inc = ticker_obj.financials
        if inc is None or inc.empty:
            return out
    except Exception:
        return out

    revenue_labels = ['Total Revenue', 'Operating Revenue']
    profit_labels  = ['Net Income',
                      'Net Income Common Stockholders',
                      'Net Income From Continuing Operation Net Minority Interest']

    for key, labels in (('revenue_cagr_%dy' % years, revenue_labels),
                        ('profit_cagr_%dy' % years, profit_labels)):
        for label in labels:
            if label in inc.index:
                out[key] = _annual_cagr(inc.loc[label], years=years)
                break
    return out


def get_fundamentals(symbol: str) -> dict:
    """
    Fetch fundamental metrics for one stock.
    Returns dict with ROE, ROCE, D/E, EPS growth, Revenue growth,
    3-year revenue/profit CAGR, Promoter holding, PE, Market Cap, Sector.

    `revenue_growth` / `eps_growth` are TTM year-on-year (single period).
    `revenue_cagr_3y` / `profit_cagr_3y` are compounded across 4 audited
    annual periods and are NOT interchangeable with the TTM figures.
    Either CAGR is None when it is mathematically undefined -- see
    `_annual_cagr` -- and callers must treat None as unknown, not as zero.

    Note: yfinance's `heldPercentInsiders` is unreliable for Indian stocks.
    Promoter holding data from NSE requires separate scraping (not implemented here).

    `info` and the annual statements are fetched independently. yfinance
    rate-limits `info` far more aggressively than the statements, and a shared
    try/except would discard good statement data whenever `info` was throttled.
    That loss would not be random -- it depends on where in a long run the
    throttle hits -- so it would bias any cohort built from these fields.
    """
    try:
        t = yf.Ticker(f"{symbol}.NS")
    except Exception:
        return {'sector': 'Unknown', 'industry': 'Unknown', 'name': symbol}

    try:
        info = t.info or {}
        info_ok = True
    except Exception:
        info = {}
        info_ok = False

    # Statement-derived: independent of `info`, so still available when it fails.
    roce = _compute_roce(t)
    cagr = _compute_growth_cagr(t)
    roe_computed = _compute_roe(t)

    try:
        # ROE: yfinance returns as decimal (0.25 = 25%) — convert to %
        roe_raw = info.get('returnOnEquity')
        roe     = round(roe_raw * 100, 1) if roe_raw is not None else None

        # `roe` is left exactly as-is because production scoring (main.py,
        # config.min_roe) is calibrated against its current coverage, including
        # its Nones. `roe_effective` adds a statement-derived fallback for the
        # shadow overlay, which must not systematically drop the symbols whose
        # info payload happens to omit returnOnEquity.
        roe_effective = roe if roe is not None else roe_computed

        # D/E: yfinance reports `debtToEquity` as a PERCENTAGE (195.0 = 1.95x),
        # verified against the balance sheet for TCS/RELIANCE/TITAN.
        #
        # `debt_to_equity` is left on the original percentage scale because
        # production screening (main.py, config.max_debt_to_equity) is already
        # calibrated against it; rescaling it here would silently change live
        # screening behaviour. `debt_to_equity_ratio` is the true ratio, added
        # for the shadow overlay whose threshold is expressed as a ratio.
        de = info.get('debtToEquity')
        de_ratio = round(de / 100.0, 4) if de is not None else None

        # Growth figures: yfinance returns as decimal YoY
        eps_g = info.get('earningsGrowth')
        rev_g = info.get('revenueGrowth')
        eps_growth = round(eps_g * 100, 1) if eps_g is not None else None
        rev_growth = round(rev_g * 100, 1) if rev_g is not None else None

        # Promoter holding proxy (unreliable for NSE — shows as % held by insiders)
        prm_raw = info.get('heldPercentInsiders')
        promoter = round(prm_raw * 100, 1) if prm_raw is not None else None

        return {
            'roe':               roe,
            'roe_effective':     roe_effective,
            'roce':              roce,
            'debt_to_equity':    round(de, 2) if de is not None else None,
            'debt_to_equity_ratio': de_ratio,
            'eps_growth':        eps_growth,
            'revenue_growth':    rev_growth,
            'revenue_cagr_3y':   cagr['revenue_cagr_3y'],
            'profit_cagr_3y':    cagr['profit_cagr_3y'],
            'promoter_holding':  promoter,
            'pe':                round(info.get('trailingPE', 0) or 0, 1)
                                 if info_ok else None,
            'market_cap':        info.get('marketCap'),
            'sector':            info.get('sector', 'Unknown'),
            'industry':          info.get('industry', 'Unknown'),
            'name':              info.get('longName', symbol),
        }
    except Exception:
        return {'sector': 'Unknown', 'industry': 'Unknown', 'name': symbol}


def get_all_fundamentals(symbols: list) -> dict:
    """Fetch fundamentals for all symbols in parallel. Returns {symbol: dict}."""
    results = {}

    def _fetch(sym):
        data = get_fundamentals(sym)
        time.sleep(0.1)   # polite rate limit
        return sym, data

    with ThreadPoolExecutor(max_workers=3) as ex:   # slower — avoids rate limiting
        futures = {ex.submit(_fetch, s): s for s in symbols}
        for future in as_completed(futures):
            sym, data = future.result()
            results[sym] = data

    return results


# ─────────────────────────────────────────────────────────────
# MARKET DATA — FII/DII Activity
# ─────────────────────────────────────────────────────────────

def get_fii_dii() -> dict:
    """
    Fetch latest FII/DII net activity from NSE India.

    FII (Foreign Institutional Investors) and DII (Domestic Institutional Investors)
    net figures in crores. Both positive = institutional buying = bullish signal.

    Returns: {'fii_net': float, 'dii_net': float, 'market_mood': str, 'date': str}
    Returns empty-safe dict on failure (screener continues without this data).

    Delegates to nse_data.get_fii_dii() — single HTTP implementation.
    """
    FALLBACK = {'fii_net': 0.0, 'dii_net': 0.0, 'market_mood': 'unknown', 'date': '—'}
    try:
        from nse_data import get_fii_dii as _nse_fii_dii
        d = _nse_fii_dii()
        if not d.get('available'):
            return FALLBACK
        # Map nse_data signal → legacy market_mood string callers expect
        _signal_map = {
            'BOTH_BUYING':    'bullish',
            'FII_BUYING':     'FII buying / DII selling',
            'DII_SUPPORTING': 'FII selling / DII buying',
            'BOTH_SELLING':   'bearish',
            'FII_SELLING':    'FII selling / DII buying',
            'MIXED':          'mixed',
        }
        mood = _signal_map.get(d.get('signal', ''), d.get('signal', 'unknown').lower())
        return {
            'fii_net':     d['fii_net'],
            'dii_net':     d['dii_net'],
            'market_mood': mood,
            'date':        d.get('date', '—'),
        }
    except Exception:
        return FALLBACK

    except Exception:
        return FALLBACK


# ─────────────────────────────────────────────────────────────
# TRADINGVIEW RECOMMENDATION
# ─────────────────────────────────────────────────────────────

def tv_recommendation(symbol: str) -> dict:
    """
    Get TradingView's aggregated technical recommendation for an NSE stock.
    Cross-validates our own scoring — 26 indicators polled by TradingView.
    Returns {'rec': 'BUY'/'SELL'/'NEUTRAL', 'buy': int, 'sell': int, 'neutral': int}
    """
    try:
        from tradingview_ta import TA_Handler, Interval
        handler = TA_Handler(
            symbol=symbol,
            screener='india',
            exchange='NSE',
            interval=Interval.INTERVAL_1_DAY,
        )
        a = handler.get_analysis()
        return {
            'rec':     a.summary.get('RECOMMENDATION', 'NEUTRAL'),
            'buy':     a.summary.get('BUY', 0),
            'sell':    a.summary.get('SELL', 0),
            'neutral': a.summary.get('NEUTRAL', 0),
        }
    except Exception:
        return {'rec': 'N/A', 'buy': 0, 'sell': 0, 'neutral': 0}


def tv_batch(symbols: list) -> dict:
    """Fetch TradingView recommendations for multiple symbols in parallel."""
    results = {}

    def _fetch(sym):
        return sym, tv_recommendation(sym)

    with ThreadPoolExecutor(max_workers=8) as ex:
        for sym, data in ex.map(_fetch, symbols):
            results[sym] = data

    return results
