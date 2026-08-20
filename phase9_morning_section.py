"""
phase9_morning_section.py — Phase 9 morning brief helpers.

Read-only access to phase9.db plus formatting/tagging helpers for
morning_brief.py. No broker calls, no writes, paper-only reporting.
"""

from __future__ import annotations

import html
import os
import sqlite3
from datetime import datetime
from typing import Any, Dict, List, Optional

from ist import IST as _IST
_DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "phase9.db")

_TIER_LABELS = {
    "CONFLUENCE": "CONFLUENCE — Vivek + Our Strategy",
    "VIVEK ONLY": "VIVEK ONLY — Paper Position",
    "OUR ONLY": "OUR ONLY — Shadow Watchlist",
}

_TIER_ORDER = {
    "CONFLUENCE": 0,
    "VIVEK ONLY": 1,
    "OUR ONLY": 2,
    None: 3,
}


def _ist_today() -> str:
    return datetime.now(_IST).strftime("%Y-%m-%d")


def _empty_phase9_data(error: Optional[str] = None) -> dict:
    return {
        "vivek_signals": [],
        "our_crossups": [],
        "confluence": [],
        "open_positions": [],
        "run_log": None,
        "today": _ist_today(),
        "error": error,
    }


def _connect_read_only(db_path: str) -> sqlite3.Connection:
    uri = "file:{0}?mode=ro".format(os.path.abspath(db_path))
    return sqlite3.connect(uri, uri=True)


def _fetch_all(conn: sqlite3.Connection, sql: str, params: tuple = ()) -> List[dict]:
    return [dict(row) for row in conn.execute(sql, params).fetchall()]


def _safe_float(value: Any) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def _format_pnl(value: Any) -> str:
    pnl = _safe_float(value)
    sign = "+" if pnl > 0 else ""
    return "{0}₹{1:,.0f}".format(sign, pnl)


def _format_time_ist(value: Any) -> str:
    if not value:
        return "—"
    text = str(value).strip()
    candidates = [
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d %H:%M:%S.%f",
        "%Y-%m-%dT%H:%M:%S",
        "%Y-%m-%dT%H:%M:%S.%f",
        "%Y-%m-%dT%H:%M:%S%z",
        "%Y-%m-%dT%H:%M:%S.%f%z",
    ]
    for fmt in candidates:
        try:
            parsed = datetime.strptime(text, fmt)
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=_IST)
            else:
                parsed = parsed.astimezone(_IST)
            return parsed.strftime("%I:%M %p").lstrip("0") + " IST"
        except ValueError:
            continue
    return text


def _symbols(rows: List[dict], key: str = "symbol") -> set:
    return {str(row.get(key, "")).upper() for row in rows if row.get(key)}


def tag_opportunities(opportunities: list, p9_data: dict) -> list:
    """Add Phase 9 strategy tier tags to top opportunities without mutating input."""
    p9_data = p9_data or {}
    confluence = {sym.upper() for sym in (p9_data.get("confluence") or []) if sym}
    vivek_set = _symbols(p9_data.get("vivek_signals") or []) - confluence
    our_set   = _symbols(p9_data.get("our_crossups") or []) - confluence - vivek_set

    tagged: List[dict] = []
    for idx, opportunity in enumerate(opportunities or []):
        row = dict(opportunity)
        symbol = str(row.get("symbol", "")).upper()
        if symbol in confluence:
            tier = "CONFLUENCE"
        elif symbol in vivek_set:
            tier = "VIVEK ONLY"
        elif symbol in our_set:
            tier = "OUR ONLY"
        else:
            tier = None
        row["strategy_tier"] = tier
        row["strategy_tag"]  = _TIER_LABELS.get(tier)
        row["_sort_idx"]     = idx
        tagged.append(row)

    tagged.sort(key=lambda r: (_TIER_ORDER.get(r.get("strategy_tier"), 3), r["_sort_idx"]))
    for row in tagged:
        row.pop("_sort_idx", None)
    return tagged


def get_phase9_morning_data() -> dict:
    """
    Load Phase 9 morning data from phase9.db in read-only mode.
    Returns an error-bearing empty structure instead of raising.
    """
    if not os.path.exists(_DB_PATH):
        return _empty_phase9_data("phase9.db not found")

    conn = None
    today = _ist_today()
    try:
        conn = _connect_read_only(_DB_PATH)
        conn.row_factory = sqlite3.Row

        vivek_signals = _fetch_all(
            conn,
            "SELECT * FROM p9_vivek_positions "
            "WHERE status='OPEN' AND signal_date=? "
            "ORDER BY COALESCE(signal_timestamp, '') DESC, symbol ASC",
            (today,),
        )
        our_crossups = _fetch_all(
            conn,
            "SELECT * FROM p9_our_shadow "
            "WHERE signal_date=? AND our_crossup=1 "
            "ORDER BY COALESCE(signal_timestamp, '') DESC, symbol ASC",
            (today,),
        )
        open_positions = _fetch_all(
            conn,
            "SELECT * FROM p9_vivek_positions "
            "WHERE status='OPEN' "
            "ORDER BY signal_date DESC, COALESCE(signal_timestamp, '') DESC, symbol ASC"
        )
        run_rows = _fetch_all(
            conn,
            # Order by run_id (ISO date, sorts chronologically) not run_timestamp:
            # run_timestamp is a time-of-day-only string ("HH:MM:SS IST") with no
            # date, so a 10:09 run from an earlier day would otherwise outrank a
            # 09:25 run from today and surface a stale row as "latest".
            "SELECT * FROM p9_run_log "
            "ORDER BY run_id DESC, COALESCE(run_timestamp, '') DESC, id DESC LIMIT 1"
        )
        run_log = run_rows[0] if run_rows else None

        confluence = sorted(_symbols(vivek_signals) & _symbols(our_crossups))
        return {
            "vivek_signals": vivek_signals,
            "our_crossups": our_crossups,
            "confluence": confluence,
            "open_positions": open_positions,
            "run_log": run_log,
            "today": today,
            "error": None,
        }
    except Exception as exc:
        return _empty_phase9_data(str(exc))
    finally:
        if conn is not None:
            conn.close()


def get_vivek_primary_action(p9_data: dict) -> dict:
    """
    Determine VIVEK's primary trading action for today's morning report.

    Returns:
        action: 'TRADE' | 'WAIT'
        reason: 'confirmed_buy' | 'no_confirmed_buy' | 'stale_data' | 'no_data'
        signals: list of confirmed-buy rows (for TRADE action)
        stale:   bool — True if data_fresh is False in the run log
        open_positions: list of existing open VIVEK positions
    """
    if not p9_data or p9_data.get('error'):
        return {
            'action': 'WAIT', 'reason': 'no_data',
            'signals': [], 'stale': False, 'open_positions': [],
        }

    run_log = p9_data.get('run_log') or {}
    is_stale = not bool(run_log.get('data_fresh', True))
    vivek_signals = list(p9_data.get('vivek_signals') or [])
    open_positions = list(p9_data.get('open_positions') or [])

    if is_stale:
        return {
            'action': 'WAIT', 'reason': 'stale_data',
            'signals': vivek_signals, 'stale': True,
            'open_positions': open_positions,
        }

    if vivek_signals:
        return {
            'action': 'TRADE', 'reason': 'confirmed_buy',
            'signals': vivek_signals, 'stale': False,
            'open_positions': open_positions,
        }

    return {
        'action': 'WAIT', 'reason': 'no_confirmed_buy',
        'signals': [], 'stale': False,
        'open_positions': open_positions,
    }
    """
    Add Phase 9 strategy tier tags to top opportunities without mutating input.
    """
    p9_data = p9_data or {}
    confluence = {sym.upper() for sym in (p9_data.get("confluence") or []) if sym}
    vivek_only = _symbols(p9_data.get("vivek_signals") or []) - confluence
    our_only = _symbols(p9_data.get("our_crossups") or []) - confluence - vivek_only

    tagged: List[dict] = []
    for idx, opportunity in enumerate(opportunities or []):
        row = dict(opportunity)
        symbol = str(row.get("symbol", "")).upper()
        tier = None
        if symbol in confluence:
            tier = "CONFLUENCE"
        elif symbol in vivek_only:
            tier = "VIVEK ONLY"
        elif symbol in our_only:
            tier = "OUR ONLY"

        row["strategy_tier"] = tier
        row["strategy_tag"] = _TIER_LABELS.get(tier)
        row["_sort_idx"] = idx
        tagged.append(row)

    tagged.sort(key=lambda row: (_TIER_ORDER.get(row.get("strategy_tier"), 3), row["_sort_idx"]))
    for row in tagged:
        row.pop("_sort_idx", None)
    return tagged


def format_phase9_morning_html(p9_data: dict) -> str:
    """
    Build the Phase 9 HTML section for the morning email.

    Hierarchy displayed:
      🥇 VIVEK PRIMARY  — CONFIRMED_BUY signals or WAIT
      ⭐ CONFLUENCE      — symbols both strategies agree on
      🔬 OUR RESEARCH   — OUR shadow signals (NOT actionable)
    """
    if not p9_data or p9_data.get('error'):
        return ''

    vivek_action = get_vivek_primary_action(p9_data)
    run_log = p9_data.get('run_log') or {}
    our_crossups = p9_data.get('our_crossups') or []
    confluence_syms = {sym.upper() for sym in (p9_data.get('confluence') or []) if sym}

    # ── Metadata row ──────────────────────────────────────────────────────────
    run_ts = _format_time_ist(run_log.get('run_timestamp'))
    source = html.escape(str(run_log.get('data_source') or '—'))
    n_sym  = html.escape(str(run_log.get('symbols_processed') or 0))
    fresh  = 'Fresh' if run_log.get('data_fresh') else 'Stale'
    meta_color = '#e74c3c' if fresh == 'Stale' else '#27ae60'
    meta_line = (
        f'<span style="color:#7f8c8d;font-size:12px">'
        f'Run: {html.escape(run_ts)} &nbsp;&#124;&nbsp; {n_sym} symbols '
        f'&nbsp;&#124;&nbsp; Data: {source} '
        f'<strong style="color:{meta_color}">({html.escape(fresh)})</strong>'
        f'</span>'
    )

    # ── Stale data warning ────────────────────────────────────────────────────
    stale_warning = ''
    if vivek_action.get('stale'):
        stale_warning = '''
        <div style="background:#fdf2e4;border-left:4px solid #e67e22;border-radius:4px;
                    padding:10px 14px;margin-bottom:12px">
          <strong style="color:#e67e22">&#9888; DATA STATUS: STALE</strong>
          <div style="font-size:12px;color:#7f8c8d;margin-top:4px">
            VIVEK signals are not considered actionable until fresh market data is available.
          </div>
        </div>'''

    # ── 1. VIVEK PRIMARY ──────────────────────────────────────────────────────
    va = vivek_action.get('action', 'WAIT')
    vivek_signals = vivek_action.get('signals') or []
    open_positions = vivek_action.get('open_positions') or []

    if va == 'TRADE':
        action_badge_color = '#1a6e2e'
        action_badge_bg    = '#d4edda'
        action_label       = '&#9989; CONFIRMED_BUY'
        action_sub         = 'Paper position created'
    elif vivek_action.get('reason') == 'stale_data':
        action_badge_color = '#e67e22'
        action_badge_bg    = '#fef9ec'
        action_label       = '&#9888; STALE DATA'
        action_sub         = 'Cannot confirm entries'
    else:
        action_badge_color = '#7f8c8d'
        action_badge_bg    = '#f8f9fa'
        action_label       = '&#9208; WAIT'
        action_sub         = 'No CONFIRMED_BUY today'

    def _vivek_signal_row(row: dict) -> str:
        sym = html.escape(str(row.get('symbol', '—')))
        ts  = _format_time_ist(row.get('signal_timestamp'))
        pnl = row.get('unrealized_pnl')
        pnl_s = _format_pnl(pnl) if pnl is not None else '—'
        return (
            f'<tr style="border-bottom:1px solid #e9ecef">'
            f'<td style="padding:5px 8px;font-weight:bold">{sym}</td>'
            f'<td style="padding:5px 8px;color:#7f8c8d;font-size:11px">{html.escape(ts)}</td>'
            f'<td style="padding:5px 8px;color:#27ae60;font-size:11px">{html.escape(pnl_s)}</td>'
            f'</tr>'
        )

    vivek_signals_html = ''
    if vivek_signals:
        rows_html = ''.join(_vivek_signal_row(r) for r in vivek_signals)
        vivek_signals_html = (
            f'<table style="font-size:13px;width:100%;border-collapse:collapse;margin-top:6px">'
            f'<thead><tr style="background:#f0f7f0">'
            f'<th style="padding:4px 8px;text-align:left;color:#7f8c8d;font-size:10px;text-transform:uppercase">Symbol</th>'
            f'<th style="padding:4px 8px;text-align:left;color:#7f8c8d;font-size:10px;text-transform:uppercase">Signal time</th>'
            f'<th style="padding:4px 8px;text-align:left;color:#7f8c8d;font-size:10px;text-transform:uppercase">P&amp;L</th>'
            f'</tr></thead><tbody>{rows_html}</tbody></table>'
        )
    else:
        vivek_signals_html = '<div style="color:#7f8c8d;font-size:13px;margin-top:4px">None today.</div>'

    open_pos_html = ''
    if open_positions:
        rows_html = ''.join(_vivek_signal_row(r) for r in open_positions)
        open_pos_html = (
            f'<div style="margin-top:8px;font-size:12px;color:#7f8c8d">Open positions:</div>'
            f'<table style="font-size:12px;width:100%;border-collapse:collapse">'
            f'<tbody>{rows_html}</tbody></table>'
        )

    vivek_section = f'''
    <div style="background:#f0f7f0;border-left:4px solid #1a6e2e;border-radius:4px;
                padding:12px 16px;margin-bottom:10px">
      <div style="font-size:13px;font-weight:700;color:#1a6e2e;margin-bottom:6px">
        &#127941; VIVEK PRIMARY
      </div>
      <div style="display:inline-block;background:{action_badge_bg};color:{action_badge_color};
                  font-weight:bold;font-size:13px;padding:4px 12px;border-radius:12px;margin-bottom:6px">
        {action_label}
      </div>
      <div style="font-size:11px;color:{action_badge_color};margin-bottom:8px">{action_sub}</div>
      {vivek_signals_html}
      {open_pos_html}
    </div>'''

    # ── 2. CONFLUENCE ─────────────────────────────────────────────────────────
    confluence_items = sorted(confluence_syms)
    if confluence_items:
        conf_list = ', '.join(html.escape(s) for s in confluence_items)
        confluence_section = f'''
    <div style="background:#eafaf1;border-left:4px solid #27ae60;border-radius:4px;
                padding:10px 14px;margin-bottom:10px">
      <div style="font-size:13px;font-weight:700;color:#155724;margin-bottom:4px">
        &#11088; CONFLUENCE — VIVEK + OUR agree
      </div>
      <div style="font-size:13px;color:#155724">{conf_list}</div>
    </div>'''
    else:
        confluence_section = f'''
    <div style="background:#f8f9fa;border-left:4px solid #dee2e6;border-radius:4px;
                padding:8px 14px;margin-bottom:10px">
      <div style="font-size:12px;color:#7f8c8d">
        &#11088; CONFLUENCE: <em>none</em>
      </div>
    </div>'''

    # ── 3. OUR RESEARCH / SHADOW ──────────────────────────────────────────────
    our_only_rows = [
        r for r in our_crossups
        if str(r.get('symbol', '')).upper() not in confluence_syms
    ]

    if our_only_rows:
        our_rows_html = ''.join(
            f'<tr style="border-bottom:1px solid #f0e9c8">'
            f'<td style="padding:4px 8px;font-weight:bold">{html.escape(str(r.get("symbol","—")))}</td>'
            f'<td style="padding:4px 8px;color:#7f8c8d">score={float(r.get("our_score",0)):.0f}</td>'
            f'<td style="padding:4px 8px;color:#7f8c8d">VIVEK={html.escape(str(r.get("vivek_state","HOLD")))}</td>'
            f'</tr>'
            for r in our_only_rows
        )
        our_table = (
            f'<table style="font-size:12px;width:100%;border-collapse:collapse;margin-top:6px">'
            f'<tbody>{our_rows_html}</tbody></table>'
        )
    else:
        our_table = '<div style="font-size:13px;color:#7f8c8d;margin-top:4px">None today.</div>'

    our_section = f'''
    <div style="background:#fffde7;border-left:4px solid #f0c030;border-radius:4px;
                padding:10px 14px;margin-bottom:6px">
      <div style="font-size:13px;font-weight:700;color:#5a4a00;margin-bottom:2px">
        &#128300; OUR RESEARCH / SHADOW
      </div>
      <div style="font-size:11px;color:#7f8c8d;margin-bottom:6px">
        &#9888; These are NOT VIVEK-approved entries. Research / shadow only.
      </div>
      {our_table}
    </div>'''

    return f'''
    <div style="background:white;padding:20px;margin-top:2px">
      <h3 style="margin:0 0 10px;color:#2c3e50;font-family:Arial,sans-serif">
        &#128203; Strategy Decision
      </h3>
      {meta_line}
      <div style="margin-top:12px">
        {stale_warning}
        {vivek_section}
        {confluence_section}
        {our_section}
      </div>
    </div>'''


def format_phase9_morning_text(p9_data: dict) -> str:
    """
    Render a plain-text Phase 9 block for the CLI morning brief.
    Hierarchy: VIVEK PRIMARY → CONFLUENCE → OUR RESEARCH / SHADOW
    """
    W = 74
    lines = [
        "═" * W,
        "  STRATEGY DECISION  (VIVEK primary · OUR shadow)",
        "═" * W,
    ]

    if not p9_data:
        lines += ["  No Phase 9 data available.", "═" * W]
        return "\n".join(lines)

    if p9_data.get("error"):
        lines += [f"  Phase 9 data unavailable: {p9_data.get('error')}", "═" * W]
        return "\n".join(lines)

    vivek_action = get_vivek_primary_action(p9_data)
    run_log = p9_data.get("run_log") or {}
    confluence = sorted(sym for sym in (p9_data.get("confluence") or []) if sym)
    confluence_set = {s.upper() for s in confluence}
    our_crossups = p9_data.get("our_crossups") or []

    our_only = [
        "{0} score={1:.0f}".format(
            str(r.get("symbol", "—")),
            float(r.get("our_score") or 0),
        )
        for r in our_crossups
        if str(r.get("symbol", "")).upper() not in confluence_set
    ]

    # Run status
    lines.append(
        "  Run: {0} | {1} symbols | Data: {2} ({3})".format(
            _format_time_ist(run_log.get("run_timestamp")),
            run_log.get("symbols_processed") or 0,
            run_log.get("data_source") or "—",
            "Fresh" if run_log.get("data_fresh") else "STALE ⚠",
        )
    )

    # Stale warning
    if vivek_action.get("stale"):
        lines += [
            "",
            "  ⚠  DATA STATUS: STALE",
            "  VIVEK signals are not considered actionable until fresh data is available.",
        ]

    # VIVEK PRIMARY
    lines.append("")
    lines.append("  🥇  VIVEK PRIMARY")
    lines.append("  " + "─" * (W - 2))
    va = vivek_action.get("action", "WAIT")
    if va == "TRADE":
        sigs = [str(r.get("symbol", "?")) for r in vivek_action.get("signals") or []]
        lines.append("  ✅ CONFIRMED_BUY: {0}".format(", ".join(sigs)))
    elif vivek_action.get("reason") == "stale_data":
        lines.append("  ⚠  WAIT — data is stale, cannot confirm entries")
    else:
        lines.append("  ⏸  WAIT — no CONFIRMED_BUY today")

    open_pos = vivek_action.get("open_positions") or []
    if open_pos:
        lines.append(
            "  Open positions: {0}".format(
                ", ".join(str(r.get("symbol", "?")) for r in open_pos)
            )
        )

    # CONFLUENCE
    lines.append("")
    lines.append("  ⭐  CONFLUENCE — VIVEK + OUR agree")
    lines.append("  " + "─" * (W - 2))
    lines.append("  {0}".format(", ".join(confluence) or "none"))

    # OUR RESEARCH
    lines.append("")
    lines.append("  🔬  OUR RESEARCH / SHADOW — NOT ACTIONABLE")
    lines.append("  " + "─" * (W - 2))
    lines.append("  {0}".format(", ".join(our_only) or "none"))

    lines.append("")
    lines.append("═" * W)
    return "\n".join(lines)
