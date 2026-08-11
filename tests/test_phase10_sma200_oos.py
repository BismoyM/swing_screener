from datetime import date
from unittest.mock import patch

import pandas as pd

import phase10_sma200_oos as phase10


def _price_frame(closes, opens=None, signals=None, start='2025-01-01', sma=None, structure=None):
    opens = opens or closes
    signals = signals or ['HOLD'] * len(closes)
    dates = pd.date_range(start=start, periods=len(closes), freq='D')
    df = pd.DataFrame(
        {
            'Open': opens,
            'High': [c + 1 for c in closes],
            'Low': [c - 1 for c in closes],
            'Close': closes,
            'Volume': [1000] * len(closes),
            'VEQ_Signal': signals,
        },
        index=dates,
    )
    if sma is not None:
        df['SMA200'] = sma
    if structure is not None:
        df['Structure_OK'] = structure
    return df


def test_sma200_uses_rolling_200_and_first_valid_index_199():
    df = pd.DataFrame({'Close': list(range(1, 211))})
    result = phase10._add_structure_filter(df)

    assert pd.isna(result['SMA200'].iloc[198])
    assert result['SMA200'].iloc[199] == sum(range(1, 201)) / 200


def test_close_above_sma200_returns_true():
    df = pd.DataFrame({'Close': [100] * 199 + [201]})
    result = phase10._add_structure_filter(df)

    assert bool(result['Structure_OK'].iloc[199]) is True


def test_close_equal_sma200_returns_false():
    df = pd.DataFrame({'Close': [100] * 200})
    result = phase10._add_structure_filter(df)

    assert bool(result['Structure_OK'].iloc[199]) is False


def test_close_below_sma200_returns_false():
    df = pd.DataFrame({'Close': [100] * 199 + [99]})
    result = phase10._add_structure_filter(df)

    assert bool(result['Structure_OK'].iloc[199]) is False


def test_simulate_trades_oos_without_structure_filter_includes_buy_trade():
    df = _price_frame(
        closes=[100, 101, 102, 103],
        opens=[100, 105, 106, 107],
        signals=['BUY', 'HOLD', 'CLOSE', 'HOLD'],
        sma=[90, 90, 90, 90],
    )

    trades = phase10._simulate_trades_oos(df, 'VEQ_Signal', date(2025, 1, 1), date(2025, 1, 4))

    assert len(trades) == 1
    assert trades[0]['entry_date'] == date(2025, 1, 2)


def test_simulate_trades_oos_structure_filter_skips_buy_when_close_below_sma200():
    df = _price_frame(
        closes=[89, 101, 102, 103],
        opens=[100, 105, 106, 107],
        signals=['BUY', 'HOLD', 'CLOSE', 'HOLD'],
        sma=[90, 90, 90, 90],
        structure=[False, True, True, True],
    )

    trades = phase10._simulate_trades_oos(
        df,
        'VEQ_Signal',
        date(2025, 1, 1),
        date(2025, 1, 4),
        structure_col='Structure_OK',
    )

    assert trades == []


def test_simulate_trades_oos_structure_filter_allows_buy_when_close_above_sma200():
    df = _price_frame(
        closes=[91, 101, 102, 103],
        opens=[100, 105, 106, 107],
        signals=['BUY', 'HOLD', 'CLOSE', 'HOLD'],
        sma=[90, 90, 90, 90],
        structure=[True, True, True, True],
    )

    trades = phase10._simulate_trades_oos(
        df,
        'VEQ_Signal',
        date(2025, 1, 1),
        date(2025, 1, 4),
        structure_col='Structure_OK',
    )

    assert len(trades) == 1
    assert trades[0]['structure_ok'] is True


def test_entry_is_taken_at_next_bar_open_not_same_bar():
    df = _price_frame(
        closes=[100, 101, 102, 103],
        opens=[100, 110, 106, 107],
        signals=['BUY', 'HOLD', 'CLOSE', 'HOLD'],
        sma=[90, 90, 90, 90],
    )

    trades = phase10._simulate_trades_oos(df, 'VEQ_Signal', date(2025, 1, 1), date(2025, 1, 4))

    assert trades[0]['entry_price'] == round(110 * (1 + phase10.SLIPPAGE_PCT), 2)


def test_sma200_has_no_future_data_leak():
    closes = list(range(1, 201)) + [10000]
    df = pd.DataFrame({'Close': closes})
    result = phase10._add_structure_filter(df)

    assert result['SMA200'].iloc[199] == sum(range(1, 201)) / 200
    assert result['SMA200'].iloc[200] == sum(range(2, 201)) / 200 + 10000 / 200


def test_removed_trade_audit_identifies_removed_winners_and_losers():
    baseline = [
        {'symbol': 'AAA', 'entry_date': date(2025, 1, 2), 'net_pnl': 500.0},
        {'symbol': 'BBB', 'entry_date': date(2025, 1, 3), 'net_pnl': -700.0},
        {'symbol': 'CCC', 'entry_date': date(2025, 1, 4), 'net_pnl': 200.0},
    ]
    filtered = [
        {'symbol': 'CCC', 'entry_date': date(2025, 1, 4), 'net_pnl': 200.0},
    ]

    audit = phase10.removed_trade_audit(baseline, filtered)

    assert audit['removed_total'] == 2
    assert audit['removed_winners'] == 1
    assert audit['removed_losers'] == 1
    assert audit['removed_winners_pnl'] == 500.0
    assert audit['removed_losers_pnl'] == 700.0
    assert audit['net_benefit'] == 200.0


def test_regime_split_divides_trades_at_midpoint():
    trades = [
        {'entry_date': date(2025, 1, 6)},
        {'entry_date': date(2025, 1, 7)},
    ]

    h1, h2 = phase10.regime_split(trades, date(2025, 1, 1), date(2025, 1, 11))

    assert len(h1) == 1
    assert len(h2) == 1
    assert h1[0]['entry_date'] == date(2025, 1, 6)
    assert h2[0]['entry_date'] == date(2025, 1, 7)


def test_apply_decision_rule_returns_inconclusive_when_filtered_trade_count_below_10():
    baseline = {'trade_count': 20, 'net_pnl': 1000.0, 'profit_factor': 1.0}
    filtered = {'trade_count': 9, 'expectancy': 50.0, 'net_pnl': 900.0, 'profit_factor': 1.5}
    audit = {'net_benefit': 100.0}
    h = {'net_pnl': 100.0}

    decision = phase10.apply_decision_rule(baseline, filtered, audit, h, h, h, h)

    assert decision == 'OOS INCONCLUSIVE'


def test_run_oos_comparison_uses_mocked_get_candles_and_collects_trades():
    dates = pd.date_range('2024-01-01', periods=240, freq='D')
    closes = list(range(100, 340))
    candles = pd.DataFrame(
        {
            'date': dates,
            'Open': [100.0] * 240,
            'High': [101.0] * 240,
            'Low': [99.0] * 240,
            'Close': closes,
            'Volume': [1000.0] * 240,
        }
    )
    veq = pd.DataFrame(
        {
            'Open': [100.0] * 240,
            'High': [101.0] * 240,
            'Low': [99.0] * 240,
            'Close': closes,
            'Volume': [1000.0] * 240,
            'VEQ_Signal': ['HOLD'] * 240,
        },
        index=dates,
    )
    veq.loc[dates[220], 'VEQ_Signal'] = 'BUY'
    veq.loc[dates[225], 'VEQ_Signal'] = 'CLOSE'

    with patch('phase10_sma200_oos.get_candles', return_value=candles), patch(
        'phase10_sma200_oos.generate_vivek_signals', return_value=veq
    ), patch('phase10_sma200_oos.is_market_open', return_value=False):
        results = phase10.run_oos_comparison(['INFY'], date(2024, 8, 1), date(2024, 8, 31))

    assert results['symbols_tested'] == 1
    assert len(results['baseline_trades']) == 1
    assert len(results['filtered_trades']) == 1
    assert results['baseline_trades'][0]['symbol'] == 'INFY'
