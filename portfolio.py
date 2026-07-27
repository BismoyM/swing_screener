# ─────────────────────────────────────────────────────────────
# portfolio.py — Phase 3: Portfolio Intelligence
# Analyses holdings for sector allocation, momentum, concentration risk.
# ─────────────────────────────────────────────────────────────

import pandas as pd


def analyse_portfolio(price_data: dict, holdings: list,
                      nifty_df, sector_map: dict) -> dict:
    """
    Analyse current holdings against downloaded price data.

    Args:
        price_data : {symbol: DataFrame} from main.py's price_data
        holdings   : list of holding symbols (e.g. HOLDINGS from notify.py)
        nifty_df   : Nifty 50 OHLCV DataFrame (for RS comparison)
        sector_map : {sector_name: [symbols]} from config.py

    Returns dict with:
        holdings_detail   : list of per-holding dicts
        sector_allocation : [(sector, count, pct), ...] sorted by count
        concentration_risk: list of warning strings
        total_count       : number of holdings with live price data
    """
    if not holdings or not price_data:
        return {}

    sym_sector = {sym: sec for sec, syms in sector_map.items() for sym in syms}

    # Nifty 1-month return for RS comparison
    nifty_ret = 0.0
    if nifty_df is not None and len(nifty_df) >= 21:
        try:
            nifty_ret = (float(nifty_df['Close'].iloc[-1]) /
                         float(nifty_df['Close'].iloc[-21]) - 1) * 100
        except Exception:
            nifty_ret = 0.0

    holdings_detail = []
    sector_counts   = {}

    for sym in holdings:
        df = price_data.get(sym)
        sector = sym_sector.get(sym, 'Unknown')

        if df is None or len(df) < 14:
            holdings_detail.append({
                'symbol':     sym,
                'sector':     sector,
                'price':      None,
                'change_1d':  None,
                'change_1m':  None,
                'rs_vs_nifty': None,
                'momentum':   'UNKNOWN',
                'rsi':        None,
            })
            continue

        close = df['Close']
        price = float(close.iloc[-1])

        change_1d = (price / float(close.iloc[-2]) - 1) * 100 if len(df) >= 2 else 0.0
        change_1m = (price / float(close.iloc[-21]) - 1) * 100 if len(df) >= 21 else 0.0
        rs_vs_nifty = round(change_1m - nifty_ret, 1)

        # EMA21 for trend
        ema21 = float(close.ewm(span=21, adjust=False).mean().iloc[-1])

        # RSI(14)
        try:
            delta = close.diff()
            gain  = delta.clip(lower=0).rolling(14).mean()
            loss  = (-delta.clip(upper=0)).rolling(14).mean()
            loss_val = float(loss.iloc[-1])
            gain_val = float(gain.iloc[-1])
            rsi = float(100 - 100 / (1 + gain_val / loss_val)) if loss_val > 0 else 50.0
        except Exception:
            rsi = 50.0

        if price > ema21 and rsi > 50:
            momentum = 'BULLISH'
        elif price < ema21 and rsi < 45:
            momentum = 'BEARISH'
        else:
            momentum = 'NEUTRAL'

        sector_counts[sector] = sector_counts.get(sector, 0) + 1

        holdings_detail.append({
            'symbol':      sym,
            'sector':      sector,
            'price':       round(price, 2),
            'change_1d':   round(change_1d, 1),
            'change_1m':   round(change_1m, 1),
            'rs_vs_nifty': rs_vs_nifty,
            'momentum':    momentum,
            'ema21':       round(ema21, 2),
            'rsi':         round(rsi, 1),
        })

    total = sum(1 for h in holdings_detail if h.get('price') is not None)

    sector_allocation = sorted(
        [
            (sec, cnt, round(cnt / total * 100, 1) if total else 0)
            for sec, cnt in sector_counts.items()
        ],
        key=lambda x: x[1], reverse=True,
    )

    # Concentration risk warnings
    warnings = []
    if sector_counts and total > 0:
        max_sec, max_cnt = max(sector_counts.items(), key=lambda x: x[1])
        if max_cnt / total >= 0.4:
            warnings.append(
                f"SECTOR CONCENTRATION: {max_cnt}/{total} holdings in '{max_sec}' (≥40%) "
                f"— diversify into other sectors"
            )

    if total >= 8:
        warnings.append(
            f"TOO MANY POSITIONS: {total} holdings — optimal swing portfolio is ≤6 "
            f"for better focus and risk management"
        )

    bearish = [h for h in holdings_detail if h.get('momentum') == 'BEARISH']
    if len(bearish) >= 3:
        names = ', '.join(h['symbol'] for h in bearish)
        warnings.append(
            f"MOMENTUM ALERT: {len(bearish)} holdings below EMA21 with weak RSI "
            f"({names}) — review stop-losses"
        )

    return {
        'holdings_detail':    holdings_detail,
        'sector_allocation':  sector_allocation,
        'concentration_risk': warnings,
        'total_count':        total,
    }
