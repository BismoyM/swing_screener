# ─────────────────────────────────────────────────────────────
# ipo.py — IPO tracking: GMP, Apply/Avoid, listing performance
# Data source: ipowatch.in (server-rendered HTML, no auth needed)
# ─────────────────────────────────────────────────────────────

import re
import json
import os
import requests
from bs4 import BeautifulSoup
import concurrent.futures

_IPO_WL_PATH = os.path.join(os.path.dirname(__file__), 'watchlist_ipo.json')

_HEADERS = {
    'User-Agent': (
        'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) '
        'AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'
    ),
    'Accept': 'text/html,application/xhtml+xml',
}

_IPO_URL = 'https://ipowatch.in/ipo-grey-market-premium-latest-ipo-gmp/'


def _num(s):
    """Extract first float from a string like '₹425', '₹500 (17.64%)', '75'."""
    if not s:
        return None
    s = str(s).strip().replace('₹', '').replace(',', '')
    # Must contain at least one digit — prevents matching lone '-' (N/A dash)
    m = re.search(r'-?\d[\d.]*', s)
    return float(m.group()) if m else None


def _gmp_pct(gmp_str, price_band_str):
    """GMP as percentage of issue price."""
    g = _num(gmp_str)
    p = _num(price_band_str)
    if g is not None and p and p > 0:
        return round(g / p * 100, 1)
    return 0.0


def _assess(gmp_pct, trend, ipo_type):
    """
    Apply / Watch / Avoid recommendation.

    Logic:
      - GMP % of issue price is the primary signal
      - Trend emoji: 🟢 rising GMP, 🔴 falling GMP, 🟡 stable
      - High absolute GMP (≥20%) still merits Apply/Watch even with declining trend
        (declining means premium is cooling from even higher levels, not that it's collapsing)
      - SME IPOs are demoted one level — liquidity risk
    """
    is_sme = 'SME' in ipo_type
    trend_up = '🟢' in trend
    trend_dn = '🔴' in trend

    if gmp_pct >= 25 and trend_up:
        rec, reason = 'APPLY ✓', f'Very strong GMP +{gmp_pct}% with rising momentum — high conviction'
    elif gmp_pct >= 20:
        rec, reason = 'APPLY ✓', f'High GMP +{gmp_pct}%' + (' — cooling from higher, still strong' if trend_dn else '')
    elif gmp_pct >= 15 and not trend_dn:
        rec, reason = 'APPLY ✓', f'Good GMP +{gmp_pct}%'
    elif gmp_pct >= 10 and trend_up:
        rec, reason = 'WATCH', f'Moderate GMP +{gmp_pct}% with positive trend'
    elif gmp_pct >= 10 and not trend_dn:
        rec, reason = 'WATCH', f'Decent GMP +{gmp_pct}%'
    elif gmp_pct >= 5 and trend_up:
        rec, reason = 'WATCH', f'Modest GMP +{gmp_pct}% — improving'
    elif gmp_pct <= 0:
        rec, reason = 'AVOID ✗', 'No GMP premium — grey market not interested'
    elif trend_dn:
        rec, reason = 'AVOID ✗', f'GMP declining (🔴), only +{gmp_pct}% — enthusiasm fading'
    else:
        rec, reason = 'AVOID ✗', f'Low GMP {gmp_pct}% — not enough upside for listing trade'

    # SME penalty: operator pricing, low float, illiquid exits
    if is_sme:
        if rec == 'APPLY ✓':
            rec = 'WATCH'
            reason += ' (SME — good GMP but illiquid, operator risk)'
        elif rec == 'WATCH':
            rec = 'AVOID ✗'
            reason += ' (SME — skip unless you know the promoters)'

    return rec, reason


def _listing_verdict(gain):
    """Short text verdict for post-listing performance."""
    if gain is None:
        return '—'
    if gain >= 30:
        return 'STRONG LISTING ↑↑'
    elif gain >= 15:
        return 'GOOD LISTING ↑'
    elif gain >= 8:
        return 'DECENT LISTING ↑'
    elif gain >= 2:
        return 'SMALL GAIN →'
    elif gain >= -5:
        return 'FLAT / AT ISSUE →'
    elif gain >= -15:
        return 'WEAK LISTING ↓'
    else:
        return 'POOR LISTING ↓↓'


_NOISE = re.compile(
    r'\b(ipo|ltd|limited|pvt|private|industries|industry|corp|corporation|'
    r'india|indian|technologies|technology|services|solutions|finance|'
    r'financial|holdings|group|ventures|enterprises|engineering|'
    r'manufacturing|trading|exports|international|infra|infrastructure|'
    r'energy|power|capital|securities|management|systems|products|'
    r'chemicals|pharma|healthcare|medical|bank|banking|housing|'
    r'global|digital|micro|small|and|the|of|for)\b',
    re.IGNORECASE
)


def _ticker_candidates(name: str) -> list:
    """Generate NSE ticker guesses from a company name."""
    clean = _NOISE.sub('', name)
    clean = re.sub(r'[^a-zA-Z0-9\s]', '', clean).strip()
    words = [w for w in clean.split() if len(w) > 1]
    if not words:
        return []

    cands = []
    # Direct: first meaningful word
    cands.append(words[0].upper())
    if len(words) >= 2:
        # Acronym of all words
        cands.append(''.join(w[0] for w in words).upper())
        # First word + first 3 chars of second
        cands.append((words[0] + words[1][:3]).upper())
        # Full first two words joined (up to 10 chars)
        cands.append((words[0] + words[1]).upper()[:10])
    # Full original name stripped of spaces (up to 10 chars)
    raw = re.sub(r'[^a-zA-Z0-9]', '', name).upper()[:10]
    cands.append(raw)

    return list(dict.fromkeys(cands))  # dedupe, preserve order


def _yahoo_api_price(symbol: str):
    """
    Fetch latest close directly from Yahoo Finance chart API.
    Returns (price, prev_close) or (None, None).
    Fallback for when yfinance wrappers fail (new listings, stale cache).
    """
    import urllib.request
    import json
    url = (
        f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}.NS"
        f"?interval=1d&range=5d"
    )
    try:
        req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
        with urllib.request.urlopen(req, timeout=8) as resp:
            data = json.loads(resp.read())
        closes = data['chart']['result'][0]['indicators']['quote'][0]['close']
        closes = [c for c in closes if c is not None]
        if not closes:
            return None, None
        price = round(float(closes[-1]), 2)
        prev  = round(float(closes[-2]), 2) if len(closes) >= 2 else None
        return price, prev
    except Exception:
        return None, None


def _fetch_one_price(name_cands: tuple) -> tuple:
    """Try each ticker candidate and return (name, ticker, price, chg_today_pct, gain_from_ipo_pct, ipo_price)."""
    name, candidates, ipo_price = name_cands
    try:
        import yfinance as yf
        for cand in candidates:
            # ── Attempt 1: fast_info (fastest path) ──────────────
            try:
                t = yf.Ticker(f"{cand}.NS")
                fi = t.fast_info
                price = getattr(fi, 'last_price', None)
                prev  = getattr(fi, 'previous_close', None)
                if price and price > 1:
                    chg_today = round((price - prev) / prev * 100, 1) if prev else None
                    gain_from_ipo = round((price - ipo_price) / ipo_price * 100, 1) if ipo_price else None
                    return (name, cand, round(price, 2), chg_today, gain_from_ipo)
            except Exception:
                pass

            # ── Attempt 2: yfinance history() ────────────────────
            try:
                df = yf.Ticker(f"{cand}.NS").history(period='5d', interval='1d')
                if df is not None and not df.empty:
                    closes = df['Close'].dropna()
                    if len(closes) >= 1:
                        price = round(float(closes.iloc[-1]), 2)
                        prev  = round(float(closes.iloc[-2]), 2) if len(closes) >= 2 else None
                        chg_today = round((price - prev) / prev * 100, 1) if prev else None
                        gain_from_ipo = round((price - ipo_price) / ipo_price * 100, 1) if ipo_price else None
                        return (name, cand, price, chg_today, gain_from_ipo)
            except Exception:
                pass

            # ── Attempt 3: Yahoo Finance chart API directly ───────
            price, prev = _yahoo_api_price(cand)
            if price and price > 1:
                chg_today = round((price - prev) / prev * 100, 1) if prev else None
                gain_from_ipo = round((price - ipo_price) / ipo_price * 100, 1) if ipo_price else None
                return (name, cand, price, chg_today, gain_from_ipo)

    except Exception:
        pass
    return (name, None, None, None, None)


def _enrich_recent_with_live_prices(recent: list) -> list:
    """Add today's price and % changes to each recently listed IPO."""
    if not recent:
        return recent

    tasks = [(r['name'], _ticker_candidates(r['name']), r['ipo_price']) for r in recent]

    results = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=10) as ex:
        for name, ticker, price, chg_today, gain_from_ipo in ex.map(_fetch_one_price, tasks):
            results[name] = {
                'live_ticker':       ticker,
                'live_price':        price,
                'live_chg_today':    chg_today,
                'live_gain_from_ipo': gain_from_ipo,
            }

    for r in recent:
        r.update(results.get(r['name'], {}))
    return recent


def _table_heading(tbl):
    """Nearest preceding heading text for a <table> — used to tell the
    Mainboard, SME and Performance (recent) tables apart on ipowatch.in."""
    for prev in tbl.find_all_previous(['h1', 'h2', 'h3', 'h4', 'caption', 'strong']):
        txt = prev.get_text(strip=True)
        if txt:
            return txt
    return ''


def get_ipo_data():
    """
    Fetch and parse IPO data from ipowatch.in.

    Returns dict with keys:
      mainboard : list — live/upcoming mainboard IPOs with GMP + rec
      sme       : list — live/upcoming SME IPOs
      recent    : list — last ~25 listed IPOs with listing gain
      error     : str or None
    """
    try:
        resp = requests.get(_IPO_URL, headers=_HEADERS, timeout=15)
        resp.raise_for_status()
    except Exception as e:
        err_str = str(e)
        if 'NewConnectionError' in err_str or 'nodename nor servname' in err_str or 'Failed to establish' in err_str:
            friendly = 'GMP data unavailable — ipowatch.in unreachable (network/DNS issue)'
        elif 'timeout' in err_str.lower():
            friendly = 'GMP data unavailable — ipowatch.in timed out'
        elif 'HTTPError' in err_str or 'status code' in err_str.lower():
            friendly = 'GMP data unavailable — ipowatch.in returned an error'
        else:
            friendly = 'GMP data unavailable — could not fetch IPO data'
        return {'mainboard': [], 'sme': [], 'recent': [], 'error': friendly}

    soup = BeautifulSoup(resp.text, 'html.parser')
    tables = soup.find_all('table')

    mainboard, sme, recent = [], [], []

    # ipowatch.in now renders SEPARATE tables per board ("Mainboard IPO GMP",
    # "SME IPO GMP") plus a "…Performance" table for recent listings, and it
    # dropped the old "Type" column (the 7th column is now "Status"). Classify
    # each table by its preceding heading, and parse rows defensively so this
    # keeps working across either the current or the older single-table layout.
    for tbl in tables:
        rows = tbl.find_all('tr')
        if len(rows) < 2:
            continue
        header = ' '.join(td.get_text(strip=True).lower()
                          for td in rows[0].find_all(['th', 'td']))
        heading = _table_heading(tbl).lower()

        is_recent = ('listing price' in header) or ('performance' in heading) \
            or ('listed' in heading) or ('recent' in heading)
        if is_recent:
            # Cols: IPO Name | IPO Price | GMP (at listing) | Listing Price
            for row in rows[1:26]:
                cols = [td.get_text(strip=True) for td in row.find_all(['th', 'td'])]
                if len(cols) < 4:
                    continue
                name, ipo_price_str, _gmp, listing_str = cols[:4]
                ipo_price = _num(ipo_price_str)
                listing_price = _num(listing_str)
                if ipo_price is None or listing_price is None or ipo_price <= 0:
                    continue
                gain = round((listing_price - ipo_price) / ipo_price * 100, 1)
                recent.append({
                    'name':          name,
                    'ipo_price':     ipo_price,
                    'listing_price': listing_price,
                    'listing_gain':  gain,
                    'verdict':       _listing_verdict(gain),
                })
            continue

        # ── Live / upcoming board table ──────────────────────────────────────
        # Cols: IPO Name | GMP | Trend | Price Band | Est.Listing | Date | Status
        board = 'SME' if 'sme' in heading else 'Mainboard'
        for row in rows[1:]:
            cols = [td.get_text(strip=True) for td in row.find_all(['th', 'td'])]
            if len(cols) < 6:
                continue
            name, gmp_str, trend, price_band, est_listing, dates = cols[:6]
            row_board, status = board, ''
            if len(cols) >= 8:
                c6, c7 = cols[6], cols[7]
                # Old layout: [.., Type, Status]; new layout: [.., Status, LastUpdated].
                if 'mainboard' in c6.lower() or c6.strip().upper() == 'SME':
                    row_board = 'SME' if c6.strip().upper() == 'SME' else 'Mainboard'
                    status = c7
                else:
                    status = c6
            elif len(cols) == 7:
                status = cols[6]

            g_pct = _gmp_pct(gmp_str, price_band)
            rec, reason = _assess(g_pct, trend, row_board)

            entry = {
                'name':        name,
                'gmp':         _num(gmp_str) or 0,
                'gmp_pct':     g_pct,
                'trend':       trend,
                'price_band':  _num(price_band),
                'est_listing': est_listing,
                'dates':       dates,
                'type':        row_board,
                'status':      status,
                'rec':         rec,
                'rec_reason':  reason,
            }
            (sme if row_board == 'SME' else mainboard).append(entry)

    # Enrich recent listings with live market prices
    recent = _enrich_recent_with_live_prices(recent)

    return {
        'mainboard': mainboard,
        'sme':       sme,
        'recent':    recent,
        'error':     None,
    }


def sync_ipo_watchlist() -> list:
    """
    Pull latest recent-listings data, extract resolved NSE tickers,
    and merge any new ones into watchlist_ipo.json.
    Returns list of newly added symbols (empty if nothing changed).
    """
    try:
        data = get_ipo_data()
    except Exception:
        return []

    recent   = data.get('recent', []) if data and not data.get('error') else []
    new_syms = [r['live_ticker'] for r in recent if r.get('live_ticker')]

    try:
        with open(_IPO_WL_PATH) as f:
            existing = json.load(f)
    except (FileNotFoundError, ValueError):
        existing = []

    existing_set = set(existing)
    added        = [s for s in new_syms if s not in existing_set]

    if added:
        merged = existing + added
        with open(_IPO_WL_PATH, 'w') as f:
            json.dump(merged, f)

    return added
