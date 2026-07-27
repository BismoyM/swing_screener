#!/usr/bin/env python3
"""
backtest.py — Phase 8: Simplified signal backtesting

Replay historical bars for a given signal (RSI zone + EMA aligned).
For each signal occurrence, measure if price gained N% in the next K bars.

Usage:
    python3 backtest.py                            # backtest all MY_WATCHLIST stocks
    python3 backtest.py --symbol AZAD              # single stock
    python3 backtest.py --gain 5 --bars 20         # custom gain target and window
    python3 backtest.py --fast                     # skip data download, use cached
"""

import sys
import argparse
import pandas as pd
import numpy as np

from fetch import get_ohlcv
from technical import add_all
from config import CRITERIA, MY_WATCHLIST, BENCHMARK


def _detect_signal(df: pd.DataFrame, idx: int) -> bool:
    """
    Returns True if the bar at `idx` meets our entry signal:
      - Price > EMA21
      - EMA21 > EMA50
      - RSI in [45, 72]
      - ADX ≥ 20
    """
    try:
        row = df.iloc[idx]
        price = float(row['Close'])
        ema21 = float(row.get('EMA21', 0) or 0)
        ema50 = float(row.get('EMA50', 0) or 0)
        rsi   = float(row.get('RSI',   50) or 50)
        adx   = float(row.get('ADX',   0) or 0)

        return (
            price > ema21 > ema50
            and 45 <= rsi <= 72
            and adx >= 20
        )
    except Exception:
        return False


def backtest_symbol(df: pd.DataFrame, symbol: str,
                    gain_pct: float = 5.0, max_bars: int = 20) -> dict:
    """
    Backtest the entry signal on one stock's history.

    Scans each bar from index 200 to len-max_bars-1.
    At each signal bar, checks if price exceeded entry+gain_pct% within max_bars.
    Stop loss is at entry - 1.5×ATR (same as live screener).

    Returns:
        symbol, total_signals, wins, losses, win_rate, avg_gain,
        avg_loss, profit_factor, sample_size
    """
    if df is None or len(df) < 200 + max_bars:
        return {
            'symbol': symbol, 'error': f'Insufficient data ({len(df) if df is not None else 0} bars)',
        }

    gains  = []
    losses = []

    close_col = df['Close'].values
    atr_col   = df.get('ATR', pd.Series([0]*len(df))).values if 'ATR' in df.columns else [0]*len(df)

    for i in range(200, len(df) - max_bars - 1):
        if not _detect_signal(df, i):
            continue

        entry   = float(close_col[i])
        atr     = float(atr_col[i]) if atr_col[i] else entry * 0.02
        stop    = entry - 1.5 * atr
        target  = entry * (1 + gain_pct / 100)

        hit_target = False
        hit_stop   = False
        best_gain  = 0.0
        worst_loss = 0.0

        for j in range(i + 1, min(i + max_bars + 1, len(df))):
            high = float(df['High'].iloc[j])
            low  = float(df['Low'].iloc[j])

            if low <= stop:
                hit_stop   = True
                worst_loss = (stop - entry) / entry * 100
                break
            if high >= target:
                hit_target = True
                best_gain  = gain_pct
                break

            # Track best close-to-close gain so far
            cur_close  = float(df['Close'].iloc[j])
            best_gain  = max(best_gain, (cur_close - entry) / entry * 100)
            worst_loss = min(worst_loss, (cur_close - entry) / entry * 100)

        if hit_target:
            gains.append(gain_pct)
        elif hit_stop:
            losses.append(worst_loss)
        else:
            # Bar expired — use final bar's gain/loss
            final = float(df['Close'].iloc[i + max_bars])
            ret   = (final - entry) / entry * 100
            if ret > 0:
                gains.append(ret)
            else:
                losses.append(ret)

    total = len(gains) + len(losses)
    if total == 0:
        return {'symbol': symbol, 'error': 'No signals found in history'}

    avg_g  = sum(gains)  / len(gains)  if gains  else 0
    avg_l  = abs(sum(losses) / len(losses)) if losses else 0
    gross_win  = sum(gains)
    gross_loss = abs(sum(losses))
    pf = round(gross_win / gross_loss, 2) if gross_loss > 0 else float('inf')

    return {
        'symbol':        symbol,
        'total_signals': total,
        'wins':          len(gains),
        'losses':        len(losses),
        'win_rate':      round(len(gains) / total * 100, 1),
        'avg_gain_pct':  round(avg_g, 2),
        'avg_loss_pct':  round(avg_l, 2),
        'profit_factor': pf,
        'gross_win':     round(gross_win, 1),
        'gross_loss':    round(gross_loss, 1),
        'error':         None,
    }


def run_backtest(symbols: list = None, gain_pct: float = 5.0, max_bars: int = 20):
    """
    Download data and run backtest for each symbol.
    Prints a ranked results table.
    """
    if symbols is None:
        symbols = MY_WATCHLIST

    print(f"\nBacktest — Signal: RSI[45-72] + Price>EMA21>EMA50 + ADX≥20")
    print(f"           Target: +{gain_pct}% within {max_bars} bars  |  Stop: 1.5×ATR")
    print(f"           Universe: {len(symbols)} stocks")
    print("Downloading data...", end=' ', flush=True)

    all_syms  = list(dict.fromkeys(symbols + [BENCHMARK]))
    price_data = get_ohlcv(all_syms, days=600)
    price_data.pop(BENCHMARK, None)
    print(f"done  [{len(price_data)} fetched]")

    print("Computing indicators...", end=' ', flush=True)
    for sym in list(price_data.keys()):
        try:
            price_data[sym] = add_all(price_data[sym], CRITERIA)
        except Exception:
            del price_data[sym]
    print("done")

    print("Backtesting signals...")
    results = []
    for sym in symbols:
        df = price_data.get(sym)
        r  = backtest_symbol(df, sym, gain_pct=gain_pct, max_bars=max_bars)
        if not r.get('error'):
            results.append(r)
        else:
            print(f"  {sym}: {r.get('error')}")

    # Sort by profit factor desc
    results.sort(key=lambda x: x.get('profit_factor', 0), reverse=True)

    W = 85
    print(f"\n{'═'*W}")
    print(f"  BACKTEST RESULTS  [{len(results)}/{len(symbols)} symbols with valid data]")
    print(f"  Target: +{gain_pct}% in ≤{max_bars} bars  |  Stop: 1.5×ATR")
    print(f"{'═'*W}")
    print(f"  {'Symbol':<12}  {'Signals':>7}  {'WinRate':>7}  {'AvgGain':>7}  "
          f"{'AvgLoss':>7}  {'PF':>6}  Verdict")
    print(f"  {'─'*12}  {'─'*7}  {'─'*7}  {'─'*7}  {'─'*7}  {'─'*6}  {'─'*22}")

    for r in results:
        pf_str  = f"{r['profit_factor']:.2f}" if r['profit_factor'] != float('inf') else "∞"
        wr      = r['win_rate']
        pf_val  = r['profit_factor'] if r['profit_factor'] != float('inf') else 99

        if pf_val >= 2.0 and wr >= 55:
            verdict = 'EXCELLENT setup'
        elif pf_val >= 1.5 and wr >= 50:
            verdict = 'GOOD setup'
        elif pf_val >= 1.0:
            verdict = 'marginal'
        else:
            verdict = 'AVOID — lossy signal'

        print(f"  {r['symbol']:<12}  {r['total_signals']:>7}  {r['win_rate']:>6.1f}%"
              f"  {r['avg_gain_pct']:>+6.1f}%  {-r['avg_loss_pct']:>+6.1f}%"
              f"  {pf_str:>6}  {verdict}")

    if results:
        avg_wr  = sum(r['win_rate']  for r in results) / len(results)
        avg_pf  = sum(r['profit_factor'] for r in results if r['profit_factor'] != float('inf')) / len(results)
        print(f"\n  Average win rate: {avg_wr:.1f}%   Average profit factor: {avg_pf:.2f}")
    print()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description="Signal backtest")
    parser.add_argument('--symbol',  type=str,   help='Single stock to backtest')
    parser.add_argument('--gain',    type=float, default=5.0, help='Target gain %% (default 5)')
    parser.add_argument('--bars',    type=int,   default=20,  help='Max bars window (default 20)')
    args = parser.parse_args()

    syms = [args.symbol.upper()] if args.symbol else None
    run_backtest(symbols=syms, gain_pct=args.gain, max_bars=args.bars)
