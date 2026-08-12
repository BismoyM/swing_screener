"""
vivek_entry_section.py — Strategy tier data for the 09:50 entry report.

Reads (read-only):
  swing_paper_trading.db  — today's VIVEK CONFIRMED_BUY positions (opened at 09:30)
  phase9.db               — OUR shadow crossup signals from latest run

Tiers:
  CONFLUENCE   — symbol in both VIVEK positions AND OUR shadow (⭐ highest)
  VIVEK ONLY   — symbol in VIVEK positions, not in OUR shadow   (🥇 primary)
  OUR ONLY     — symbol in OUR shadow, not in VIVEK positions   (🔬 research)

Returns a dict consumed by entry_report.format_entry_report / format_entry_html.
Never modifies any database.
"""

from __future__ import annotations

import logging
import sqlite3
from datetime import date, datetime
from pathlib import Path
from typing import Dict, List, Optional

logger = logging.getLogger(__name__)

_PAPER_DB = Path(__file__).parent / "swing_paper_trading.db"
_PHASE9_DB = Path(__file__).parent / "phase9.db"
_VIVEK_VERSION = "vivek_v1"
# Look back this many days for OUR shadow signals (phase9 may not run every day)
_OUR_LOOKBACK_DAYS = 3


# ── Read helpers ──────────────────────────────────────────────────────────────

def _paper_rows(sql: str, params=()) -> List[Dict]:
    """Read from swing_paper_trading.db. Returns [] if DB or table missing."""
    if not _PAPER_DB.exists():
        return []
    try:
        uri = f"file:{_PAPER_DB}?mode=ro"
        con = sqlite3.connect(uri, uri=True)
        con.row_factory = sqlite3.Row
        rows = [dict(r) for r in con.execute(sql, params).fetchall()]
        con.close()
        return rows
    except Exception as exc:
        logger.debug("vivek_entry_section paper_db read: %s", exc)
        return []


def _phase9_rows(sql: str, params=()) -> List[Dict]:
    """Read from phase9.db. Returns [] if DB or table missing."""
    if not _PHASE9_DB.exists():
        return []
    try:
        uri = f"file:{_PHASE9_DB}?mode=ro"
        con = sqlite3.connect(uri, uri=True)
        con.row_factory = sqlite3.Row
        rows = [dict(r) for r in con.execute(sql, params).fetchall()]
        con.close()
        return rows
    except Exception as exc:
        logger.debug("vivek_entry_section phase9_db read: %s", exc)
        return []


# ── Data fetchers ─────────────────────────────────────────────────────────────

def _get_vivek_positions_today() -> List[Dict]:
    """
    Return VIVEK positions opened today.
    These represent today's CONFIRMED_BUY signals that the 09:30 runner acted on.
    """
    today = date.today().isoformat()
    return _paper_rows(
        """
        SELECT symbol, entry_date, entry_price, stop_loss,
               target_1, target_2, target_3, shares, risk_amount
        FROM positions
        WHERE strategy_version = ?
          AND entry_date = ?
          AND status = 'OPEN'
        ORDER BY symbol
        """,
        (_VIVEK_VERSION, today),
    )


def _get_vivek_open_positions() -> List[Dict]:
    """Return all currently open VIVEK positions (any date)."""
    return _paper_rows(
        """
        SELECT symbol, entry_date, entry_price, stop_loss,
               target_1, target_2, target_3, shares, risk_amount,
               unrealised_pnl, unrealised_pct, last_price
        FROM positions
        WHERE strategy_version = ?
          AND status = 'OPEN'
        ORDER BY entry_date DESC
        """,
        (_VIVEK_VERSION,),
    )


def _get_our_shadow_recent() -> List[Dict]:
    """
    Return OUR shadow signals from the most recent phase9 run(s).
    Falls back to last _OUR_LOOKBACK_DAYS days if today has no run.
    """
    return _phase9_rows(
        """
        SELECT s.symbol, s.signal_date, s.our_score, s.our_crossup,
               s.vivek_state, s.confluence_score,
               r.run_date
        FROM p9_our_shadow s
        JOIN p9_run_log r ON r.run_id = s.run_id
        WHERE r.run_date >= date('now', ?)
          AND s.our_crossup = 1
        ORDER BY s.confluence_score DESC, s.our_score DESC
        """,
        (f"-{_OUR_LOOKBACK_DAYS} days",),
    )


# ── Tier classifier ───────────────────────────────────────────────────────────

def get_vivek_entry_data() -> Dict:
    """
    Build the strategy tier payload for the entry report.

    Returns:
        vivek_today     list[dict]  — positions opened today by vivek runner
        vivek_open      list[dict]  — all open VIVEK positions
        our_shadow      list[dict]  — recent OUR shadow signals
        confluence      list[dict]  — symbols in both VIVEK today AND OUR shadow
        vivek_only      list[dict]  — symbols in VIVEK today, not OUR shadow
        our_only        list[dict]  — symbols in OUR shadow, not VIVEK today
        has_vivek       bool
        has_our         bool
        has_confluence  bool
        generated_at    str
    """
    vivek_today = _get_vivek_positions_today()
    vivek_open  = _get_vivek_open_positions()
    our_shadow  = _get_our_shadow_recent()

    vivek_symbols = {p["symbol"] for p in vivek_today}
    our_symbols   = {s["symbol"] for s in our_shadow}

    # Build lookup maps
    vivek_by_sym = {p["symbol"]: p for p in vivek_today}
    our_by_sym   = {s["symbol"]: s for s in our_shadow}

    confluence_syms = vivek_symbols & our_symbols
    vivek_only_syms = vivek_symbols - our_symbols
    our_only_syms   = our_symbols   - vivek_symbols

    confluence = [
        {"vivek": vivek_by_sym[sym], "our": our_by_sym[sym], "symbol": sym}
        for sym in sorted(confluence_syms)
    ]
    vivek_only = [vivek_by_sym[sym] for sym in sorted(vivek_only_syms)]
    our_only   = [our_by_sym[sym]   for sym in sorted(our_only_syms)]

    return {
        "vivek_today":    vivek_today,
        "vivek_open":     vivek_open,
        "our_shadow":     our_shadow,
        "confluence":     confluence,
        "vivek_only":     vivek_only,
        "our_only":       our_only,
        "has_vivek":      bool(vivek_today),
        "has_our":        bool(our_shadow),
        "has_confluence": bool(confluence),
        "generated_at":   datetime.now().strftime("%Y-%m-%d %H:%M"),
    }


# ── Text formatter ────────────────────────────────────────────────────────────

def format_vivek_text(data: Dict) -> str:
    """Plain-text VIVEK strategy section for format_entry_report()."""
    lines: List[str] = []
    W = 72

    def add(s: str = "") -> None:
        lines.append(s)

    confluence = data.get("confluence", [])
    vivek_only = data.get("vivek_only", [])
    our_only   = data.get("our_only",   [])
    vivek_open = data.get("vivek_open", [])

    has_any = confluence or vivek_only or our_only or vivek_open

    add("")
    add("  STRATEGY SIGNALS  —  VIVEK PRIMARY")
    add("  " + "─" * (W - 2))

    if not has_any:
        add("  No VIVEK CONFIRMED_BUY today. No OUR shadow signals.")
        add("  (VIVEK paper runner executes at 09:30 — check vivek_paper_runner.log)")
        add("")
        return "\n".join(lines)

    # ── VIVEK CONFIRMED_BUY (new positions today) ─────────────────────────────
    new_today = list(confluence) + [{"vivek": v, "symbol": v["symbol"]} for v in vivek_only]
    if new_today:
        add("")
        add("  🥇  PRIMARY — VIVEK CONFIRMED_BUY  (new position today)")
        for item in new_today:
            pos = item.get("vivek") or item
            sym  = pos.get("symbol", "?")
            tier = "⭐ CONFLUENCE" if item.get("our") else "🟢 VIVEK ONLY"
            ep   = pos.get("entry_price")  or 0.0
            sl   = pos.get("stop_loss")    or 0.0
            t1   = pos.get("target_1")     or 0.0
            t2   = pos.get("target_2")     or 0.0
            risk = pos.get("risk_amount")  or 0.0
            qty  = pos.get("shares")       or 0

            r_dist = ep - sl
            t2r = ep + 2 * r_dist if r_dist > 0 else t1
            t3r = ep + 3 * r_dist if r_dist > 0 else t2

            add("")
            add(f"    {sym}  {tier}")
            add(f"      Entry:    ₹{ep:,.2f}")
            add(f"      Stop:     ₹{sl:,.2f}")
            add(f"      2R:       ₹{t2r:,.2f}")
            add(f"      3R:       ₹{t3r:,.2f}")
            add(f"      Qty:      {qty} shares")
            add(f"      Risk:     ₹{risk:,.0f}")
            if item.get("our"):
                our = item["our"]
                add(f"      OUR:      score={our.get('our_score',0):.0f}  "
                    f"conf={our.get('confluence_score',0):.0f}")
    else:
        add("")
        add("  🥇  PRIMARY — VIVEK CONFIRMED_BUY")
        add("      No new VIVEK entries today.")

    # ── OUR ONLY (shadow / research) ──────────────────────────────────────────
    if our_only:
        add("")
        add("  🔬  RESEARCH — OUR ONLY  (shadow signals — no VIVEK confirmation)")
        add("      These are NOT VIVEK paper positions.")
        for s in our_only:
            sym   = s.get("symbol", "?")
            score = s.get("our_score", 0)
            vstate = s.get("vivek_state", "HOLD")
            date_  = s.get("signal_date", "?")
            add(f"      {sym:<12}  score={score:.0f}  VIVEK={vstate}  ({date_})")

    # ── Existing open VIVEK positions (not opened today) ─────────────────────
    existing = [p for p in vivek_open
                if not any(p["symbol"] == x.get("symbol") for x in (new_today or []))]
    if existing:
        add("")
        add("  📋  VIVEK OPEN POSITIONS (existing)")
        for pos in existing:
            sym  = pos.get("symbol", "?")
            ep   = pos.get("entry_price",   0.0)
            sl   = pos.get("stop_loss",     0.0)
            ltp  = pos.get("last_price")
            upnl = pos.get("unrealised_pnl")
            ltp_s  = f"₹{ltp:,.2f}" if ltp else "—"
            pnl_s  = f"{upnl:+,.0f}" if upnl is not None else "—"
            date_  = pos.get("entry_date", "?")
            add(f"      {sym:<12}  in=₹{ep:,.2f}  stop=₹{sl:,.2f}"
                f"  ltp={ltp_s}  P&L=₹{pnl_s}  (from {date_})")

    add("")
    return "\n".join(lines)


# ── HTML formatter ────────────────────────────────────────────────────────────

def format_vivek_html(data: Dict) -> str:
    """HTML card for VIVEK strategy section for format_entry_html()."""
    import html as _h

    confluence = data.get("confluence", [])
    vivek_only = data.get("vivek_only", [])
    our_only   = data.get("our_only",   [])
    vivek_open = data.get("vivek_open", [])

    has_any = confluence or vivek_only or our_only or vivek_open

    parts: List[str] = []

    # Card wrapper
    parts.append(
        '<div style="font-family:\'Segoe UI\',Arial,sans-serif;'
        'background:#fff;border:1px solid #dee2e6;border-radius:8px;'
        'padding:16px 20px;margin-bottom:16px">'
    )
    parts.append(
        '<div style="font-size:16px;font-weight:700;color:#2c3e50;'
        'border-bottom:2px solid #2c3e50;padding-bottom:6px;margin-bottom:12px">'
        '&#x1F4CA; STRATEGY SIGNALS — VIVEK PRIMARY'
        '</div>'
    )

    if not has_any:
        parts.append(
            '<p style="color:#666;font-size:13px">'
            'No VIVEK CONFIRMED_BUY today. No OUR shadow signals from recent runs.'
            '<br><small>VIVEK paper runner executes at 09:30 — check vivek_paper_runner.log</small>'
            '</p>'
        )
        parts.append('</div>')
        return "".join(parts)

    def _pos_card(pos: Dict, tier: str, tier_color: str, tier_bg: str,
                  our_row: Optional[Dict] = None) -> str:
        sym  = _h.escape(pos.get("symbol", "?"))
        ep   = pos.get("entry_price") or 0.0
        sl   = pos.get("stop_loss")   or 0.0
        t1   = pos.get("target_1")    or 0.0
        qty  = pos.get("shares")      or 0
        risk = pos.get("risk_amount") or 0.0
        r_dist = ep - sl
        t2r = ep + 2 * r_dist if r_dist > 0 else t1
        t3r = ep + 3 * r_dist if r_dist > 0 else (pos.get("target_2") or 0.0)

        def m(val: float) -> str:
            return f"&#8377;{val:,.2f}"

        our_html = ""
        if our_row:
            sc = our_row.get("our_score", 0)
            cf = our_row.get("confluence_score", 0)
            our_html = (
                f'<div style="margin-top:6px;font-size:11px;color:#7f8c8d">'
                f'OUR score={sc:.0f} &nbsp; confluence={cf:.0f}'
                f'</div>'
            )

        return (
            f'<div style="background:{tier_bg};border-left:4px solid {tier_color};'
            f'border-radius:4px;padding:10px 14px;margin-bottom:8px">'
            f'<div style="font-size:14px;font-weight:700;color:{tier_color}">'
            f'{tier} &nbsp; <span style="color:#2c3e50">{sym}</span></div>'
            f'<table style="margin-top:6px;font-size:12px;color:#333;border-spacing:0">'
            f'<tr><td style="padding-right:20px">Entry</td>'
            f'<td><strong>{m(ep)}</strong></td>'
            f'<td style="padding-left:24px">Stop</td>'
            f'<td style="color:#e74c3c"><strong>{m(sl)}</strong></td></tr>'
            f'<tr><td>2R</td><td style="color:#27ae60"><strong>{m(t2r)}</strong></td>'
            f'<td style="padding-left:24px">3R</td>'
            f'<td style="color:#27ae60"><strong>{m(t3r)}</strong></td></tr>'
            f'<tr><td>Qty</td><td>{qty} shares</td>'
            f'<td style="padding-left:24px">Risk</td>'
            f'<td>&#8377;{risk:,.0f}</td></tr>'
            f'</table>'
            f'{our_html}'
            f'</div>'
        )

    # ── Confluence ──────────────────────────────────────────────────────
    conf_items = list(confluence)
    if conf_items:
        parts.append(
            '<div style="font-size:13px;font-weight:600;color:#155724;'
            'margin-bottom:6px">&#11088; CONFLUENCE — VIVEK + OUR</div>'
        )
        for item in conf_items:
            parts.append(_pos_card(
                item["vivek"], "&#11088; CONFLUENCE", "#27ae60", "#d4edda",
                our_row=item.get("our"),
            ))

    # ── VIVEK ONLY ──────────────────────────────────────────────────────
    if vivek_only:
        parts.append(
            '<div style="font-size:13px;font-weight:600;color:#155724;'
            'margin-top:10px;margin-bottom:6px">'
            '&#x1F949; PRIMARY — VIVEK CONFIRMED_BUY</div>'
        )
        for pos in vivek_only:
            parts.append(_pos_card(pos, "&#x1F949; VIVEK", "#1a6e2e", "#eafaf1"))

    # ── OUR ONLY ────────────────────────────────────────────────────────
    if our_only:
        parts.append(
            '<div style="font-size:13px;font-weight:600;color:#5a4a00;'
            'margin-top:10px;margin-bottom:6px">'
            '&#x1F52C; RESEARCH — OUR ONLY (shadow, no VIVEK confirmation)</div>'
        )
        rows_html = "".join(
            f'<tr style="border-bottom:1px solid #f0e9c8">'
            f'<td style="padding:4px 8px"><strong>{_h.escape(s.get("symbol","?"))}</strong></td>'
            f'<td style="padding:4px 8px">score={s.get("our_score",0):.0f}</td>'
            f'<td style="padding:4px 8px">VIVEK={_h.escape(s.get("vivek_state","HOLD"))}</td>'
            f'<td style="padding:4px 8px;color:#999">{_h.escape(s.get("signal_date","?"))}</td>'
            f'</tr>'
            for s in our_only
        )
        parts.append(
            f'<table style="font-size:12px;color:#333;width:100%;'
            f'background:#fffde7;border-radius:4px;border-collapse:collapse">'
            f'{rows_html}</table>'
        )

    # ── Existing open VIVEK positions ────────────────────────────────────
    new_today_syms = {item.get("symbol") or item.get("vivek", {}).get("symbol")
                      for item in (list(confluence) + [{"symbol": v["symbol"]} for v in vivek_only])}
    existing = [p for p in vivek_open if p.get("symbol") not in new_today_syms]
    if existing:
        parts.append(
            '<div style="font-size:13px;font-weight:600;color:#2c3e50;'
            'margin-top:10px;margin-bottom:6px">'
            '&#x1F4CB; VIVEK OPEN POSITIONS (existing)</div>'
        )
        rows_html = "".join(
            f'<tr style="border-bottom:1px solid #e9ecef">'
            f'<td style="padding:4px 8px"><strong>{_h.escape(p.get("symbol","?"))}</strong></td>'
            f'<td style="padding:4px 8px">in=&#8377;{p.get("entry_price",0):,.2f}</td>'
            f'<td style="padding:4px 8px;color:#e74c3c">stop=&#8377;{p.get("stop_loss",0):,.2f}</td>'
            f'<td style="padding:4px 8px;color:#666">{_h.escape(p.get("entry_date","?"))}</td>'
            f'</tr>'
            for p in existing
        )
        parts.append(
            f'<table style="font-size:12px;color:#333;width:100%;'
            f'background:#f8f9fa;border-radius:4px;border-collapse:collapse">'
            f'{rows_html}</table>'
        )

    parts.append('</div>')
    return "".join(parts)
