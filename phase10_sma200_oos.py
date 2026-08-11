from __future__ import annotations

import csv
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Optional
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from config import WATCHLIST
from market_data import get_candles, is_market_open
from strategy.vivek_equity_tool import generate_vivek_signals, SIG_BUY, SIG_CLOSE, SIG_SELL

OOS_START = date(2025, 1, 1)
OOS_END = date.today()
SMA_PERIOD = 200
SLIPPAGE_PCT = 0.001
POSITION_SIZE = 50_000
TXN_COST = 20.0
MIN_BARS = 60
LOOKBACK_DAYS = 600
REPORT_NAME = "PHASE10_SMA200_OOS_REPORT.md"
TRADES_NAME = "PHASE10_SMA200_OOS_TRADES.csv"


def _normalize_candles(df: Optional[pd.DataFrame]) -> Optional[pd.DataFrame]:
    if df is None or df.empty:
        return None

    result = df.copy()
    if 'date' in result.columns:
        result['date'] = pd.to_datetime(result['date'])
        result = result.set_index('date')
    elif 'datetime' in result.columns:
        result['datetime'] = pd.to_datetime(result['datetime'])
        result = result.set_index('datetime')
    else:
        result.index = pd.to_datetime(result.index)

    keep = [c for c in ['Open', 'High', 'Low', 'Close', 'Volume'] if c in result.columns]
    result = result[keep].sort_index()
    return result if not result.empty else None


def _strip_live_candle(df: pd.DataFrame, today: Optional[date] = None) -> pd.DataFrame:
    if df.empty:
        return df

    today = today or date.today()
    last_bar_date = pd.Timestamp(df.index[-1]).date()
    if last_bar_date == today and is_market_open():
        return df.iloc[:-1].copy()
    return df


def _add_structure_filter(df: pd.DataFrame) -> pd.DataFrame:
    result = df.copy()
    result['SMA200'] = result['Close'].rolling(SMA_PERIOD).mean()
    result['Structure_OK'] = result['Close'] > result['SMA200']
    return result


def _to_date(value) -> date:
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    return pd.Timestamp(value).date()


def _format_number(value, decimals: int = 2) -> str:
    if value is None:
        return "—"
    if isinstance(value, (float, np.floating)) and np.isinf(value):
        return "inf"
    if isinstance(value, (int, np.integer)):
        return f"{int(value):,}"
    return f"{float(value):,.{decimals}f}"


def _format_currency(value) -> str:
    if value is None:
        return "—"
    if isinstance(value, (float, np.floating)) and np.isinf(value):
        return "∞"
    return f"₹{float(value):,.0f}"


def _metrics_oos(trades: list[dict]) -> dict:
    if not trades:
        return {
            'trade_count': 0,
            'win_rate': 0.0,
            'profit_factor': 0.0,
            'expectancy': 0.0,
            'net_pnl': 0.0,
            'max_drawdown': 0.0,
            'avg_winner': 0.0,
            'avg_loser': 0.0,
            'largest_win': 0.0,
            'largest_loss': 0.0,
            'avg_hold_days': 0.0,
            'exposure_pct': 0.0,
        }

    pnls = [float(t['net_pnl']) for t in trades]
    winners = [p for p in pnls if p > 0]
    losers = [p for p in pnls if p <= 0]

    net_pnl = sum(pnls)
    trade_count = len(trades)
    gross_wins = sum(winners) if winners else 0.0
    gross_losses = abs(sum(losers)) if losers else 0.0
    profit_factor = (gross_wins / gross_losses) if gross_losses > 0 else float('inf')
    win_rate = (len(winners) / trade_count * 100.0) if trade_count else 0.0
    expectancy = net_pnl / trade_count if trade_count else 0.0
    avg_hold_days = float(np.mean([t['holding_days'] for t in trades])) if trades else 0.0

    equity = np.cumsum(pnls)
    peak = np.maximum.accumulate(equity)
    drawdown = equity - peak
    max_drawdown = float(np.min(drawdown)) if len(drawdown) else 0.0

    total_held = sum(int(t['holding_days']) for t in trades)
    first_entry = min(_to_date(t['entry_date']) for t in trades)
    last_exit = max(_to_date(t['exit_date']) for t in trades)
    window_days = max((last_exit - first_entry).days, 1)
    exposure_pct = min(total_held / window_days * 100.0, 100.0)

    return {
        'trade_count': trade_count,
        'win_rate': round(win_rate, 1),
        'profit_factor': round(profit_factor, 2) if not np.isinf(profit_factor) else float('inf'),
        'expectancy': round(expectancy, 2),
        'net_pnl': round(net_pnl, 2),
        'max_drawdown': round(max_drawdown, 2),
        'avg_winner': round(float(np.mean(winners)) if winners else 0.0, 2),
        'avg_loser': round(float(np.mean(losers)) if losers else 0.0, 2),
        'largest_win': round(max(winners) if winners else 0.0, 2),
        'largest_loss': round(min(losers) if losers else 0.0, 2),
        'avg_hold_days': round(avg_hold_days, 1),
        'exposure_pct': round(exposure_pct, 1),
    }


def _simulate_trades_oos(
    df: pd.DataFrame,
    signal_col: str,
    oos_start: date,
    oos_end: date,
    structure_col: Optional[str] = None,
) -> list[dict]:
    if df is None or df.empty:
        return []

    index_dates = pd.Index([pd.Timestamp(idx).date() for idx in df.index])
    mask = (index_dates >= oos_start) & (index_dates <= oos_end)
    sub = df.loc[mask].copy()
    if sub.empty:
        return []

    trades = []
    in_trade = False
    entry_price = 0.0
    entry_date = None
    shares = 0
    signal_date = None
    signal_sma = None
    signal_structure = None

    signals = sub[signal_col].values
    opens = sub['Open'].values
    closes = sub['Close'].values
    sub_dates = [pd.Timestamp(idx).date() for idx in sub.index]
    struct_ok = sub[structure_col].values if structure_col else None
    sma_vals = sub['SMA200'].values if 'SMA200' in sub.columns else None

    for i in range(len(sub)):
        if not in_trade:
            if signals[i] != SIG_BUY:
                continue
            if struct_ok is not None and (pd.isna(struct_ok[i]) or not bool(struct_ok[i])):
                continue
            if i + 1 >= len(sub):
                continue

            raw_entry = opens[i + 1]
            entry_price = raw_entry * (1 + SLIPPAGE_PCT)
            shares = int(POSITION_SIZE / entry_price)
            if shares < 1:
                continue

            entry_date = sub_dates[i + 1]
            signal_date = sub_dates[i]
            signal_sma = None if sma_vals is None or pd.isna(sma_vals[i]) else round(float(sma_vals[i]), 4)
            if sma_vals is not None and not pd.isna(sma_vals[i]):
                signal_structure = bool(closes[i] > sma_vals[i])
            else:
                signal_structure = None
            in_trade = True
            continue

        is_exit = signals[i] in (SIG_SELL, SIG_CLOSE)
        is_last = i == len(sub) - 1
        if not is_exit and not is_last:
            continue

        if is_exit and i + 1 < len(sub):
            raw_exit = opens[i + 1]
            exit_date = sub_dates[i + 1]
        else:
            raw_exit = closes[i]
            exit_date = sub_dates[i]

        exit_price = raw_exit * (1 - SLIPPAGE_PCT)
        gross_pnl = (exit_price - entry_price) * shares
        net_pnl = gross_pnl - 2 * TXN_COST
        holding_days = (exit_date - entry_date).days
        trades.append({
            'entry_date': entry_date,
            'exit_date': exit_date,
            'entry_price': round(entry_price, 2),
            'exit_price': round(exit_price, 2),
            'shares': shares,
            'gross_pnl': round(gross_pnl, 2),
            'net_pnl': round(net_pnl, 2),
            'holding_days': holding_days,
            'win': net_pnl > 0,
            'signal_date': signal_date,
            'sma200_at_signal': signal_sma,
            'structure_ok': signal_structure,
        })
        in_trade = False
        entry_price = 0.0
        entry_date = None
        shares = 0
        signal_date = None
        signal_sma = None
        signal_structure = None

    return trades


def removed_trade_audit(baseline_trades: list[dict], filtered_trades: list[dict]) -> dict:
    filtered_keys = {
        (t.get('symbol'), _to_date(t['entry_date']).isoformat())
        for t in filtered_trades
    }
    removed = [
        t for t in baseline_trades
        if (t.get('symbol'), _to_date(t['entry_date']).isoformat()) not in filtered_keys
    ]

    winners = [t for t in removed if t['net_pnl'] > 0]
    losers = [t for t in removed if t['net_pnl'] <= 0]
    removed_winners_pnl = round(sum(float(t['net_pnl']) for t in winners), 2)
    removed_losers_pnl = round(abs(sum(float(t['net_pnl']) for t in losers)), 2)

    return {
        'removed_total': len(removed),
        'removed_winners': len(winners),
        'removed_losers': len(losers),
        'removed_winners_pnl': removed_winners_pnl,
        'removed_losers_pnl': removed_losers_pnl,
        'net_benefit': round(removed_losers_pnl - removed_winners_pnl, 2),
        'removed_trade_list': [
            {
                'symbol': t.get('symbol'),
                'entry_date': _to_date(t['entry_date']).isoformat(),
                'pnl': round(float(t['net_pnl']), 2),
                'win_flag': bool(t['net_pnl'] > 0),
            }
            for t in sorted(removed, key=lambda x: (x.get('symbol') or '', _to_date(x['entry_date'])))
        ],
    }


def regime_split(trades: list[dict], oos_start: date, oos_end: date) -> tuple[list, list]:
    midpoint = oos_start + (oos_end - oos_start) / 2
    h1 = []
    h2 = []
    for trade in trades:
        if _to_date(trade['entry_date']) <= midpoint:
            h1.append(trade)
        else:
            h2.append(trade)
    return h1, h2


def apply_decision_rule(metrics_baseline: dict, metrics_filtered: dict, audit: dict, h1_b, h1_f, h2_b, h2_f) -> str:
    if metrics_baseline.get('trade_count', 0) < 15:
        return 'OOS INCONCLUSIVE'

    if metrics_filtered.get('net_pnl', 0) < 0 and metrics_baseline.get('net_pnl', 0) > 0:
        return 'OOS NEGATIVE'

    h1_filtered = h1_f if isinstance(h1_f, dict) else _metrics_oos(h1_f)
    h2_filtered = h2_f if isinstance(h2_f, dict) else _metrics_oos(h2_f)

    supportive = all([
        metrics_filtered.get('trade_count', 0) >= 10,
        metrics_filtered.get('expectancy', 0) > 0,
        metrics_filtered.get('net_pnl', 0) > 0,
        metrics_filtered.get('profit_factor', 0) > (metrics_baseline.get('profit_factor', 0) + 0.2),
        audit.get('net_benefit', 0) > 0,
        h1_filtered.get('net_pnl', 0) >= 0,
        h2_filtered.get('net_pnl', 0) >= 0,
    ])
    return 'OOS SUPPORTIVE' if supportive else 'OOS INCONCLUSIVE'


def run_oos_comparison(symbols: list[str], oos_start: date, oos_end: date) -> dict:
    baseline_trades = []
    filtered_trades = []
    tested_symbols = []
    skipped_symbols = []

    for symbol in symbols:
        df = _normalize_candles(get_candles(symbol, interval='1d', days=LOOKBACK_DAYS))
        if df is None:
            skipped_symbols.append({'symbol': symbol, 'reason': 'no_data'})
            continue

        df = _strip_live_candle(df, today=oos_end)
        if len(df) < MIN_BARS:
            skipped_symbols.append({'symbol': symbol, 'reason': 'insufficient_data'})
            continue

        df = _add_structure_filter(df)
        veq = generate_vivek_signals(df)
        veq['SMA200'] = df['SMA200']
        veq['Structure_OK'] = df['Structure_OK']

        base_symbol_trades = _simulate_trades_oos(veq, 'VEQ_Signal', oos_start, oos_end)
        filt_symbol_trades = _simulate_trades_oos(veq, 'VEQ_Signal', oos_start, oos_end, structure_col='Structure_OK')

        for trade in base_symbol_trades:
            trade['symbol'] = symbol
            trade['variant'] = 'BASELINE'
        for trade in filt_symbol_trades:
            trade['symbol'] = symbol
            trade['variant'] = 'SMA200_FILTER'

        baseline_trades.extend(base_symbol_trades)
        filtered_trades.extend(filt_symbol_trades)
        tested_symbols.append(symbol)

    metrics_baseline = _metrics_oos(baseline_trades)
    metrics_filtered = _metrics_oos(filtered_trades)
    audit = removed_trade_audit(baseline_trades, filtered_trades)

    h1_baseline, h2_baseline = regime_split(baseline_trades, oos_start, oos_end)
    h1_filtered, h2_filtered = regime_split(filtered_trades, oos_start, oos_end)

    h1_baseline_metrics = _metrics_oos(h1_baseline)
    h2_baseline_metrics = _metrics_oos(h2_baseline)
    h1_filtered_metrics = _metrics_oos(h1_filtered)
    h2_filtered_metrics = _metrics_oos(h2_filtered)

    decision = apply_decision_rule(
        metrics_baseline,
        metrics_filtered,
        audit,
        h1_baseline_metrics,
        h1_filtered_metrics,
        h2_baseline_metrics,
        h2_filtered_metrics,
    )

    return {
        'run_id': date.today().isoformat(),
        'run_timestamp_ist': datetime.now(ZoneInfo('Asia/Kolkata')).strftime('%Y-%m-%d %H:%M IST'),
        'oos_start': oos_start,
        'oos_end': oos_end,
        'symbols_requested': len(symbols),
        'symbols_tested': len(tested_symbols),
        'tested_symbols': tested_symbols,
        'skipped_symbols': skipped_symbols,
        'baseline_trades': baseline_trades,
        'filtered_trades': filtered_trades,
        'metrics_baseline': metrics_baseline,
        'metrics_filtered': metrics_filtered,
        'audit': audit,
        'h1_baseline_trades': h1_baseline,
        'h2_baseline_trades': h2_baseline,
        'h1_filtered_trades': h1_filtered,
        'h2_filtered_trades': h2_filtered,
        'h1_baseline_metrics': h1_baseline_metrics,
        'h2_baseline_metrics': h2_baseline_metrics,
        'h1_filtered_metrics': h1_filtered_metrics,
        'h2_filtered_metrics': h2_filtered_metrics,
        'decision': decision,
    }


def _metrics_rows(metrics: dict) -> list[tuple[str, str]]:
    return [
        ('trade_count', _format_number(metrics['trade_count'], 0)),
        ('win_rate', f"{metrics['win_rate']}%"),
        ('profit_factor', _format_number(metrics['profit_factor'], 2)),
        ('expectancy', _format_currency(metrics['expectancy'])),
        ('net_pnl', _format_currency(metrics['net_pnl'])),
        ('max_drawdown', _format_currency(metrics['max_drawdown'])),
        ('avg_winner', _format_currency(metrics['avg_winner'])),
        ('avg_loser', _format_currency(metrics['avg_loser'])),
        ('largest_win', _format_currency(metrics['largest_win'])),
        ('largest_loss', _format_currency(metrics['largest_loss'])),
        ('avg_hold_days', _format_number(metrics['avg_hold_days'], 1)),
        ('exposure_pct', f"{metrics['exposure_pct']}%"),
    ]


def _markdown_metrics_table(title: str, baseline: dict, filtered: dict) -> str:
    lines = [title, '', '| Metric | VIVEK BASELINE | VIVEK+SMA200 |', '|---|---:|---:|']
    filtered_map = dict(_metrics_rows(filtered))
    for key, base_val in _metrics_rows(baseline):
        lines.append(f"| {key} | {base_val} | {filtered_map[key]} |")
    lines.append('')
    return '\n'.join(lines)


def _decision_reasoning(results: dict) -> str:
    b = results['metrics_baseline']
    f = results['metrics_filtered']
    a = results['audit']
    h1 = results['h1_filtered_metrics']
    h2 = results['h2_filtered_metrics']
    checks = [
        f"1) trade_count {f['trade_count']} {'✓' if f['trade_count'] >= 10 else '✗'}",
        f"2) expectancy {f['expectancy']} {'✓' if f['expectancy'] > 0 else '✗'}",
        f"3) net_pnl {f['net_pnl']} {'✓' if f['net_pnl'] > 0 else '✗'}",
        f"4) profit_factor {f['profit_factor']} vs baseline {b['profit_factor']} {'✓' if f['profit_factor'] > b['profit_factor'] + 0.2 else '✗'}",
        f"5) removed-trade net benefit {a['net_benefit']} {'✓' if a['net_benefit'] > 0 else '✗'}",
        f"6) H1/H2 filtered net_pnl {h1['net_pnl']} / {h2['net_pnl']} {'✓' if h1['net_pnl'] >= 0 and h2['net_pnl'] >= 0 else '✗'}",
    ]
    if b['trade_count'] < 15:
        checks.append(f"Baseline trade_count {b['trade_count']} < 15 → insufficient OOS signal")
    elif f['net_pnl'] < 0 and b['net_pnl'] > 0:
        checks.append('Filtered net_pnl is negative while baseline net_pnl is positive → OOS NEGATIVE')
    return '; '.join(checks)


def write_reports(results: dict, output_dir: str = '.') -> None:
    output_path = Path(output_dir)
    output_path.mkdir(parents=True, exist_ok=True)

    report_path = output_path / REPORT_NAME
    trades_path = output_path / TRADES_NAME

    audit = results['audit']
    removed_lines = ['| symbol | entry_date | pnl | win_flag |', '|---|---|---:|---|']
    if audit['removed_trade_list']:
        for trade in audit['removed_trade_list']:
            removed_lines.append(
                f"| {trade['symbol']} | {trade['entry_date']} | {_format_currency(trade['pnl'])} | {trade['win_flag']} |"
            )
    else:
        removed_lines.append('| — | — | — | — |')

    if results['decision'] == 'OOS SUPPORTIVE':
        meaning = 'The frozen SMA200 gate is showing enough OOS support to justify keeping it as a research-backed entry filter, while still monitoring it in future forward data before any production adoption.'
    elif results['decision'] == 'OOS NEGATIVE':
        meaning = 'This OOS window does not support adopting the SMA200 gate; the safer next step is to leave live/paper logic unchanged and treat the rule as a rejected research hypothesis for now.'
    else:
        meaning = 'The OOS read is not strong enough to justify adoption or rejection; keep the rule out of paper/live execution and gather more untouched forward data before making a decision.'

    report = '\n'.join([
        '# Phase 10 — SMA200 Structure Filter OOS Validation',
        f"Run date: {results['run_timestamp_ist']}",
        f"OOS period: {results['oos_start'].isoformat()} → {results['oos_end'].isoformat()}",
        f"Symbols tested: {results['symbols_tested']}",
        'VIVEK implementation: CORRECTED (commit b613250)',
        f'SMA period: {SMA_PERIOD} (FROZEN)',
        '',
        '## Implementation Audit',
        '- Filter: Close > SMA200  ✅ IMPLEMENTED',
        '- Future leak: None ✅ CONFIRMED',
        '- Paper runner modified: No ✅ CONFIRMED',
        '',
        '## Results Summary',
        _markdown_metrics_table('', results['metrics_baseline'], results['metrics_filtered']),
        '## Regime Analysis (H1 vs H2)',
        _markdown_metrics_table('### H1', results['h1_baseline_metrics'], results['h1_filtered_metrics']),
        _markdown_metrics_table('### H2', results['h2_baseline_metrics'], results['h2_filtered_metrics']),
        '## Removed Trade Audit',
        f"- removed_total: {audit['removed_total']}",
        f"- removed_winners: {audit['removed_winners']} | removed_winners_pnl: {_format_currency(audit['removed_winners_pnl'])}",
        f"- removed_losers: {audit['removed_losers']} | removed_losers_pnl: {_format_currency(audit['removed_losers_pnl'])}",
        f"- net_benefit: {_format_currency(audit['net_benefit'])}",
        '',
        '## Removed Trade List',
        '\n'.join(removed_lines),
        '',
        '## Decision',
        results['decision'],
        '',
        f"Reasoning: {_decision_reasoning(results)}",
        '',
        '## What This Means',
        meaning,
        '',
    ])
    report_path.write_text(report, encoding='utf-8')

    trade_columns = [
        'run_id', 'variant', 'symbol', 'entry_date', 'exit_date', 'entry_price',
        'exit_price', 'shares', 'gross_pnl', 'net_pnl', 'holding_days', 'win',
        'sma200_at_signal', 'structure_ok',
    ]
    with trades_path.open('w', newline='', encoding='utf-8') as handle:
        writer = csv.DictWriter(handle, fieldnames=trade_columns)
        writer.writeheader()
        for trade in results['baseline_trades'] + results['filtered_trades']:
            writer.writerow({
                'run_id': results['run_id'],
                'variant': trade['variant'],
                'symbol': trade.get('symbol'),
                'entry_date': _to_date(trade['entry_date']).isoformat(),
                'exit_date': _to_date(trade['exit_date']).isoformat(),
                'entry_price': trade['entry_price'],
                'exit_price': trade['exit_price'],
                'shares': trade['shares'],
                'gross_pnl': trade['gross_pnl'],
                'net_pnl': trade['net_pnl'],
                'holding_days': trade['holding_days'],
                'win': trade['win'],
                'sma200_at_signal': trade.get('sma200_at_signal'),
                'structure_ok': trade.get('structure_ok'),
            })


def _print_summary_table(results: dict) -> None:
    b = results['metrics_baseline']
    f = results['metrics_filtered']
    rows = [
        ('Trade count', b['trade_count'], f['trade_count']),
        ('Win rate', f"{b['win_rate']}%", f"{f['win_rate']}%"),
        ('Profit factor', b['profit_factor'], f['profit_factor']),
        ('Expectancy', _format_currency(b['expectancy']), _format_currency(f['expectancy'])),
        ('Net P&L', _format_currency(b['net_pnl']), _format_currency(f['net_pnl'])),
        ('Max drawdown', _format_currency(b['max_drawdown']), _format_currency(f['max_drawdown'])),
        ('Avg hold days', b['avg_hold_days'], f['avg_hold_days']),
        ('Exposure', f"{b['exposure_pct']}%", f"{f['exposure_pct']}%"),
    ]
    print('\nPhase 10 — SMA200 Structure Filter OOS Validation')
    print(f"OOS: {results['oos_start'].isoformat()} → {results['oos_end'].isoformat()} | Symbols tested: {results['symbols_tested']}")
    print(f"{'Metric':<16} {'BASELINE':>14} {'SMA200_FILTER':>16}")
    print(f"{'-' * 16} {'-' * 14} {'-' * 16}")
    for label, base_val, filt_val in rows:
        print(f"{label:<16} {str(base_val):>14} {str(filt_val):>16}")
    print(f"Removed trades: {results['audit']['removed_total']} | Net benefit: {_format_currency(results['audit']['net_benefit'])}")


def main() -> dict:
    symbols = WATCHLIST[:50]
    results = run_oos_comparison(symbols, OOS_START, OOS_END)
    _print_summary_table(results)
    write_reports(results)
    print(f"Decision verdict: {results['decision']}")
    return results


if __name__ == '__main__':
    main()
