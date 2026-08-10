#!/usr/bin/env python3
"""
decision_engine.py — Converts platform signals into actionable decisions.

Provides:
    get_market_decision()     — Regime, VIX, how much capital to deploy today + WHY
    get_capital_allocation()  — Unified max capital / max trades / max risk panel
    get_portfolio_health()    — Diversification, cash%, open risk%, portfolio heat
    build_ai_summary()        — 4-6 sentence executive summary
    print_market_panel()      — Formatted output for Section 1
    print_capital_panel()     — Formatted output for Section 4
    print_portfolio_panel()   — Formatted output for Section 7
    print_ai_summary()        — Formatted output for Section 8
"""

import yfinance as yf
import pandas as pd

try:
    from config import CAPITAL, MAX_POSITIONS as MAX_POS, RISK_PER_TRADE_PCT
    BASE_RISK = int(CAPITAL * RISK_PER_TRADE_PCT / 100)
except ImportError:
    CAPITAL   = 300_000
    MAX_POS   = 5
    BASE_RISK = 3_000

SECTOR_MAP_LITE = {
    "PARAS":      "Defence",
    "AZAD":       "Manufacturing",
    "BSE":        "Financials",
    "HFCL":       "Telecom",
    "RADICO":     "FMCG",
    "RELIANCE":   "Energy",
    "ANANTRAJ":   "Realty",
    "COALINDIA":  "Energy",
}


# ─────────────────────────────────────────────────────────────
# INTERNAL HELPERS
# ─────────────────────────────────────────────────────────────

def _nifty_regime_inline():
    """
    Fetch Nifty and compute regime score independently.
    Uses market_data.get_candles() → Angel One first, yfinance fallback.
    Returns (regime, score, signals_list, nifty_price, ema200, ema21).
    """
    try:
        from market_data import get_candles
        df = get_candles('^NSEI', interval='1d', days=320)
        if df is None or df.empty or len(df) < 200:
            # fallback: yfinance direct
            df = yf.Ticker('^NSEI').history(period='300d')
        if df is None or df.empty or len(df) < 200:
            return 'UNKNOWN', 0, [], None, None, None
        close = df['Close']
    except Exception:
        return 'UNKNOWN', 0, [], None, None, None

    price  = float(close.iloc[-1])
    ema200 = float(close.ewm(span=200, adjust=False).mean().iloc[-1])
    ema50  = float(close.ewm(span=50,  adjust=False).mean().iloc[-1])
    ema21  = float(close.ewm(span=21,  adjust=False).mean().iloc[-1])

    high52 = float(close.tail(252).max())
    low52  = float(close.tail(252).min())
    rng    = high52 - low52
    rng_pos = (price - low52) / rng if rng > 0 else 0.5

    delta = close.diff()
    gain  = delta.clip(lower=0).rolling(14).mean()
    loss  = (-delta.clip(upper=0)).rolling(14).mean()
    rsi   = float((100 - 100 / (1 + gain / loss)).iloc[-1])

    dist  = (price / ema200 - 1) * 100

    if dist > 5:
        s1 = 3; l1 = f"Nifty {dist:.1f}% above EMA200 — strongly above long-term trend"
    elif dist > 0:
        s1 = 1; l1 = f"Nifty {dist:.1f}% above EMA200 — above long-term trend"
    elif dist > -5:
        s1 = -2; l1 = f"Nifty {abs(dist):.1f}% below EMA200 — near long-term support"
    else:
        s1 = -3; l1 = f"Nifty {abs(dist):.1f}% below EMA200 — well below long-term trend"

    if price > ema21 and ema21 > ema50:
        s2 = 2; l2 = "Price > EMA21 > EMA50 — uptrend structure intact"
    elif price < ema21 and ema21 < ema50:
        s2 = -2; l2 = "Price < EMA21 < EMA50 — downtrend structure confirmed"
    else:
        s2 = 0; l2 = "Mixed EMA alignment — no clear directional trend"

    if rsi > 58:
        s3 = 1; l3 = f"Nifty RSI {rsi:.0f} — positive momentum"
    elif rsi < 42:
        s3 = -1; l3 = f"Nifty RSI {rsi:.0f} — weak momentum"
    else:
        s3 = 0; l3 = f"Nifty RSI {rsi:.0f} — neutral momentum"

    if rng_pos > 0.60:
        s4 = 1; l4 = f"Nifty at {rng_pos*100:.0f}% of 52W range — closer to yearly highs"
    elif rng_pos < 0.35:
        s4 = -1; l4 = f"Nifty at {rng_pos*100:.0f}% of 52W range — closer to yearly lows"
    else:
        s4 = 0; l4 = f"Nifty at {rng_pos*100:.0f}% of 52W range — mid range"

    score = s1 + s2 + s3 + s4

    if score >= 3:
        regime = 'BULL'
    elif score <= -1:
        regime = 'BEAR'
    else:
        regime = 'SIDEWAYS'

    return regime, score, [l1, l2, l3, l4], price, ema200, ema21


def _fetch_vix():
    """
    Fetch India VIX via market_data (Angel One → yfinance fallback).
    Returns (float, label) or (None, 'UNKNOWN').
    """
    try:
        from market_data import get_vix
        vix = get_vix()
        if vix is None:
            raise ValueError("unavailable")
    except Exception:
        try:
            df = yf.Ticker('^INDIAVIX').history(period='5d')
            if df.empty:
                return None, 'UNKNOWN'
            vix = float(df['Close'].iloc[-1])
        except Exception:
            return None, 'UNKNOWN'

    if vix < 13:
        label = 'LOW'
    elif vix < 17:
        label = 'MODERATE'
    elif vix < 22:
        label = 'ELEVATED'
    else:
        label = 'HIGH'
    return vix, label


# ─────────────────────────────────────────────────────────────
# PUBLIC API
# ─────────────────────────────────────────────────────────────

def get_market_decision(drawdown_stats=None):
    """
    Returns:
        regime          : 'BULL' | 'SIDEWAYS' | 'BEAR' | 'UNKNOWN'
        regime_score    : int
        regime_signals  : list of str explaining each scoring signal
        nifty_price     : float | None
        vix             : float | None
        vix_label       : 'LOW' | 'MODERATE' | 'ELEVATED' | 'HIGH' | 'UNKNOWN'
        capital_deploy_pct : int  (0 / 25 / 50 / 75 / 100)
        action          : 'DEPLOY' | 'CAUTIOUS' | 'AVOID'
        deploy_reasons  : list of str explaining the deployment recommendation
    """
    regime, score, signals, nifty_price, ema200, ema21 = _nifty_regime_inline()
    vix, vix_label = _fetch_vix()

    reasons = []

    # Base deployment from regime
    if regime == 'BULL':
        deploy_pct = 100
        action     = 'DEPLOY'
        reasons.append("Market in confirmed BULL regime — conditions favour swing entries")
    elif regime == 'BEAR':
        deploy_pct = 25
        action     = 'AVOID'
        reasons.append("Market in BEAR regime — avoid new swing entries, protect capital")
    elif regime == 'SIDEWAYS':
        deploy_pct = 50
        action     = 'CAUTIOUS'
        reasons.append("Market range-bound — only the highest-quality setups qualify")
    else:
        deploy_pct = 25
        action     = 'CAUTIOUS'
        reasons.append("Market regime unclear — treat as SIDEWAYS, be conservative")

    # VIX modifier
    if vix is not None:
        if vix > 22:
            deploy_pct = max(0, deploy_pct - 50)
            action     = 'AVOID'
            reasons.append(f"India VIX {vix:.1f} — extreme fear, gaps and slippage likely, stay out")
        elif vix > 17:
            deploy_pct = max(0, deploy_pct - 25)
            if action == 'DEPLOY':
                action = 'CAUTIOUS'
            reasons.append(f"India VIX {vix:.1f} elevated — size down to account for volatility")

    # Drawdown modifiers (personal risk)
    if drawdown_stats:
        alert = drawdown_stats.get('alert_level', 'NORMAL')
        if alert == 'STOP_TRADING':
            deploy_pct = 0
            action     = 'AVOID'
            reasons.append("Personal drawdown > 10% — no new trades until capital recovers")
        elif alert == 'DANGER':
            deploy_pct = min(deploy_pct, 50)
            reasons.append("Personal drawdown > 6% — cap deployment at 50%")
        elif alert == 'CAUTION':
            deploy_pct = min(deploy_pct, 75)
            reasons.append("Personal drawdown > 3% — cap deployment at 75%")

    return {
        'regime':            regime,
        'regime_score':      score,
        'regime_signals':    signals,
        'nifty_price':       nifty_price,
        'vix':               vix,
        'vix_label':         vix_label,
        'capital_deploy_pct': deploy_pct,
        'action':            action,
        'deploy_reasons':    reasons,
    }


def get_capital_allocation(market_decision, drawdown_stats, open_trades, holdings_deployed=0):
    """
    Unified capital allocation panel.

    Returns:
        max_capital_to_deploy : ₹ int
        max_new_trades        : int
        max_risk_per_trade    : ₹ int
        cash_available        : ₹ int (approximate)
        cash_pct              : float
        deployed_approx       : ₹ int (entry × shares across open trades + long-term holdings)
        open_risk             : ₹ float (worst-case loss if all stops hit)
        open_risk_pct         : float
        slots_available       : int
        notes                 : list of str
    """
    deploy_pct    = market_decision.get('capital_deploy_pct', 100) / 100.0
    effective_risk = drawdown_stats.get('effective_risk', BASE_RISK)
    open_count    = len(open_trades)
    slots         = max(0, MAX_POS - open_count)

    deployed = holdings_deployed + sum(
        t.get('entry_price', 0) * t.get('shares', 0)
        for t in open_trades
        if t.get('entry_price') and t.get('shares')
    )
    open_risk = sum(
        max(0, (t.get('entry_price', 0) - t.get('stop_loss', 0)) * t.get('shares', 0))
        for t in open_trades
        if t.get('entry_price') and t.get('stop_loss') and t.get('shares')
    )

    cash_available = max(0, CAPITAL - deployed)
    cash_pct       = cash_available / CAPITAL * 100
    open_risk_pct  = open_risk / CAPITAL * 100

    max_new     = min(slots, max(0, int(deploy_pct * MAX_POS)))
    max_capital = int(cash_available * deploy_pct)

    notes = []
    if slots == 0:
        notes.append("No position slots — manage existing trades, no new entries")
        max_new = 0
        max_capital = 0
    if open_risk_pct > 4:
        notes.append(f"Total portfolio risk {open_risk_pct:.1f}% is elevated — be very selective")
    if cash_pct < 20:
        notes.append(f"Only {cash_pct:.0f}% cash remaining — conserve for stops hitting")

    return {
        'max_capital_to_deploy': max_capital,
        'max_new_trades':        max_new,
        'max_risk_per_trade':    effective_risk,
        'cash_available':        int(cash_available),
        'cash_pct':              round(cash_pct, 1),
        'deployed_approx':       int(deployed),
        'open_risk':             round(open_risk, 0),
        'open_risk_pct':         round(open_risk_pct, 2),
        'slots_available':       slots,
        'notes':                 notes,
    }


def get_portfolio_health(holdings_actions, open_trades, drawdown_stats, holdings_deployed=0):
    """
    Returns:
        diversification_score : int 0-100
        sector_allocation     : dict {sector: count}
        sector_concentration  : str (highest concentration sector + %)
        cash_pct              : float
        open_risk_pct         : float
        portfolio_heat        : 'COOL' | 'WARM' | 'HOT'
        correlation_warning   : str | None
        open_position_count   : int
        total_holdings        : int
    """
    # Sector allocation across both long-term holdings and open swing trades
    all_sectors = {}

    for h in (holdings_actions or []):
        sector = SECTOR_MAP_LITE.get(h.get('symbol', ''), 'Other')
        all_sectors[sector] = all_sectors.get(sector, 0) + 1

    try:
        from config import SECTOR_MAP
        for t in open_trades:
            sym = t.get('symbol', '')
            found = 'Other'
            for s, syms in SECTOR_MAP.items():
                if sym.upper() in syms:
                    found = s
                    break
            all_sectors[found] = all_sectors.get(found, 0) + 1
    except Exception:
        pass

    total_positions = sum(all_sectors.values())
    n_sectors       = len(all_sectors)

    # Concentration: largest single sector
    if all_sectors:
        top_sector, top_count = max(all_sectors.items(), key=lambda x: x[1])
        top_pct = top_count / total_positions * 100 if total_positions else 0
        concentration_str = f"{top_sector} {top_pct:.0f}%"
    else:
        top_pct           = 0
        concentration_str = "None"

    # Diversification score: penalise concentration and too few sectors
    if total_positions == 0:
        div_score = 100  # empty = fully flexible
    else:
        sector_spread  = min(100, n_sectors / max(total_positions, 1) * 100)
        concentration_penalty = min(60, max(0, top_pct - 25))  # penalty if >25% in one sector
        div_score = max(0, int(sector_spread * 0.6 + (100 - top_pct) * 0.4) - concentration_penalty)

    # Cash % and open risk %
    deployed = holdings_deployed + sum(
        t.get('entry_price', 0) * t.get('shares', 0)
        for t in open_trades
        if t.get('entry_price') and t.get('shares')
    )
    open_risk = sum(
        max(0, (t.get('entry_price', 0) - t.get('stop_loss', 0)) * t.get('shares', 0))
        for t in open_trades
        if t.get('entry_price') and t.get('stop_loss') and t.get('shares')
    )
    cash_pct      = max(0, CAPITAL - deployed) / CAPITAL * 100
    open_risk_pct = open_risk / CAPITAL * 100

    # Portfolio heat
    if open_risk_pct > 4 or top_pct > 50:
        heat = 'HOT'
    elif open_risk_pct > 2 or top_pct > 35:
        heat = 'WARM'
    else:
        heat = 'COOL'

    # Correlation warning: 3+ positions in same sector
    corr_warn = None
    if top_pct > 40:
        corr_warn = f"Over 40% of portfolio in {top_sector} — correlated drawdown risk if sector sells off"

    return {
        'diversification_score':  div_score,
        'sector_allocation':      all_sectors,
        'sector_concentration':   concentration_str,
        'cash_pct':               round(cash_pct, 1),
        'open_risk_pct':          round(open_risk_pct, 2),
        'portfolio_heat':         heat,
        'correlation_warning':    corr_warn,
        'open_position_count':    len(open_trades),
        'total_holdings':         total_positions,
    }


def build_ai_summary(market, holdings_actions, exit_results, capital, breadth=None):
    """
    Rule-based 4-6 sentence executive summary.
    Returns a single string.
    """
    lines = []

    # S1: Market condition
    regime = market['regime']
    vix    = market['vix']
    deploy = market['capital_deploy_pct']

    if regime == 'BULL':
        vix_note = f" with India VIX {vix:.1f}" if vix else ""
        if vix and vix > 17:
            lines.append(f"Market is in a BULL regime{vix_note} — conditions are positive but elevated volatility warrants smaller position sizes.")
        else:
            lines.append(f"Market is in a BULL regime{vix_note} — conditions favour new swing entries.")
    elif regime == 'BEAR':
        lines.append("Market is in a BEAR regime — the priority today is capital preservation, not new entries.")
    else:
        lines.append("Market is SIDEWAYS with no clear directional trend — only the highest-conviction setups qualify today.")

    # S2: Capital deployment
    if deploy == 0:
        lines.append("Deploy zero capital today — drawdown threshold or extreme volatility blocks all new positions.")
    elif deploy <= 25:
        lines.append(f"Deploy at most 25% of available cash (max ₹{capital['max_capital_to_deploy']:,}) — conditions are hostile.")
    elif deploy == 50:
        lines.append(f"Deploy up to 50% of available cash (₹{capital['max_capital_to_deploy']:,} across max {capital['max_new_trades']} new trade(s)) — be selective.")
    elif deploy == 75:
        lines.append(f"Deploy up to 75% of available cash (₹{capital['max_capital_to_deploy']:,}) — good conditions but size with discipline.")
    else:
        lines.append(f"Full deployment conditions met — up to ₹{capital['max_capital_to_deploy']:,} across {capital['max_new_trades']} new position(s).")

    # S3: Swing exits requiring action
    exit_now   = [r['trade']['symbol'] for r in (exit_results or []) if r.get('verdict') == 'EXIT NOW']
    watch_syms = [r['trade']['symbol'] for r in (exit_results or []) if r.get('verdict') == 'WATCH']

    if exit_now:
        lines.append(f"Exit immediately: {', '.join(exit_now)} — stop hit or trend structure broken.")
    elif watch_syms:
        lines.append(f"Monitor closely today: {', '.join(watch_syms)} — approaching target or stop.")
    else:
        lines.append("All open swing positions are stable — no urgent exit action needed.")

    # S4: Holdings needing attention
    reduce_syms  = [a['symbol'] for a in (holdings_actions or []) if a.get('action') in ('REDUCE', 'EXIT WATCH')]
    add_syms     = [a['symbol'] for a in (holdings_actions or []) if a.get('action') == 'ADD']

    if reduce_syms:
        lines.append(f"Long-term holdings to review: {', '.join(reduce_syms[:3])} — consider reducing or watching closely.")
    if add_syms:
        lines.append(f"Long-term holdings showing strength for a top-up: {', '.join(add_syms[:3])}.")

    # S5: Sector / breadth note
    if breadth and breadth.get('strongest_sector'):
        lines.append(
            f"Strongest sector today: {breadth['strongest_sector']}. "
            f"Weakest: {breadth.get('weakest_sector', 'N/A')}. "
            f"Prioritise setups in leading sectors."
        )

    return "  ".join(lines)


# ─────────────────────────────────────────────────────────────
# PRINTERS
# ─────────────────────────────────────────────────────────────

def print_market_panel(market):
    W = 72
    regime = market['regime']
    icons  = {'BULL': '🟢', 'SIDEWAYS': '🟡', 'BEAR': '🔴', 'UNKNOWN': '⚪'}
    icon   = icons.get(regime, '⚪')

    action_labels = {
        'DEPLOY':   '✅  DEPLOY — conditions favour new entries',
        'CAUTIOUS': '⚠️   CAUTIOUS — be selective, reduce size',
        'AVOID':    '🚫  AVOID — protect capital, no new trades',
    }

    print(f"\n{'─' * W}")
    print(f"  SECTION 1 — MARKET ENVIRONMENT")
    print(f"{'─' * W}")
    print(f"  Market Regime  : {icon} {regime}")
    if market['nifty_price']:
        print(f"  Nifty 50       : ₹{market['nifty_price']:,.0f}")
    if market['vix']:
        print(f"  India VIX      : {market['vix']:.1f}  ({market['vix_label']})")
    print()
    for sig in market['regime_signals']:
        print(f"    • {sig}")
    print()
    print(f"  Verdict: {action_labels.get(market['action'], market['action'])}")
    deploy = market['capital_deploy_pct']
    print(f"  Deploy today   : {deploy}% of available cash")
    print()
    for reason in market['deploy_reasons']:
        print(f"    → {reason}")


def print_capital_panel(capital):
    W = 72
    print(f"\n{'─' * W}")
    print(f"  SECTION 4 — CAPITAL ALLOCATION")
    print(f"{'─' * W}")
    print(f"  Max capital to deploy : ₹{capital['max_capital_to_deploy']:,}")
    print(f"  Max new trades today  : {capital['max_new_trades']}")
    print(f"  Max risk per trade    : ₹{capital['max_risk_per_trade']:,}  (1% rule × size multiplier)")
    print(f"  Cash available        : ₹{capital['cash_available']:,}  ({capital['cash_pct']:.0f}% of ₹3L)")
    print(f"  Open risk             : ₹{capital['open_risk']:,.0f}  ({capital['open_risk_pct']:.1f}% of capital)")
    print(f"  Position slots free   : {capital['slots_available']} / {MAX_POS}")
    if capital['notes']:
        print()
        for note in capital['notes']:
            print(f"    ⚠  {note}")


def print_portfolio_panel(health):
    W = 72
    heat_icons = {'COOL': '🟢', 'WARM': '🟡', 'HOT': '🔴'}
    icon = heat_icons.get(health['portfolio_heat'], '⚪')

    print(f"\n{'─' * W}")
    print(f"  SECTION 7 — PORTFOLIO HEALTH & PERFORMANCE DASHBOARD")
    print(f"{'─' * W}")
    print(f"  Diversification Score : {health['diversification_score']} / 100")
    print(f"  Portfolio Heat        : {icon} {health['portfolio_heat']}")
    print(f"  Cash %                : {health['cash_pct']:.1f}%")
    print(f"  Open Risk %           : {health['open_risk_pct']:.2f}% of capital")
    print(f"  Concentration         : {health['sector_concentration']}")

    if health['sector_allocation']:
        print(f"\n  Sector Breakdown:")
        total = sum(health['sector_allocation'].values())
        for sector, cnt in sorted(health['sector_allocation'].items(), key=lambda x: -x[1]):
            pct = cnt / total * 100 if total else 0
            bar = '█' * int(pct / 5)
            print(f"    {sector:<18} {cnt:>2} pos  {pct:.0f}%  {bar}")

    if health['correlation_warning']:
        print(f"\n  ⚠  Correlation risk: {health['correlation_warning']}")

    # ── Performance Summary ───────────────────────────────────
    try:
        from journal import get_stats as _get_journal_stats
        js = _get_journal_stats()
        if js['total_trades'] > 0:
            print(f"\n  ── Performance Summary  [{js['total_trades']} closed trades] ──")
            tp_sign = '+' if js['total_pnl'] >= 0 else ''
            pf_str  = f"{js['profit_factor']:.2f}" if js['profit_factor'] != float('inf') else "∞"
            print(f"  Win rate       : {js['win_rate']:.1f}%   ({js['winners']} wins / {js['losers']} losses)")
            print(f"  Total P&L      : {tp_sign}₹{js['total_pnl']:,.0f}  ({tp_sign}{round(js['total_pnl'] / CAPITAL * 100, 2):.2f}% of ₹3L)")
            print(f"  Profit factor  : {pf_str}")

            # R-Multiple / Expectancy
            if js.get('avg_r') is not None:
                print(f"  Expectancy     : {js['avg_r']:+.2f}R  (target ≥ +0.5R)")
                if js.get('avg_win_r') is not None:
                    print(f"  Avg win / loss : {js['avg_win_r']:+.2f}R  /  {js['avg_loss_r']:+.2f}R")
            else:
                print(f"  Expectancy     : N/A  (use --setup-type on new trades)")

            # Max drawdown + streak
            if js.get('max_drawdown_pct', 0) > 0:
                print(f"  Max drawdown   : {js['max_drawdown_pct']:.2f}%  (equity curve peak-to-valley)")
            cur = js.get('current_streak', 0)
            if cur > 0:
                print(f"  Current streak : {cur} consecutive win(s)")
            elif cur < 0:
                print(f"  Current streak : {abs(cur)} consecutive loss(es) ⚠")

            # Setup breakdown (compact)
            breakdown = js.get('setup_breakdown', {})
            real = {k: v for k, v in breakdown.items() if k != 'UNCLASSIFIED'}
            if real:
                print(f"\n  Setup Breakdown:")
                print(f"    {'Setup':<16}  {'Trades':>6}  {'Win%':>6}  {'Exp R':>7}")
                for stype in sorted(real.keys(), key=lambda k: real[k]['trades'], reverse=True):
                    d   = real[stype]
                    exp = (f"{d['expectancy_r']:+.2f}R" if d['expectancy_r'] is not None else "  N/A ")
                    print(f"    {stype:<16}  {d['trades']:>6}  {d['win_rate']:>5.1f}%  {exp:>7}")

            # Best/worst month
            if js.get('best_month'):
                bm, bv = js['best_month']
                print(f"\n  Best month     : {bm}  +₹{bv:,.0f}")
            if js.get('worst_month'):
                wm, wv = js['worst_month']
                print(f"  Worst month    : {wm}  ₹{wv:,.0f}")

    except Exception:
        pass

    # ── Nifty Benchmark Alpha ─────────────────────────────────
    try:
        from datetime import date, timedelta
        _today = date.today()
        _fy_start = date(_today.year, 4, 1) if _today.month >= 4 else date(_today.year - 1, 4, 1)

        nifty_df = yf.Ticker('^NSEI').history(period='400d')
        if not nifty_df.empty and len(nifty_df) >= 21:
            nifty_close = nifty_df['Close'].dropna()
            nifty_latest = float(nifty_close.iloc[-1])
            nifty_month  = round((nifty_latest / float(nifty_close.iloc[-21]) - 1) * 100, 2)

            # FY nifty return
            fy_nifty_vals = []
            for ts, val in nifty_close.items():
                ts_date = ts.date() if hasattr(ts, 'date') else ts
                if ts_date >= _fy_start:
                    fy_nifty_vals.append(float(val))
            fy_nifty_pct = round((nifty_latest / fy_nifty_vals[0] - 1) * 100, 2) if fy_nifty_vals else None

            print(f"\n  ── Benchmark (Nifty 50  ₹{nifty_latest:,.0f}) ──")
            nm_sign = '+' if nifty_month >= 0 else ''
            print(f"  Nifty 1M       : {nm_sign}{nifty_month:.2f}%")
            if fy_nifty_pct is not None:
                from journal import get_stats as _gs2
                js2 = _gs2()
                if js2.get('total_pnl', 0) != 0:
                    fy_port_pct = round(js2['total_pnl'] / CAPITAL * 100, 2)
                    alpha       = round(fy_port_pct - fy_nifty_pct, 2)
                    nf_sign     = '+' if fy_nifty_pct >= 0 else ''
                    fp_sign     = '+' if fy_port_pct >= 0 else ''
                    a_sign      = '+' if alpha >= 0 else ''
                    print(f"  FY {_fy_start.year} Nifty : {nf_sign}{fy_nifty_pct:.2f}%  |  Portfolio: {fp_sign}{fy_port_pct:.2f}%  |  Alpha: {a_sign}{alpha:.2f}%")
    except Exception:
        pass

    # ── Indian Tax Estimate ───────────────────────────────────
    try:
        from weekly_review import _compute_stcg_tax as _stcg
        tax = _stcg()
        if tax['total_trades_fy'] > 0:
            print(f"\n  ── Tax Estimate (STCG, FY {tax['fy_label']}) ──")
            gp_sign = '+' if tax['gross_profit'] >= 0 else ''
            ns_sign = '+' if tax['net_stcg'] >= 0 else ''
            print(f"  Gross profit   : {gp_sign}₹{tax['gross_profit']:,.0f}  |  Gross loss: ₹{tax['gross_loss']:,.0f}")
            print(f"  Net STCG       : {ns_sign}₹{tax['net_stcg']:,.0f}")
            if tax['net_stcg'] > 0:
                print(f"  Tax @20%       : ₹{tax['estimated_tax']:,.0f}  |  Net after tax: ₹{tax['net_after_tax']:,.0f}")
            else:
                print(f"  Carry-forward loss: ₹{abs(tax['net_stcg']):,.0f}  (no tax due this FY)")
            print(f"  Estimate only — verify with CA before filing")
    except Exception:
        pass


def print_ai_summary(summary_text):
    W = 72
    print(f"\n{'─' * W}")
    print(f"  SECTION 8 — AI EXECUTIVE SUMMARY")
    print(f"{'─' * W}")

    # Wrap at ~68 chars
    words  = summary_text.split()
    line   = "  "
    for word in words:
        if len(line) + len(word) + 1 > 70:
            print(line)
            line = "  " + word + " "
        else:
            line += word + " "
    if line.strip():
        print(line)
