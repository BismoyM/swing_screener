#!/usr/bin/env python3
"""
pretrade_check.py — Pre-Trade Go/No-Go Checklist
Run before entering ANY new swing trade. Gets a structured verdict from live data.

Usage:
    python3 pretrade_check.py CAPLIPOINT
    python3 pretrade_check.py AZAD --entry 2450 --stop 2380 --shares 13
    python3 pretrade_check.py THANGAMAYL --entry 7500 --stop 7200 --shares 4

Checks run (10 points):
    1.  Market regime       (BULL/SIDEWAYS/BEAR)
    2.  Open position count (vs MAX_POSITIONS = 10)
    3.  Duplicate position  (already holding this symbol?)
    4.  Earnings risk       (any earnings in next 10 days?)
    5.  Price vs EMA21      (uptrend present?)
    6.  RSI zone            (45–72 = momentum zone)
    7.  ADX trend strength  (>20 trend forming, >25 trending)
    8.  Volume confirmation (≥1.5× avg = breakout quality)
    9.  Risk sizing         (stop distance / max loss vs 1% rule)
   10.  Portfolio drawdown  (capital health — size restrictions?)

Verdict: GO / CAUTION / NO-GO
"""

import sys
import argparse
from datetime import date

import pandas as pd
import yfinance as yf

from journal import get_open_trades
from drawdown import get_drawdown_stats
from config import CAPITAL, MAX_POSITIONS

# ── optional API clients (graceful if not installed/configured) ─────────────
try:
    from news_client import get_stock_news, news_sentiment_summary as _news_summary
    _NEWS_AVAILABLE = True
except ImportError:
    _NEWS_AVAILABLE = False

# ── Config ─────────────────────────────────────────────────────
MAX_POS   = MAX_POSITIONS
BASE_RISK = int(CAPITAL * 0.01)  # 1% risk per trade

PASS_ICON = '✅'
WARN_ICON = '⚠️ '
FAIL_ICON = '❌'


# ─────────────────────────────────────────────────────────────
# DATA HELPERS
# ─────────────────────────────────────────────────────────────

def _fetch_nifty_regime() -> str:
    """Return 'BULL', 'SIDEWAYS', 'BEAR', or 'UNKNOWN' for the current Nifty regime."""
    try:
        nifty_df = yf.Ticker('^NSEI').history(period='300d')
        if len(nifty_df) < 200:
            return 'UNKNOWN'
        nc    = nifty_df['Close']
        ne200 = float(nc.ewm(span=200, adjust=False).mean().iloc[-1])
        ne21  = float(nc.ewm(span=21,  adjust=False).mean().iloc[-1])
        ne50  = float(nc.ewm(span=50,  adjust=False).mean().iloc[-1])
        np_   = float(nc.iloc[-1])
        nd    = nc.diff()
        nr    = float((100 - 100 / (1 + nd.clip(lower=0).rolling(14).mean() /
                      (-nd.clip(upper=0)).rolling(14).mean())).iloc[-1])
        bull  = sum([np_ > ne200, np_ > ne21, ne21 > ne50, nr > 55])
        bear  = sum([np_ < ne200, np_ < ne21, ne21 < ne50, nr < 45])
        return 'BULL' if bull >= 3 else ('BEAR' if bear >= 3 else 'SIDEWAYS')
    except Exception:
        return 'UNKNOWN'


def _fetch_stock_data(symbol: str):
    """
    Fetch OHLCV and compute EMA21, RSI, ADX, ATR, volume ratio.
    Tries NS then BO suffixes, and escalates period to get sufficient rows.
    Returns dict or None on failure.
    """
    import pandas as pd

    def _try_fetch(ticker_str: str):
        ticker = yf.Ticker(ticker_str)
        for period in ("80d", "200d", "1y", "2y"):
            try:
                df = ticker.history(period=period)
                if not df.empty and len(df) >= 15:
                    return df
            except Exception:
                continue
        return None

    df = _try_fetch(f"{symbol}.NS")
    if df is None:
        df = _try_fetch(f"{symbol}.BO")

    # Last resort: fast_info for current price only (e.g. GSPL which has broken history)
    if df is None or len(df) < 2:
        for suffix in (".NS", ".BO"):
            try:
                fi = yf.Ticker(f"{symbol}{suffix}").fast_info
                price = float(fi.last_price)
                if price and price > 0:
                    return {
                        'price':     price,
                        'ema21':     None,
                        'ema50':     None,
                        'rsi':       None,
                        'adx':       None,
                        'atr':       None,
                        'vol_ratio': None,
                        'limited_data': True,
                    }
            except Exception:
                continue

        # Marketstack fallback (uses MARKETSTACK_KEY from credentials.py)
        try:
            from marketstack_client import get_ohlcv_fallback as _mstack
            df = _mstack(symbol, days=120)
        except ImportError:
            df = None

        # Twelve Data fallback (uses TWELVEDATA_KEY — better NSE coverage)
        if df is None:
            try:
                from external_apis import get_twelvedata_ohlcv as _td
                df = _td(symbol, outputsize=120)
            except Exception:
                df = None

        # Alpha Vantage fallback (uses ALPHAVANTAGE_KEY — via BSE code)
        if df is None:
            try:
                from external_apis import get_alphavantage_ohlcv as _av
                df = _av(symbol)
            except Exception:
                df = None

        if df is None:
            return None

    try:
        close = df['Close']
        high  = df['High']
        low   = df['Low']

        ema21 = float(close.ewm(span=21, adjust=False).mean().iloc[-1])
        ema50 = float(close.ewm(span=50, adjust=False).mean().iloc[-1])

        # RSI(14)
        delta = close.diff()
        gain  = delta.clip(lower=0).rolling(14).mean()
        loss  = (-delta.clip(upper=0)).rolling(14).mean()
        rsi   = float((100 - 100 / (1 + gain / loss)).iloc[-1])

        # ATR(14)
        tr  = pd.concat([
            high - low,
            (high - close.shift()).abs(),
            (low  - close.shift()).abs(),
        ], axis=1).max(axis=1)
        atr = float(tr.rolling(14).mean().iloc[-1])

        # ADX(14)
        hi_shift  = high.shift(1)
        lo_shift  = low.shift(1)
        up_move   = high - hi_shift
        dn_move   = lo_shift - low
        plus_dm   = up_move.clip(lower=0).where(up_move > dn_move, 0)
        minus_dm  = dn_move.clip(lower=0).where(dn_move > up_move, 0)
        atr14     = tr.rolling(14).mean()
        plus_di   = (plus_dm.rolling(14).mean() / atr14).fillna(0) * 100
        minus_di  = (minus_dm.rolling(14).mean() / atr14).fillna(0) * 100
        dx        = ((plus_di - minus_di).abs() / (plus_di + minus_di + 1e-9)) * 100
        adx       = float(dx.rolling(14).mean().iloc[-1])

        # Volume ratio
        vol_ratio = float(df['Volume'].tail(3).mean()) / float(df['Volume'].tail(20).mean())

        price = float(close.iloc[-1])

        return {
            'price':     price,
            'ema21':     ema21,
            'ema50':     ema50,
            'rsi':       rsi,
            'adx':       adx,
            'atr':       atr,
            'vol_ratio': vol_ratio,
        }
    except Exception:
        return None


def _fetch_live_price(symbol: str):
    """
    Minimal fetch — only the last 5 trading days of price data.
    ~10× faster than the 80d download used by _fetch_stock_data().

    Returns {'price': float} or None on failure.
    """
    try:
        df = yf.Ticker(f"{symbol}.NS").history(period="5d")
        if df.empty:
            return None
        return {'price': float(df['Close'].iloc[-1])}
    except Exception:
        return None


def _get_indicators(symbol: str) -> dict:
    """
    Phase 5 — read indicators from snapshot when available.

    Strategy:
      1. snapshot.get_latest(symbol) — fresh snapshot (< 6h)?
         → use snapshot EMA21/RSI/ADX/ATR/vol_ratio + live price (5d fetch)
      2. No snapshot or stale?
         → full 80d download + recalculate (existing _fetch_stock_data path)

    Extra keys vs _fetch_stock_data():
      source        : 'snapshot' | 'live'
      snap_time     : ISO timestamp of scan (snapshot path only)
      score         : screener score (snapshot path only)
      recommendation: ENTRY_READY / WATCH / WAIT / SKIP (snapshot path only)
    """
    # ── Path 1: snapshot ─────────────────────────────────────
    try:
        import snapshot as _snap
        snap = _snap.get_latest(symbol)
        if snap and snap.get('ema21') and snap.get('rsi') and snap.get('atr'):
            _, is_stale = _snap.snapshot_freshness(snap.get('scan_time', ''))
            if not is_stale:
                live = _fetch_live_price(symbol)
                price = live['price'] if live else snap.get('close')
                if price:
                    return {
                        'price':          price,
                        'ema21':          snap['ema21'],
                        'ema50':          snap.get('ema50'),
                        'rsi':            snap['rsi'],
                        'adx':            snap['adx'],
                        'atr':            snap['atr'],
                        'vol_ratio':      snap['volume_ratio'],
                        'source':         'snapshot',
                        'snap_time':      snap.get('scan_time', '')[:16],
                        'score':          snap.get('score'),
                        'recommendation': snap.get('recommendation'),
                        'market_regime':  snap.get('market_regime'),
                    }
    except Exception:
        pass

    # ── Path 2: full download (fallback) ─────────────────────
    data = _fetch_stock_data(symbol)
    if data:
        data['source'] = 'live'
    return data


    """
    Quick Nifty regime check.
    Returns 'BULL' / 'SIDEWAYS' / 'BEAR' / 'UNKNOWN'.
    """
    try:
        df = yf.Ticker('^NSEI').history(period='300d')
        if df.empty or len(df) < 200:
            return 'UNKNOWN'

        close  = df['Close']
        ema200 = float(close.ewm(span=200, adjust=False).mean().iloc[-1])
        ema21  = float(close.ewm(span=21,  adjust=False).mean().iloc[-1])
        ema50  = float(close.ewm(span=50,  adjust=False).mean().iloc[-1])
        price  = float(close.iloc[-1])

        # RSI
        delta  = close.diff()
        gain   = delta.clip(lower=0).rolling(14).mean()
        loss   = (-delta.clip(upper=0)).rolling(14).mean()
        rsi    = float((100 - 100 / (1 + gain / loss)).iloc[-1])

        bull = sum([price > ema200, price > ema21, ema21 > ema50, rsi > 55])
        bear = sum([price < ema200, price < ema21, ema21 < ema50, rsi < 45])

        if bull >= 3:
            return 'BULL'
        elif bear >= 3:
            return 'BEAR'
        return 'SIDEWAYS'
    except Exception:
        return 'UNKNOWN'


def _check_earnings(symbol: str, days_ahead: int = 10):
    """
    Return (days, has_data) tuple.
      days     : int days to next earnings if within days_ahead, else None
      has_data : True if calendar data was found; False if absent/empty
    Tries yfinance first, then Finnhub (FINNHUB_KEY in credentials.py) as fallback.
    """
    try:
        cal = yf.Ticker(f"{symbol}.NS").calendar
        if cal and 'Earnings Date' in cal:
            ed = cal['Earnings Date']
            if isinstance(ed, (list, tuple)) and ed:
                ed = ed[0]
            if hasattr(ed, 'date'):
                ed = ed.date()
            elif hasattr(ed, 'to_pydatetime'):
                ed = ed.to_pydatetime().date()
            days = (ed - date.today()).days
            return (days if 0 <= days <= days_ahead else None), True
    except Exception:
        pass

    # Finnhub fallback (needs FINNHUB_KEY)
    try:
        from external_apis import get_finnhub_earnings
        result = get_finnhub_earnings(symbol)
        if result:
            days = result["days_away"]
            return (days if 0 <= days <= days_ahead else None), True
    except Exception:
        pass

    return None, False


def _sector_of(symbol: str) -> str:
    """Look up sector for a symbol from config.SECTOR_MAP."""
    try:
        from config import SECTOR_MAP
        for sector, syms in SECTOR_MAP.items():
            if symbol.upper() in syms:
                return sector
    except Exception:
        pass
    return 'Unknown'


# ─────────────────────────────────────────────────────────────
# CHECKLIST ENGINE
# ─────────────────────────────────────────────────────────────

def run_pretrade_check(symbol: str,
                       entry_price: float = None,
                       stop_price:  float = None,
                       shares:      int   = None) -> dict:
    """
    Run all 10 pre-trade checks for a given symbol.

    Data source (Phase 5):
      - Indicators (EMA21/RSI/ADX/ATR/vol_ratio) read from snapshot when fresh.
      - Live price fetched separately (5d, fast) when using snapshot path.
      - Falls back to full 80d download if snapshot is stale or symbol not scanned.

    Returns dict:
        symbol        : str
        checks        : [(icon, text, level)] where level = 'pass'|'warn'|'fail'
        fails         : int
        warns         : int
        verdict       : 'GO' | 'CAUTION' | 'NO-GO'
        stock_data    : raw indicator dict (includes 'source': 'snapshot'|'live')
        regime        : 'BULL' | 'SIDEWAYS' | 'BEAR' | 'UNKNOWN'
        drawdown      : drawdown stats dict
        data_source   : 'snapshot' | 'live'
    """
    symbol = symbol.upper()
    checks = []

    # --- Fetch all data upfront (Phase 5: snapshot-first) --------
    print(f"  Fetching data for {symbol}...", end=' ', flush=True)
    stock = _get_indicators(symbol)
    source = stock.get('source', 'live') if stock else 'live'
    if source == 'snapshot':
        snap_ts = stock.get('snap_time', '')
        print(f"done (📸 snapshot {snap_ts})")
    else:
        print("done (🌐 live)")

    # Regime: use snapshot's stored regime when available, else live fetch
    snap_regime = (stock or {}).get('market_regime') if source == 'snapshot' else None
    if snap_regime and snap_regime != 'UNKNOWN':
        regime = snap_regime
        print(f"  Regime from snapshot: {regime}")
    else:
        print(f"  Checking Nifty regime...", end=' ', flush=True)
        regime = _fetch_nifty_regime()
        print(regime)

    print(f"  Checking earnings calendar...", end=' ', flush=True)
    earnings_days, earnings_has_data = _check_earnings(symbol)
    if earnings_days is not None:
        print(f"{earnings_days} day(s)")
    elif earnings_has_data:
        print("none in 10d")
    else:
        print("no data — verify manually")

    # News sentiment (optional — needs GNEWS_API_KEY or NEWSAPI_KEY)
    news_data = None
    if _NEWS_AVAILABLE:
        print(f"  Checking recent news...", end=' ', flush=True)
        try:
            articles = get_stock_news(symbol, max_results=5)
            news_data = _news_summary(articles)
            print(f"{news_data['count']} articles ({news_data['flag']})")
        except Exception:
            print("skipped")

    # NSE corporate actions (ex-dividend/split/bonus warning)
    corp_action = None
    print(f"  Checking corporate actions...", end=' ', flush=True)
    try:
        from nse_data import get_corp_action_warning as _ca_warn
        corp_action = _ca_warn(symbol, days_ahead=10)
        print(f"{corp_action['action_type']} in {corp_action['days_away']}d" if corp_action else "none")
    except Exception:
        print("skipped")

    # NSE block deals (smart money activity)
    block_deals = []
    print(f"  Checking block deals...", end=' ', flush=True)
    try:
        from nse_data import get_block_deals as _get_bd
        block_deals = _get_bd(symbol=symbol)
        print(f"{len(block_deals)} deal(s)" if block_deals else "none today")
    except Exception:
        print("skipped")

    open_trades = get_open_trades()
    drawdown    = get_drawdown_stats()

    # ── Check 1: Market regime ──────────────────────────────────
    if regime == 'BULL':
        checks.append((PASS_ICON,
            f"Regime BULL — all setups valid, normal sizing", 'pass'))
    elif regime == 'SIDEWAYS':
        checks.append((WARN_ICON,
            f"Regime SIDEWAYS — only high-RS stocks, size 75%", 'warn'))
    elif regime == 'BEAR':
        checks.append((FAIL_ICON,
            f"Regime BEAR — avoid new swing entries, high failure rate", 'fail'))
    else:
        checks.append((WARN_ICON,
            f"Regime UNKNOWN — treat as SIDEWAYS (size 75%)", 'warn'))

    # ── Check 2: Position count ─────────────────────────────────
    open_count = len(open_trades)
    if open_count >= MAX_POS:
        checks.append((FAIL_ICON,
            f"Positions: {open_count}/{MAX_POS} already open — no new entries (max reached)", 'fail'))
    elif open_count == MAX_POS - 1:
        checks.append((WARN_ICON,
            f"Positions: {open_count}/{MAX_POS} — this would be your last slot, choose carefully", 'warn'))
    else:
        checks.append((PASS_ICON,
            f"Positions: {open_count}/{MAX_POS} — {MAX_POS - open_count} slot(s) available", 'pass'))

    # ── Check 3: Duplicate / already in this symbol ─────────────
    same = [t for t in open_trades if t['symbol'] == symbol]
    if same:
        checks.append((FAIL_ICON,
            f"Already holding {symbol} (Trade #{same[0]['id']}) — no double entries", 'fail'))
    else:
        # Sector concentration warning
        sym_sector = _sector_of(symbol)
        if sym_sector != 'Unknown':
            open_sectors = [_sector_of(t['symbol']) for t in open_trades]
            sector_count = open_sectors.count(sym_sector)
            if sector_count >= 2:
                checks.append((WARN_ICON,
                    f"Sector concentration: already {sector_count} open positions in {sym_sector}", 'warn'))
            else:
                checks.append((PASS_ICON,
                    f"No existing position in {symbol} (Sector: {sym_sector})", 'pass'))
        else:
            checks.append((PASS_ICON,
                f"No existing position in {symbol}", 'pass'))

    # ── Check 4: Earnings risk ──────────────────────────────────
    if earnings_days is not None:
        if earnings_days <= 5:
            checks.append((FAIL_ICON,
                f"Earnings in {earnings_days} day(s) — HIGH event risk, skip or wait for results", 'fail'))
        else:
            checks.append((WARN_ICON,
                f"Earnings in {earnings_days} day(s) — reduce position size or wait for post-results", 'warn'))
    elif earnings_has_data:
        checks.append((PASS_ICON,
            f"No earnings in the next 10 days", 'pass'))
    else:
        checks.append((WARN_ICON,
            f"Earnings data unavailable for {symbol} — verify NSEIndia calendar manually", 'warn'))

    # ── Check 4a: News sentiment ────────────────────────────────
    if news_data is not None:
        if news_data['flag'] == 'CAUTION':
            headlines = "  |  ".join(news_data['headlines'][:2])
            checks.append((WARN_ICON,
                f"News: {news_data['negative']} negative article(s) in last 24h — {headlines}", 'warn'))
        elif news_data['count'] > 0:
            checks.append((PASS_ICON,
                f"News: {news_data['count']} article(s), no major negative flags", 'pass'))

    # ── Check 4b: Corporate action warning ─────────────────────
    if corp_action is not None:
        atype = corp_action['action_type']
        days_away = corp_action['days_away']
        subject = corp_action['subject'][:60]
        if days_away <= 3:
            checks.append((FAIL_ICON,
                f"Ex-{atype} in {days_away} day(s) — {subject}. Stop-loss invalid post ex-date, skip entry", 'fail'))
        else:
            checks.append((WARN_ICON,
                f"Ex-{atype} in {days_away} day(s) — {subject}. Review stop after ex-date", 'warn'))

    # ── Check 4c: Block deal activity ──────────────────────────
    if block_deals:
        buy_deals  = [d for d in block_deals if d['deal_type'].upper() == 'BUY']
        sell_deals = [d for d in block_deals if d['deal_type'].upper() == 'SELL']
        if buy_deals:
            total_buy = sum(d['value_cr'] for d in buy_deals)
            checks.append((PASS_ICON,
                f"Block deal: institutional BUY ₹{total_buy:.1f}Cr today — smart money confirmation", 'pass'))
        if sell_deals:
            total_sell = sum(d['value_cr'] for d in sell_deals)
            checks.append((WARN_ICON,
                f"Block deal: institutional SELL ₹{total_sell:.1f}Cr today — check thesis", 'warn'))

    # ── Checks 5–8: Technical (require stock data) ───────────────
    if stock is None:
        checks.append((WARN_ICON, f"Could not fetch price data for {symbol} — verify manually", 'warn'))
        checks.append((WARN_ICON, "RSI check skipped — no data", 'warn'))
        checks.append((WARN_ICON, "ADX check skipped — no data", 'warn'))
        checks.append((WARN_ICON, "Volume check skipped — no data", 'warn'))
    else:
        price     = stock['price']
        ema21     = stock['ema21']
        rsi       = stock['rsi']
        adx       = stock['adx']
        atr       = stock['atr']
        vol_ratio = stock['vol_ratio']

        # Check 5: Price vs EMA21
        if price > ema21:
            gap_pct = (price / ema21 - 1) * 100
            if gap_pct > 8:
                checks.append((WARN_ICON,
                    f"Price ₹{price:.0f} is {gap_pct:.1f}% above EMA21 ₹{ema21:.0f} — extended, wait for pullback", 'warn'))
            else:
                checks.append((PASS_ICON,
                    f"Price ₹{price:.0f} above EMA21 ₹{ema21:.0f} (+{gap_pct:.1f}%) — uptrend confirmed", 'pass'))
        else:
            checks.append((FAIL_ICON,
                f"Price ₹{price:.0f} BELOW EMA21 ₹{ema21:.0f} — no uptrend, do not enter", 'fail'))

        # Check 6: RSI zone (45–72)
        if 45 <= rsi <= 72:
            checks.append((PASS_ICON,
                f"RSI {rsi:.0f} — in momentum zone (45–72), ideal for swing entry", 'pass'))
        elif rsi > 72:
            if rsi > 80:
                checks.append((FAIL_ICON,
                    f"RSI {rsi:.0f} — severely overbought, risk of reversal is high", 'fail'))
            else:
                checks.append((WARN_ICON,
                    f"RSI {rsi:.0f} — approaching overbought (>72), wait for pullback to 65", 'warn'))
        else:
            checks.append((FAIL_ICON,
                f"RSI {rsi:.0f} — below momentum zone (<45), no buying pressure confirmed", 'fail'))

        # Check 7: ADX trend strength
        if adx >= 25:
            checks.append((PASS_ICON,
                f"ADX {adx:.0f} — strong trend (>25), directional moves work here", 'pass'))
        elif adx >= 20:
            checks.append((WARN_ICON,
                f"ADX {adx:.0f} — trend forming (20–25), use tighter stop", 'warn'))
        else:
            checks.append((FAIL_ICON,
                f"ADX {adx:.0f} — choppy/sideways (<20), swing trades have low win rate", 'fail'))

        # Check 8: Volume confirmation
        if vol_ratio >= 1.5:
            checks.append((PASS_ICON,
                f"Volume {vol_ratio:.1f}× average — strong conviction, genuine breakout", 'pass'))
        elif vol_ratio >= 1.0:
            checks.append((WARN_ICON,
                f"Volume {vol_ratio:.1f}× average — moderate, not a clear breakout", 'warn'))
        else:
            checks.append((FAIL_ICON,
                f"Volume {vol_ratio:.1f}× average — weak volume, move may be unsustained", 'fail'))

    # ── Check 9: Risk sizing ────────────────────────────────────
    drawdown_multiplier = drawdown['size_multiplier']
    effective_risk_limit = int(BASE_RISK * drawdown_multiplier)

    if entry_price and stop_price and shares:
        risk_per_share = entry_price - stop_price
        total_risk     = risk_per_share * shares
        if risk_per_share <= 0:
            checks.append((FAIL_ICON,
                f"Stop ₹{stop_price:.0f} must be BELOW entry ₹{entry_price:.0f}", 'fail'))
        elif total_risk <= effective_risk_limit:
            stop_pct = risk_per_share / entry_price * 100
            checks.append((PASS_ICON,
                f"Risk: ₹{total_risk:,.0f}  (₹{risk_per_share:.0f}/share × {shares},"
                f" stop {stop_pct:.1f}% below entry) — within limit ₹{effective_risk_limit:,}", 'pass'))
        else:
            over = total_risk - effective_risk_limit
            max_shares_ok = int(effective_risk_limit / risk_per_share) if risk_per_share > 0 else 0
            checks.append((FAIL_ICON,
                f"Risk ₹{total_risk:,.0f} exceeds limit ₹{effective_risk_limit:,} "
                f"(over by ₹{over:,.0f}) — reduce to {max_shares_ok} shares", 'fail'))
    elif stock and stock.get('atr', 0) > 0:
        # Compute implied sizing from ATR
        atr       = stock['atr']
        price     = stock['price']
        impl_stop = price - 1.5 * atr
        impl_risk = price - impl_stop
        max_shrs  = int(effective_risk_limit / impl_risk) if impl_risk > 0 else 0
        capital   = max_shrs * price
        checks.append((PASS_ICON,
            f"Implied stop ₹{impl_stop:.0f}  (1.5× ATR)  |"
            f"  Max shares at {int(drawdown_multiplier*100)}% size: {max_shrs}"
            f"  (₹{capital:,.0f})", 'pass'))
    else:
        checks.append((WARN_ICON,
            f"Provide --entry --stop --shares for exact risk calculation", 'warn'))

    # ── Check 10: Portfolio drawdown headroom ───────────────────
    alert = drawdown['alert_level']
    if alert == 'STOP_TRADING':
        checks.append((FAIL_ICON,
            f"Portfolio drawdown {drawdown['drawdown_pct']:.1f}% — DO NOT TRADE today", 'fail'))
    elif alert == 'DANGER':
        checks.append((WARN_ICON,
            f"Portfolio drawdown {drawdown['drawdown_pct']:.1f}% — size 50%  "
            f"(max ₹{drawdown['effective_risk']:,} risk)", 'warn'))
    elif alert == 'CAUTION':
        checks.append((WARN_ICON,
            f"Portfolio drawdown {drawdown['drawdown_pct']:.1f}% — size 75%  "
            f"(max ₹{drawdown['effective_risk']:,} risk)", 'warn'))
    else:
        checks.append((PASS_ICON,
            f"Portfolio health NORMAL — full sizing (₹{BASE_RISK:,} risk per trade)", 'pass'))

    # ── Check 11: Discipline — 1 trade/day + no re-buy ──────────
    # Hard behavioural guardrail set after the 2026-08-19 tilt day.
    try:
        from journal import get_trades_on_date
        today_str = date.today().isoformat()
        activity = get_trades_on_date(today_str)
        entered_today = activity['entered']
        exited_today  = activity['exited']

        # Re-buy guard: did we SELL this exact symbol today?
        sold_today = [t for t in exited_today
                      if (t.get('symbol') or '').upper() == symbol.upper()]
        if sold_today:
            checks.append((FAIL_ICON,
                f"You SOLD {symbol} today — NO re-buying what you just sold "
                f"(tilt rule). Wait for a fresh session and a clean setup.", 'fail'))
        elif entered_today:
            names = ", ".join(sorted({(t.get('symbol') or '?') for t in entered_today}))
            checks.append((FAIL_ICON,
                f"Already opened a trade today ({names}) — 1 trade/day limit reached. "
                f"Stop. Review tomorrow.", 'fail'))
        else:
            checks.append((PASS_ICON,
                "Discipline: no trade opened yet today — 1-trade/day slot available", 'pass'))
    except Exception as _e:
        checks.append((WARN_ICON,
            f"Could not verify 1-trade/day rule ({_e}) — check journal manually", 'warn'))

    # ── Verdict ─────────────────────────────────────────────────
    fails = sum(1 for _, _, lvl in checks if lvl == 'fail')
    warns = sum(1 for _, _, lvl in checks if lvl == 'warn')

    if fails == 0 and warns <= 1:
        verdict = 'GO'
    elif fails == 0:
        verdict = 'CAUTION'
    else:
        verdict = 'NO-GO'

    return {
        'symbol':      symbol,
        'checks':      checks,
        'fails':       fails,
        'warns':       warns,
        'verdict':     verdict,
        'regime':      regime,
        'stock_data':  stock,
        'drawdown':    drawdown,
        'data_source': source,   # 'snapshot' | 'live'
    }


# ─────────────────────────────────────────────────────────────
# REPORT PRINTER
# ─────────────────────────────────────────────────────────────

def print_pretrade_report(result: dict):
    W = 65
    sym     = result['symbol']
    verdict = result['verdict']
    source  = result.get('data_source', 'live')
    stock   = result.get('stock_data') or {}

    verdict_lines = {
        'GO':      '✅  GO      — All clear. Conditions favour entry.',
        'CAUTION': '⚠️   CAUTION — Proceed but reduce position size.',
        'NO-GO':   '❌  NO-GO   — Do not enter. Fix issues first.',
    }

    print(f"\n{'═' * W}")
    print(f"  PRE-TRADE CHECKLIST  —  {sym}")
    # Show data source and snapshot metadata if applicable
    if source == 'snapshot':
        snap_ts    = stock.get('snap_time', '')
        score      = stock.get('score')
        rec        = stock.get('recommendation', '')
        score_str  = f"  Score {score}" if score else ""
        rec_str    = f"  ·  {rec}" if rec else ""
        print(f"  📸 Indicators from snapshot  {snap_ts}{score_str}{rec_str}")
    else:
        print(f"  🌐 Indicators from live download")
    print(f"{'═' * W}\n")

    for i, (icon, text, _) in enumerate(result['checks'], 1):
        print(f"  {i:>2}. {icon}  {text}")

    print(f"\n{'─' * W}")
    print(f"  Fails: {result['fails']}  |  Warnings: {result['warns']}")

    print(f"\n  VERDICT:  {verdict_lines.get(verdict, verdict)}")
    print(f"{'═' * W}\n")


# ─────────────────────────────────────────────────────────────
# ENTRY POINT
# ─────────────────────────────────────────────────────────────

def main():
    p = argparse.ArgumentParser(
        description="Pre-trade go/no-go checklist for swing entries",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples:\n"
            "  python3 pretrade_check.py CAPLIPOINT\n"
            "  python3 pretrade_check.py AZAD --entry 2450 --stop 2380 --shares 13\n"
        ),
    )
    p.add_argument('symbol',         type=str,   help='NSE ticker symbol, e.g. CAPLIPOINT')
    p.add_argument('--entry',  '-e', type=float, help='Planned entry price')
    p.add_argument('--stop',   '-s', type=float, help='Planned stop loss price')
    p.add_argument('--shares', '-n', type=int,   help='Planned number of shares')
    args = p.parse_args()

    print(f"\n  Running pre-trade checks for {args.symbol.upper()}...")
    result = run_pretrade_check(
        args.symbol,
        entry_price=args.entry,
        stop_price =args.stop,
        shares     =args.shares,
    )
    print_pretrade_report(result)


if __name__ == '__main__':
    main()
