#!/usr/bin/env python3
"""
stock_check.py — Quick narrative analysis for a single stock

Usage:
    python3 stock_check.py KAYNES
    python3 stock_check.py AZAD
    python3 stock_check.py HFCL --verbose   # (verbose reserved for future)
"""

import sys
import yfinance as yf
from opportunity_finder import score_single


def check_stock(symbol: str) -> None:
    sym = symbol.upper()

    print(f"\n  Fetching data for {sym}...", end=' ', flush=True)

    # Nifty for relative-strength calculation
    try:
        nifty_df  = yf.Ticker('^NSEI').history(period='80d')
        nifty_ret = (
            float(nifty_df['Close'].iloc[-1] / nifty_df['Close'].iloc[-21] - 1) * 100
            if len(nifty_df) >= 21 else 0.0
        )
    except Exception:
        nifty_ret = 0.0

    # Stock data
    try:
        df = yf.Ticker(f'{sym}.NS').history(period='80d')
    except Exception as e:
        print(f"failed\n  Could not fetch data for {sym}: {e}")
        return

    if df is None or len(df) < 50:
        print(f"failed\n  Insufficient data for {sym} (fewer than 50 bars).")
        return

    print("done")

    result = score_single(df, nifty_ret)
    if result is None:
        print(f"  Scoring failed for {sym}.")
        return

    score, ind, levels, setup_type = result

    # Market regime
    try:
        from decision_engine import get_market_decision
        regime = get_market_decision().get('regime', 'UNKNOWN')
    except Exception:
        regime = 'UNKNOWN'

    price           = ind['price']
    ema21           = ind['ema21']
    rsi             = ind['rsi']
    adx             = ind['adx']
    vol_ratio       = ind['vol_ratio']
    pct_above_ema21 = (price / ema21 - 1) * 100

    verdict, icon  = _verdict(score, ind, pct_above_ema21)
    risk           = _risk_level(ind, pct_above_ema21, score)
    positives      = _positives(ind, regime)
    cautions       = _cautions(ind, pct_above_ema21)
    action_lines   = _action(sym, verdict, pct_above_ema21, ema21)
    verdict_text   = _verdict_text(sym, verdict, ind, pct_above_ema21, ema21)

    W = 62
    print(f"\n{'═' * W}")
    print(f"  {sym} — {verdict} {icon}")
    print(f"{'═' * W}")
    print()
    print("  Verdict")
    print(f"  {verdict_text}")
    print()

    if positives:
        print("  Why?")
        for p in positives:
            print(f"  ✓ {p}")
        print()

    if cautions:
        print("  Caution")
        for c in cautions:
            print(f"  • {c}")
        print()

    print("  Action")
    for line in action_lines:
        print(f"  {line}")
    print()

    print(f"  {'─' * 40}")
    print(f"  Score: {score}/100  |  Setup: {setup_type}  |  Risk: {risk}")
    print(f"{'═' * W}\n")


# ─────────────────────────────────────────────────────────────
# NARRATIVE HELPERS
# ─────────────────────────────────────────────────────────────

def _verdict(score, ind, pct_above_ema21):
    if ind['price'] < ind['ema21']:
        return 'NO-GO', '🔴'
    if score >= 60 and pct_above_ema21 <= 5 and ind['rsi'] <= 65:
        return 'ENTRY READY', '🟢'
    if score >= 45:
        return 'CAUTION', '🟡'
    return 'WAIT', '🟠'


def _verdict_text(sym, verdict, ind, pct_above_ema21, ema21):
    if verdict == 'ENTRY READY':
        return (
            f"Setup is active — {sym} is within its entry zone with supporting "
            f"indicators. Run pretrade_check.py before placing the order."
        )
    if verdict == 'NO-GO':
        return (
            f"{sym} is trading below EMA21 (₹{ema21:,.0f}). "
            f"Trend structure is not in place for a new entry."
        )
    if verdict == 'CAUTION' and pct_above_ema21 > 5:
        return (
            f"{sym} remains technically strong, but price has moved beyond "
            f"the preferred entry zone. Entering here increases chase risk."
        )
    if verdict == 'CAUTION':
        return (
            f"{sym} shows strength but one or more indicators are below the "
            f"threshold for a high-conviction entry."
        )
    return f"{sym} does not meet the minimum criteria for a quality setup today."


def _positives(ind, regime):
    factors = []
    vol_ratio = ind['vol_ratio']
    rsi       = ind['rsi']
    adx       = ind['adx']
    rs_pos    = ind['rs_pos']
    ret_1m    = ind['ret_1m']

    if vol_ratio >= 1.5:
        factors.append(f"Volume: {vol_ratio:.1f}× average (strong institutional participation)")
    elif vol_ratio >= 1.2:
        factors.append(f"Volume: {vol_ratio:.1f}× average (adequate)")

    if 50 <= rsi <= 65:
        factors.append(f"RSI: {rsi:.0f} (healthy momentum zone)")
    elif 45 <= rsi < 50:
        factors.append(f"RSI: {rsi:.0f} (recovering — early momentum)")

    if adx >= 25:
        factors.append(f"ADX: {adx:.0f} (confirmed trend)")

    if rs_pos:
        factors.append(f"Outperforming Nifty by {abs(ret_1m):.1f}% this month")

    if regime in ('BULL',):
        factors.append(f"Market regime: {regime}")

    return factors


def _cautions(ind, pct_above_ema21):
    factors = []
    rsi   = ind['rsi']
    adx   = ind['adx']
    vol   = ind['vol_ratio']

    if pct_above_ema21 > 5:
        factors.append(
            f"Price is ~{pct_above_ema21:.1f}% above EMA21 — the preferred entry zone "
            f"has already passed. A fresh setup would require either a pullback toward "
            f"EMA21 or a new consolidation."
        )

    if 20 <= adx < 25:
        factors.append(
            f"ADX {adx:.0f} indicates a strengthening trend, but it hasn't reached "
            f"your preferred trend-strength threshold yet."
        )
    elif adx < 20:
        factors.append(f"ADX {adx:.0f} — no clear trend direction. Setup is speculative.")

    if rsi > 65:
        factors.append(
            f"RSI {rsi:.0f} is elevated — momentum is strong but pullback risk "
            f"increases above 65."
        )

    if vol < 1.2:
        factors.append(
            f"Volume at {vol:.1f}× average — below the 1.5× threshold for full conviction."
        )

    if not ind['rs_pos']:
        factors.append("Underperforming Nifty this month — sector headwinds may limit upside.")

    return factors


def _action(sym, verdict, pct_above_ema21, ema21):
    if verdict == 'ENTRY READY':
        return [
            "Price is within the entry zone.",
            f"Run: python3 pretrade_check.py {sym}",
        ]
    if verdict == 'NO-GO':
        return [
            "Do not enter.",
            f"Monitor {sym} for a close back above EMA21 (₹{ema21:,.0f}) before reassessing.",
        ]
    if verdict == 'CAUTION' and pct_above_ema21 > 5:
        return [
            "Do not chase the breakout.",
            f"Keep {sym} on your watchlist and wait for either:",
            f"  • a pullback toward the EMA21 area (₹{ema21:,.0f}), or",
             "  • a fresh consolidation before the next breakout.",
        ]
    return [
        "Not in a high-conviction setup today.",
        f"Add {sym} to your watchlist and reassess when indicators align.",
    ]


def _risk_level(ind, pct_above_ema21, score):
    if ind['price'] < ind['ema21'] or score < 40:
        return 'High'
    issues = sum([
        pct_above_ema21 > 8,
        ind['adx'] < 20,
        ind['rsi'] > 68,
        ind['vol_ratio'] < 1.2,
        not ind['rs_pos'],
    ])
    if issues >= 2:
        return 'High'
    if issues == 1 or pct_above_ema21 > 5:
        return 'Medium'
    return 'Low'


# ─────────────────────────────────────────────────────────────
# ENTRY POINT
# ─────────────────────────────────────────────────────────────

if __name__ == '__main__':
    if len(sys.argv) < 2:
        print("Usage: python3 stock_check.py <SYMBOL>")
        sys.exit(1)
    check_stock(sys.argv[1])
