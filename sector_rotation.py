"""
sector_rotation.py — Nifty sector momentum using NSE index tickers.

Downloads 3-month daily data for 8 Nifty sector indices, computes
1-month and 3-month returns, classifies each sector as ↑↑/↑/→/↓/↓↓.

Usage:
    from sector_rotation import get_sector_strength
    sectors = get_sector_strength()
    # -> [{'name': 'IT', 'return_1m': 8.2, 'return_3m': 15.1,
    #       'trend': '↑↑', 'color': '#27ae60'}, ...]
"""

SECTOR_INDICES = {
    'IT':      '^CNXIT',
    'Banks':   '^NSEBANK',
    'Pharma':  '^CNXPHARMA',
    'Auto':    '^CNXAUTO',
    'FMCG':    '^CNXFMCG',
    'Metals':  '^CNXMETAL',
    'Realty':  '^CNXREALTY',
    'Energy':  '^CNXENERGY',
}

# Thresholds (1-month return %)
_TREND_LEVELS = [
    (5.0,           '↑↑', '#27ae60'),
    (2.0,           '↑',  '#2ecc71'),
    (-2.0,          '→',  '#7f8c8d'),
    (-5.0,          '↓',  '#e67e22'),
    (float('-inf'), '↓↓', '#e74c3c'),
]


def _classify(ret_1m):
    for threshold, label, color in _TREND_LEVELS:
        if ret_1m >= threshold:
            return label, color
    return '↓↓', '#e74c3c'


def get_sector_strength():
    """
    Return list of sector dicts sorted by 1-month return descending.
    Returns empty list on network failure or if yfinance is not installed.

    Each dict: name, return_1m, return_3m, trend, color
    """
    try:
        import yfinance as yf
    except ImportError:
        return []

    tickers = list(SECTOR_INDICES.values())
    results = []

    try:
        if len(tickers) == 1:
            raw = yf.download(tickers[0], period='3mo', interval='1d',
                              auto_adjust=True, progress=False)
            downloads = {tickers[0]: raw}
        else:
            raw = yf.download(tickers, period='3mo', interval='1d',
                              auto_adjust=True, progress=False, group_by='ticker')
            downloads = raw

        for name, ticker in SECTOR_INDICES.items():
            try:
                if len(tickers) > 1:
                    close = downloads[ticker]['Close'].dropna()
                else:
                    close = downloads['Close'].dropna()

                if len(close) < 21:
                    continue

                ret_1m = float((close.iloc[-1] / close.iloc[-21] - 1) * 100)
                ret_3m = float((close.iloc[-1] / close.iloc[0]  - 1) * 100)
                trend, color = _classify(ret_1m)

                results.append({
                    'name':      name,
                    'return_1m': round(ret_1m, 1),
                    'return_3m': round(ret_3m, 1),
                    'trend':     trend,
                    'color':     color,
                })
            except Exception:
                continue

    except Exception:
        return []

    return sorted(results, key=lambda x: x['return_1m'], reverse=True)
