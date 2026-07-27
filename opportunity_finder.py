#!/usr/bin/env python3
"""
opportunity_finder.py — Top 3 Swing Opportunities

Scans a curated 50-stock NSE universe and scores each stock on:
    EMA alignment    25 pts  (price > EMA21 > EMA50)
    RSI zone         20 pts  (45-65 ideal; partial credit 65-72)
    Volume           20 pts  (≥1.5x 20-day avg on most recent session)
    ADX              20 pts  (≥25 full credit; 20-25 partial)
    RS vs Nifty      15 pts  (positive 1-month relative strength)
    ─────────────────────────
    Max              100 pts

Minimum score to qualify: 60.

Returns top 3 with entry zone, stop, T1, T2, R:R, expected holding days,
confidence %, and a plain-language WHY narrative.

Run standalone: python3 opportunity_finder.py
Imported by:    morning_brief.py
"""

import yfinance as yf
import pandas as pd


# ─────────────────────────────────────────────────────────────
# UNIVERSE — 50 curated NSE swing candidates
# Diversified across sectors: banking, IT, auto, pharma,
# cap goods, FMCG, energy, metals, quality mid-caps
# ─────────────────────────────────────────────────────────────

UNIVERSE = [
    # Large-cap anchors
    "RELIANCE", "HDFCBANK", "ICICIBANK", "INFY", "TCS",
    "AXISBANK", "KOTAKBANK", "SBIN", "BAJFINANCE", "LT",
    # Auto
    "MARUTI", "TATAMOTORS", "M&M", "EICHERMOT", "BAJAJ-AUTO",
    # Pharma
    "SUNPHARMA", "DRREDDY", "DIVISLAB", "CIPLA", "APOLLOHOSP",
    # IT / Tech
    "HCLTECH", "WIPRO", "TECHM", "PERSISTENT", "MPHASIS",
    # FMCG
    "HINDUNILVR", "ITC", "NESTLEIND", "DABUR", "MARICO",
    # Metals / Commodities
    "TATASTEEL", "JSWSTEEL", "HINDALCO", "COALINDIA", "NMDC",
    # Capital Goods / Infra
    "SIEMENS", "ABB", "BHEL", "CUMMINSIND", "TIINDIA",
    # Energy
    "NTPC", "POWERGRID", "ONGC", "BPCL", "GAIL",
    # Quality Mid-caps
    "DMART", "PIDILITIND", "PAGEIND", "ASTRAL", "POLYCAB",
]

MIN_SCORE        = 60
ATR_MULTIPLIER   = 1.5   # stop = entry - 1.5×ATR
T1_RR            = 1.5   # T1 at 1.5R
T2_RR            = 2.5   # T2 at 2.5R


# ─────────────────────────────────────────────────────────────
# SCORING
# ─────────────────────────────────────────────────────────────

def _score_stock(df, nifty_ret_1m=0.0):
    """
    Compute composite score and indicators for a single stock.
    Returns (score, indicator_dict) or (0, None) on failure.
    """
    if df is None or len(df) < 50:
        return 0, None

    close = df['Close'].dropna()
    high  = df['High'].dropna()
    low   = df['Low'].dropna()
    vol   = df['Volume'].dropna()

    if len(close) < 50:
        return 0, None

    price  = float(close.iloc[-1])
    ema21  = float(close.ewm(span=21, adjust=False).mean().iloc[-1])
    ema50  = float(close.ewm(span=50, adjust=False).mean().iloc[-1])

    # RSI(14)
    delta = close.diff()
    gain  = delta.clip(lower=0).rolling(14).mean()
    loss  = (-delta.clip(upper=0)).rolling(14).mean()
    rsi   = float((100 - 100 / (1 + gain / loss)).iloc[-1])

    # ADX (simplified — use range of DI calculation)
    hi_shift  = high.shift(1)
    lo_shift  = low.shift(1)
    cl_shift  = close.shift(1)

    up_move   = high - hi_shift
    dn_move   = lo_shift - low

    plus_dm   = up_move.clip(lower=0).where(up_move > dn_move, 0)
    minus_dm  = dn_move.clip(lower=0).where(dn_move > up_move, 0)

    tr = pd.concat([
        high - low,
        (high - cl_shift).abs(),
        (low  - cl_shift).abs(),
    ], axis=1).max(axis=1)

    atr14     = tr.rolling(14).mean()
    plus_di   = (plus_dm.rolling(14).mean()  / atr14).fillna(0) * 100
    minus_di  = (minus_dm.rolling(14).mean() / atr14).fillna(0) * 100
    dx        = ((plus_di - minus_di).abs() / (plus_di + minus_di + 1e-9)) * 100
    adx       = float(dx.rolling(14).mean().iloc[-1])

    # Volume
    avg_vol   = float(vol.tail(20).mean())
    vol_ratio = float(vol.iloc[-1]) / avg_vol if avg_vol > 0 else 0.0

    # 1-month RS vs Nifty
    ret_1m = (price / float(close.iloc[-21]) - 1) * 100 if len(close) >= 21 else 0.0
    rs_pos = ret_1m > nifty_ret_1m

    # ATR
    atr_val = float(atr14.iloc[-1])

    # Levels
    resistance = float(high.tail(20).max())
    support    = max(ema21, float(low.tail(10).min()))

    # ── Scoring ──
    score = 0

    # 1. EMA alignment (25 pts)
    if price > ema21 and ema21 > ema50:
        score += 25
    elif price > ema21:
        score += 12

    # 2. RSI zone (20 pts)
    if 50 <= rsi <= 65:
        score += 20
    elif 45 <= rsi < 50:
        score += 15
    elif 65 < rsi <= 72:
        score += 10
    elif rsi > 72:
        score += 0

    # 3. Volume (20 pts)
    if vol_ratio >= 1.5:
        score += 20
    elif vol_ratio >= 1.2:
        score += 10

    # 4. ADX (20 pts)
    if adx >= 25:
        score += 20
    elif adx >= 20:
        score += 12

    # 5. Relative Strength (15 pts)
    if rs_pos:
        score += 15
    elif ret_1m > -2:
        score += 7

    ind = {
        'price':      price,
        'ema21':      ema21,
        'ema50':      ema50,
        'rsi':        rsi,
        'adx':        adx,
        'vol_ratio':  vol_ratio,
        'ret_1m':     ret_1m,
        'rs_pos':     rs_pos,
        'atr':        atr_val,
        'resistance': resistance,
        'support':    support,
    }
    return score, ind


def _setup_type(ind):
    """Infer setup type from indicators."""
    price     = ind['price']
    ema21     = ind['ema21']
    resistance = ind['resistance']
    pct_to_res = (resistance / price - 1) * 100

    if ind['rsi'] < 55 and (price / ema21 - 1) * 100 < 3:
        return "First Pullback to EMA21"
    if pct_to_res < 2 and ind['adx'] > 25:
        return "Breakout Watch (near resistance)"
    if ind['rsi'] < 58 and ind['adx'] > 30:
        return "Trend Continuation (strong ADX)"
    return "Momentum Swing"


def _compute_levels(ind):
    """Compute entry zone, stop, T1, T2, R:R."""
    price  = ind['price']
    atr    = ind['atr']
    ema21  = ind['ema21']
    supp   = ind['support']

    entry_low  = round(min(price, ema21 * 1.005), 2)
    entry_high = round(price * 1.005, 2)

    # Stop = support level or 1.5×ATR below entry (whichever is tighter but still meaningful)
    stop_atr  = round(entry_low - ATR_MULTIPLIER * atr, 2)
    stop_supp = round(supp * 0.995, 2)
    stop      = max(stop_atr, stop_supp)

    risk_per_unit = entry_low - stop
    if risk_per_unit <= 0:
        risk_per_unit = atr * ATR_MULTIPLIER

    t1 = round(entry_low + T1_RR * risk_per_unit, 2)
    t2 = round(entry_low + T2_RR * risk_per_unit, 2)

    rr = round((t1 - entry_low) / risk_per_unit, 1) if risk_per_unit > 0 else 0.0

    # Expected holding days: 3-30 range based on ADX
    if ind['adx'] > 35:
        exp_days = "5-10 days (strong trend)"
    elif ind['adx'] > 25:
        exp_days = "8-18 days (moderate trend)"
    else:
        exp_days = "10-25 days (early trend)"

    return {
        'entry_low':  entry_low,
        'entry_high': entry_high,
        'stop':       stop,
        'target_1':   t1,
        'target_2':   t2,
        'rr_ratio':   rr,
        'expected_holding': exp_days,
    }


def _confidence_pct(score):
    """Map score to confidence %."""
    if score >= 90:
        return 90
    if score >= 80:
        return 80
    if score >= 70:
        return 70
    return 60


def _why_narrative(symbol, score, ind, levels, setup_type):
    """Build 2-3 sentence plain-language WHY narrative."""
    rs_str  = "outperforming" if ind['rs_pos'] else "inline with"
    adx_str = f"ADX {ind['adx']:.0f} confirms trend strength."
    rsi_str = f"RSI {ind['rsi']:.0f} is in the momentum zone — not overbought."
    vol_str = (
        f"Volume at {ind['vol_ratio']:.1f}× the 20-day average signals institutional participation."
        if ind['vol_ratio'] >= 1.5
        else f"Volume at {ind['vol_ratio']:.1f}× average — adequate for this setup."
    )
    entry_pct = ((levels['entry_low'] / ind['ema21']) - 1) * 100

    parts = [
        f"{symbol} is {rs_str} Nifty by {abs(ind['ret_1m']):.1f}% this month.",
        rsi_str,
        adx_str,
        vol_str,
    ]

    if entry_pct < 2:
        parts.append(f"Entry near EMA21 provides a natural low-risk reference point for the stop.")

    return "  ".join(parts)


def _why_fail(ind, levels):
    """Build 1-2 plain-language failure-risk bullets."""
    risks = []

    if ind['rsi'] > 62:
        risks.append(f"RSI {ind['rsi']:.0f} is elevated — any Nifty weakness could trigger a sharp pullback.")

    if ind['adx'] < 25:
        risks.append(f"ADX {ind['adx']:.0f} is weak; trend not confirmed — risk of a false breakout.")

    if ind['vol_ratio'] < 1.3:
        risks.append(f"Volume only {ind['vol_ratio']:.1f}× average — move lacks conviction, smart money may be absent.")

    stop_dist_pct = ((levels['entry_low'] - levels['stop']) / levels['entry_low']) * 100
    if stop_dist_pct < 2.5:
        risks.append(f"Stop is tight at {stop_dist_pct:.1f}% — intraday noise can stop you out before the move begins.")

    if levels['rr_ratio'] < 2.0:
        risks.append(f"R:R of {levels['rr_ratio']:.1f}:1 is marginal — wait for a better entry if price dips into lower zone.")

    if not ind['rs_pos']:
        risks.append("Stock is underperforming Nifty this month — sector rotation could weigh on the move.")

    # Always include a macro tail-risk bullet
    risks.append("If Nifty breaks key support, sector stocks tend to sell off in sympathy regardless of setup.")

    return risks[:2]


# ─────────────────────────────────────────────────────────────
# PUBLIC API
# ─────────────────────────────────────────────────────────────

def get_top_opportunities(n=None, exclude_symbols=None):
    """
    Scan UNIVERSE, score each stock, return qualifying dicts sorted by score.

    n: max results to return; None = return all qualifying setups.
    exclude_symbols: list of symbols already in the journal (avoid doubling up).

    Each result dict:
        symbol, score, setup_type, entry_zone (low/high), stop,
        target_1, target_2, rr_ratio, expected_holding_days, confidence_pct,
        why_narrative (list of bullet strings), why_fail (list of risk strings),
        position_size (shares), position_value (₹ deployed)
    """
    exclude    = set(s.upper() for s in (exclude_symbols or []))
    candidates = [s for s in UNIVERSE if s.upper() not in exclude]

    # Batch fetch Nifty for RS calculation
    try:
        nifty_df  = yf.Ticker('^NSEI').history(period='80d')
        nifty_ret = float(nifty_df['Close'].iloc[-1] / nifty_df['Close'].iloc[-21] - 1) * 100 if len(nifty_df) >= 21 else 0.0
    except Exception:
        nifty_ret = 0.0

    # Batch download all candidates
    tickers = [f"{s}.NS" for s in candidates]
    try:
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

    scored = []

    for symbol in candidates:
        ticker = f"{symbol}.NS"
        df     = None

        if raw is not None:
            try:
                if len(candidates) == 1:
                    df = raw
                else:
                    df = raw[ticker] if ticker in raw else None
                if df is not None and df.empty:
                    df = None
            except Exception:
                df = None

        if df is None:
            try:
                df = yf.Ticker(ticker).history(period='80d')
                if df.empty:
                    df = None
            except Exception:
                df = None

        score, ind = _score_stock(df, nifty_ret)

        if score < MIN_SCORE or ind is None:
            continue

        setup    = _setup_type(ind)
        levels   = _compute_levels(ind)
        conf_pct = _confidence_pct(score)
        why_bullets = _why_narrative(symbol, score, ind, levels, setup).split("  ")
        fail_bullets = _why_fail(ind, levels)

        risk_per_unit = max(0.01, levels['entry_low'] - levels['stop'])
        shares = max(1, int(3000 / risk_per_unit))
        pos_value = round(shares * levels['entry_low'], 0)

        scored.append({
            'symbol':                symbol,
            'score':                 score,
            'setup_type':            setup,
            'entry_zone_low':        levels['entry_low'],
            'entry_zone_high':       levels['entry_high'],
            'stop':                  levels['stop'],
            'target_1':              levels['target_1'],
            'target_2':              levels['target_2'],
            'rr_ratio':              levels['rr_ratio'],
            'expected_holding_days': levels['expected_holding'],
            'confidence_pct':        conf_pct,
            'why_narrative':         why_bullets,
            'why_fail':              fail_bullets,
            'position_size':         shares,
            'position_value':        pos_value,
            'rsi':                   round(ind['rsi'], 1),
            'adx':                   round(ind['adx'], 1),
            'vol_ratio':             round(ind['vol_ratio'], 2),
            'ret_1m':                round(ind['ret_1m'], 2),
        })

    scored.sort(key=lambda x: x['score'], reverse=True)
    return scored if n is None else scored[:n]


# ─────────────────────────────────────────────────────────────
# PRINTER
# ─────────────────────────────────────────────────────────────

def print_opportunities_panel(opps=None, exclude_symbols=None):
    if opps is None:
        opps = get_top_opportunities(n=3, exclude_symbols=exclude_symbols)

    W = 72
    print(f"\n{'─' * W}")
    print(f"  SECTION 3 — TOP SWING OPPORTUNITIES  (from {len(UNIVERSE)}-stock universe)")
    print(f"{'─' * W}")

    if not opps:
        print(f"\n  No qualifying setups found today (minimum score {MIN_SCORE}/100).")
        print(f"  Market may be overextended or in a non-trending phase.")
        print(f"  Patience is the correct response — wait for the market to set up.")
        return

    for i, o in enumerate(opps, 1):
        print(f"\n  #{i}  {o['symbol']}   Score {o['score']}/100   {o['confidence_pct']}% confidence")
        print(f"  {'─' * 50}")
        print(f"  Setup     : {o['setup_type']}")
        print(f"  Entry zone: ₹{o['entry_zone_low']:.2f}  –  ₹{o['entry_zone_high']:.2f}")
        print(f"  Stop loss : ₹{o['stop']:.2f}")
        print(f"  Target 1  : ₹{o['target_1']:.2f}   (R:R {o['rr_ratio']:.1f}:1)")
        print(f"  Target 2  : ₹{o['target_2']:.2f}")
        print(f"  Hold for  : {o['expected_holding_days']}")
        print(f"  RSI {o['rsi']:.0f}   ADX {o['adx']:.0f}   Vol {o['vol_ratio']:.1f}×   1M {o['ret_1m']:+.1f}%")
        print(f"\n  WHY: {o['why_narrative']}")

        # Remind user to run pretrade check
        print(f"\n  → Before entering: python3 pretrade_check.py {o['symbol']} --entry {o['entry_zone_low']:.2f} --stop {o['stop']:.2f}")

    if len(opps) < 3:
        print(f"\n  Only {len(opps)} setup(s) passed the quality filter today — do not force trades.")


# ─────────────────────────────────────────────────────────────
# ENTRY POINT
# ─────────────────────────────────────────────────────────────

if __name__ == '__main__':
    print("Scanning universe for top swing opportunities...")
    opps = get_top_opportunities(n=3)
    print_opportunities_panel(opps)
    print()
