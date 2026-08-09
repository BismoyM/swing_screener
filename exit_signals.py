#!/usr/bin/env python3
"""
exit_signals.py — Exit Signal Engine
Monitors open journal trades daily. Generates EXIT NOW / WATCH / HOLD verdicts.

Run standalone:  python3 exit_signals.py
Import in:       morning_brief.py
"""

import pandas as pd
from datetime import date

from journal import get_open_trades


# ─────────────────────────────────────────────────────────────
# DATA FETCH
# ─────────────────────────────────────────────────────────────

def _fetch_data(symbol: str, days: int = 80):
    """Fetch OHLCV + compute indicators. Angel One first, yfinance fallback."""
    # 1. Angel One via market_data
    try:
        from market_data import get_candles
        df = get_candles(symbol, interval='1d', days=days)
        if df is not None and not df.empty and len(df) >= 21:
            return _add_indicators(df)
    except Exception:
        pass

    # 2. yfinance fallback
    try:
        import yfinance as yf
        ticker = yf.Ticker(f"{symbol}.NS")
        df = ticker.history(period=f"{days}d")
        if df.empty or len(df) < 21:
            return None
        return _add_indicators(df)
    except Exception:
        return None


def _add_indicators(df):
    """Add EMA9/21, RSI14, MACD histogram, ATR14 to a yfinance DataFrame."""
    close = df['Close']

    df = df.copy()
    df['EMA9']  = close.ewm(span=9,  adjust=False).mean()
    df['EMA21'] = close.ewm(span=21, adjust=False).mean()

    # RSI(14)
    delta = close.diff()
    gain  = delta.clip(lower=0).rolling(14).mean()
    loss  = (-delta.clip(upper=0)).rolling(14).mean()
    df['RSI'] = 100 - 100 / (1 + gain / loss)

    # MACD histogram (12/26/9)
    ema12  = close.ewm(span=12, adjust=False).mean()
    ema26  = close.ewm(span=26, adjust=False).mean()
    macd   = ema12 - ema26
    signal = macd.ewm(span=9, adjust=False).mean()
    df['MACD_Hist'] = macd - signal

    # ATR(14)
    high = df['High']
    low  = df['Low']
    tr   = pd.concat([
        high - low,
        (high - close.shift()).abs(),
        (low  - close.shift()).abs(),
    ], axis=1).max(axis=1)
    df['ATR'] = tr.rolling(14).mean()

    return df


# ─────────────────────────────────────────────────────────────
# TRAILING STOP HELPER
# ─────────────────────────────────────────────────────────────

def _trailing_stop_suggestion(current_price, entry_price, atr, pnl_pct):
    """
    Suggest a trailing stop once the trade has moved in our favour by ≥3%.
    Trails at 1.5× ATR below current price, never below breakeven (entry).
    Returns suggested stop price or None.
    """
    if pnl_pct < 3.0 or atr <= 0:
        return None
    trail = round(current_price - 1.5 * atr, 2)
    return max(trail, entry_price)


# ─────────────────────────────────────────────────────────────
# CORE SIGNAL LOGIC
# ─────────────────────────────────────────────────────────────

def check_exit_signal(trade: dict, df) -> dict:
    """
    Evaluate exit conditions for a single open trade against live OHLCV data.

    Returns dict:
        verdict          : 'EXIT NOW' | 'WATCH' | 'HOLD'
        exit_signals     : list of exit-level trigger strings
        watch_signals    : list of watch-level trigger strings
        price            : current price (float or None)
        unrealised_pnl   : ₹ unrealised P&L
        unrealised_pct   : % unrealised P&L
        days_held        : int
        stop_dist_pct    : % distance from current price to stop
        t1_dist_pct      : % distance from current price to T1 (None if no T1)
        rsi              : float
        ema21            : float
        trailing_stop    : suggested trailing stop (float or None)
    """
    base = {
        'verdict': 'HOLD',
        'exit_signals': ['Insufficient data — check manually'],
        'watch_signals': [],
        'price': None,
        'unrealised_pnl': None,
        'unrealised_pct': None,
        'days_held': None,
        'stop_dist_pct': None,
        't1_dist_pct': None,
        'rsi': None,
        'ema21': None,
        'trailing_stop': None,
    }

    if df is None or len(df) < 21:
        return base

    last  = df.iloc[-1]
    price = float(last['Close'])

    entry   = float(trade['entry_price'])
    stop    = float(trade['stop_loss'])
    t1      = trade.get('target_1')
    shares  = int(trade['shares'])

    unrealised_pnl = (price - entry) * shares
    unrealised_pct = (price / entry - 1) * 100

    try:
        entry_date     = date.fromisoformat(trade['entry_date'])
        days_held      = (date.today() - entry_date).days
    except Exception:
        days_held = 0

    stop_dist_pct = (price - stop) / price * 100 if price > 0 else 0
    t1_dist_pct   = ((t1 - price) / price * 100) if t1 else None

    ema21     = float(last['EMA21'])   if not pd.isna(last['EMA21'])    else None
    rsi       = float(last['RSI'])     if not pd.isna(last['RSI'])      else 50.0
    atr       = float(last['ATR'])     if not pd.isna(last['ATR'])      else 0.0

    # MACD histogram — detect recent sign flip (positive → negative)
    hist_series   = df['MACD_Hist'].dropna()
    macd_hist_now = float(hist_series.iloc[-1])  if len(hist_series) >= 1 else 0.0
    macd_hist_3d  = float(hist_series.iloc[-3])  if len(hist_series) >= 3 else macd_hist_now

    # Volume — drying up after a run
    vol         = float(last['Volume'])
    avg_vol_20  = float(df['Volume'].tail(20).mean())
    vol_ratio   = vol / avg_vol_20 if avg_vol_20 > 0 else 1.0

    # Count recent green candles
    closes      = df['Close'].tail(5).values
    green_days  = sum(1 for i in range(1, len(closes)) if closes[i] > closes[i-1])

    exit_signals  = []
    watch_signals = []

    # ── EXIT-LEVEL signals ────────────────────────────────────

    # Stop hit
    if price <= stop:
        exit_signals.append(
            f"STOP HIT — price ₹{price:.0f} at/below stop ₹{stop:.0f} — exit immediately"
        )

    # Price below EMA21 — trend structure weakening (WATCH, not immediate exit)
    if ema21 and price < ema21:
        watch_signals.append(
            f"Price ₹{price:.0f} crossed BELOW EMA21 ₹{ema21:.0f} — monitor closely, stop still valid"
        )

    # Severely overbought — protect profits
    if rsi > 80:
        watch_signals.append(
            f"RSI {rsi:.0f} — overbought, consider partial booking"
        )

    # MACD histogram turned negative after a profitable run
    if unrealised_pct > 3 and macd_hist_now < 0 and macd_hist_3d > 0:
        watch_signals.append(
            f"MACD histogram flipped NEGATIVE while up {unrealised_pct:.1f}% — momentum weakening"
        )

    # Time stop — held too long with no movement
    if days_held >= 15 and -2 < unrealised_pct < 3:
        watch_signals.append(
            f"Time stop: {days_held}d held with only {unrealised_pct:.1f}% gain — review position"
        )

    # ── WATCH-LEVEL signals ───────────────────────────────────

    # Stop within 2% of current price
    if 0 < stop_dist_pct < 2 and not any('STOP HIT' in s for s in exit_signals):
        watch_signals.append(
            f"Stop only {stop_dist_pct:.1f}% away (₹{stop:.0f}) — tighten trailing stop or be ready to exit"
        )

    # Moderately overbought — partial booking territory
    if 75 <= rsi <= 80:
        watch_signals.append(
            f"RSI {rsi:.0f} — approaching overbought, consider booking 40% here"
        )

    # Volume drying up after run — distribution starting
    if unrealised_pct > 3 and vol_ratio < 0.5 and green_days >= 3:
        watch_signals.append(
            f"Volume dried up ({vol_ratio:.1f}× avg) after {green_days} green days "
            f"— buyers losing conviction"
        )

    # T1 close or reached
    if t1 and price >= t1:
        watch_signals.append(
            f"T1 ₹{t1:.0f} REACHED (+{((t1/entry)-1)*100:.1f}% from entry) "
            f"— book 40% position, move stop to breakeven, trail the rest"
        )
    elif t1_dist_pct is not None and 0 < t1_dist_pct < 1.5:
        watch_signals.append(
            f"T1 ₹{t1:.0f} within {t1_dist_pct:.1f}% — prepare limit sell order for 40% of position"
        )

    # ── Trailing stop ─────────────────────────────────────────
    trailing = _trailing_stop_suggestion(price, entry, atr, unrealised_pct)

    # ── Verdict ───────────────────────────────────────────────
    if exit_signals:
        verdict = 'EXIT NOW'
    elif watch_signals:
        verdict = 'WATCH'
    else:
        verdict = 'HOLD'
        # Add a positive confirmation so it's not blank
        watch_signals = [
            f"Setup intact — price {'above' if ema21 and price > ema21 else 'at'} EMA21"
            f", RSI {rsi:.0f}, held {days_held} days"
        ]

    return {
        'verdict': verdict,
        'exit_signals': exit_signals,
        'watch_signals': watch_signals,
        'price': round(price, 2),
        'unrealised_pnl': round(unrealised_pnl, 2),
        'unrealised_pct': round(unrealised_pct, 2),
        'days_held': days_held,
        'stop_dist_pct': round(stop_dist_pct, 1),
        't1_dist_pct': round(t1_dist_pct, 1) if t1_dist_pct is not None else None,
        'rsi': round(rsi, 1),
        'ema21': round(ema21, 2) if ema21 else None,
        'trailing_stop': trailing,
    }


# ─────────────────────────────────────────────────────────────
# BATCH RUNNER
# ─────────────────────────────────────────────────────────────

def run_exit_signals(verbose: bool = True) -> list:
    """
    Check all open journal trades for exit signals.
    Returns list of result dicts (each merged with the original trade dict).
    """
    trades = get_open_trades()
    if not trades:
        if verbose:
            print("\n  No open trades in journal.\n")
        return []

    results = []
    for trade in trades:
        sym = trade['symbol']
        if verbose:
            print(f"  Checking {sym}...", end=' ', flush=True)

        df     = _fetch_data(sym)
        result = check_exit_signal(trade, df)
        result['trade'] = trade
        result['symbol'] = sym   # top-level key so exit_map lookup never misses
        results.append(result)

        if verbose:
            print(f"→ {result['verdict']}")

    return results


# ─────────────────────────────────────────────────────────────
# REPORT PRINTER
# ─────────────────────────────────────────────────────────────

def print_exit_report(results: list):
    """Pretty-print exit signals for all open trades."""
    if not results:
        return

    W = 72
    print(f"\n{'═' * W}")
    print(f"  EXIT SIGNAL MONITOR  [{date.today().strftime('%d %b %Y')}]")
    print(f"{'═' * W}")

    total_pnl   = 0
    exit_count  = 0
    watch_count = 0
    hold_count  = 0

    for r in results:
        trade   = r['trade']
        sym     = trade['symbol']
        verdict = r['verdict']

        icon = {'EXIT NOW': '🔴', 'WATCH': '🟡', 'HOLD': '🟢'}.get(verdict, '⚪')

        price_str = f"₹{r['price']:.2f}" if r['price'] else "N/A"
        pnl       = r['unrealised_pnl']
        pnl_pct   = r['unrealised_pct']
        pnl_str   = ""
        if pnl is not None:
            sign    = '+' if pnl >= 0 else ''
            pnl_str = f"  P&L: {sign}₹{pnl:,.0f} ({sign}{pnl_pct:.1f}%)"
            total_pnl += pnl

        days_str     = f"  Day {r['days_held']}" if r['days_held'] is not None else ""
        stop_str     = f"  Stop {r['stop_dist_pct']:.1f}% away" if r['stop_dist_pct'] else ""
        t1_str = ""
        if r['t1_dist_pct'] is not None:
            t1_label = "HIT" if r['t1_dist_pct'] <= 0 else (str(round(r['t1_dist_pct'], 1)) + "% away")
            t1_str   = "  T1 " + t1_label

        t1_display = f"T1 ₹{trade['target_1']:.0f}" if trade.get('target_1') else "No T1"

        print(f"\n  {icon} {sym:<12}  {verdict}  {price_str}{pnl_str}")
        print(f"     Entry ₹{trade['entry_price']:.2f}  |"
              f"  Stop ₹{trade['stop_loss']:.2f}{stop_str}  |"
              f"  {t1_display}{t1_str}{days_str}")

        all_signals = r['exit_signals'] + r['watch_signals']
        for sig in all_signals:
            print(f"     → {sig}")

        if r.get('trailing_stop'):
            print(f"     ↗  Trailing stop: ₹{r['trailing_stop']:.2f}"
                  f"  (locks in {((r['trailing_stop']/trade['entry_price'])-1)*100:.1f}%"
                  f" from entry)")

        if verdict == 'EXIT NOW':
            exit_count += 1
        elif verdict == 'WATCH':
            watch_count += 1
        else:
            hold_count += 1

    print(f"\n{'─' * W}")
    print(f"  🔴 EXIT NOW: {exit_count}  |  🟡 WATCH: {watch_count}  |  🟢 HOLD: {hold_count}")
    sign = '+' if total_pnl >= 0 else ''
    print(f"  Total unrealised P&L: {sign}₹{total_pnl:,.0f}")
    print()


# ─────────────────────────────────────────────────────────────
# ENTRY POINT
# ─────────────────────────────────────────────────────────────

if __name__ == '__main__':
    print("Fetching exit signals for all open journal trades...")
    results = run_exit_signals(verbose=True)
    print_exit_report(results)
