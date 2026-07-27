#!/usr/bin/env python3
"""
NSE Swing Screener v2 — main.py
Orchestrates data fetch → technical analysis → fundamental scoring → report

Run:
    pip install yfinance pandas numpy requests
    python main.py

Optional flags (edit at bottom):
    run(fast=True)   — skip fundamentals (much faster, tech-only screening)
    run(top_n=5)     — show only top 5 candidates (default 10)
"""

import sys
import time
import concurrent.futures
from datetime import datetime, date, timedelta

import pandas as pd
import yfinance as yf

from config import (
    CAPITAL, RISK_PER_TRADE_PCT, ATR_STOP_MULTIPLIER,
    RR_T1, RR_T2, RR_T3, EXIT_PCT_T1, EXIT_PCT_T2, EXIT_PCT_T3,
    CRITERIA, FUNDAMENTALS, WATCHLIST, BENCHMARK, RS_PERIOD, MIN_SCORE,
    SECTOR_MAP, MY_WATCHLIST,
)
from fetch import get_ohlcv, get_all_fundamentals, get_fii_dii, tv_batch
from technical import add_all, relative_strength, crossover_detected
from risk import atr_stop, calculate_trade, entry_zone
from regime import detect_regime
from report import generate_report
from patterns import detect_patterns, detect_all_patterns
from portfolio import analyse_portfolio
import screener_in
from ipo import get_ipo_data


# ─────────────────────────────────────────────────────────────
# SCORING ENGINE
# ─────────────────────────────────────────────────────────────

def score_technical(s: dict, cfg: dict) -> tuple:
    """
    Technical score: 0–60 points.
    Returns (score, reasons, warnings)
    """
    score    = 0
    reasons  = []
    warnings = []

    price = s['price']
    ema21 = s.get('ema21', 0)
    ema50 = s.get('ema50', 0)
    ema200= s.get('ema200', 0)
    rsi   = s.get('rsi', 50)
    adx   = s.get('adx', 0)
    macd  = s.get('macd', 0)
    mhist = s.get('macd_hist', 0)
    msig  = s.get('macd_signal', 0)
    vol_r = s.get('vol_ratio', 0)
    bb_p  = s.get('bb_pct', 0.5)
    r52   = s.get('range52_pos', 0)

    # ── Moving Average Trend Alignment (max 20 pts) ────────────
    if price > ema21:
        score += 8
        reasons.append("Price above EMA21 — short-term uptrend confirmed")
    else:
        warnings.append("Price below EMA21 — no short-term trend, risky entry")

    if ema21 > ema50:
        score += 7
        reasons.append("EMA21 > EMA50 — trend alignment building")

    if price > ema200:
        score += 5
        reasons.append("Price above EMA200 — long-term bull market confirmed")
    else:
        warnings.append("Price below EMA200 — counter-trend trade, only for experienced traders")

    # ── RSI Momentum Zone (max 15 pts) ─────────────────────────
    rsi_min = cfg['rsi_min']
    rsi_max = cfg['rsi_max']
    if rsi_min <= rsi <= rsi_max:
        score += 15
        reasons.append(f"RSI {rsi:.1f} — in momentum zone (neither weak nor overbought)")
    elif rsi > rsi_max:
        warnings.append(f"RSI {rsi:.1f} — overbought territory, wait for pullback below {rsi_max}")
    elif 35 <= rsi < rsi_min:
        score += 5
        warnings.append(f"RSI {rsi:.1f} — below momentum zone, momentum still weak")
    else:
        warnings.append(f"RSI {rsi:.1f} — very weak or very oversold, not a swing entry")

    # ── ADX Trend Strength (max 10 pts) ────────────────────────
    if adx >= cfg['adx_min']:
        if adx >= 30:
            score += 10
            reasons.append(f"ADX {adx:.1f} — strong trending market (ideal for swings)")
        else:
            score += 7
            reasons.append(f"ADX {adx:.1f} — trend forming, conditions improving")
    else:
        warnings.append(f"ADX {adx:.1f} — sideways/choppy market, swing trades fail here")

    # ── MACD Signal (max 8 pts) ────────────────────────────────
    if macd > msig and mhist > 0:
        score += 8
        reasons.append("MACD above signal line, histogram positive — bullish momentum")
    elif macd > msig:
        score += 4
        reasons.append("MACD above signal (histogram still turning)")
    elif mhist > 0:
        score += 2
        warnings.append("MACD histogram positive but MACD still below signal")
    else:
        warnings.append("MACD below signal — momentum weakening or reversing")

    # ── Volume Breakout (max 7 pts) ────────────────────────────
    vol_mult = cfg['volume_multiplier']
    if vol_r >= vol_mult * 1.5:
        score += 7
        reasons.append(f"Volume {vol_r:.1f}× above average — very strong breakout signal")
    elif vol_r >= vol_mult:
        score += 5
        reasons.append(f"Volume {vol_r:.1f}× above average — genuine breakout volume")
    elif vol_r >= 1.0:
        score += 2
    else:
        warnings.append(f"Volume {vol_r:.1f}× — below average, weak conviction move")

    # ── EMA20 Crossover SMA40 — fresh signal bonus (max 5 pts) ───
    if s.get('ema20_x_sma40'):
        score += 5
        reasons.append("EMA20 just crossed above SMA40 — fresh momentum signal (Chartink trigger)")

    # ── Bollinger Band Position (bonus, max 0 scored separately) ─
    if bb_p > 0.8:
        warnings.append(f"BB% {bb_p:.2f} — price near upper band, overextended short-term")
    elif bb_p < 0.3:
        warnings.append(f"BB% {bb_p:.2f} — price near lower band, not a momentum entry")

    # ── 52W Range Position (context) ───────────────────────────
    if r52 >= 0.70:
        reasons.append(f"In top {(1-r52)*100:.0f}% of 52-week range — a leadership stock")
    elif r52 < 0.40:
        warnings.append(f"Only {r52*100:.0f}% of the way up from 52W low — avoid near lows")

    return score, reasons, warnings


def score_fundamentals(fund: dict, cfg: dict) -> tuple:
    """
    Fundamental score: 0–25 points.
    Returns (score, reasons, warnings)
    """
    score    = 0
    reasons  = []
    warnings = []

    if not fund:
        return 0, [], ["Fundamental data unavailable — check manually on screener.in"]

    roe  = fund.get('roe')
    roce = fund.get('roce')
    de   = fund.get('debt_to_equity')
    eps  = fund.get('eps_growth')
    rev  = fund.get('revenue_growth')
    prm  = fund.get('promoter_holding')

    # ROE — 8 pts
    if roe is not None:
        if roe >= cfg['min_roe']:
            score += 8
            reasons.append(f"ROE {roe:.1f}% — management generating good returns on equity")
        elif roe > 0:
            score += 3
            warnings.append(f"ROE {roe:.1f}% — below {cfg['min_roe']}% threshold, mediocre returns")
        else:
            warnings.append(f"Negative ROE — company losing money, avoid for fundamentals")

    # ROCE — 7 pts (when available)
    if roce is not None:
        if roce >= cfg['min_roce']:
            score += 7
            reasons.append(f"ROCE {roce:.1f}% — efficient use of capital employed")
        else:
            warnings.append(f"ROCE {roce:.1f}% — capital not being deployed efficiently")

    # D/E — 5 pts
    if de is not None:
        if de <= cfg['max_debt_to_equity']:
            score += 5
            reasons.append(f"D/E {de:.2f} — manageable debt, won't crack in rate hike cycles")
        elif de <= 4:
            score += 2
            warnings.append(f"D/E {de:.2f} — elevated debt, monitor for refinancing risk")
        else:
            warnings.append(f"D/E {de:.2f} — high leverage, vulnerable to interest rate spikes")

    # EPS Growth — 3 pts
    if eps is not None:
        if eps >= 0:
            score += 3
            reasons.append(f"EPS growing {eps:.1f}% — earnings momentum supports price")
        elif eps >= cfg['min_eps_growth']:
            score += 1
            warnings.append(f"EPS declining {eps:.1f}% — earnings under pressure")
        else:
            warnings.append(f"EPS falling sharply {eps:.1f}% — fundamental deterioration")

    # Promoter Holding — 2 pts
    if prm is not None:
        if prm >= cfg['min_promoter_holding']:
            score += 2
            reasons.append(f"Promoter holding {prm:.1f}% — founders have skin in the game")
        else:
            warnings.append(f"Low promoter holding {prm:.1f}% — watch for sell-off risk")

    return score, reasons, warnings


def _pre_results_setup(df) -> str:
    """Quick pre-results technical setup: BULLISH / NEUTRAL / BEARISH"""
    if df is None or len(df) < 21:
        return "NEUTRAL"
    try:
        close     = df['Close']
        ema21     = close.ewm(span=21).mean().iloc[-1]
        last      = close.iloc[-1]
        delta     = close.diff()
        gain      = delta.clip(lower=0).rolling(14).mean()
        loss      = (-delta.clip(upper=0)).rolling(14).mean()
        rsi       = (100 - 100 / (1 + gain / loss)).iloc[-1]
        vol_ratio = df['Volume'].iloc[-5:].mean() / df['Volume'].iloc[-20:].mean()

        bull = sum([last > ema21, 50 < rsi < 75, vol_ratio > 1.1])
        bear = sum([last < ema21, rsi < 45])

        if bull >= 2:
            return "BULLISH"
        elif bear >= 2:
            return "BEARISH"
        return "NEUTRAL"
    except Exception:
        return "NEUTRAL"


def get_earnings_calendar(price_data: dict, days_ahead: int = 7) -> list:
    """
    Checks each downloaded symbol for upcoming earnings within `days_ahead` days.
    Returns list of dicts sorted by earnings date, with pre-results setup assessment.
    """
    today   = date.today()
    cutoff  = today + timedelta(days=days_ahead)
    symbols = [s for s in price_data if s != BENCHMARK]

    def check_one(sym):
        try:
            ticker = yf.Ticker(f"{sym}.NS")
            cal    = ticker.calendar
            if not cal:
                return None

            # Parse earnings date
            earn_date = None
            if isinstance(cal, dict) and 'Earnings Date' in cal:
                ed = cal['Earnings Date']
                if isinstance(ed, (list, tuple)) and ed:
                    ed = ed[0]
                if hasattr(ed, 'date'):
                    ed = ed.date()
                elif hasattr(ed, 'to_pydatetime'):
                    ed = ed.to_pydatetime().date()
                earn_date = ed

            if earn_date is None or not (today <= earn_date <= cutoff):
                return None

            # Analyst estimates from calendar
            est_eps = None
            est_rev = None
            if isinstance(cal, dict):
                est_eps = cal.get('Earnings Average') or cal.get('EPS Estimate')
                est_rev = cal.get('Revenue Average')

            # Last reported EPS (most recent quarter) + YoY growth
            last_eps = eps_yoy_pct = None
            try:
                qe = ticker.quarterly_earnings
                if qe is not None and not qe.empty:
                    col  = 'Earnings' if 'Earnings' in qe.columns else qe.columns[0]
                    vals = qe[col].dropna()
                    if len(vals) >= 1:
                        last_eps = float(vals.iloc[0])
                    if len(vals) >= 5 and vals.iloc[4] != 0:
                        eps_yoy_pct = round(
                            (float(vals.iloc[0]) - float(vals.iloc[4])) / abs(float(vals.iloc[4])) * 100, 1
                        )
            except Exception:
                pass

            # Last reported revenue (quarterly)
            last_rev = None
            try:
                qf = ticker.quarterly_financials
                if qf is not None and not qf.empty:
                    rev_row = None
                    for label in ['Total Revenue', 'Revenue']:
                        if label in qf.index:
                            rev_row = qf.loc[label]
                            break
                    if rev_row is not None:
                        last_rev = float(rev_row.iloc[0])
            except Exception:
                pass

            setup = _pre_results_setup(price_data.get(sym))

            return {
                'symbol':      sym,
                'date':        earn_date,
                'est_eps':     est_eps,
                'est_rev':     est_rev,
                'last_eps':    last_eps,
                'eps_yoy_pct': eps_yoy_pct,
                'last_rev':    last_rev,
                'setup':       setup,
            }
        except Exception:
            return None

    results = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=10) as ex:
        for r in ex.map(check_one, symbols):
            if r:
                results.append(r)

    return sorted(results, key=lambda x: x['date'])


def get_watchlist_movers(price_data: dict, threshold: float = 4.0) -> list:
    """
    Returns watchlist stocks that moved ≥ threshold% in the last session.
    Useful for catching news/results-driven gap moves that bypass the screener.
    """
    movers = []
    for sym, df in price_data.items():
        if sym == BENCHMARK or len(df) < 2:
            continue
        try:
            prev  = float(df['Close'].iloc[-2])
            last  = float(df['Close'].iloc[-1])
            chg   = (last - prev) / prev * 100
            vol_r = float(df['Volume'].iloc[-1]) / float(df['Volume'].rolling(20).mean().iloc[-1])
            if abs(chg) >= threshold:
                movers.append({
                    'symbol':    sym,
                    'price':     last,
                    'change_pct': round(chg, 1),
                    'vol_ratio': round(vol_r, 1),
                })
        except Exception:
            continue
    return sorted(movers, key=lambda x: abs(x['change_pct']), reverse=True)


def score_sector_rotation(sector_rs: float) -> tuple:
    """
    Sector rotation bonus/penalty: -5 to +5 pts.
    Rewards stocks riding a hot sector, penalises those in lagging sectors.
    """
    if sector_rs >= 1.15:
        return 5,  f"Sector RS {sector_rs:.2f}× — sector momentum STRONG (rotation tailwind +5)"
    elif sector_rs >= 1.05:
        return 3,  f"Sector RS {sector_rs:.2f}× — sector rising (rotation tailwind +3)"
    elif sector_rs >= 0.95:
        return 0,  None
    elif sector_rs >= 0.85:
        return -3, f"Sector RS {sector_rs:.2f}× — sector lagging (rotation headwind -3)"
    else:
        return -5, f"Sector RS {sector_rs:.2f}× — sector WEAK (strong rotation headwind -5)"


def score_market(rs: float, nifty_trend: str, fii_dii: dict) -> tuple:
    """
    Market context score: 0–15 points.
    Returns (score, reasons)
    """
    score   = 0
    reasons = []

    # Relative Strength vs Nifty — 8 pts
    if rs >= 1.5:
        score += 8
        reasons.append(f"RS {rs:.2f}× — massively outperforming Nifty (rare leader)")
    elif rs >= 1.2:
        score += 8
        reasons.append(f"RS {rs:.2f}× — strong outperformance vs Nifty (institutional interest)")
    elif rs >= 1.0:
        score += 5
        reasons.append(f"RS {rs:.2f}× — outperforming Nifty (beating the index)")
    elif rs >= 0.7:
        reasons.append(f"RS {rs:.2f}× — underperforming Nifty (laggard, avoid for swings)")
    else:
        reasons.append(f"RS {rs:.2f}× — significantly lagging Nifty (falling knife risk)")

    # Nifty trend — 5 pts
    if nifty_trend == 'Bullish':
        score += 5
        reasons.append("Nifty in uptrend — market tailwind (easier to profit)")
    elif nifty_trend == 'Bearish':
        reasons.append("Nifty in downtrend — market headwind (reduce position size by 50%)")
    else:
        score += 2
        reasons.append("Nifty sideways — stock-specific setups only")

    # FII/DII — 2 pts
    mood = fii_dii.get('market_mood', 'unknown')
    fii  = fii_dii.get('fii_net', 0)
    dii  = fii_dii.get('dii_net', 0)
    if mood == 'bullish':
        score += 2
        reasons.append(f"FII +₹{fii:,.0f}Cr  DII +₹{dii:,.0f}Cr — both buying (institutional confidence)")
    elif 'FII buying' in mood:
        score += 1
        reasons.append(f"FII buying +₹{fii:,.0f}Cr despite DII selling — foreign inflows positive")

    return score, reasons


# ─────────────────────────────────────────────────────────────
# NIFTY TREND
# ─────────────────────────────────────────────────────────────

def sector_performance(price_data: dict, nifty_df) -> list:
    """
    For each sector in SECTOR_MAP, compute the average RS of its stocks
    vs Nifty over RS_PERIOD days.

    Returns [(sector, avg_rs, stock_count), ...] sorted best first.
    Lets you instantly see which sectors are outperforming the index.
    """
    results = []
    for sector, symbols in SECTOR_MAP.items():
        rs_vals = []
        for sym in symbols:
            if sym in price_data and nifty_df is not None:
                rs_vals.append(relative_strength(price_data[sym], nifty_df, RS_PERIOD))
        if rs_vals:
            avg = round(sum(rs_vals) / len(rs_vals), 2)
            results.append((sector, avg, len(rs_vals)))
    return sorted(results, key=lambda x: x[1], reverse=True)


def _build_sym_sector_map() -> dict:
    """Returns {symbol: sector_name} from SECTOR_MAP for fast lookup."""
    return {sym: sector for sector, syms in SECTOR_MAP.items() for sym in syms}


def _match_sector(name: str):
    """
    Case-insensitive match against SECTOR_MAP keys.
    Exact match wins; falls back to prefix ('ph' → 'Pharma', 'def' → 'Defence').
    Returns matched key or None.
    """
    name_lower = name.lower()
    for key in SECTOR_MAP:
        if key.lower() == name_lower:
            return key
    for key in SECTOR_MAP:
        if key.lower().startswith(name_lower):
            return key
    return None


def nifty_trend_label(nifty_df: pd.DataFrame) -> str:
    if nifty_df is None:
        return 'Unknown'
    c    = nifty_df['Close']
    e21  = c.ewm(span=21, adjust=False).mean().iloc[-1]
    e50  = c.ewm(span=50, adjust=False).mean().iloc[-1]
    e200 = c.ewm(span=200, adjust=False).mean().iloc[-1]
    p    = c.iloc[-1]

    if p > e21 > e50:
        return 'Bullish'
    elif p > e21 and p < e200:
        return 'Mixed (above EMA21 but below EMA200)'
    elif p < e21 < e50:
        return 'Bearish'
    else:
        return 'Sideways'


# ─────────────────────────────────────────────────────────────
# PER-STOCK ANALYSIS
# ─────────────────────────────────────────────────────────────

def analyse_stock(symbol: str, df: pd.DataFrame, fund: dict,
                  nifty_df, fii_dii: dict, nifty_trend: str,
                  sector_rs: float = 1.0):
    """
    Full analysis of one stock. Returns candidate dict or None if disqualified.
    Disqualification: price too low, volume too low, or insufficient data.
    """
    r = df.iloc[-1]   # latest row

    price = float(r['Close'])
    avg_vol = float(df['Volume'].rolling(20).mean().iloc[-1])

    if price < CRITERIA['min_price']:
        return None
    if avg_vol < CRITERIA['min_avg_volume']:
        return None

    def safe(col):
        try:
            v = float(r[col])
            return None if pd.isna(v) else v
        except (KeyError, TypeError):
            return None

    s = {
        'symbol':        symbol,
        'name':          fund.get('name', symbol),
        'sector':        fund.get('sector', 'Unknown'),
        'industry':      fund.get('industry', 'Unknown'),
        'price':         round(price, 2),
        'ema9':          safe('EMA9'),
        'ema21':         safe('EMA21'),
        'ema50':         safe('EMA50'),
        'ema200':        safe('EMA200'),
        'sma20':         safe('SMA20'),
        'sma50':         safe('SMA50'),
        'sma200':        safe('SMA200'),
        'rsi':           safe('RSI') or 50,
        'adx':           safe('ADX') or 0,
        'di_plus':       safe('DI+'),
        'di_minus':      safe('DI-'),
        'atr':           safe('ATR') or 0,
        'macd':          safe('MACD') or 0,
        'macd_signal':   safe('MACD_Signal') or 0,
        'macd_hist':     safe('MACD_Hist') or 0,
        'bb_upper':      safe('BB_Upper'),
        'bb_lower':      safe('BB_Lower'),
        'bb_pct':        safe('BB_Pct') or 0.5,
        'bb_width':      safe('BB_Width'),
        'vol_ratio':     safe('Vol_Ratio') or 0,
        'vol_trend':     safe('Vol_Trend'),
        'ema20_x_sma40': crossover_detected(df, 'EMA20', 'SMA40', lookback=5),
        'high52w':       safe('High52W'),
        'low52w':        safe('Low52W'),
        'range52_pos':   safe('Range52_Pos') or 0,
        'pct_from_52h':  safe('Pct_from_52H') or 0,
        'rs':            relative_strength(df, nifty_df, RS_PERIOD) if nifty_df is not None else 1.0,
        # Fundamentals inline
        'roe':           fund.get('roe'),
        'roce':          fund.get('roce'),
        'debt_to_equity':fund.get('debt_to_equity'),
        'eps_growth':    fund.get('eps_growth'),
        'revenue_growth':fund.get('revenue_growth'),
        'promoter_holding': fund.get('promoter_holding'),
        'pe':            fund.get('pe'),
        'market_cap':    fund.get('market_cap'),
    }

    t_score, t_reasons, t_warnings = score_technical(s, CRITERIA)
    f_score, f_reasons, f_warnings = score_fundamentals(fund, FUNDAMENTALS)
    m_score, m_reasons             = score_market(s['rs'], nifty_trend, fii_dii)
    sec_score, sec_reason          = score_sector_rotation(sector_rs)

    s['tech_score']  = t_score
    s['fund_score']  = f_score
    s['mkt_score']   = m_score
    s['sec_score']   = sec_score
    s['sector_rs']   = sector_rs
    s['confidence']  = t_score + f_score + m_score + sec_score
    s['reasons']     = t_reasons + f_reasons + m_reasons + ([sec_reason] if sec_reason else [])
    s['warnings']    = t_warnings + f_warnings + ([sec_reason] if sec_score < 0 else [])
    s['patterns']       = detect_patterns(df)         # Phase 5 — candlestick list (unchanged)
    s['chart_patterns'] = detect_all_patterns(df)     # V5.0 — chart patterns (no score bonus)

    return s


# ─────────────────────────────────────────────────────────────
# MAIN RUNNER
# ─────────────────────────────────────────────────────────────

def run(fast: bool = False, top_n: int = 15, sector: str = None):
    """
    Full screening run.

    Args:
        fast:   If True, skip fundamental data fetch (much faster)
        top_n:  Maximum candidates to show in report
        sector: Optional sector name to screen only that sector.
                Case-insensitive prefix match — 'ph' matches 'Pharma'.
                Run with --sector defence / --sector IT / --sector semiconductor
    """
    t0 = time.time()
    print(f"\nNSE Swing Screener  —  {datetime.today().strftime('%d %b %Y  %H:%M')}")
    print('─' * 65)

    # ── Sector filter resolution ───────────────────────────────
    if sector:
        matched = _match_sector(sector)
        if matched:
            scan_list = SECTOR_MAP[matched]
            print(f"  Sector filter : {matched}  ({len(scan_list)} stocks)")
        else:
            available = ', '.join(SECTOR_MAP.keys())
            print(f"  ⚠ Sector '{sector}' not found.")
            print(f"  Available sectors: {available}")
            return
    else:
        scan_list = WATCHLIST

    # Merge MY_WATCHLIST — always included regardless of sector filter
    scan_list = list(dict.fromkeys(scan_list + MY_WATCHLIST))

    # ── Step 1: Market context ─────────────────────────────────
    print("Step 1/4  Fetching FII/DII data...", end=' ', flush=True)
    fii_dii = get_fii_dii()
    print(f"done  [{fii_dii.get('market_mood', 'unknown')}]")

    # ── Step 2: Price data ─────────────────────────────────────
    all_syms = list(dict.fromkeys(scan_list + [BENCHMARK]))
    print(f"Step 2/4  Downloading prices ({len(scan_list)} stocks)...", end=' ', flush=True)
    price_data = get_ohlcv(all_syms, days=450)

    nifty_df_raw = price_data.pop(BENCHMARK, None)
    print(f"done  [{len(price_data)} fetched]")

    if nifty_df_raw is None:
        print("  ⚠ Nifty data unavailable — RS and trend context disabled")
        nifty_df    = None
        nifty_trend = 'Unknown'
        regime      = detect_regime(None)
    else:
        from technical import add_ema
        nifty_df    = add_ema(nifty_df_raw.copy(), [21, 50, 200])
        nifty_trend = nifty_trend_label(nifty_df)
        regime      = detect_regime(nifty_df)
        print(f"  Nifty trend: {nifty_trend}")
        print(f"  Market Regime: {regime['label']}  (score {regime['score']:+d})  — {regime['description']}")

    # ── Step 3: Indicators ────────────────────────────────────
    print("Step 3/4  Computing technical indicators...", end=' ', flush=True)
    for sym in list(price_data.keys()):
        try:
            price_data[sym] = add_all(price_data[sym], CRITERIA)
        except Exception:
            del price_data[sym]
    print(f"done")

    # ── Step 4: Fundamentals (optional) ───────────────────────
    if not fast:
        print(f"Step 4/4  Fetching fundamentals (slow — ~60 sec for {len(price_data)} stocks)...")
        fundamentals = get_all_fundamentals(list(price_data.keys()))
    else:
        print("Step 4/4  Fundamentals skipped (fast mode)")
        fundamentals = {sym: {} for sym in price_data}

    # ── Sector RS map (for rotation scoring) ─────────────────
    sym_sector = _build_sym_sector_map()
    sector_rs_map = {}
    if not sector and nifty_df is not None:
        for sec_name, avg_rs, _ in sector_performance(price_data, nifty_df):
            sector_rs_map[sec_name] = avg_rs

    # ── Analysis ──────────────────────────────────────────────
    print("\nAnalysing...", end=' ', flush=True)
    candidates = []
    for symbol, df in price_data.items():
        if len(df) < 200:
            continue
        fund   = fundamentals.get(symbol, {})
        sym_sec = sym_sector.get(symbol, "Unknown")
        sec_rs  = sector_rs_map.get(sym_sec, 1.0)
        result = analyse_stock(symbol, df, fund, nifty_df, fii_dii, nifty_trend,
                               sector_rs=sec_rs)
        if result:
            candidates.append(result)
    print(f"done  [{len(candidates)} analysed]")

    # ── Phase 4: Earnings event filter (applied BEFORE qualifying) ──
    print("Checking earnings calendar (pre-filter)...", end=' ', flush=True)
    earnings_cal = get_earnings_calendar(price_data, days_ahead=30)
    movers = get_watchlist_movers(price_data)
    print(f"done  [{len(earnings_cal)} results in 30 days  |  {len(movers)} big movers today]")

    earnings_lookup = {}
    for ec in earnings_cal:
        today = date.today()
        days = (ec['date'] - today).days
        if days <= 5:
            penalty = -15
        elif days <= 10:
            penalty = -8
        elif days <= 20:
            penalty = -3
        else:
            penalty = 0
        if penalty < 0:
            earnings_lookup[ec['symbol']] = {'days': days, 'penalty': penalty}

    for c in candidates:
        if c['symbol'] in earnings_lookup:
            info = earnings_lookup[c['symbol']]
            c['confidence'] += info['penalty']
            c['earnings_penalty'] = info['penalty']
            c['earnings_days']    = info['days']

    # ── Filter and rank (regime adjusts the qualifying bar) ──
    effective_min_score = MIN_SCORE + regime['min_score_adj']
    qualified = [c for c in candidates if c['confidence'] >= effective_min_score]
    qualified.sort(key=lambda x: x['confidence'], reverse=True)
    top = qualified[:top_n]

    if regime['min_score_adj'] > 0:
        print(f"  Regime filter: min score raised to {effective_min_score} "
              f"(+{regime['min_score_adj']} for {regime['label']} regime)  "
              f"→ {len(qualified)}/{len(candidates)} pass")

    # ── Position sizing (regime scales risk per trade) ────────
    effective_risk_pct = RISK_PER_TRADE_PCT * regime['position_size_pct'] / 100
    trades = []
    for stock in top:
        stop            = atr_stop(stock['price'], stock['atr'], ATR_STOP_MULTIPLIER)
        ez_low, ez_high = entry_zone(stock['price'], stock['atr'], stock.get('ema21'))
        trade           = calculate_trade(stock['price'], stop, CAPITAL, effective_risk_pct,
                                          RR_T1, RR_T2, RR_T3,
                                          EXIT_PCT_T1, EXIT_PCT_T2, EXIT_PCT_T3)
        if trade:
            trade['entry_zone_low']  = ez_low
            trade['entry_zone_high'] = ez_high
        trades.append(trade)

    # ── Enrich top candidates: screener.in + TradingView ─────
    if top:
        top_syms = [s['symbol'] for s in top]
        print(f"Enriching top {len(top_syms)} candidates (screener.in + TradingView)...",
              end=' ', flush=True)
        scr_data = screener_in.fetch_batch(top_syms)
        tv_data  = tv_batch(top_syms)
        for stock in top:
            sym = stock['symbol']
            stock['screener_in'] = scr_data.get(sym, {})
            stock['tv']          = tv_data.get(sym, {'rec': 'N/A', 'buy': 0, 'sell': 0, 'neutral': 0})
        print("done")

    # ── Sector heatmap (full-watchlist mode only) ─────────────
    # In --sector mode we only downloaded one sector's stocks, so a
    # heatmap with one entry is meaningless. Show it only for full runs.
    if not sector and nifty_df is not None:
        sector_data = sector_performance(price_data, nifty_df)
    else:
        sector_data = []

    # ── IPO tracker ───────────────────────────────────────────
    print("Fetching IPO data (ipowatch.in)...", end=' ', flush=True)
    ipo_data = get_ipo_data()
    if ipo_data.get('error'):
        print(f"failed [{ipo_data['error']}]")
    else:
        mb  = len(ipo_data.get('mainboard', []))
        sme = len(ipo_data.get('sme', []))
        rec = len(ipo_data.get('recent', []))
        print(f"done  [{mb} mainboard  |  {sme} SME  |  {rec} recent listings]")

    # ── Phase 3: Portfolio intelligence ──────────────────────
    try:
        from notify import HOLDINGS
        portfolio_data = analyse_portfolio(price_data, HOLDINGS, nifty_df, SECTOR_MAP)
    except Exception:
        portfolio_data = None

    # ── Report ────────────────────────────────────────────────
    market_info = {**fii_dii, 'nifty_trend': nifty_trend}
    generate_report(top, trades, market_info, CAPITAL,
                    sector_data=sector_data, earnings_cal=earnings_cal,
                    movers=movers, ipo_data=ipo_data, regime=regime,
                    all_candidates=candidates, portfolio_data=portfolio_data)

    elapsed = round(time.time() - t0)
    print(f"\nCompleted in {elapsed}s  |  {len(candidates)} stocks analysed  "
          f"|  {len(qualified)} qualified (bar: {effective_min_score})  |  {len(top)} shown  "
          f"|  Regime: {regime['label']}")

    return top


if __name__ == '__main__':
    fast_mode = '--fast' in sys.argv
    if fast_mode:
        print("Fast mode: fundamentals skipped")

    top_n_arg = 15
    if '--top-n' in sys.argv:
        idx = sys.argv.index('--top-n')
        if idx + 1 < len(sys.argv):
            try:
                top_n_arg = int(sys.argv[idx + 1])
            except ValueError:
                print("--top-n requires an integer value")
                sys.exit(1)

    sector_arg = None
    if '--sector' in sys.argv:
        idx = sys.argv.index('--sector')
        if idx + 1 < len(sys.argv):
            sector_arg = sys.argv[idx + 1]
        else:
            print("Usage: python3 main.py --sector <name>")
            print(f"Available: {', '.join(SECTOR_MAP.keys())}")
            sys.exit(1)

    run(fast=fast_mode, top_n=top_n_arg, sector=sector_arg)
