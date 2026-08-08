#!/usr/bin/env python3
"""
holdings_advisor.py — Per-Holding Action Labels for Long-Term Portfolio.

For each holding in HOLDINGS, fetches live OHLCV and generates:
    action         : ADD | HOLD | WATCH | REDUCE | EXIT WATCH
    technical_status : one-line summary
    fundamental_note : PE / promoter note from yfinance info (best-effort)
    risk             : one-line risk statement
    support          : ₹ key support level (EMA21 or recent low)
    resistance       : ₹ key resistance level (recent 20D high or 52W high)
    confidence       : HIGH | MEDIUM | LOW
    reason           : plain-language reason for the action

Imported by: morning_brief.py
"""

import yfinance as yf
import pandas as pd

from notify import HOLDINGS   # live holdings list


def _yahoo_live_price(symbol):
    """Fetch regularMarketPrice from Yahoo v8 chart API. Returns float or None."""
    import urllib.request, json, ssl
    try:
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


_ACTION_SCORE = {
    'ADD':        85,
    'HOLD':       65,
    'WATCH':      40,
    'REDUCE':     25,
    'EXIT WATCH': 10,
}


# ─────────────────────────────────────────────────────────────
# INDICATORS
# ─────────────────────────────────────────────────────────────

def _compute_indicators(df):
    """Returns indicator dict from 80-day OHLCV df, or None if insufficient data."""
    if df is None or len(df) < 21:
        return None

    close = df['Close'].dropna()
    high  = df['High'].dropna()
    low   = df['Low'].dropna()
    vol   = df['Volume'].dropna()

    if len(close) < 21:
        return None

    price  = float(close.iloc[-1])
    ema21  = float(close.ewm(span=21,  adjust=False).mean().iloc[-1])
    ema50  = float(close.ewm(span=50,  adjust=False).mean().iloc[-1]) if len(close) >= 50 else ema21

    # RSI(14)
    delta = close.diff()
    gain  = delta.clip(lower=0).rolling(14).mean()
    loss  = (-delta.clip(upper=0)).rolling(14).mean()
    rsi   = float((100 - 100 / (1 + gain / loss)).iloc[-1])

    # MACD histogram
    ema12 = close.ewm(span=12, adjust=False).mean()
    ema26 = close.ewm(span=26, adjust=False).mean()
    macd_line  = ema12 - ema26
    macd_sig   = macd_line.ewm(span=9, adjust=False).mean()
    macd_hist  = float((macd_line - macd_sig).iloc[-1])

    # ATR(14)
    tr  = pd.concat([
        high - low,
        (high - close.shift()).abs(),
        (low  - close.shift()).abs(),
    ], axis=1).max(axis=1)
    atr = float(tr.rolling(14).mean().iloc[-1])

    # Volume
    avg_vol   = float(vol.tail(20).mean())
    vol_ratio = float(vol.iloc[-1]) / avg_vol if avg_vol > 0 else 1.0

    # Levels
    resistance_20d = float(high.tail(20).max())
    resistance_52w = float(high.tail(252).max()) if len(high) >= 60 else resistance_20d
    resistance     = min(resistance_20d, resistance_52w) if resistance_52w > price else resistance_20d
    support        = max(ema21, float(low.tail(10).min()))

    # 1-month return
    ret_1m = (price / float(close.iloc[-21]) - 1) * 100 if len(close) >= 21 else 0.0

    return {
        'price':         price,
        'ema21':         ema21,
        'ema50':         ema50,
        'rsi':           rsi,
        'macd_hist':     macd_hist,
        'atr':           atr,
        'vol_ratio':     vol_ratio,
        'resistance':    resistance,
        'support':       support,
        'ret_1m':        ret_1m,
    }


def _get_indicators_with_snapshot(symbol: str, df=None, nifty_ret=0.0):
    """
    Phase 6 — return indicators using snapshot when available.

    Strategy:
      1. snapshot.get_latest(symbol) — fresh (<6h)?
         → use snapshot EMA21/RSI/ATR/etc + live price (5d fetch)
         → avoids per-holding 80d download
      2. Stale or missing snapshot?
         → use pre-downloaded df (passed in from batch download)
         → compute via _compute_indicators() as before
      3. df also None?
         → individual 80d download as last resort

    Returns indicator dict (same keys as _compute_indicators) or None.
    Source key: 'snapshot' | 'live'
    """
    # ── Path 1: snapshot ────────────────────────────────────────────
    try:
        import snapshot as _snap
        snap = _snap.get_latest(symbol)
        if snap and snap.get('ema21') and snap.get('rsi') and snap.get('atr'):
            _, is_stale = _snap.snapshot_freshness(snap.get('scan_time', ''))
            if not is_stale:
                # Fetch live price only (5d, minimal)
                live_price = _yahoo_live_price(symbol)
                price = live_price if live_price else snap.get('close')
                if price:
                    ret_1m = snap.get('ret_1m') or nifty_ret
                    return {
                        'price':      price,
                        'ema21':      snap['ema21'],
                        'ema50':      snap.get('ema50') or snap['ema21'],
                        'rsi':        snap['rsi'],
                        'macd_hist':  0.0,            # not in snapshot schema
                        'atr':        snap['atr'],
                        'vol_ratio':  snap.get('volume_ratio', 1.0),
                        'resistance': snap.get('resistance'),
                        'support':    snap.get('support'),
                        'ret_1m':     ret_1m,
                        '_source':    'snapshot',
                    }
    except Exception:
        pass

    # ── Path 2: supplied df ─────────────────────────────────────────
    ind = _compute_indicators(df)
    if ind:
        ind['_source'] = 'live'
        return ind

    # ── Path 3: individual download via market_data (Angel One → yfinance) ──────
    try:
        from market_data import get_candles
        df2 = get_candles(symbol, interval='1d', days=90)
        if df2 is None or df2.empty:
            df2 = yf.Ticker(f"{symbol}.NS").history(period='80d')
        if df2 is not None and not df2.empty:
            ind = _compute_indicators(df2)
            if ind:
                ind['_source'] = 'live'
                return ind
    except Exception:
        pass

    return None


    """Fetch PE and promoter holding from yfinance info. Returns string note."""
    try:
        info = yf.Ticker(f"{symbol}.NS").info
        pe   = info.get('trailingPE') or info.get('forwardPE')
        prom = info.get('heldPercentInsiders')
        parts = []
        if pe:
            parts.append(f"PE {pe:.0f}x")
        if prom:
            parts.append(f"Promoter {prom*100:.0f}%")
        return "  |  ".join(parts) if parts else "Fundamentals N/A"
    except Exception:
        return "Fundamentals N/A"


# ─────────────────────────────────────────────────────────────
# ACTION LOGIC
# ─────────────────────────────────────────────────────────────

def _derive_action(ind, nifty_ret_1m=0.0):
    """
    Derive ADD / HOLD / WATCH / REDUCE / EXIT WATCH from indicators.
    Returns (action, reason, confidence).
    """
    price      = ind['price']
    ema21      = ind['ema21']
    ema50      = ind['ema50']
    rsi        = ind['rsi']
    resistance = ind['resistance']
    macd_hist  = ind['macd_hist']
    ret_1m     = ind['ret_1m']

    pct_above_ema21 = (price / ema21 - 1) * 100
    pct_to_res      = (resistance / price - 1) * 100

    # Relative strength: stock vs Nifty (positive = outperforming)
    rs_positive = ret_1m > nifty_ret_1m

    signals_positive = 0
    signals_negative = 0

    if price > ema21:
        signals_positive += 1
    else:
        signals_negative += 1

    if ema21 > ema50:
        signals_positive += 1
    else:
        signals_negative += 1

    if 45 <= rsi <= 72:
        signals_positive += 1
    elif rsi > 80 or rsi < 35:
        signals_negative += 1

    if rs_positive:
        signals_positive += 1
    else:
        signals_negative += 1

    if macd_hist > 0:
        signals_positive += 1
    else:
        signals_negative += 1

    # Decision tree
    if price < ema21 * 0.97:
        action = 'EXIT WATCH'
        reason = (
            f"Price ₹{price:.0f} is {abs(pct_above_ema21):.1f}% below EMA21 ₹{ema21:.0f}. "
            f"Downtrend confirmed — reassess position thesis."
        )
        confidence = 'HIGH' if price < ema21 * 0.93 else 'MEDIUM'

    elif rsi > 80 or (pct_above_ema21 > 12 and rsi > 70):
        action = 'REDUCE'
        if rsi > 80:
            reason = (
                f"RSI {rsi:.0f} — severely overbought. "
                f"Consider booking 30–40% of position, move stop to breakeven."
            )
        else:
            reason = (
                f"Price {pct_above_ema21:.1f}% above EMA21 — extended. "
                f"Take partial profits, let remainder run with trailing stop."
            )
        confidence = 'HIGH'

    elif rsi > 72 or (pct_to_res < 1.5 and price > ema21):
        action = 'WATCH'
        if rsi > 72:
            reason = f"RSI {rsi:.0f} approaching overbought. Prepare partial booking plan."
        else:
            reason = (
                f"Within {pct_to_res:.1f}% of resistance ₹{resistance:.0f}. "
                f"Watch for rejection or breakout."
            )
        confidence = 'MEDIUM'

    elif price > ema21 and 45 <= rsi <= 65 and rs_positive:
        action = 'ADD'
        reason = (
            f"RSI {rsi:.0f} in momentum zone. Price above EMA21. "
            f"Outperforming Nifty by {ret_1m - nifty_ret_1m:.1f}% this month. "
            f"Suitable for a top-up within position limits."
        )
        confidence = 'HIGH' if signals_positive >= 4 else 'MEDIUM'

    elif price > ema21:
        action = 'HOLD'
        reason = (
            f"Uptrend intact (price above EMA21 ₹{ema21:.0f}). "
            f"RSI {rsi:.0f}. No entry or exit trigger — hold with current stop."
        )
        confidence = 'MEDIUM' if signals_positive > signals_negative else 'LOW'

    else:
        action = 'WATCH'
        reason = (
            f"Price ₹{price:.0f} near EMA21 ₹{ema21:.0f}. "
            f"Trend unclear — wait for resolution before adding or exiting."
        )
        confidence = 'LOW'

    return action, reason, confidence


# ─────────────────────────────────────────────────────────────
# PUBLIC API
# ─────────────────────────────────────────────────────────────

def get_all_holdings_actions(skip_fundamentals=True):
    """
    Batch-fetch all HOLDINGS and return list of action dicts.

    Phase 6: reads indicators from snapshot when available (fresh < 6h).
    Falls back to 80d batch download when snapshot is stale or missing.
    This eliminates per-holding downloads on most morning runs.

    skip_fundamentals=True (default) — skips the slow yfinance .info call.
    Pass False for the weekly review where you have more time.

    Returns list of dicts:
        symbol, action, technical_status, fundamental_note,
        risk, support, resistance, confidence, reason, price, rsi, ret_1m
    """
    results = []

    # Fetch Nifty for RS calculation via market_data (Angel One → yfinance)
    try:
        from market_data import get_candles
        nifty_df  = get_candles('^NSEI', interval='1d', days=90)
        if nifty_df is None or nifty_df.empty:
            nifty_df = yf.Ticker('^NSEI').history(period='80d')
        nifty_ret = float(nifty_df['Close'].iloc[-1] / nifty_df['Close'].iloc[-21] - 1) * 100 if nifty_df is not None and len(nifty_df) >= 21 else 0.0
    except Exception:
        nifty_ret = 0.0

    # Batch OHLCV via market_data (Angel One → yfinance fallback)
    try:
        from market_data import get_ohlcv_bulk
        batch_data = get_ohlcv_bulk(list(HOLDINGS), days=90, interval='1d')
    except Exception:
        batch_data = {}

    # Keep raw yfinance fallback for any symbols market_data couldn't fetch
    raw = None
    missing_holdings = [s for s in HOLDINGS if s not in batch_data]
    if missing_holdings:
        try:
            tickers = [f"{s}.NS" for s in missing_holdings]
            raw = yf.download(
                tickers,
                period="80d",
                group_by='ticker',
                auto_adjust=True,
                progress=False,
                threads=True,
            )
        except Exception:
            raw = None

    for symbol in HOLDINGS:
        ticker = f"{symbol}.NS"
        # Use market_data batch result first, then yfinance raw fallback
        df = batch_data.get(symbol)
        if df is None and raw is not None:
            try:
                df = raw if len(missing_holdings) == 1 else raw.get(ticker)
                if df is not None and isinstance(df.columns, pd.MultiIndex):
                    df = df.copy()
                    df.columns = df.columns.get_level_values(0)
                if df is not None and df.empty:
                    df = None
            except Exception:
                df = None

        # Phase 6: try snapshot first, fall back to batch df or individual fetch
        ind = _get_indicators_with_snapshot(symbol, df=df, nifty_ret=nifty_ret)

        if ind is None:
            results.append({
                'symbol':           symbol,
                'action':           'HOLD',
                'technical_status': 'Data unavailable — check manually',
                'fundamental_note': '',
                'risk':             'Unable to assess',
                'support':          None,
                'resistance':       None,
                'confidence':       'LOW',
                'reason':           'Could not fetch live data',
                'score':            None,
                'price':            None,
                'rsi':              None,
                'ret_1m':           None,
            })
            continue

        action, reason, confidence = _derive_action(ind, nifty_ret)

        # Technical status line
        above_below = 'above' if ind['price'] > ind['ema21'] else 'below'
        tech_status = (
            f"₹{ind['price']:.0f}  {above_below} EMA21 ₹{ind['ema21']:.0f}  |"
            f"  RSI {ind['rsi']:.0f}  |  1M {'+' if ind['ret_1m'] >= 0 else ''}{ind['ret_1m']:.1f}%"
        )

        # Risk note
        if ind['price'] > ind['ema21']:
            stop_dist = (ind['price'] - ind['ema21']) / ind['price'] * 100
            risk_note = f"Nearest natural stop (EMA21) is {stop_dist:.1f}% below current price"
        else:
            risk_note = "Below EMA21 — stop already triggered in swing context"

        fund_note = '' if skip_fundamentals else _get_fundamental_note(symbol)

        results.append({
            'symbol':           symbol,
            'action':           action,
            'technical_status': tech_status,
            'fundamental_note': fund_note,
            'risk':             risk_note,
            'support':          round(ind['support'], 2),
            'resistance':       round(ind['resistance'], 2),
            'confidence':       confidence,
            'reason':           reason,
            'score':            _ACTION_SCORE.get(action, 50),
            'price':            round(ind['price'], 2),
            'rsi':              round(ind['rsi'], 1),
            'ret_1m':           round(ind['ret_1m'], 2),
        })

    return results


# ─────────────────────────────────────────────────────────────
# PRINTER
# ─────────────────────────────────────────────────────────────

def print_holdings_panel(actions):
    W = 72
    print(f"\n{'─' * W}")
    print(f"  SECTION 2 — LONG-TERM HOLDINGS  ({len(actions)} positions)")
    print(f"{'─' * W}")

    action_icons = {
        'ADD':        '🟢 ADD       ',
        'HOLD':       '🟢 HOLD      ',
        'WATCH':      '🟡 WATCH     ',
        'REDUCE':     '🟠 REDUCE    ',
        'EXIT WATCH': '🔴 EXIT WATCH',
    }

    for a in actions:
        icon = action_icons.get(a['action'], '⚪ HOLD      ')
        print(f"\n  {icon}  {a['symbol']:<12}  [{a['confidence']} confidence]")
        print(f"    Technical : {a['technical_status']}")
        if a['support'] and a['resistance']:
            print(f"    Support   : ₹{a['support']:,.2f}   |   Resistance : ₹{a['resistance']:,.2f}")
        print(f"    Risk      : {a['risk']}")
        print(f"    Action    : {a['reason']}")
        if a.get('fundamental_note'):
            print(f"    Fundamental: {a['fundamental_note']}")


# ── Phase B: Score-deterioration exit signal ─────────────────────────────────
SCORE_DETERIORATION_THRESHOLD = 15   # points drop from entry score → trigger EXIT signal
SCORE_DETERIORATION_WARN      = 8    # points drop → trigger WATCH signal


def check_score_deterioration(symbol, current_score):
    """
    Compare current_score against the entry score stored in HOLDINGS_META.

    Returns dict:
        symbol        : str
        entry_score   : int | None  (None if not stored)
        current_score : int
        drop          : int | None
        signal        : 'EXIT' | 'WATCH' | 'HOLD'
        reason        : str
    """
    try:
        from notify import HOLDINGS_META
        meta = HOLDINGS_META.get(symbol.upper(), {})
    except Exception:
        meta = {}

    entry_score = meta.get("entry_score")
    if entry_score is None or current_score is None:
        return {
            "symbol":        symbol,
            "entry_score":   entry_score,
            "current_score": current_score,
            "drop":          None,
            "signal":        "HOLD",
            "reason":        "Entry score not recorded — cannot compare",
        }

    drop = int(entry_score) - int(current_score)

    if drop >= SCORE_DETERIORATION_THRESHOLD:
        signal = "EXIT"
        reason = (
            f"Score dropped {drop} pts ({entry_score} → {current_score}) — "
            f"thesis deteriorated, consider exiting"
        )
    elif drop >= SCORE_DETERIORATION_WARN:
        signal = "WATCH"
        reason = (
            f"Score slipped {drop} pts ({entry_score} → {current_score}) — "
            f"monitor closely, reduce if trend continues"
        )
    else:
        signal = "HOLD"
        reason = f"Score stable ({entry_score} → {current_score}, Δ{drop:+d})"

    return {
        "symbol":        symbol,
        "entry_score":   entry_score,
        "current_score": current_score,
        "drop":          drop,
        "signal":        signal,
        "reason":        reason,
    }


def check_all_deterioration(holdings_actions):
    """
    Run check_score_deterioration for every holding in holdings_actions list.
    Returns list of dicts with signal != 'HOLD' (only warnings).
    """
    alerts = []
    for h in (holdings_actions or []):
        sym   = h.get("symbol", "")
        score = h.get("score")
        if score is None:
            continue
        result = check_score_deterioration(sym, score)
        if result["signal"] != "HOLD":
            alerts.append(result)
    return alerts
