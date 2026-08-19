"""
plan_engine.py — Morning Decision Engine v4.0: synthesis layer.

All business logic for the 8-section morning brief.
No data fetching — receives pre-fetched data as arguments and synthesises.

Called exclusively by morning_brief.format_morning_html().

ADR-011: morning_brief.py is the coordinator; logic lives here.
ADR-012: Python 3.9 minimum — no float|None, no match/case.
"""

import html as _h

try:
    from config import CAPITAL, MAX_POSITIONS, RISK_PER_TRADE_PCT
    _MAX_RISK = int(CAPITAL * RISK_PER_TRADE_PCT / 100)
except ImportError:
    CAPITAL       = 300_000
    MAX_POSITIONS = 10
    _MAX_RISK     = 3_000


# ── helpers ────────────────────────────────────────────────────────────────

def _regime_icon(regime):
    return {'BULL': '&#128994;', 'SIDEWAYS': '&#128992;', 'BEAR': '&#128308;'}.get(regime, '&#9898;')


def _regime_color(regime):
    return {'BULL': '#27ae60', 'SIDEWAYS': '#f39c12', 'BEAR': '#e74c3c'}.get(regime, '#7f8c8d')


def _stars(score):
    n = min(5, max(1, round(score / 20)))
    return '&#9733;' * n + '&#9734;' * (5 - n)


def _bar(pct, color, height=6):
    safe = min(100, max(0, pct))
    return (
        f'<div style="background:#e9ecef;border-radius:3px;height:{height}px;margin-top:4px">'
        f'<div style="background:{color};height:{height}px;border-radius:3px;width:{safe:.0f}%"></div>'
        f'</div>'
    )


def _conf_pct(market_decision, breadth_data=None):
    regime      = market_decision.get('regime', 'UNKNOWN')
    ts          = {'BULL': 40, 'SIDEWAYS': 20, 'BEAR': 0}.get(regime, 10)
    nifty_trend = (breadth_data or {}).get('nifty_trend', 'Unknown')
    bs          = {'Bullish': 20, 'Sideways': 10, 'Bearish': 0}.get(nifty_trend, 10)
    vix         = market_decision.get('vix')
    vs          = 5
    if vix:
        vs = 0 if vix > 22 else (3 if vix > 17 else 10)
    return min(100, ts + bs + vs)


# ── setup-level heuristics ─────────────────────────────────────────────────

_SETUP_HOLDING = {
    'Volume Breakout':       '7–15 days',
    'Trend Continuation':    '10–20 days',
    'First Pullback to EMA': '5–10 days',
    'Momentum Swing':        '5–12 days',
}
_SETUP_PROB = {
    'Volume Breakout':       60,
    'Trend Continuation':    58,
    'First Pullback to EMA': 65,
    'Momentum Swing':        55,
}


# ── core synthesis ──────────────────────────────────────────────────────────

def get_todays_plan(market_decision, capital_alloc, open_trades, exit_results,
                    opportunities, drawdown_stats, journal_stats, breadth_data=None,
                    vivek_action=None):
    """
    Synthesise all morning data into the 7-answer TODAY'S PLAN dict.
    Pure function — no I/O, no network.

    vivek_action: optional dict from phase9_morning_section.get_vivek_primary_action().
        When supplied it overrides the Overall Action label:
        - action='TRADE'  → shows VIVEK CONFIRMED_BUY alongside market signal
        - action='WAIT', reason='stale_data' → ⚠ DATA STALE warning
        - action='WAIT'   → ⏸ WAIT — NO VIVEK ENTRY TODAY
    """
    regime     = market_decision.get('regime', 'UNKNOWN')
    action     = market_decision.get('action', 'CAUTIOUS')
    alert      = drawdown_stats.get('alert_level', 'NORMAL')
    deploy_pct = market_decision.get('capital_deploy_pct', 0)
    deploy_amt = capital_alloc.get('max_capital_to_deploy', 0)
    max_trades = capital_alloc.get('max_new_trades', 0)
    cash       = capital_alloc.get('cash_available', 0)
    open_count = len(open_trades)
    conf       = _conf_pct(market_decision, breadth_data)

    top_opp   = opportunities[0] if opportunities else None
    top_sym   = top_opp['symbol'] if top_opp else None
    top_score = top_opp.get('score', 0) if top_opp else 0

    review_needed = [
        r['trade']['symbol']
        for r in (exit_results or [])
        if r.get('verdict') in ('EXIT NOW', 'WATCH')
    ]

    avoid_rules = _derive_avoid_rules(market_decision, opportunities, open_trades)

    if alert == 'STOP_TRADING' or max_trades == 0:
        overall_action = '&#128680; Do NOT trade today'
        action_color   = '#c0392b'
        action_bg      = '#fdf0f0'
    elif action == 'AVOID':
        overall_action = '&#128308; Stay Defensive'
        action_color   = '#e74c3c'
        action_bg      = '#fdf0f0'
    elif action == 'CAUTIOUS':
        overall_action = '&#9888; Trade Selectively'
        action_color   = '#e67e22'
        action_bg      = '#fef9ec'
    else:
        overall_action = '&#10004; Deploy Capital'
        action_color   = '#27ae60'
        action_bg      = '#f0faf3'

    # ── VIVEK override (must come after market signal, can only tighten) ──────
    # VIVEK is the primary trading engine. If it has no confirmed entry today,
    # the Overall Action reflects that — regardless of OUR market regime.
    if vivek_action:
        va = vivek_action.get('action', 'WAIT')
        reason = vivek_action.get('reason', '')
        if va == 'WAIT':
            if reason == 'stale_data':
                overall_action = '&#9888;&#65039; DATA STALE — verify before trading'
                action_color   = '#e67e22'
                action_bg      = '#fef9ec'
            else:
                overall_action = '&#9208;&#65039; WAIT — NO VIVEK ENTRY TODAY'
                action_color   = '#7f8c8d'
                action_bg      = '#f8f9fa'
        elif va == 'TRADE':
            syms = ', '.join(
                str(s.get('symbol', '')) for s in vivek_action.get('signals', [])
            ) or '?'
            overall_action = '&#9989; VIVEK CONFIRMED_BUY — {0}'.format(syms)
            action_color   = '#1a6e2e'
            action_bg      = '#d4edda'

    nifty_price = market_decision.get('nifty_price')
    vix         = market_decision.get('vix')
    vix_label   = market_decision.get('vix_label', '')

    return {
        'regime':         regime,
        'regime_icon':    _regime_icon(regime),
        'regime_color':   _regime_color(regime),
        'conf_pct':       conf,
        'deploy_amt':     deploy_amt,
        'deploy_pct':     deploy_pct,
        'max_trades':     max_trades,
        'top_sym':        top_sym,
        'top_stars':      _stars(top_score) if top_opp else '',
        'top_score':      top_score,
        'review_needed':  review_needed,
        'avoid_rules':    avoid_rules,
        'cash':           cash,
        'open_count':     open_count,
        'overall_action': overall_action,
        'action_color':   action_color,
        'action_bg':      action_bg,
        'nifty_price':    nifty_price,
        'vix':            vix,
        'vix_label':      vix_label,
    }


def _derive_avoid_rules(market_decision, opportunities, open_trades):
    rules = []
    regime = market_decision.get('regime', 'UNKNOWN')
    vix    = market_decision.get('vix')

    if regime == 'BEAR':
        rules.append('New longs in lagging sectors — trend is working against them')
    if vix and vix > 17:
        rules.append(f'Wide-stop setups — VIX {vix:.0f} amplifies intraday swings beyond your stop')

    high_rsi = [o['symbol'] for o in (opportunities or [])[:5] if o.get('rsi', 0) > 68]
    if high_rsi:
        rules.append(f"Chasing {', '.join(high_rsi[:2])} — RSI extended, gap-down risk elevated")

    low_vol = [o['symbol'] for o in (opportunities or [])[:5] if o.get('vol_ratio', 0) < 1.3]
    if low_vol:
        rules.append('Low-volume breakouts — smart money absent, conviction missing')

    rules.append('Late entries after gap-ups of more than 3% from entry zone')
    rules.append('Averaging down on any losing position')
    return rules[:4]


def get_risk_warnings(market_decision, open_trades, opportunities, portfolio_health, breadth_data):
    """Return list of (severity, message) tuples. severity: 'HIGH' | 'MEDIUM' | 'LOW'."""
    warnings = []
    vix = market_decision.get('vix')
    if vix and vix > 22:
        warnings.append(('HIGH', f'India VIX {vix:.1f} — extreme fear. Wide gaps and slippage likely. Avoid new entries today.'))
    elif vix and vix > 17:
        warnings.append(('MEDIUM', f'India VIX {vix:.1f} elevated — size down; intraday swings may hit stops early.'))

    regime = market_decision.get('regime', 'UNKNOWN')
    if regime == 'BEAR':
        warnings.append(('HIGH', 'Market in BEAR regime — new long entries carry elevated risk of trending against you immediately.'))
    elif regime == 'SIDEWAYS':
        warnings.append(('MEDIUM', 'Market is SIDEWAYS — false breakouts are common. Wait for confirmed moves before entering.'))

    if breadth_data:
        nifty_trend = breadth_data.get('nifty_trend', '')
        if nifty_trend == 'Bearish':
            warnings.append(('MEDIUM', 'Market breadth weak — fewer stocks are advancing. Any rally likely has narrow participation.'))

    if portfolio_health:
        heat = portfolio_health.get('portfolio_heat', 'COOL')
        if heat == 'HOT':
            warnings.append(('HIGH', 'Portfolio overexposed — adding another position significantly increases correlation risk.'))
        elif heat == 'WARM':
            warnings.append(('MEDIUM', 'Portfolio moderately concentrated — prefer smaller size on any new entry today.'))
        conc = portfolio_health.get('sector_concentration', '')
        if conc and 'None' not in conc:
            warnings.append(('MEDIUM', f'Sector concentration: {conc}. A sector-wide event could hit multiple positions at once.'))
        corr = portfolio_health.get('correlation_warning')
        if corr:
            warnings.append(('HIGH', corr))

    for o in (opportunities or [])[:5]:
        rr  = o.get('rr_ratio', 0)
        rsi = o.get('rsi', 0)
        if rr and rr < 1.5:
            warnings.append(('MEDIUM', f'{o["symbol"]}: R:R only {rr:.1f}:1 — marginal setup. Skip unless entry is exactly at zone low.'))
        if rsi > 72:
            warnings.append(('LOW', f'{o["symbol"]}: RSI {rsi:.0f} — overbought territory; profit-booking can cause sharp reversal.'))

    for t in open_trades:
        entry = float(t.get('entry_price', 0) or 0)
        stop  = float(t.get('stop_loss', 0) or 0)
        sym   = t.get('symbol', '')
        if entry and stop and entry > stop:
            stop_dist = (entry - stop) / entry * 100
            if stop_dist > 8:
                warnings.append(('MEDIUM', f'{sym}: Stop is {stop_dist:.1f}% below entry — risk per share is high if stop is hit.'))

    return warnings[:8]


def build_position_data(exit_results):
    """Enrich exit_results dicts with R-multiple, suggested action, reason."""
    result = []
    for r in (exit_results or []):
        trade     = r.get('trade', {})
        entry     = float(trade.get('entry_price', 0) or 0)
        stop      = float(trade.get('stop_loss', 0) or 0)
        price     = float(r.get('price') or entry)
        shares    = int(trade.get('shares', 0) or 0)
        verdict   = r.get('verdict', 'HOLD')
        days      = int(r.get('days_held', 0) or 0)
        pnl_pct   = float(r.get('unrealised_pct', 0) or 0)
        t1_dist   = r.get('t1_dist_pct')
        stop_dist = float(r.get('stop_dist_pct', 0) or 0)
        pnl       = float(r.get('unrealised_pnl', 0) or 0)

        risk_per_unit = max(0.01, entry - stop)
        r_multiple    = round((price - entry) / risk_per_unit, 2) if entry else 0.0

        exit_sigs  = r.get('exit_signals', []) or []
        watch_sigs = r.get('watch_signals', []) or []

        if verdict == 'EXIT NOW' or any('stop' in str(s).lower() for s in exit_sigs):
            action    = 'EXIT NOW'
            act_color = '#c0392b'
            reason    = str(exit_sigs[0]) if exit_sigs else 'Stop hit or trend broken — exit to protect capital'
        elif t1_dist is not None and t1_dist < 2:
            action    = 'REDUCE'
            act_color = '#e67e22'
            reason    = f'Within {t1_dist:.1f}% of Target 1 — consider selling half to lock in gains'
        elif verdict == 'WATCH':
            action    = 'EXIT WATCH'
            act_color = '#e67e22'
            reason    = str(watch_sigs[0]) if watch_sigs else 'Approaching key level — set a tighter mental stop'
        elif pnl_pct > 8 and t1_dist is not None and t1_dist < 5:
            action    = 'REDUCE'
            act_color = '#e67e22'
            reason    = f'Up {pnl_pct:.1f}% and near T1 — lock in 50% gains; let rest run'
        elif days > 20 and pnl_pct < 1:
            action    = 'EXIT WATCH'
            act_color = '#e67e22'
            reason    = f'{days} days held with only {pnl_pct:.1f}% gain — time decay eroding your edge'
        elif r_multiple >= 2.0:
            action    = 'HOLD'
            act_color = '#2980b9'
            reason    = f'+{r_multiple:.1f}R reached — trail stop to breakeven+; let profits run'
        else:
            action    = 'HOLD'
            act_color = '#27ae60'
            reason    = 'Trade is on track — hold per original plan'

        result.append({
            'symbol':        trade.get('symbol', '—'),
            'entry':         entry,
            'stop':          stop,
            'price':         price,
            'shares':        shares,
            'pnl':           pnl,
            'pnl_pct':       pnl_pct,
            'days_held':     days,
            'r_multiple':    r_multiple,
            'trailing_stop': r.get('trailing_stop'),
            'stop_dist_pct': stop_dist,
            't1_dist_pct':   t1_dist,
            'action':        action,
            'action_color':  act_color,
            'reason':        reason,
        })
    return result


# ── HTML formatters ────────────────────────────────────────────────────────

def _dark_tile(label, value, note='', value_color='white'):
    note_html = (f'<div style="font-size:10px;opacity:0.5;margin-top:3px">{note}</div>'
                 if note else '')
    return (
        f'<div style="flex:1;min-width:130px;background:rgba(255,255,255,0.09);'
        f'border-radius:8px;padding:12px 14px">'
        f'<div style="font-size:10px;text-transform:uppercase;opacity:0.6;'
        f'letter-spacing:0.8px;margin-bottom:6px">{label}</div>'
        f'<div style="font-size:17px;font-weight:bold;color:{value_color}">{value}</div>'
        f'{note_html}'
        f'</div>'
    )


def format_plan_html(plan):
    """Section 1 — TODAY'S PLAN highlighted dashboard. Must be the first section."""
    conf       = plan['conf_pct']
    conf_color = '#27ae60' if conf >= 65 else ('#f39c12' if conf >= 40 else '#e74c3c')

    if plan['review_needed']:
        review_html = ''.join(
            f'<span style="display:block;font-weight:bold;color:#e74c3c;margin-bottom:2px">'
            f'&#9888; {_h.escape(s)}</span>'
            for s in plan['review_needed']
        )
    else:
        review_html = '<span style="color:#27ae60">All stable &#10003;</span>'

    avoid_html = ''.join(
        f'<li style="margin-bottom:3px">{_h.escape(r)}</li>'
        for r in plan['avoid_rules']
    )

    if plan['top_sym']:
        top_html = (f'<span style="font-weight:bold">{_h.escape(plan["top_sym"])}</span>'
                    f' <span style="color:#f39c12">{plan["top_stars"]}</span>')
    else:
        top_html = '<span style="opacity:0.6">None qualifying today</span>'

    return f"""
    <div style="background:linear-gradient(135deg,#1a252f 0%,#2c3e50 100%);color:white;
                padding:24px;margin-top:2px;border-radius:4px">
      <div style="font-size:11px;text-transform:uppercase;letter-spacing:2px;opacity:0.6;
                  margin-bottom:14px">&#9632; Today&#8217;s Plan &#8212; What to do this morning</div>

      <div style="display:flex;flex-wrap:wrap;gap:10px;margin-bottom:12px">
        {_dark_tile('Market', f'{plan["regime_icon"]} {plan["regime"]}', value_color=plan["regime_color"])}
        {_dark_tile('Confidence', f'{conf}%', value_color=conf_color)}
        {_dark_tile('Deploy Today', f'&#8377;{plan["deploy_amt"]:,} ({plan["deploy_pct"]}%)')}
        {_dark_tile('Max New Trades', str(plan["max_trades"]))}
        {_dark_tile('Cash Available', f'&#8377;{plan["cash"]:,}')}
        {_dark_tile('Open / Max', f'{plan["open_count"]} / 5')}
        {_dark_tile('Nifty', f'&#8377;{plan["nifty_price"]:,.0f}' if plan["nifty_price"] else '&#8212;')}
        {_dark_tile('VIX', f'{plan["vix"]:.1f} {plan["vix_label"]}' if plan["vix"] else '&#8212;')}
      </div>

      <div style="display:flex;flex-wrap:wrap;gap:10px;margin-bottom:16px">
        <div style="flex:1;min-width:150px;background:rgba(255,255,255,0.09);border-radius:8px;padding:12px 14px">
          <div style="font-size:10px;text-transform:uppercase;opacity:0.6;letter-spacing:0.8px;margin-bottom:6px">Highest Conviction</div>
          <div style="font-size:14px">{top_html}</div>
        </div>
        <div style="flex:1;min-width:150px;background:rgba(255,255,255,0.09);border-radius:8px;padding:12px 14px">
          <div style="font-size:10px;text-transform:uppercase;opacity:0.6;letter-spacing:0.8px;margin-bottom:6px">Review Holdings</div>
          <div style="font-size:13px;line-height:1.5">{review_html}</div>
        </div>
        <div style="flex:2;min-width:220px;background:rgba(255,255,255,0.09);border-radius:8px;padding:12px 14px">
          <div style="font-size:10px;text-transform:uppercase;opacity:0.6;letter-spacing:0.8px;margin-bottom:6px">Avoid Today</div>
          <ul style="margin:0;padding-left:16px;font-size:12px;opacity:0.85;line-height:1.7">{avoid_html}</ul>
        </div>
      </div>

      <div style="background:{plan["action_bg"]};border-radius:8px;padding:14px 18px;
                  display:flex;align-items:center;gap:16px">
        <div style="font-size:10px;text-transform:uppercase;color:#7f8c8d;letter-spacing:1px;min-width:90px">Overall Action</div>
        <div style="font-size:20px;font-weight:bold;color:{plan["action_color"]}">{plan["overall_action"]}</div>
      </div>
    </div>"""


def format_portfolio_health_html(portfolio_health, drawdown_stats, journal_stats, capital_alloc):
    """Section 2 — Portfolio Health with progress bars."""
    if not portfolio_health:
        return ''

    heat       = portfolio_health.get('portfolio_heat', 'COOL')
    heat_color = {'COOL': '#27ae60', 'WARM': '#f39c12', 'HOT': '#e74c3c'}.get(heat, '#7f8c8d')
    div_score  = portfolio_health.get('diversification_score', 0)
    conc       = portfolio_health.get('sector_concentration', '—')
    corr       = portfolio_health.get('correlation_warning')

    cash_pct  = capital_alloc.get('cash_pct', 0)
    deployed  = capital_alloc.get('deployed_approx', 0)
    cash      = capital_alloc.get('cash_available', 0)

    dd_pct     = drawdown_stats.get('drawdown_pct', 0)
    dd_color   = '#27ae60' if dd_pct < 3 else ('#f39c12' if dd_pct < 6 else '#e74c3c')

    total_pnl  = journal_stats.get('total_pnl', 0)
    win_rate   = journal_stats.get('win_rate', 0)
    pf         = journal_stats.get('profit_factor', 0)
    pnl_col    = '#27ae60' if total_pnl >= 0 else '#e74c3c'
    pnl_sign   = '+' if total_pnl >= 0 else ''
    pf_s       = f"{pf:.2f}" if pf != float('inf') else '&#8734;'
    pf_color   = '#27ae60' if pf >= 1.5 else ('#f39c12' if pf >= 1 else '#e74c3c')

    exp_r      = journal_stats.get('expectancy_r')
    eff_risk   = drawdown_stats.get('effective_risk', _MAX_RISK)
    exp_s      = (f'&#8377;{exp_r * eff_risk:,.0f}' if exp_r is not None else '&#8212;')

    sectors       = portfolio_health.get('sector_allocation', {})
    sector_chips  = ''.join(
        f'<span style="display:inline-block;margin:3px;padding:3px 10px;'
        f'background:#f0f7ff;border-radius:12px;font-size:11px;color:#2980b9">'
        f'{_h.escape(s)}&nbsp;<strong>{n}</strong></span>'
        for s, n in sorted(sectors.items(), key=lambda x: x[1], reverse=True)
    )
    corr_html = (
        f'<div style="font-size:12px;color:#e74c3c;margin-top:8px">&#9888; {_h.escape(corr)}</div>'
        if corr else ''
    )

    def _stat_tile(label, value, color='#2c3e50', bar_pct=None, bar_color=None):
        bar_html = ''
        if bar_pct is not None:
            bc = bar_color or color
            bar_html = (f'<div style="background:#e9ecef;border-radius:3px;height:4px;margin-top:5px">'
                        f'<div style="background:{bc};height:4px;border-radius:3px;width:{min(100,bar_pct):.0f}%"></div>'
                        f'</div>')
        return (
            f'<div style="flex:1;min-width:100px;background:#f8f9fa;border-radius:6px;'
            f'padding:10px 12px;text-align:center">'
            f'<div style="font-size:10px;text-transform:uppercase;color:#7f8c8d;'
            f'letter-spacing:0.6px;margin-bottom:4px">{label}</div>'
            f'<div style="font-size:17px;font-weight:bold;color:{color}">{value}</div>'
            f'{bar_html}</div>'
        )

    return f"""
    <div style="background:white;padding:20px;margin-top:2px">
      <h3 style="margin:0 0 16px;color:#2c3e50">&#128200; Portfolio Health</h3>
      <div style="display:flex;flex-wrap:wrap;gap:8px;margin-bottom:16px">
        {_stat_tile('Capital', f'&#8377;{CAPITAL:,}')}
        {_stat_tile('Cash', f'&#8377;{cash:,}', '#27ae60', cash_pct, '#27ae60')}
        {_stat_tile('Deployed', f'&#8377;{deployed:,}', '#2980b9', 100-cash_pct, '#2980b9')}
        {_stat_tile('Drawdown', f'{dd_pct:.1f}%', dd_color, dd_pct * 10, dd_color)}
        {_stat_tile('Win Rate', f'{win_rate:.0f}%', '#27ae60' if win_rate >= 50 else '#e74c3c', win_rate, '#27ae60' if win_rate >= 50 else '#e74c3c')}
        {_stat_tile('Realised P&amp;L', f'{pnl_sign}&#8377;{abs(total_pnl):,.0f}', pnl_col)}
        {_stat_tile('Profit Factor', pf_s, pf_color)}
        {_stat_tile('Expectancy', exp_s)}
      </div>
      <div style="margin-bottom:12px">
        <div style="font-size:11px;text-transform:uppercase;color:#7f8c8d;letter-spacing:0.6px;margin-bottom:6px">Sector Exposure</div>
        {sector_chips if sector_chips else '<span style="font-size:12px;color:#7f8c8d">No positions</span>'}
        {corr_html}
      </div>
      <div style="display:flex;align-items:center;flex-wrap:wrap;gap:16px;padding:10px 14px;background:#f8f9fa;border-radius:6px">
        <div>
          <span style="font-size:11px;color:#7f8c8d;text-transform:uppercase;letter-spacing:0.6px">Portfolio Heat: </span>
          <span style="font-weight:bold;color:{heat_color}">{heat}</span>
        </div>
        <div style="font-size:12px;color:#7f8c8d">
          Diversification: <strong style="color:#2c3e50">{div_score}/100</strong>
        </div>
        <div style="font-size:12px;color:#7f8c8d">
          Top concentration: <strong>{_h.escape(str(conc))}</strong>
        </div>
      </div>
    </div>"""


def format_positions_html(position_data):
    """Section 3 — Open Positions with R-multiple, trailing stop, suggested action."""
    if not position_data:
        return """
        <div style="background:white;padding:20px;margin-top:2px">
          <h3 style="margin:0 0 12px;color:#2c3e50">&#128680; Open Positions</h3>
          <p style="color:#27ae60;font-size:13px">&#10003; No open trades &#8212; full capital available for new setups.</p>
        </div>"""

    cards = ''
    for p in position_data:
        pnl     = p['pnl']
        pnl_pct = p['pnl_pct']
        pnl_col = '#27ae60' if pnl >= 0 else '#e74c3c'
        pnl_s   = f"{'+'if pnl>=0 else ''}&#8377;{abs(pnl):,.0f} ({pnl_pct:+.1f}%)"
        rm      = p['r_multiple']
        rm_s    = f"{rm:+.1f}R"
        rm_col  = '#27ae60' if rm > 0 else '#e74c3c'
        trail_s = f"&#8377;{p['trailing_stop']:.2f}" if p['trailing_stop'] else '&#8212;'
        t1_s    = f"{p['t1_dist_pct']:.1f}% away" if p['t1_dist_pct'] is not None else '&#8212;'
        stop_s  = f"{p['stop_dist_pct']:.1f}% away"

        b_col = {'EXIT NOW': '#e74c3c', 'REDUCE': '#e67e22', 'EXIT WATCH': '#e67e22'}.get(
            p['action'], '#dee2e6')

        cards += f"""
        <div style="border:1px solid {b_col};border-left:4px solid {b_col};
                    border-radius:8px;padding:14px 16px;margin-bottom:10px">
          <div style="display:flex;justify-content:space-between;align-items:center;
                      flex-wrap:wrap;gap:8px;margin-bottom:10px">
            <div>
              <span style="font-size:16px;font-weight:bold;color:#2c3e50">{_h.escape(p['symbol'])}</span>
              <span style="font-size:12px;color:#7f8c8d;margin-left:8px">
                entry &#8377;{p['entry']:.2f} &#124; {p['days_held']}d held
              </span>
            </div>
            <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap">
              <span style="font-size:14px;font-weight:bold;color:{pnl_col}">{pnl_s}</span>
              <span style="font-size:13px;font-weight:bold;color:{rm_col}">{rm_s}</span>
              <span style="padding:4px 12px;background:{p['action_color']};color:white;
                           border-radius:12px;font-size:12px;font-weight:bold">{p['action']}</span>
            </div>
          </div>
          <div style="display:flex;flex-wrap:wrap;gap:6px;margin-bottom:8px">
            <div style="flex:1;min-width:100px;background:#fdf0f0;border-radius:5px;padding:7px 10px">
              <div style="font-size:10px;color:#7f8c8d;text-transform:uppercase;margin-bottom:2px">To Stop</div>
              <div style="font-size:13px;font-weight:bold;color:#e74c3c">{stop_s}</div>
            </div>
            <div style="flex:1;min-width:100px;background:#f0f7ff;border-radius:5px;padding:7px 10px">
              <div style="font-size:10px;color:#7f8c8d;text-transform:uppercase;margin-bottom:2px">To T1</div>
              <div style="font-size:13px;font-weight:bold;color:#2980b9">{t1_s}</div>
            </div>
            <div style="flex:1;min-width:100px;background:#f8f9fa;border-radius:5px;padding:7px 10px">
              <div style="font-size:10px;color:#7f8c8d;text-transform:uppercase;margin-bottom:2px">Trailing Stop</div>
              <div style="font-size:13px;font-weight:bold;color:#2c3e50">{trail_s}</div>
            </div>
            <div style="flex:1;min-width:100px;background:#f8f9fa;border-radius:5px;padding:7px 10px">
              <div style="font-size:10px;color:#7f8c8d;text-transform:uppercase;margin-bottom:2px">R-Multiple</div>
              <div style="font-size:13px;font-weight:bold;color:{rm_col}">{rm_s}</div>
            </div>
          </div>
          <div style="font-size:12px;color:#555;background:#f8f9fa;padding:8px 10px;border-radius:5px">
            &#128161; {_h.escape(p['reason'])}
          </div>
        </div>"""

    return f"""
    <div style="background:white;padding:20px;margin-top:2px">
      <h3 style="margin:0 0 12px;color:#2c3e50">&#128680; Open Positions ({len(position_data)})</h3>
      {cards}
    </div>"""


def format_opportunities_html(opportunities, n=5, our_is_research=False):
    """Section 5 — Today's Best Opportunities (or OUR Research when VIVEK has no entry).

    our_is_research=True: relabels section as 'OUR RESEARCH — NOT ACTIONABLE' and
    adds a warning that these are shadow signals, not VIVEK-approved entries.
    """
    shown  = (opportunities or [])[:n]
    total  = len(opportunities) if opportunities else 0

    section_title = (
        '&#128300; OUR RESEARCH &#8212; NOT ACTIONABLE'
        if our_is_research else
        '&#127919; Today&#8217;s Best Opportunities'
    )
    research_warning = ''
    if our_is_research:
        research_warning = """
          <div style="background:#fff3cd;border-left:4px solid #e67e22;border-radius:4px;
                      padding:10px 14px;margin-bottom:12px;font-size:13px;color:#856404">
            &#9888; These are <strong>OUR SHADOW signals only</strong>.
            VIVEK has no CONFIRMED_BUY today.
            Do <strong>not</strong> use these as trade entries.
            OUR is in research/shadow mode &#8212; not the primary trading engine.
          </div>"""

    if not shown:
        return f"""
        <div style="background:white;padding:20px;margin-top:2px">
          <h3 style="margin:0 0 12px;color:#2c3e50">{section_title}</h3>
          {research_warning}
          <p style="color:#7f8c8d;font-style:italic">No qualifying setups this morning. Check the NSE Screener for full universe.</p>
        </div>"""

    rows = ''
    for i, o in enumerate(shown, 1):
        score    = int(o.get('score', 0) or 0)
        sym      = _h.escape(o.get('symbol', ''))
        setup    = _h.escape(o.get('setup_type', ''))
        ez_lo    = float(o.get('entry_zone_low',  0) or 0)
        ez_hi    = float(o.get('entry_zone_high', 0) or 0)
        stop_px  = float(o.get('stop', 0) or 0)
        t1       = float(o.get('target_1', 0) or 0)
        rr       = float(o.get('rr_ratio', 0) or 0)
        shares   = int(o.get('position_size', 0) or 0)
        pos_val  = float(o.get('position_value', 0) or 0)

        risk_per_unit = max(0.01, ez_lo - stop_px) if ez_lo > stop_px else 0.01
        alloc_pct     = (pos_val / CAPITAL * 100) if CAPITAL and pos_val else 0
        alloc_color   = '#e74c3c' if alloc_pct > 40 else '#27ae60'

        hold_s = _SETUP_HOLDING.get(o.get('setup_type', ''), '5–15 days')

        base_prob = _SETUP_PROB.get(o.get('setup_type', ''), 55)
        if score >= 80:  base_prob = min(75, base_prob + 5)
        elif score < 65: base_prob = max(45, base_prob - 5)
        prob_color = '#27ae60' if base_prob >= 60 else '#f39c12'

        score_color = '#27ae60' if score >= 80 else ('#f39c12' if score >= 70 else '#e74c3c')

        # Pattern cell — shows primary detected chart pattern if available
        chart_pats = o.get('chart_patterns', [])
        primary_pat = next((r for r in chart_pats if r.detected), None)
        if primary_pat:
            q_color  = '#27ae60' if primary_pat.pattern_quality >= 70 else '#f39c12'
            pat_cell = (f'<span style="color:{q_color};font-weight:bold">{primary_pat.NAME}</span>'
                        f'<span style="color:#7f8c8d;font-size:10px"> {primary_pat.pattern_quality}%</span>')
        else:
            pat_cell = '<span style="color:#bbb">&#8212;</span>'

        rows += f"""
        <tr style="border-bottom:1px solid #f0f0f0">
          <td style="padding:10px 8px;font-weight:bold;color:#2c3e50;white-space:nowrap">
            <span style="font-size:11px;color:#7f8c8d">#{i}</span>&nbsp;{sym}
          </td>
          <td style="padding:10px 8px;font-size:12px;color:#7f8c8d">{setup}</td>
          <td style="padding:10px 8px;font-weight:bold;color:{score_color}">{score}</td>
          <td style="padding:10px 8px;font-size:12px;white-space:nowrap">{pat_cell}</td>
          <td style="padding:10px 8px;font-size:12px;color:#27ae60;white-space:nowrap">
            &#8377;{ez_lo:.0f}&#8211;{ez_hi:.0f}
          </td>
          <td style="padding:10px 8px;font-size:12px;color:#e74c3c">&#8377;{stop_px:.2f}</td>
          <td style="padding:10px 8px;font-size:12px;color:#2980b9">&#8377;{t1:.2f}</td>
          <td style="padding:10px 8px;font-size:12px;color:#e67e22">{rr:.1f}:1</td>
          <td style="padding:10px 8px;font-size:12px;color:#8e44ad;white-space:nowrap">
            {shares} sh &nbsp;&#8377;{pos_val:,.0f}
            <span style="color:{alloc_color};font-size:10px">&nbsp;{alloc_pct:.0f}%</span>
          </td>
          <td style="padding:10px 8px;font-size:11px;color:{prob_color}">{base_prob}% &nbsp;{_h.escape(hold_s)}</td>
        </tr>"""

    footnote = (f'<div style="font-size:11px;color:#7f8c8d;margin-top:8px">'
                f'Showing top {len(shown)} of {total} qualifying setups. '
                f'Full analysis with indicators, sector breakdown, and IPO data → <em>NSE Screener email</em>.'
                f'</div>') if total > len(shown) else ''

    return f"""
    <div style="background:white;padding:20px;margin-top:2px">
      <h3 style="margin:0 0 12px;color:#2c3e50">{section_title}</h3>
      {research_warning}
      <div style="overflow-x:auto">
        <table style="width:100%;border-collapse:collapse;font-size:13px">
          <thead>
            <tr style="background:#f8f9fa;border-bottom:2px solid #dee2e6">
              <th style="padding:8px;text-align:left;color:#7f8c8d;font-weight:normal;font-size:11px;text-transform:uppercase">Symbol</th>
              <th style="padding:8px;text-align:left;color:#7f8c8d;font-weight:normal;font-size:11px;text-transform:uppercase">Setup</th>
              <th style="padding:8px;text-align:left;color:#7f8c8d;font-weight:normal;font-size:11px;text-transform:uppercase">Score</th>
              <th style="padding:8px;text-align:left;color:#7f8c8d;font-weight:normal;font-size:11px;text-transform:uppercase">Pattern</th>
              <th style="padding:8px;text-align:left;color:#7f8c8d;font-weight:normal;font-size:11px;text-transform:uppercase">Entry Zone</th>
              <th style="padding:8px;text-align:left;color:#7f8c8d;font-weight:normal;font-size:11px;text-transform:uppercase">Stop</th>
              <th style="padding:8px;text-align:left;color:#7f8c8d;font-weight:normal;font-size:11px;text-transform:uppercase">T1</th>
              <th style="padding:8px;text-align:left;color:#7f8c8d;font-weight:normal;font-size:11px;text-transform:uppercase">R:R</th>
              <th style="padding:8px;text-align:left;color:#7f8c8d;font-weight:normal;font-size:11px;text-transform:uppercase">Qty / Capital</th>
              <th style="padding:8px;text-align:left;color:#7f8c8d;font-weight:normal;font-size:11px;text-transform:uppercase">Prob / Hold</th>
            </tr>
          </thead>
          <tbody>{rows}</tbody>
        </table>
      </div>
      {footnote}
    </div>"""


def format_capital_html(capital_alloc, market_decision):
    """Section 5 — Capital Deployment with regime-based explanation."""
    regime     = market_decision.get('regime', 'UNKNOWN')
    deploy_pct = market_decision.get('capital_deploy_pct', 0)
    reasons    = market_decision.get('deploy_reasons', [])
    max_cap    = capital_alloc.get('max_capital_to_deploy', 0)
    max_trades = capital_alloc.get('max_new_trades', 0)
    max_risk   = capital_alloc.get('max_risk_per_trade', 0)
    notes      = capital_alloc.get('notes', [])
    r_color    = _regime_color(regime)

    reasons_html = ''.join(
        f'<li style="margin-bottom:4px;color:#555">{_h.escape(str(r))}</li>'
        for r in reasons if r
    )
    notes_html = ''.join(
        f'<div style="padding:6px 10px;background:#fff3cd;border-radius:4px;'
        f'font-size:12px;color:#856404;margin-bottom:4px">&#9888; {_h.escape(str(n))}</div>'
        for n in notes if n
    )

    tiers = [('BEAR', 25, '#e74c3c'), ('SIDEWAYS', 50, '#f39c12'), ('BULL', 100, '#27ae60')]
    tier_blocks = ''
    for t_regime, t_pct, t_color in tiers:
        is_active = t_regime == regime
        opacity   = '' if is_active else 'opacity:0.35;'
        border    = f'border:2px solid {t_color}' if is_active else f'border:1px solid #dee2e6'
        cur_lbl   = f'<div style="font-size:10px;color:{t_color};margin-top:2px">&#9654; Active</div>' if is_active else ''
        tier_blocks += (
            f'<div style="flex:1;min-width:100px;{opacity}{border};border-radius:8px;'
            f'padding:12px;text-align:center">'
            f'<div style="font-size:11px;font-weight:bold;color:{t_color};text-transform:uppercase">{t_regime}</div>'
            f'<div style="font-size:22px;font-weight:bold;color:{t_color}">{t_pct}%</div>'
            f'{cur_lbl}</div>'
        )

    return f"""
    <div style="background:white;padding:20px;margin-top:2px">
      <h3 style="margin:0 0 14px;color:#2c3e50">&#128176; Capital Deployment</h3>
      <div style="display:flex;gap:10px;margin-bottom:16px;flex-wrap:wrap">{tier_blocks}</div>
      <div style="display:flex;flex-wrap:wrap;gap:8px;margin-bottom:14px">
        <div style="flex:1;min-width:110px;background:#f8f9fa;border-radius:6px;padding:10px 12px;text-align:center">
          <div style="font-size:10px;text-transform:uppercase;color:#7f8c8d;margin-bottom:4px">Max Deploy</div>
          <div style="font-size:16px;font-weight:bold;color:{r_color}">&#8377;{max_cap:,}</div>
        </div>
        <div style="flex:1;min-width:110px;background:#f8f9fa;border-radius:6px;padding:10px 12px;text-align:center">
          <div style="font-size:10px;text-transform:uppercase;color:#7f8c8d;margin-bottom:4px">Max Trades</div>
          <div style="font-size:16px;font-weight:bold;color:{r_color}">{max_trades}</div>
        </div>
        <div style="flex:1;min-width:110px;background:#f8f9fa;border-radius:6px;padding:10px 12px;text-align:center">
          <div style="font-size:10px;text-transform:uppercase;color:#7f8c8d;margin-bottom:4px">Risk / Trade</div>
          <div style="font-size:16px;font-weight:bold;color:#2c3e50">&#8377;{max_risk:,}</div>
        </div>
        <div style="flex:1;min-width:110px;background:#f8f9fa;border-radius:6px;padding:10px 12px;text-align:center">
          <div style="font-size:10px;text-transform:uppercase;color:#7f8c8d;margin-bottom:4px">Deploy %</div>
          <div style="font-size:16px;font-weight:bold;color:{r_color}">{deploy_pct}%</div>
        </div>
      </div>
      <div style="font-size:12px;color:#2c3e50;margin-bottom:10px">
        <strong>Why {deploy_pct}%?</strong>
        <ul style="margin:6px 0;padding-left:18px;line-height:1.6">{reasons_html}</ul>
      </div>
      {notes_html}
    </div>"""


def format_risk_warnings_html(warnings):
    """Section 6 — Only active risk warnings (empty list → clean section)."""
    if not warnings:
        return """
        <div style="background:white;padding:20px;margin-top:2px">
          <h3 style="margin:0 0 10px;color:#2c3e50">&#9888; Risk Warnings</h3>
          <p style="color:#27ae60;font-size:13px">&#10003; No active risk warnings today.</p>
        </div>"""

    sev_color = {'HIGH': '#e74c3c', 'MEDIUM': '#e67e22', 'LOW': '#f39c12'}
    sev_bg    = {'HIGH': '#fdf0f0', 'MEDIUM': '#fef9ec', 'LOW': '#fffef5'}
    sev_label = {'HIGH': '&#128308; HIGH', 'MEDIUM': '&#128992; MED', 'LOW': '&#128994; LOW'}

    items = ''
    for sev, msg in warnings:
        col = sev_color.get(sev, '#7f8c8d')
        bg  = sev_bg.get(sev, '#f8f9fa')
        lbl = sev_label.get(sev, sev)
        items += (
            f'<div style="display:flex;align-items:flex-start;gap:10px;padding:10px 14px;'
            f'background:{bg};border-left:3px solid {col};border-radius:0 6px 6px 0;margin-bottom:6px">'
            f'<span style="font-size:11px;font-weight:bold;color:{col};white-space:nowrap;padding-top:1px">{lbl}</span>'
            f'<span style="font-size:13px;color:#2c3e50">{_h.escape(msg)}</span>'
            f'</div>'
        )

    high_count = sum(1 for s, _ in warnings if s == 'HIGH')
    note_html  = (
        f'<span style="font-size:12px;color:#e74c3c;margin-left:10px;font-weight:normal">'
        f'{high_count} HIGH severity</span>'
    ) if high_count else ''

    return f"""
    <div style="background:white;padding:20px;margin-top:2px">
      <h3 style="margin:0 0 14px;color:#2c3e50">&#9888; Risk Warnings {note_html}</h3>
      {items}
    </div>"""


def format_checklist_html(plan):
    """Section 7 — Pre-trade checklist with 7 checkboxes."""
    top_sym = plan.get('top_sym', 'the opportunity')
    items = [
        'Market opens normally &#8212; no circuit breakers or trading halts',
        'No major news events in the first 30 minutes (RBI, Fed, election results, global crash)',
        f'{_h.escape(top_sym)} still inside the entry zone after 9:45 AM',
        'Volume is above average within the first 30 minutes of trading',
        'Position size verified &#8212; shares &#215; entry price within your budget',
        'Stop-loss order entered immediately after purchase executes',
        f'Risk confirmed &#8804; &#8377;{_MAX_RISK:,} per trade: (entry &#8722; stop) &#215; shares',
    ]
    items_html = ''.join(
        f'<div style="display:flex;align-items:flex-start;gap:10px;padding:8px 0;border-bottom:1px solid #f0f0f0">'
        f'<span style="font-size:18px;color:#dee2e6;margin-top:0px">&#9744;</span>'
        f'<span style="font-size:13px;color:#2c3e50;padding-top:2px">{txt}</span>'
        f'</div>'
        for txt in items
    )
    return f"""
    <div style="background:white;padding:20px;margin-top:2px">
      <h3 style="margin:0 0 14px;color:#2c3e50">&#9745; Pre-Trade Checklist</h3>
      {items_html}
      <p style="font-size:12px;color:#7f8c8d;margin:12px 0 0">
        Complete all 7 items before entering any trade. If any item fails &#8212; wait or skip the setup.
      </p>
    </div>"""


def format_coach_html(text):
    """Section 8 — AI Coach plain-English summary paragraph."""
    if not text:
        return ''
    return f"""
    <div style="background:white;padding:20px;margin-top:2px">
      <h3 style="margin:0 0 12px;color:#2c3e50">&#129302; AI Coach</h3>
      <div style="border-left:4px solid #2980b9;padding:14px 18px;
                  background:#f0f7ff;border-radius:0 8px 8px 0;
                  font-size:14px;color:#2c3e50;line-height:1.8">
        {_h.escape(text)}
      </div>
    </div>"""


def format_holdings_html(holdings_actions, holdings_meta=None):
    """Section 4.5 — Long-Term Holdings Review.

    holdings_actions: list of dicts from get_all_holdings_actions()
    holdings_meta:    dict  {SYMBOL: {'entry_price': float, 'entry_date': 'YYYY-MM-DD'}}
                      Pass None to skip gain% / days-held columns.
    """
    from datetime import date as _date

    if not holdings_actions:
        return ''

    _meta   = holdings_meta or {}
    _ACTION_COLOR = {
        'ADD':         '#27ae60',
        'HOLD':        '#2980b9',
        'WATCH':       '#f39c12',
        'REDUCE':      '#e67e22',
        'EXIT WATCH':  '#e74c3c',
        'EXIT NOW':    '#c0392b',
    }

    rows = ''
    for h in holdings_actions:
        sym       = _h.escape(h.get('symbol', ''))
        action    = h.get('action', 'HOLD').upper()
        price     = h.get('price')
        rsi       = h.get('rsi')
        ret_1m    = h.get('ret_1m')
        reason    = _h.escape(h.get('reason', ''))
        confidence= h.get('confidence', '')
        a_color   = _ACTION_COLOR.get(action, '#7f8c8d')

        price_s   = f'&#8377;{price:,.0f}' if price else '&#8212;'

        # Gain% and days held from holdings_meta
        meta      = _meta.get(h.get('symbol', ''), {})
        ep        = meta.get('entry_price', 0) or 0
        ed        = meta.get('entry_date', '')
        shares    = meta.get('shares')
        allocated = meta.get('allocated')

        if ep and price:
            gain_pct  = (price / ep - 1) * 100
            gain_s    = f'<span style="color:{"#27ae60" if gain_pct>=0 else "#e74c3c"}">{gain_pct:+.1f}%</span>'
        else:
            gain_s = '&#8212;'

        if ed:
            try:
                days_held = ((_date.today() - _date.fromisoformat(ed)).days)
                days_s    = f'{days_held}d'
            except ValueError:
                days_s = '&#8212;'
        else:
            days_s = '&#8212;'

        # 7% trailing stop from current price
        trail_s = f'&#8377;{price * 0.93:,.0f}' if price else '&#8212;'

        rsi_color = '#27ae60' if rsi and rsi < 70 else ('#e74c3c' if rsi and rsi > 70 else '#7f8c8d')
        rsi_s     = f'<span style="color:{rsi_color}">{rsi:.0f}</span>' if rsi else '&#8212;'
        ret_s     = (f'<span style="color:{"#27ae60" if ret_1m >= 0 else "#e74c3c"}">{ret_1m:+.1f}%</span>'
                     if ret_1m is not None else '&#8212;')

        # Current portfolio value for this holding
        cur_val = price * shares if price and shares else None
        val_s   = f'&#8377;{cur_val:,.0f}' if cur_val else '&#8212;'
        shares_s = str(shares) if shares else '&#8212;'

        rows += f"""
        <tr style="border-bottom:1px solid #f0f0f0">
          <td style="padding:10px 8px;font-weight:bold;color:#2c3e50">{sym}</td>
          <td style="padding:10px 8px">
            <span style="background:{a_color};color:white;padding:2px 8px;border-radius:4px;
                         font-size:11px;font-weight:bold;white-space:nowrap">{action}</span>
            <span style="font-size:10px;color:#7f8c8d;margin-left:4px">{confidence}</span>
          </td>
          <td style="padding:10px 8px;font-size:12px;color:#2c3e50">{price_s}</td>
          <td style="padding:10px 8px;font-size:12px">{gain_s}</td>
          <td style="padding:10px 8px;font-size:12px;color:#7f8c8d">{shares_s} sh / {val_s}</td>
          <td style="padding:10px 8px;font-size:12px;color:#7f8c8d">{days_s}</td>
          <td style="padding:10px 8px;font-size:12px;color:#e74c3c">{trail_s}</td>
          <td style="padding:10px 8px;font-size:12px">{rsi_s}</td>
          <td style="padding:10px 8px;font-size:12px">{ret_s}</td>
          <td style="padding:10px 8px;font-size:12px;color:#555;max-width:220px">{reason}</td>
        </tr>"""

    # Total current portfolio value
    total_val = sum(
        (h.get('price') or 0) * (_meta.get(h.get('symbol', ''), {}).get('shares') or 0)
        for h in holdings_actions
    )
    total_s   = f'&#8377;{total_val:,.0f}' if total_val else ''
    gain_line = ''
    if total_val:
        total_cost = sum(
            (_meta.get(h.get('symbol', ''), {}).get('entry_price') or 0)
            * (_meta.get(h.get('symbol', ''), {}).get('shares') or 0)
            for h in holdings_actions
        )
        if total_cost:
            overall_gain = (total_val / total_cost - 1) * 100
            gain_color   = '#27ae60' if overall_gain >= 0 else '#e74c3c'
            gain_line    = (f' &nbsp;&#8226;&nbsp; '
                            f'<span style="color:{gain_color};font-weight:bold">{overall_gain:+.1f}% overall</span>')

    return f"""
    <div style="background:white;padding:20px;margin-top:2px">
      <div style="display:flex;justify-content:space-between;align-items:baseline;margin-bottom:12px">
        <h3 style="margin:0;color:#2c3e50">&#128200; Holdings Review ({len(holdings_actions)} positions)</h3>
        <span style="font-size:13px;color:#2c3e50">Portfolio Value: <strong>{total_s}</strong>{gain_line}</span>
      </div>
      <div style="overflow-x:auto">
        <table style="width:100%;border-collapse:collapse;font-size:13px">
          <thead>
            <tr style="background:#f8f9fa;border-bottom:2px solid #dee2e6">
              <th style="padding:8px;text-align:left;color:#7f8c8d;font-weight:normal;font-size:11px;text-transform:uppercase">Symbol</th>
              <th style="padding:8px;text-align:left;color:#7f8c8d;font-weight:normal;font-size:11px;text-transform:uppercase">Action</th>
              <th style="padding:8px;text-align:left;color:#7f8c8d;font-weight:normal;font-size:11px;text-transform:uppercase">Price</th>
              <th style="padding:8px;text-align:left;color:#7f8c8d;font-weight:normal;font-size:11px;text-transform:uppercase">Gain%</th>
              <th style="padding:8px;text-align:left;color:#7f8c8d;font-weight:normal;font-size:11px;text-transform:uppercase">Position (3L)</th>
              <th style="padding:8px;text-align:left;color:#7f8c8d;font-weight:normal;font-size:11px;text-transform:uppercase">Held</th>
              <th style="padding:8px;text-align:left;color:#7f8c8d;font-weight:normal;font-size:11px;text-transform:uppercase">Trail Stop</th>
              <th style="padding:8px;text-align:left;color:#7f8c8d;font-weight:normal;font-size:11px;text-transform:uppercase">RSI</th>
              <th style="padding:8px;text-align:left;color:#7f8c8d;font-weight:normal;font-size:11px;text-transform:uppercase">1M Return</th>
              <th style="padding:8px;text-align:left;color:#7f8c8d;font-weight:normal;font-size:11px;text-transform:uppercase">Signal</th>
            </tr>
          </thead>
          <tbody>{rows}</tbody>
        </table>
      </div>
    </div>"""
