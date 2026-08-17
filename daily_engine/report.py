"""
daily_engine.report — Phase 10/15: the concise morning report (text + optional HTML).

Renders exactly what the spec asks for and nothing more:
    MARKET · 🤖 KRONOS DISCOVERIES · 🔥 FINAL SHORTLIST (ENTRY READY / WAIT / WATCH /
    AVOID) · concise CONFLUENCE SUMMARY.
No extra 20-metric dump.
"""
from __future__ import annotations

import datetime as _dt
from typing import Dict, List

from daily_engine import entry as _entry
from daily_engine import confluence as _conf


def _fmt_money(x):
    if x is None:
        return "—"
    return "₹%s" % ("{:,.2f}".format(float(x)))


def _kronos_line(rec: Dict) -> str:
    by_h = (rec.get("kronos") or {}).get("by_h") or {}
    parts = []
    for h in (5, 10, 20):
        cell = by_h.get(h) or by_h.get(str(h))
        if cell:
            parts.append("%dD %+.1f%% (p=%.2f)" % (h, cell["exp_move_pct"], cell["prob_up"]))
    return "  ".join(parts) if parts else "n/a"


def _our_str(rec: Dict) -> str:
    our = rec.get("our")
    if not our:
        return "—"
    return "%.0f %s" % (our["score"], our["state"])


def _buckets(ranked: List[Dict]) -> Dict[str, List[Dict]]:
    b = {"READY": [], "WAIT": [], "WATCH": [], "AVOID": []}
    for rec in ranked:
        st = rec.get("entry_status")
        if st == _entry.READY:
            b["READY"].append(rec)
        elif st == _entry.WAIT:
            b["WAIT"].append(rec)
        elif st == _entry.WATCH:
            b["WATCH"].append(rec)
        else:  # INVALID / AVOID
            b["AVOID"].append(rec)
    return b


def render_text(ctx: Dict) -> str:
    regime = ctx.get("regime") or {}
    ranked = ctx.get("ranked") or []
    summary = ctx.get("summary") or {}
    top_n = ctx.get("top_n", 10)

    L = []
    L.append("=" * 64)
    L.append("🔥 DAILY STOCK SHORTLIST — %s" % ctx.get("date", _dt.date.today().isoformat()))
    L.append("=" * 64)

    # ── MARKET ────────────────────────────────────────────────────────────────
    L.append("")
    L.append("MARKET")
    L.append("  Regime : %s %s  (score %s)" % (
        regime.get("emoji", ""), regime.get("label", "UNKNOWN"), regime.get("score", "—")))
    if regime.get("nifty_price") is not None:
        L.append("  Nifty  : %s   RSI %s" % (regime.get("nifty_price"), regime.get("nifty_rsi", "—")))
    if regime.get("description"):
        L.append("  Note   : %s" % regime["description"])
    if ctx.get("kronos_available") is False:
        L.append("  ⚠ Kronos unavailable — confirmation layer skipped (pipeline continued).")

    # ── KRONOS DISCOVERIES ─────────────────────────────────────────────────────
    krecs = [r for r in ranked if r.get("in_kronos")]
    krecs = sorted(krecs, key=lambda r: -(float((r.get("kronos") or {}).get("score") or 0)))
    L.append("")
    L.append("🤖 KRONOS DISCOVERIES (%d)" % len(krecs))
    if not krecs:
        L.append("  none")
    for i, rec in enumerate(krecs, 1):
        L.append("  %d. %-12s  %s" % (i, rec["symbol"], (rec.get("kronos") or {}).get("state", "")))
        L.append("       Kronos : %s" % _kronos_line(rec))
        L.append("       OUR    : %s     VIVEK: %s" % (_our_str(rec), rec.get("vivek", "—")))
        L.append("       Confluence: %s" % rec.get("category", "—"))

    # ── FINAL SHORTLIST ─────────────────────────────────────────────────────────
    b = _buckets(ranked[: max(top_n, len(ranked))])
    L.append("")
    L.append("🔥 FINAL MORNING SHORTLIST")

    L.append("")
    L.append("🥇 ENTRY READY (%d)" % len(b["READY"]))
    for rec in b["READY"]:
        _render_entry(L, rec)
    if not b["READY"]:
        L.append("  none")

    L.append("")
    L.append("⏳ WAIT (%d)" % len(b["WAIT"]))
    for rec in b["WAIT"]:
        L.append("  %-12s VIVEK:%s OUR:%s Kronos:%s — %s" % (
            rec["symbol"], rec.get("vivek", "—"), _our_str(rec),
            (rec.get("kronos") or {}).get("state", "—"),
            "; ".join(rec.get("entry_reasons", [])) or "—"))
    if not b["WAIT"]:
        L.append("  none")

    L.append("")
    L.append("👀 WATCH (%d)" % len(b["WATCH"]))
    for rec in b["WATCH"]:
        L.append("  %-12s %s | OUR:%s VIVEK:%s Kronos:%s" % (
            rec["symbol"], rec.get("category", "—"), _our_str(rec),
            rec.get("vivek", "—"), (rec.get("kronos") or {}).get("state", "—")))
    if not b["WATCH"]:
        L.append("  none")

    L.append("")
    L.append("🚫 AVOID / INVALID (%d)" % len(b["AVOID"]))
    for rec in b["AVOID"]:
        L.append("  %-12s %s — %s" % (
            rec["symbol"], rec.get("entry_status", ""),
            "; ".join(rec.get("entry_reasons", [])) or "—"))
    if not b["AVOID"]:
        L.append("  none")

    # ── CONFLUENCE SUMMARY ──────────────────────────────────────────────────────
    L.append("")
    L.append("CONFLUENCE SUMMARY")
    for cat in _conf.CATEGORY_ORDER:
        L.append("  %-22s %d" % (cat, summary.get(cat, 0)))

    L.append("")
    L.append("-" * 64)
    L.append("Research/decision-support only. No orders were placed. "
             "VIVEK decides setups; OUR confirms; Kronos is short-horizon confirmation/discovery.")
    return "\n".join(L)


def _render_entry(L: List[str], rec: Dict) -> None:
    risk = rec.get("risk") or {}
    L.append("  %s" % rec["symbol"])
    L.append("     VIVEK : %s     OUR: %s     Kronos: %s" % (
        rec.get("vivek", "—"), _our_str(rec), (rec.get("kronos") or {}).get("state", "—")))
    L.append("     Entry : %s   Stop: %s   T1: %s   T2: %s" % (
        _fmt_money(risk.get("entry")), _fmt_money(risk.get("stop")),
        _fmt_money(risk.get("target_1")), _fmt_money(risk.get("target_2"))))
    L.append("     Risk  : %s/sh × %s sh = %s  (capital %s)" % (
        _fmt_money(risk.get("risk_per_share")), risk.get("shares"),
        _fmt_money(risk.get("total_risk")), _fmt_money(risk.get("total_capital"))))
    L.append("     Why   : %s" % ("; ".join(rec.get("entry_reasons", [])) or "—"))


def render_html(ctx: Dict) -> str:
    """Minimal HTML wrapper around the text report (for email embedding)."""
    text = render_text(ctx)
    import html as _html

    return "<pre style='font-family:monospace;font-size:13px'>%s</pre>" % _html.escape(text)


_KRONOS_STATE_COLOR = {
    "FAVORABLE": "#1a7f37",
    "UNFAVORABLE": "#cf222e",
    "NEUTRAL": "#9a6700",
}


def render_kronos_html(ctx: Dict) -> str:
    """Render ONLY the '🤖 KRONOS DISCOVERIES' section as a standalone HTML card.

    Used to embed Kronos (short-horizon 5–20D confirmation/discovery) inside the
    morning brief without duplicating the VIVEK/OUR sections. Returns '' when there
    is genuinely nothing to show, so the caller can drop the section cleanly.
    """
    import html as _html

    ranked = ctx.get("ranked") or []
    krecs = [r for r in ranked if r.get("in_kronos")]
    krecs = sorted(krecs, key=lambda r: -(float((r.get("kronos") or {}).get("score") or 0)))

    if ctx.get("kronos_available") is False:
        return (
            '<div style="background:#fff8e1;border:1px solid #ffe0a3;border-radius:8px;'
            'margin:16px 0;padding:12px 16px;color:#8a6d3b;font-family:Arial,sans-serif">'
            '&#129302; <b>Kronos</b> — confirmation layer unavailable this run '
            '(pipeline continued; no other section affected).</div>'
        )
    if not krecs:
        return ""

    rows = []
    for rec in krecs:
        state = (rec.get("kronos") or {}).get("state", "") or "—"
        color = _KRONOS_STATE_COLOR.get(state, "#57606a")
        rows.append(
            '<div style="padding:8px 0;border-bottom:1px solid #f0f0f0">'
            '<span style="font-weight:bold;font-size:15px">%s</span>'
            '<span style="color:%s;font-weight:bold;margin-left:10px">%s</span>'
            '<span style="color:#8a8a8a;margin-left:10px;font-size:12px">%s</span>'
            '<div style="font-family:\'Courier New\',monospace;font-size:13px;color:#24292f;margin-top:3px">'
            'Kronos: %s</div>'
            '<div style="font-size:12px;color:#57606a;margin-top:1px">OUR: %s &nbsp;|&nbsp; VIVEK: %s</div>'
            '</div>' % (
                _html.escape(str(rec.get("symbol", "—"))),
                color, _html.escape(str(state)),
                _html.escape(str(rec.get("category", "—"))),
                _html.escape(_kronos_line(rec)),
                _html.escape(_our_str(rec)),
                _html.escape(str(rec.get("vivek", "—"))),
            )
        )

    return (
        '<div style="background:white;border:1px solid #e1e4e8;border-radius:8px;'
        'margin:16px 0;overflow:hidden;font-family:Arial,sans-serif">'
        '<div style="background:#6f42c1;color:white;padding:12px 16px;font-weight:bold">'
        '&#129302; KRONOS DISCOVERIES (%d) &nbsp;&#8212;&nbsp; short-horizon (5&#8211;20D) confirmation'
        '</div>'
        '<div style="padding:8px 16px 12px">%s'
        '<div style="color:#8a8a8a;font-size:11px;margin-top:10px">'
        'Research / discovery only &#8212; Kronos never creates a BUY/ENTRY and never affects any '
        'score (Conviction, OUR, VIVEK). Not a multibagger predictor.</div>'
        '</div></div>' % (len(krecs), "".join(rows))
    )
