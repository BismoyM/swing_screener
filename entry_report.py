"""
entry_report.py — 9:50 AM Entry Confirmation Report

Run at 9:50 AM (35 min after market open) to confirm which of this morning's
top swing opportunities are still in their entry zones — and whether the
overall conditions justify entering a new trade today.

For each opportunity:
  IN ZONE   — price is between entry_zone_low and entry_zone_high → enter valid
  CHASING   — price has run above zone_high → skip, setup has run
  NOT YET   — price within 1% below zone_low → wait for it to come to you
  SKIP      — price >1% below zone_low → gap-down invalidated the setup

Also flags any open positions that have moved >3% against entry since prev close.

Public API
----------
    get_entry_confirmation(open_trades=None)  -> dict
    format_entry_report(data)                 -> str
    print_entry_report()                      -> None

Run standalone: python3 entry_report.py
"""

import yfinance as yf
from datetime import datetime

from opportunity_finder import get_top_opportunities
from journal import get_open_trades
from decision_engine import get_market_decision
from drawdown import get_drawdown_stats


# ─────────────────────────────────────────────────────────────
# DATA LAYER
# ─────────────────────────────────────────────────────────────

def _live_price(symbol):
    """Fetch the most recent intraday price (5-min bar). Returns None on failure."""
    try:
        df = yf.Ticker(f"{symbol}.NS").history(period='1d', interval='5m')
        if df is None or df.empty:
            return None
        return float(df['Close'].dropna().iloc[-1])
    except Exception:
        return None


def _prev_close(symbol):
    """Fetch the previous session's closing price."""
    try:
        df = yf.Ticker(f"{symbol}.NS").history(period='2d')
        if df is None or len(df) < 2:
            return None
        return float(df['Close'].iloc[-2])
    except Exception:
        return None


def _nifty_now():
    """Return (current_price, chg_from_prev_close) for Nifty."""
    try:
        df5  = yf.Ticker('^NSEI').history(period='1d', interval='5m')
        df2  = yf.Ticker('^NSEI').history(period='2d')
        if df5 is None or df5.empty or df2 is None or len(df2) < 2:
            return None, None
        price     = float(df5['Close'].dropna().iloc[-1])
        prev_close = float(df2['Close'].iloc[-2])
        chg        = (price / prev_close - 1) * 100
        return price, chg
    except Exception:
        return None, None


def _zone_verdict(price, zone_low, zone_high):
    """
    Classify where price sits relative to the entry zone.
    Returns (verdict_str, pct_deviation)
    """
    if price is None:
        return 'DATA_ERR', None

    if zone_low <= price <= zone_high:
        pct = (price - zone_low) / (zone_high - zone_low) * 100 if zone_high > zone_low else 50
        return 'IN ZONE', round(pct, 1)
    elif price > zone_high:
        pct_above = (price / zone_high - 1) * 100
        return 'CHASING', round(pct_above, 1)
    else:
        pct_below = (zone_low / price - 1) * 100
        if pct_below <= 1.0:
            return 'NOT YET', round(pct_below, 1)
        else:
            return 'SKIP', round(pct_below, 1)


def _compute_signal_and_sizing(opps_with_verdict, market, drawdown):
    """
    Apply the regime × score decision matrix.

    Matrix
    ------
    BULL     score >= 70  →  GO,       100%
    BULL     score <  70  →  CAUTIOUS, 100%
    SIDEWAYS score >= 80  →  CAUTIOUS,  75%
    SIDEWAYS score <  80  →  NO_GO,      0%
    BEAR     score >= 90  →  CAUTIOUS,  50%  (exceptional setups only)
    BEAR     score <  90  →  NO_GO,      0%
    UNKNOWN  score >= 80  →  CAUTIOUS,  75%
    UNKNOWN  score <  80  →  NO_GO,      0%

    Hard overrides (checked first):
    - Drawdown DANGER / STOP_TRADING → NO_GO, 0%
    - No IN ZONE opportunities → NO_GO, 0%
    - All IN ZONE plans stale (price > T1) → NO_GO, 0%

    Returns (signal, sizing_pct, reasons, best_score)
    """
    reasons  = []
    dd_level = drawdown.get('alert_level', 'NORMAL') if drawdown else 'NORMAL'
    regime   = (market.get('regime', 'UNKNOWN') if market else 'UNKNOWN')

    # Hard blocker: drawdown
    if dd_level in ('DANGER', 'STOP_TRADING'):
        reasons.append(f'Drawdown: {dd_level} — all entries suspended')
        return 'NO_GO', 0, reasons, 0

    in_zone = [o for o in opps_with_verdict if o['verdict'] == 'IN ZONE']

    # Hard blocker: nothing in zone
    if not in_zone:
        reasons.append('No setups currently in entry zone')
        return 'NO_GO', 0, reasons, 0

    best_score = max(o['score'] for o in in_zone)

    # Stale plan detection: current price has already exceeded T1
    stale = [o for o in in_zone
             if o.get('current_price') and o.get('target_1')
             and o['current_price'] > o['target_1']]
    if stale:
        syms = ', '.join(o['symbol'] for o in stale)
        if len(stale) == len(in_zone):
            reasons.append(
                f'Price above T1 on all in-zone setups ({syms}) — '
                f'plans are stale. Wait for next scan to recalculate.'
            )
            return 'NO_GO', 0, reasons, best_score
        else:
            reasons.append(
                f'Price above T1 for {syms} — those plans are stale. '
                f'Regenerate at next scan; use remaining in-zone setups only.'
            )

    # Regime × score matrix
    if regime == 'BULL':
        if best_score >= 70:
            signal, sizing = 'GO', 100
        else:
            signal, sizing = 'CAUTIOUS', 100
            reasons.append(f'Best score {best_score} below 70 in BULL regime')
    elif regime == 'SIDEWAYS':
        if best_score >= 80:
            signal, sizing = 'CAUTIOUS', 75
            reasons.append(f'Sideways regime — reduced position size (75%)')
        else:
            signal, sizing = 'NO_GO', 0
            reasons.append(f'Sideways regime: score {best_score} below 80 threshold')
    elif regime == 'BEAR':
        if best_score >= 90:
            signal, sizing = 'CAUTIOUS', 50
            reasons.append(
                f'Bear regime: score {best_score} meets 90+ threshold — '
                f'exceptional setup only. Reduced size (50%).'
            )
        else:
            signal, sizing = 'NO_GO', 0
            reasons.append(f'Bear regime: score {best_score} below 90 threshold')
    else:  # UNKNOWN
        if best_score >= 80:
            signal, sizing = 'CAUTIOUS', 75
            reasons.append(f'Regime unknown — treating as SIDEWAYS (75% size)')
        else:
            signal, sizing = 'NO_GO', 0
            reasons.append(f'Regime unknown: score {best_score} below 80 threshold')

    # Drawdown CAUTION: downgrade GO → CAUTIOUS
    if dd_level == 'CAUTION' and signal == 'GO':
        signal = 'CAUTIOUS'
        reasons.append('Drawdown CAUTION — reduced sizing recommended')

    # Late-session flag (within 90 min of 15:30 close → after 14:00)
    now = datetime.now()
    if now.hour >= 14:
        reasons.append(
            f'Late-session entry ({now.strftime("%H:%M")}) — '
            f'within 90 min of market close'
        )

    return signal, sizing, reasons, best_score


def get_entry_confirmation(open_trades=None) -> dict:
    """
    Fetch live prices and confirm which opportunities are still enterable.

    Returns:
        generated_at  str
        nifty_now     dict {price, chg_from_prev_close}
        opportunities list[dict]   — one per top opportunity with verdict
        open_alerts   list[dict]   — open positions moving against entry
        overall_signal str         — GO | CAUTIOUS | NO_GO
        market        dict         — get_market_decision() snapshot
        drawdown      dict         — get_drawdown_stats() snapshot
    """
    generated_at = datetime.now().strftime("%Y-%m-%d %H:%M")

    if open_trades is None:
        open_trades = get_open_trades()

    open_symbols = [t['symbol'] for t in open_trades]

    # Market conditions
    try:
        market = get_market_decision()
    except Exception:
        market = None

    try:
        drawdown = get_drawdown_stats()
    except Exception:
        drawdown = None

    # Nifty live
    nifty_price, nifty_chg = _nifty_now()
    nifty_now = {'price': nifty_price, 'chg_from_prev_close': nifty_chg}

    # Top opportunities
    raw_opps = get_top_opportunities(n=3, exclude_symbols=open_symbols)

    opps_out = []
    for o in raw_opps:
        sym        = o['symbol']
        zone_low   = o['entry_zone_low']
        zone_high  = o['entry_zone_high']
        price      = _live_price(sym)
        verdict, dev = _zone_verdict(price, zone_low, zone_high)

        t1 = o['target_1']
        opps_out.append({
            'symbol':        sym,
            'score':         o['score'],
            'setup_type':    o['setup_type'],
            'zone_low':      zone_low,
            'zone_high':     zone_high,
            'current_price': price,
            'verdict':       verdict,
            'pct_deviation': dev,
            'rr_ratio':      o['rr_ratio'],
            'confidence_pct': o['confidence_pct'],
            'stop':          o['stop'],
            'target_1':      t1,
            'why_narrative': o['why_narrative'],
            'plan_stale':    bool(price and t1 and price > t1),
        })

    # Open position alerts (moved >3% against entry)
    open_alerts = []
    for t in open_trades:
        sym    = t['symbol']
        entry  = float(t['entry_price'])
        price  = _live_price(sym)
        if price is None:
            continue
        chg_pct = (price / entry - 1) * 100
        prev    = _prev_close(sym)
        since_close = ((price / prev - 1) * 100) if prev else None

        flag = None
        if chg_pct <= -3:
            flag = 'ADVERSE MOVE (>3% below entry)'
        elif price <= float(t['stop_loss']) * 1.02:
            flag = 'STOP ZONE (within 2% of stop)'

        if flag:
            open_alerts.append({
                'symbol':      sym,
                'entry':       entry,
                'current':     price,
                'chg_pct':     chg_pct,
                'since_close': since_close,
                'flag':        flag,
            })

    signal, sizing_pct, reasons, best_score = _compute_signal_and_sizing(
        opps_out, market, drawdown
    )

    return {
        'generated_at':  generated_at,
        'nifty_now':     nifty_now,
        'opportunities': opps_out,
        'open_alerts':   open_alerts,
        'overall_signal': signal,
        'sizing_pct':    sizing_pct,
        'reasons':       reasons,
        'best_score':    best_score,
        'market':        market,
        'drawdown':      drawdown,
    }


# ─────────────────────────────────────────────────────────────
# FORMATTER
# ─────────────────────────────────────────────────────────────

_VERDICT_ICONS = {
    'IN ZONE':  '[GO ]',
    'CHASING':  '[SKP]',
    'NOT YET':  '[WIT]',
    'SKIP':     '[SKP]',
    'DATA_ERR': '[ERR]',
}

_SIGNAL_LABELS = {
    'GO':       'GO — at least one setup is in zone. Conditions support entry.',
    'CAUTIOUS': 'CAUTIOUS — setup in zone but market/drawdown conditions warrant reduced sizing.',
    'NO_GO':    'NO_GO — do not enter any new positions today.',
}


_DECISION_LABELS = {
    'GO':       'ENTER — CONDITIONS MET',
    'CAUTIOUS': 'CONSIDER — REDUCED SIZE',
    'NO_GO':    'DO NOT ENTER TODAY',
}

_DECISION_ICONS = {
    'GO':       '[GO ]',
    'CAUTIOUS': '[WAIT]',
    'NO_GO':    '[STOP]',
}


def format_entry_report(data: dict) -> str:
    W     = 72
    lines = []
    add   = lines.append

    def _sep():
        add('─' * W)

    def _sign(v):
        return '+' if v >= 0 else ''

    sig        = data.get('overall_signal', 'NO_GO')
    sizing_pct = data.get('sizing_pct', 0)
    reasons    = data.get('reasons', [])
    best_score = data.get('best_score', 0)

    add('')
    add('═' * W)
    add('  ENTRY CONFIRMATION REPORT  —  NSE Swing Screener')
    add(f"  Generated: {data.get('generated_at', '—')}")
    add('═' * W)

    # ── DECISION CARD ─────────────────────────────────────────
    add('')
    add('  TRADE DECISION')
    _sep()
    add(f"  Decision   : {_DECISION_ICONS[sig]}  {_DECISION_LABELS.get(sig, sig)}")
    add(f"  Signal     : {sig}")
    if best_score:
        add(f"  Setup Score: {best_score}/100  (best in-zone opportunity)")

    if sizing_pct:
        dd_level = (data.get('drawdown') or {}).get('alert_level', 'NORMAL')
        eff_risk = (data.get('drawdown') or {}).get('effective_risk') or 3000
        risk_amt = int(eff_risk * sizing_pct / 100)
        add(f"  Sizing     : {sizing_pct}%  (₹{risk_amt:,} risk per trade)")
    else:
        add(f"  Sizing     : —  (NO_GO)")

    if reasons:
        add('')
        add('  Reasons')
        add('  ' + '─' * (W - 2))
        for r in reasons:
            add(f"    + {r}")

    add('')
    add('  Next Review')
    add('    08:30 AM — Morning Brief')
    add('    09:50 AM — Entry Confirmation')
    _sep()

    # ── MARKET CONDITIONS ─────────────────────────────────────
    market   = data.get('market') or {}
    drawdown = data.get('drawdown') or {}
    add('')
    add('  MARKET CONDITIONS')
    _sep()

    nifty = data.get('nifty_now', {})
    if nifty.get('price'):
        chg = nifty.get('chg_from_prev_close', 0) or 0
        add(f"  Nifty     : {nifty['price']:,.2f}  ({_sign(chg)}{chg:.2f}% vs prev close)")
    else:
        add('  Nifty     : data unavailable')

    regime = market.get('regime', 'UNKNOWN')
    vix    = market.get('vix')
    vix_s  = market.get('vix_signal', '')
    add(f"  Regime    : {regime}")
    if vix:
        add(f"  VIX       : {vix:.1f}  ({vix_s})")

    dd_level = drawdown.get('alert_level', '—')
    eff_risk = drawdown.get('effective_risk')
    add(f"  Drawdown  : {dd_level}" + (f"  (effective risk ₹{eff_risk:,.0f})" if eff_risk else ''))

    # Opportunities
    add('')
    add('  OPPORTUNITY ZONE CHECK')
    _sep()
    opps = data.get('opportunities', [])
    if not opps:
        add('  No opportunities found — no qualifying setups from this morning\'s scan.')
    else:
        for i, o in enumerate(opps, 1):
            verdict = o['verdict']
            icon    = _VERDICT_ICONS.get(verdict, '[?]')
            price   = o.get('current_price')
            dev     = o.get('pct_deviation')
            price_s = f"₹{price:,.2f}" if price else '—'

            add(f"\n  #{i}  {o['symbol']}  {icon}  {verdict}  "
                f"(score {o['score']}/100  |  {o['confidence_pct']}% confidence)")
            add(f"  {'─' * 50}")
            add(f"  Setup     : {o['setup_type']}")
            add(f"  Entry zone: ₹{o['zone_low']:.2f}  –  ₹{o['zone_high']:.2f}")
            add(f"  Live price: {price_s}")

            if verdict == 'IN ZONE':
                add(f"  Zone depth: {dev:.0f}% into zone")
                if o.get('plan_stale'):
                    add(f"  Plan stale: price has already exceeded T1 ₹{o['target_1']:.2f}.")
                    add(f"              Original entry/stop/target no longer valid.")
                    add(f"              Wait for next scan to recalculate a fresh plan.")
                else:
                    add(f"  Action    : VALID entry. Run pretrade check, then place order.")
            elif verdict == 'CHASING':
                add(f"  Ran past zone by {dev:.1f}%. Do not chase. Wait for next pullback.")
            elif verdict == 'NOT YET':
                add(f"  {dev:.1f}% below zone. Price may come to you — monitor.")
            elif verdict == 'SKIP':
                add(f"  Gap-down of {dev:.1f}% below zone. Setup invalidated for today.")

            add(f"  Stop ₹{o['stop']:.2f}  |  T1 ₹{o['target_1']:.2f}  |  R:R {o['rr_ratio']:.1f}:1")

            if verdict == 'IN ZONE' and not o.get('plan_stale'):
                add(f"\n  → python3 pretrade_check.py {o['symbol']} "
                    f"--entry {o['zone_low']:.2f} --stop {o['stop']:.2f}")

    # Open position alerts
    alerts = data.get('open_alerts', [])
    if alerts:
        add('')
        add('  OPEN POSITION ALERTS')
        _sep()
        for a in alerts:
            add(f"  {a['symbol']:<10}  Entry ₹{a['entry']:.2f}  "
                f"Now ₹{a['current']:.2f}  ({_sign(a['chg_pct'])}{a['chg_pct']:.1f}%)")
            add(f"             {a['flag']}")

    add('')
    return '\n'.join(lines)


# ─────────────────────────────────────────────────────────────
# HTML FORMATTER
# ─────────────────────────────────────────────────────────────

def format_entry_html(data: dict) -> str:
    """Card-based HTML layout for the entry confirmation report."""
    import html as _h

    generated_at = data.get('generated_at', '—')
    signal       = data.get('overall_signal', 'NO_GO')
    sizing_pct   = data.get('sizing_pct', 0)
    reasons      = data.get('reasons', [])
    best_score   = data.get('best_score', 0)

    _sig_cfg = {
        'GO':       ('#27ae60', '#d4edda', '#155724', '&#x2705;'),
        'CAUTIOUS': ('#f39c12', '#fff3cd', '#856404', '&#x26A0;'),
        'NO_GO':    ('#e74c3c', '#f8d7da', '#721c24', '&#x1F6AB;'),
    }
    sig_color, sig_bg, sig_fg, sig_icon = _sig_cfg.get(signal, ('#7f8c8d', '#f8f9fa', '#343a40', '&#x2014;'))
    decision_label = _DECISION_LABELS.get(signal, signal)

    market   = data.get('market') or {}
    drawdown = data.get('drawdown') or {}
    nifty    = data.get('nifty_now', {})

    regime       = market.get('regime', 'UNKNOWN')
    regime_color = {'BULL': '#27ae60', 'SIDEWAYS': '#f39c12', 'BEAR': '#e74c3c'}.get(regime, '#7f8c8d')
    vix          = market.get('vix')
    vix_s        = f"{vix:.1f}" if vix else '—'
    vix_label    = market.get('vix_label', '—')

    dd_level  = drawdown.get('alert_level', 'NORMAL')
    dd_color  = {'NORMAL': '#27ae60', 'CAUTION': '#f39c12', 'DANGER': '#e74c3c',
                 'STOP_TRADING': '#c0392b'}.get(dd_level, '#7f8c8d')
    eff_risk  = drawdown.get('effective_risk')

    nifty_price = nifty.get('price')
    nifty_chg   = nifty.get('chg_from_prev_close') or 0
    nifty_s     = f"&#8377;{nifty_price:,.2f}" if nifty_price else '—'
    nifty_chg_s = f"{nifty_chg:+.2f}%" if nifty_price else '—'
    nifty_col   = '#27ae60' if nifty_chg >= 0 else '#e74c3c'

    _vc = {
        'IN ZONE':  ('#27ae60', '#d4edda', '#155724'),
        'CHASING':  ('#e74c3c', '#f8d7da', '#721c24'),
        'NOT YET':  ('#f39c12', '#fff3cd', '#856404'),
        'SKIP':     ('#e74c3c', '#f8d7da', '#721c24'),
        'DATA_ERR': ('#7f8c8d', '#f8f9fa', '#343a40'),
    }

    opp_cards = ''
    for i, o in enumerate(data.get('opportunities', []), 1):
        v = o['verdict']
        vc, vbg, vfg = _vc.get(v, ('#7f8c8d', '#f8f9fa', '#343a40'))
        price   = o.get('current_price')
        dev     = o.get('pct_deviation')
        price_s = f"&#8377;{price:,.2f}" if price else '—'

        if v == 'IN ZONE':
            if o.get('plan_stale'):
                action = (f'<div style="margin-top:8px;padding:8px 12px;background:#fff3cd;'
                          f'border-radius:4px;color:#856404;font-size:12px">&#x26A0; <strong>Plan stale.</strong> '
                          f'Price has already exceeded T1 &#8377;{o["target_1"]:.2f}. '
                          f'Original entry/stop/target are no longer valid. '
                          f'Wait for next scan to recalculate a fresh plan.</div>')
            else:
                action = (f'<div style="margin-top:8px;padding:8px 12px;background:#d4edda;'
                          f'border-radius:4px;color:#155724;font-size:12px">&#x2705; VALID entry. '
                          f'Run <code>python3 pretrade_check.py {_h.escape(o["symbol"])}</code> then place order.</div>')
        elif v == 'CHASING':
            action = (f'<div style="margin-top:8px;padding:8px 12px;background:#f8d7da;'
                      f'border-radius:4px;color:#721c24;font-size:12px">&#x274C; Ran past zone by {dev:.1f}%. '
                      f'Do not chase. Wait for next pullback.</div>')
        elif v == 'NOT YET':
            action = (f'<div style="margin-top:8px;padding:8px 12px;background:#fff3cd;'
                      f'border-radius:4px;color:#856404;font-size:12px">&#x23F3; {dev:.1f}% below zone. '
                      f'Price may come to you — monitor.</div>')
        elif v == 'SKIP':
            action = (f'<div style="margin-top:8px;padding:8px 12px;background:#f8d7da;'
                      f'border-radius:4px;color:#721c24;font-size:12px">&#x26AB; Gap-down {dev:.1f}% below zone. '
                      f'Setup invalidated for today.</div>')
        else:
            action = ''

        opp_cards += f"""
        <div style="border:1px solid #dee2e6;border-radius:6px;padding:14px;margin-bottom:12px">
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:10px">
            <span style="font-size:15px;font-weight:bold;color:#2c3e50">#{i} {_h.escape(o['symbol'])}</span>
            <span style="background:{vbg};color:{vfg};padding:4px 12px;border-radius:12px;font-size:12px;font-weight:bold">{v}</span>
          </div>
          <table style="width:100%;font-size:12px;border-spacing:0">
            <tr>
              <td style="padding:3px 12px 3px 0;color:#7f8c8d;width:80px">Setup</td>
              <td style="padding:3px 12px 3px 0;font-weight:bold;color:#2c3e50">{_h.escape(o.get('setup_type','—'))}</td>
              <td style="padding:3px 12px 3px 0;color:#7f8c8d;width:60px">Score</td>
              <td style="padding:3px 0">{o['score']}/100 &nbsp;|&nbsp; {o['confidence_pct']}% confidence</td>
            </tr>
            <tr>
              <td style="padding:3px 12px 3px 0;color:#7f8c8d">Entry zone</td>
              <td style="padding:3px 12px 3px 0;font-weight:bold;color:#27ae60">&#8377;{o['zone_low']:.2f} – &#8377;{o['zone_high']:.2f}</td>
              <td style="padding:3px 12px 3px 0;color:#7f8c8d">Live price</td>
              <td style="padding:3px 0;font-weight:bold">{price_s}</td>
            </tr>
            <tr>
              <td style="padding:3px 12px 3px 0;color:#7f8c8d">Stop</td>
              <td style="padding:3px 12px 3px 0;font-weight:bold;color:#e74c3c">&#8377;{o['stop']:.2f}</td>
              <td style="padding:3px 12px 3px 0;color:#7f8c8d">Target 1</td>
              <td style="padding:3px 0;font-weight:bold;color:#2980b9">&#8377;{o['target_1']:.2f} &nbsp;(R:R {o['rr_ratio']:.1f}:1)</td>
            </tr>
          </table>
          {action}
        </div>"""

    if not data.get('opportunities'):
        opp_cards = '<p style="color:#7f8c8d;font-style:italic">No qualifying opportunities from this morning\'s scan.</p>'

    alert_section = ''
    alerts = data.get('open_alerts', [])
    if alerts:
        rows = ''
        for a in alerts:
            cc = '#27ae60' if a['chg_pct'] >= 0 else '#e74c3c'
            rows += (f'<tr><td style="padding:8px 10px;font-weight:bold">{_h.escape(a["symbol"])}</td>'
                     f'<td style="padding:8px 10px;text-align:center">&#8377;{a["entry"]:.2f}</td>'
                     f'<td style="padding:8px 10px;text-align:center">&#8377;{a["current"]:.2f}</td>'
                     f'<td style="padding:8px 10px;text-align:center;color:{cc};font-weight:bold">{a["chg_pct"]:+.1f}%</td>'
                     f'<td style="padding:8px 10px;color:#e74c3c">{_h.escape(a["flag"])}</td></tr>')
        alert_section = f"""
        <div style="background:white;padding:20px;margin-top:2px">
          <h3 style="margin:0 0 12px;color:#e74c3c">&#9888; Open Position Alerts</h3>
          <table style="width:100%;border-collapse:collapse;font-size:13px">
            <thead><tr style="background:#e74c3c;color:white">
              <th style="padding:8px 10px;text-align:left">Symbol</th>
              <th style="padding:8px 10px">Entry</th><th style="padding:8px 10px">Now</th>
              <th style="padding:8px 10px">Change</th><th style="padding:8px 10px;text-align:left">Alert</th>
            </tr></thead>
            <tbody>{rows}</tbody>
          </table>
        </div>"""

    dd_risk_s = (f'Effective risk &#8377;{eff_risk:,.0f}' if eff_risk else 'No active drawdown')

    # Decision card — reasons list
    reasons_html = ''
    for r in reasons:
        reasons_html += f'<li style="margin-bottom:5px">{_h.escape(r)}</li>'
    if not reasons_html:
        reasons_html = '<li>All conditions evaluated — see opportunity detail below.</li>'

    # Sizing row
    if sizing_pct:
        risk_amt  = int((eff_risk or 3000) * sizing_pct / 100)
        sizing_s  = f'{sizing_pct}% sizing &nbsp;&mdash;&nbsp; &#8377;{risk_amt:,} risk per trade'
        sizing_c  = sig_color
    else:
        sizing_s  = '&mdash;&nbsp; NO_GO'
        sizing_c  = '#e74c3c'

    score_row = (f'<tr><td style="padding:5px 10px;color:#7f8c8d;font-size:12px">Setup Score</td>'
                 f'<td style="padding:5px 10px;font-weight:bold;font-size:13px">'
                 f'{best_score}/100</td></tr>') if best_score else ''

    return f"""<html><body style="font-family:Arial,sans-serif;max-width:800px;margin:auto;padding:20px;background:#f5f6fa">

    <div style="background:#2c3e50;color:white;padding:20px;border-radius:8px 8px 0 0">
      <h2 style="margin:0">&#128203; Entry Confirmation Report</h2>
      <p style="margin:5px 0;opacity:0.8">NSE Swing Screener &nbsp;|&nbsp; {_h.escape(generated_at)}</p>
    </div>

    <!-- DECISION CARD -->
    <div style="background:{sig_bg};border-left:5px solid {sig_color};padding:20px;margin-top:2px">
      <div style="font-size:11px;text-transform:uppercase;color:{sig_fg};letter-spacing:1px;margin-bottom:8px;opacity:0.7">Trade Decision</div>
      <div style="font-size:22px;font-weight:bold;color:{sig_fg};margin-bottom:12px">{sig_icon}&nbsp; {decision_label}</div>
      <table style="font-size:13px;border-spacing:0">
        <tr>
          <td style="padding:5px 10px;color:#7f8c8d;font-size:12px">Signal</td>
          <td style="padding:5px 10px;font-weight:bold;font-size:13px;color:{sig_color}">{signal}</td>
        </tr>
        {score_row}
        <tr>
          <td style="padding:5px 10px;color:#7f8c8d;font-size:12px">Position Sizing</td>
          <td style="padding:5px 10px;font-weight:bold;font-size:13px;color:{sizing_c}">{sizing_s}</td>
        </tr>
      </table>
      <div style="margin-top:14px">
        <div style="font-size:11px;text-transform:uppercase;color:{sig_fg};letter-spacing:0.8px;margin-bottom:6px;opacity:0.7">Reasons</div>
        <ul style="margin:0;padding-left:18px;font-size:13px;color:{sig_fg};line-height:1.7">{reasons_html}</ul>
      </div>
      <div style="margin-top:14px;font-size:12px;color:{sig_fg};opacity:0.75">
        Next Review &nbsp;&mdash;&nbsp; 08:30 AM Morning Brief &nbsp;|&nbsp; 09:50 AM Entry Confirmation
      </div>
    </div>

    <div style="background:white;padding:20px;margin-top:2px">
      <h3 style="margin:0 0 14px;color:#2c3e50">&#128200; Market Conditions</h3>
      <table style="width:100%;border-spacing:8px">
        <tr>
          <td style="border:1px solid #dee2e6;border-radius:6px;padding:14px;text-align:center;width:33%">
            <div style="font-size:10px;text-transform:uppercase;color:#7f8c8d;letter-spacing:0.8px;margin-bottom:6px">Nifty 50</div>
            <div style="font-size:20px;font-weight:bold;color:#2c3e50">{nifty_s}</div>
            <div style="font-size:13px;color:{nifty_col};font-weight:bold">{nifty_chg_s}</div>
          </td>
          <td style="border:1px solid #dee2e6;border-radius:6px;padding:14px;text-align:center;width:33%">
            <div style="font-size:10px;text-transform:uppercase;color:#7f8c8d;letter-spacing:0.8px;margin-bottom:6px">Market Regime</div>
            <div style="font-size:20px;font-weight:bold;color:{regime_color}">{regime}</div>
            <div style="font-size:12px;color:#7f8c8d">VIX: {vix_s} ({vix_label})</div>
          </td>
          <td style="border:1px solid #dee2e6;border-radius:6px;padding:14px;text-align:center;width:33%">
            <div style="font-size:10px;text-transform:uppercase;color:#7f8c8d;letter-spacing:0.8px;margin-bottom:6px">Drawdown</div>
            <div style="font-size:20px;font-weight:bold;color:{dd_color}">{dd_level}</div>
            <div style="font-size:12px;color:#7f8c8d">{dd_risk_s}</div>
          </td>
        </tr>
      </table>
    </div>

    <div style="background:white;padding:20px;margin-top:2px">
      <h3 style="margin:0 0 14px;color:#2c3e50">&#127919; Opportunity Zone Check</h3>
      {opp_cards}
    </div>

    {alert_section}

    <div style="background:#f8f9fa;padding:15px;margin-top:2px;border-radius:0 0 8px 8px;font-size:12px;color:#6c757d">
      &#9888; Enter trades only after 9:45 AM once opening volatility settles.<br>
      &#9888; Max 1% risk per trade. Never exceed 5 positions.<br>
      &#9888; Before any new swing entry &#8594; <strong>python3 pretrade_check.py SYMBOL</strong>
    </div>

    </body></html>"""


# ─────────────────────────────────────────────────────────────
# ENTRY POINT
# ─────────────────────────────────────────────────────────────

def print_entry_report() -> None:
    print(format_entry_report(get_entry_confirmation()))


if __name__ == '__main__':
    print_entry_report()
