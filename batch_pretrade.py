#!/usr/bin/env python3
"""
batch_pretrade.py — Run pretrade checks on multiple stocks in parallel.

Usage:
    python3 batch_pretrade.py AAPL BPCL TATAMOTORS ...
    python3 batch_pretrade.py --file symbols.txt

Output: GO / CAUTION / NO-GO table sorted by verdict then volume ratio.
"""

import sys
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed

import yfinance as yf

from pretrade_check import (
    _fetch_stock_data,
    _fetch_nifty_regime,
    _check_earnings,
    _sector_of,
    PASS_ICON, WARN_ICON, FAIL_ICON,
    BASE_RISK, MAX_POS,
)
from journal import get_open_trades
from drawdown import get_drawdown_stats


SYMBOLS = [
    'DATAMATICS', 'IKS', 'RATEGAIN', 'PGEL', 'IDBI', 'CHOICEIN', 'NIVABUPA',
    'SUNPHARMA', 'ALKEM', 'IPCALAB', 'GRANULES', 'ASTERDM', 'AARTIDRUGS',
    'AKUMS', 'BLUEJET', 'APOLLOHOSP', 'EIHOTEL', 'SAPPHIRE', 'ETHOSLTD',
    'CENTURYPLY', 'IFBIND', 'SFL', 'INDIGOPNTS', 'KROSS', 'GREAVESCOT',
    'IONEXCHANG', 'ABREL', 'KAJARIACER', 'INDIACEM', 'CHENNPETRO', 'UTLSOLAR',
    'LENSKART', 'GODREJIND', 'SHAREINDIA', 'CCL', 'BOSCHLTD', 'SOUTHBANK',
    'STARHEALTH', 'AUROPHARMA', 'POLYMED', 'MAXHEALTH', 'GODREJCP', 'GILLETTE',
    'BHARATFORG', 'HYUNDAI', 'MINDACORP', 'EPL', 'AARTIIND', 'SANOFI', 'GNFC',
    'DBREALTY', 'SHREECEM', 'TVSSCS', 'ICICIBANK', 'KTKBANK', 'BIOCON', 'AREEM',
    'DEEPAKNTR', 'DALBHARAT', 'TATAELXSI', 'ICICIPRULI', 'GLAND', 'JUBLFOOD',
    'SYMPHONY', 'BATAINDIA', 'BAJAJELEC', 'MARUTI', 'SUPREMEIND', 'BAYERCROP',
    'UPL', 'GSFC', 'JSWSTEEL', 'NETWEB', 'WOCKPHARMA', 'GRINDWELL', 'POWERMECH',
    'SHRIRAMFIN', 'SCHAEFFLER', 'ZEEL', 'RAINBOW', 'SIEMENS', '360ONE', 'TSFINV',
    'CDSL', 'CONCORDBIO', 'PICCADIL', 'ENDURANCE', 'HAL', 'COROMANDEL',
    'BALAMINES', 'HINDPETRO', 'BPCL', 'AEGISLOG', 'INDHOTEL', 'JUSTDIAL',
]


def _check_one(symbol, regime, open_trades, drawdown):
    """Run all checks for one symbol. Returns summary dict."""
    symbol = symbol.upper()
    stock = _fetch_stock_data(symbol)

    fails = 0
    warns = 0
    notes = []

    # Check 1: Market regime
    if regime == 'BULL':
        pass
    elif regime in ('SIDEWAYS', 'UNKNOWN'):
        warns += 1
        notes.append('SIDEWAYS regime')
    else:  # BEAR
        fails += 1
        notes.append('BEAR regime')

    # Check 2: Position count
    open_count = len(open_trades)
    if open_count >= MAX_POS:
        fails += 1
        notes.append(f'Positions full {open_count}/{MAX_POS}')
    elif open_count == MAX_POS - 1:
        warns += 1
        notes.append(f'Last slot ({open_count}/{MAX_POS})')

    # Check 3: Duplicate
    same = [t for t in open_trades if t['symbol'] == symbol]
    if same:
        fails += 1
        notes.append('Already holding')
    else:
        sym_sector = _sector_of(symbol)
        if sym_sector != 'Unknown':
            open_sectors = [_sector_of(t['symbol']) for t in open_trades]
            if open_sectors.count(sym_sector) >= 2:
                warns += 1
                notes.append(f'Sector concentration ({sym_sector})')

    # Check 4: Earnings (skip fetch — all N/A per entry report; treat as warn)
    warns += 1
    notes.append('Earnings: verify manually')

    price = rsi = adx = vol_ratio = None

    if stock is None:
        warns += 4
        notes.append('No price data')
    elif stock.get('limited_data'):
        # Price available via fast_info but history too short for indicators
        price = stock['price']
        warns += 3
        notes.append('Limited history — RSI/ADX/Vol unavailable')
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
                warns += 1
                notes.append(f'Extended {gap_pct:.1f}% above EMA21')
        else:
            fails += 1
            notes.append('Below EMA21')

        # Check 6: RSI
        if 45 <= rsi <= 72:
            pass
        elif rsi > 72:
            if rsi > 80:
                fails += 1
            else:
                warns += 1
            notes.append(f'RSI {rsi:.0f} overbought')
        else:
            fails += 1
            notes.append(f'RSI {rsi:.0f} below zone')

        # Check 7: ADX
        if adx >= 25:
            pass
        elif adx >= 20:
            warns += 1
            notes.append(f'ADX {adx:.0f} forming')
        else:
            fails += 1
            notes.append(f'ADX {adx:.0f} choppy')

        # Check 8: Volume — the decisive gate
        if vol_ratio >= 1.5:
            pass
        elif vol_ratio >= 1.0:
            warns += 1
            notes.append(f'Vol {vol_ratio:.1f}x moderate')
        else:
            fails += 1
            notes.append(f'Vol {vol_ratio:.1f}x weak')

    # Check 9: Risk sizing (no entry/stop provided → pass with implied sizing)
    drawdown_multiplier = drawdown['size_multiplier']
    effective_risk = int(BASE_RISK * drawdown_multiplier)

    # Check 10: Portfolio drawdown
    alert = drawdown['alert_level']
    if alert == 'STOP_TRADING':
        fails += 1
        notes.append('Portfolio DD — STOP TRADING')
    elif alert in ('DANGER', 'CAUTION'):
        warns += 1
        notes.append(f'Portfolio DD ({alert})')

    if fails == 0 and warns <= 1:
        verdict = 'GO'
    elif fails == 0:
        verdict = 'CAUTION'
    else:
        verdict = 'NO-GO'

    return {
        'symbol':    symbol,
        'verdict':   verdict,
        'fails':     fails,
        'warns':     warns,
        'price':     price,
        'rsi':       rsi,
        'adx':       adx,
        'vol_ratio': vol_ratio,
        'notes':     notes,
    }


def run_batch(symbols):
    print(f"\nBATCH PRETRADE CHECK — {len(symbols)} stocks")
    print("Fetching shared data...", end=' ', flush=True)

    regime      = _fetch_nifty_regime()
    open_trades = get_open_trades()
    drawdown    = get_drawdown_stats()
    print(f"done  [regime={regime}, open={len(open_trades)}, DD={drawdown['alert_level']}]")

    print(f"Fetching stock data in parallel (max 30 threads)...", flush=True)

    results = []
    failed_fetch = []

    with ThreadPoolExecutor(max_workers=30) as ex:
        future_map = {ex.submit(_check_one, sym, regime, open_trades, drawdown): sym
                      for sym in symbols}
        done = 0
        for fut in as_completed(future_map):
            done += 1
            sym = future_map[fut]
            try:
                r = fut.result()
                results.append(r)
            except Exception as e:
                failed_fetch.append(sym)
                results.append({
                    'symbol': sym, 'verdict': 'NO-GO', 'fails': 1, 'warns': 0,
                    'price': None, 'rsi': None, 'adx': None, 'vol_ratio': None,
                    'notes': [f'Error: {e}'],
                })
            if done % 10 == 0 or done == len(symbols):
                print(f"  {done}/{len(symbols)} done", flush=True)

    # Sort: GO first, then CAUTION, then NO-GO; within each by vol_ratio desc
    order = {'GO': 0, 'CAUTION': 1, 'NO-GO': 2}
    results.sort(key=lambda r: (
        order.get(r['verdict'], 3),
        -(r['vol_ratio'] or 0),
    ))

    go_list      = [r for r in results if r['verdict'] == 'GO']
    caution_list = [r for r in results if r['verdict'] == 'CAUTION']
    nogo_list    = [r for r in results if r['verdict'] == 'NO-GO']

    W = 100
    print(f"\n{'═'*W}")
    print(f"  BATCH PRETRADE RESULTS  |  {len(go_list)} GO  |  {len(caution_list)} CAUTION  |  {len(nogo_list)} NO-GO")
    print(f"  Regime: {regime}  |  Open positions: {len(open_trades)}/{MAX_POS}")
    print(f"{'═'*W}")
    print(f"  {'Symbol':<14} {'Verdict':<10} {'Price':>9} {'RSI':>5} {'ADX':>5} {'Vol':>6}  Notes")
    print(f"  {'─'*14} {'─'*10} {'─'*9} {'─'*5} {'─'*5} {'─'*6}  {'─'*40}")

    for r in results:
        v_icon = {'GO': '✅', 'CAUTION': '⚠️ ', 'NO-GO': '❌'}.get(r['verdict'], '?')
        price_s = f"₹{r['price']:,.0f}" if r['price'] else '—'
        rsi_s   = f"{r['rsi']:.0f}"     if r['rsi']   else '—'
        adx_s   = f"{r['adx']:.0f}"     if r['adx']   else '—'
        vol_s   = f"{r['vol_ratio']:.1f}x" if r['vol_ratio'] else '—'
        key_note = r['notes'][0] if r['notes'] else ''
        if len(r['notes']) > 1:
            # Surface the most critical note (volume if present)
            vol_note = next((n for n in r['notes'] if 'Vol' in n), None)
            key_note = vol_note or r['notes'][0]

        print(f"  {r['symbol']:<14} {v_icon} {r['verdict']:<8} {price_s:>9} {rsi_s:>5} "
              f"{adx_s:>5} {vol_s:>6}  {key_note}")

    print(f"{'═'*W}")

    if go_list:
        print(f"\n🎯 GO TRADES ({len(go_list)}) — ranked by volume:")
        for i, r in enumerate(go_list, 1):
            vol_s = f"{r['vol_ratio']:.1f}x" if r['vol_ratio'] else '—'
            price_s = f"₹{r['price']:,.0f}" if r['price'] else '—'
            print(f"  #{i}  {r['symbol']:<14}  {price_s:>9}  RSI {r['rsi']:.0f}  ADX {r['adx']:.0f}  Vol {vol_s}")
    else:
        print(f"\n⚠️  No GO trades — check CAUTION list or wait for volume.")

    if caution_list:
        print(f"\n⚠️  CAUTION ({len(caution_list)}) — can enter, reduce size:")
        for r in caution_list[:10]:
            vol_s = f"{r['vol_ratio']:.1f}x" if r['vol_ratio'] else '—'
            warn_notes = ', '.join(n for n in r['notes'] if 'manually' not in n)
            print(f"  {r['symbol']:<14}  Vol {vol_s}  [{warn_notes}]")
        if len(caution_list) > 10:
            print(f"  ... and {len(caution_list)-10} more")

    print()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Batch pretrade checks')
    parser.add_argument('symbols', nargs='*', help='Symbols to check (default: built-in 95-stock list)')
    parser.add_argument('--file', '-f', help='File with one symbol per line')
    args = parser.parse_args()

    syms = []
    if args.file:
        with open(args.file) as fh:
            syms = [line.strip().upper() for line in fh if line.strip()]
    elif args.symbols:
        syms = [s.upper() for s in args.symbols]
    else:
        syms = SYMBOLS

    run_batch(syms)
