"""
strategy_comparator.py — Backtest comparison: Current Strategy vs Vivek Equity Tool

RESEARCH ONLY — results are informational, not for live/paper trading.

Usage:
    python3 strategy_comparator.py [--days 30|60|90|180] [--symbols RELIANCE INFY TCS]
    python3 strategy_comparator.py               # runs 30/60/90/180 for top-20 watchlist

Execution assumptions (identical for both strategies):
    - Entry  : next-day open after signal candle
    - Exit   : next-day open after exit signal candle
    - Slippage: 0.1% of entry price (realistic NSE mid-cap)
    - Transaction cost: ₹20 flat per side (Zerodha-style)
    - Position size: ₹50,000 per trade (fixed for fairness)
    - Capital: unlimited (backtest only — size does not change signals)
    - No pyramiding, no partial exits
    - No look-ahead: signals computed only from data available at that bar
"""

import argparse
import sys
import os
from datetime import datetime, timedelta
from typing import Optional

import numpy as np
import pandas as pd

_ROOT = os.path.dirname(os.path.abspath(__file__))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from market_data import get_candles
from strategy.vivek_equity_tool import (
    generate_vivek_signals, SIG_BUY, SIG_SELL, SIG_CLOSE, SIG_HOLD
)

try:
    from config import WATCHLIST
except ImportError:
    WATCHLIST = [
        "RELIANCE", "INFY", "TCS", "HDFCBANK", "ICICIBANK",
        "WIPRO", "AXISBANK", "TATASTEEL", "SBIN", "KOTAKBANK",
        "BAJFINANCE", "MARUTI", "LT", "SUNPHARMA", "HINDALCO",
        "ADANIENT", "ONGC", "NTPC", "POWERGRID", "CIPLA",
    ]

# ─── backtest constants ────────────────────────────────────────────────────────
_SLIPPAGE_PCT   = 0.001   # 0.1% per side
_TXN_COST       = 20.0    # ₹20 flat per side
_POSITION_SIZE  = 50_000  # ₹50,000 per trade
_LOOKBACK_DAYS  = 380     # fetch enough history for all windows


# ─────────────────────────────────────────────────────────────────────────────
# Current Strategy: opportunity-finder based signals
# Simplified for backtest: BUY when EMA21 > EMA50 + RSI 45-72 + ADX>20 + vol ok
# Exit: EMA21 drops below EMA50 or ATR stop hit
# ─────────────────────────────────────────────────────────────────────────────

def _current_strategy_signals(df: pd.DataFrame) -> pd.DataFrame:
    """
    Generate simplified signals from the current production strategy logic.

    BUY  condition:
        close > EMA21 > EMA50 (alignment)
        AND RSI between 45 and 72
        AND ADX > 20
        AND volume > 1.5× 20-day average
        AND not already in position

    EXIT condition:
        EMA21 drops below EMA50
        OR close < ATR-stop (1.5× ATR14 below entry)

    Returns df with columns: CS_Signal, CS_Condition
    """
    from technical import add_ema, add_sma, add_rsi, add_adx, add_atr, add_volume

    r = df.copy()
    r = add_ema(r, [21, 50])
    r = add_sma(r, [50])
    r = add_rsi(r)
    r = add_adx(r)
    r = add_atr(r)
    r = add_volume(r)

    n = len(r)
    condition  = np.zeros(n, dtype=int)   # 0=flat, 1=long
    signal     = np.full(n, SIG_HOLD, dtype=object)
    entry_stop = np.nan

    for i in range(1, n):
        row = r.iloc[i]
        prev_cond = condition[i - 1]

        # Skip if any key indicator is NaN
        if any(pd.isna(row[c]) for c in ['EMA21', 'EMA50', 'RSI', 'ADX', 'ATR',
                                           'Vol_Ratio']):
            condition[i] = prev_cond
            continue

        aligned = (row['Close'] > row['EMA21']) and (row['EMA21'] > row['EMA50'])
        rsi_ok  = 45 <= row['RSI'] <= 72
        adx_ok  = row['ADX'] >= 20
        vol_ok  = row['Vol_Ratio'] >= 1.5

        ema_cross_down = row['EMA21'] < row['EMA50']
        stop_hit = (not np.isnan(entry_stop)) and (row['Close'] < entry_stop)

        if prev_cond == 0 and aligned and rsi_ok and adx_ok and vol_ok:
            condition[i] = 1
            signal[i] = SIG_BUY
            entry_stop = row['Close'] - 1.5 * row['ATR']
        elif prev_cond == 1 and (ema_cross_down or stop_hit):
            condition[i] = 0
            signal[i] = SIG_SELL
            entry_stop = np.nan
        else:
            condition[i] = prev_cond

    r['CS_Signal']    = signal
    r['CS_Condition'] = condition
    return r


# ─────────────────────────────────────────────────────────────────────────────
# Trade simulator (shared between both strategies)
# ─────────────────────────────────────────────────────────────────────────────

def _simulate_trades(df: pd.DataFrame, signal_col: str,
                     start_date: str, end_date: str,
                     structure_col: Optional[str] = None) -> list[dict]:
    """
    Simulate trades from signal_col within [start_date, end_date].

    Entry: next-day open after BUY signal + slippage
    Exit : next-day open after SELL/CLOSE signal + slippage
    Force-close on end_date at close if still in position.

    structure_col: if set, BUY signals are suppressed when df[structure_col] is False/NaN.

    Returns list of trade dicts.
    """
    mask = (df.index >= start_date) & (df.index <= end_date)
    sub  = df.loc[mask].copy()

    trades = []
    in_trade = False
    entry_price = 0.0
    entry_date  = None
    shares      = 0

    signals    = sub[signal_col].values
    opens      = sub['Open'].values
    closes     = sub['Close'].values
    dates      = sub.index
    struct_ok  = sub[structure_col].values if structure_col else None

    for i in range(len(sub)):
        if not in_trade:
            # Structure filter: skip BUY if price is below SMA200
            if struct_ok is not None and (pd.isna(struct_ok[i]) or not struct_ok[i]):
                continue
            if signals[i] == SIG_BUY:
                # Enter at next bar's open
                if i + 1 < len(sub):
                    raw_entry = opens[i + 1]
                    entry_price = raw_entry * (1 + _SLIPPAGE_PCT)
                    shares = int(_POSITION_SIZE / entry_price)
                    if shares < 1:
                        continue
                    entry_date = dates[i + 1]
                    in_trade = True
        else:
            is_exit = signals[i] in (SIG_SELL, SIG_CLOSE)
            is_last = (i == len(sub) - 1)
            if is_exit or is_last:
                if i + 1 < len(sub) and not is_last:
                    raw_exit = opens[i + 1]
                    exit_date = dates[i + 1]
                else:
                    raw_exit = closes[i]
                    exit_date = dates[i]
                exit_price = raw_exit * (1 - _SLIPPAGE_PCT)
                gross_pnl  = (exit_price - entry_price) * shares
                net_pnl    = gross_pnl - 2 * _TXN_COST
                holding    = (exit_date - entry_date).days
                trades.append({
                    'entry_date':  entry_date,
                    'exit_date':   exit_date,
                    'entry_price': round(entry_price, 2),
                    'exit_price':  round(exit_price, 2),
                    'shares':      shares,
                    'gross_pnl':   round(gross_pnl, 2),
                    'net_pnl':     round(net_pnl, 2),
                    'holding_days': holding,
                    'win':         net_pnl > 0,
                })
                in_trade = False
                entry_stop = np.nan

    return trades


# ─────────────────────────────────────────────────────────────────────────────
# Performance metrics
# ─────────────────────────────────────────────────────────────────────────────

def _metrics(trades: list[dict]) -> dict:
    """Compute all comparison metrics from a list of trade dicts."""
    if not trades:
        return {
            'trade_count': 0, 'win_rate': 0.0, 'profit_factor': 0.0,
            'expectancy': 0.0, 'net_pnl': 0.0, 'max_drawdown': 0.0,
            'avg_winner': 0.0, 'avg_loser': 0.0, 'largest_win': 0.0,
            'largest_loss': 0.0, 'exposure_pct': 0.0, 'avg_holding_days': 0.0,
        }

    pnls     = [t['net_pnl'] for t in trades]
    winners  = [p for p in pnls if p > 0]
    losers   = [p for p in pnls if p <= 0]

    net_pnl      = sum(pnls)
    trade_count  = len(trades)
    win_rate     = len(winners) / trade_count * 100 if trade_count else 0
    gross_wins   = sum(winners) if winners else 0.0
    gross_losses = abs(sum(losers)) if losers else 0.0
    profit_factor = (gross_wins / gross_losses) if gross_losses > 0 else float('inf')
    expectancy   = net_pnl / trade_count if trade_count else 0
    avg_winner   = np.mean(winners) if winners else 0.0
    avg_loser    = np.mean(losers)  if losers  else 0.0
    largest_win  = max(winners) if winners else 0.0
    largest_loss = min(losers)  if losers  else 0.0
    avg_holding  = np.mean([t['holding_days'] for t in trades])

    # Max drawdown on cumulative equity curve
    equity = np.cumsum(pnls)
    peak   = np.maximum.accumulate(equity)
    dd     = equity - peak
    max_dd = float(np.min(dd)) if len(dd) else 0.0

    # Exposure: total days in trade / total calendar days in window
    total_held = sum(t['holding_days'] for t in trades)
    first_date = min(t['entry_date'] for t in trades)
    last_date  = max(t['exit_date']  for t in trades)
    window_days = max((last_date - first_date).days, 1)
    exposure_pct = min(total_held / window_days * 100, 100.0)

    return {
        'trade_count':      trade_count,
        'win_rate':         round(win_rate, 1),
        'profit_factor':    round(profit_factor, 2),
        'expectancy':       round(expectancy, 0),
        'net_pnl':          round(net_pnl, 0),
        'max_drawdown':     round(max_dd, 0),
        'avg_winner':       round(avg_winner, 0),
        'avg_loser':        round(avg_loser, 0),
        'largest_win':      round(largest_win, 0),
        'largest_loss':     round(largest_loss, 0),
        'exposure_pct':     round(exposure_pct, 1),
        'avg_holding_days': round(avg_holding, 1),
    }


# ─────────────────────────────────────────────────────────────────────────────
# Per-symbol comparison
# ─────────────────────────────────────────────────────────────────────────────

def compare_symbol(symbol: str, days: int,
                   structure_filter: bool = True) -> Optional[dict]:
    """
    Run both strategies on `symbol` over the past `days` days.
    Returns comparison dict or None if data unavailable.

    structure_filter: if True, BUY entries are only taken when close > SMA200
    (proxy for Vivek's monthly uptrend structure requirement).
    """
    end_date   = datetime.now().date()
    start_date = end_date - timedelta(days=days)

    df = get_candles(symbol, interval='1d', days=_LOOKBACK_DAYS)
    if df is None or len(df) < 60:
        return None

    # Remove any live/incomplete candle (today's candle if market is open)
    if df.index[-1].date() == end_date:
        from market_data import is_market_open
        if is_market_open():
            df = df.iloc[:-1]

    if len(df) < 60:
        return None

    # Structure filter proxy: SMA200 — only enter trades when price is above it
    struct_col = None
    if structure_filter:
        df = df.copy()
        df['Structure_OK'] = df['Close'] > df['Close'].rolling(200).mean()
        struct_col = 'Structure_OK'

    # Vivek strategy signals
    veq = generate_vivek_signals(df)
    if struct_col:
        veq[struct_col] = df[struct_col]
    veq_trades = _simulate_trades(veq, 'VEQ_Signal',
                                   str(start_date), str(end_date),
                                   structure_col=struct_col)

    # Current strategy signals
    cs = _current_strategy_signals(df)
    if struct_col:
        cs[struct_col] = df[struct_col]
    cs_trades = _simulate_trades(cs, 'CS_Signal',
                                  str(start_date), str(end_date),
                                  structure_col=struct_col)

    return {
        'symbol':  symbol,
        'days':    days,
        'vivek':   _metrics(veq_trades),
        'current': _metrics(cs_trades),
        'veq_trade_list': veq_trades,
        'cs_trade_list':  cs_trades,
    }


# ─────────────────────────────────────────────────────────────────────────────
# Aggregate comparison across watchlist
# ─────────────────────────────────────────────────────────────────────────────

def run_comparison(symbols: list[str], days: int,
                   verbose: bool = True,
                   structure_filter: bool = True) -> dict:
    """
    Run comparison across all symbols for a given window.
    Returns aggregated metrics dict.

    structure_filter: if True, applies 200-day SMA gate on every BUY entry.
    """
    sf_label = "ON (price > SMA200)" if structure_filter else "OFF"
    print(f"\n{'='*60}")
    print(f"  BACKTEST COMPARISON — {days}-DAY WINDOW")
    print(f"  Symbols: {len(symbols)}")
    print(f"  Structure filter: {sf_label}")
    print(f"  Slippage: {_SLIPPAGE_PCT*100:.1f}% | TxnCost: ₹{_TXN_COST}/side")
    print(f"  Position size: ₹{_POSITION_SIZE:,}")
    print(f"{'='*60}")

    all_veq = []
    all_cs  = []
    results = []

    for symbol in symbols:
        try:
            r = compare_symbol(symbol, days, structure_filter=structure_filter)
        except Exception as e:
            print(f"  [SKIP] {symbol}: {e}")
            continue

        if r is None:
            print(f"  [SKIP] {symbol}: insufficient data")
            continue

        all_veq.extend(r['veq_trade_list'])
        all_cs.extend(r['cs_trade_list'])
        results.append(r)

        if verbose:
            v = r['vivek']
            c = r['current']
            print(f"\n  {symbol}:")
            print(f"    Vivek  : {v['trade_count']} trades | "
                  f"WR {v['win_rate']}% | PF {v['profit_factor']} | "
                  f"Net ₹{v['net_pnl']:,}")
            print(f"    Current: {c['trade_count']} trades | "
                  f"WR {c['win_rate']}% | PF {c['profit_factor']} | "
                  f"Net ₹{c['net_pnl']:,}")

    veq_agg = _metrics(all_veq)
    cs_agg  = _metrics(all_cs)

    print(f"\n{'─'*60}")
    print(f"  AGGREGATE ACROSS {len(results)} SYMBOLS — {days} DAYS")
    print(f"{'─'*60}")
    _print_comparison(veq_agg, cs_agg)

    return {
        'days':       days,
        'symbols':    len(results),
        'vivek_agg':  veq_agg,
        'current_agg': cs_agg,
        'per_symbol': results,
    }


def _print_comparison(veq: dict, cs: dict) -> None:
    rows = [
        ("Trade count",        veq['trade_count'],      cs['trade_count'],      ""),
        ("Win rate",           f"{veq['win_rate']}%",   f"{cs['win_rate']}%",   ""),
        ("Profit factor",      veq['profit_factor'],    cs['profit_factor'],    ""),
        ("Expectancy / trade", f"₹{veq['expectancy']:,}", f"₹{cs['expectancy']:,}", ""),
        ("Net P&L",            f"₹{veq['net_pnl']:,}",  f"₹{cs['net_pnl']:,}",  ""),
        ("Max drawdown",       f"₹{veq['max_drawdown']:,}", f"₹{cs['max_drawdown']:,}", ""),
        ("Avg winner",         f"₹{veq['avg_winner']:,}", f"₹{cs['avg_winner']:,}", ""),
        ("Avg loser",          f"₹{veq['avg_loser']:,}", f"₹{cs['avg_loser']:,}", ""),
        ("Largest win",        f"₹{veq['largest_win']:,}", f"₹{cs['largest_win']:,}", ""),
        ("Largest loss",       f"₹{veq['largest_loss']:,}", f"₹{cs['largest_loss']:,}", ""),
        ("Exposure",           f"{veq['exposure_pct']}%", f"{cs['exposure_pct']}%", ""),
        ("Avg holding days",   veq['avg_holding_days'], cs['avg_holding_days'], ""),
    ]
    print(f"\n  {'Metric':<22} {'Vivek':>14} {'Current':>14}")
    print(f"  {'─'*22} {'─'*14} {'─'*14}")
    for label, v, c, _ in rows:
        print(f"  {label:<22} {str(v):>14} {str(c):>14}")


# ─────────────────────────────────────────────────────────────────────────────
# Multi-window report
# ─────────────────────────────────────────────────────────────────────────────

def full_report(symbols: list[str], structure_filter: bool = True) -> dict:
    """Run 30 / 60 / 90 / 180-day comparisons and return all results."""
    all_results = {}
    for days in [30, 60, 90, 180]:
        all_results[days] = run_comparison(symbols, days, verbose=False,
                                           structure_filter=structure_filter)
    return all_results


# ─────────────────────────────────────────────────────────────────────────────
# CLI entry point
# ─────────────────────────────────────────────────────────────────────────────

if __name__ == '__main__':
    parser = argparse.ArgumentParser(
        description='Compare Vivek Equity Tool vs Current Strategy'
    )
    parser.add_argument('--days', type=int, choices=[30, 60, 90, 180],
                        default=None,
                        help='Backtest window (default: all four windows)')
    parser.add_argument('--symbols', nargs='+', default=None,
                        help='Symbols to compare (default: top-20 watchlist)')
    parser.add_argument('--no-structure-filter', action='store_true',
                        help='Disable 200-day SMA structure filter (runs on all stocks)')
    args = parser.parse_args()

    symbols = args.symbols or WATCHLIST[:20]
    use_structure_filter = not args.no_structure_filter

    print("\n  ⚠  RESEARCH ONLY — NOT CONNECTED TO LIVE/PAPER TRADING")
    print("  Past backtest results do not guarantee future performance.\n")

    if args.days:
        run_comparison(symbols, args.days, verbose=True,
                       structure_filter=use_structure_filter)
    else:
        full_report(symbols, structure_filter=use_structure_filter)
