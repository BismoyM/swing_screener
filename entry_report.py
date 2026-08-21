"""
entry_report.py — 9:50 AM Entry Confirmation Report

Run at 9:50 AM (35 min after market open) to confirm which of this morning's
top swing opportunities are still actionable, grouped by what you should do:

  ENTRY READY — IN ZONE, plan still valid (price ≤ T1). Enter now.
  EXPIRED     — IN ZONE but price has already passed T1. Plan is stale.
  WAIT        — Above zone (CHASING). Do not chase; wait for pullback.
  WATCH       — Below zone (NOT YET). Monitor for entry.
  SKIP        — Gap-down or data error. Invalidated for today.

Public API
----------
    get_entry_confirmation(open_trades=None)  -> dict
    format_entry_report(data)                 -> str
    format_entry_html(data)                   -> str
    print_entry_report()                      -> None

Run standalone: python3 entry_report.py
"""

import logging

import yfinance as yf
from datetime import datetime

from opportunity_finder import get_top_opportunities, UNIVERSE as _UNIVERSE
from pivot_levels import calculate_floor_pivots

try:
    from vivek_entry_section import get_vivek_entry_data, format_vivek_text, format_vivek_html
    _VIVEK_SECTION_AVAILABLE = True
except Exception:
    _VIVEK_SECTION_AVAILABLE = False

_log = logging.getLogger(__name__)
from journal import get_open_trades
from decision_engine import get_market_decision
from drawdown import get_drawdown_stats
from config import (
    ENTRY_REPORT_MIN_SCORE, ENTRY_REPORT_MAX_WAIT,
    ENTRY_REPORT_MAX_WATCH, ENTRY_REPORT_TOP_PRIORITY,
    MAX_POSITIONS, SECTOR_MAP,
)

_SYMBOL_TO_SECTOR = {
    sym: sector
    for sector, syms in SECTOR_MAP.items()
    for sym in syms
}


# ─────────────────────────────────────────────────────────────
# DATA LAYER — price fetchers
# ─────────────────────────────────────────────────────────────

_price_cache = {}   # symbol → float price; cleared each run


def _fetch_price_yahoo(symbol):
    """Fetch regularMarketPrice from Yahoo Finance REST API. Returns float or None."""
    import urllib.request, json, ssl
    try:
        try:
            import certifi
            ctx = ssl.create_default_context(cafile=certifi.where())
        except ImportError:
            ctx = ssl.create_default_context()
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE
        url = f"https://query2.finance.yahoo.com/v8/finance/chart/{symbol}.NS?interval=1d&range=5d"
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"})
        with urllib.request.urlopen(req, context=ctx, timeout=6) as r:
            data = json.loads(r.read())
        price = data["chart"]["result"][0]["meta"].get("regularMarketPrice")
        return float(price) if price else None
    except Exception:
        return None


def _fetch_price_yfinance(symbol):
    """yfinance fallback — uses dropna to avoid NaN from data lag."""
    try:
        df = yf.Ticker(f"{symbol}.NS").history(period="5d")
        if df is None or df.empty:
            return None
        close = df["Close"].dropna()
        return float(close.iloc[-1]) if not close.empty else None
    except Exception:
        return None


def _prefetch_prices(symbols):
    """
    Fetch live prices for all symbols in parallel.
    Priority: Angel One bulk LTP → Yahoo REST per-symbol → yfinance.
    Populates _price_cache.
    """
    from concurrent.futures import ThreadPoolExecutor, as_completed

    # 1. Angel One bulk (fastest — one call covers all symbols)
    try:
        from market_data import get_ltp_bulk
        angel_prices = get_ltp_bulk(symbols)
        _price_cache.update(angel_prices)
    except Exception:
        angel_prices = {}

    # 2. For any symbols Angel One missed, fall back to Yahoo REST + yfinance
    remaining = [s for s in symbols if s not in _price_cache]
    if remaining:
        def _fetch_one(sym):
            price = _fetch_price_yahoo(sym)
            if price is None:
                price = _fetch_price_yfinance(sym)
            return sym, price

        with ThreadPoolExecutor(max_workers=10) as pool:
            futures = {pool.submit(_fetch_one, s): s for s in remaining}
            for f in as_completed(futures):
                sym, price = f.result()
                _price_cache[sym] = price


def _symbol_df(symbol):
    """Legacy: fetch (and cache) today's 5-min bar DataFrame for a symbol."""
    return None  # replaced by _prefetch_prices + _live_price


def _live_price(symbol):
    """Return cached price. Priority: cache → Angel One LTP → Yahoo REST → yfinance."""
    if symbol in _price_cache:
        return _price_cache[symbol]
    # Try Angel One real-time first
    try:
        from market_data import get_ltp
        price = get_ltp(symbol)
        if price is not None:
            _price_cache[symbol] = price
            return price
    except Exception:
        pass
    price = _fetch_price_yahoo(symbol)
    if price is None:
        price = _fetch_price_yfinance(symbol)
    _price_cache[symbol] = price
    return price


def _time_in_zone_label(symbol, zone_low, zone_high):
    """Human-readable label for how long the setup has been in zone.

    After market close (15:30 IST): shows entry time + session duration.
    During market hours: shows elapsed minutes.
    """
    df = _symbol_df(symbol)
    if df is None:
        return None
    try:
        in_zone = df[df['Close'].between(zone_low, zone_high)]
        if in_zone.empty:
            return None
        first_ts = in_zone.index[0]
        last_ts  = in_zone.index[-1]
        now_ts   = type(first_ts).now(tz=first_ts.tzinfo)

        after_close = (now_ts.hour > 15 or
                       (now_ts.hour == 15 and now_ts.minute >= 30))

        if after_close:
            try:
                first_s = first_ts.strftime('%-I:%M %p')
            except ValueError:
                first_s = first_ts.strftime('%I:%M %p').lstrip('0')

            # Session open ≈ 09:15 NSE
            at_open = (first_ts.hour == 9 and first_ts.minute <= 20)
            if at_open:
                return 'Entered Zone at open · Stayed in Zone all session'
            dur_min = max(5, int((last_ts - first_ts).total_seconds() // 60) + 5)
            dur_s   = (f"{dur_min // 60}h {dur_min % 60}m"
                       if dur_min >= 60 else f"{dur_min}m")
            return f'Entered Zone {first_s} · {dur_s} in zone'
        else:
            elapsed = max(0, int((now_ts - first_ts).total_seconds() // 60))
            if elapsed < 60:
                return f'{elapsed} min'
            return f'{elapsed // 60}h {elapsed % 60}m'
    except Exception:
        return None


def _earnings_days(symbol):
    """Days until next earnings announcement. Returns None if unavailable."""
    try:
        cal = yf.Ticker(f"{symbol}.NS").calendar
        if not cal or 'Earnings Date' not in cal:
            return None
        ed = cal['Earnings Date']
        if hasattr(ed, '__iter__') and not isinstance(ed, str):
            ed = sorted(ed)[0]
        from datetime import date as _date
        days = (ed.date() - _date.today()).days
        return max(0, days)
    except Exception:
        return None


def _prev_day_ohlc(symbol):
    """Fetch previous session High, Low, Close for pivot calculation. Returns dict or None."""
    try:
        from market_data import get_candles
        df = get_candles(symbol, interval='1d', days=5)
        if df is not None and len(df) >= 2:
            row = df.iloc[-2]
            return {'high': float(row['High']), 'low': float(row['Low']), 'close': float(row['Close'])}
    except Exception:
        pass
    try:
        df = yf.Ticker(f"{symbol}.NS").history(period='5d')
        if df is None or len(df) < 2:
            return None
        row = df.iloc[-2]
        return {'high': float(row['High']), 'low': float(row['Low']), 'close': float(row['Close'])}
    except Exception:
        return None


def _prev_close(symbol):
    """Fetch the previous session's closing price. Angel One → yfinance."""
    try:
        from market_data import get_candles
        df = get_candles(symbol, interval='1d', days=5)
        if df is not None and len(df) >= 2:
            return float(df['Close'].iloc[-2])
    except Exception:
        pass
    try:
        df = yf.Ticker(f"{symbol}.NS").history(period='2d')
        if df is None or len(df) < 2:
            return None
        return float(df['Close'].iloc[-2])
    except Exception:
        return None


def _nifty_now():
    """Return (current_price, chg_from_prev_close) for Nifty. Angel One → yfinance."""
    try:
        from market_data import get_nifty as _md_nifty
        nd = _md_nifty()
        if nd and nd.get('price'):
            return float(nd['price']), nd.get('pct')
    except Exception:
        pass
    try:
        df5  = yf.Ticker('^NSEI').history(period='1d', interval='5m')
        df2  = yf.Ticker('^NSEI').history(period='2d')
        if df5 is None or df5.empty or df2 is None or len(df2) < 2:
            return None, None
        price      = float(df5['Close'].dropna().iloc[-1])
        prev_close = float(df2['Close'].iloc[-2])
        chg        = (price / prev_close - 1) * 100
        return price, chg
    except Exception:
        return None, None


def _verdict_sentence(signal, regime, best_score, n_ready, reasons, sizing_pct=100):
    """One plain-English sentence explaining today's decision."""
    now = datetime.now()
    now_str = now.strftime('%I:%M %p').lstrip('0')
    late = now.hour >= 14

    if signal == 'GO':
        s = (f"{n_ready} technical setup{'s' if n_ready != 1 else ''} qualify today. "
             f"Market regime is {regime}, so trade at full position size.")
        if late:
            s += f" Note: it is {now_str} — within 90 min of close."
        return s

    if signal == 'CAUTIOUS':
        if regime == 'SIDEWAYS':
            s = (f"{n_ready} technical setup{'s' if n_ready != 1 else ''} qualify today. "
                 f"Market regime is SIDEWAYS, so trade at {sizing_pct}% position size.")
        elif regime == 'BEAR':
            s = (f"Bear regime exception: score {best_score} qualifies. "
                 f"Enter at 50% size only — treat any further weakness as a stop signal.")
        else:
            s = (f"{n_ready} setup{'s' if n_ready != 1 else ''} in zone. "
                 f"Regime unclear — proceed at reduced size.")
        if late:
            s += f" It is {now_str}; consider waiting for tomorrow's open."
        return s

    # NO_GO
    if not reasons:
        return "No actionable setups right now."
    r0 = reasons[0]
    if 'Drawdown' in r0:
        return "Trading suspended — drawdown limit hit. Protect capital; no new entries."
    if 'No setups' in r0:
        return "No stocks are in their entry zone right now. Check the next scan."
    if 'Bear' in r0:
        suffix = f" It is already {now_str}." if late else ""
        return (f"Stand aside. {n_ready} stock{'s' if n_ready != 1 else ''} technically "
                f"in zone, but BEAR regime requires score ≥90 to act.{suffix} "
                f"Wait for tomorrow's opening scan.")
    if 'Sideways' in r0 or 'sideways' in r0:
        return (f"Stand aside. Sideways market: score {best_score} is below "
                f"the 80-point threshold for this regime.")
    if 'Late-session' in r0:
        return (f"Stand aside. Setups exist but it is {now_str} — "
                f"too late to open new positions today.")
    return f"Stand aside today — {r0.lower()}"


# ─────────────────────────────────────────────────────────────
# CLASSIFICATION HELPERS
# ─────────────────────────────────────────────────────────────

def _zone_verdict(price, zone_low, zone_high):
    """
    Classify where price sits relative to the entry zone.
    Returns (verdict_str, pct_deviation)
    """
    if price is None:
        return 'DATA_ERR', None

    if zone_low <= price <= zone_high:
        pct = (price - zone_low) / (zone_high - zone_low) * 100 if zone_high > zone_low else 50
        return 'IN ZONE', round(pct, 1)
    elif price > zone_high:
        pct_above = (price / zone_high - 1) * 100
        return 'CHASING', round(pct_above, 1)
    else:
        pct_below = (zone_low / price - 1) * 100
        if pct_below <= 1.0:
            return 'NOT YET', round(pct_below, 1)
        else:
            return 'SKIP', round(pct_below, 1)


def _nearest_pivot_label(price, pivots):
    """Return label of nearest pivot level to current price (display context)."""
    if price is None or not pivots:
        return ''
    closest = min(pivots.items(), key=lambda kv: abs(kv[1] - price))
    dist_pct = abs(closest[1] - price) / price * 100
    if dist_pct < 0.5:
        return f"near {closest[0]}"
    return ''


def _stars(score):
    """Return a 5-star rating string for the score."""
    if score >= 90:
        return '★★★★★'
    if score >= 80:
        return '★★★★☆'
    if score >= 70:
        return '★★★☆☆'
    if score >= 60:
        return '★★☆☆☆'
    return '★☆☆☆☆'


# ─────────────────────────────────────────────────────────────
# DECISION LOGIC
# ─────────────────────────────────────────────────────────────

def _compute_signal_and_sizing(entry_ready, market, drawdown):
    """
    Apply the regime × score decision matrix to the ENTRY READY group.

    entry_ready: non-expired IN ZONE opportunities (already filtered)

    Matrix
    ------
    BULL     score >= 70  →  GO,       100%
    BULL     score <  70  →  CAUTIOUS, 100%
    SIDEWAYS score >= 80  →  CAUTIOUS,  75%
    SIDEWAYS score <  80  →  NO_GO,      0%
    BEAR     score >= 90  →  CAUTIOUS,  50%  (exceptional setups only)
    BEAR     score <  90  →  NO_GO,      0%
    UNKNOWN  score >= 80  →  CAUTIOUS,  75%
    UNKNOWN  score <  80  →  NO_GO,      0%

    Hard overrides (checked first):
    - Drawdown DANGER / STOP_TRADING → NO_GO, 0%
    - No ENTRY READY opportunities → NO_GO, 0%

    Returns (signal, sizing_pct, reasons, best_score)
    """
    reasons  = []
    dd_level = drawdown.get('alert_level', 'NORMAL') if drawdown else 'NORMAL'
    regime   = (market.get('regime', 'UNKNOWN') if market else 'UNKNOWN')

    # Hard blocker: drawdown
    if dd_level in ('DANGER', 'STOP_TRADING'):
        reasons.append(f'Drawdown: {dd_level} — all entries suspended')
        return 'NO_GO', 0, reasons, 0

    # Hard blocker: nothing actionable
    if not entry_ready:
        reasons.append('No setups currently in entry zone')
        return 'NO_GO', 0, reasons, 0

    best_score = max(o['score'] for o in entry_ready)

    # Regime × score matrix
    if regime == 'BULL':
        if best_score >= 70:
            signal, sizing = 'GO', 100
        else:
            signal, sizing = 'CAUTIOUS', 100
            reasons.append(f'Best score {best_score} below 70 in BULL regime')
    elif regime == 'SIDEWAYS':
        if best_score >= 80:
            signal, sizing = 'CAUTIOUS', 75
            reasons.append('Sideways regime — reduced position size (75%)')
        else:
            signal, sizing = 'NO_GO', 0
            reasons.append(f'Sideways regime: score {best_score} below 80 threshold')
    elif regime == 'BEAR':
        if best_score >= 90:
            signal, sizing = 'CAUTIOUS', 50
            reasons.append(
                f'Bear regime: score {best_score} meets 90+ threshold — '
                f'exceptional setup only. Reduced size (50%).'
            )
        else:
            signal, sizing = 'NO_GO', 0
            reasons.append(f'Bear regime: score {best_score} below 90 threshold')
    else:  # UNKNOWN
        if best_score >= 80:
            signal, sizing = 'CAUTIOUS', 75
            reasons.append('Regime unknown — treating as SIDEWAYS (75% size)')
        else:
            signal, sizing = 'NO_GO', 0
            reasons.append(f'Regime unknown: score {best_score} below 80 threshold')

    # Drawdown CAUTION: downgrade GO → CAUTIOUS
    if dd_level == 'CAUTION' and signal == 'GO':
        signal = 'CAUTIOUS'
        reasons.append('Drawdown CAUTION — reduced sizing recommended')

    # Late-session flag (within 90 min of 15:30 close → after 14:00)
    now = datetime.now()
    if now.hour >= 14:
        reasons.append(
            f'Late-session entry ({now.strftime("%H:%M")}) — '
            f'within 90 min of market close'
        )

    return signal, sizing, reasons, best_score


# ─────────────────────────────────────────────────────────────
# FLOOR PIVOT HELPER  (display context only — never affects score)
# ─────────────────────────────────────────────────────────────

_pivot_cache = {}


def _get_floor_pivots(symbol):
    """Return floor pivot dict for symbol using prev-day OHLC, or None on failure."""
    if symbol in _pivot_cache:
        return _pivot_cache[symbol]
    ohlc = _prev_day_ohlc(symbol)
    if ohlc is None:
        _pivot_cache[symbol] = None
        return None
    pivots = calculate_floor_pivots(ohlc['high'], ohlc['low'], ohlc['close'])
    _pivot_cache[symbol] = pivots
    return pivots


# ─────────────────────────────────────────────────────────────
# MAIN DATA FUNCTION
# ─────────────────────────────────────────────────────────────

def get_entry_confirmation(open_trades=None, opportunities=None):
    """
    Fetch live prices and classify all qualifying opportunities by action group.

    Returns:
        generated_at    str
        nifty_now       dict {price, chg_from_prev_close}
        groups          dict with keys:
                            entry_ready  list[dict]  — IN ZONE, price <= T1
                            expired      list[dict]  — IN ZONE, price > T1 (plan stale)
                            wait         list[dict]  — CHASING (capped at MAX_WAIT)
                            watch        list[dict]  — NOT YET (capped at MAX_WATCH)
                            skip         list[dict]  — gap-down / data error
        stats           dict — universe_scanned, qualified, entry_ready, expired,
                               wait, watch, skip (raw counts before display caps)
        new_slots       int  — max_positions − open_count
        today_best      dict | None  — highest-score entry_ready opp
        open_alerts     list[dict]  — open positions moving against entry
        overall_signal  str   — GO | CAUTIOUS | NO_GO
        sizing_pct      int
        reasons         list[str]
        best_score      int
        market          dict  — get_market_decision() snapshot
        drawdown        dict  — get_drawdown_stats() snapshot
        opportunities   list[dict]  — flat list for backward compatibility
    """
    generated_at = datetime.now().strftime("%Y-%m-%d %H:%M")

    if open_trades is None:
        open_trades = get_open_trades()

    open_symbols = [t['symbol'] for t in open_trades]
    open_count   = len(open_trades)
    new_slots    = max(0, MAX_POSITIONS - open_count)

    # Market conditions
    try:
        market = get_market_decision()
    except Exception:
        market = None

    try:
        drawdown = get_drawdown_stats()
    except Exception:
        drawdown = None

    # Nifty live
    nifty_price, nifty_chg = _nifty_now()
    nifty_now_data = {'price': nifty_price, 'chg_from_prev_close': nifty_chg}

    # Clear caches so every run fetches fresh data
    _price_cache.clear()
    _pivot_cache.clear()

    # All qualifying opportunities from the full universe
    # Accept pre-computed list to avoid re-scanning (much faster on refresh)
    if opportunities is not None:
        raw_opps = [o for o in opportunities if o.get('symbol') not in open_symbols]
    else:
        # Full scan is expensive (2000+ symbols). Only do it when called from
        # the CLI morning scan, never from the dashboard's _load_entry() loader.
        # Dashboard always passes a list (even empty) to avoid this path.
        raw_opps = []

    # Prefetch all prices in parallel (Yahoo REST primary, yfinance fallback)
    all_syms = list({o['symbol'] for o in raw_opps})
    _prefetch_prices(all_syms)

    entry_ready = []
    expired     = []
    wait_all    = []
    watch_all   = []
    skip_list   = []

    for o in raw_opps:
        sym       = o['symbol']
        zone_low  = o['entry_zone_low']
        zone_high = o['entry_zone_high']
        price     = _live_price(sym)
        verdict, dev = _zone_verdict(price, zone_low, zone_high)
        t1 = o['target_1']
        plan_expired = bool(price and t1 and price > t1)
        pct_to_t1 = round((t1 / price - 1) * 100, 1) if (price and t1 and price > 0) else None

        opp = {
            'symbol':               sym,
            'score':                o['score'],
            'setup_type':           o['setup_type'],
            'zone_low':             zone_low,
            'zone_high':            zone_high,
            'current_price':        price,
            'verdict':              verdict,
            'pct_deviation':        dev,
            'rr_ratio':             o['rr_ratio'],
            'confidence_pct':       o['confidence_pct'],
            'stop':                 o['stop'],
            'target_1':             t1,
            'target_2':             o['target_2'],
            'target_3':             o.get('target_3'),
            'risk_per_unit':        o.get('risk_per_unit'),
            'rr_t1':                o.get('rr_t1'),
            'rr_t2':                o.get('rr_t2'),
            'rr_t3':                o.get('rr_t3'),
            'adx':                  o.get('adx'),
            'vol_ratio':            o.get('vol_ratio'),
            'ret_1m':               o.get('ret_1m'),
            'why_narrative':        o['why_narrative'],
            'why_fail':             o.get('why_fail'),
            'expected_holding_days': o['expected_holding_days'],
            'plan_expired':         plan_expired,
            'pct_to_t1':            pct_to_t1,
            'floor_pivots':         _get_floor_pivots(sym),
        }

        if verdict == 'IN ZONE':
            if plan_expired:
                opp['action_group'] = 'EXPIRED'
                expired.append(opp)
            elif pct_to_t1 is not None and pct_to_t1 < 0.5:
                opp['action_group'] = 'WATCH'
                opp['t1_near_reason'] = f'Only {pct_to_t1:.1f}% upside to T1 — entry zone exhausted'
                watch_all.append(opp)
            else:
                opp['action_group'] = 'ENTRY_READY'
                opp['time_in_zone_label'] = _time_in_zone_label(sym, zone_low, zone_high)
                opp['earnings_days']    = _earnings_days(sym)
                entry_ready.append(opp)
        elif verdict == 'CHASING':
            opp['action_group'] = 'WAIT'
            wait_all.append(opp)
        elif verdict == 'NOT YET':
            opp['action_group'] = 'WATCH'
            watch_all.append(opp)
        else:  # SKIP, DATA_ERR
            opp['action_group'] = 'SKIP'
            skip_list.append(opp)

    # Sort each group by score descending
    for lst in (entry_ready, expired, wait_all, watch_all, skip_list):
        lst.sort(key=lambda x: x['score'], reverse=True)

    # Signal uses only setups meeting the configured minimum score
    qualified_ready = [o for o in entry_ready if o['score'] >= ENTRY_REPORT_MIN_SCORE]
    signal, sizing_pct, reasons, best_score = _compute_signal_and_sizing(
        qualified_ready, market, drawdown
    )

    # Apply display caps (raw counts preserved in stats)
    wait_display  = wait_all[:ENTRY_REPORT_MAX_WAIT]
    watch_display = watch_all[:ENTRY_REPORT_MAX_WATCH]

    stats = {
        'universe_scanned': len(_UNIVERSE),
        'qualified':        len(raw_opps),
        'entry_ready':      len(entry_ready),
        'expired':          len(expired),
        'wait':             len(wait_all),
        'watch':            len(watch_all),
        'skip':             len(skip_list),
    }

    today_best = entry_ready[0] if entry_ready else (wait_all[0] if wait_all else None)

    # Open position alerts (moved >3% against entry or near stop)
    open_alerts = []
    for t in open_trades:
        sym    = t['symbol']
        entry  = float(t['entry_price'])
        price  = _live_price(sym)
        if price is None:
            continue
        chg_pct = (price / entry - 1) * 100
        prev    = _prev_close(sym)
        since_close = ((price / prev - 1) * 100) if prev else None

        flag = None
        if chg_pct <= -3:
            flag = 'ADVERSE MOVE (>3% below entry)'
        elif price <= float(t['stop_loss']) * 1.02:
            flag = 'STOP ZONE (within 2% of stop)'

        if flag:
            open_alerts.append({
                'symbol':      sym,
                'entry':       entry,
                'current':     price,
                'chg_pct':     chg_pct,
                'since_close': since_close,
                'flag':        flag,
            })

    # Confidence gauge: avg confidence_pct of ENTRY READY setups
    confs = [o['confidence_pct'] for o in entry_ready if o.get('confidence_pct') is not None]
    report_confidence = round(sum(confs) / len(confs)) if confs else None

    # Sector leaders: count entry_ready + wait + watch by sector, store symbols
    _sec_data = {}
    for o in entry_ready + wait_display + watch_display:
        sec = _SYMBOL_TO_SECTOR.get(o['symbol'], 'Other')
        if sec not in _sec_data:
            _sec_data[sec] = {'count': 0, 'symbols': []}
        _sec_data[sec]['count']   += 1
        _sec_data[sec]['symbols'].append(o['symbol'])
    sector_leaders = sorted(
        [(s, d['count'], d['symbols']) for s, d in _sec_data.items()],
        key=lambda x: x[1], reverse=True
    )[:5]

    # Today's verdict: one-sentence human summary
    _regime = (market.get('regime', 'UNKNOWN') if market else 'UNKNOWN')
    verdict_sentence = _verdict_sentence(signal, _regime, best_score, len(entry_ready), reasons, sizing_pct)

    # Flat list kept for backward compatibility with automate.py consumers
    opportunities_flat = entry_ready + expired + wait_display + watch_display

    return {
        'generated_at':      generated_at,
        'nifty_now':         nifty_now_data,
        'groups': {
            'entry_ready': entry_ready,
            'expired':     expired,
            'wait':        wait_display,
            'watch':       watch_display,
            'skip':        skip_list,
        },
        'stats':             stats,
        'new_slots':         new_slots,
        'today_best':        today_best,
        'open_alerts':       open_alerts,
        'overall_signal':    signal,
        'sizing_pct':        sizing_pct,
        'reasons':           reasons,
        'best_score':        best_score,
        'market':            market,
        'drawdown':          drawdown,
        'opportunities':     opportunities_flat,
        'report_confidence': report_confidence,
        'sector_leaders':    sector_leaders,
        'verdict_sentence':  verdict_sentence,
        'vivek_section': (
            get_vivek_entry_data() if _VIVEK_SECTION_AVAILABLE else {}
        ),
    }


# ─────────────────────────────────────────────────────────────
# TERMINAL FORMATTER
# ─────────────────────────────────────────────────────────────

_DECISION_LABELS = {
    'GO':       'ENTER — CONDITIONS MET',
    'CAUTIOUS': 'CONSIDER — REDUCED SIZE',
    'NO_GO':    'DO NOT ENTER TODAY',
}

_DECISION_ICONS = {
    'GO':       '[GO  ]',
    'CAUTIOUS': '[WAIT]',
    'NO_GO':    '[STOP]',
}

_ACTION_ICONS = {
    'ENTRY_READY': '[  GO  ]',
    'EXPIRED':     '[ EXP  ]',
    'WAIT':        '[ WAIT ]',
    'WATCH':       '[ WTCH ]',
    'SKIP':        '[ SKIP ]',
    'DATA_ERR':    '[ ERR  ]',
}


def format_entry_report(data):
    W     = 72
    lines = []
    add   = lines.append

    def _sep():
        add('─' * W)

    def _sign(v):
        return '+' if v >= 0 else ''

    sig        = data.get('overall_signal', 'NO_GO')
    sizing_pct = data.get('sizing_pct', 0)
    reasons    = data.get('reasons', [])
    best_score = data.get('best_score', 0)
    groups     = data.get('groups', {})
    stats      = data.get('stats', {})
    new_slots  = data.get('new_slots', 0)
    today_best = data.get('today_best')
    market     = data.get('market') or {}
    drawdown   = data.get('drawdown') or {}
    nifty      = data.get('nifty_now', {})

    add('')
    add('═' * W)
    add('  ENTRY CONFIRMATION REPORT  —  Swing Screener')
    add(f"  Generated: {data.get('generated_at', '—')}")
    add('═' * W)

    # ── STRATEGY SIGNALS (VIVEK PRIMARY) ──────────────────────
    vivek_sec = data.get('vivek_section') or {}
    if _VIVEK_SECTION_AVAILABLE and vivek_sec:
        try:
            add(format_vivek_text(vivek_sec))
            _sep()
        except Exception as _e:
            _log.warning("vivek_entry_section text render failed: %s", _e)

    # ── TRADE DECISION ────────────────────────────────────────
    eff_risk       = drawdown.get('effective_risk') or 3000
    conv_sym       = today_best['symbol'] if today_best else '—'
    report_conf    = data.get('report_confidence')

    add('')
    add('  TRADE DECISION')
    _sep()
    add(f"  Decision   : {_DECISION_ICONS.get(sig, sig)}  {_DECISION_LABELS.get(sig, sig)}")
    add(f"  Signal     : {sig}")
    if best_score:
        add(f"  Conviction : {conv_sym}  {best_score}/100  {_stars(best_score)}")

    if sizing_pct:
        risk_amt = int(eff_risk * sizing_pct / 100)
        add(f"  Capital    : ₹{risk_amt:,} per trade  ({sizing_pct}% sizing)")
    else:
        add('  Capital    : ₹0  —  No trades permitted.')

    if report_conf is not None:
        filled = round(report_conf / 10)
        gauge  = '■' * filled + '░' * (10 - filled)
        add(f"  Confidence : {report_conf}%  {gauge}")

    if reasons:
        add('')
        add('  Reasons')
        add('  ' + '─' * (W - 2))
        for r in reasons:
            add(f"    + {r}")

    verdict_s = data.get('verdict_sentence', '')
    if verdict_s:
        add('')
        add("  Today's Verdict")
        add('  ' + '─' * (W - 2))
        add(f"    {verdict_s}")

    add('')
    add('  Next Review')
    add('    08:30 AM — Morning Brief')
    add('    09:50 AM — Entry Confirmation')
    _sep()

    # ── MARKET CONDITIONS ─────────────────────────────────────
    add('')
    add('  MARKET CONDITIONS')
    _sep()

    if nifty.get('price'):
        chg = nifty.get('chg_from_prev_close', 0) or 0
        add(f"  Nifty    : {nifty['price']:,.2f}  ({_sign(chg)}{chg:.2f}% vs prev close)")
    else:
        add('  Nifty    : data unavailable')

    regime  = market.get('regime', 'UNKNOWN')
    vix     = market.get('vix')
    vix_s   = market.get('vix_signal', '')
    add(f"  Regime   : {regime}")
    if vix:
        add(f"  VIX      : {vix:.1f}  ({vix_s})")

    dd_level = drawdown.get('alert_level', '—')
    eff_risk = drawdown.get('effective_risk')
    add(f"  Drawdown : {dd_level}" + (f"  (effective risk ₹{eff_risk:,.0f})" if eff_risk else ''))

    # ── UNIVERSE SUMMARY ──────────────────────────────────────
    add('')
    add('  UNIVERSE SUMMARY')
    _sep()

    n_scanned = stats.get('universe_scanned', '?')
    n_qual    = stats.get('qualified', 0)
    n_ready   = stats.get('entry_ready', 0)
    n_exp     = stats.get('expired', 0)
    n_wait    = stats.get('wait', 0)
    n_watch   = stats.get('watch', 0)
    n_skip    = stats.get('skip', 0)

    qual_rate = f"{n_ready / n_qual * 100:.1f}%" if n_qual else '—'
    add(f"  Scanned   : {n_scanned}    Qualified (score≥60): {n_qual}    Entry Conversion: {qual_rate}")
    add(f"  Entry Ready: {n_ready}    Expired: {n_exp}    Wait: {n_wait}    Watch: {n_watch}    Skip: {n_skip}")

    if today_best:
        tb = today_best
        add(f"  Today's Best : {tb['symbol']}  {tb['score']}/100  "
            f"{_stars(tb['score'])}  {tb.get('setup_type', '')}")

    add(f"  New Slots  : {new_slots}  ({MAX_POSITIONS} max − {MAX_POSITIONS - new_slots} open)")
    _sep()

    # ── GROUP SECTIONS ────────────────────────────────────────

    def _opp_block(o, idx, show_pretrade=True, priority_label=None):
        verdict  = o.get('action_group', o.get('verdict', ''))
        icon     = _ACTION_ICONS.get(o.get('action_group', ''), '[?]')
        price    = o.get('current_price')
        dev      = o.get('pct_deviation')
        price_s  = f"₹{price:,.2f}" if price else '—'

        prefix = priority_label if priority_label else f"#{idx}"
        add(f"\n  {prefix}  {o['symbol']}  {icon}  {_stars(o['score'])}  "
            f"{o['score']}/100  |  {o.get('setup_type', '—')}")
        add(f"  {'─' * 60}")
        add(f"  Entry zone : ₹{o['zone_low']:.2f}  –  ₹{o['zone_high']:.2f}")
        add(f"  Live price : {price_s}", )

        raw_verdict = o.get('verdict', '')
        if raw_verdict == 'IN ZONE':
            if dev is not None:
                add(f"               {dev:.0f}% into zone")
        elif raw_verdict == 'CHASING' and dev is not None:
            add(f"               {dev:.1f}% above zone")
        elif raw_verdict in ('NOT YET', 'SKIP') and dev is not None:
            add(f"               {dev:.1f}% below zone")

        pct_to_t1 = o.get('pct_to_t1')
        t1_str = f"₹{o['target_1']:.2f}" + (f"  (+{pct_to_t1:.1f}%)" if pct_to_t1 else '')
        add(f"  Stop / T1  : ₹{o['stop']:.2f}  |  {t1_str}  (R:R {o['rr_ratio']:.1f}:1)")
        add(f"  Hold / Conf: ~{o.get('expected_holding_days', '?')} days  "
            f"|  {o.get('confidence_pct', '?')}% confidence")

        tz_label = o.get('time_in_zone_label')
        if tz_label:
            add(f"  In Zone    : {tz_label}")

        earn = o.get('earnings_days')
        if earn is not None:
            if earn <= 5:
                earn_s = f"  🔴 {earn}d away — BLOCKED"
            elif earn <= 15:
                earn_s = f"  ⚠ {earn} days away"
            else:
                earn_s = f"  🟢 {earn} days away"
            add(f"  Earnings   :{earn_s}")

        pivots = o.get('floor_pivots')
        if pivots:
            cp = o.get('current_price')
            nearest = _nearest_pivot_label(cp, pivots) if cp else ''
            add(f"  Pivots     : S2 {pivots['S2']}  S1 {pivots['S1']}  "
                f"P {pivots['P']}  R1 {pivots['R1']}  R2 {pivots['R2']}"
                + (f"  ← {nearest}" if nearest else ''))

        if o.get('plan_expired'):
            add(f"  !! EXPIRED : price passed T1 ₹{o['target_1']:.2f}.")
            add(f"               Original plan is stale. Wait for next scan.")
        elif raw_verdict == 'IN ZONE' and show_pretrade:
            add(f"\n  → python3 pretrade_check.py {o['symbol']} "
                f"--entry {o['zone_low']:.2f} --stop {o['stop']:.2f}")

    # Entry Ready — tiered display
    er        = groups.get('entry_ready', [])
    er_elite  = [o for o in er if o['score'] >= 90]
    er_strong = [o for o in er if 80 <= o['score'] < 90]
    er_rest   = [o for o in er if o['score'] < 80]
    add('')
    add(f"  ── ENTRY READY ({len(er)})")
    add(f"  {'─' * 60}")
    if er:
        add('  IN ZONE right now. Run pretrade check before entering.')
        idx = 1
        if er_elite:
            add(f"\n  ★★★★★ Elite (90+)  —  {len(er_elite)} setup{'s' if len(er_elite) != 1 else ''}")
            for o in er_elite:
                _opp_block(o, idx, show_pretrade=True, priority_label='★★★★★ Elite')
                idx += 1
        show_strong  = er_strong[:10]
        extra_strong = er_strong[10:]
        if show_strong:
            add(f"\n  ★★★★☆ Strong (80–89)  —  {len(er_strong)} setup{'s' if len(er_strong) != 1 else ''}")
            for o in show_strong:
                _opp_block(o, idx, show_pretrade=True, priority_label='★★★★☆ Strong')
                idx += 1
        collapsed = len(extra_strong) + len(er_rest)
        if collapsed > 0:
            parts = []
            if extra_strong:
                parts.append(f"{len(extra_strong)} Strong")
            if er_rest:
                parts.append(f"{len(er_rest)} Good (70–79)")
            add(f"\n  +{collapsed} more qualifying setup{'s' if collapsed != 1 else ''}  ({', '.join(parts)})")
    else:
        add('  No setups are in their entry zone right now.')

    # Expired — compact table
    exp = groups.get('expired', [])
    n_exp_total = stats.get('expired', len(exp))
    if exp:
        add('')
        add(f"  ── EXPIRED ({n_exp_total})  — price already past T1. Plans are stale.")
        add(f"  {'─' * 60}")
        hdr = f"  {'Symbol':<12}  {'Score':>5}  {'Live':>10}  {'T1':>10}  {'Past T1':>8}"
        add(hdr)
        add(f"  {'─' * 54}")
        show_exp  = exp[:5]
        extra_exp = exp[5:]
        for o in show_exp:
            price  = o.get('current_price')
            t1     = o.get('target_1')
            price_s = f"₹{price:,.2f}" if price else '—'
            t1_s    = f"₹{t1:.2f}" if t1 else '—'
            if price and t1 and t1 > 0:
                past_pct = (price / t1 - 1) * 100
                past_s = f"+{past_pct:.1f}%"
            else:
                past_s = '—'
            add(f"  {o['symbol']:<12}  {o['score']:>5}  {price_s:>10}  {t1_s:>10}  {past_s:>8}")
        if extra_exp:
            names = ', '.join(o['symbol'] for o in extra_exp)
            add(f"\n  + {len(extra_exp)} more expired: {names}")

    # Wait
    wait = groups.get('wait', [])
    n_wait_total = stats.get('wait', len(wait))
    if wait:
        add('')
        label = f"WAIT ({len(wait)}" + (f' of {n_wait_total}' if n_wait_total > len(wait) else '') + ')'
        add(f"  ── {label}")
        add(f"  {'─' * 60}")
        add('  Above entry zone. Do not chase — wait for a pullback.')
        for i, o in enumerate(wait, 1):
            _opp_block(o, i, show_pretrade=False)

    # Watch — one-liner per setup
    watch = groups.get('watch', [])
    n_watch_total = stats.get('watch', len(watch))
    if watch:
        add('')
        label = f"WATCH ({len(watch)}" + (f' of {n_watch_total}' if n_watch_total > len(watch) else '') + ')'
        add(f"  ── {label}")
        add(f"  {'─' * 60}")
        for o in watch:
            price   = o.get('current_price')
            price_s = f"₹{price:,.2f}" if price else '—'
            zone_s  = f"₹{o['zone_low']:.2f}"
            add(f"  {o['symbol']:<12}  {_stars(o['score'])}  {o['score']}/100  "
                f"Current {price_s}  →  Entry zone ₹{o['zone_low']:.2f}  |  Wait for trigger.")

    # Skip — summarized by reason category
    skip = groups.get('skip', [])
    if skip:
        add('')
        add(f"  ── SKIP ({len(skip)})")
        add(f"  {'─' * 60}")
        gap_down = [o for o in skip if o.get('verdict') == 'SKIP']
        data_err = [o for o in skip if o.get('verdict') == 'DATA_ERR']
        other_sk = [o for o in skip if o.get('verdict') not in ('SKIP', 'DATA_ERR')]
        if gap_down:
            add(f"  {len(gap_down):<4}  — Gap-down (>1% below entry zone)")
        if data_err:
            add(f"  {len(data_err):<4}  — Data unavailable")
        if other_sk:
            add(f"  {len(other_sk):<4}  — Other")

    # Open position alerts
    alerts = data.get('open_alerts', [])
    if alerts:
        add('')
        add('  OPEN POSITION ALERTS')
        _sep()
        for a in alerts:
            add(f"  {a['symbol']:<10}  Entry ₹{a['entry']:.2f}  "
                f"Now ₹{a['current']:.2f}  ({_sign(a['chg_pct'])}{a['chg_pct']:.1f}%)")
            add(f"             {a['flag']}")

    # Sector Leaders
    sector_leaders = data.get('sector_leaders', [])
    if sector_leaders:
        add('')
        add('  SECTOR LEADERS')
        _sep()
        for sec, count, syms in sector_leaders:
            bar   = '█' * count
            label = f"{count} setup{'s' if count != 1 else ''}"
            sym_s = '  ' + ', '.join(syms) if syms else ''
            add(f"  {sec:<22}  {label:<12}  {bar}{sym_s}")
        _sep()

    # Daily stats footer
    add('')
    add('  DAILY STATS')
    _sep()
    hit_rate = round(n_ready / n_qual * 100) if n_qual else 0
    add(f"  {n_scanned} scanned  |  {n_qual} qualified  |  {n_ready} entry-ready  "
        f"|  {n_exp} expired")
    add(f"  {n_wait} wait  |  {n_watch} watch  |  {n_skip} skip")
    add(f"  Hit rate: {hit_rate}%  (entry-ready ÷ qualified)")
    _sep()

    add('')
    return '\n'.join(lines)


# ─────────────────────────────────────────────────────────────
# HTML FORMATTER
# ─────────────────────────────────────────────────────────────

def format_entry_html(data):
    """Card-based HTML layout for the grouped entry confirmation report."""
    import html as _h

    generated_at = data.get('generated_at', '—')
    signal       = data.get('overall_signal', 'NO_GO')
    sizing_pct   = data.get('sizing_pct', 0)
    reasons      = data.get('reasons', [])
    best_score   = data.get('best_score', 0)
    groups       = data.get('groups', {})
    stats        = data.get('stats', {})
    new_slots    = data.get('new_slots', 0)
    today_best   = data.get('today_best')

    _sig_cfg = {
        'GO':       ('#27ae60', '#d4edda', '#155724', '&#x2705;'),
        'CAUTIOUS': ('#f39c12', '#fff3cd', '#856404', '&#x26A0;'),
        'NO_GO':    ('#e74c3c', '#f8d7da', '#721c24', '&#x1F6AB;'),
    }
    sig_color, sig_bg, sig_fg, sig_icon = _sig_cfg.get(
        signal, ('#7f8c8d', '#f8f9fa', '#343a40', '&#x2014;'))
    decision_label = _DECISION_LABELS.get(signal, signal)

    market   = data.get('market') or {}
    drawdown = data.get('drawdown') or {}
    nifty    = data.get('nifty_now', {})

    regime       = market.get('regime', 'UNKNOWN')
    regime_color = {'BULL': '#27ae60', 'SIDEWAYS': '#f39c12', 'BEAR': '#e74c3c'}.get(regime, '#7f8c8d')
    vix          = market.get('vix')
    vix_s        = f"{vix:.1f}" if vix else '—'
    vix_label    = market.get('vix_label', '—')

    dd_level  = drawdown.get('alert_level', 'NORMAL')
    dd_color  = {'NORMAL': '#27ae60', 'CAUTION': '#f39c12', 'DANGER': '#e74c3c',
                 'STOP_TRADING': '#c0392b'}.get(dd_level, '#7f8c8d')
    eff_risk  = drawdown.get('effective_risk')

    nifty_price = nifty.get('price')
    nifty_chg   = nifty.get('chg_from_prev_close') or 0
    nifty_s     = f"&#8377;{nifty_price:,.2f}" if nifty_price else '—'
    nifty_chg_s = f"{nifty_chg:+.2f}%" if nifty_price else '—'
    nifty_col   = '#27ae60' if nifty_chg >= 0 else '#e74c3c'

    def _star_html(score):
        return _stars(score)

    def _opp_card_html(o, label_color, label_bg, label_fg, group_label, priority_label=None):
        price   = o.get('current_price')
        dev     = o.get('pct_deviation')
        price_s = f"&#8377;{price:,.2f}" if price else '—'
        raw_v   = o.get('verdict', '')

        if o.get('plan_expired'):
            action = (f'<div style="margin-top:8px;padding:8px 12px;background:#fff3cd;'
                      f'border-radius:4px;color:#856404;font-size:12px">&#x26A0; <strong>EXPIRED.</strong> '
                      f'Price has passed T1 &#8377;{o["target_1"]:.2f}. '
                      f'Plan is stale — wait for next scan to recalculate.</div>')
        elif raw_v == 'IN ZONE':
            if signal == 'NO_GO':
                bullet_html = ''.join(
                    f'<li style="margin-bottom:3px">{_h.escape(r)}</li>' for r in reasons[:4]
                )
                action = (
                    f'<div style="margin-top:8px;padding:8px 12px;background:#e8f4f8;'
                    f'border-radius:4px;color:#1a5276;font-size:12px">'
                    f'<strong>&#x2713; Technical setup is valid.</strong><br>'
                    f'<span style="opacity:0.85">Trade blocked by portfolio rules:</span>'
                    f'<ul style="margin:4px 0 0;padding-left:16px;line-height:1.6">'
                    f'{bullet_html}</ul></div>'
                )
            else:
                action = (f'<div style="margin-top:8px;padding:8px 12px;background:#d4edda;'
                          f'border-radius:4px;color:#155724;font-size:12px">&#x2705; VALID entry. '
                          f'Run <code>python3 pretrade_check.py {_h.escape(o["symbol"])}</code> then place order.</div>')
        elif raw_v == 'CHASING':
            dev_s = f"{dev:.1f}%" if dev is not None else '?'
            action = (f'<div style="margin-top:8px;padding:8px 12px;background:#fff3cd;'
                      f'border-radius:4px;color:#856404;font-size:12px">'
                      f'&#x26A0; {dev_s} above zone. Do not chase — wait for pullback.</div>')
        elif raw_v == 'NOT YET':
            dev_s = f"{dev:.1f}%" if dev is not None else '?'
            action = (f'<div style="margin-top:8px;padding:8px 12px;background:#e8f4f8;'
                      f'border-radius:4px;color:#1a5276;font-size:12px">'
                      f'&#x23F3; {dev_s} below zone. Monitor — may come to you.</div>')
        elif raw_v == 'SKIP':
            dev_s = f"{dev:.1f}%" if dev is not None else '?'
            action = (f'<div style="margin-top:8px;padding:8px 12px;background:#f8d7da;'
                      f'border-radius:4px;color:#721c24;font-size:12px">'
                      f'&#x26AB; Gap-down {dev_s} below zone. Invalidated today.</div>')
        else:
            action = ''

        pct_to_t1 = o.get('pct_to_t1')

        # Target % gains relative to entry zone low
        entry_ref = o['zone_low']
        t2        = o.get('target_2')
        t3        = o.get('target_3')
        rr_t1_v   = o.get('rr_t1') or o.get('rr_ratio', 0)
        rr_t2_v   = o.get('rr_t2') or o.get('rr_ratio', 0)
        rr_t3_v   = o.get('rr_t3')

        def _tgt_pct_html(tgt, color='#27ae60'):
            if not tgt or entry_ref <= 0:
                return ''
            pct = (tgt / entry_ref - 1) * 100
            return f' <span style="color:{color};font-size:11px">(+{pct:.1f}%)</span>'

        stop_pct_val = (o['stop'] / entry_ref - 1) * 100 if entry_ref > 0 else 0
        stop_pct_s   = f' <span style="color:#e74c3c;font-size:11px">({stop_pct_val:+.1f}%)</span>'
        t1_pct_html  = _tgt_pct_html(o['target_1'])
        t2_pct_html  = _tgt_pct_html(t2) if t2 else ''
        t3_pct_html  = _tgt_pct_html(t3, color='#8e44ad') if t3 else ''

        t2_row = ''
        if t2:
            t2_row = (
                f'<tr>'
                f'<td style="padding:2px 12px 2px 0;color:#7f8c8d"></td>'
                f'<td style="padding:2px 12px 2px 0"></td>'
                f'<td style="padding:2px 12px 2px 0;color:#7f8c8d">Target 2</td>'
                f'<td style="padding:2px 0;font-weight:bold;color:#2980b9">'
                f'&#8377;{t2:.2f}{t2_pct_html} &nbsp;RR 1:{rr_t2_v:.1f}</td></tr>'
            )
        t3_row = ''
        if t3 and rr_t3_v:
            t3_row = (
                f'<tr>'
                f'<td style="padding:2px 12px 2px 0;color:#7f8c8d"></td>'
                f'<td style="padding:2px 12px 2px 0"></td>'
                f'<td style="padding:2px 12px 2px 0;color:#7f8c8d">Target 3</td>'
                f'<td style="padding:2px 0;font-weight:bold;color:#8e44ad">'
                f'&#8377;{t3:.2f}{t3_pct_html} &nbsp;RR 1:{rr_t3_v:.1f}</td></tr>'
            )

        adx_v   = o.get('adx') or 0
        vol_v   = o.get('vol_ratio') or 0
        holding = o.get('expected_holding_days', '—')
        if adx_v > 35:
            trend_s = f'Strong (ADX {adx_v:.0f})'
        elif adx_v > 25:
            trend_s = f'Moderate (ADX {adx_v:.0f})'
        else:
            trend_s = f'Weak (ADX {adx_v:.0f})'
        meta_row = (
            f'<tr><td style="padding:6px 12px 2px 0;color:#7f8c8d;border-top:1px solid #f0f0f0">'
            f'Holding</td>'
            f'<td style="padding:6px 0 2px;border-top:1px solid #f0f0f0;font-size:11px;color:#555" colspan="3">'
            f'{_h.escape(str(holding))} &nbsp;|&nbsp; {_h.escape(trend_s)} &nbsp;|&nbsp; '
            f'Vol {vol_v:.1f}&times;</td></tr>'
        )

        # Time in zone row (ENTRY_READY only)
        tz_label = o.get('time_in_zone_label')
        tz_row   = ''
        if tz_label:
            tz_row = (f'<tr><td style="padding:3px 12px 3px 0;color:#7f8c8d">In Zone</td>'
                      f'<td style="padding:3px 0;color:#27ae60;font-weight:bold" colspan="3">'
                      f'{_h.escape(tz_label)}</td></tr>')

        # Earnings row — always shown for ENTRY_READY cards; N/A when data unavailable
        earn = o.get('earnings_days')
        is_er_card = o.get('action_group') == 'ENTRY_READY'
        earn_row = ''
        if earn is not None:
            if earn <= 5:
                earn_row = (f'<tr><td style="padding:3px 12px 3px 0;color:#7f8c8d">Earnings</td>'
                            f'<td style="padding:3px 0;color:#e74c3c;font-weight:bold" colspan="3">'
                            f'&#x1F534; {earn} days away &mdash; BLOCKED</td></tr>')
            elif earn <= 15:
                earn_row = (f'<tr><td style="padding:3px 12px 3px 0;color:#7f8c8d">Earnings</td>'
                            f'<td style="padding:3px 0;color:#f39c12;font-weight:bold" colspan="3">'
                            f'&#x26A0; {earn} days away</td></tr>')
            else:
                earn_row = (f'<tr><td style="padding:3px 12px 3px 0;color:#7f8c8d">Earnings</td>'
                            f'<td style="padding:3px 0;color:#27ae60" colspan="3">'
                            f'&#x1F7E2; {earn} days away</td></tr>')

        # Header: priority label on its own line when provided
        if priority_label:
            header_html = f"""
            <div style="margin-bottom:2px;font-size:11px;font-weight:bold;color:#1a5276;text-transform:uppercase;letter-spacing:0.5px">&#127919; {_h.escape(priority_label)}</div>
            <div style="display:flex;justify-content:space-between;align-items:flex-start;margin-bottom:10px">
              <div>
                <div style="font-size:16px;font-weight:bold;color:#2c3e50">{_h.escape(o['symbol'])}</div>
                <div style="font-size:13px;color:#7f8c8d;margin-top:2px">{_star_html(o['score'])} {o['score']}/100</div>
              </div>
              <span style="background:{label_bg};color:{label_fg};padding:4px 12px;border-radius:12px;font-size:12px;font-weight:bold;white-space:nowrap;margin-left:8px">{group_label}</span>
            </div>"""
        else:
            header_html = f"""
            <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:10px">
              <div>
                <span style="font-size:15px;font-weight:bold;color:#2c3e50">{_h.escape(o['symbol'])}</span>
                <span style="font-size:13px;color:#7f8c8d;margin-left:8px">{_star_html(o['score'])} {o['score']}/100</span>
              </div>
              <span style="background:{label_bg};color:{label_fg};padding:4px 12px;border-radius:12px;font-size:12px;font-weight:bold">{group_label}</span>
            </div>"""

        return f"""
        <div style="border:1px solid #dee2e6;border-radius:6px;padding:14px;margin-bottom:10px">
          {header_html}
          <table style="width:100%;font-size:12px;border-spacing:0">
            <tr>
              <td style="padding:3px 12px 3px 0;color:#7f8c8d;width:80px">Setup</td>
              <td style="padding:3px 12px 3px 0;font-weight:bold;color:#2c3e50">{_h.escape(o.get('setup_type', '—'))}</td>
              <td style="padding:3px 12px 3px 0;color:#7f8c8d;width:70px">Confidence</td>
              <td style="padding:3px 0">{o['confidence_pct']}%</td>
            </tr>
            <tr>
              <td style="padding:3px 12px 3px 0;color:#7f8c8d">Entry zone</td>
              <td style="padding:3px 12px 3px 0;font-weight:bold;color:#27ae60">&#8377;{o['zone_low']:.2f} – &#8377;{o['zone_high']:.2f}</td>
              <td style="padding:3px 12px 3px 0;color:#7f8c8d">Live price</td>
              <td style="padding:3px 0;font-weight:bold">{price_s}</td>
            </tr>
            <tr>
              <td style="padding:3px 12px 3px 0;color:#7f8c8d">Stop</td>
              <td style="padding:3px 12px 3px 0;font-weight:bold;color:#e74c3c">&#8377;{o['stop']:.2f}{stop_pct_s}</td>
              <td style="padding:3px 12px 3px 0;color:#7f8c8d">Target 1</td>
              <td style="padding:3px 0;font-weight:bold;color:#2980b9">&#8377;{o['target_1']:.2f}{t1_pct_html} &nbsp;RR 1:{rr_t1_v:.1f}</td>
            </tr>
            {t2_row}
            {t3_row}
            {tz_row}
            {earn_row}
            {meta_row}
          </table>
          {action}
        </div>"""

    def _group_html(title, icon, group_opps, label_color, label_bg, label_fg,
                    description, group_label, cap_total=None, show_all_names=False):
        if not group_opps:
            return ''
        cap_note = f' of {cap_total}' if cap_total and cap_total > len(group_opps) else ''
        cards = ''.join(_opp_card_html(o, label_color, label_bg, label_fg, group_label)
                        for o in group_opps)
        return f"""
        <div style="background:white;padding:20px;margin-top:2px">
          <h3 style="margin:0 0 6px;color:#2c3e50">{icon} {title} ({len(group_opps)}{cap_note})</h3>
          <p style="margin:0 0 14px;font-size:12px;color:#7f8c8d">{description}</p>
          {cards}
        </div>"""

    # Build group sections
    er    = groups.get('entry_ready', [])
    exp   = groups.get('expired', [])
    wait  = groups.get('wait', [])
    watch = groups.get('watch', [])
    skip  = groups.get('skip', [])

    # Entry ready: tiered display — Elite (90+) all, Strong (80-89) top 10, rest collapsed
    er_elite_h  = [o for o in er if o['score'] >= 90]
    er_strong_h = [o for o in er if 80 <= o['score'] < 90]
    er_rest_h   = [o for o in er if o['score'] < 80]

    er_section = ''
    if er:
        def _er_card(o, tier_label):
            return _opp_card_html(o, '#27ae60', '#d4edda', '#155724', 'ENTRY READY',
                                  priority_label=tier_label)

        elite_html  = ''.join(_er_card(o, '⭐ Elite') for o in er_elite_h)
        show_strong_h  = er_strong_h[:10]
        extra_strong_h = er_strong_h[10:]
        strong_html = ''.join(_er_card(o, '✦ Strong') for o in show_strong_h)

        collapsed_h = len(extra_strong_h) + len(er_rest_h)
        collapsed_html = ''
        if collapsed_h > 0:
            parts_h = []
            if extra_strong_h:
                parts_h.append(f'{len(extra_strong_h)} Strong')
            if er_rest_h:
                parts_h.append(f'{len(er_rest_h)} Good (70&ndash;79)')
            collapsed_html = (
                f'<div style="padding:12px;background:#f8f9fa;border-radius:6px;'
                f'font-size:13px;color:#6c757d;text-align:center;margin-top:8px">'
                f'+{collapsed_h} more qualifying setup{"s" if collapsed_h != 1 else ""} '
                f'({", ".join(parts_h)})</div>'
            )

        elite_section_html  = (
            f'<div style="margin-bottom:8px"><strong style="font-size:12px;color:#2c3e50;'
            f'text-transform:uppercase;letter-spacing:0.5px">&#11088; Elite (90+) &mdash; '
            f'{len(er_elite_h)} setup{"s" if len(er_elite_h) != 1 else ""}</strong></div>'
            f'{elite_html}'
        ) if er_elite_h else ''

        divider_html = '<div style="margin:16px 0;border-top:2px solid #dee2e6"></div>' \
                       if er_elite_h and show_strong_h else ''

        strong_section_html = (
            f'<div style="margin-bottom:8px"><strong style="font-size:12px;color:#2c3e50;'
            f'text-transform:uppercase;letter-spacing:0.5px">&#10025; Strong (80&ndash;89) &mdash; '
            f'{len(er_strong_h)} setup{"s" if len(er_strong_h) != 1 else ""}</strong></div>'
            f'{strong_html}'
        ) if show_strong_h else ''

        er_section = f"""
        <div style="background:white;padding:20px;margin-top:2px">
          <h3 style="margin:0 0 6px;color:#2c3e50">&#x2705; ENTRY READY ({len(er)})</h3>
          <p style="margin:0 0 14px;font-size:12px;color:#7f8c8d">IN ZONE right now. Run pretrade check before entering.</p>
          {elite_section_html}
          {divider_html}
          {strong_section_html}
          {collapsed_html}
        </div>"""
    else:
        er_section = """
        <div style="background:white;padding:20px;margin-top:2px">
          <h3 style="margin:0 0 6px;color:#7f8c8d">&#x2705; ENTRY READY (0)</h3>
          <p style="color:#7f8c8d;font-style:italic;font-size:13px">No setups are in their entry zone right now.</p>
        </div>"""

    # EXPIRED: compact table — top 5 rows + overflow names
    exp_section = ''
    if exp:
        n_exp_total = stats.get('expired', len(exp))
        exp_rows = ''
        for o in exp[:5]:
            price   = o.get('current_price')
            t1      = o.get('target_1')
            price_s = f"&#8377;{price:,.2f}" if price else '&mdash;'
            t1_s    = f"&#8377;{t1:.2f}" if t1 else '&mdash;'
            if price and t1 and t1 > 0:
                past_pct = (price / t1 - 1) * 100
                past_s = f'+{past_pct:.1f}%'
                past_c = '#27ae60'
            else:
                past_s, past_c = '&mdash;', '#7f8c8d'
            exp_rows += (
                f'<tr>'
                f'<td style="padding:6px 10px;font-weight:bold">{_h.escape(o["symbol"])}</td>'
                f'<td style="padding:6px 10px;text-align:center">{o["score"]}/100</td>'
                f'<td style="padding:6px 10px;text-align:center">{price_s}</td>'
                f'<td style="padding:6px 10px;text-align:center">{t1_s}</td>'
                f'<td style="padding:6px 10px;text-align:center;color:{past_c};font-weight:bold">{past_s}</td>'
                f'</tr>'
            )
        extra_exp = exp[5:]
        extra_names_html = ''
        if extra_exp:
            names = ', '.join(_h.escape(o['symbol']) for o in extra_exp)
            extra_names_html = (
                f'<p style="margin:10px 0 0;font-size:12px;color:#7f8c8d">'
                f'+ {len(extra_exp)} more expired: {names}</p>'
            )
        exp_section = f"""
        <div style="background:white;padding:20px;margin-top:2px">
          <h3 style="margin:0 0 6px;color:#856404">&#x23F0; EXPIRED ({n_exp_total})</h3>
          <p style="margin:0 0 12px;font-size:12px;color:#7f8c8d">Price has already passed T1. Plans are stale — wait for next scan.</p>
          <table style="width:100%;border-collapse:collapse;font-size:12px">
            <thead><tr style="background:#fff3cd;color:#856404">
              <th style="padding:6px 10px;text-align:left">Symbol</th>
              <th style="padding:6px 10px">Score</th>
              <th style="padding:6px 10px">Live</th>
              <th style="padding:6px 10px">T1</th>
              <th style="padding:6px 10px">Past T1</th>
            </tr></thead>
            <tbody>{exp_rows}</tbody>
          </table>
          {extra_names_html}
        </div>"""

    # WAIT: full cards (already capped at MAX_WAIT)
    wait_section  = _group_html('WAIT',     '&#x26A0;', wait,  '#856404', '#fff3cd', '#856404',
                                'Above entry zone. Do not chase — wait for a pullback.',
                                'WAIT', cap_total=stats.get('wait'))

    # WATCH: one-liner rows
    watch_section = ''
    if watch:
        n_watch_total = stats.get('watch', len(watch))
        cap_note = f' of {n_watch_total}' if n_watch_total > len(watch) else ''
        watch_rows = ''
        for o in watch:
            dev   = o.get('pct_deviation', 0) or 0
            watch_rows += (
                f'<tr>'
                f'<td style="padding:8px 10px;font-weight:bold">{_h.escape(o["symbol"])}</td>'
                f'<td style="padding:8px 10px">{_star_html(o["score"])} {o["score"]}/100</td>'
                f'<td style="padding:8px 10px;text-align:center;color:#7f8c8d">{dev:.1f}% from entry</td>'
                f'<td style="padding:8px 10px;color:#1a5276;font-size:12px">&#x23F3; Wait for price to enter zone.</td>'
                f'</tr>'
            )
        watch_section = f"""
        <div style="background:white;padding:20px;margin-top:2px">
          <h3 style="margin:0 0 6px;color:#1a5276">&#x1F440; WATCH ({len(watch)}{cap_note})</h3>
          <p style="margin:0 0 12px;font-size:12px;color:#7f8c8d">Below zone. May come into zone — monitor.</p>
          <table style="width:100%;border-collapse:collapse;font-size:12px">
            <tbody>{watch_rows}</tbody>
          </table>
        </div>"""

    skip_section = ''
    if skip:
        gap_down_h = [o for o in skip if o.get('verdict') == 'SKIP']
        data_err_h = [o for o in skip if o.get('verdict') == 'DATA_ERR']
        other_sk_h = [o for o in skip if o.get('verdict') not in ('SKIP', 'DATA_ERR')]
        skip_cat_rows = ''
        if gap_down_h:
            skip_cat_rows += (f'<tr><td style="padding:6px 10px;font-weight:bold;color:#2c3e50">'
                              f'{len(gap_down_h)}</td>'
                              f'<td style="padding:6px 10px;color:#7f8c8d">Gap-down (&gt;1% below entry zone)</td></tr>')
        if data_err_h:
            skip_cat_rows += (f'<tr><td style="padding:6px 10px;font-weight:bold;color:#2c3e50">'
                              f'{len(data_err_h)}</td>'
                              f'<td style="padding:6px 10px;color:#7f8c8d">Data unavailable</td></tr>')
        if other_sk_h:
            skip_cat_rows += (f'<tr><td style="padding:6px 10px;font-weight:bold;color:#2c3e50">'
                              f'{len(other_sk_h)}</td>'
                              f'<td style="padding:6px 10px;color:#7f8c8d">Other</td></tr>')
        skip_section = f"""
        <div style="background:white;padding:20px;margin-top:2px">
          <h3 style="margin:0 0 8px;color:#7f8c8d">&#x26AB; SKIP ({len(skip)})</h3>
          <table style="border-collapse:collapse;font-size:13px">
            <tbody>{skip_cat_rows}</tbody>
          </table>
        </div>"""

    # Open alerts
    alert_section = ''
    alerts = data.get('open_alerts', [])
    if alerts:
        rows = ''
        for a in alerts:
            cc = '#27ae60' if a['chg_pct'] >= 0 else '#e74c3c'
            rows += (f'<tr>'
                     f'<td style="padding:8px 10px;font-weight:bold">{_h.escape(a["symbol"])}</td>'
                     f'<td style="padding:8px 10px;text-align:center">&#8377;{a["entry"]:.2f}</td>'
                     f'<td style="padding:8px 10px;text-align:center">&#8377;{a["current"]:.2f}</td>'
                     f'<td style="padding:8px 10px;text-align:center;color:{cc};font-weight:bold">{a["chg_pct"]:+.1f}%</td>'
                     f'<td style="padding:8px 10px;color:#e74c3c">{_h.escape(a["flag"])}</td>'
                     f'</tr>')
        alert_section = f"""
        <div style="background:white;padding:20px;margin-top:2px">
          <h3 style="margin:0 0 12px;color:#e74c3c">&#9888; Open Position Alerts</h3>
          <table style="width:100%;border-collapse:collapse;font-size:13px">
            <thead><tr style="background:#e74c3c;color:white">
              <th style="padding:8px 10px;text-align:left">Symbol</th>
              <th style="padding:8px 10px">Entry</th><th style="padding:8px 10px">Now</th>
              <th style="padding:8px 10px">Change</th><th style="padding:8px 10px;text-align:left">Alert</th>
            </tr></thead>
            <tbody>{rows}</tbody>
          </table>
        </div>"""

    # Decision card helpers
    reasons_html = ''
    for r in reasons:
        reasons_html += f'<li style="margin-bottom:5px">{_h.escape(r)}</li>'
    if not reasons_html:
        reasons_html = '<li>All conditions evaluated — see opportunity groups below.</li>'

    eff_risk    = drawdown.get('effective_risk') or 3000
    conv_sym    = today_best['symbol'] if today_best else '&mdash;'
    report_conf = data.get('report_confidence')
    verdict_s   = data.get('verdict_sentence', '')

    if sizing_pct:
        risk_amt = int(eff_risk * sizing_pct / 100)
        capital_s = f'&#8377;{risk_amt:,} per trade &nbsp;({sizing_pct}% sizing)'
        capital_c = sig_color
    else:
        capital_s = '&#8377;0 &mdash; No trades permitted.'
        capital_c = '#e74c3c'

    conviction_row = ''
    if best_score:
        conviction_row = (
            f'<tr><td style="padding:5px 10px;color:#7f8c8d;font-size:12px">Highest Conviction</td>'
            f'<td style="padding:5px 10px;font-weight:bold;font-size:13px">'
            f'{conv_sym} &nbsp; {best_score}/100 &nbsp; {_star_html(best_score)}</td></tr>'
        )

    conf_row = ''
    if report_conf is not None:
        filled    = round(report_conf / 10)
        bar_color = '#27ae60' if report_conf >= 70 else '#f39c12' if report_conf >= 50 else '#e74c3c'
        conf_row  = (
            f'<tr><td style="padding:5px 10px;color:#7f8c8d;font-size:12px">Confidence</td>'
            f'<td style="padding:5px 10px;font-size:13px">'
            f'<strong>{report_conf}%</strong> &nbsp;'
            f'<span style="display:inline-block;width:120px;height:10px;background:#e0e0e0;border-radius:5px;vertical-align:middle;overflow:hidden">'
            f'<span style="display:block;width:{report_conf}%;height:100%;background:{bar_color};border-radius:5px"></span>'
            f'</span></td></tr>'
        )

    # Universe summary card
    n_scanned = stats.get('universe_scanned', '?')
    n_qual    = stats.get('qualified', 0)
    n_ready   = stats.get('entry_ready', 0)
    n_exp     = stats.get('expired', 0)
    n_wait    = stats.get('wait', 0)
    n_watch   = stats.get('watch', 0)
    n_skip    = stats.get('skip', 0)
    hit_rate  = round(n_ready / n_qual * 100) if n_qual else 0
    qual_rate_html = f"{n_ready / n_qual * 100:.1f}%" if n_qual else '&mdash;'
    tb_s      = f"{today_best['symbol']} &mdash; {today_best['score']}/100 {_star_html(today_best['score'])}" if today_best else '&mdash;'

    dd_risk_s = f'Effective risk &#8377;{eff_risk:,.0f}' if eff_risk else 'No active drawdown'

    # Sector leaders section
    sector_leaders = data.get('sector_leaders', [])
    sector_html = ''
    if sector_leaders:
        sec_rows = ''
        max_count = sector_leaders[0][1] if sector_leaders else 1
        for sec, count, syms in sector_leaders:
            bar_pct  = int(count / max(max_count, 1) * 100)
            label    = f"{count} setup{'s' if count != 1 else ''}"
            syms_str = ', '.join(_h.escape(s) for s in syms)
            sec_rows += (
                f'<tr>'
                f'<td style="padding:6px 10px;font-weight:bold;width:140px">{_h.escape(sec)}</td>'
                f'<td style="padding:6px 10px;color:#7f8c8d;width:80px">{label}</td>'
                f'<td style="padding:6px 10px">'
                f'<div style="background:#3498db;height:10px;border-radius:5px;width:{bar_pct}%;min-width:6px;margin-bottom:4px"></div>'
                f'<div style="font-size:11px;color:#7f8c8d">{syms_str}</div>'
                f'</td>'
                f'</tr>'
            )
        sector_html = f"""
        <div style="background:#f8f9fa;padding:20px;margin-top:2px;border-left:3px solid #3498db">
          <h3 style="margin:0 0 12px;color:#2c3e50">&#127759; Sector Leaders</h3>
          <table style="width:100%;border-collapse:collapse;font-size:13px">
            <tbody>{sec_rows}</tbody>
          </table>
        </div>"""

    # VIVEK strategy signals card (rendered before DECISION CARD)
    _vivek_html_card = ''
    if _VIVEK_SECTION_AVAILABLE:
        try:
            vivek_sec = data.get('vivek_section') or {}
            _vivek_html_card = format_vivek_html(vivek_sec)
        except Exception as _ve:
            _log.warning("vivek_entry_section HTML render failed: %s", _ve)

    return f"""<html><body style="font-family:Arial,sans-serif;max-width:800px;margin:auto;padding:20px;background:#f5f6fa">

    <div style="background:#2c3e50;color:white;padding:20px;border-radius:8px 8px 0 0">
      <h2 style="margin:0">&#128203; Entry Confirmation Report</h2>
      <p style="margin:5px 0;opacity:0.8">Swing Screener &nbsp;|&nbsp; {_h.escape(generated_at)}</p>
    </div>

    <!-- VIVEK STRATEGY SIGNALS -->
    {_vivek_html_card}

    <!-- DECISION CARD -->
    <div style="background:{sig_bg};border-left:5px solid {sig_color};padding:20px;margin-top:2px">
      <div style="font-size:11px;text-transform:uppercase;color:{sig_fg};letter-spacing:1px;margin-bottom:8px;opacity:0.7">Trade Decision</div>
      <div style="font-size:22px;font-weight:bold;color:{sig_fg};margin-bottom:12px">{sig_icon}&nbsp; {decision_label}</div>
      <table style="font-size:13px;border-spacing:0">
        <tr>
          <td style="padding:5px 10px;color:#7f8c8d;font-size:12px">Signal</td>
          <td style="padding:5px 10px;font-weight:bold;font-size:13px;color:{sig_color}">{signal}</td>
        </tr>
        {conviction_row}
        <tr>
          <td style="padding:5px 10px;color:#7f8c8d;font-size:12px">Suggested Capital</td>
          <td style="padding:5px 10px;font-weight:bold;font-size:13px;color:{capital_c}">{capital_s}</td>
        </tr>
        {conf_row}
      </table>
      <div style="margin-top:14px">
        <div style="font-size:11px;text-transform:uppercase;color:{sig_fg};letter-spacing:0.8px;margin-bottom:6px;opacity:0.7">Reasons</div>
        <ul style="margin:0;padding-left:18px;font-size:13px;color:{sig_fg};line-height:1.7">{reasons_html}</ul>
      </div>
      <div style="margin-top:14px;border-top:1px solid rgba(255,255,255,0.2);padding-top:12px">
        <div style="font-size:11px;text-transform:uppercase;color:{sig_fg};letter-spacing:0.8px;margin-bottom:6px;opacity:0.7">Today's Verdict</div>
        <div style="font-size:13px;color:{sig_fg};line-height:1.6;font-style:italic">{_h.escape(verdict_s)}</div>
      </div>
      <div style="margin-top:14px;font-size:12px;color:{sig_fg};opacity:0.75">
        Next Review &nbsp;&mdash;&nbsp; 08:30 AM Morning Brief &nbsp;|&nbsp; 09:50 AM Entry Confirmation
      </div>
    </div>

    <!-- MARKET CONDITIONS -->
    <div style="background:white;padding:20px;margin-top:2px">
      <h3 style="margin:0 0 14px;color:#2c3e50">&#128200; Market Conditions</h3>
      <table style="width:100%;border-spacing:8px">
        <tr>
          <td style="border:1px solid #dee2e6;border-radius:6px;padding:14px;text-align:center;width:33%">
            <div style="font-size:10px;text-transform:uppercase;color:#7f8c8d;letter-spacing:0.8px;margin-bottom:6px">Nifty 50</div>
            <div style="font-size:20px;font-weight:bold;color:#2c3e50">{nifty_s}</div>
            <div style="font-size:13px;color:{nifty_col};font-weight:bold">{nifty_chg_s}</div>
          </td>
          <td style="border:1px solid #dee2e6;border-radius:6px;padding:14px;text-align:center;width:33%">
            <div style="font-size:10px;text-transform:uppercase;color:#7f8c8d;letter-spacing:0.8px;margin-bottom:6px">Market Regime</div>
            <div style="font-size:20px;font-weight:bold;color:{regime_color}">{regime}</div>
            <div style="font-size:12px;color:#7f8c8d">VIX: {vix_s} ({vix_label})</div>
          </td>
          <td style="border:1px solid #dee2e6;border-radius:6px;padding:14px;text-align:center;width:33%">
            <div style="font-size:10px;text-transform:uppercase;color:#7f8c8d;letter-spacing:0.8px;margin-bottom:6px">Drawdown</div>
            <div style="font-size:20px;font-weight:bold;color:{dd_color}">{dd_level}</div>
            <div style="font-size:12px;color:#7f8c8d">{dd_risk_s}</div>
          </td>
        </tr>
      </table>
    </div>

    <!-- UNIVERSE SUMMARY -->
    <div style="background:#f8f9fa;padding:16px 20px;margin-top:2px;border-left:3px solid #3498db">
      <div style="font-size:11px;text-transform:uppercase;color:#7f8c8d;letter-spacing:0.8px;margin-bottom:10px">Universe Summary</div>
      <table style="border-spacing:0;font-size:13px"><tr>
        <td style="padding:0 16px 0 0;color:#7f8c8d">Scanned: <strong style="color:#2c3e50">{n_scanned}</strong></td>
        <td style="padding:0 16px 0 0;color:#7f8c8d">Qualified: <strong style="color:#2c3e50">{n_qual}</strong></td>
        <td style="padding:0 16px 0 0;color:#27ae60">Entry Ready: <strong>{n_ready}</strong></td>
        <td style="padding:0 16px 0 0;color:#856404">Expired: <strong>{n_exp}</strong></td>
        <td style="padding:0 16px 0 0;color:#f39c12">Wait: <strong>{n_wait}</strong></td>
        <td style="padding:0 16px 0 0;color:#1a5276">Watch: <strong>{n_watch}</strong></td>
        <td style="padding:0;color:#7f8c8d">Skip: <strong>{n_skip}</strong></td>
      </tr></table>
      <table style="border-spacing:0;margin-top:10px;font-size:12px;color:#7f8c8d"><tr>
        <td style="padding:0 8px 0 0">Today&rsquo;s Best: <strong style="color:#2c3e50">{tb_s}</strong></td>
        <td style="padding:0 8px;color:#dee2e6">&nbsp;|&nbsp;</td>
        <td style="padding:0 8px">New Slots: <strong style="color:#2c3e50">{new_slots}</strong> ({MAX_POSITIONS} max &minus; {MAX_POSITIONS - new_slots} open)</td>
        <td style="padding:0 8px;color:#dee2e6">&nbsp;|&nbsp;</td>
        <td style="padding:0 8px">Hit Rate: <strong style="color:#2c3e50">{hit_rate}%</strong></td>
        <td style="padding:0 8px;color:#dee2e6">&nbsp;|&nbsp;</td>
        <td style="padding:0 0 0 8px">Entry Conversion: <strong style="color:#2c3e50">{qual_rate_html}</strong></td>
      </tr></table>
    </div>

    {er_section}
    {exp_section}
    {wait_section}
    {watch_section}
    {skip_section}
    {alert_section}
    {sector_html}

    <div style="background:#f8f9fa;padding:15px;margin-top:2px;border-radius:0 0 8px 8px;font-size:12px;color:#6c757d">
      &#9888; Enter trades only after 9:45 AM once opening volatility settles.<br>
      &#9888; Max 1% risk per trade. Never exceed {MAX_POSITIONS} positions.<br>
      &#9888; Before any new swing entry &#8594; <strong>python3 pretrade_check.py SYMBOL</strong>
    </div>

    </body></html>"""


# ─────────────────────────────────────────────────────────────
# ENTRY POINT
# ─────────────────────────────────────────────────────────────

def print_entry_report():
    print(format_entry_report(get_entry_confirmation()))


if __name__ == '__main__':
    print_entry_report()
