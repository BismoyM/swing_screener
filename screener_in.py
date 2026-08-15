# ─────────────────────────────────────────────────────────────
# screener_in.py — scrape screener.in for Indian stock fundamentals
# Provides: quarterly P&L, promoter holding, ROCE, market cap,
#           5y growth CAGR, debt trend, cash flow, FCF, multibagger score
# No API key needed — public HTML scraping
# Cache TTL: 6 hours
# ─────────────────────────────────────────────────────────────

import json
import logging
import re
import time
import random
import threading
import requests
import concurrent.futures
from pathlib import Path
from typing import Dict, List, Optional
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

_CACHE_DIR = Path(__file__).parent / ".screener_cache"
_CACHE_TTL = 6 * 3600
_CACHE_DIR.mkdir(exist_ok=True)

# ─── resilience / polite-crawl config ─────────────────────────────────────────
_MAX_RETRIES      = 4
_BACKOFF_BASE     = 1.5      # seconds; grows 1.5, 3, 6, 12…
_BACKOFF_CAP      = 25.0
_RETRYABLE_STATUS = {429, 500, 502, 503, 504}
_REQUEST_DELAY    = 0.4      # base polite delay between requests
_rate_lock        = threading.Lock()
_cooldown_until   = 0.0      # global: when hard rate-limited, ALL threads pause

_SESSION = None


def _respect_cooldown() -> None:
    """Block while a global rate-limit cooldown is active (shared across threads)."""
    while True:
        with _rate_lock:
            wait = _cooldown_until - time.time()
        if wait <= 0:
            return
        time.sleep(min(wait, 5.0))


def _trigger_cooldown(seconds: float) -> None:
    """Ask every worker to slow down after a hard rate-limit (429)."""
    global _cooldown_until
    with _rate_lock:
        _cooldown_until = max(_cooldown_until, time.time() + seconds)


def _http_get_with_retry(session, url, timeout: int = 15):
    """GET with exponential backoff + jitter on transient errors / rate-limits.

    Retries 429/5xx and connection drops (the failures that truncated the
    full-universe scan). 404 and other 4xx return immediately so the caller
    can try the standalone URL. Raises the last exception if all retries fail.
    """
    last_exc = None
    for attempt in range(_MAX_RETRIES):
        _respect_cooldown()
        try:
            resp = session.get(url, timeout=timeout)
            if resp.status_code == 200:
                return resp
            if resp.status_code in _RETRYABLE_STATUS:
                ra = resp.headers.get("Retry-After")
                delay = (float(ra) if ra and ra.isdigit()
                         else min(_BACKOFF_CAP, _BACKOFF_BASE * (2 ** attempt)))
                delay += random.uniform(0, max(0.5, delay * 0.3))  # jitter
                if resp.status_code == 429:
                    _trigger_cooldown(delay)   # global slow-down on hard limit
                logger.debug("retry %s (%s) attempt %d, sleeping %.1fs",
                             url, resp.status_code, attempt + 1, delay)
                time.sleep(delay)
                continue
            return resp   # non-retryable status (e.g. 404) — let caller decide
        except requests.RequestException as exc:
            last_exc = exc
            delay = min(_BACKOFF_CAP, _BACKOFF_BASE * (2 ** attempt))
            delay += random.uniform(0, max(0.5, delay * 0.3))
            logger.debug("retry %s (conn err %s) attempt %d, sleeping %.1fs",
                         url, exc.__class__.__name__, attempt + 1, delay)
            time.sleep(delay)
    if last_exc:
        raise last_exc
    return None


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
        _attach_cookie(_SESSION)
    return _SESSION


def _attach_cookie(session) -> bool:
    """Authenticate the session with a screener.in login cookie if available.

    Logged-in requests get far higher rate limits, so deep per-company
    enrichment of a shortlist becomes reliable. Cookie is read from
    data/imports/screener_cookie.txt (git-ignored) or SCREENER_SESSIONID.
    Never logged or printed.
    """
    import os
    sid = os.environ.get("SCREENER_SESSIONID")
    if not sid:
        cookie_file = Path(__file__).parent / "data" / "imports" / "screener_cookie.txt"
        if cookie_file.exists():
            raw = cookie_file.read_text().strip()
            m = re.search(r"sessionid=([^;\s]+)", raw)
            sid = m.group(1) if m else (raw or None)
    if sid:
        session.cookies.set("sessionid", sid, domain=".screener.in")
        return True
    return False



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


# ─── cache helpers ────────────────────────────────────────────────────────────
def _cache_path(symbol: str) -> Path:
    return _CACHE_DIR / f"{symbol.upper()}.json"

def _load_cache(symbol: str) -> Optional[dict]:
    p = _cache_path(symbol)
    try:
        if p.exists():
            payload = json.loads(p.read_text())
            if time.time() - payload.get("_ts", 0) < _CACHE_TTL:
                return payload
    except Exception:
        pass
    return None

def _save_cache(symbol: str, data: dict) -> None:
    try:
        data = {**data, "_ts": time.time()}
        _cache_path(symbol).write_text(json.dumps(data, default=str))
    except Exception:
        pass


# ─── extended parsers ─────────────────────────────────────────────────────────
def _parse_table_rows(section_id: str, soup) -> Dict[str, List[Optional[float]]]:
    """Generic multi-year table parser → {row_label: [val, val, ...]}."""
    sec = soup.find(id=section_id) or soup.find('section', id=section_id)
    if not sec:
        return {}
    rows = sec.find_all('tr')
    result: Dict[str, List[Optional[float]]] = {}
    for row in rows[1:]:  # skip header
        cells = row.find_all(['th', 'td'])
        if not cells:
            continue
        label = re.sub(r'\s+', ' ', cells[0].get_text(' ', strip=True)
                       .replace('+', '').replace('\xa0', ' ')).strip()
        vals = [_parse_num(c.get_text(strip=True)) for c in cells[1:]]
        if label:
            result[label] = vals
    return result

def _parse_table_years(section_id: str, soup) -> List[str]:
    sec = soup.find(id=section_id) or soup.find('section', id=section_id)
    if not sec:
        return []
    header = sec.find('tr')
    if not header:
        return []
    return [th.text.strip() for th in header.find_all(['th', 'td'])[1:]]

def _growth_pct(vals: List[Optional[float]]) -> Optional[float]:
    v = [x for x in vals if x is not None and x != 0]
    if len(v) < 2:
        return None
    try:
        return round((v[-1] / v[0] - 1) * 100, 1)
    except ZeroDivisionError:
        return None

def _yoy_pct(vals: List[Optional[float]]) -> Optional[float]:
    v = [x for x in vals if x is not None]
    if len(v) < 2:
        return None
    try:
        return round((v[-1] / v[-2] - 1) * 100, 1)
    except ZeroDivisionError:
        return None


def fetch_company_extended(symbol: str, force_refresh: bool = False) -> dict:
    """
    Enhanced fetch_company() with:
    - 6h cache
    - 5-year Sales / PAT CAGR
    - Debt trend (borrowings YoY)
    - Cash flow (CFO) and Free Cash Flow
    - ROE history
    - Promoter holding trend (4Q change)
    - Pros / Cons from analysis section

    Returns merged dict compatible with existing fetch_company() callers.
    Never raises — returns {'symbol': symbol, 'error': '...'} on failure.
    """
    sym = symbol.upper()

    if not force_refresh:
        cached = _load_cache(sym)
        if cached:
            return cached

    session = _get_session()
    html = None
    for mode in ('consolidated', ''):
        suffix = f'/{mode}/' if mode else '/'
        url = f'https://www.screener.in/company/{sym}{suffix}'
        try:
            resp = _http_get_with_retry(session, url, timeout=15)
            if resp is not None and resp.status_code == 200:
                html = resp.text
                break
        except Exception as exc:
            logger.debug("screener_in fetch error %s: %s", sym, exc)

    if not html:
        return {'symbol': sym, 'error': 'fetch_failed', 'quarterly': []}

    try:
        soup = BeautifulSoup(html, 'html.parser')

        # existing parsers
        meta         = _parse_meta(soup)
        quarterly    = _parse_quarterly(soup)
        shareholding = _parse_shareholding(soup)
        roce         = _parse_roce(soup)
        annual       = _parse_annual(soup)

        # top-ratios snapshot (PE, market cap, book value) — more reliable than meta
        top_ratios = {}
        top = soup.find(id='top-ratios')
        if top:
            for li in top.find_all('li'):
                nm = li.find('span', class_='name')
                vl = li.find('span', class_='number')
                if nm and vl:
                    top_ratios[nm.text.strip()] = _parse_num(vl.text)
        pe_val       = top_ratios.get('Stock P/E')
        mcap_top     = top_ratios.get('Market Cap')

        promoter_pct   = shareholding.get('promoter_pct') or meta.get('promoter_pct')

        # extended: multi-year tables
        N = 5  # last 5 years
        pl_rows    = _parse_table_rows('profit-loss', soup)
        bs_rows    = _parse_table_rows('balance-sheet', soup)
        cf_rows    = _parse_table_rows('cash-flow', soup)
        ratio_rows = _parse_table_rows('ratios', soup)
        sh_rows    = _parse_table_rows('shareholding', soup)
        pl_years   = _parse_table_years('profit-loss', soup)
        bs_years   = _parse_table_years('balance-sheet', soup)
        cf_years   = _parse_table_years('cash-flow', soup)
        ratio_years = _parse_table_years('ratios', soup)
        sh_years   = _parse_table_years('shareholding', soup)

        sales_hist  = pl_rows.get('Sales', [])
        pat_hist    = pl_rows.get('Net Profit', [])
        opm_hist    = pl_rows.get('OPM %', [])
        borrow_hist = bs_rows.get('Borrowings', [])
        cfo_hist    = cf_rows.get('Cash from Operating Activity', [])
        cfi_hist    = cf_rows.get('Cash from Investing Activity', [])
        roe_hist    = ratio_rows.get('Return on Equity', [])
        roce_hist   = (ratio_rows.get('ROCE %', [])
                       or ratio_rows.get('Return on Capital Employed', []))
        promo_hist  = sh_rows.get('Promoters', [])

        # FCF = CFO + Capex (capex is negative in CFA)
        fcf_hist: List[Optional[float]] = []
        for o, i in zip(cfo_hist, cfi_hist):
            fcf_hist.append(round(o + i, 1) if (o is not None and i is not None) else None)

        # Growth metrics
        sales_growth_5y  = _growth_pct(sales_hist[-N:])
        pat_growth_5y    = _growth_pct(pat_hist[-N:])
        sales_growth_yoy = _yoy_pct(sales_hist)
        pat_growth_yoy   = _yoy_pct(pat_hist)
        debt_yoy         = _yoy_pct(borrow_hist[-N:])

        if debt_yoy is not None:
            debt_signal = ("REDUCING_FAST" if debt_yoy < -10
                           else "REDUCING"       if debt_yoy < 0
                           else "INCREASING_FAST" if debt_yoy > 20
                           else "STABLE")
        else:
            debt_signal = "UNKNOWN"

        # Positive FCF streak
        fcf_streak = 0
        for v in reversed(fcf_hist[-N:]):
            if v is not None and v > 0:
                fcf_streak += 1
            else:
                break

        # Promoter 4Q change
        promo_change_4q = None
        if len(promo_hist) >= 4 and promo_hist[-1] is not None and promo_hist[-4] is not None:
            promo_change_4q = round(promo_hist[-1] - promo_hist[-4], 2)

        # Pledging
        pledging_row = sh_rows.get('Pledged percentage', sh_rows.get('Pledge percentage', []))
        pledging_pct = pledging_row[-1] if pledging_row else None

        # Latest ratios
        roce_latest = roce_hist[-1] if roce_hist else roce
        roe_latest  = roe_hist[-1]  if roe_hist  else None
        opm_latest  = opm_hist[-1]  if opm_hist  else None

        # Pros / Cons
        pros: List[str] = []
        cons: List[str] = []
        analysis = soup.find(id='analysis')
        if analysis:
            for ul in analysis.find_all('ul'):
                prev = ul.find_previous_sibling()
                label = (prev.text.strip().lower() if prev else '')
                for li in ul.find_all('li'):
                    txt = li.get_text(strip=True)
                    if 'pro' in label:
                        pros.append(txt)
                    elif 'con' in label:
                        cons.append(txt)

        result = {
            # backward-compat fields
            'symbol':          sym,
            'quarterly':       quarterly,
            'annual':          annual,
            'promoter_pct':    promoter_pct,
            'promoter_trend':  meta.get('promoter_trend', 'STABLE'),
            'fii_pct':         shareholding.get('fii_pct'),
            'dii_pct':         shareholding.get('dii_pct'),
            'roce':            roce_latest,
            'market_cap_cr':   meta.get('market_cap_cr') or mcap_top,
            'pb':              meta.get('pb'),
            'pe':              pe_val,
            # new extended fields
            'roe':             roe_latest,
            'opm_pct':         opm_latest,
            'sales_growth_5y': sales_growth_5y,
            'pat_growth_5y':   pat_growth_5y,
            'sales_growth_yoy': sales_growth_yoy,
            'pat_growth_yoy':   pat_growth_yoy,
            'debt_signal':     debt_signal,
            'debt_yoy_pct':    debt_yoy,
            'borrowings_cr':   borrow_hist[-1] if borrow_hist else None,
            'cfo_cr':          cfo_hist[-1]  if cfo_hist  else None,
            'fcf_cr':          fcf_hist[-1]  if fcf_hist  else None,
            'positive_fcf_streak_yrs': fcf_streak,
            'promoter_change_4q': promo_change_4q,
            'pledging_pct':    pledging_pct,
            'history': {
                'years':       pl_years,
                'profit_loss_years': pl_years,
                'balance_sheet_years': bs_years,
                'cash_flow_years': cf_years,
                'ratio_years': ratio_years,
                'shareholding_years': sh_years,
                'sales':       sales_hist,
                'pat':         pat_hist,
                'opm':         opm_hist,
                'borrowings':  borrow_hist,
                'cfo':         cfo_hist,
                'cfi':         cfi_hist,
                'fcf':         fcf_hist,
                'roce':        roce_hist,
                'roe':         roe_hist,
                'promoters':   promo_hist,
                'pledging':    pledging_row,
            },
            'years_5y':        pl_years[-N:],
            'sales_5y':        sales_hist[-N:],
            'pat_5y':          pat_hist[-N:],
            'opm_5y':          opm_hist[-N:],
            'cfo_5y':          cfo_hist[-N:],
            'fcf_5y':          fcf_hist[-N:],
            'borrowings_5y':   borrow_hist[-N:],
            'roce_5y':         roce_hist[-N:],
            'roe_5y':          roe_hist[-N:],
            'pros':            pros,
            'cons':            cons,
        }
        _save_cache(sym, result)
        return result

    except Exception as exc:
        logger.warning("screener_in parse error %s: %s", sym, exc)
        return {'symbol': sym, 'error': str(exc), 'quarterly': []}


def get_multibagger_score(symbol: str) -> dict:
    """Compute a Multibagger Radar score (0–100) from Screener.in fundamentals.

    Scoring:
        ROCE >= 20%                15 pts  quality
        ROE  >= 15%                10 pts  quality
        Sales CAGR 5y >= 15%       15 pts  growth
        PAT CAGR 5y  >= 15%        15 pts  growth
        Debt signal REDUCING       10 pts  balance sheet
        Positive FCF streak >= 3y  10 pts  cash generation
        Promoter holding >= 50%    10 pts  skin in game
        Promoter holding rising     5 pts  conviction
        OPM >= 15%                 10 pts  margin quality

    Returns:
        {symbol, score, grade, signals, flags, fundamentals}
    """
    data = fetch_company_extended(symbol)
    if data.get('error'):
        return {'symbol': symbol, 'score': 0, 'grade': 'D',
                'signals': {}, 'flags': ['data unavailable'], 'fundamentals': data}

    pts: List[int] = []
    signals: Dict[str, tuple] = {}
    flags:   List[str]        = []

    def _chk(metric, value, max_pts, ok):
        earned = max_pts if ok else 0
        pts.append(earned)
        signals[metric] = (value, earned)

    _chk("ROCE ≥ 20%",            data.get('roce'),            15,
         data.get('roce') is not None and data['roce'] >= 20)
    _chk("ROE ≥ 15%",             data.get('roe'),             10,
         data.get('roe') is not None and data['roe'] >= 15)
    _chk("Sales CAGR 5y ≥ 15%",   data.get('sales_growth_5y'), 15,
         data.get('sales_growth_5y') is not None and data['sales_growth_5y'] >= 15)
    _chk("PAT CAGR 5y ≥ 15%",     data.get('pat_growth_5y'),   15,
         data.get('pat_growth_5y') is not None and data['pat_growth_5y'] >= 15)
    _chk("Debt reducing",          data.get('debt_signal'),     10,
         data.get('debt_signal') in ('REDUCING', 'REDUCING_FAST'))
    _chk("FCF positive ≥ 3y",      data.get('positive_fcf_streak_yrs', 0), 10,
         data.get('positive_fcf_streak_yrs', 0) >= 3)
    _chk("Promoter ≥ 50%",         data.get('promoter_pct'),   10,
         data.get('promoter_pct') is not None and data['promoter_pct'] >= 50)
    _chk("Promoter increasing",    data.get('promoter_change_4q'), 5,
         data.get('promoter_change_4q') is not None and data['promoter_change_4q'] > 0)
    _chk("OPM ≥ 15%",              data.get('opm_pct'),         10,
         data.get('opm_pct') is not None and data['opm_pct'] >= 15)

    score = sum(pts)

    # Red flags
    pl = data.get('pledging_pct')
    if pl is not None and pl > 10:
        flags.append(f"⚠️ High pledging: {pl}%")
    if data.get('debt_signal') == 'INCREASING_FAST':
        flags.append("⚠️ Debt increasing fast")
    promo = data.get('promoter_pct')
    if promo is not None and promo < 30:
        flags.append(f"⚠️ Low promoter holding: {promo}%")
    pchg = data.get('promoter_change_4q')
    if pchg is not None and pchg < -2:
        flags.append(f"⚠️ Promoter selling: {pchg:+.1f}% in 4Q")
    opm = data.get('opm_pct')
    if opm is not None and opm < 10:
        flags.append(f"⚠️ Thin margins: OPM {opm}%")
    pg = data.get('pat_growth_5y')
    if pg is not None and pg < 0:
        flags.append(f"⚠️ PAT declining 5y: {pg}%")

    grade = "A" if score >= 75 else "B" if score >= 55 else "C" if score >= 35 else "D"

    return {
        'symbol':       symbol.upper(),
        'score':        score,
        'grade':        grade,
        'signals':      signals,
        'flags':        flags,
        'fundamentals': data,
    }


if __name__ == "__main__":
    import sys
    sym = sys.argv[1] if len(sys.argv) > 1 else "BRITANNIA"
    result = get_multibagger_score(sym)
    f = result['fundamentals']
    print(f"\n{'='*60}")
    print(f"  {sym}  —  Multibagger Score: {result['score']}/100  [{result['grade']}]")
    print(f"{'='*60}")
    print(f"  ROCE: {f.get('roce')}%   ROE: {f.get('roe')}%   OPM: {f.get('opm_pct')}%")
    print(f"  Sales CAGR 5y: {f.get('sales_growth_5y')}%   PAT CAGR 5y: {f.get('pat_growth_5y')}%")
    print(f"  Promoter: {f.get('promoter_pct')}%   Pledging: {f.get('pledging_pct')}%")
    print(f"  Debt signal: {f.get('debt_signal')}   FCF streak: {f.get('positive_fcf_streak_yrs')}y")
    print()
    print("  Signals:")
    for metric, (val, pts_) in result['signals'].items():
        mark = "✅" if pts_ > 0 else "❌"
        print(f"    {mark} {metric:<32} {str(val):<10}  +{pts_}pts")
    if result['flags']:
        print("\n  Red Flags:")
        for fl in result['flags']:
            print(f"    {fl}")
    if f.get('pros'):
        print("\n  Screener Pros:")
        for p in f['pros'][:3]:
            print(f"    • {p[:90]}")
