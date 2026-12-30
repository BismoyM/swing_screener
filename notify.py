"""
notify.py — runs the screener and sends top picks via Email + Telegram.
Called by crontab at 9 AM and 4 PM on weekdays.
"""

import subprocess
import sys
import os
import json
import urllib.request
import urllib.parse
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from datetime import datetime, timedelta, date

try:
    from config import SECTOR_MAP, WATCHLIST as _UNIVERSE
    _SYM_SECTOR = {sym: sec for sec, syms in SECTOR_MAP.items() for sym in syms}
    _UNIVERSE_SIZE = len(_UNIVERSE)
except ImportError:
    _SYM_SECTOR = {}
    _UNIVERSE_SIZE = 0

_QUAL_HISTORY_PATH = os.path.expanduser("~/screener_qual_history.json")

try:
    from ipo import get_ipo_data
except ImportError:
    get_ipo_data = None

try:
    from screener_in import fetch_batch as scr_fetch_batch
except ImportError:
    scr_fetch_batch = None

try:
    from credentials import BOT_TOKEN, CHAT_ID, SMTP_USER, SMTP_PASS, EMAIL_FROM, EMAIL_TO
except ImportError:
    raise SystemExit(
        "credentials.py not found.\n"
        "Copy credentials.py.example → credentials.py and fill in your values."
    )

HOLDINGS = [
    "PARAS",      # Paras Defence — optics, anti-drone
    "AZAD",       # Azad Engineering — aerospace precision
    "BSE",        # BSE Ltd — stock exchange
    "RADICO",     # Radico Khaitan — premium spirits
    "ANANTRAJ",   # Anant Raj — data centres + realty
    # COALINDIA exited 2026-08-03 at ~₹414, -₹50 loss
    # TITAN exited 2026-08-26 at ₹5,124, +₹131 (+2.63%)
    # HFCL exited 2026-10-21 at ₹274.15 (23 sh), +₹1,374.80 (+27.88%) — journal id 25
    # RELIANCE exited 2026-11-12 at ₹1,337.00 (98 sh @ ₹1,289.95), +₹4,610.90 gross (+3.65%) — journal id 27
    # NOTE: HINDCOPPER and TDPOWERSYS are also held at the broker but are tracked as
    # OPEN journal trades (ids 23, 24). Deployed capital = HOLDINGS_META + open journal
    # trades, so listing them here too would double-count them. Leave them out.
]

# Long-term portfolio alias — same list, used in email labelling and morning brief.
# Swing book (short-duration trades) is tracked separately in the journal DB.
LONG_TERM_HOLDINGS = HOLDINGS

# Real broker data — reconciled against the live broker holdings page on 2026-10-28.
# Exited: E2E (+23.2%), HEG (+12.2%), KSHINTL (+11.5%) on 2026-07-28 — +₹3,263 realized
# Exited: COALINDIA at stop on 2026-08-03 — -₹50 realized
# Exited: HFCL on 2026-10-21 at ₹274.15 — +₹1,374.80 realized (journal id 25)
# Exited: RELIANCE on 2026-11-12 at ₹1,337.00 — +₹4,610.90 realized gross (journal id 27)
# Long-term book invested: ₹1,34,485.00  |  5 holdings (2026-11-13, after the RELIANCE exit)
# Plus OPEN journal trades HINDCOPPER (₹23,822.48), TDPOWERSYS (44 @ ₹792.78 = ₹34,882.32) and CPPLUS
# (6 @ ₹4,280.03 = ₹25,680.18) — NOT listed
# here, see the note in HOLDINGS above. Broker grand total invested: ₹3,17,182.25.
HOLDINGS_META = {
    #            avg_price   first_buy      qty   invested (broker — exact from holdings page)
    "ANANTRAJ":  {"entry_price": 562.24,  "entry_date": "2026-07-09", "shares": 21,  "allocated": 11807.00},
    "AZAD":      {"entry_price": 2442.95, "entry_date": "2026-07-13", "shares": 2,   "allocated": 4885.90},
    # BSE exited 2026-11-23 at ₹3,967.20 (all 11 sh), +₹2,951.08 gross — journal id 28
    "PARAS":     {"entry_price": 1310.08, "entry_date": "2026-07-13", "shares": 25,  "allocated": 32752.00},
    "RADICO":    {"entry_price": 4032.00, "entry_date": "2026-02-11", "shares": 11,  "allocated": 44352.00},
    # RELIANCE exited 2026-11-12 at ₹1,337.00 (all 98 sh), +₹4,610.90 gross — journal id 27
    # COALINDIA exited 2026-08-03 at ~₹414 (stop hit), -₹50.34 loss
    # SBCL exited 2026-08-10 at ₹1,025.05 (+₹1,590.50, +18.4%), RSI 87 overbought
    # TITAN exited 2026-08-26 at ₹5,124.00 (1 sh @ ₹4,992.60, +₹131.40, +2.63%)
    # RELIANCE updated 2026-08-24: added 11 shares, new avg ₹1,296.76 (was 52@1294.15)
    # RELIANCE updated 2026-09-10: added 30 shares @ ₹1,288, new avg ₹1,293.93 (was 63@1296.76), shares 63→93
    #
    # Reconciled 2026-10-28 against the broker holdings page. entry_date is the date the
    # POSITION was first opened and is carried forward unchanged across top-ups; entry_price
    # and shares are the broker's current blended average, so they move when a position is
    # added to. Changes made in this pass:
    #   ANANTRAJ  20 @ 560.60  → 21 @ 562.24   (+1 sh; T1 settled)
    #   PARAS     10 @ 1226.80 → 25 @ 1310.08  (+15 sh added since July at ~₹1,365.60)
    #   RELIANCE  93 @ 1293.93 → 98 @ 1289.95  (+5 sh; T1 settled)
    #   BSE       avg 3698.91  → 3698.92       (broker rounding)
    #   HFCL      removed — fully exited 2026-10-21
}


def _star_rating(score: int) -> str:
    """Inline star rating — avoids circular import with report.py."""
    n = min(5, max(0, round(int(score) / 20)))
    return '★' * n + '☆' * (5 - n)


def _derive_setup_type(rsi_f, adx_f, vol_f):
    if rsi_f < 55 and adx_f > 20:
        return "First Pullback to EMA"
    if adx_f > 30:
        return "Trend Continuation"
    if vol_f >= 1.5:
        return "Volume Breakout"
    return "Momentum Swing"


def _derive_why_qualified(sym, rsi_f, adx_f, vol_f, rs_f):
    bullets = []
    rs_str = "outperforming" if rs_f >= 1.0 else "in line with"
    bullets.append(f"{sym} is {rs_str} Nifty ({rs_f:.2f}&#215; relative strength).")
    if rsi_f <= 65:
        bullets.append(f"RSI {rsi_f:.0f} is in the momentum zone &#8212; not overbought.")
    else:
        bullets.append(f"RSI {rsi_f:.0f} shows strong momentum &#8212; watch for overbought.")
    if adx_f >= 25:
        bullets.append(f"ADX {adx_f:.0f} confirms a strong trending move.")
    elif adx_f >= 20:
        bullets.append(f"ADX {adx_f:.0f} confirms trend direction.")
    if vol_f >= 1.5:
        bullets.append(f"Volume at {vol_f:.1f}&#215; average signals institutional participation.")
    return bullets[:3]


def _derive_why_fail(rsi_f, adx_f, vol_f, rs_f, stop_dist_pct, rr):
    risks = []
    if rsi_f > 62:
        risks.append(f"RSI {rsi_f:.0f} is elevated &#8212; any market weakness may trigger a sharp pullback.")
    if adx_f < 25:
        risks.append(f"ADX {adx_f:.0f} is weak; trend not confirmed &#8212; risk of a false breakout.")
    if vol_f < 1.3:
        risks.append(f"Volume only {vol_f:.1f}&#215; average &#8212; move may lack conviction.")
    if stop_dist_pct < 2.5:
        risks.append(f"Stop is tight at {stop_dist_pct:.1f}% &#8212; intraday noise could stop you out early.")
    if rr < 2.0:
        risks.append(f"R:R of {rr:.1f}:1 is marginal &#8212; wait for better entry if price dips.")
    if rs_f < 1.0:
        risks.append("Stock is underperforming Nifty &#8212; rotation risk if market weakens.")
    risks.append("If Nifty breaks key support, sector stocks tend to sell off in sympathy.")
    return risks[:2]


def _load_qual_history():
    """Load {date_str: count} dict, pruned to last 30 days."""
    try:
        with open(_QUAL_HISTORY_PATH) as f:
            data = json.load(f)
    except Exception:
        data = {}
    cutoff = (datetime.now() - timedelta(days=30)).strftime('%Y-%m-%d')
    return {k: v for k, v in data.items() if k >= cutoff}


def _save_qual_history(count):
    """Append today's count to the rolling history file."""
    history = _load_qual_history()
    history[datetime.now().strftime('%Y-%m-%d')] = count
    try:
        with open(_QUAL_HISTORY_PATH, 'w') as f:
            json.dump(history, f)
    except Exception:
        pass


def _qual_stats(history, today_count):
    """Return (yesterday, avg5, avg20, trend_label, trend_color, interpretation)."""
    today_str = datetime.now().strftime('%Y-%m-%d')
    past = {k: v for k, v in sorted(history.items()) if k < today_str}
    vals = list(past.values())

    yesterday  = past.get(
        (datetime.now() - timedelta(days=1)).strftime('%Y-%m-%d'),
        past[max(past)] if past else None
    )
    avg5  = round(sum(vals[-5:])  / len(vals[-5:]),  1) if len(vals) >= 5  else None
    avg20 = round(sum(vals[-20:]) / len(vals[-20:]), 1) if len(vals) >= 20 else None

    if avg5 is None:
        trend_label, trend_color = "Insufficient history", "#7f8c8d"
        interp = "Building baseline — need 5+ trading days of data."
    elif today_count > avg5 * 1.5:
        trend_label, trend_color = "&#8593; Rapidly expanding", "#27ae60"
        interp = "&#128994; Opportunity-rich market — significantly more setups than recent average."
    elif today_count > avg5 * 1.1:
        trend_label, trend_color = "&#8593; Expanding", "#27ae60"
        interp = "&#128994; Conditions improving — more setups qualifying than usual."
    elif today_count < avg5 * 0.5:
        trend_label, trend_color = "&#8595; Sharply contracting", "#e74c3c"
        interp = "&#128308; Very few quality setups today. Stay patient — the market is not cooperative."
    elif today_count < avg5 * 0.85:
        trend_label, trend_color = "&#8595; Contracting", "#e74c3c"
        interp = "&#128308; Fewer setups than usual. Be selective — only take highest-conviction entries."
    else:
        trend_label, trend_color = "&#8594; Stable", "#f39c12"
        interp = "&#128992; Normal opportunity set. Apply standard entry criteria."

    if today_count == 0:
        interp = "&#128308; No qualifying setups found today. Take a rest day."

    return yesterday, avg5, avg20, trend_label, trend_color, interp


def _build_scan_summary_html(universe_count, total_qualified, history):
    today_count = total_qualified
    rejected    = universe_count - today_count
    rate_pct    = round(today_count / universe_count * 100, 1) if universe_count else 0

    yesterday, avg5, avg20, trend_label, trend_color, interp = _qual_stats(history, today_count)

    yest_str = str(yesterday) if yesterday is not None else "&#8212;"
    chg      = today_count - yesterday if yesterday is not None else None
    chg_str  = (f'<span style="color:{"#27ae60" if chg >= 0 else "#e74c3c"}">{chg:+d}</span>'
                if chg is not None else "&#8212;")
    avg5_str  = f"{avg5}"  if avg5  is not None else "&#8212;"
    avg20_str = f"{avg20}" if avg20 is not None else "&#8212;"

    return f"""
    <div style="background:white;padding:20px;margin-top:2px">
      <h3 style="margin:0 0 14px;color:#2c3e50">&#128202; Market Scan Summary</h3>
      <div style="display:flex;flex-wrap:wrap;gap:8px;margin-bottom:14px">
        <div style="flex:1;min-width:100px;background:#f8f9fa;border-radius:6px;padding:10px 14px;text-align:center">
          <div style="font-size:10px;text-transform:uppercase;color:#7f8c8d;letter-spacing:0.6px">Universe</div>
          <div style="font-size:20px;font-weight:bold;color:#2c3e50">{universe_count}</div>
        </div>
        <div style="flex:1;min-width:100px;background:#f0faf3;border:1px solid #c3e6cb;border-radius:6px;padding:10px 14px;text-align:center">
          <div style="font-size:10px;text-transform:uppercase;color:#7f8c8d;letter-spacing:0.6px">Qualified</div>
          <div style="font-size:20px;font-weight:bold;color:#27ae60">{today_count}</div>
        </div>
        <div style="flex:1;min-width:100px;background:#fdf0f0;border:1px solid #f5c6cb;border-radius:6px;padding:10px 14px;text-align:center">
          <div style="font-size:10px;text-transform:uppercase;color:#7f8c8d;letter-spacing:0.6px">Rejected</div>
          <div style="font-size:20px;font-weight:bold;color:#e74c3c">{rejected}</div>
        </div>
        <div style="flex:1;min-width:100px;background:#f0f7ff;border:1px solid #b8daff;border-radius:6px;padding:10px 14px;text-align:center">
          <div style="font-size:10px;text-transform:uppercase;color:#7f8c8d;letter-spacing:0.6px">Rate</div>
          <div style="font-size:20px;font-weight:bold;color:#2980b9">{rate_pct}%</div>
        </div>
      </div>
      <table style="width:100%;font-size:13px;border-spacing:0;margin-bottom:12px">
        <tr>
          <td style="padding:4px 0;color:#7f8c8d;width:140px">Yesterday</td>
          <td style="padding:4px 0;font-weight:bold">{yest_str}</td>
          <td style="padding:4px 0;color:#7f8c8d;width:80px">Change</td>
          <td style="padding:4px 0;font-weight:bold">{chg_str}</td>
        </tr>
        <tr>
          <td style="padding:4px 0;color:#7f8c8d">5-day Avg</td>
          <td style="padding:4px 0;font-weight:bold">{avg5_str}</td>
          <td style="padding:4px 0;color:#7f8c8d">20-day Avg</td>
          <td style="padding:4px 0;font-weight:bold">{avg20_str}</td>
        </tr>
        <tr>
          <td style="padding:4px 0;color:#7f8c8d">Trend</td>
          <td colspan="3" style="padding:4px 0;font-weight:bold;color:{trend_color}">{trend_label}</td>
        </tr>
      </table>
      <div style="background:#f8f9fa;padding:10px 14px;border-radius:6px;font-size:13px;color:#2c3e50">{interp}</div>
    </div>"""


def _build_sector_html(candidates):
    if not candidates:
        return ""
    counts = {}
    for c in candidates:
        sec = _SYM_SECTOR.get(c['symbol'], 'Other')
        counts[sec] = counts.get(sec, 0) + 1
    sorted_sectors = sorted(counts.items(), key=lambda x: x[1], reverse=True)
    strongest      = sorted_sectors[0][0] if sorted_sectors else "—"

    rows_html = ""
    for sec, cnt in sorted_sectors:
        bar_w = int(cnt / max(counts.values()) * 80)
        rows_html += f"""
        <tr>
          <td style="padding:5px 12px 5px 0;color:#2c3e50;white-space:nowrap;width:140px">{sec}</td>
          <td style="padding:5px 0;width:100px">
            <div style="background:#e9ecef;border-radius:3px;height:8px;width:100px">
              <div style="background:#2980b9;height:8px;border-radius:3px;width:{bar_w}px"></div>
            </div>
          </td>
          <td style="padding:5px 0 5px 10px;font-weight:bold;color:#2980b9">{cnt}</td>
        </tr>"""

    return f"""
    <div style="background:white;padding:20px;margin-top:2px">
      <h3 style="margin:0 0 12px;color:#2c3e50">&#127760; Sector Breakdown</h3>
      <table style="font-size:13px;border-spacing:0">{rows_html}</table>
      <div style="margin-top:10px;font-size:13px">
        Strongest sector today: <strong style="color:#27ae60">{strongest}</strong>
      </div>
    </div>"""




def _build_sector_rotation_html(sectors: list) -> str:
    """Build sector momentum table from get_sector_strength() output."""
    if not sectors:
        return ""

    rows = ""
    for s in sectors:
        ret_1m = s['return_1m']
        ret_3m = s['return_3m']
        r1_str = f"+{ret_1m:.1f}%" if ret_1m >= 0 else f"{ret_1m:.1f}%"
        r3_str = f"+{ret_3m:.1f}%" if ret_3m >= 0 else f"{ret_3m:.1f}%"
        rows += (
            f'<tr style="border-bottom:1px solid #f5f5f5">'
            f'<td style="padding:6px 8px;font-weight:bold;color:#2c3e50">{s["name"]}</td>'
            f'<td style="padding:6px 8px;font-size:16px;color:{s["color"]};font-weight:bold">{s["trend"]}</td>'
            f'<td style="padding:6px 8px;color:{s["color"]};font-weight:bold">{r1_str}</td>'
            f'<td style="padding:6px 8px;color:#7f8c8d;font-size:12px">{r3_str}</td>'
            f'</tr>'
        )

    return f"""
    <div style="background:white;padding:20px;margin-top:2px">
      <h3 style="margin:0 0 12px;color:#2c3e50">&#128200; Sector Rotation</h3>
      <table style="width:100%;border-collapse:collapse;font-size:13px">
        <thead>
          <tr style="background:#f8f9fa;border-bottom:2px solid #dee2e6">
            <th style="padding:8px;text-align:left;color:#7f8c8d;font-weight:normal;font-size:11px;text-transform:uppercase">Sector</th>
            <th style="padding:8px;text-align:left;color:#7f8c8d;font-weight:normal;font-size:11px;text-transform:uppercase">Trend</th>
            <th style="padding:8px;text-align:left;color:#7f8c8d;font-weight:normal;font-size:11px;text-transform:uppercase">1 Month</th>
            <th style="padding:8px;text-align:left;color:#7f8c8d;font-weight:normal;font-size:11px;text-transform:uppercase">3 Month</th>
          </tr>
        </thead>
        <tbody>{rows}</tbody>
      </table>
    </div>"""


def _build_pattern_block(c: dict) -> str:
    """
    Render the chart-pattern block for a single card.
    Returns empty string if no patterns detected so existing cards are unaffected.
    """
    chart_patterns = c.get('chart_patterns', [])
    detected = [p for p in chart_patterns if p.detected]
    if not detected:
        return ''

    primary    = detected[0]
    supporting = [p for p in chart_patterns if p.detected and p is not primary]

    # Pattern quality progress bar
    q = primary.pattern_quality
    q_color = '#27ae60' if q >= 70 else ('#f39c12' if q >= 50 else '#e74c3c')
    bar_w   = int(q * 0.6)   # 60px max width at 100%
    bar_html = (f'<div style="display:inline-block;vertical-align:middle;width:60px;'
                f'background:#e9ecef;border-radius:2px;height:5px;margin:0 6px">'
                f'<div style="background:{q_color};height:5px;border-radius:2px;'
                f'width:{bar_w}px"></div></div>')

    # Signals list
    sig_html = ''.join(
        f'<div style="font-size:11px;color:#555;padding:2px 0">{s}</div>'
        for s in primary.signals[:5]
    )

    # Reliability section
    rel = primary.reliability or {}
    if rel and rel.get('total_trades', 0) >= 5:
        wr    = rel.get('win_rate', 0)
        n     = rel.get('total_trades', 0)
        avg_r = rel.get('avg_r')
        wr_color   = '#27ae60' if wr >= 55 else ('#f39c12' if wr >= 45 else '#e74c3c')
        r_str      = f'  Avg R: {avg_r:.2f}R' if avg_r is not None else ''
        rel_html   = (f'<div style="font-size:11px;color:#7f8c8d;margin-top:4px">'
                      f'Pattern History ({n} trades): '
                      f'<strong style="color:{wr_color}">{wr:.0f}% win rate</strong>{r_str}'
                      f'</div>')
    else:
        rel_html = '<div style="font-size:11px;color:#aaa;margin-top:4px;font-style:italic">Pattern History: N/A (&lt;5 trades)</div>'

    # Supporting patterns
    sup_html = ''
    if supporting:
        icons = {'VCP': '&#128200;', 'EMA Pullback': '&#128202;', 'Cup & Handle': '&#9749;', 'Darvas Box': '&#9723;'}
        sup_parts = [f'{icons.get(p.name, "&#128204;")} {p.name}' for p in supporting]
        sup_html  = (f'<div style="font-size:11px;color:#7f8c8d;margin-top:6px">'
                     f'Supporting: {" &nbsp; ".join(sup_parts)}'
                     f'</div>')

    entry_badge = (f'<span style="background:#e8f4fd;color:#2980b9;padding:1px 6px;'
                   f'border-radius:3px;font-size:10px;margin-left:6px">{primary.entry_type}</span>')
    stage_dot   = '&#9679;' if primary.stage == 2 else '&#9675;'

    return f"""
          <div style="border-top:1px solid #dee2e6;margin-top:10px;padding-top:10px">
            <div style="font-size:11px;font-weight:bold;color:#2c3e50;margin-bottom:4px">
              &#128208; Primary Pattern: {primary.name}{entry_badge}
            </div>
            <div style="font-size:11px;color:#7f8c8d;margin-bottom:6px">
              Stage&nbsp;{primary.stage}&nbsp;{stage_dot} &nbsp;|&nbsp;
              Pattern Quality&nbsp;<strong style="color:{q_color}">{q}%</strong>{bar_html}
            </div>
            {sig_html}
            {rel_html}
            {sup_html}
          </div>"""


def _enrich_candidates(candidates):
    """
    Fetch fresh OHLCV for chart pattern detection and check corporate events.
    Adds 'chart_patterns' (list[PatternResult]) and 'events' (list of event
    dicts) to each candidate dict.  Runs for the top N candidates only.

    Event dict keys: type, days_to, date, label, severity ('CRITICAL'|'WARN')
    CRITICAL (≤2 days) → recommend WAIT; WARN (3–7 days) → recommend CAUTION.
    """
    try:
        import yfinance as yf
        from patterns import detect_all_patterns
    except ImportError:
        return

    today = date.today()

    for c in candidates:
        sym = c.get('symbol', '')
        if not sym:
            continue
        try:
            ticker = yf.Ticker(f"{sym}.NS")

            # Chart patterns (requires OHLCV history)
            df = ticker.history(period="2y", interval="1d", auto_adjust=True)
            if df is not None and len(df) >= 30:
                c['chart_patterns'] = detect_all_patterns(df)

            # Corporate events
            events = []

            try:
                cal = ticker.calendar
                if cal and isinstance(cal, dict) and 'Earnings Date' in cal:
                    ed = cal['Earnings Date']
                    if isinstance(ed, (list, tuple)) and ed:
                        ed = ed[0]
                    if hasattr(ed, 'date'):
                        ed = ed.date()
                    elif hasattr(ed, 'to_pydatetime'):
                        ed = ed.to_pydatetime().date()
                    if ed and ed >= today:
                        days_to = (ed - today).days
                        if days_to <= 7:
                            severity = 'CRITICAL' if days_to <= 2 else 'WARN'
                            events.append({
                                'type':     'EARNINGS',
                                'days_to':  days_to,
                                'date':     ed.strftime('%d %b'),
                                'label':    f"Quarterly results in {days_to} trading day{'s' if days_to != 1 else ''}",
                                'severity': severity,
                            })
            except Exception:
                pass

            try:
                info       = ticker.info
                ex_div_ts  = info.get('exDividendDate')
                if ex_div_ts:
                    ex_div_date = datetime.utcfromtimestamp(ex_div_ts).date()
                    if ex_div_date >= today:
                        days_to = (ex_div_date - today).days
                        if days_to <= 7:
                            severity = 'CRITICAL' if days_to <= 2 else 'WARN'
                            events.append({
                                'type':     'DIVIDEND',
                                'days_to':  days_to,
                                'date':     ex_div_date.strftime('%d %b'),
                                'label':    f"Ex-dividend in {days_to} day{'s' if days_to != 1 else ''}",
                                'severity': severity,
                            })
            except Exception:
                pass

            c['events'] = sorted(events, key=lambda e: e['days_to'])

        except Exception:
            pass


def _enrich_news_sentiment(candidates):
    """
    Fetch Google News RSS headlines for each candidate and classify sentiment.
    Adds 'news_sentiment' dict to each candidate.  Tolerates network failures.
    """
    try:
        from news_sentiment import get_news_sentiment
    except ImportError:
        return

    for c in candidates:
        sym = c.get('symbol', '')
        if not sym:
            continue
        try:
            c['news_sentiment'] = get_news_sentiment(sym)
        except Exception:
            pass


def _compute_sector_ranks(candidates):
    """
    Assign sector rank ('sector_rank', 'sector_total') to each candidate.
    Rank 1 = highest score within that sector.
    """
    if not candidates or not _SYM_SECTOR:
        return

    by_sector = {}
    for c in candidates:
        sec = _SYM_SECTOR.get(c.get('symbol', ''), '')
        if sec:
            by_sector.setdefault(sec, []).append(c)

    for sec, group in by_sector.items():
        try:
            sorted_group = sorted(group, key=lambda x: int(x.get('score', 0)), reverse=True)
        except Exception:
            sorted_group = group
        for rank, c in enumerate(sorted_group, start=1):
            c['sector_rank']  = rank
            c['sector_total'] = len(sorted_group)


def _build_opp_cards_html(candidates, regime_label="UNKNOWN", total_qualified=None):
    """Build tiered card display: all qualifiers shown, grouped by score band."""
    if not candidates:
        return '<p style="color:#7f8c8d;font-style:italic">No qualifying setups found today.</p>'

    if total_qualified is None:
        total_qualified = len(candidates)

    def _score(c):
        try: return int(c['score'])
        except Exception: return 0

    # Top 10 get full cards regardless of score; rest use compact/one-liner by tier
    top10    = candidates[:10]
    rest     = candidates[10:]

    elite    = [c for c in candidates if _score(c) >= 90]
    strong   = [c for c in candidates if 80 <= _score(c) < 90]
    good     = [c for c in candidates if 70 <= _score(c) < 80]
    watchlist = [c for c in candidates if _score(c) < 70]

    rank_counter = [0]  # mutable closure counter for global rank

    def _tier_header(title, color, bg):
        return (f'<div style="font-size:11px;font-weight:bold;color:{color};'
                f'text-transform:uppercase;letter-spacing:0.8px;margin:16px 0 8px;'
                f'padding:6px 10px;background:{bg};border-radius:4px">{title}</div>')

    def _render_tier(title, tier_candidates, color, bg, card_fn=None):
        if not tier_candidates:
            return ""
        if card_fn is None:
            card_fn = _single_card
        html = _tier_header(title, color, bg)
        for c in tier_candidates:
            rank_counter[0] += 1
            html += card_fn(c, rank_counter[0], total_qualified)
        return html

    # ── Shared helpers (used by all card renderers) ───────────
    def _derive(c):
        """Parse and derive all numeric fields from the raw candidate dict."""
        try: price_f = float(c['price'])
        except Exception: price_f = 0.0
        try: rsi_f = float(str(c['rsi']).replace('×', ''))
        except Exception: rsi_f = 50.0
        try: adx_f = float(str(c['adx']).replace('×', ''))
        except Exception: adx_f = 0.0
        try: vol_f = float(str(c['vol']).replace('×', ''))
        except Exception: vol_f = 1.0
        try: rs_f = float(str(c['rs']).replace('×', ''))
        except Exception: rs_f = 1.0
        try: stop_f = float(c['stop'])
        except Exception: stop_f = price_f * 0.97
        try: t1_f = float(c['t1'])
        except Exception: t1_f = price_f * 1.05
        try: score_i = int(c['score'])
        except Exception: score_i = 0

        raw_zone = str(c.get('ent_zone', ''))
        if '-' in raw_zone:
            zp = raw_zone.split('-', 1)
            try: ez_lo, ez_hi = float(zp[0]), float(zp[1])
            except Exception: ez_lo = ez_hi = price_f
        else:
            ez_lo = ez_hi = price_f

        risk_per_unit = max(0.01, ez_lo - stop_f)
        t2_f          = round(t1_f + (t1_f - ez_lo), 2)
        rr            = round((t1_f - ez_lo) / risk_per_unit, 1) if risk_per_unit > 0 else 0.0
        stop_dist_pct = (risk_per_unit / ez_lo) * 100 if ez_lo else 0

        return {
            'price_f': price_f, 'rsi_f': rsi_f, 'adx_f': adx_f,
            'vol_f': vol_f, 'rs_f': rs_f, 'stop_f': stop_f, 't1_f': t1_f,
            't2_f': t2_f, 'score_i': score_i, 'ez_lo': ez_lo, 'ez_hi': ez_hi,
            'rr': rr, 'risk_per_unit': risk_per_unit, 'stop_dist_pct': stop_dist_pct,
        }

    def _event_banner(c):
        """Return HTML banner for most-urgent corporate event; '' if none."""
        events = c.get('events', [])
        if not events:
            return ''
        ev = events[0]  # already sorted by days_to ascending
        if ev['severity'] == 'CRITICAL':
            return (f'<div style="background:#fdf0f0;border-left:4px solid #e74c3c;'
                    f'padding:7px 12px;margin-bottom:10px;border-radius:0 5px 5px 0">'
                    f'<span style="color:#e74c3c;font-weight:bold">&#10060; WAIT:</span>'
                    f'<span style="font-size:12px;color:#c0392b"> {ev["label"]}'
                    f' &#8212; high gap risk, skip entry</span></div>')
        return (f'<div style="background:#fff8e7;border-left:4px solid #f39c12;'
                f'padding:7px 12px;margin-bottom:10px;border-radius:0 5px 5px 0">'
                f'<span style="color:#e67e22;font-weight:bold">&#9888; CAUTION:</span>'
                f'<span style="font-size:12px;color:#856404"> {ev["label"]}'
                f' &#8212; reduce position size</span></div>')

    def _event_badge(c):
        """Return a compact inline badge string for one-liner/compact cards."""
        events = c.get('events', [])
        if not events:
            return ''
        ev = events[0]
        col = '#e74c3c' if ev['severity'] == 'CRITICAL' else '#e67e22'
        icon = '&#10060;' if ev['severity'] == 'CRITICAL' else '&#9888;'
        return (f'<span style="color:{col};font-size:11px">'
                f'{icon} {ev["label"]}</span>')

    def _sentiment_pill(c):
        """Return a small inline HTML pill for news sentiment; '' if unavailable."""
        sent = c.get('news_sentiment', {})
        label = sent.get('label', '')
        if not label:
            return ''
        if label == 'Positive':
            bg, fg = '#d4edda', '#155724'
        elif label == 'Negative':
            bg, fg = '#f8d7da', '#721c24'
        else:
            bg, fg = '#f8f9fa', '#6c757d'
        return (f'<span style="display:inline-block;padding:2px 7px;background:{bg};'
                f'color:{fg};border-radius:10px;font-size:10px;font-weight:bold">'
                f'&#128241; {label}</span>')

    def _sector_rank_badge(c):
        """Return 'IT 2/8' style badge HTML; '' if no rank data."""
        rank  = c.get('sector_rank')
        total = c.get('sector_total')
        sec   = _SYM_SECTOR.get(c.get('symbol', ''), '')
        if rank and total and sec:
            return (f'<span style="font-size:11px;color:#7f8c8d;margin-left:8px">'
                    f'{sec}&nbsp;{rank}/{total}</span>')
        return ''

    def _portfolio_overlap_html(c):
        """Return warning HTML if candidate sector overlaps with HOLDINGS."""
        cand_sec = _SYM_SECTOR.get(c.get('symbol', ''), '')
        if not cand_sec:
            return ''
        overlap = [h for h in HOLDINGS
                   if _SYM_SECTOR.get(h) == cand_sec and h != c.get('symbol')]
        if not overlap:
            return ''
        names = ', '.join(overlap[:2])
        return (f'<div style="font-size:11px;color:#e67e22;margin-top:4px">'
                f'&#9888; Portfolio: already holding {names} ({cand_sec})</div>')

    def _single_card(c, rank, total):
        d         = _derive(c)
        price_f   = d['price_f']; rsi_f  = d['rsi_f'];   adx_f  = d['adx_f']
        vol_f     = d['vol_f'];   rs_f   = d['rs_f'];    stop_f = d['stop_f']
        t1_f      = d['t1_f'];   t2_f   = d['t2_f'];    score_i = d['score_i']
        ez_lo     = d['ez_lo'];  ez_hi  = d['ez_hi'];   rr      = d['rr']
        stop_dist_pct = d['stop_dist_pct']

        conf_pct      = 90 if score_i >= 90 else (80 if score_i >= 80 else (70 if score_i >= 70 else 60))
        star_n        = min(5, max(1, round(score_i / 20)))
        stars_html    = '&#9733;' * star_n + '&#9734;' * (5 - star_n)
        setup         = _derive_setup_type(rsi_f, adx_f, vol_f)
        why_list      = _derive_why_qualified(c['symbol'], rsi_f, adx_f, vol_f, rs_f)
        fail_list     = _derive_why_fail(rsi_f, adx_f, vol_f, rs_f, stop_dist_pct, rr)

        # Phase 2 additions
        ev_banner     = _event_banner(c)
        sec_rank_html = _sector_rank_badge(c)
        sent_pill     = _sentiment_pill(c)
        overlap_html  = _portfolio_overlap_html(c)
        sent_overlap  = ''
        if sent_pill or overlap_html:
            sent_overlap = (f'<div style="display:flex;flex-wrap:wrap;gap:6px;'
                            f'margin-bottom:8px;align-items:center">'
                            f'{sent_pill}{overlap_html}</div>')

        scr       = c.get('scr', {})
        fii_pct   = scr.get('fii_pct')
        dii_pct   = scr.get('dii_pct')
        prm_pct   = scr.get('promoter_pct')
        prm_trend = scr.get('promoter_trend', '')
        roce_val  = scr.get('roce')
        fii_str   = f"{fii_pct:.1f}%" if fii_pct else "&#8212;"
        dii_str   = f"{dii_pct:.1f}%" if dii_pct else "&#8212;"
        prm_str   = f"{prm_pct:.1f}%" if prm_pct else "&#8212;"
        prm_arrow = " &#8593;" if prm_trend == 'INCREASING' else (" &#8595;" if prm_trend == 'DECREASING' else "")
        prm_color = "#27ae60" if prm_trend == 'INCREASING' else ("#e74c3c" if prm_trend == 'DECREASING' else "#2c3e50")
        roce_str  = f"{roce_val:.0f}%" if roce_val else "&#8212;"
        inst_total = (fii_pct or 0) + (dii_pct or 0)
        inst_color = "#27ae60" if inst_total >= 20 else ("#f39c12" if inst_total >= 10 else "#7f8c8d")
        why_html  = "".join(f'<li style="margin-bottom:3px">{b}</li>' for b in why_list)
        fail_html = "".join(f'<li style="margin-bottom:3px">{b}</li>' for b in fail_list)

        # ── Score breakdown (approximate sub-scores) ─────────
        tech_sc = 0
        if 40 <= rsi_f <= 65:   tech_sc += 10
        elif 65 < rsi_f <= 75:  tech_sc += 5
        if adx_f >= 25:  tech_sc += 15
        elif adx_f >= 20: tech_sc += 10
        else:             tech_sc += 5
        if vol_f >= 2.0:   tech_sc += 20
        elif vol_f >= 1.5: tech_sc += 15
        elif vol_f >= 1.3: tech_sc += 10
        else:              tech_sc += 5
        if rs_f >= 1.2:   tech_sc += 15
        elif rs_f >= 1.0: tech_sc += 10
        elif rs_f >= 0.8: tech_sc += 5

        fund_sc  = 0
        inst_sum = (fii_pct or 0) + (dii_pct or 0)
        if inst_sum >= 30:   fund_sc += 10
        elif inst_sum >= 20: fund_sc += 7
        elif inst_sum >= 10: fund_sc += 4
        if prm_pct:
            if prm_pct >= 50:   fund_sc += 8
            elif prm_pct >= 30: fund_sc += 5
        if prm_trend == 'INCREASING':  fund_sc += 4
        elif prm_trend == 'DECREASING': fund_sc -= 2
        if roce_val:
            if roce_val >= 20:   fund_sc += 7
            elif roce_val >= 10: fund_sc += 4
        fund_sc = max(0, min(25, fund_sc))

        mkt_sc = {'BULL': 15, 'SIDEWAYS': 8, 'BEAR': 3}.get(regime_label, 8)

        def _sub_bar(val, max_val, color):
            w = int(val / max_val * 80) if max_val else 0
            return (f'<div style="display:inline-block;vertical-align:middle;'
                    f'width:80px;background:#e9ecef;border-radius:2px;height:5px;margin:0 6px">'
                    f'<div style="background:{color};height:5px;border-radius:2px;width:{w}px"></div>'
                    f'</div>')

        return f"""
        <div style="border:1px solid #dee2e6;border-radius:8px;padding:16px;margin-bottom:12px;box-sizing:border-box">

          {ev_banner}

          <!-- Header: rank + symbol + setup + sector rank -->
          <div style="display:flex;justify-content:space-between;align-items:flex-start;margin-bottom:10px">
            <div>
              <span style="font-size:11px;color:#7f8c8d;margin-right:6px">Rank&nbsp;#{rank}&nbsp;of&nbsp;{total}</span>
              <span style="font-size:16px;font-weight:bold;color:#2c3e50">{c['symbol']}</span>
              <span style="display:inline-block;margin-left:8px;padding:2px 8px;background:#e8f4fd;color:#2980b9;border-radius:4px;font-size:11px;font-weight:bold">{setup}</span>
              {sec_rank_html}
            </div>
            <div style="text-align:right">
              <span style="font-size:14px;color:#f39c12;letter-spacing:2px">{stars_html}</span>
              <div style="font-size:11px;color:#7f8c8d;margin-top:2px">Score: <strong style="color:#2c3e50">{score_i}/100</strong> &nbsp;&#124;&nbsp; Confidence: <strong style="color:#2980b9">{conf_pct}%</strong></div>
            </div>
          </div>

          <!-- Score breakdown -->
          <div style="display:flex;flex-wrap:wrap;gap:4px;margin-bottom:10px;padding:8px 10px;background:#f8f9fa;border-radius:6px;font-size:12px;color:#555">
            <span>Technical&nbsp;<strong style="color:#2980b9">{tech_sc}/60</strong>{_sub_bar(tech_sc, 60, "#2980b9")}</span>
            <span style="color:#aaa">&#124;</span>
            <span>Fundamental&nbsp;<strong style="color:#8e44ad">{fund_sc}/25</strong>{_sub_bar(fund_sc, 25, "#8e44ad")}</span>
            <span style="color:#aaa">&#124;</span>
            <span>Market&nbsp;<strong style="color:#27ae60">{mkt_sc}/15</strong>{_sub_bar(mkt_sc, 15, "#27ae60")}</span>
            <span style="color:#aaa">&#124;</span>
            <span>Total&nbsp;<strong style="color:#2c3e50">{score_i}/100</strong></span>
          </div>

          <!-- Key levels -->
          <div style="display:flex;flex-wrap:wrap;gap:6px;margin-bottom:8px">
            <div style="flex:1;min-width:130px;background:#f0faf3;border:1px solid #c3e6cb;border-radius:6px;padding:8px 10px">
              <div style="font-size:10px;color:#7f8c8d;text-transform:uppercase;letter-spacing:0.6px;margin-bottom:2px">Entry Zone</div>
              <div style="font-size:13px;font-weight:bold;color:#27ae60">&#8377;{ez_lo:.0f} &#8211; &#8377;{ez_hi:.0f}</div>
            </div>
            <div style="flex:1;min-width:110px;background:#fdf0f0;border:1px solid #f5c6cb;border-radius:6px;padding:8px 10px">
              <div style="font-size:10px;color:#7f8c8d;text-transform:uppercase;letter-spacing:0.6px;margin-bottom:2px">Stop Loss</div>
              <div style="font-size:13px;font-weight:bold;color:#e74c3c">&#8377;{stop_f:.2f}</div>
            </div>
            <div style="flex:1;min-width:110px;background:#f0f7ff;border:1px solid #b8daff;border-radius:6px;padding:8px 10px">
              <div style="font-size:10px;color:#7f8c8d;text-transform:uppercase;letter-spacing:0.6px;margin-bottom:2px">Target 1</div>
              <div style="font-size:13px;font-weight:bold;color:#2980b9">&#8377;{t1_f:.2f}</div>
            </div>
            <div style="flex:1;min-width:110px;background:#f0f7ff;border:1px solid #b8daff;border-radius:6px;padding:8px 10px">
              <div style="font-size:10px;color:#7f8c8d;text-transform:uppercase;letter-spacing:0.6px;margin-bottom:2px">Target 2</div>
              <div style="font-size:13px;font-weight:bold;color:#1a5276">&#8377;{t2_f:.2f}</div>
            </div>
            <div style="flex:1;min-width:110px;background:#fdf6ec;border:1px solid #fdebd0;border-radius:6px;padding:8px 10px">
              <div style="font-size:10px;color:#7f8c8d;text-transform:uppercase;letter-spacing:0.6px;margin-bottom:2px">Risk:Reward</div>
              <div style="font-size:13px;font-weight:bold;color:#e67e22">{rr:.1f}:1</div>
            </div>
          </div>

          <!-- Indicator strip -->
          <div style="font-size:11px;color:#7f8c8d;margin-bottom:8px">
            Price&nbsp;<strong style="color:#2c3e50">&#8377;{price_f:.2f}</strong> &nbsp;&#124;&nbsp;
            RSI&nbsp;<strong>{rsi_f:.0f}</strong> &nbsp;&#124;&nbsp;
            ADX&nbsp;<strong>{adx_f:.0f}</strong> &nbsp;&#124;&nbsp;
            Vol&nbsp;<strong>{'<span style="color:#27ae60">' if vol_f >= 1.5 else '<span style="color:#e74c3c">'}{vol_f:.1f}&#215;</span></strong> &nbsp;&#124;&nbsp;
            RS&nbsp;<strong style="color:{'#27ae60' if rs_f >= 1.0 else '#e74c3c'}">{rs_f:.2f}&#215;</strong>
          </div>

          <!-- Fundamentals strip -->
          <div style="display:flex;flex-wrap:wrap;gap:6px;margin-bottom:10px;padding:8px 10px;background:#f8f9fa;border-radius:6px;font-size:12px">
            <span style="color:#7f8c8d">FII:&nbsp;<strong style="color:{inst_color}">{fii_str}</strong></span>
            <span style="color:#aaa">&nbsp;&#124;&nbsp;</span>
            <span style="color:#7f8c8d">DII:&nbsp;<strong style="color:{inst_color}">{dii_str}</strong></span>
            <span style="color:#aaa">&nbsp;&#124;&nbsp;</span>
            <span style="color:#7f8c8d">Promoter:&nbsp;<strong style="color:{prm_color}">{prm_str}{prm_arrow}</strong></span>
            <span style="color:#aaa">&nbsp;&#124;&nbsp;</span>
            <span style="color:#7f8c8d">ROCE:&nbsp;<strong style="color:#2c3e50">{roce_str}</strong></span>
          </div>

          {sent_overlap}

          <!-- Why qualified / why fail -->
          <div style="margin-bottom:8px">
            <div style="font-size:11px;font-weight:bold;color:#27ae60;text-transform:uppercase;letter-spacing:0.6px;margin-bottom:4px">&#10003; Why it qualified</div>
            <ul style="margin:0;padding-left:18px;font-size:12px;color:#2c3e50;line-height:1.7">{why_html}</ul>
          </div>
          <div style="margin-bottom:8px">
            <div style="font-size:11px;font-weight:bold;color:#e74c3c;text-transform:uppercase;letter-spacing:0.6px;margin-bottom:4px">&#9888; Why it could fail</div>
            <ul style="margin:0;padding-left:18px;font-size:12px;color:#7f8c8d;line-height:1.7">{fail_html}</ul>
          </div>
          {_build_pattern_block(c)}
        </div>"""

    def _compact_card(c, rank, total):
        d       = _derive(c)
        score_i = d['score_i']; ez_lo = d['ez_lo']; ez_hi = d['ez_hi']
        stop_f  = d['stop_f'];  t1_f  = d['t1_f'];  rr    = d['rr']
        rsi_f   = d['rsi_f'];   vol_f = d['vol_f'];  adx_f = d['adx_f']
        rs_f    = d['rs_f']

        setup     = _derive_setup_type(rsi_f, adx_f, vol_f)
        why_list  = _derive_why_qualified(c['symbol'], rsi_f, adx_f, vol_f, rs_f)
        star_n    = min(5, max(1, round(score_i / 20)))
        stars_str = '&#9733;' * star_n + '&#9734;' * (5 - star_n)

        ev_badge      = _event_badge(c)
        sec_rank_html = _sector_rank_badge(c)
        sent_pill     = _sentiment_pill(c)
        ev_banner     = _event_banner(c)

        # Primary chart pattern (compact)
        chart_pats = c.get('chart_patterns', [])
        primary    = next((p for p in chart_pats if p.detected), None)
        pat_str    = ''
        if primary:
            q = primary.pattern_quality
            qc = '#27ae60' if q >= 70 else '#f39c12'
            pat_str = (f'<span style="font-size:10px;color:{qc};font-weight:bold">'
                       f'&#128208; {primary.name} {q}%</span>')

        why_inline = '&nbsp;&nbsp;'.join(
            f'<span style="color:#555">&#10003; {b[:55]}</span>'
            for b in why_list[:2]
        )

        extras = ' &nbsp; '.join(x for x in [sent_pill, pat_str] if x)

        return f"""
        <div style="border:1px solid #dee2e6;border-radius:6px;padding:10px 14px;margin-bottom:8px">
          {ev_banner}
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px">
            <div>
              <span style="font-size:11px;color:#7f8c8d">#{rank}</span>
              <span style="font-size:14px;font-weight:bold;color:#2c3e50;margin-left:6px">{c['symbol']}</span>
              <span style="background:#e8f4fd;color:#2980b9;padding:1px 6px;border-radius:3px;font-size:10px;margin-left:6px">{setup}</span>
              {sec_rank_html}
            </div>
            <div style="text-align:right">
              <strong style="color:#2c3e50">{score_i}/100</strong>
              <span style="color:#f39c12;font-size:11px;margin-left:4px">{stars_str}</span>
            </div>
          </div>
          <div style="display:flex;flex-wrap:wrap;gap:12px;font-size:12px;margin-bottom:5px">
            <span>Entry&nbsp;<strong style="color:#27ae60">&#8377;{ez_lo:.0f}&#8211;{ez_hi:.0f}</strong></span>
            <span>Stop&nbsp;<strong style="color:#e74c3c">&#8377;{stop_f:.2f}</strong></span>
            <span>T1&nbsp;<strong style="color:#2980b9">&#8377;{t1_f:.2f}</strong></span>
            <span>R:R&nbsp;<strong style="color:#e67e22">{rr:.1f}:1</strong></span>
            <span>Vol&nbsp;<strong style="color:{'#27ae60' if vol_f >= 1.5 else '#7f8c8d'}">{vol_f:.1f}&#215;</strong></span>
            <span>RSI&nbsp;<strong>{rsi_f:.0f}</strong></span>
          </div>
          <div style="font-size:11px;color:#555;margin-bottom:4px">{why_inline}</div>
          <div style="display:flex;flex-wrap:wrap;gap:8px;align-items:center;font-size:11px">
            {extras}
          </div>
        </div>"""

    def _one_liner(c, rank, total):
        d       = _derive(c)
        score_i = d['score_i']; ez_lo = d['ez_lo']; ez_hi = d['ez_hi']
        stop_f  = d['stop_f'];  rr    = d['rr']
        rsi_f   = d['rsi_f'];   adx_f = d['adx_f'];  vol_f = d['vol_f']

        setup        = _derive_setup_type(rsi_f, adx_f, vol_f)
        ev_badge     = _event_badge(c)
        sec_rank_html = _sector_rank_badge(c)

        return (f'<div style="border-left:3px solid #dee2e6;padding:5px 10px;margin-bottom:3px;'
                f'display:flex;flex-wrap:wrap;gap:12px;align-items:center;font-size:12px">'
                f'<span style="color:#7f8c8d;font-size:11px">#{rank}</span>'
                f'<span style="font-weight:bold;color:#2c3e50;min-width:70px">{c["symbol"]}</span>'
                f'<span style="color:#7f8c8d">{score_i}/100</span>'
                f'<span style="color:#7f8c8d">{setup}</span>'
                f'<span>&#8377;{ez_lo:.0f}&#8211;{ez_hi:.0f}</span>'
                f'<span>Stop&nbsp;<strong style="color:#e74c3c">&#8377;{stop_f:.0f}</strong></span>'
                f'<span style="color:#7f8c8d">R:R&nbsp;{rr:.1f}</span>'
                f'{sec_rank_html}'
                f'{ev_badge}'
                f'</div>')

    # ── Top 10: full cards always ─────────────────────────────
    html = ""
    if top10:
        top10_score = _score(top10[0])
        top10_label = (
            '&#9733;&#9733;&#9733;&#9733;&#9733; Top 10 Setups &#8212; Full Detail'
            f' ({len(top10)} stock{"s" if len(top10)!=1 else ""})'
        )
        html += _render_tier(top10_label, top10, "#856404", "#fff3cd", _single_card)

    # ── Rank 11+: compact / one-liner by score band ──────────
    rest_strong   = [c for c in rest if 80 <= _score(c) < 90]
    rest_good     = [c for c in rest if 70 <= _score(c) < 80]
    rest_watch    = [c for c in rest if _score(c) < 70]
    rest_elite    = [c for c in rest if _score(c) >= 90]  # edge case: >10 elite stocks

    if rest_elite:
        html += _render_tier(
            f'&#9733;&#9733;&#9733;&#9733;&#9733; Elite &#8212; Score 90+ ({len(rest_elite)} more)',
            rest_elite, "#856404", "#fff3cd", _compact_card)
    if rest_strong:
        html += _render_tier(
            f'&#9733;&#9733;&#9733;&#9733; Strong &#8212; Score 80&#8211;89 ({len(rest_strong)} stock{"s" if len(rest_strong)!=1 else ""})',
            rest_strong, "#155724", "#d4edda", _compact_card)
    if rest_good:
        html += _render_tier(
            f'&#9733;&#9733;&#9733; Good &#8212; Score 70&#8211;79 ({len(rest_good)} stock{"s" if len(rest_good)!=1 else ""})',
            rest_good, "#004085", "#cce5ff", _one_liner)
    if rest_watch:
        html += _render_tier(
            f'&#9733;&#9733; Watch &#8212; Score &lt;70 ({len(rest_watch)} stock{"s" if len(rest_watch)!=1 else ""}, lower conviction)',
            rest_watch, "#6c757d", "#f8f9fa", _one_liner)

    return html




def _build_economic_calendar_html():
    """Next 7 calendar days — hardcoded 2026 confirmed event dates."""
    # ── 2026 confirmed event dates ──────────────────────────────
    # Format: (month, day): [(label, color), ...]
    # NOTE: dates that share the same day must be combined into ONE list entry —
    # Python dict literals silently drop duplicate keys (last wins).
    _EVENTS_2026 = {
        # FOMC rate decisions (day 2 of each 2-day meeting)
        (1, 29): [('Fed Meeting', '#c0392b')],
        (3, 19): [('Fed Meeting', '#c0392b')],
        (5,  7): [('Fed Meeting', '#c0392b')],
        (6, 18): [('Fed Meeting', '#c0392b')],
        (7, 30): [('Fed Meeting', '#c0392b')],
        (9, 17): [('Fed Meeting', '#c0392b')],
        (11, 5): [('Fed Meeting', '#c0392b')],
        (12,17): [('Fed Meeting', '#c0392b')],
        # RBI MPC policy decisions (3-day meetings; announcement on last day)
        # Pattern: Feb 7=Sat, Apr 9=Thu, Jun 6=Sat, Aug 8=Sat, Oct 9=Fri, Dec 5=Sat
        (2,  7): [('RBI Policy', '#8e44ad')],
        (4,  9): [('RBI Policy', '#8e44ad')],
        (6,  6): [('RBI Policy', '#8e44ad')],
        (8,  8): [('RBI Policy', '#8e44ad')],   # corrected: Aug 2 (Sun) → Aug 8 (Sat)
        (10, 9): [('RBI Policy', '#8e44ad')],
        (12, 5): [('RBI Policy', '#8e44ad')],
        # India CPI (MoSPI release dates) — combined with US CPI where dates coincide
        (1, 13): [('India CPI', '#e74c3c')],
        (2, 12): [('India CPI', '#e74c3c'), ('US CPI', '#e67e22')],  # same day
        (3, 13): [('India CPI', '#e74c3c')],
        (4, 15): [('India CPI', '#e74c3c')],
        (5, 13): [('India CPI', '#e74c3c')],
        (6, 12): [('India CPI', '#e74c3c')],
        (7, 31): [('India CPI', '#e74c3c')],
        (8, 13): [('India CPI', '#e74c3c'), ('US CPI', '#e67e22')],  # same day
        (9, 12): [('India CPI', '#e74c3c')],
        (10,14): [('India CPI', '#e74c3c'), ('India WPI', '#16a085')],  # same day
        (11,13): [('India CPI', '#e74c3c')],
        (12,12): [('India CPI', '#e74c3c')],
        # US CPI (remaining dates that don't coincide with India CPI)
        (1, 15): [('US CPI', '#e67e22')],
        (3, 12): [('US CPI', '#e67e22')],
        (4, 10): [('US CPI', '#e67e22')],
        (5, 14): [('US CPI', '#e67e22')],
        (6, 11): [('US CPI', '#e67e22')],
        (7, 15): [('US CPI', '#e67e22')],
        (9, 11): [('US CPI', '#e67e22')],
        (10,15): [('US CPI', '#e67e22')],
        (11,12): [('US CPI', '#e67e22')],
        (12,11): [('US CPI', '#e67e22')],
        # India GDP (quarterly)
        (2, 28): [('India GDP', '#2980b9')],
        (5, 29): [('India GDP', '#2980b9')],
        (8, 28): [('India GDP', '#2980b9')],
        (11,28): [('India GDP', '#2980b9')],
        # India WPI (~14th) — remaining dates not already merged above
        (1, 14): [('India WPI', '#16a085')],
        (2, 14): [('India WPI', '#16a085')],
        (3, 14): [('India WPI', '#16a085')],
        (4, 14): [('India WPI', '#16a085')],
        (5, 14): [('India WPI', '#16a085')],
        (6, 14): [('India WPI', '#16a085')],
        (7, 14): [('India WPI', '#16a085')],
        (8, 14): [('India WPI', '#16a085')],
        (9, 14): [('India WPI', '#16a085')],
        (11,14): [('India WPI', '#16a085')],
        (12,14): [('India WPI', '#16a085')],
    }

    today = datetime.now().date()
    rows  = ''
    high_impact_count = 0

    for i in range(1, 8):
        day    = today + timedelta(days=i)
        key    = (day.month, day.day)
        events = []
        for base_key, evts in _EVENTS_2026.items():
            if base_key == key:
                events.extend(evts)
        if events:
            high_impact_count += len(events)

        is_weekend = day.weekday() >= 5
        day_color  = '#bdc3c7' if is_weekend else '#7f8c8d'
        day_label  = day.strftime('%a, %d %b')
        if is_weekend:
            day_label += ' (closed)'

        evt_html = (
            ' '.join(
                f'<span style="padding:2px 8px;background:{col};color:white;'
                f'border-radius:10px;font-size:10px;font-weight:bold">{name}</span>'
                for name, col in events
            ) if events else
            '<span style="color:#dee2e6;font-size:12px">&#8212;</span>'
        )
        rows += (
            f'<tr style="border-bottom:1px solid #f8f9fa">'
            f'<td style="padding:7px 10px;white-space:nowrap;color:{day_color};font-size:12px">{day_label}</td>'
            f'<td style="padding:7px 10px">{evt_html}</td>'
            f'</tr>'
        )

    count_label = (f'{high_impact_count} high-impact event{"s" if high_impact_count != 1 else ""} this week'
                   if high_impact_count else 'No major macro events this week')
    count_color = '#e74c3c' if high_impact_count >= 2 else ('#f39c12' if high_impact_count == 1 else '#7f8c8d')

    return f"""
    <div style="background:white;padding:20px;margin-top:2px">
      <table style="width:100%;border-collapse:collapse;margin-bottom:10px">
        <tr>
          <td style="padding:0"><h3 style="margin:0;color:#2c3e50">&#128197; Economic Calendar</h3></td>
          <td style="padding:0;text-align:right;vertical-align:middle"><span style="font-size:12px;font-weight:bold;color:{count_color}">{count_label}</span></td>
        </tr>
      </table>
      <table style="width:100%;border-collapse:collapse;font-size:13px">
        <thead>
          <tr style="background:#f8f9fa">
            <th style="padding:7px 10px;text-align:left;color:#7f8c8d;font-weight:normal;font-size:11px;text-transform:uppercase;width:150px">Date</th>
            <th style="padding:7px 10px;text-align:left;color:#7f8c8d;font-weight:normal;font-size:11px;text-transform:uppercase">Events</th>
          </tr>
        </thead>
        <tbody>{rows}</tbody>
      </table>
      <div style="font-size:11px;color:#95a5a6;margin-top:8px">
        &#9432; Dates sourced from FOMC, RBI MPC, and MoSPI 2026 schedules.
      </div>
    </div>"""


def _build_ai_summary_html(candidates, regime_label, total_qualified):
    """Market AI commentary — regime, breadth, sector theme. No personal data."""
    regime_txt = {
        'BULL':     'The market is in a confirmed uptrend — price is above key moving averages and institutional flows are supportive.',
        'SIDEWAYS': 'The market is range-bound, oscillating between support and resistance with no clear directional conviction.',
        'BEAR':     'The market is under distribution — most stocks are trading below their key moving averages.',
    }.get(regime_label, 'Market direction is unclear. Treat all setups with extra caution and keep sizes conservative.')

    if total_qualified == 0:
        opp_txt = 'No stocks are clearing all filters today — the market is not offering clean setups. Cash is a valid position.'
    elif total_qualified >= 10:
        opp_txt = (f'{total_qualified} stocks cleared all filters, indicating broad participation across sectors. '
                   f'Conditions support selective swing entries in the leading setups.')
    elif total_qualified >= 5:
        opp_txt = (f'{total_qualified} stocks qualified today. The opportunity set is moderate — '
                   f'the market is being selective, so trade only the highest-scoring setups.')
    else:
        opp_txt = (f'Only {total_qualified} stock{"s" if total_qualified != 1 else ""} qualified today. '
                   f'A narrow set means the market is discriminating. Mirror that discipline — fewer, better trades.')

    if candidates:
        sectors = {}
        for c in candidates:
            sec = _SYM_SECTOR.get(c['symbol'], 'Other')
            sectors[sec] = sectors.get(sec, 0) + 1
        top_sector = max(sectors, key=sectors.get) if sectors else None
        sector_txt = (f'The leading sector by qualifying stock count today is <strong>{top_sector}</strong> '
                      f'({sectors[top_sector]} setups).' if top_sector else '')
    else:
        sector_txt = ''

    body = f'{regime_txt} {opp_txt} {sector_txt}'.strip()

    return f"""
    <div style="background:white;padding:20px;margin-top:2px">
      <h3 style="margin:0 0 12px;color:#2c3e50">&#129302; Market AI Commentary</h3>
      <div style="border-left:4px solid #2980b9;padding:14px 18px;
                  background:#f0f7ff;border-radius:0 8px 8px 0;
                  font-size:14px;color:#2c3e50;line-height:1.8">
        {body}
      </div>
    </div>"""


def _telegram_enabled() -> bool:
    """Whether Telegram delivery is switched on in credentials.py."""
    try:
        from credentials import TELEGRAM_ENABLED
        return bool(TELEGRAM_ENABLED)
    except ImportError:
        return True  # old credentials.py without the flag — proceed normally


def _post_telegram(text: str, parse_mode: str = "HTML") -> bool:
    """Low-level single-message POST to the Telegram Bot API. Returns success."""
    payload = {"chat_id": CHAT_ID, "text": text}
    if parse_mode:
        payload["parse_mode"] = parse_mode
    data = urllib.parse.urlencode(payload).encode()
    url  = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    req  = urllib.request.Request(url, data=data, method="POST")
    with urllib.request.urlopen(req, timeout=15) as resp:
        return resp.status == 200


def _split_telegram(text: str, limit: int = 3800):
    """Split text into <=limit-char chunks on line boundaries.

    Telegram hard-caps a single message at 4096 chars; we stay under that with
    headroom for HTML entities. Lines are kept intact where possible; a single
    over-long line is hard-wrapped so nothing is silently dropped.
    """
    chunks, cur = [], ""
    for line in text.split("\n"):
        while len(line) > limit:               # hard-wrap an over-long single line
            if cur:
                chunks.append(cur)
                cur = ""
            chunks.append(line[:limit])
            line = line[limit:]
        piece = line if not cur else "\n" + line
        if len(cur) + len(piece) > limit:
            chunks.append(cur)
            cur = line
        else:
            cur += piece
    if cur:
        chunks.append(cur)
    return chunks or [""]


def send_telegram(message: str) -> str:
    """Send a Telegram message. Returns 'sent', 'disabled', or 'failed'."""
    if not _telegram_enabled():
        print("Telegram: disabled (TELEGRAM_ENABLED=False in credentials.py)")
        return "disabled"
    try:
        return "sent" if _post_telegram(message, "HTML") else "failed"
    except Exception as e:
        print(f"Telegram error: {str(e).replace(BOT_TOKEN, '[REDACTED]') if BOT_TOKEN else str(e)}")
        return "failed"


def send_telegram_long(message: str, parse_mode=None) -> str:
    """Send a long report to Telegram, split across multiple messages.

    Full reports (morning brief, weekly review, radar watchlist, MF NAV) exceed
    Telegram's 4096-char single-message cap, so they are chunked on line
    boundaries and sent in order — making Telegram a full mirror of the email.

    ``parse_mode`` defaults to None (plain text) — the safest choice for
    arbitrary console/report text that may contain '<', '>' or '&'. Pass
    parse_mode="HTML" for messages deliberately built with <b>/<i> markup.
    Returns 'sent', 'disabled', or 'failed' ('failed' if any chunk fails).
    """
    if not _telegram_enabled():
        print("Telegram: disabled (TELEGRAM_ENABLED=False in credentials.py)")
        return "disabled"
    if not message or not message.strip():
        return "sent"
    status = "sent"
    for chunk in _split_telegram(message):
        try:
            ok = _post_telegram(chunk, parse_mode)
        except Exception as e:
            print(f"Telegram error: {str(e).replace(BOT_TOKEN, '[REDACTED]') if BOT_TOKEN else str(e)}")
            ok = False
        if not ok:
            status = "failed"
    return status


# Owner 2026-11-24: "I don't want any more mails" (morning + screening). Every cron email goes through
# send_email (automate.py imports it), so this one switch stops them all; jobs and Telegram keep running.
# Set True to re-enable.   ai_assisted: true
EMAIL_ENABLED = False


def send_email(subject: str, html_body: str) -> bool:
    if not EMAIL_ENABLED:
        print(f"Email disabled (notify.EMAIL_ENABLED=False) - not sent: {subject}")
        return False
    import time as _time
    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"]    = EMAIL_FROM
    msg["To"]      = EMAIL_TO
    msg.attach(MIMEText(html_body, "html"))
    last_err = None
    for attempt in range(1, 4):
        try:
            with smtplib.SMTP("in-v3.mailjet.com", 587, timeout=20) as server:
                server.ehlo()
                server.starttls()
                server.login(SMTP_USER, SMTP_PASS)
                server.sendmail(EMAIL_FROM, EMAIL_TO, msg.as_string())
            return True
        except Exception as e:
            last_err = e
            print(f"Email attempt {attempt}/3 failed: {e}")
            if attempt < 3:
                _time.sleep(10)
    print(f"Email permanently failed after 3 attempts: {last_err}")
    return False


def parse_output(output: str):
    lines = output.splitlines()

    mood = nifty = fii = dii = "—"
    regime_label   = "UNKNOWN"
    universe_count = _UNIVERSE_SIZE
    total_qualified = 0

    for line in lines:
        if "Nifty Trend"    in line: nifty = line.split(":")[-1].strip()
        if "FII Net"        in line: fii   = line.split(":")[-1].strip()
        if "DII Net"        in line: dii   = line.split(":")[-1].strip()
        if "Mood"           in line: mood  = line.split(":")[-1].strip()
        if "Market Regime"  in line:
            raw = line.split(":")[-1].strip()
            for cand in ("BULL", "SIDEWAYS", "BEAR"):
                if cand in raw.upper():
                    regime_label = cand
                    break
        # "N stocks analysed  |  M qualified (bar: ...)"
        if "stocks analysed" in line and "qualified" in line:
            import re
            m_a = re.search(r'(\d+)\s+stocks analysed', line)
            m_q = re.search(r'(\d+)\s+qualified', line)
            if m_a: universe_count  = int(m_a.group(1))
            if m_q: total_qualified = int(m_q.group(1))

    candidates = []
    in_table = header_parsed = False

    for line in lines:
        if "SUMMARY TABLE" in line:
            in_table = True
            continue
        if not in_table:
            continue
        if line.startswith("═") or "⚠" in line:
            continue
        stripped = line.strip()
        if not stripped:
            continue
        if "Symbol" in line and "Score" in line:
            header_parsed = True
            continue
        if header_parsed:
            parts = stripped.split()
            # Skip non-stock rows: symbol must be uppercase letters/digits, price must be numeric
            if len(parts) >= 9 and parts[0].replace('&', '').replace('-', '').isalnum() and parts[0].isupper():
                try:
                    float(parts[1])  # price must be a number
                except ValueError:
                    continue
                try:
                    candidates.append({
                        "symbol":   parts[0],
                        "price":    parts[1],
                        "rsi":      parts[2],
                        "adx":      parts[3],
                        "vol":      parts[4],
                        "rs":       parts[5],
                        "ent_zone": parts[6],   # "490-518" format (entry zone low-high)
                        "stop":     parts[7],
                        "t1":       parts[8],
                        "score":    parts[9] if len(parts) > 9 else "—",
                    })
                except Exception:
                    pass

    if total_qualified == 0:
        total_qualified = len(candidates)

    holding_status = {}
    for h in HOLDINGS:
        in_top = any(h in line for line in lines if line.strip().startswith("#"))
        qualified = any(h in line for line in lines if "SUMMARY" not in line)
        holding_status[h] = "TOP PICK" if in_top else ("qualified" if qualified else "not qualified")

    return mood, nifty, fii, dii, candidates, holding_status, regime_label, universe_count, total_qualified


def _build_ipo_html(ipo_data: dict) -> str:
    """Build the IPO section HTML block for the email."""
    if not ipo_data or ipo_data.get('error'):
        return ""

    mainboard = [i for i in ipo_data.get('mainboard', [])
                 if i.get('status', '').strip().lower() != 'closed']
    sme       = [i for i in ipo_data.get('sme', [])
                 if i.get('status', '').strip().lower() != 'closed']
    recent    = ipo_data.get('recent', [])

    if not mainboard and not sme and not recent:
        return ""

    def _rec_color(rec):
        if 'APPLY' in rec:
            return '#27ae60'
        if 'WATCH' in rec:
            return '#f39c12'
        return '#e74c3c'

    def _gain_color(gain):
        if gain is None:
            return '#7f8c8d'
        return '#27ae60' if gain >= 0 else '#e74c3c'

    def _trend_sym(trend):
        if '🟢' in trend:
            return '▲'
        if '🔴' in trend:
            return '▼'
        return '─'

    mb_rows = ""
    for ipo in mainboard:
        gmp_str  = f"₹{ipo['gmp']:.0f} ({ipo['gmp_pct']:.1f}%)" if ipo['gmp'] else "—"
        rec_col  = _rec_color(ipo['rec'])
        trend_s  = _trend_sym(ipo['trend'])
        mb_rows += f"""
        <tr>
            <td style="padding:7px 10px;font-weight:bold">{ipo['name']}</td>
            <td style="padding:7px 10px;text-align:center">{ipo['status']}</td>
            <td style="padding:7px 10px;text-align:center">{ipo['dates']}</td>
            <td style="padding:7px 10px;text-align:center;font-weight:bold">{gmp_str} {trend_s}</td>
            <td style="padding:7px 10px;text-align:center">{ipo['est_listing']}</td>
            <td style="padding:7px 10px;text-align:center;font-weight:bold;color:{rec_col}">{ipo['rec']}</td>
        </tr>
        <tr style="background:#f8f9fa">
            <td colspan="6" style="padding:3px 10px 8px;font-size:12px;color:#666">
                {ipo['rec_reason']}
            </td>
        </tr>"""

    sme_rows = ""
    for ipo in sme:
        gmp_str  = f"₹{ipo['gmp']:.0f} ({ipo['gmp_pct']:.1f}%)" if ipo['gmp'] else "—"
        rec_col  = _rec_color(ipo['rec'])
        trend_s  = _trend_sym(ipo['trend'])
        sme_rows += f"""
        <tr>
            <td style="padding:7px 10px;font-weight:bold">{ipo['name']}</td>
            <td style="padding:7px 10px;text-align:center">{ipo['type']}</td>
            <td style="padding:7px 10px;text-align:center">{ipo['status']}</td>
            <td style="padding:7px 10px;text-align:center;font-weight:bold">{gmp_str} {trend_s}</td>
            <td style="padding:7px 10px;text-align:center;font-weight:bold;color:{rec_col}">{ipo['rec']}</td>
        </tr>"""

    # Recent IPO listings moved to weekly_review.py — not shown in daily email.

    mainboard_section = ""
    if mainboard:
        mainboard_section = f"""
        <h4 style="margin:15px 0 8px;color:#2c3e50">📋 Mainboard IPOs</h4>
        <table style="width:100%;border-collapse:collapse;font-size:13px">
            <thead>
                <tr style="background:#2c3e50;color:white">
                    <th style="padding:8px 10px;text-align:left">IPO Name</th>
                    <th style="padding:8px 10px">Status</th>
                    <th style="padding:8px 10px">Dates</th>
                    <th style="padding:8px 10px">GMP</th>
                    <th style="padding:8px 10px">Est. Listing</th>
                    <th style="padding:8px 10px">Recommendation</th>
                </tr>
            </thead>
            <tbody>{mb_rows}</tbody>
        </table>"""

    sme_section = ""
    if sme:
        sme_section = f"""
        <h4 style="margin:15px 0 8px;color:#8e44ad">📋 SME IPOs <span style="font-size:11px;color:#e74c3c">(Higher Risk)</span></h4>
        <table style="width:100%;border-collapse:collapse;font-size:13px">
            <thead>
                <tr style="background:#8e44ad;color:white">
                    <th style="padding:8px 10px;text-align:left">IPO Name</th>
                    <th style="padding:8px 10px">Type</th>
                    <th style="padding:8px 10px">Status</th>
                    <th style="padding:8px 10px">GMP</th>
                    <th style="padding:8px 10px">Recommendation</th>
                </tr>
            </thead>
            <tbody>{sme_rows}</tbody>
        </table>"""

    recent_section = ""  # moved to weekly_review.py

    return f"""
    <div style="background:white;padding:20px;margin-top:2px">
        <h3 style="margin:0 0 5px;color:#2c3e50">🏦 IPO Tracker</h3>
        <p style="margin:0 0 12px;font-size:12px;color:#7f8c8d">
            Grey Market Premium (GMP) • Apply/Avoid recommendation • Listing day performance
        </p>
        {mainboard_section}
        {sme_section}
        {recent_section}
        <p style="margin:12px 0 0;font-size:11px;color:#95a5a6">
            ⚠ GMP is unofficial grey market data — not exchange-regulated.
            ⚠ Always check subscription data and DRHP before applying.
            ⚠ SME IPOs have limited liquidity — avoid unless you know the business.
        </p>
    </div>"""


def build_email_html(mood, nifty, fii, dii, candidates, holding_status, now,
                     ipo_data=None, regime_label="UNKNOWN",
                     universe_count=0, total_qualified=None, qual_history=None,
                     sector_rotation_data=None) -> tuple:
    regime_color = {"BULL": "#27ae60", "SIDEWAYS": "#f39c12", "BEAR": "#e74c3c"}.get(regime_label, "#7f8c8d")
    regime_icon  = {"BULL": "🟢", "SIDEWAYS": "🟡", "BEAR": "🔴"}.get(regime_label, "⚪")
    regime_ema_desc = {
        "BULL":     "Nifty is above all key moving averages — uptrend confirmed.",
        "SIDEWAYS": "Nifty is range-bound between its key moving averages.",
        "BEAR":     "Nifty remains below key EMAs — downtrend in force.",
    }.get(regime_label, "Trend direction unclear.")

    inst_positive = mood.upper() == "BULLISH"
    inst_label    = "POSITIVE" if inst_positive else "NEGATIVE"
    inst_color    = "#27ae60" if inst_positive else "#e74c3c"
    inst_icon     = "🟢" if inst_positive else "🔴"

    _interp_map = {
        ("BEAR",     "BULLISH"):  "Institutions accumulated today, but the long-term trend remains bearish. This is common during bear-market dips — not a trend reversal signal.",
        ("BEAR",     "BEARISH"):  "Institutions are net sellers into a bearish trend. Double caution — avoid all new swing entries.",
        ("SIDEWAYS", "BULLISH"):  "Institutional buying in an uncertain market. Wait for Nifty to reclaim its EMAs before adding new positions.",
        ("SIDEWAYS", "BEARISH"):  "Institutions selling in a sideways market. Prefer cash. Only trade the highest-RS setups.",
        ("BULL",     "BULLISH"):  "Strong setup — institutions are buying into an established uptrend. Conditions support fresh swing entries.",
        ("BULL",     "BEARISH"):  "Uptrend intact but institutions took profits today. Likely routine profit-booking — not a trend-reversal signal.",
    }
    interpretation = _interp_map.get(
        (regime_label, mood.upper()),
        "Mixed signals — evaluate each setup on its own merits and keep position sizes conservative.",
    )

    trading_rule = {
        "BEAR":     "Trade only the highest-conviction setups (score 70+). Cap position size at 50% of planned risk.",
        "SIDEWAYS": "High-RS stocks only. Size at 75%. Skip setups in lagging sectors.",
        "BULL":     "All setups valid. Use normal position sizing (100% of planned risk).",
    }.get(regime_label, "Apply standard risk rules — 1% max risk per trade.")

    # Confidence meter (0–100)
    trend_score   = {"BULL": 40, "SIDEWAYS": 20, "BEAR":  0}.get(regime_label, 10)
    breadth_score = {"Bullish": 20, "Sideways": 10, "Bearish": 0}.get(nifty, 10)
    flow_score    = 30 if inst_positive else 0
    vix_score     = 5   # neutral — India VIX not reliably available via yfinance
    conf_pct      = trend_score + breadth_score + flow_score + vix_score

    if conf_pct >= 80:
        conf_bar_color = "#27ae60"
        verdict_icon, verdict_label = "🟢", "Bullish"
        verdict_bg, verdict_fg = "#d4edda", "#155724"
    elif conf_pct >= 60:
        conf_bar_color = "#2980b9"
        verdict_icon, verdict_label = "🔵", "Optimistic"
        verdict_bg, verdict_fg = "#cce5ff", "#004085"
    elif conf_pct >= 40:
        conf_bar_color = "#f39c12"
        verdict_icon, verdict_label = "🟠", "Cautious"
        verdict_bg, verdict_fg = "#fff3cd", "#856404"
    elif conf_pct >= 20:
        conf_bar_color = "#e74c3c"
        verdict_icon, verdict_label = "🔴", "Defensive"
        verdict_bg, verdict_fg = "#f8d7da", "#721c24"
    else:
        conf_bar_color = "#c0392b"
        verdict_icon, verdict_label = "🔴", "Bearish"
        verdict_bg, verdict_fg = "#f8d7da", "#721c24"

    def _dot(score, max_score):
        r = score / max_score if max_score else 0
        return "🟢" if r >= 0.75 else ("🟡" if r >= 0.4 else "🔴")

    trend_dot   = _dot(trend_score, 40)
    breadth_dot = _dot(breadth_score, 20)
    flow_dot    = _dot(flow_score, 30)
    vix_dot     = "🟡"

    run_type = "9 AM" if datetime.now().hour < 12 else "4 PM"
    subject  = f"NSE Screener | {now} | {run_type} | {verdict_label}"

    if total_qualified is None:
        total_qualified = len(candidates)
    if universe_count == 0:
        universe_count = _UNIVERSE_SIZE or total_qualified
    if qual_history is None:
        qual_history = {}

    opp_cards_html    = _build_opp_cards_html(candidates, regime_label, total_qualified)
    scan_html         = _build_scan_summary_html(universe_count, total_qualified, qual_history)
    sector_html       = _build_sector_html(candidates)
    rotation_html     = _build_sector_rotation_html(sector_rotation_data or [])
    calendar_html     = _build_economic_calendar_html()
    ai_summary_html   = _build_ai_summary_html(candidates, regime_label, total_qualified)

    ipo_html = _build_ipo_html(ipo_data) if ipo_data else ""

    html = f"""
    <html><body style="font-family:Arial,sans-serif;max-width:960px;margin:auto;padding:20px;background:#f5f6fa">

    <div style="background:#2c3e50;color:white;padding:20px;border-radius:8px 8px 0 0">
        <h2 style="margin:0">&#128202; Swing Screener</h2>
        <p style="margin:5px 0;opacity:0.8">{now}</p>
    </div>

    <!-- Economic Calendar -->
    {calendar_html}

    <!-- Market Environment -->
    <div style="background:white;padding:20px;border-left:4px solid {regime_color}">
        <h3 style="margin:0 0 16px;color:#2c3e50">&#127758; Market Environment</h3>

        <table style="width:100%;margin-bottom:16px">
            <tr>
                <td style="width:50%;vertical-align:top;padding-right:20px">
                    <div style="font-size:10px;text-transform:uppercase;color:#7f8c8d;letter-spacing:0.8px;margin-bottom:6px">Long-Term Trend</div>
                    <div style="font-size:18px;font-weight:bold;color:{regime_color}">{regime_icon} {regime_label}</div>
                    <div style="font-size:12px;color:#555;margin-top:4px">{regime_ema_desc}</div>
                </td>
                <td style="width:50%;vertical-align:top">
                    <div style="font-size:10px;text-transform:uppercase;color:#7f8c8d;letter-spacing:0.8px;margin-bottom:6px">Institutional Flow</div>
                    <div style="font-size:18px;font-weight:bold;color:{inst_color}">{inst_icon} {inst_label}</div>
                    <div style="font-size:12px;color:#555;margin-top:4px">FII: <b>{fii}</b> &nbsp;|&nbsp; DII: <b>{dii}</b></div>
                </td>
            </tr>
        </table>

        <div style="background:#f8f9fa;padding:10px 14px;border-radius:6px;margin-bottom:14px">
            <div style="font-size:10px;text-transform:uppercase;color:#7f8c8d;letter-spacing:0.8px;margin-bottom:5px">Interpretation</div>
            <div style="font-size:13px;color:#2c3e50;line-height:1.5">{interpretation}</div>
        </div>

        <div style="margin-bottom:14px">
            <div style="font-size:10px;text-transform:uppercase;color:#7f8c8d;letter-spacing:0.8px;margin-bottom:8px">Overall Market Confidence</div>
            <div style="background:#e9ecef;border-radius:4px;height:10px;margin-bottom:5px">
                <div style="background:{conf_bar_color};height:10px;border-radius:4px;width:{conf_pct}%"></div>
            </div>
            <div style="font-size:13px;color:{conf_bar_color};font-weight:bold;margin-bottom:10px">{conf_pct}%</div>
            <table style="font-size:12px;border-spacing:0">
                <tr><td style="padding:2px 12px 2px 0;color:#555;min-width:130px">Trend</td><td>{trend_dot}</td></tr>
                <tr><td style="padding:2px 12px 2px 0;color:#555">Breadth</td><td>{breadth_dot}</td></tr>
                <tr><td style="padding:2px 12px 2px 0;color:#555">Institutional Flow</td><td>{flow_dot}</td></tr>
                <tr><td style="padding:2px 12px 2px 0;color:#555">VIX</td><td>{vix_dot} <span style="color:#aaa;font-size:11px">(data n/a)</span></td></tr>
            </table>
        </div>

        <div style="margin-bottom:14px">
            <span style="display:inline-block;background:{verdict_bg};color:{verdict_fg};padding:7px 16px;border-radius:20px;font-size:13px;font-weight:bold">
                {verdict_icon} Overall Verdict: {verdict_label}
            </span>
        </div>

        <div style="background:#fff3cd;padding:10px 14px;border-radius:6px;border-left:3px solid #f39c12">
            <div style="font-size:10px;text-transform:uppercase;color:#7f8c8d;letter-spacing:0.8px;margin-bottom:4px">Today's Trading Rule</div>
            <div style="font-size:13px;color:#856404;font-weight:500">{trading_rule}</div>
        </div>
    </div>

    <!-- Market Scan Summary -->
    {scan_html}

    <!-- Sector Breakdown (candidates) -->
    {sector_html}

    <!-- Sector Rotation (Nifty index momentum) -->
    {rotation_html}

    <!-- Swing Opportunities — tiered -->
    <div style="background:white;padding:20px;margin-top:2px">
        <h3 style="margin:0 0 15px;color:#2c3e50">&#127919; Swing Opportunities ({total_qualified} qualifying today)</h3>
        {opp_cards_html}
    </div>

    <!-- IPO Watch -->
    {ipo_html}

    <!-- AI Summary -->
    {ai_summary_html}

    <!-- Footer -->
    <div style="background:#f8f9fa;padding:15px;margin-top:2px;border-radius:0 0 8px 8px;font-size:12px;color:#7f8c8d;text-align:center">
        Swing Screener &nbsp;&#8212;&nbsp; Market intelligence report &nbsp;&#8212;&nbsp; Data via Yahoo Finance &amp; Screener.in<br>
        &#9432;&nbsp; All setups are for analysis only. Apply your own risk rules before entering any trade.
    </div>

    </body></html>
    """
    return subject, html


def build_telegram_message(mood, nifty, fii, dii, candidates, holding_status,
                           ipo_data=None, regime_label="UNKNOWN") -> str:
    now = datetime.now().strftime("%d %b %Y  %I:%M %p")
    _tg_regime_icon = {"BULL": "🟢", "SIDEWAYS": "🟡", "BEAR": "🔴"}.get(regime_label, "⚪")
    _tg_flow_icon   = "🟢" if mood.upper() == "BULLISH" else "🔴"
    _tg_flow_label  = "POSITIVE" if mood.upper() == "BULLISH" else "NEGATIVE"
    _tg_rule        = {"BEAR": "size 50%", "SIDEWAYS": "size 75%", "BULL": "size 100%"}.get(regime_label, "")

    parts = [
        f"📊 <b>NSE SWING SCREENER</b>",
        f"🕐 {now}",
        f"",
        f"{_tg_regime_icon} <b>Long-Term Trend:</b> {regime_label}",
        f"{_tg_flow_icon} <b>Institutional Flow:</b> {_tg_flow_label}  (FII: {fii}  DII: {dii})",
        f"⚠ <b>Rule:</b> {_tg_rule}" if _tg_rule else "",
        f"",
        f"🎯 <b>Top Picks</b>",
    ]
    medals = ["🥇", "🥈", "🥉"]
    PATTERN_ICONS = {
        'hammer':           '🔨',
        'bullish_engulfing':'🕯',
        'inside_bar':       '📦',
        'nr7':              '📊',
        'breakout_52w':     '🚀',
        'breakout_20d':     '⚡',
    }
    for i, c in enumerate(candidates[:3]):
        medal  = medals[i] if i < 3 else f"{i+1}."
        stars  = _star_rating(int(c['score']))
        pats   = c.get('patterns', [])
        pat_str = '  ' + ' '.join(PATTERN_ICONS.get(p, '') for p in pats[:3]) if pats else ''
        parts.append(
            f"{medal} <b>{c['symbol']}</b> ({c['score']}/100)  {stars}{pat_str}\n"
            f"   Zone ₹{c.get('ent_zone', '—')} | Stop ₹{c['stop']} | T1 ₹{c['t1']}\n"
            f"   Vol:{c['vol']}  RS:{c['rs']}"
        )

    parts += ["", "💼 <b>Holdings</b>"]
    for h, status in holding_status.items():
        icon = "📈" if "TOP" in status else ("✓" if "qualified" in status else "–")
        parts.append(f"  {icon} {h}: {status}")

    # IPO snapshot — only APPLY or open mainboard IPOs
    if ipo_data and not ipo_data.get('error'):
        apply_ipos = [
            i for i in ipo_data.get('mainboard', [])
            if 'APPLY' in i.get('rec', '') and i.get('status') in ('Open', 'Upcoming')
        ]
        if apply_ipos:
            parts += ["", "🏦 <b>IPO Alerts (Mainboard — APPLY)</b>"]
            for ipo in apply_ipos[:3]:
                gmp_str = f"+{ipo['gmp_pct']:.1f}% GMP" if ipo['gmp_pct'] else "GMP 0%"
                parts.append(
                    f"  ✓ <b>{ipo['name']}</b>  ({gmp_str})\n"
                    f"     Price: ₹{ipo['price_band']:.0f}  |  {ipo['status']}  |  {ipo['dates']}"
                )

    parts += ["", "⚠ Enter after 9:45 AM. 1% risk max."]
    return "\n".join(parts)


def main():
    script_dir = os.path.dirname(os.path.abspath(__file__))
    now = datetime.now().strftime("%d %b %Y  %I:%M %p")

    print(f"Running screener... {datetime.now().strftime('%H:%M:%S')}")
    try:
        result = subprocess.run(
            [sys.executable, "main.py", "--fast"],
            capture_output=True, text=True, cwd=script_dir, timeout=300,
        )
    except subprocess.TimeoutExpired:
        print("[notify] AppleScript timed out")
        return False
    output = result.stdout

    log_path = os.path.expanduser("~/screener_log.txt")
    with open(log_path, "a") as f:
        f.write(f"\n{'='*60}\nRun: {datetime.now()}\n")
        f.write(output)

    mood, nifty, fii, dii, candidates, holding_status, regime_label, universe_count, total_qualified = parse_output(output)

    _save_qual_history(total_qualified)

    # Enrich candidates with screener.in data (FII, DII, Promoter, ROCE)
    scr_data = {}
    if scr_fetch_batch and candidates:
        print("Fetching screener.in data...", end=' ', flush=True)
        try:
            syms = [c['symbol'] for c in candidates]
            scr_data = scr_fetch_batch(syms)
            print(f"done  [{len(scr_data)} stocks]")
        except Exception as e:
            print(f"failed [{e}]")
    for c in candidates:
        c['scr'] = scr_data.get(c['symbol'], {})

    # Assign sector ranks within each sector (pure dict lookup — fast)
    _compute_sector_ranks(candidates)

    # Enrich top candidates: chart patterns + corporate events (V5.0 / V5.2)
    print("Fetching yfinance data for top candidates...", end=' ', flush=True)
    _enrich_candidates(candidates[:10])
    print("done")

    # News sentiment (Google News RSS — lightweight, best-effort)
    print("Fetching news sentiment...", end=' ', flush=True)
    _enrich_news_sentiment(candidates[:10])
    print("done")

    # Sector rotation (Nifty sector indices)
    print("Fetching sector rotation...", end=' ', flush=True)
    sector_rotation_data = []
    try:
        from sector_rotation import get_sector_strength
        sector_rotation_data = get_sector_strength()
        print(f"done  [{len(sector_rotation_data)} sectors]")
    except Exception as e:
        print(f"failed [{e}]")

    # Fetch IPO data separately (fresh data, not from text parse)
    ipo_data = None
    if get_ipo_data is not None:
        print("Fetching IPO data...", end=' ', flush=True)
        try:
            ipo_data = get_ipo_data()
            mb  = len(ipo_data.get('mainboard', []))
            sme = len(ipo_data.get('sme', []))
            print(f"done  [{mb} mainboard  |  {sme} SME]")
        except Exception as e:
            print(f"failed [{e}]")

    # Email
    qual_history = _load_qual_history()
    subject, html = build_email_html(mood, nifty, fii, dii, candidates, holding_status,
                                     now, ipo_data=ipo_data, regime_label=regime_label,
                                     universe_count=universe_count, total_qualified=total_qualified,
                                     qual_history=qual_history,
                                     sector_rotation_data=sector_rotation_data)
    sent_email = send_email(subject, html)
    print("✓ Email sent" if sent_email else "✗ Email failed")

    # Telegram
    tg_msg = build_telegram_message(mood, nifty, fii, dii, candidates, holding_status,
                                    ipo_data=ipo_data, regime_label=regime_label)
    sent_tg = send_telegram(tg_msg)
    if sent_tg == 'sent':
        print("✓ Telegram sent")
    elif sent_tg == 'disabled':
        print("— Telegram disabled")
    else:
        print("✗ Telegram failed (network blocked)")


if __name__ == "__main__":
    main()
