# ─────────────────────────────────────────────────────────────
# screener_in.py — scrape screener.in for Indian stock fundamentals
# Provides: quarterly P&L, promoter holding, ROCE, market cap
# No API key needed — public HTML scraping
# ─────────────────────────────────────────────────────────────

import re
import time
import requests
import concurrent.futures
from bs4 import BeautifulSoup

_SESSION = None

def _get_session() -> requests.Session:
    global _SESSION
    if _SESSION is None:
        _SESSION = requests.Session()
        _SESSION.headers.update({
            'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) '
                          'AppleWebKit/537.36 (KHTML, like Gecko) '
                          'Chrome/120.0.0.0 Safari/537.36',
            'Accept': 'text/html,application/xhtml+xml',
            'Referer': 'https://www.screener.in',
        })
    return _SESSION


def _parse_num(s: str):
    """Parse '1,384' or '22.8%' or '342' to float. Returns None on failure."""
    if not s:
        return None
    s = s.strip().replace(',', '').replace('%', '').replace('₹', '').replace('Cr', '').strip()
    try:
        return float(s)
    except (ValueError, TypeError):
        return None


def _parse_meta(soup) -> dict:
    """
    Extract quick facts from the <meta name="description"> tag.
    Example: 'Mkt Cap: 15,683 Crore · Revenue: 1,384 Cr · Profit: 342 Cr
              · Stock is trading at 9.34 times its book value
              · Promoter Holding: 22.8%'
    """
    out = {}
    meta = soup.find('meta', attrs={'name': 'description'})
    if not meta:
        return out
    text = meta.get('content', '')

    for pattern, key in [
        (r'Mkt Cap:\s*([\d,]+)\s*Crore', 'market_cap_cr'),
        (r'Revenue:\s*([\d,]+)\s*Cr',    'revenue_cr'),
        (r'Profit:\s*([\d,]+)\s*Cr',     'profit_cr'),
        (r'([\d.]+)\s*times its book',   'pb'),
        (r'Promoter Holding:\s*([\d.]+)%','promoter_pct'),
    ]:
        m = re.search(pattern, text)
        if m:
            out[key] = _parse_num(m.group(1))

    if 'decreased' in text:
        out['promoter_trend'] = 'DECREASING'
    elif 'increased' in text:
        out['promoter_trend'] = 'INCREASING'
    else:
        out['promoter_trend'] = 'STABLE'

    return out


def _parse_quarterly(soup) -> list:
    """
    Parse the quarterly results table (section#quarters).
    Returns list of dicts [{quarter, sales, profit, eps, opm_pct}, ...] newest first.
    """
    results = []
    sec = soup.find('section', id='quarters')
    if not sec:
        return results

    table = sec.find('table')
    if not table:
        return results

    rows = table.find_all('tr')
    if not rows:
        return results

    # First row = header with quarter names
    header_cols = [th.get_text(strip=True) for th in rows[0].find_all(['th', 'td'])]
    quarters = header_cols[1:]  # skip first empty cell

    row_data = {}
    wanted = {
        'Sales+': 'sales',
        'Net Profit+': 'profit',
        'EPS in Rs': 'eps',
        'OPM %': 'opm_pct',
    }
    for row in rows[1:]:
        cols = [td.get_text(strip=True) for td in row.find_all(['th', 'td'])]
        if not cols:
            continue
        label = cols[0]
        if label in wanted:
            row_data[wanted[label]] = cols[1:]

    # Build list — newest quarter last in data, so reverse
    n = min(len(quarters), 4)  # last 4 quarters
    for i in range(len(quarters) - 1, max(len(quarters) - n - 1, -1), -1):
        entry = {'quarter': quarters[i]}
        for key in ('sales', 'profit', 'eps', 'opm_pct'):
            vals = row_data.get(key, [])
            raw = vals[i] if i < len(vals) else ''
            entry[key] = _parse_num(raw)
        results.append(entry)

    return results  # newest first


def _parse_shareholding(soup) -> dict:
    """Parse latest promoter%, FII%, DII% from section#shareholding."""
    out = {}
    sec = soup.find('section', id='shareholding')
    if not sec:
        return out

    for row in sec.find_all('tr'):
        cols = [td.get_text(strip=True) for td in row.find_all(['th', 'td'])]
        if not cols or not cols[0].strip():
            continue
        label = cols[0].replace('+', '').strip()
        # Last column = most recent
        last_val = _parse_num(cols[-1]) if len(cols) > 1 else None
        if label == 'Promoters':
            out['promoter_pct'] = last_val
        elif label == 'FIIs':
            out['fii_pct'] = last_val
        elif label == 'DIIs':
            out['dii_pct'] = last_val

    return out


def _parse_roce(soup):
    """Parse latest ROCE% from section#ratios."""
    sec = soup.find('section', id='ratios')
    if not sec:
        return None
    for row in sec.find_all('tr'):
        cols = [td.get_text(strip=True) for td in row.find_all(['th', 'td'])]
        if cols and 'ROCE' in cols[0]:
            val = cols[-1] if len(cols) > 1 else ''
            return _parse_num(val)
    return None


def _parse_annual(soup) -> dict:
    """Parse last year's annual P&L: revenue, profit, eps from section#profit-loss."""
    out = {}
    sec = soup.find('section', id='profit-loss')
    if not sec:
        return out
    table = sec.find('table')
    if not table:
        return out
    wanted = {'Sales+': 'revenue_cr', 'Net Profit+': 'profit_cr', 'EPS in Rs': 'eps'}
    for row in table.find_all('tr'):
        cols = [td.get_text(strip=True) for td in row.find_all(['th', 'td'])]
        if not cols:
            continue
        label = cols[0]
        if label in wanted:
            # Second-to-last col = latest full year (last col may be TTM/blank)
            vals = [_parse_num(c) for c in cols[1:] if c]
            vals = [v for v in vals if v is not None]
            if vals:
                out[wanted[label]] = vals[-1]
    return out


def fetch_company(symbol: str) -> dict:
    """
    Fetch screener.in data for one symbol.
    Tries consolidated first, falls back to standalone.
    Returns dict with quarterly, shareholding, roce, annual data.
    """
    session = _get_session()
    for mode in ('consolidated', ''):
        suffix = f'/{mode}/' if mode else '/'
        url = f'https://www.screener.in/company/{symbol}{suffix}'
        try:
            resp = session.get(url, timeout=12)
            if resp.status_code != 200:
                continue
            soup = BeautifulSoup(resp.text, 'html.parser')

            meta        = _parse_meta(soup)
            quarterly   = _parse_quarterly(soup)
            shareholding= _parse_shareholding(soup)
            roce        = _parse_roce(soup)
            annual      = _parse_annual(soup)

            # Prefer shareholding table over meta for promoter (more precise)
            promoter_pct = shareholding.get('promoter_pct') or meta.get('promoter_pct')

            return {
                'symbol':        symbol,
                'quarterly':     quarterly,       # list, newest first
                'annual':        annual,           # {revenue_cr, profit_cr, eps}
                'promoter_pct':  promoter_pct,
                'promoter_trend':meta.get('promoter_trend', 'STABLE'),
                'fii_pct':       shareholding.get('fii_pct'),
                'dii_pct':       shareholding.get('dii_pct'),
                'roce':          roce,
                'market_cap_cr': meta.get('market_cap_cr'),
                'pb':            meta.get('pb'),
            }
        except Exception:
            continue
    return {'symbol': symbol, 'quarterly': []}


def fetch_batch(symbols: list, max_workers: int = 4) -> dict:
    """
    Fetch screener.in data for multiple symbols in parallel.
    Rate-limited to be polite (max 4 concurrent).
    Returns {symbol: data_dict}.
    """
    results = {}

    def _fetch_one(sym):
        data = fetch_company(sym)
        time.sleep(0.3)   # polite rate limit
        return sym, data

    with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as ex:
        for sym, data in ex.map(lambda s: _fetch_one(s), symbols):
            results[sym] = data

    return results
